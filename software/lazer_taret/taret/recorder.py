"""Aynı anda HAM (yazısız/kutusuz) ve NORMAL (HUD'lu) video + Masaüstü/Mikrofon ses kaydedici."""

import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave

import cv2
import numpy as np


def _ensure_portable_audio_pkgs():
    """VS Code sistem Python 3.11 ile çalıştırılsa bile tasinabilir_python paketlerini bulur."""
    here = os.path.dirname(os.path.abspath(__file__))
    sp = os.path.abspath(os.path.join(here, "..", "..", "tasinabilir_python", "Lib", "site-packages"))
    if os.path.isdir(sp) and sp not in sys.path:
        sys.path.append(sp)


def find_tez_projesi_dir():
    """Tüm konumlardan (yakın üst klasör, USERPROFILE, C:-Z: Drive) 'Tez Projesi' klasörünü bulur."""
    from taret.config import find_tez_dir
    return find_tez_dir(__file__)


def resolve_video_dirs(base_dir=None, fallback_root=None):
    """Ham ve Normal video kayıt klasörlerini (Tez Projesi -> 07_Foto_ve_Videolar altında) döndürür."""
    if base_dir:
        root = base_dir
    else:
        tez = find_tez_projesi_dir()
        if tez is not None:
            foto_vid = os.path.join(tez, "07_Foto_ve_Videolar")
            root = foto_vid if os.path.isdir(foto_vid) else tez
        else:
            fb = fallback_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            root = os.path.join(fb, "veri_kayitlari")
    return os.path.join(root, "Ham_Videolar"), os.path.join(root, "Normal_Videolar")


def resolve_archive_dirs(archive_root=None):
    """Bilgisayarın Videolar klasörü altında yerel arşiv yedek klasörlerini döndürür."""
    if archive_root:
        root = archive_root
    else:
        videos_dir = os.path.join(os.path.expanduser("~"), "Videos")
        if not os.path.isdir(videos_dir):
            return None, None
        root = os.path.join(videos_dir, "Lazer_Taret_Arsiv")
    return os.path.join(root, "Ham_Videolar"), os.path.join(root, "Normal_Videolar")


