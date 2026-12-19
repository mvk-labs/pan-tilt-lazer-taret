"""config.json yükleme (eksik alanlar varsayılanlarla doldurulur)."""

import copy
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULTS = {
    "serial": {"port": "auto", "baudrate": 115200},
    "camera": {
        "index": 0, "width": 1280, "height": 720, "fps": 30,
        "hfov_deg": 70.0, "latency_s": 0.06,
        "flip_horizontal": False, "flip_vertical": False,
    },
    "servo": {
        "pan_min": 0.0, "pan_max": 180.0, "pan_home": 90.0, "pan_invert": True,
        "tilt_min": -20.0, "tilt_max": 90.0, "tilt_home": 45.0, "tilt_invert": False,
        "max_speed_dps": 130.0, "max_accel_dps2": 500.0,
    },
    "detector": {
        "model": "yolo11n-pose.pt", "tracker": "botsort_taret.yaml",
        "confidence": 0.22, "imgsz": 640, "classes": [0], "kpt_conf": 0.30,
    },
    "identity": {
        "enabled": True,
        "friendly_classes": ["admin"],
        "recheck_interval_s": 0.45,
        "yunet_model": "models/face_detection_yunet_2023mar.onnx",
        "arcface_model": "models/arcface/w600k_r50.onnx",
        "sface_model": "models/face_recognition_sface_2021dec.onnx",
        "gallery": "models/face_gallery_arcface.npz",
        "verify_threshold": 0.40,
    },
    "control": {
        "filter_alpha": 0.45, "filter_beta": 0.03, "vel_damp": 0.85, "lead_s": 0.02,
        "deadband_deg": 0.7, "wake_deadband_deg": 1.2, "far_err_deg": 4.5, "far_gain": 0.72,
        "max_step_deg": 25.0, "send_hz": 30.0,
        "aim_y": 0.45, "lost_hold_s": 0.4, "lost_home_s": 6.0,
    },
    "laser": {"power": 5, "auto_laser": True, "auto_off_when_lost": True},
    "targeting": {
        "mode": "closest",          # "closest" (en yakın/en büyük), "center" (merkeze yakın), "sticky"
        "target_part": "chest",     # "chest" (gövdenin üstü / kalp), "head" (kafa / yüz)
        "hysteresis_factor": 1.28,  # Otomatik modda yeni hedefe geçiş için yakınlık farkı (%28)
        "switch_frames": 12,        # Geçiş öncesi ardışık kare onayı (~0.5 sn kararlılık)
        "show_skeleton": True,      # Aktif hedefin iskelet noktalarını çiz
    },
    "threat": {
        "enabled": True,            # İskelet tabanlı davranışsal tehdit puanlama (0-100)
        "laser_threshold": 50.0,    # YABANCI üzerinde otomatik lazeri açmak için gereken tehdit puanı
        "laser_release": 35.0,      # Lazer açıkken kapanması için gereken alt eşik (histerezis)
        "priority_min_score": 52.0, # Çoklu yabancı varken tehdit önceliğinin devreye girmesi için min puan
        "priority_margin": 15.0,    # Mevcut hedeften bu kadar daha tehlikeli yabancıya öncelik verilir
        "decay_per_sec": 18.0,      # Kişi sakinleştiğinde tehdit puanının saniyedeki düşüş hızı
    },
    "active_glance": {
        "enabled": True,            # Otonom aktif bakış: yüz kadraj dışındayken yukarı bakıp kimlik doğrular
        "initial_delay_s": 0.8,     # Yeni/doğrulanmamış hedefte ilk yüz kontrolü öncesi bekleme
        "max_duration_s": 2.8,      # Tek bir yüz kontrolü bakışının azami süresi (yukarı çık + net oku)
        "cooldown_s": 7.0,          # Yabancı doğrulandıktan veya süre dolduktan sonra tekrar bakış aralığı
        "min_rel_scale": 0.36,      # Yakın mesafe eşiği (body_scale / frame_h)
        "top_margin_frac": 0.16,    # Kafa bu üst şeritte veya görünmüyorsa yüz kesik sayılır
    },
    "patrol": {
        "enabled": True,            # Kimse yokken odayı yavaşça sağa-sola otonom tarama (devriye modu)
        "start_delay_s": 2.5,       # Hedef kaybolduktan kaç saniye sonra devriye başlasın
        "pan_min_deg": 40.0,        # Devriye sol sınır (derece)
        "pan_max_deg": 140.0,       # Devriye sağ sınır (derece)
        "tilt_deg": 30.0,           # Devriye dikey açısı (oda göz/gövde seviyesi)
        "speed_dps": 18.0,          # Tarama hızı (derece/sn - bulanıklık olmadan algılama için yavaş)
        "dwell_s": 0.8,             # Sağ/sol uçlarda kısa bekleme süresi
    },
    "offset": {
        "enabled": True,
        "dynamic": True,
        "ref_bbox_height": 480.0,
        "offset_x_ref": 8.0,
        "offset_y_ref": -77.0,
        "min_offset_y": -150.0,
        "max_offset_y": -20.0,
        "smooth_alpha": 0.15,
    },
}

