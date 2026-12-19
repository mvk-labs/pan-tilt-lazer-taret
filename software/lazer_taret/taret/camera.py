"""Windows için thread'li USB kamera okuyucu (her zaman en yeni kare)."""

import os
import threading
import time

# Windows MSMF backend'inin donanım dönüşüm gecikmesini kapat (1280x720 @ 30 FPS için hızlı açılış)
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

import cv2
import numpy as np


class Camera:
    def __init__(self, index=0, width=1280, height=720, fps=30,
                 flip_horizontal=False, flip_vertical=False):
        self.index = index
        self.req_size = (int(width), int(height))
        self.req_fps = fps
        self.flip_h = flip_horizontal
        self.flip_v = flip_vertical
        self.cap = None
        self.width = width
        self.height = height
        self._frame = None
        self._ts = 0.0
        self._seq = 0
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._prev_rd = None
        self._prev_cd = None
        self._prev_s = None
        self._prev_bright = None
        self._consec_bad = 0
        self.dropped_bad_frames = 0

    def _is_corrupted_frame(self, frame):
        """MSMF/MJPG paket düşmesi kaynaklı yatay/dikey kırılma, sarma veya beyaz patlamayı algılar."""
        s = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_NEAREST).astype(np.int16)
        rd = np.abs(np.diff(s, axis=0)).mean(axis=(1, 2))
        cd = np.abs(np.diff(s, axis=1)).mean(axis=(0, 2))
        r_mx, r_med = float(rd.max()), float(np.median(rd))
        c_mx, c_med = float(cd.max()), float(np.median(cd))
        r_rat = r_mx / max(2.0, r_med)
        c_rat = c_mx / max(2.0, c_med)
        r_spk = float((rd - self._prev_rd).max()) if self._prev_rd is not None else 0.0
        c_spk = float((cd - self._prev_cd).max()) if self._prev_cd is not None else 0.0
        fd = float(np.abs(s - self._prev_s).mean()) if self._prev_s is not None else 0.0
        bright = float((s.mean(axis=2) > 240).mean())
        b_jump = (bright - self._prev_bright) if self._prev_bright is not None else 0.0

        is_bad = (
            (r_rat > 6.5 and r_mx > 32.0 and (self._prev_rd is None or r_spk > 24.0))
            or (c_rat > 6.5 and c_mx > 32.0 and (self._prev_cd is None or c_spk > 24.0))
            or (self._prev_s is not None and fd > 30.0)
            or (b_jump > 0.20)
        )
        if is_bad:
            self._consec_bad += 1
            # Sahne gerçekten tamamen değiştiyse (ışık açılması vb.) kilitlenmemek için tabanı sıfırla
            if self._consec_bad >= 6:
                self._prev_rd = rd
                self._prev_cd = cd
                self._prev_s = s
                self._prev_bright = bright
                self._consec_bad = 0
                return False
            self.dropped_bad_frames += 1
            return True

        self._prev_rd = rd
        self._prev_cd = cd
        self._prev_s = s
        self._prev_bright = bright
        self._consec_bad = 0
        return False

    def _open_with_backend(self, idx, be):
        for use_mjpg in (True, False):
            cap = cv2.VideoCapture(idx, be)
            if not cap.isOpened():
                cap.release()
                return None, None, 0.0
            if use_mjpg:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.req_size[0])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.req_size[1])
                cap.set(cv2.CAP_PROP_FPS, self.req_fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            frame = None
            for _ in range(8):
                ok, f = cap.read()
                if ok and f is not None:
                    frame = f
                    break
                time.sleep(0.03)
            if frame is None:
                cap.release()
                continue

            # Gerçek kamera hızını hızlıca ölç (DSHOW bazı kameralarda 1280x720'de 10 FPS'ye düşebiliyor)
            t0 = time.perf_counter()
            got = 0
            for _ in range(4):
                ok2, f2 = cap.read()
                if ok2 and f2 is not None:
                    frame = f2
                    got += 1
            dt = time.perf_counter() - t0
            measured_fps = (got / dt) if (got >= 2 and dt > 0) else 0.0
            return cap, frame, measured_fps
        return None, None, 0.0

    def _try_open_index(self, idx):
        backends = []
        # MSMF (HW_TRANSFORMS=0 ile) 1280x720'de 30 FPS verir; DSHOW yedektir
        if hasattr(cv2, "CAP_MSMF"):
            backends.append(cv2.CAP_MSMF)
        if hasattr(cv2, "CAP_DSHOW"):
            backends.append(cv2.CAP_DSHOW)
        backends.append(cv2.CAP_ANY)

        best = None  # (measured_fps, cap, frame, be)
        for be in backends:
            cap, frame, m_fps = self._open_with_backend(idx, be)
            if cap is None:
                continue
            if best is None or m_fps > best[0]:
                if best is not None:
                    best[1].release()
                best = (m_fps, cap, frame, be)
            else:
                cap.release()

            # İlk denenen backend hedef FPS'e yakınsa (~>= 20 FPS) başka backend denemeye gerek yok
            if m_fps >= min(20.0, self.req_fps * 0.7):
                break

        if best is None:
            return False

        m_fps, cap, frame, be = best
        self.cap = cap
        self.index = idx
        self.height, self.width = frame.shape[:2]
        print(f"[kamera] index={self.index} {self.width}x{self.height} "
              f"@{m_fps:.1f}fps (bildirilen={cap.get(cv2.CAP_PROP_FPS):.0f}) backend={be}")
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return True

    def open(self):
        # 1. Önce talep edilen index'i dene
        if self._try_open_index(self.index):
            return True

        # 2. Talep edilen index açılamazsa diğer index'leri tara (otomatik fallback)
        print(f"[kamera] index={self.index} açılamadı, alternatif kameralar taranıyor...")
        for alt_idx in [0, 1, 2]:
            if alt_idx == self.index:
                continue
            if self._try_open_index(alt_idx):
                print(f"[kamera] [✓] Otomatik olarak index={alt_idx} kamerasına bağlanıldı!")
                return True

        print("[kamera] [X] Hiçbir kamera açılamadı! Lütfen USB kablosunu kontrol edin.")
        return False

    def _loop(self):
        while self._running:
            ok, frame = self.cap.read()
            ts = time.monotonic()
            if not ok or frame is None:
                time.sleep(0.01)
                continue
            if self._is_corrupted_frame(frame):
                continue
            if self.flip_h and self.flip_v:
                frame = cv2.flip(frame, -1)
            elif self.flip_h:
                frame = cv2.flip(frame, 1)
            elif self.flip_v:
                frame = cv2.flip(frame, 0)
            with self._lock:
                self._frame = frame
                self._ts = ts
                self._seq += 1
            time.sleep(0.002)

    def read(self):
        """(sıra_no, kare, zaman_damgası) döndürür. Kare yoksa (0, None, 0)."""
        with self._lock:
            return self._seq, self._frame, self._ts

    def close(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        if self.cap is not None:
            self.cap.release()
            self.cap = None