def _to_stereo_float(raw_bytes, channels):
    arr = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    if channels <= 1:
        return np.column_stack([arr, arr])
    n = (len(arr) // channels) * channels
    if n <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    mat = arr[:n].reshape(-1, channels)
    return mat[:, :2]


def _resample_stereo(stereo, src_rate, dst_rate):
    if len(stereo) == 0 or int(src_rate) == int(dst_rate):
        return stereo
    n_in = len(stereo)
    n_out = max(1, int(round(n_in * float(dst_rate) / float(src_rate))))
    x_old = np.linspace(0.0, 1.0, n_in, endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    left = np.interp(x_new, x_old, stereo[:, 0]).astype(np.float32)
    right = np.interp(x_new, x_old, stereo[:, 1]).astype(np.float32)
    return np.column_stack([left, right])


class _DualAudioCapture:
    """Windows WASAPI Loopback (masaüstü sesi) + varsayılan mikrofonu eşzamanlı yakalar."""

    OUT_RATE = 48000

    def __init__(self, record_desktop=True, record_mic=True):
        self.record_desktop = bool(record_desktop)
        self.record_mic = bool(record_mic)
        self.mic_muted = not self.record_mic
        self.has_mic_device = False
        self._pa = None
        self._streams = []
        self._t_start = 0.0
        self._lock = threading.Lock()
        self._mic_chunks = []      # [(t_end, raw_bytes)]
        self._desk_chunks = []     # [(t_end, raw_bytes)]
        self._mic_meta = None      # (rate, channels, name)
        self._desk_meta = None     # (rate, channels, name)
        self.active_sources = []
        self.last_error = ""

    @staticmethod
    def _open_with_fallback(pa, dev_idx, pref_ch, pref_rate, callback, pyaudio_mod):
        """Farklı Bluetooth/USB ses sürücüleri için kanal ve örnekleme hızı yedekleriyle akış açar."""
        tried = set()
        candidates = [
            (pref_ch, pref_rate),
            (1, pref_rate),
            (pref_ch, 48000),
            (1, 48000),
            (1, 44100),
            (2, 48000),
            (2, 44100),
        ]
        last_err = None
        for ch, rate in candidates:
            ch = max(1, int(ch))
            rate = int(rate)
            if (ch, rate) in tried:
                continue
            tried.add((ch, rate))
            try:
                st = pa.open(
                    format=pyaudio_mod.paInt16,
                    channels=ch,
                    rate=rate,
                    input=True,
                    input_device_index=int(dev_idx),
                    frames_per_buffer=1024,
                    stream_callback=callback,
                )
                st.start_stream()
                return st, ch, rate
            except Exception as e:
                last_err = e
        raise last_err or RuntimeError("Ses akisi acilamadi")

    def start(self):
        self.active_sources = []
        self.has_mic_device = False
        self.last_error = ""
        try:
            _ensure_portable_audio_pkgs()
            import pyaudiowpatch as pyaudio
        except Exception as e:
            self.last_error = f"pyaudiowpatch yok ({e})"
            print(f"[ses] pyaudiowpatch bulunamadi ({e}) -> video sessiz kaydedilecek")
            return False

        self._t_start = time.monotonic()
        try:
            self._pa = pyaudio.PyAudio()
        except Exception as e:
            print(f"[ses] PyAudio baslatilamadi: {e}")
            self._pa = None
            return False

        # 1) Masaüstü sesi (Windows WASAPI Loopback)
        if self.record_desktop:
            try:
                dev = self._pa.get_default_wasapi_loopback()
                rate = int(round(float(dev.get("defaultSampleRate", 48000))))
                ch = max(1, int(dev.get("maxInputChannels", 2)))

                def _cb_desk(in_data, frame_count, time_info, status):
                    t_now = time.monotonic()
                    with self._lock:
                        self._desk_chunks.append((t_now, in_data))
                    return (None, pyaudio.paContinue)

                st, used_ch, used_rate = self._open_with_fallback(
                    self._pa, dev["index"], ch, rate, _cb_desk, pyaudio
                )
                self._desk_meta = (used_rate, used_ch, dev.get("name", "Desktop"))
                self._streams.append(st)
                self.active_sources.append("PC")
            except Exception as e:
                self.last_error = f"PC:{e}"
                print(f"[ses] masaustu (WASAPI loopback) acilamadi: {e}")

        # 2) Varsayılan Mikrofon (kayıt sırasında canlı aç/kapa yapılabilmesi için her zaman açık tutulur; kapalıysa sessizlik yazar)
        try:
            dev = self._pa.get_default_input_device_info()
            rate = int(round(float(dev.get("defaultSampleRate", 44100))))
            ch = max(1, min(2, int(dev.get("maxInputChannels", 1))))

            def _cb_mic(in_data, frame_count, time_info, status):
                t_now = time.monotonic()
                chunk = bytes(len(in_data)) if self.mic_muted else in_data
                with self._lock:
                    self._mic_chunks.append((t_now, chunk))
                return (None, pyaudio.paContinue)

            st, used_ch, used_rate = self._open_with_fallback(
                self._pa, dev["index"], ch, rate, _cb_mic, pyaudio
            )
            self._mic_meta = (used_rate, used_ch, dev.get("name", "Mic"))
            self._streams.append(st)
            self.has_mic_device = True
            if not self.mic_muted:
                self.active_sources.append("MIC")
        except Exception as e:
            if not self.last_error:
                self.last_error = f"MIC:{e}"
            if self.record_mic:
                print(f"[ses] mikrofon acilamadi: {e}")

        if not self._streams:
            self._cleanup()
            return False
        return True

    def _cleanup(self):
        for st in self._streams:
            try:
                st.stop_stream()
            except Exception:
                pass
            try:
                st.close()
            except Exception:
                pass
        self._streams = []
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None

    def stop_and_save_wav(self, wav_path, duration_s):
        self._cleanup()
        dur = max(0.2, float(duration_s))
        total_samples = int(round(dur * self.OUT_RATE))
        mix = np.zeros((total_samples, 2), dtype=np.float32)
        has_any = False

        # Mikrofon akışını sürekli yerleştir (ilk örneğin zamanına göre hizalı)
        if self._mic_chunks and self._mic_meta is not None:
            m_rate, m_ch, _ = self._mic_meta
            raw_all = b"".join(c for _, c in self._mic_chunks)
            st_arr = _to_stereo_float(raw_all, m_ch)
            st_arr = _resample_stereo(st_arr, m_rate, self.OUT_RATE)
            if len(st_arr) > 0:
                first_t_end = self._mic_chunks[0][0]
                first_n = len(_to_stereo_float(self._mic_chunks[0][1], m_ch))
                first_t_start = first_t_end - (first_n / float(m_rate))
                offset = max(0, int(round((first_t_start - self._t_start) * self.OUT_RATE)))
                n_copy = min(len(st_arr), max(0, total_samples - offset))
                if n_copy > 0:
                    mix[offset:offset + n_copy] += st_arr[:n_copy] * 0.95
                    has_any = True

        # Masaüstü WASAPI loopback akışını zaman damgasına göre yerleştir (sessiz aralarda kayma olmaz)
        if self._desk_chunks and self._desk_meta is not None:
            d_rate, d_ch, _ = self._desk_meta
            prev_end_idx = None
            for t_end, raw in self._desk_chunks:
                st_chunk = _to_stereo_float(raw, d_ch)
                if len(st_chunk) == 0:
                    continue
                st_chunk = _resample_stereo(st_chunk, d_rate, self.OUT_RATE)
                n_c = len(st_chunk)
                est_end = int(round((t_end - self._t_start) * self.OUT_RATE))
                est_start = est_end - n_c
                # Ardışık paketler birbirine çok yakınsa (sürekli ses) kesintisiz zincirle
                if prev_end_idx is not None and abs(est_start - prev_end_idx) <= int(0.06 * self.OUT_RATE):
                    start_idx = prev_end_idx
                else:
                    start_idx = est_start
                end_idx = start_idx + n_c
                prev_end_idx = end_idx

                dst_a = max(0, start_idx)
                dst_b = min(total_samples, end_idx)
                if dst_b > dst_a:
                    src_a = dst_a - start_idx
                    src_b = src_a + (dst_b - dst_a)
                    mix[dst_a:dst_b] += st_chunk[src_a:src_b] * 0.90
                    has_any = True

        if not has_any:
            return False

        # Yumuşak kırpma (iki kaynak aynı anda yüksekse patlamayı önler)
        peak = float(np.max(np.abs(mix)))
        if peak > 0.98:
            mix = np.tanh(mix / max(1.0, peak * 0.95))
        pcm16 = np.clip(mix * 32767.0, -32768.0, 32767.0).astype(np.int16)

        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(self.OUT_RATE)
            wf.writeframes(pcm16.tobytes())
        return True


def _get_ffmpeg_exe():
    try:
        _ensure_portable_audio_pkgs()
        import imageio_ffmpeg
        from taret.config import ensure_local_ffmpeg
        return ensure_local_ffmpeg(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return shutil.which("ffmpeg")


def _mux_video_and_audio(video_in, wav_in, video_out):
    """Sessiz MP4 ile WAV sesini önce yerel SSD'de birleştirip (<1 sn) sonra hedefe taşır."""
    ffmpeg = _get_ffmpeg_exe()
    if not ffmpeg or not wav_in or not os.path.exists(wav_in):
        shutil.move(video_in, video_out)
        return False

    # Google Drive sanal sürücüsünde +faststart seek hatasını önlemek için önce yerel SSD'de muxla
    local_mux = os.path.join(os.path.dirname(video_in), "mux_" + os.path.basename(video_out))
    cmd = [
        ffmpeg, "-y",
        "-i", video_in,
        "-i", wav_in,
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        local_mux,
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, creationflags=creationflags)
    if res.returncode == 0 and os.path.exists(local_mux) and os.path.getsize(local_mux) > 1024:
        shutil.move(local_mux, video_out)
        try:
            os.remove(video_in)
        except OSError:
            pass
        return True

    if res.stderr:
        tail = " | ".join(res.stderr.strip().splitlines()[-3:])
        print(f"[ses] ffmpeg birlestirme uyarisi ({res.returncode}): {tail}")
    try:
        if os.path.exists(local_mux):
            os.remove(local_mux)
    except OSError:
        pass
    # Birleştirme başarısız olursa sessiz videoyu koru (veri kaybı olmasın)
    shutil.move(video_in, video_out)
    return False


class DualAudioVideoRecorder:
    """Tek tuşla eşzamanlı HAM + NORMAL video ve Masaüstü + Mikrofon sesi kaydeder."""

    def __init__(self, fps=20.0, base_dir=None, fallback_root=None,
                 archive_root=None, enable_archive=True,
                 record_desktop=True, record_mic=True, status_cb=None):
        # 20 FPS tavanı canlı CPU akışıyla uyumludur; ikili 720p kayıtta FPS düşüşünü önler
        self.fps = min(20.0, max(15.0, float(fps or 20.0)))
        self.base_dir = base_dir
        self.fallback_root = fallback_root
        self.archive_root = archive_root
        self.enable_archive = bool(enable_archive)
        self.record_desktop = bool(record_desktop)
        self.record_mic = bool(record_mic)
        self._status_cb = status_cb

        self._active = False
        self._frame_q = None
        self._writer_thread = None
        self._tmp_dir = None
        self._tmp_raw = None
        self._tmp_hud = None
        self._out_raw = None
        self._out_hud = None
        self._size = None
        self._start_t = 0.0
        self._raw_frames = 0
        self._hud_frames = 0
        self._audio = None
        self._audio_sources = []
        self._mux_threads = []

    @property
    def active(self):
        return self._active

    @property
    def frames(self):
        return max(self._raw_frames, self._hud_frames)

    @property
    def elapsed_s(self):
        return (time.monotonic() - self._start_t) if self._active else 0.0

    @property
    def mic_enabled(self):
        if self._active and self._audio is not None:
            return self._audio.has_mic_device and (not self._audio.mic_muted)
        return self.record_mic

    def set_mic_enabled(self, enabled):
        self.record_mic = bool(enabled)
        if self._active and self._audio is not None:
            self._audio.mic_muted = not self.record_mic
        return self.mic_enabled

    def toggle_mic(self):
        return self.set_mic_enabled(not self.record_mic)

    @property
    def audio_label(self):
        parts = []
        if self._active:
            if "PC" in self._audio_sources:
                parts.append("PC")
            if self.mic_enabled:
                parts.append("MIC")
        else:
            if self.record_desktop:
                parts.append("PC")
            if self.record_mic:
                parts.append("MIC")
        return "+".join(parts) if parts else "SESSIZ"

    def _emit(self, msg, dur=3.5):
        if self._status_cb is not None:
            self._status_cb(msg, dur)
        else:
            print(f"[kayit] {msg}")

    def start(self, width, height):
        if self._active:
            return True

        ham_dir, norm_dir = resolve_video_dirs(self.base_dir, self.fallback_root)
        os.makedirs(ham_dir, exist_ok=True)
        os.makedirs(norm_dir, exist_ok=True)

        stamp = time.strftime("%Y%m%d_%H%M%S")
        self._out_raw = os.path.join(ham_dir, f"ham_{stamp}.mp4")
        self._out_hud = os.path.join(norm_dir, f"normal_{stamp}.mp4")
        self._tmp_dir = tempfile.mkdtemp(prefix="taret_rec_")
        self._tmp_raw = os.path.join(self._tmp_dir, "raw_silent.mp4")
        self._tmp_hud = os.path.join(self._tmp_dir, "hud_silent.mp4")

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        raw_w = cv2.VideoWriter(self._tmp_raw, fourcc, self.fps, (width, height))
        hud_w = cv2.VideoWriter(self._tmp_hud, fourcc, self.fps, (width, height))
        if not (raw_w.isOpened() and hud_w.isOpened()):
            raw_w.release()
            hud_w.release()
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
            self._tmp_dir = None
            self._emit("Video kaydi baslatilamadi!", 4.0)
            return False

        self._size = (width, height)
        self._raw_frames = 0
        self._hud_frames = 0
        self._start_t = time.monotonic()
        self._frame_q = queue.Queue(maxsize=48)
        self._writer_thread = threading.Thread(
            target=self._writer_loop,
            args=(raw_w, hud_w, self._frame_q, self._start_t, (width, height)),
            daemon=False,
            name="async-video-writer",
        )
        self._writer_thread.start()

        self._audio = _DualAudioCapture(self.record_desktop, self.record_mic)
        self._audio.start()
        self._audio_sources = list(self._audio.active_sources)
        self._active = True

        ses_txt = "+".join(self._audio_sources) if self._audio_sources else (
            f"SESSIZ:{self._audio.last_error[:32]}" if self._audio.last_error else "SESSIZ"
        )
        self._emit(f"HAM + NORMAL kayit BASLADI ({ses_txt}) -> {stamp}", 3.5)
        return True

    def _write_paced_single(self, writer, cur_count, img, t_now, start_t, size):
        if writer is None:
            return cur_count
        if cur_count == 0:
            n_write = 1
        else:
            target_n = int((t_now - start_t) * self.fps) + 1
            if target_n <= cur_count:
                return cur_count
            n_write = min(10, target_n - cur_count)
        ih, iw = img.shape[:2]
        out_f = img if (iw, ih) == size else cv2.resize(img, size)
        for _ in range(n_write):
            writer.write(out_f)
        return cur_count + n_write

    def _writer_loop(self, raw_w, hud_w, frame_q, start_t, size):
        """Ana kamera/AI döngüsünü hiç bloklamadan HAM ve NORMAL MP4 karelerini arka planda yazar."""
        raw_n, hud_n = 0, 0
        try:
            while True:
                item = frame_q.get()
                if item is None:
                    break
                t_now, raw_img, hud_img = item
                raw_n = self._write_paced_single(raw_w, raw_n, raw_img, t_now, start_t, size)
                hud_n = self._write_paced_single(hud_w, hud_n, hud_img, t_now, start_t, size)
                self._raw_frames = raw_n
                self._hud_frames = hud_n
        finally:
            try:
                raw_w.release()
            except Exception:
                pass
            try:
                hud_w.release()
            except Exception:
                pass

    def write_pair(self, raw_frame, hud_frame, t_now=None):
        """Aynı kareden hem HAM hem NORMAL videoyu bloklamadan arka plan kuyruğuna ekler."""
        if not self._active or self._frame_q is None:
            return
        now = time.monotonic() if t_now is None else t_now
        try:
            self._frame_q.put_nowait((now, raw_frame, hud_frame.copy()))
        except queue.Full:
            # Disk anlık yetişemezse canlı taret akışını dondurmak yerine kareyi atla
            pass

    def stop(self, wait=False):
        if not self._active:
            return None
        self._active = False
        duration_s = max(0.2, time.monotonic() - self._start_t)

        fq = self._frame_q
        w_thread = self._writer_thread
        self._frame_q = None
        self._writer_thread = None

        audio_cap = self._audio
        self._audio = None
        tmp_dir = self._tmp_dir
        tmp_raw, tmp_hud = self._tmp_raw, self._tmp_hud
        out_raw, out_hud = self._out_raw, self._out_hud
        self._tmp_dir = None

        def _finalize():
            # Kuyruktaki son karelerin diske yazılmasını bekle
            if fq is not None:
                while True:
                    try:
                        fq.put(None, timeout=0.5)
                        break
                    except queue.Full:
                        try:
                            fq.get_nowait()
                        except queue.Empty:
                            pass
            if w_thread is not None and w_thread.is_alive():
                w_thread.join(timeout=30.0)
            n_frames = max(self._raw_frames, self._hud_frames)

            wav_path = os.path.join(tmp_dir, "mix.wav") if tmp_dir else None
            has_audio = False
            if audio_cap is not None and wav_path:
                try:
                    has_audio = audio_cap.stop_and_save_wav(wav_path, duration_s)
                except Exception as e:
                    print(f"[ses] kayit birlestirme hatasi: {e}")

            ok_raw = _mux_video_and_audio(tmp_raw, wav_path if has_audio else None, out_raw)
            ok_hud = _mux_video_and_audio(tmp_hud, wav_path if has_audio else None, out_hud)
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)

            # Yerel Videolar klasörüne otomatik arşiv yedeği kopyala
            arsiv_ok = False
            if self.enable_archive:
                try:
                    ar_ham, ar_norm = resolve_archive_dirs(self.archive_root)
                    if ar_ham and ar_norm:
                        os.makedirs(ar_ham, exist_ok=True)
                        os.makedirs(ar_norm, exist_ok=True)
                        if os.path.exists(out_raw):
                            dst_r = os.path.join(ar_ham, os.path.basename(out_raw))
                            if os.path.abspath(dst_r) != os.path.abspath(out_raw):
                                shutil.copy2(out_raw, dst_r)
                        if os.path.exists(out_hud):
                            dst_h = os.path.join(ar_norm, os.path.basename(out_hud))
                            if os.path.abspath(dst_h) != os.path.abspath(out_hud):
                                shutil.copy2(out_hud, dst_h)
                        arsiv_ok = True
                except Exception as e:
                    print(f"[arsiv] yerel yedek kopyalanamadi: {e}")

            ses_tag = "SESLI" if (has_audio and ok_raw and ok_hud) else "SESSIZ"
            arsiv_tag = " + Videos Arsiv" if arsiv_ok else ""
            self._emit(
                f"KAYDEDILDI ({duration_s:.1f}sn, {n_frames} kare, {ses_tag}): Ham & Normal{arsiv_tag}",
                4.5,
            )

        if wait:
            _finalize()
        else:
            self._emit("Kayit durduruldu, ses + video birlestiriliyor...", 2.5)
            th = threading.Thread(target=_finalize, daemon=False, name="mux-recorder")
            th.start()
            self._mux_threads = [t for t in self._mux_threads if t.is_alive()] + [th]
        return out_raw, out_hud

    def close(self):
        if self._active:
            self.stop(wait=True)
        for th in self._mux_threads:
            if th.is_alive():
                th.join(timeout=60.0)
        self._mux_threads.clear()