# Donanım güvenlik sınırları (firmware de aynı sınırları uygular)
HARD_LIMITS = {"pan": (0.0, 180.0), "tilt": (-20.0, 90.0)}


def _merge(base, override):
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path):
    data = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        print(f"[config] {path} bulunamadı, varsayılanlar kullanılıyor")
    cfg = _merge(DEFAULTS, data)

    # Sınırları donanım limitlerine sıkıştır: tilt asla -20..90 dışına çıkmaz
    s = cfg["servo"]
    for axis in ("pan", "tilt"):
        lo, hi = HARD_LIMITS[axis]
        s[f"{axis}_min"] = max(lo, min(hi, float(s[f"{axis}_min"])))
        s[f"{axis}_max"] = max(lo, min(hi, float(s[f"{axis}_max"])))
        if s[f"{axis}_min"] > s[f"{axis}_max"]:
            s[f"{axis}_min"], s[f"{axis}_max"] = s[f"{axis}_max"], s[f"{axis}_min"]
        s[f"{axis}_home"] = max(s[f"{axis}_min"], min(s[f"{axis}_max"], float(s[f"{axis}_home"])))
    return cfg


def _local_state_dir() -> str:
    """Bilgisayara özel (Drive'da paylaşılmayan) ayar klasörünü döndürür."""
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return os.path.join(base, "LazerTaret")


def save_tez_dir_override(path: str) -> None:
    """Bu bilgisayardaki gerçek Tez Projesi yolunu yalnızca yerel makineye kaydeder."""
    if not path or not os.path.isdir(path):
        return
    try:
        st_dir = _local_state_dir()
        os.makedirs(st_dir, exist_ok=True)
        with open(os.path.join(st_dir, "tez_dir.txt"), "w", encoding="utf-8") as f:
            f.write(os.path.abspath(path))
    except OSError:
        pass


def get_tez_dir_override() -> str | None:
    try:
        p = os.path.join(_local_state_dir(), "tez_dir.txt")
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                cand = f.read().strip()
            if cand and os.path.isdir(cand):
                return cand
    except OSError:
        pass
    return None


def _is_tez_root(path: str) -> bool:
    bn = os.path.basename(os.path.abspath(path)).lower()
    if bn == "tez projesi":
        return True
    if os.path.isdir(os.path.join(path, "07_Foto_ve_Videolar")):
        return True
    if (os.path.isdir(os.path.join(path, "01_Yazilim_ve_Kodlar"))
            and os.path.isdir(os.path.join(path, "02_Yapay_Zeka_ve_Veri_Seti"))):
        return True
    return False


_SKIP_SCAN_DIRS = {
    "windows", "program files", "program files (x86)", "programdata", "appdata",
    "$recycle.bin", "system volume information", "recovery", "perflogs",
    "tasinabilir_python", "_eski_referanslar", "__pycache__", ".git",
    "node_modules", ".pio", "models",
}


def _scan_dir_for_tez(root: str, max_depth: int) -> str | None:
    if not root or not os.path.isdir(root):
        return None
    if _is_tez_root(root):
        return os.path.abspath(root)
    if max_depth <= 0:
        return None
    try:
        entries = list(os.scandir(root))
    except OSError:
        return None
    subdirs = []
    for ent in entries:
        if not ent.is_dir(follow_symlinks=False):
            continue
        low = ent.name.lower()
        if low in _SKIP_SCAN_DIRS or low.startswith("."):
            continue
        if _is_tez_root(ent.path):
            return os.path.abspath(ent.path)
        subdirs.append((0 if any(k in low for k in ("drive", "google", "paylas", "shared", "tez", "desktop", "masaustu", "document", "belge", "onedrive")) else 1, ent.path))
    subdirs.sort(key=lambda x: x[0])
    for _, sub in subdirs:
        hit = _scan_dir_for_tez(sub, max_depth - 1)
        if hit:
            return hit
    return None


def find_tez_dir(start_path: str | None = None) -> str | None:
    """Bu bilgisayarda proje/Drive klasörü nerede duruyorsa onu otomatik bulur (sabit ad/harf varsaymaz)."""
    env_dir = os.environ.get("LAZER_TARET_TEZ_DIR", "").strip()
    if env_dir and os.path.isdir(env_dir):
        return os.path.abspath(env_dir)

    # 1) Öncelik: Çalıştırılan dosyanın kendi üst klasör ağacı (herhangi bir derinlikte/isimde Drive/PC yolu)
    anchor = os.path.abspath(start_path or __file__)
    cur = anchor if os.path.isdir(anchor) else os.path.dirname(anchor)
    for _ in range(20):
        if _is_tez_root(cur):
            return cur
        parent = os.path.dirname(cur)
        if not parent or parent == cur:
            break
        cur = parent

    # 2) Daha önce bu PC'de bulunmuş veya seçilmiş yol varsa kullan
    saved = get_tez_dir_override()
    if saved:
        return saved

    # 3) Mevcut Windows kullanıcısının tüm olası klasörleri (Masaüstü, Belgeler, OneDrive, Drive vb. - 3 seviye)
    home = os.path.expanduser("~")
    if home and os.path.isdir(home):
        hit = _scan_dir_for_tez(home, max_depth=3)
        if hit:
            return hit

    # 4) Tüm bağlı sürücüler (C:-Z:, 2 seviye tarama; 'users' zaten adım 3'te tarandı)
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        drv = f"{letter}:\\"
        if not os.path.isdir(drv):
            continue
        try:
            drv_entries = list(os.scandir(drv))
        except OSError:
            continue
        if _is_tez_root(drv):
            return drv
        for ent in drv_entries:
            if not ent.is_dir(follow_symlinks=False):
                continue
            low = ent.name.lower()
            if low in _SKIP_SCAN_DIRS or low == "users" or low.startswith("."):
                continue
            hit = _scan_dir_for_tez(ent.path, max_depth=1)
            if hit:
                return hit
    return None


def _nvidia_smi_executables() -> list[str]:
    win = os.environ.get("SystemRoot", r"C:\Windows")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    return [
        "nvidia-smi",
        os.path.join(win, "System32", "nvidia-smi.exe"),
        os.path.join(pf, "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe"),
    ]


def _torch_has_cuda(site_packages: str | None = None) -> bool:
    cands = []
    if site_packages:
        cands.append(os.path.join(site_packages, "torch", "version.py"))
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cands.append(os.path.join(base_dir, "tasinabilir_python", "Lib", "site-packages", "torch", "version.py"))
    for ver_py in cands:
        if os.path.isfile(ver_py):
            try:
                with open(ver_py, encoding="utf-8", errors="ignore") as vf:
                    txt = vf.read()
                return ("+cu" in txt) or ("cuda = " in txt and "cuda = None" not in txt)
            except OSError:
                pass
    return True


def detect_gpu_name(site_packages: str | None = None) -> str:
    """Takılı NVIDIA GPU adını döndürür (ör. RTX 4050/4060); yoksa 'CPU'."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    for exe in _nvidia_smi_executables():
        try:
            out = subprocess.check_output(
                [exe, "--query-gpu=name", "--format=csv,noheader"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
                creationflags=flags,
            ).strip().splitlines()
            if out and out[0].strip():
                if _torch_has_cuda(site_packages):
                    return out[0].strip()
                return "CPU"
        except Exception:
            continue
    return "CPU"


def format_gpu_short(gpu_name: str | None = None, site_packages: str | None = None) -> str:
    """Uzun NVIDIA adından kısa gösterim üretir (ör. 'RTX 4050', 'RTX 4060', 'CPU')."""
    name = (gpu_name if gpu_name is not None else detect_gpu_name(site_packages)).strip()
    if not name or "CPU" in name.upper():
        return "CPU"
    short = name.replace("NVIDIA GeForce ", "").replace("NVIDIA ", "").replace(" Laptop GPU", "").strip()
    return short or "CUDA GPU"


def safe_ascii_cache_base() -> str:
    """Türkçe kullanıcı adları ve kesme işaretlerinden arınmış yazılabilir önbellek kökünü seçer."""
    candidates = [
        os.environ.get("LOCALAPPDATA", ""),
        tempfile.gettempdir(),
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "AppData", "Local"),
        os.environ.get("ProgramData", r"C:\ProgramData"),
    ]
    for cand in candidates:
        if not cand or not cand.isascii() or "'" in cand:
            continue
        try:
            os.makedirs(cand, exist_ok=True)
            test_dir = os.path.join(cand, "LazerTaret_CacheProbe")
            os.makedirs(test_dir, exist_ok=True)
            os.rmdir(test_dir)
            return cand
        except OSError:
            continue
    return tempfile.gettempdir()


def is_local_ntfs_ascii(path: str) -> bool:
    """Yolun yerel sabit NTFS SSD üzerinde ve temiz ASCII karakterlerde olup olmadığını kontrol eder."""
    if not path:
        return False
    ap = os.path.abspath(path)
    if not ap.isascii() or "'" in ap or "drive" in ap.lower():
        return False
    if os.name == "nt":
        drv, _ = os.path.splitdrive(ap)
        if not drv or len(drv) < 2:
            return False
        root = drv + "\\"
        try:
            k32 = ctypes.windll.kernel32
            if k32.GetDriveTypeW(root) != 3:
                return False
            vol = ctypes.create_unicode_buffer(256)
            fs = ctypes.create_unicode_buffer(64)
            if not k32.GetVolumeInformationW(root, vol, 256, None, None, None, fs, 64):
                return False
            if fs.value.upper() not in ("NTFS", "REFS"):
                return False
            if "google" in vol.value.lower() or "drive" in vol.value.lower():
                return False
        except Exception:
            return False
    return True


def ensure_local_py_runtime(py_dir: str, exe_name: str = "python.exe") -> str:
    """Google Drive sanal dosya sisteminde Windows Kamera/FrameServer engelini aşmak için
    yalnızca ~6 MB Python çekirdek dosyalarını yerel NTFS SSD önbelleğine bağlar."""
    src_exe = os.path.join(py_dir, exe_name)
    if not os.path.isfile(src_exe):
        return sys.executable
    if is_local_ntfs_ascii(py_dir):
        return src_exe

    boot_dir = os.path.join(safe_ascii_cache_base(), "LazerTaret_PyBoot")
    try:
        os.makedirs(boot_dir, exist_ok=True)
        for name in os.listdir(py_dir):
            low = name.lower()
            if not (low.endswith(".exe") or low.endswith(".dll")):
                continue
            sp = os.path.join(py_dir, name)
            dp = os.path.join(boot_dir, name)
            if not os.path.isfile(sp):
                continue
            if not os.path.isfile(dp) or os.path.getsize(dp) != os.path.getsize(sp):
                shutil.copy2(sp, dp)

        abs_py = os.path.abspath(py_dir)
        pth_lines = [
            ".",
            os.path.join(abs_py, "DLLs"),
            os.path.join(abs_py, "Lib"),
            os.path.join(abs_py, "Lib", "site-packages"),
            "import site",
        ]
        pth_txt = "\r\n".join(pth_lines) + "\r\n"
        for pth_name in ("python311._pth", "python._pth"):
            pth_path = os.path.join(boot_dir, pth_name)
            cur = ""
            if os.path.isfile(pth_path):
                try:
                    with open(pth_path, "r", encoding="utf-8", errors="ignore") as f:
                        cur = f.read()
                except OSError:
                    cur = ""
            if cur != pth_txt:
                with open(pth_path, "w", encoding="utf-8", newline="") as f:
                    f.write(pth_txt)

        dst_exe = os.path.join(boot_dir, exe_name)
        if os.path.isfile(dst_exe):
            return dst_exe
    except Exception:
        pass
    return src_exe


def ensure_local_ffmpeg(ffmpeg_exe: str | None) -> str | None:
    """ffmpeg.exe Google Drive veya Türkçe/kesmeli yoldaysa yerel NTFS SSD önbelleğine kopyalar."""
    if not ffmpeg_exe or not os.path.isfile(ffmpeg_exe):
        return ffmpeg_exe
    if is_local_ntfs_ascii(os.path.dirname(ffmpeg_exe)):
        return ffmpeg_exe
    cache_dir = os.path.join(safe_ascii_cache_base(), "LazerTaret_FFmpeg")
    dst = os.path.join(cache_dir, os.path.basename(ffmpeg_exe))
    try:
        os.makedirs(cache_dir, exist_ok=True)
        if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(ffmpeg_exe):
            shutil.copy2(ffmpeg_exe, dst)
        if os.path.isfile(dst):
            return dst
    except Exception:
        pass
    return ffmpeg_exe

