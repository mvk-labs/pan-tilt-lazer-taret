"""Lazer Taret — Masaüstü Video Test & Eski/Yeni Kıyaslama Uygulaması (GUI).

Kullanım:
  - `python software/kontrol_paneli.py` üzerinden "Hazır Video Testi (.mp4)" bölümünü aç
    veya doğrudan `python software/lazer_taret/video_test_gui.py` ile çalıştır.
  - Dosya gezgininden test etmek istediğin videoyu (ve istersen kıyaslanacak eski videoyu) seç.
"""

import ctypes
import collections
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
for _p in (_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from taret.config import (
    detect_gpu_name,
    ensure_local_ffmpeg,
    ensure_local_py_runtime,
    find_tez_dir as _shared_find_tez_dir,
    format_gpu_short,
    load_config,
    safe_ascii_cache_base,
    save_tez_dir_override,
)


def _enable_hidpi():
    """Windows ekran ölçeklemesinde (%125/%150) bulanık bitmap büyütmeyi kapatır."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def _setup_tcl_tk():
    """Taşınabilir Python ve Türkçe/kesme işaretli Google Drive yollarında Tkinter'in sorunsuz açılmasını sağlar."""
    py_dir = os.path.dirname(os.path.abspath(sys.executable))
    candidates = [
        os.path.join(py_dir, "tcl"),
        os.path.join(_ROOT, "tasinabilir_python", "tcl"),
        os.path.join(sys.base_prefix, "tcl"),
    ]
    tcl_base = None
    for c in candidates:
        if os.path.isfile(os.path.join(c, "tcl8.6", "init.tcl")) and os.path.isfile(os.path.join(c, "tk8.6", "tk.tcl")):
            tcl_base = c
            break
    if not tcl_base:
        return

    # Google Drive yolunda Türkçe harf / kesme işareti (Drive'ım, BİZİM...) varsa Tcl 8.6 için temiz ASCII önbellek kullan
    needs_ascii_cache = any((ord(ch) > 127 or ch == "'") for ch in tcl_base)
    if needs_ascii_cache:
        cache_root = os.path.join(safe_ascii_cache_base(), "LazerTaret_Tcl86")
        if not (os.path.isfile(os.path.join(cache_root, "tcl8.6", "init.tcl")) and
                os.path.isfile(os.path.join(cache_root, "tk8.6", "tk.tcl"))):
            os.makedirs(cache_root, exist_ok=True)
            for sub in ("tcl8.6", "tk8.6"):
                dst = os.path.join(cache_root, sub)
                if os.path.isdir(dst):
                    shutil.rmtree(dst, ignore_errors=True)
                shutil.copytree(os.path.join(tcl_base, sub), dst)
        tcl_base = cache_root

    os.environ["TCL_LIBRARY"] = os.path.join(tcl_base, "tcl8.6")
    os.environ["TK_LIBRARY"] = os.path.join(tcl_base, "tk8.6")


_enable_hidpi()
_setup_tcl_tk()

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

for _p in (_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cv2
import numpy as np
from PIL import Image, ImageTk

from taret.controller import CameraGeometry, LaserOffsetCalculator
from taret.decision import TacticalDecisionEngine
from taret.detector import Detector, IdentityRecognizer, TargetSelector, ThreatAnalyzer
from main import draw_overlay


# --- Tema Renkleri (Koyu Taktik Arayüz) ---
BG_DARK = "#0f141e"
BG_PANEL = "#161d2b"
BG_CARD = "#1d2638"
BG_INPUT = "#111722"
FG_TEXT = "#e6edf7"
FG_MUTED = "#8b9ab5"
ACCENT_GREEN = "#10b981"
ACCENT_GREEN_H = "#059669"
ACCENT_BLUE = "#3b82f6"
ACCENT_BLUE_H = "#2563eb"
ACCENT_AMBER = "#f59e0b"
ACCENT_RED = "#ef4444"
ACCENT_CYAN = "#06b6d4"
BORDER_COL = "#263248"


def find_tez_dir():
    return _shared_find_tez_dir(_ROOT)


def find_matching_old_normal(video_path, tez_dir):
    if not video_path:
        return None
    base = os.path.basename(video_path)
    if not base.lower().startswith("ham_"):
        return None
    norm_name = "normal_" + base[4:]
    parent = os.path.dirname(os.path.abspath(video_path))
    candidates = [
        os.path.join(os.path.dirname(parent), "Normal_Videolar", norm_name),
        os.path.join(os.path.expanduser("~"), "Videos", "Lazer_Taret_Arsiv", "Normal_Videolar", norm_name),
    ]
    if tez_dir:
        candidates.insert(1, os.path.join(tez_dir, "07_Foto_ve_Videolar", "Normal_Videolar", norm_name))
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def probe_video_info(path):
    """Video çözünürlük, FPS, süre ve dosya boyutunu okur."""
    try:
        mb = os.path.getsize(path) / (1024 * 1024)
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return f"{mb:.1f} MB"
        fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 20.0)
        cnt = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        sec = cnt / max(1.0, fps)
        mins, rem = divmod(int(round(sec)), 60)
        return f"{fw}x{fh}  |  {mins}:{rem:02d} ({cnt} kare)  |  {mb:.1f} MB"
    except Exception:
        return ""


def transcode_h264(raw_path, dst_path):
    try:
        import imageio_ffmpeg
        ffmpeg = ensure_local_ffmpeg(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        shutil.copy2(raw_path, dst_path)
        return False

    tmp_h264 = raw_path + "_h264.mp4"
    cmd = [
        ffmpeg, "-y", "-i", raw_path,
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        tmp_h264,
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
    if p.returncode == 0 and os.path.isfile(tmp_h264):
        shutil.move(tmp_h264, dst_path)
        return True
    shutil.copy2(raw_path, dst_path)
    return False


def make_side_by_side(old_frame, new_frame, t_sec, out_w=1280, out_h=360):
    hw = out_w // 2
    l = cv2.resize(old_frame, (hw, out_h))
    r = cv2.resize(new_frame, (hw, out_h))
    cv2.rectangle(l, (0, out_h - 32), (hw, out_h), (15, 15, 25), -1)
    cv2.rectangle(r, (0, out_h - 32), (hw, out_h), (15, 15, 25), -1)
    cv2.putText(l, f"ESKI VIDEO   t={t_sec:.1f}s", (12, out_h - 9),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (80, 110, 255), 2, cv2.LINE_AA)
    cv2.putText(r, f"YENI GUNCEL SISTEM   t={t_sec:.1f}s", (12, out_h - 9),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 120), 2, cv2.LINE_AA)
    return np.hstack([l, r])


class VideoTestStudioApp:
    def __init__(self, parent, initial_video="", embedded=False, ui_scale=None,
                 on_back=None, on_launch_3d=None, on_stop_3d=None,
                 left_host=None, right_host=None, bg_left=None):
        self.container = parent
        self.root = parent.winfo_toplevel()
        self.embedded = bool(embedded)
        self._on_back = on_back
        self._on_launch_3d = on_launch_3d
        self._on_stop_3d = on_stop_3d
        self._left_host = left_host
        self._right_host = right_host
        self._panel_bg = bg_left or BG_PANEL
        self._ext_3d_proc = None
        self._sync_3d_srv = None
        self._sync_3d_lock = threading.Lock()
        self._last_sync_ctx = None
        self._view_mode = "2d"
        self._active_3d_url = None
        self._wv2_dock_proc = None
        self._wv2_pop_proc = None

        if not self.embedded:
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LazerTaret.VideoTestStudio.v1")
            except Exception:
                pass
            self.root.title("Lazer Taret — Video Test & Kıyaslama Uygulaması")
            try:
                dpi = float(self.root.winfo_fpixels("1i") or 96.0)
                self.root.tk.call("tk", "scaling", dpi / 72.0)
            except Exception:
                dpi = 96.0
            self._ui_scale = max(1.0, min(1.8, dpi / 96.0))
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            ww = min(sw - 60, int(round(1260 * self._ui_scale)))
            wh = min(sh - 95, int(round(720 * self._ui_scale)))
            self.root.geometry(f"{ww}x{wh}+{max(10, (sw - ww)//2)}+{max(8, (sh - wh - 40)//2)}")
            self.root.minsize(min(sw - 80, int(round(1040 * self._ui_scale))),
                              min(sh - 110, int(round(620 * self._ui_scale))))
            self.root.configure(bg=BG_DARK)

            ico_path = os.path.join(_HERE, "assets", "taret_app.ico")
            if os.path.isfile(ico_path):
                try:
                    self.root.iconbitmap(ico_path)
                except Exception:
                    pass
        else:
            if ui_scale is not None:
                self._ui_scale = float(ui_scale)
            else:
                try:
                    self._ui_scale = max(1.0, min(1.8, float(self.root.winfo_fpixels("1i") or 96.0) / 96.0))
                except Exception:
                    self._ui_scale = 1.0
            self.container.configure(bg=BG_DARK)

        self.tez_dir = find_tez_dir()
        self.cfg = load_config(os.path.join(_HERE, "config.json"))
        _local_arc_ham = os.path.join(os.path.expanduser("~"), "Videos", "Lazer_Taret_Arsiv", "Ham_Videolar")
        self.default_browse_dir = (
            os.path.join(self.tez_dir, "07_Foto_ve_Videolar", "Ham_Videolar")
            if (self.tez_dir and os.path.isdir(os.path.join(self.tez_dir, "07_Foto_ve_Videolar", "Ham_Videolar")))
            else (_local_arc_ham if os.path.isdir(_local_arc_ham) else os.path.join(os.path.expanduser("~"), "Videos"))
        )
        fb_out = os.path.join(_HERE, "test_ciktilari")
        cand_out = (
            os.path.join(self.tez_dir, "07_Foto_ve_Videolar", "Hazir_Video_Test_Ciktilari")
            if self.tez_dir else fb_out
        )
        try:
            os.makedirs(cand_out, exist_ok=True)
            self.default_out_dir = cand_out
        except OSError:
            os.makedirs(fb_out, exist_ok=True)
            self.default_out_dir = fb_out

        # Önbellekli modeller
        self._det = None
        self._rec = None
        self._model_lock = threading.Lock()

        # Çalışma durumu
        self._worker = None
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._frame_lock = threading.Lock()
        self._latest_bgr = None
        self._latest_disp_bgr = None
        self._photo_ref = None
        self._selected_video = ""
        self._compare_video = ""
        self._last_saved_video = ""
        self._pending_seek_pct = None
        self._sync_static_cam = False
        self._sync_dirty = False
        self._last_gui_cmd_ts = 0.0
        self._sync_poll_busy = False
        self._ui_tick_n = 0
        self._ui_q = queue.Queue()

        # Canlı metrikler
        self._metrics = {
            "idx": 0, "total": 0, "fps": 0.0, "eta": 0.0,
            "admin": 0, "yabanci": 0,
            "admin_max": 0.0,
            "laser": 0, "laser_dost": 0,
            "risk_y": 0.0, "risk_d": 0.0,
            "status": "Hazır — Soldan 'Video Seç (Dosya Gezgini)' butonuna tıklayıp videonu seç.",
            "done": False, "running": False, "saved_path": "",
        }

        # Ayar değişkenleri (Varsayılan: Hiçbir seçenek önceden işaretli değil; kullanıcı isterse seçer)
        self.var_sbs = tk.BooleanVar(value=False)
        self.var_save_hud = tk.BooleanVar(value=False)
        self.var_save_cmp = tk.BooleanVar(value=False)
        self.var_save_jpg = tk.BooleanVar(value=False)
        self.var_auto_open = tk.BooleanVar(value=False)
        self.var_out_dir = tk.StringVar(value=self.default_out_dir)
        self.var_speed = tk.DoubleVar(value=1.0)
        self._play_speed = 1.0
        self.var_friend_mode = tk.StringVar(value="admin")
        self._friend_mode = "admin"
        self.var_laser_mode = tk.StringVar(value="gate")
        self._laser_mode = "gate"
        self.var_target_part = tk.StringVar(value=str(self.cfg["targeting"].get("target_part", "chest")))
        self._target_part = self.var_target_part.get()
        self.var_show_skel = tk.BooleanVar(value=bool(self.cfg["targeting"].get("show_skeleton", True)))
        self._show_skeleton = self.var_show_skel.get()
        self.var_static_cam = tk.BooleanVar(value=False)

        self._build_style()
        self._build_ui()

        if initial_video and os.path.isfile(initial_video):
            self._set_main_video(initial_video)

        if not self.embedded:
            self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(40, self._ui_tick)

    def _post_ui(self, fn):
        try:
            self._ui_q.put_nowait(fn)
        except Exception:
            pass

    def _px(self, v):
        return max(1, int(round(v * self._ui_scale)))

    def _build_style(self):
        style = ttk.Style(self.root)
        if not self.embedded:
            try:
                style.theme_use("clam")
            except Exception:
                pass
        style.configure(
            "Green.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT_GREEN,
            bordercolor=BORDER_COL,
            lightcolor=ACCENT_GREEN,
            darkcolor=ACCENT_GREEN,
            thickness=self._px(14),
        )

    def _build_ui(self):
        is_split = (self._left_host is not None and self._right_host is not None)
        lbg = self._panel_bg if is_split else BG_PANEL

        # --- ÜST BAŞLIK ÇUBUĞU (Yalnızca tek başına açılışta veya geri dönüşlü tam sayfa modda) ---
        if not is_split:
            if not self.embedded:
                top = tk.Frame(self.container, bg=BG_PANEL, height=self._px(58), highlightthickness=1, highlightbackground=BORDER_COL)
                top.pack(fill="x", side="top")
                top.pack_propagate(False)

                tk.Label(
                    top, text="LAZER TARET  |  KAYITLI VİDEO TEST & KIYASLAMA",
                    bg=BG_PANEL, fg=FG_TEXT, font=("Segoe UI", 13, "bold"),
                ).pack(side="left", padx=self._px(18))

                arc_name = os.path.basename(self.cfg["identity"].get("arcface_model", "w600k_r50.onnx"))
                sp = os.path.join(_ROOT, "tasinabilir_python", "Lib", "site-packages")
                short_gpu = format_gpu_short(detect_gpu_name(sp))
                if short_gpu != "CPU":
                    gpu_txt, gpu_fg = f"GPU: {short_gpu} (CUDA)", ACCENT_GREEN
                else:
                    gpu_txt, gpu_fg = "CPU Modu", ACCENT_AMBER
                tk.Label(
                    top, text=gpu_txt, bg="#1e293b", fg=gpu_fg,
                    font=("Segoe UI", 9, "bold"), padx=self._px(10), pady=self._px(4),
                ).pack(side="right", padx=(self._px(4), self._px(14)))
                badge_txt = f"{self.cfg['detector']['model']} + {arc_name} (esik={self.cfg['identity']['verify_threshold']:.2f})"
                tk.Label(
                    top, text=badge_txt, bg="#1e293b", fg="#38bdf8",
                    font=("Segoe UI", 9, "bold"), padx=self._px(10), pady=self._px(4),
                ).pack(side="right", padx=self._px(4))
            elif self._on_back is not None:
                subbar = tk.Frame(self.container, bg=BG_DARK)
                subbar.pack(fill="x", padx=self._px(14), pady=(self._px(8), 0))
                tk.Button(
                    subbar, text="← Kontrol Merkezine Dön", command=self._on_back,
                    bg=BG_CARD, fg="#93c5fd", activebackground=BORDER_COL, activeforeground="#ffffff",
                    relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
                    padx=self._px(12), pady=self._px(5), cursor="hand2",
                ).pack(side="left")
                arc_name = os.path.basename(self.cfg["identity"].get("arcface_model", "w600k_r50.onnx"))
                tk.Label(
                    subbar,
                    text=f"Kayıtlı Videoyu Güncel Sistemle Test Et & Kaydet  ({self.cfg['detector']['model']} + {arc_name})",
                    bg=BG_DARK, fg=FG_MUTED, font=("Segoe UI", 9),
                ).pack(side="left", padx=self._px(12))

        if is_split:
            left = self._left_host
            right = self._right_host
        else:
            body = tk.Frame(self.container, bg=BG_DARK)
            body.pack(fill="both", expand=True, padx=self._px(10), pady=self._px(10))
            left = tk.Frame(body, bg=BG_PANEL, width=self._px(365), highlightthickness=1, highlightbackground=BORDER_COL)
            left.pack(side="left", fill="y", padx=(0, self._px(10)))
            left.pack_propagate(False)
            right = tk.Frame(body, bg=BG_DARK)
            right.pack(side="right", fill="both", expand=True)

        pad_x = self._px(2 if is_split else 12)
        wrap_w = self._px(365 if is_split else 326)

        # 1) VİDEO SEÇİMİ
        sec1 = tk.Frame(left, bg=lbg)
        sec1.pack(fill="x", padx=pad_x, pady=(self._px(2 if is_split else 7), self._px(4)))
        if not is_split:
            tk.Label(sec1, text="1. TEST EDİLECEK VİDEO", bg=lbg, fg=FG_TEXT,
                     font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, self._px(3)))

        tk.Button(
            sec1, text="📂  Video Seç (Dosya Gezgini)...", command=self._pick_main_video,
            bg=ACCENT_BLUE, fg="#ffffff", activebackground=ACCENT_BLUE_H, activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 9 if is_split else 10, "bold"), pady=self._px(5), cursor="hand2",
        ).pack(fill="x")

        self.lbl_main_vid = tk.Label(
            sec1, text="Henüz video seçilmedi.", bg=BG_CARD, fg=FG_MUTED,
            font=("Segoe UI", 8 if is_split else 9), anchor="w", justify="left", wraplength=wrap_w,
            padx=self._px(8), pady=self._px(4),
            highlightthickness=1, highlightbackground=BORDER_COL,
        )
        self.lbl_main_vid.pack(fill="x", pady=(self._px(4), 0))

        # 2) KAYIT AYARLARI & KLASÖR SEÇİMİ (2x2 sade ızgara)
        sec2 = tk.Frame(left, bg=lbg)
        sec2.pack(fill="x", padx=pad_x, pady=(self._px(2), self._px(3)))
        chk_opts = dict(bg=lbg, fg=FG_TEXT, selectcolor=BG_INPUT,
                        activebackground=lbg, activeforeground=FG_TEXT,
                        font=("Segoe UI", 8 if is_split else 9), anchor="w", cursor="hand2")
        chk_grid = tk.Frame(sec2, bg=lbg)
        chk_grid.pack(fill="x")
        chk_grid.columnconfigure(0, weight=1)
        chk_grid.columnconfigure(1, weight=1)
        tk.Checkbutton(chk_grid, text="Videoyu kaydet (.mp4)", variable=self.var_save_hud, **chk_opts).grid(row=0, column=0, sticky="w")
        tk.Checkbutton(chk_grid, text="3 kare özet (.jpg)", variable=self.var_save_jpg, **chk_opts).grid(row=0, column=1, sticky="w")
        tk.Checkbutton(chk_grid, text="Bitince otomatik aç", variable=self.var_auto_open, **chk_opts).grid(row=1, column=0, sticky="w")
        tk.Checkbutton(chk_grid, text="Eski video kıyasla", variable=self.var_sbs, command=self._toggle_cmp_panel, **chk_opts).grid(row=1, column=1, sticky="w")

        self.cmp_box = tk.Frame(sec2, bg=lbg)
        row_c = tk.Frame(self.cmp_box, bg=lbg)
        row_c.pack(fill="x", pady=(self._px(2), 0))
        tk.Button(
            row_c, text="Eski Video Seç...", command=self._pick_compare_video,
            bg=BG_CARD, fg="#93c5fd", activebackground=BORDER_COL, activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 8, "bold"), pady=self._px(2), cursor="hand2",
        ).pack(side="left", fill="x", expand=True, padx=(0, self._px(4)))
        tk.Button(
            row_c, text="Kaldır", command=self._clear_compare_video,
            bg=BG_CARD, fg="#fca5a5", activebackground=BORDER_COL, activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 8, "bold"), padx=self._px(8), pady=self._px(2), cursor="hand2",
        ).pack(side="right")
        tk.Checkbutton(self.cmp_box, text="Kıyaslama videosunu kaydet (.mp4)", variable=self.var_save_cmp, **chk_opts).pack(fill="x", pady=(self._px(1), 0))
        self.lbl_cmp_vid = tk.Label(
            self.cmp_box, text="Eski video seçilmedi.", bg=BG_CARD, fg=FG_MUTED,
            font=("Segoe UI", 8), anchor="w", justify="left", wraplength=wrap_w,
            padx=self._px(6), pady=self._px(2), highlightthickness=1, highlightbackground=BORDER_COL,
        )
        self.lbl_cmp_vid.pack(fill="x", pady=(self._px(2), 0))

        dir_row = tk.Frame(sec2, bg=lbg)
        dir_row.pack(fill="x", pady=(self._px(3), 0))
        tk.Label(dir_row, text="Kayıt:", bg=lbg, fg=FG_MUTED, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, self._px(4)))
        tk.Label(
            dir_row, textvariable=self.var_out_dir, bg=BG_INPUT, fg=FG_MUTED,
            font=("Consolas", 8), anchor="w",
        ).pack(side="left", fill="x", expand=True, padx=(0, self._px(4)))
        tk.Button(
            dir_row, text="Seç", command=self._choose_out_dir,
            bg=BG_CARD, fg=FG_TEXT, relief="flat", font=("Segoe UI", 8, "bold"),
            padx=self._px(8), pady=self._px(1), cursor="hand2",
        ).pack(side="right")

        # 3) OYNATMA HIZI & DOST/HEDEF MODU SEÇENEKLERİ
        sec_spd = tk.Frame(left, bg=lbg)
        sec_spd.pack(fill="x", padx=pad_x, pady=(self._px(3), self._px(2)))
        tk.Label(sec_spd, text="Oynatma Hızı:", bg=lbg, fg=FG_MUTED,
                 font=("Segoe UI", 8 if is_split else 9, "bold")).pack(side="left", padx=(0, self._px(6)))
        spd_pill = dict(
            variable=self.var_speed, command=self._on_speed_change,
            indicatoron=0, bg=BG_CARD, fg=FG_TEXT, selectcolor=ACCENT_BLUE,
            activebackground=ACCENT_BLUE, activeforeground="#ffffff",
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_COL,
            font=("Segoe UI", 8, "bold"), padx=self._px(8), pady=self._px(2), cursor="hand2",
        )
        for lbl_s, val_s in (("0.5×", 0.5), ("1×", 1.0), ("2×", 2.0), ("Maks", 0.0)):
            tk.Radiobutton(sec_spd, text=lbl_s, value=val_s, **spd_pill).pack(side="left", padx=(0, self._px(4)))

        sec_fr = tk.Frame(left, bg=lbg)
        sec_fr.pack(fill="x", padx=pad_x, pady=(self._px(1), self._px(2)))
        tk.Label(sec_fr, text="Dost Modu:  ", bg=lbg, fg=FG_MUTED,
                 font=("Segoe UI", 8 if is_split else 9, "bold")).pack(side="left", padx=(0, self._px(4)))
        fr_pill = dict(
            variable=self.var_friend_mode, command=self._on_friend_mode_change,
            indicatoron=0, bg=BG_CARD, fg=FG_TEXT, selectcolor="#0284c7",
            activebackground="#0284c7", activeforeground="#ffffff",
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_COL,
            font=("Segoe UI", 8, "bold"), padx=self._px(7), pady=self._px(2), cursor="hand2",
        )
        for lbl_f, val_f in (("ADMIN", "admin"), ("Herkes Hedef", "none")):
            tk.Radiobutton(sec_fr, text=lbl_f, value=val_f, **fr_pill).pack(side="left", padx=(0, self._px(4)))

        sec_laz = tk.Frame(left, bg=lbg)
        sec_laz.pack(fill="x", padx=pad_x, pady=(self._px(1), self._px(2)))
        tk.Label(sec_laz, text="Lazer Modu: ", bg=lbg, fg=FG_MUTED,
                 font=("Segoe UI", 8 if is_split else 9, "bold")).pack(side="left", padx=(0, self._px(4)))
        laz_pill = dict(
            variable=self.var_laser_mode, command=self._on_laser_mode_change,
            indicatoron=0, bg=BG_CARD, fg=FG_TEXT, selectcolor="#b91c1c",
            activebackground="#dc2626", activeforeground="#ffffff",
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_COL,
            font=("Segoe UI", 8, "bold"), padx=self._px(7), pady=self._px(2), cursor="hand2",
        )
        for lbl_l, val_l in (("Oto (Risk≥50)", "gate"), ("Her Yabancı", "always"), ("Kapalı", "off")):
            tk.Radiobutton(sec_laz, text=lbl_l, value=val_l, **laz_pill).pack(side="left", padx=(0, self._px(4)))

        sec_tact = tk.Frame(left, bg=lbg)
        sec_tact.pack(fill="x", padx=pad_x, pady=(self._px(1), self._px(3)))
        self._sec_tact = sec_tact
        tk.Label(sec_tact, text="Hedef Bölge:", bg=lbg, fg=FG_MUTED,
                 font=("Segoe UI", 8 if is_split else 9, "bold")).pack(side="left", padx=(0, self._px(4)))
        tp_pill = dict(
            variable=self.var_target_part, command=self._on_target_part_change,
            indicatoron=0, bg=BG_CARD, fg=FG_TEXT, selectcolor="#0369a1",
            activebackground="#0284c7", activeforeground="#ffffff",
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_COL,
            font=("Segoe UI", 8, "bold"), padx=self._px(6), pady=self._px(2), cursor="hand2",
        )
        for lbl_p, val_p in (("Gövde", "chest"), ("Kafa", "head")):
            tk.Radiobutton(sec_tact, text=lbl_p, value=val_p, **tp_pill).pack(side="left", padx=(0, self._px(3)))

        tog_opts = dict(
            indicatoron=0, bg=BG_CARD, fg=FG_MUTED, selectcolor="#0f766e",
            activebackground="#115e59", activeforeground="#ffffff",
            relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_COL,
            font=("Segoe UI", 8, "bold"), padx=self._px(6), pady=self._px(2), cursor="hand2",
        )
        self.chk_skel_pill = tk.Checkbutton(
            sec_tact, text="İskelet", variable=self.var_show_skel,
            command=self._on_skeleton_toggle, **tog_opts,
        )
        self.chk_skel_pill.pack(side="left", padx=(self._px(5), self._px(3)))
        self.chk_static_pill = tk.Checkbutton(
            sec_tact, text="Sabit Kam", variable=self.var_static_cam,
            command=self._on_static_cam_toggle, **tog_opts,
        )
        self.chk_static_pill.pack(side="left", padx=(0, self._px(2)))

        # 4) ANA İŞLEM & KONTROL BUTONLARI (2D Test + 3D Stüdyo Tek Yerde!)
        sec3 = tk.Frame(left, bg=lbg)
        sec3.pack(side="bottom", fill="x", padx=pad_x, pady=(self._px(3), self._px(2 if is_split else 8)))

        row_launch = tk.Frame(sec3, bg=lbg)
        row_launch.pack(fill="x", pady=(0, self._px(4)))
        row_launch.columnconfigure(0, weight=1)
        row_launch.columnconfigure(1, weight=1)
        self.btn_start = tk.Button(
            row_launch, text="▶  2D Test", command=self.start_test,
            bg=ACCENT_GREEN, fg="#041510", activebackground=ACCENT_GREEN_H, activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 9 if is_split else 10, "bold"), pady=self._px(5), cursor="hand2",
        )
        self.btn_start.grid(row=0, column=0, sticky="ew", padx=(0, self._px(3)))
        self.btn_3d_web = tk.Button(
            row_launch, text="🧊  3D Stüdyo", command=self.start_3d_sim,
            bg="#7c3aed", fg="#ffffff", activebackground="#8b5cf6", activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 9 if is_split else 10, "bold"), pady=self._px(5), cursor="hand2",
        )
        self.btn_3d_web.grid(row=0, column=1, sticky="ew", padx=(self._px(3), 0))

        row_ctrl = tk.Frame(sec3, bg=lbg)
        row_ctrl.pack(fill="x")
        for c_i in range(4):
            row_ctrl.columnconfigure(c_i, weight=1)
        self.btn_pause = tk.Button(
            row_ctrl, text="⏸ Duraklat", command=self.toggle_pause, state="disabled",
            bg=ACCENT_AMBER, fg="#1c1202", relief="flat", font=("Segoe UI", 8, "bold"),
            pady=self._px(4), cursor="hand2",
        )
        self.btn_pause.grid(row=0, column=0, sticky="ew", padx=(0, self._px(3)))
        self.btn_stop = tk.Button(
            row_ctrl, text="⏹ Durdur", command=self._stop_any, state="disabled",
            bg=ACCENT_RED, fg="#ffffff", relief="flat", font=("Segoe UI", 8, "bold"),
            pady=self._px(4), cursor="hand2",
        )
        self.btn_stop.grid(row=0, column=1, sticky="ew", padx=self._px(3))
        self.btn_snap = tk.Button(
            row_ctrl, text="📸 Foto", command=self.save_snapshot, state="disabled",
            bg=BG_CARD, fg=ACCENT_CYAN, relief="flat", font=("Segoe UI", 8, "bold"),
            pady=self._px(4), cursor="hand2",
        )
        self.btn_snap.grid(row=0, column=2, sticky="ew", padx=self._px(3))
        tk.Button(
            row_ctrl, text="📂 Klasör", command=self.open_out_dir,
            bg=BG_CARD, fg=FG_TEXT, relief="flat", font=("Segoe UI", 8, "bold"),
            pady=self._px(4), cursor="hand2",
        ).grid(row=0, column=3, sticky="ew", padx=(self._px(3), 0))

        # --- SAĞ PANEL (ÜST SEKME ÇUBUĞU + 2D/3D CANLI ÖNİZLEME + METRİKLER) ---
        view_bar = tk.Frame(right, bg=BG_PANEL, highlightthickness=1, highlightbackground=BORDER_COL)
        view_bar.pack(fill="x", pady=(0, self._px(4)))
        tk.Label(
            view_bar, text="SAĞ EKRAN:", bg=BG_PANEL, fg=FG_MUTED,
            font=("Segoe UI", 8, "bold"), padx=self._px(8),
        ).pack(side="left")
        self.btn_view_2d = tk.Button(
            view_bar, text="📺  2D Kamera", command=lambda: self.switch_preview_mode("2d"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 8, "bold"), padx=self._px(10), pady=self._px(3), cursor="hand2",
        )
        self.btn_view_2d.pack(side="left", padx=(self._px(2), self._px(3)), pady=self._px(3))
        self.btn_view_3d = tk.Button(
            view_bar, text="🧊  3D Stüdyo", command=lambda: self.switch_preview_mode("3d"),
            bg=BG_CARD, fg=FG_MUTED, activebackground="#7c3aed", activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 8, "bold"), padx=self._px(10), pady=self._px(3), cursor="hand2",
        )
        self.btn_view_3d.pack(side="left", padx=self._px(3), pady=self._px(3))
        self.btn_popout_3d = tk.Button(
            view_bar, text="🗗  Ayrı Pencere", command=self.popout_3d_window, state="disabled",
            bg=BG_CARD, fg=FG_TEXT, activebackground="#334155", activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 8, "bold"), padx=self._px(9), pady=self._px(3), cursor="hand2",
        )
        self.btn_popout_3d.pack(side="right", padx=self._px(6), pady=self._px(3))

        self.preview_box = tk.Frame(right, bg="#080b11", highlightthickness=1, highlightbackground=BORDER_COL)
        self.preview_box.pack(fill="both", expand=True)
        self.lbl_video = tk.Label(
            self.preview_box,
            text="1. Soldaki  '2. HAZIR VİDEO TESTİ'  bölümünden  [ 📂 Video Seç ]  ile videonu seç.\n\n"
                 "2.  [ ▶ TESTİ BAŞLAT ]  ile burada 2D canlı test edip kaydedebilir,\n"
                 "veya  [ 🧊 3D Stüdyo (İç Ekran) ]  ile doğrudan bu ekranda 3D çalıştırabilirsin.",
            bg="#080b11", fg=FG_MUTED, font=("Segoe UI", 10 if is_split else 11), justify="center",
        )
        self.lbl_video.pack(fill="both", expand=True)
        self._view_3d_host = tk.Frame(self.preview_box, bg="#0f172a")

        # İlerleme Çubuğu
        prog_bar_frame = tk.Frame(right, bg=BG_PANEL, highlightthickness=1, highlightbackground=BORDER_COL)
        prog_bar_frame.pack(fill="x", pady=(self._px(6), self._px(5)))

        self.progress = ttk.Progressbar(prog_bar_frame, style="Green.Horizontal.TProgressbar",
                                        orient="horizontal", mode="determinate", maximum=100.0)
        self.progress.pack(fill="x", padx=self._px(10), pady=(self._px(6), self._px(3)))

        self.lbl_prog = tk.Label(
            prog_bar_frame, text="Kare: 0 / 0 (%0)  |  Hız: 0.0 FPS (1×)  |  Kalan: --",
            bg=BG_PANEL, fg=FG_TEXT, font=("Consolas", 9), anchor="w",
        )
        self.lbl_prog.pack(fill="x", padx=self._px(10), pady=(0, self._px(5)))

        # 4 Canlı İstatistik Kartı
        cards = tk.Frame(right, bg=BG_DARK)
        cards.pack(fill="x", pady=(0, self._px(5)))
        self.card_admin = self._make_card(cards, "ADMIN (YETKİLİ)", "0 kare", "#eab308")
        self.card_stranger = self._make_card(cards, "YABANCI", "0 kare", "#cbd5e1")
        self.card_laser = self._make_card(cards, "LAZER AÇIK", "0 kare (DOST: 0)", "#ef4444")
        self.card_risk = self._make_card(cards, "MAKS TEHDİT RİSKİ", "Yab: 0.0 | Dost: 0.0", "#38bdf8")

        # Alt Durum ve Oynatma Çubuğu
        bot = tk.Frame(right, bg=BG_PANEL, highlightthickness=1, highlightbackground=BORDER_COL)
        bot.pack(fill="x")
        self.lbl_status = tk.Label(
            bot, text=self._metrics["status"], bg=BG_PANEL, fg=FG_TEXT,
            font=("Segoe UI", 9), anchor="w", padx=self._px(10), pady=self._px(6),
        )
        self.lbl_status.pack(side="left", fill="x", expand=True)

        self.btn_play_last = tk.Button(
            bot, text="Kaydedilen Videoyu Oynat", command=self.play_last_video, state="disabled",
            bg=ACCENT_BLUE, fg="#ffffff", relief="flat", font=("Segoe UI", 9, "bold"),
            padx=self._px(12), pady=self._px(4), cursor="hand2",
        )
        self.btn_play_last.pack(side="right", padx=self._px(8), pady=self._px(4))

    def _make_card(self, parent, title, val, accent):
        f = tk.Frame(parent, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER_COL)
        f.pack(side="left", fill="x", expand=True, padx=4)
        tk.Frame(f, bg=accent, height=3).pack(fill="x")
        tk.Label(f, text=title, bg=BG_CARD, fg=FG_MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=10, pady=(6, 0))
        lbl = tk.Label(f, text=val, bg=BG_CARD, fg=FG_TEXT, font=("Segoe UI", 11, "bold"))
        lbl.pack(anchor="w", padx=10, pady=(2, 8))
        return lbl

    def _pick_main_video(self):
        start_dir = os.path.dirname(self._selected_video) if self._selected_video else self.default_browse_dir
        if not os.path.isdir(start_dir):
            start_dir = os.path.expanduser("~")
        p = filedialog.askopenfilename(
            title="Test Edilecek Videoyu Seç",
            initialdir=start_dir,
            filetypes=[("Video Dosyaları", "*.mp4 *.avi *.mkv *.mov"), ("Tüm Dosyalar", "*.*")],
        )
        if p:
            self._set_main_video(p)

    def _toggle_cmp_panel(self):
        if self.var_sbs.get():
            self.cmp_box.pack(fill="x", pady=(self._px(2), 0))
            if self._selected_video and not self._compare_video:
                matched = find_matching_old_normal(self._selected_video, self.tez_dir)
                if matched:
                    self._set_compare_video(matched, auto_found=True)
        else:
            self.cmp_box.pack_forget()

    def _stop_any(self):
        self.stop_test()
        self.stop_3d_sim()

    def _set_main_video(self, path):
        self._selected_video = path
        if not self.tez_dir or not os.path.isdir(self.tez_dir):
            found = _shared_find_tez_dir(path)
            if found:
                self.tez_dir = found
                save_tez_dir_override(found)
                ham_dir = os.path.join(found, "07_Foto_ve_Videolar", "Ham_Videolar")
                if os.path.isdir(ham_dir):
                    self.default_browse_dir = ham_dir
                out_cand = os.path.join(found, "07_Foto_ve_Videolar", "Hazir_Video_Test_Ciktilari")
                if self.var_out_dir.get() == self.default_out_dir:
                    os.makedirs(out_cand, exist_ok=True)
                    self.default_out_dir = out_cand
                    self.var_out_dir.set(out_cand)
        info = probe_video_info(path)
        name = os.path.basename(path)
        self.lbl_main_vid.config(text=f"{name}\n{info}", fg=FG_TEXT)
        if self.var_sbs.get():
            matched = find_matching_old_normal(path, self.tez_dir)
            if matched:
                self._set_compare_video(matched, auto_found=True)
            else:
                self._clear_compare_video()
        else:
            self._compare_video = ""
        self._metrics["status"] = f"Hazır: {name} seçildi — TESTİ BAŞLAT butonuna basabilirsin."

    def _pick_compare_video(self):
        start_dir = (
            os.path.join(self.tez_dir, "07_Foto_ve_Videolar", "Normal_Videolar")
            if (self.tez_dir and os.path.isdir(os.path.join(self.tez_dir, "07_Foto_ve_Videolar", "Normal_Videolar")))
            else (os.path.dirname(self._selected_video) if self._selected_video else self.default_browse_dir)
        )
        p = filedialog.askopenfilename(
            title="Yan Yana Kıyaslanacak Eski Videoyu Seç",
            initialdir=start_dir,
            filetypes=[("Video Dosyaları", "*.mp4 *.avi *.mkv *.mov"), ("Tüm Dosyalar", "*.*")],
        )
        if p:
            self._set_compare_video(p, auto_found=False)

    def _set_compare_video(self, path, auto_found=False):
        self._compare_video = path
        name = os.path.basename(path)
        prefix = "Otomatik eşleşti: " if auto_found else "Seçildi: "
        self.lbl_cmp_vid.config(text=f"{prefix}{name}\n(SOL: Eski Video  |  SAĞ: Güncel Sistem)", fg=ACCENT_GREEN)

    def _clear_compare_video(self):
        self._compare_video = ""
        self.lbl_cmp_vid.config(
            text="Kıyaslama videosu yok (yalnızca güncel sistem testi çalışacak).",
            fg=FG_MUTED,
        )

    def _choose_out_dir(self):
        d = filedialog.askdirectory(title="Kayıt Klasörünü Seç", initialdir=self.var_out_dir.get())
        if d:
            self.var_out_dir.set(d)

    def _on_speed_change(self):
        try:
            self._play_speed = float(self.var_speed.get())
        except Exception:
            self._play_speed = 1.0

    def _send_live_3d_cmd(self, payload: dict):
        u = self._active_3d_url
        if not u:
            return
        def _push(url=u, body=payload):
            try:
                req = urllib.request.Request(
                    url + "/api/cmd",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                urllib.request.urlopen(req, timeout=1.0).close()
            except Exception:
                pass
        threading.Thread(target=_push, daemon=True).start()

    def _sync_mode_to_3d(self, cmd: dict):
        self._last_gui_cmd_ts = time.monotonic()
        if self._metrics.get("running"):
            self._sync_dirty = True
            srv = self._sync_3d_srv
            if srv is not None:
                act = cmd.get("action")
                if act == "set_friend_mode":
                    srv.friend_mode = self._friend_mode
                elif act == "set_laser_mode":
                    srv.laser_mode = self._laser_mode
                elif act == "set_target_part":
                    srv.target_part = self._target_part
                elif act == "set_skeleton":
                    srv.show_skeleton = bool(self._show_skeleton)
                elif act == "set_static_cam":
                    srv.static_cam = bool(self._sync_static_cam)
            self._push_cached_sync_frame(paused=self._pause_evt.is_set())
        else:
            self._send_live_3d_cmd(cmd)

    def _on_friend_mode_change(self):
        fm = str(self.var_friend_mode.get() or "admin").strip().lower()
        if fm not in ("admin", "none"):
            fm = "admin"
        self._friend_mode = fm
        _, desc = self._resolve_friend_policy(self.cfg.get("identity", {}))
        self._metrics["status"] = f"Dost / Hedef modu seçildi: {desc}"
        self._sync_mode_to_3d({"action": "set_friend_mode", "mode": fm})

    def _on_laser_mode_change(self):
        lm = str(self.var_laser_mode.get() or "gate").strip().lower()
        if lm not in ("gate", "always", "off"):
            lm = "gate"
        self._laser_mode = lm
        lbl = {"gate": "Oto (Tehdit ≥50)", "always": "Oto (Her Yabancı)", "off": "Kapalı"}[lm]
        self._metrics["status"] = f"Lazer Modu: {lbl}"
        self._sync_mode_to_3d({"action": "set_laser_mode", "mode": lm})

    def _on_target_part_change(self):
        tp = "head" if str(self.var_target_part.get() or "chest").lower() == "head" else "chest"
        self._target_part = tp
        self._metrics["status"] = f"Hedef Bölgesi: {'KAFA / YÜZ' if tp == 'head' else 'GÖVDE / KALP'}"
        self._sync_mode_to_3d({"action": "set_target_part", "part": tp})

    def _on_skeleton_toggle(self):
        sk = bool(self.var_show_skel.get())
        self._show_skeleton = sk
        self._metrics["status"] = f"İskelet Çizimi: {'AÇIK' if sk else 'KAPALI'}"
        self._sync_mode_to_3d({"action": "set_skeleton", "show": sk})

    def _on_static_cam_toggle(self):
        sc = bool(self.var_static_cam.get())
        self._sync_static_cam = sc
        self._metrics["status"] = f"3D Sabit Kamera: {'AÇIK' if sc else 'KAPALI'}"
        self._sync_mode_to_3d({"action": "set_static_cam", "static_cam": sc})

    def _resolve_friend_policy(self, ic_cfg=None):
        fm = self._friend_mode
        if fm == "none":
            return [], "HERKES HEDEF"
        cfg_fc = (ic_cfg or self.cfg.get("identity", {})).get("friendly_classes", ["admin"])
        return [str(x).strip().lower() for x in cfg_fc], "DOST: ADMIN"

    @staticmethod
    def _wv2_paths():
        wv2_exe = os.path.join(_HERE, "webview2", "LazerTaret3DView.exe")
        ico_path = os.path.join(_HERE, "assets", "taret_app.ico")
        return wv2_exe, ico_path

    @staticmethod
    def _terminate_wv2_proc(proc, background: bool = True):
        if proc is None:
            return
        def _killer(p):
            pid = getattr(p, "pid", None)
            try:
                if p.poll() is None and p.stdin:
                    try:
                        p.stdin.write(b"QUIT\n")
                        p.stdin.flush()
                    except Exception:
                        pass
                try:
                    p.wait(timeout=(0.22 if background else 0.08))
                except Exception:
                    try:
                        p.terminate()
                        p.wait(timeout=0.4)
                    except Exception:
                        try:
                            p.kill()
                        except Exception:
                            pass
                if os.name == "nt" and pid and p.poll() is None:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        capture_output=True, timeout=3,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
            except Exception:
                pass
        if background:
            threading.Thread(target=_killer, args=(proc,), daemon=True).start()
        else:
            _killer(proc)

    def _spawn_or_nav_wv2(self, url: str, parent_hwnd: int = 0):
        wv2_exe, ico_path = self._wv2_paths()
        if os.name != "nt" or not os.path.isfile(wv2_exe):
            return None
        target_attr = "_wv2_dock_proc" if parent_hwnd else "_wv2_pop_proc"
        cur = getattr(self, target_attr, None)
        full_url = f"{url.rstrip('/')}/?embedded=1" if parent_hwnd else f"{url.rstrip('/')}/"
        if cur is not None and cur.poll() is None:
            try:
                if cur.stdin:
                    cur.stdin.write(f"NAV:{full_url}\n".encode("utf-8"))
                    cur.stdin.flush()
                    return cur
            except Exception:
                pass
        cmd = [
            wv2_exe,
            "--url", full_url,
            "--title", "Pan-Tilt Lazer Taret \u2014 3D Dijital \u0130kiz",
        ]
        if os.path.isfile(ico_path):
            cmd.extend(["--icon", ico_path])
        if parent_hwnd:
            cmd.extend(["--parent", str(int(parent_hwnd)), "--parent-pid", str(os.getpid())])
        kw = dict(stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if parent_hwnd:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            kw["startupinfo"] = si
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(cmd, **kw)
        setattr(self, target_attr, proc)
        return proc

    def switch_preview_mode(self, mode: str, auto_start: bool = True):
        mode = "3d" if mode == "3d" else "2d"
        if mode == "3d" and auto_start and not self._active_3d_url:
            self.start_3d_sim()
            return
        self._view_mode = mode
        if mode == "3d":
            self.btn_view_2d.config(bg=BG_CARD, fg=FG_MUTED)
            self.btn_view_3d.config(bg="#7c3aed", fg="#ffffff")
            self.lbl_video.pack_forget()
            self._view_3d_host.pack(fill="both", expand=True)
            self._view_3d_host.update_idletasks()
            if self._active_3d_url:
                try:
                    hwnd = int(self._view_3d_host.winfo_id())
                    self._spawn_or_nav_wv2(self._active_3d_url, parent_hwnd=hwnd)
                except Exception:
                    pass
        else:
            self.btn_view_2d.config(bg="#0284c7", fg="#ffffff")
            self.btn_view_3d.config(bg=BG_CARD, fg=FG_MUTED)
            self._view_3d_host.pack_forget()
            self.lbl_video.pack(fill="both", expand=True)

    def dock_3d_url(self, base_url: str, switch: bool = True):
        clean_url = str(base_url or "").strip().rstrip("/")
        if not clean_url:
            return
        self._active_3d_url = clean_url
        try:
            self.btn_popout_3d.config(state="normal")
        except Exception:
            pass
        if switch or self._view_mode == "3d":
            self.switch_preview_mode("3d", auto_start=False)
        else:
            try:
                self._view_3d_host.update_idletasks()
                hwnd = int(self._view_3d_host.winfo_id())
                self._spawn_or_nav_wv2(clean_url, parent_hwnd=hwnd)
            except Exception:
                pass

    def clear_embedded_3d(self, keep_popout: bool = False):
        self._active_3d_url = None
        dp = self._wv2_dock_proc
        self._wv2_dock_proc = None
        if dp is not None:
            self._terminate_wv2_proc(dp, background=True)
        if not keep_popout:
            pp = self._wv2_pop_proc
            self._wv2_pop_proc = None
            if pp is not None:
                self._terminate_wv2_proc(pp, background=True)
        try:
            self.btn_popout_3d.config(state="disabled")
            self.switch_preview_mode("2d", auto_start=False)
        except Exception:
            pass

    def popout_3d_window(self):
        if not self._active_3d_url:
            self.start_3d_sim()
            return
        self._spawn_or_nav_wv2(self._active_3d_url, parent_hwnd=0)

    def _stop_standalone_3d(self):
        if self._on_stop_3d is not None:
            self._on_stop_3d(keep_vtest=True)
        if self._ext_3d_proc is not None:
            pid = self._ext_3d_proc.pid
            try:
                self._ext_3d_proc.terminate()
                self._ext_3d_proc.wait(timeout=1.5)
            except Exception:
                try:
                    self._ext_3d_proc.kill()
                except Exception:
                    pass
                if os.name == "nt" and pid:
                    try:
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    except Exception:
                        pass
            self._ext_3d_proc = None
        self.clear_embedded_3d()

    def _stop_sync_3d(self):
        with self._sync_3d_lock:
            srv = self._sync_3d_srv
            self._sync_3d_srv = None
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                pass
        self._active_3d_url = None
        dp = self._wv2_dock_proc
        self._wv2_dock_proc = None
        if dp is not None:
            self._terminate_wv2_proc(dp, background=True)
        pp = self._wv2_pop_proc
        self._wv2_pop_proc = None
        if pp is not None:
            self._terminate_wv2_proc(pp, background=True)
        self._post_ui(lambda: self._on_sync_3d_cleared())

    def _on_sync_3d_cleared(self):
        try:
            self.btn_popout_3d.config(state="disabled")
            self.switch_preview_mode("2d", auto_start=False)
        except Exception:
            pass

    def _on_3d_cmd(self, cmd):
        act = str(cmd.get("action", "")).strip()
        if not self._metrics.get("running"):
            return {"ok": False}

        def _tk_set(var, val):
            self._post_ui(lambda vr=var, vl=val: vr.set(vl))

        if act == "toggle_pause":
            if self._pause_evt.is_set():
                self._pause_evt.clear()
                self._metrics["status"] = "Devam ediliyor..."
                paused_now = False
            else:
                self._pause_evt.set()
                self._metrics["status"] = "Duraklatıldı (Anlık Foto alabilir veya Devam edebilirsin)."
                paused_now = True
            self._push_cached_sync_frame(paused=paused_now)
            return {"ok": True, "paused": paused_now}
        if act == "seek":
            self._pending_seek_pct = max(0.0, min(99.5, float(cmd.get("pct", 0.0))))
            return {"ok": True, "pct": self._pending_seek_pct}
        if act in ("toggle_static_cam", "set_static_cam"):
            self._sync_static_cam = (not self._sync_static_cam) if act == "toggle_static_cam" else bool(cmd.get("static_cam", False))
            self._sync_dirty = True
            _tk_set(self.var_static_cam, self._sync_static_cam)
            self._metrics["status"] = f"3D Sabit Kamera: {'AÇIK' if self._sync_static_cam else 'KAPALI'}"
            self._push_cached_sync_frame(paused=self._pause_evt.is_set())
            return {"ok": True, "static_cam": self._sync_static_cam}
        if act == "set_friend_mode":
            fm = str(cmd.get("mode", "admin")).strip().lower()
            if fm not in ("admin", "none"):
                fm = "admin"
            self._friend_mode = fm
            self._sync_dirty = True
            _tk_set(self.var_friend_mode, fm)
            _, desc = self._resolve_friend_policy(self.cfg.get("identity", {}))
            self._metrics["status"] = f"Dost / Hedef modu: {desc}"
            self._push_cached_sync_frame(paused=self._pause_evt.is_set())
            return {"ok": True, "mode": fm}
        if act == "set_laser_mode":
            lm = str(cmd.get("mode", "gate")).strip().lower()
            if lm not in ("gate", "always", "off"):
                lm = "gate"
            self._laser_mode = lm
            self._sync_dirty = True
            _tk_set(self.var_laser_mode, lm)
            lbl = {"gate": "Oto (Tehdit ≥50)", "always": "Oto (Her Yabancı)", "off": "Kapalı"}[lm]
            self._metrics["status"] = f"Lazer Modu: {lbl}"
            self._push_cached_sync_frame(paused=self._pause_evt.is_set())
            return {"ok": True, "mode": lm}
        if act == "set_target_part":
            tp = "head" if str(cmd.get("part", "chest")).strip().lower() == "head" else "chest"
            self._target_part = tp
            self._sync_dirty = True
            _tk_set(self.var_target_part, tp)
            self._metrics["status"] = f"Hedef Bölgesi: {'KAFA / YÜZ' if tp == 'head' else 'GÖVDE / KALP'}"
            self._push_cached_sync_frame(paused=self._pause_evt.is_set())
            return {"ok": True, "part": tp}
        if act == "set_skeleton":
            sk = bool(cmd.get("show", True))
            self._show_skeleton = sk
            self._sync_dirty = True
            _tk_set(self.var_show_skel, sk)
            self._metrics["status"] = f"İskelet Çizimi: {'AÇIK' if sk else 'KAPALI'}"
            self._push_cached_sync_frame(paused=self._pause_evt.is_set())
            return {"ok": True, "show": sk}
        return {"ok": False}

    def _push_cached_sync_frame(self, paused: bool = False):
        srv = self._sync_3d_srv
        ctx = self._last_sync_ctx
        if srv is None or ctx is None:
            return
        vis, geom, dets, target, state, srv_cfg, vid_bn, pct = ctx
        srv.static_cam = bool(self._sync_static_cam)
        st_copy = dict(state)
        st_copy["link"] = f"SENKRON %{int(pct)}"
        st_copy["friend_mode"] = self._friend_mode
        st_copy["laser_mode"] = self._laser_mode
        st_copy["target_part"] = self._target_part
        st_copy["show_skeleton"] = bool(self._show_skeleton)
        try:
            srv.push_live_frame(
                vis, geom, dets, target, st_copy, srv_cfg,
                mode="VIDEO", source_label=vid_bn, video_progress=pct, video_paused=paused,
            )
        except Exception:
            pass

    def start_3d_sim(self, _engine="web"):
        if self._metrics.get("running"):
            # Aktif video testi çalışırken/duraklatılmışken: 2. süreç açma, tam SENKRON 3D'yi doğrudan sağ ekrana yerleştir!
            from taret.twin3d import Twin3DServer
            with self._sync_3d_lock:
                if self._sync_3d_srv is None:
                    cc = self.cfg["camera"]
                    hfov = float(cc.get("hfov_deg", 70.0))
                    vfov = hfov * (9.0 / 16.0)
                    srv = Twin3DServer(
                        port=8765, hfov_deg=hfov, vfov_deg=vfov, demo_mode=False, video_path=None,
                        static_cam=bool(self.var_static_cam.get()),
                        friend_mode=self._friend_mode, laser_mode=self._laser_mode,
                        target_part=self._target_part, show_skeleton=self._show_skeleton,
                    )
                    srv.external_cmd_cb = self._on_3d_cmd
                    if srv.start():
                        self._sync_3d_srv = srv
                    else:
                        self._metrics["status"] = "HATA: 3D Stüdyo motoru başlatılamadı."
                        return
            self._push_cached_sync_frame(paused=self._pause_evt.is_set())
            self.dock_3d_url(self._sync_3d_srv.url, switch=True)
            self._metrics["status"] = "🧊 3D Stüdyo uygulama içinde senkron açıldı (Tüm ayarlar ortak)."
            return

        # Video testi çalışmıyorsa: seçili ayarlarla bağımsız başlat
        if not self._selected_video or not os.path.isfile(self._selected_video):
            self._pick_main_video()
            if not self._selected_video or not os.path.isfile(self._selected_video):
                return
        spd = float(self._play_speed)
        spd_txt = "Maks" if spd <= 0 else f"{spd:g}×"
        fm = self._friend_mode
        lm = self._laser_mode
        tp = self._target_part
        sk = self._show_skeleton
        sc = bool(self.var_static_cam.get())
        if self._on_launch_3d is not None:
            self._on_launch_3d(
                self._selected_video, spd,
                static_cam=sc, engine="web", friend_mode=fm,
                laser_mode=lm, target_part=tp, show_skeleton=sk,
            )
        else:
            self._stop_standalone_3d()
            py_exe = ensure_local_py_runtime(os.path.join(_ROOT, "tasinabilir_python"), "python.exe")
            cmd = [py_exe, "-u", os.path.join(_ROOT, "main.py"),
                   "--video", self._selected_video, "--3d-mode", "web", "--no-open-3d",
                   "--speed", f"{spd:g}", "--friend-mode", fm,
                   "--laser-mode", lm, "--target-part", tp]
            if not sk:
                cmd.append("--no-skeleton")
            if sc:
                cmd.append("--static-cam")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._ext_3d_proc = subprocess.Popen(
                cmd, cwd=_ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=flags,
            )
            def _watch_ext_3d(p):
                docked = False
                try:
                    assert p.stdout is not None
                    for line in p.stdout:
                        if not docked and "[3D-TWIN]" in line:
                            m = re.search(r"(?:port=|127\.0\.0\.1:)(\d+)", line)
                            if m:
                                port_n = int(m.group(1))
                                docked = True
                                self._post_ui(lambda pn=port_n: self.dock_3d_url(f"http://127.0.0.1:{pn}", switch=True))
                except Exception:
                    pass
            threading.Thread(target=_watch_ext_3d, args=(self._ext_3d_proc,), daemon=True).start()

        self.btn_stop.config(state="normal")
        self._metrics["status"] = f"🧊 3D Stüdyo uygulama içinde başlatıldı (⏹ ile kapatılabilir) [{spd_txt}]"

    def stop_3d_sim(self):
        self._stop_sync_3d()
        self._stop_standalone_3d()
        if not self._metrics["running"]:
            self.btn_stop.config(state="disabled")
            self._metrics["status"] = "3D Simülasyon durduruldu."

    def _ensure_models(self):
        with self._model_lock:
            if self._det is None:
                D = self.cfg["detector"]
                ic = self.cfg["identity"]
                self._det = Detector(
                    model=D["model"], confidence=D["confidence"], imgsz=D["imgsz"],
                    classes=D["classes"], tracker=D["tracker"], kpt_conf=D["kpt_conf"],
                )
                self._rec = IdentityRecognizer(
                    yunet_model=ic["yunet_model"], arcface_model=ic["arcface_model"],
                    sface_model=ic["sface_model"], gallery=ic["gallery"],
                    verify_threshold=float(ic["verify_threshold"]),
                    recheck_interval_s=float(ic["recheck_interval_s"]),
                )
            else:
                self._det.reset_tracker()
                self._rec.reset()

    def start_test(self):
        if self._worker is not None and self._worker.is_alive():
            return
        if not self._selected_video or not os.path.isfile(self._selected_video):
            self._pick_main_video()
            if not self._selected_video or not os.path.isfile(self._selected_video):
                return

        # Önceden açık 3D Stüdyo varsa temiz kapat (port çakışmasın)
        self._stop_standalone_3d()
        self._stop_sync_3d()
        self.switch_preview_mode("2d", auto_start=False)
        self._last_sync_ctx = None

        self._stop_evt.clear()
        self._pause_evt.clear()
        self.btn_start.config(state="disabled")
        self.btn_pause.config(state="normal", text="⏸ Duraklat")
        self.btn_stop.config(state="normal")
        self.btn_snap.config(state="normal")
        self.progress["value"] = 0

        opts = {
            "video": self._selected_video,
            "old_norm": self._compare_video if (self.var_sbs.get() and self._compare_video and os.path.isfile(self._compare_video)) else None,
            "save_hud": self.var_save_hud.get(),
            "save_cmp": self.var_save_cmp.get(),
            "save_jpg": self.var_save_jpg.get(),
            "auto_open": self.var_auto_open.get(),
            "out_dir": self.var_out_dir.get() or self.default_out_dir,
        }
        self._metrics.update({
            "idx": 0, "total": 0, "fps": 0.0, "eta": 0.0,
            "admin": 0, "yabanci": 0, "admin_max": 0.0,
            "laser": 0, "laser_dost": 0, "risk_y": 0.0, "risk_d": 0.0,
            "status": "Yapay zeka modelleri yükleniyor (YOLO11-Pose + ResNet50 ArcFace)...",
            "done": False, "running": True, "saved_path": "",
        })
        self._worker = threading.Thread(target=self._run_worker, args=(opts,), daemon=True)
        self._worker.start()

    def toggle_pause(self):
        if self._pause_evt.is_set():
            self._pause_evt.clear()
            self.btn_pause.config(text="⏸ Duraklat")
            self._metrics["status"] = "Devam ediliyor..."
        else:
            self._pause_evt.set()
            self.btn_pause.config(text="▶ Devam Et")
            self._metrics["status"] = "Duraklatıldı (Anlık Foto alabilir veya Devam edebilirsin)."
        self._push_cached_sync_frame(paused=self._pause_evt.is_set())

    def stop_test(self):
        self._stop_evt.set()
        self._pause_evt.clear()
        self._metrics["status"] = "Durduruluyor..."
        self._stop_sync_3d()

    def save_snapshot(self):
        with self._frame_lock:
            img = None if self._latest_disp_bgr is None else self._latest_disp_bgr.copy()
        if img is None:
            return
        out_dir = self.var_out_dir.get() or self.default_out_dir
        os.makedirs(out_dir, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        fn = os.path.join(out_dir, f"ANLIK_KARE_{ts}.jpg")
        cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])[1].tofile(fn)
        self._metrics["status"] = f"Anlık foto kaydedildi -> {os.path.basename(fn)}"

    def open_out_dir(self):
        d = self.var_out_dir.get() or self.default_out_dir
        os.makedirs(d, exist_ok=True)
        try:
            os.startfile(d)
        except Exception:
            pass

    def play_last_video(self):
        if self._last_saved_video and os.path.isfile(self._last_saved_video):
            try:
                os.startfile(self._last_saved_video)
            except Exception:
                pass

    def _run_worker(self, opts):
        tmp_dir = None
        cap = None
        cap_old = None
        w_hud = None
        w_cmp = None
        try:
            self._ensure_models()
            det = self._det
            rec = self._rec

            D = self.cfg["detector"]
            ic = self.cfg["identity"]
            tg = self.cfg["targeting"]
            th = self.cfg["threat"]
            C = self.cfg["control"]
            cc = self.cfg["camera"]

            cap = cv2.VideoCapture(opts["video"])
            if not cap.isOpened():
                self._metrics["status"] = f"HATA: Video açılamadı ({opts['video']})"
                return

            fw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            fh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 20.0)
            total = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
            self._metrics["total"] = total

            cap_old = cv2.VideoCapture(opts["old_norm"]) if opts["old_norm"] else None

            threat_analyzer = ThreatAnalyzer(
                enabled=bool(th["enabled"]),
                laser_threshold=float(th["laser_threshold"]),
                laser_release=float(th["laser_release"]),
                decay_per_sec=float(th["decay_per_sec"]),
                kpt_conf=max(0.35, float(D["kpt_conf"])),
            )
            decision_engine = TacticalDecisionEngine(max_logs=5)
            selector = TargetSelector(
                mode=tg["mode"],
                hysteresis_factor=float(tg["hysteresis_factor"]),
                switch_frames=int(tg["switch_frames"]),
                max_jump_frac=0.45,
                priority_min_score=float(th["priority_min_score"]),
                priority_margin=float(th["priority_margin"]),
            )
            geom = CameraGeometry(fw, fh, cc["hfov_deg"])
            offset_calc = LaserOffsetCalculator(self.cfg.get("offset", {}))

            need_save_video = opts["save_hud"] or (opts["save_cmp"] and cap_old is not None)
            tmp_dir = tempfile.mkdtemp(prefix="taret_gui_", dir=safe_ascii_cache_base()) if need_save_video else None
            raw_hud = os.path.join(tmp_dir, "hud.mp4") if (tmp_dir and opts["save_hud"]) else None
            raw_cmp = os.path.join(tmp_dir, "cmp.mp4") if (tmp_dir and opts["save_cmp"] and cap_old is not None) else None
            if raw_hud:
                w_hud = cv2.VideoWriter(raw_hud, cv2.VideoWriter_fourcc(*"mp4v"), fps, (fw, fh))
            if raw_cmp:
                w_cmp = cv2.VideoWriter(raw_cmp, cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 360))

            snap_indices = {int(total * 0.22), int(total * 0.52), int(total * 0.78)} if total > 20 else set()
            snap_rows = []

            lbl_counts = collections.Counter()
            max_conf = collections.defaultdict(float)
            laser_frames = 0
            laser_dost = 0
            max_risk_y = 0.0
            max_risk_d = 0.0
            laser_on = False

            self._metrics["status"] = "Test çalışıyor... (Canlı önizleme aktif)"
            t0 = time.perf_counter()
            t_win = t0
            next_frame_t = t0
            prev_spd = float(self._play_speed)
            win_cnt = 0
            live_fps = 0.0
            idx = 0
            vid_bn = os.path.basename(opts["video"])
            v_gray = None
            v_yaw = 0.0
            v_pitch = 0.0
            gyro_fn = None
            last_eval = None
            self._sync_dirty = False

            def _eval_and_render(frame, dets, old_frame, sim_t, frame_idx_cur, pct_now, *, recompute: bool):
                nonlocal v_gray, v_yaw, v_pitch, laser_frames, laser_dost, max_risk_d, max_risk_y
                cur_friends, cur_fdesc = self._resolve_friend_policy(ic)
                cur_lmode = self._laser_mode
                cur_th_en = (cur_lmode == "gate")
                cur_auto_laser = (cur_lmode != "off")
                cur_tpart = self._target_part
                cur_skel = bool(self._show_skeleton)
                threat_analyzer.enabled = cur_th_en
                if recompute:
                    # Canlı sistemle birebir aynı: ArcFace arka plan thread'inde çalışır (FPS'i bloklamaz)
                    rec.update(frame, dets, now=sim_t, friendly_classes=cur_friends, sync=False)
                    threat_analyzer.update(dets, now=sim_t, frame_h=fh, frame_w=fw)
                else:
                    fset = {c.strip().lower() for c in cur_friends}
                    for d in dets:
                        d.is_friendly = d.identity.strip().lower() in fset
                        d.threat_armed = bool(d.threat_score >= threat_analyzer.laser_threshold) if cur_th_en else (not d.is_friendly)
                decision_engine.classify_scene(dets, now=sim_t, threat_enabled=cur_th_en)

                target = selector.update(dets, fw, fh)
                aim = None
                cur_offset = offset_calc.current()
                if target is not None:
                    scale_h = target.body_scale if target.body_scale > 0 else (target.y2 - target.y1)
                    if recompute:
                        cur_offset = offset_calc.update(scale_h)
                    aim = target.aim_point(C["aim_y"], target_part=cur_tpart)
                    if not cur_auto_laser:
                        laser_on = False
                    elif target.is_friendly:
                        laser_on = False
                    elif cur_th_en and not target.threat_armed:
                        laser_on = False
                    else:
                        laser_on = True
                else:
                    laser_on = False

                if recompute:
                    if laser_on:
                        laser_frames += 1
                        if target is not None and target.is_friendly:
                            laser_dost += 1
                    for d in dets:
                        lbl_counts[d.identity] += 1
                        if d.identity != "YABANCI" and d.identity_conf > max_conf[d.identity]:
                            max_conf[d.identity] = d.identity_conf
                        if d.is_friendly:
                            max_risk_d = max(max_risk_d, d.threat_score)
                        else:
                            max_risk_y = max(max_risk_y, d.threat_score)

                decision_engine.update_machine_state(
                    tracking=True, target=target, glancing=False, patrolling=False, manual_target=False,
                )

                if not cur_auto_laser:
                    laser_desc = "KAPALI (MANUEL)"
                elif laser_on:
                    laser_desc = "OTO (YANIYOR)"
                elif target is not None and target.is_friendly:
                    laser_desc = "OTO (DOST - KAPALI)"
                elif target is not None and cur_th_en and not target.threat_armed:
                    laser_desc = f"OTO (SAKIN <{int(threat_analyzer.laser_threshold)} - KAPALI)"
                elif not cur_th_en:
                    laser_desc = "OTO (HER YABANCI)"
                else:
                    laser_desc = "OTO (BEKLEMEDE)"

                state = {
                    "fps": live_fps if live_fps > 0 else fps,
                    "tracking": True,
                    "laser": laser_on,
                    "laser_desc": laser_desc,
                    "auto_laser": cur_auto_laser,
                    "offset": cur_offset,
                    "offset_mode": "DINAMIK",
                    "link": "GUNCEL TEST",
                    "pos": (90.0, 45.0),
                    "cmd": (90.0, 45.0),
                    "err": (0.0, 0.0),
                    "deadband": C["deadband_deg"],
                    "status": f"Guncel Sistem Testi ({frame_idx_cur + 1}/{total})",
                    "manual_target": False,
                    "target_idx": selector.active_idx + 1,
                    "target_total": len(selector.all_targets),
                    "all_targets": selector.all_targets,
                    "target_part": cur_tpart,
                    "show_skeleton": cur_skel,
                    "kpt_conf": float(D["kpt_conf"]),
                    "friend_mode": self._friend_mode,
                    "laser_mode": cur_lmode,
                    "friend_mode_desc": cur_fdesc,
                    "threat_enabled": cur_th_en,
                    "threat_threshold": threat_analyzer.laser_threshold,
                    "glancing": False,
                    "glance_enabled": True,
                    "patrol_enabled": True,
                    "patrolling": False,
                    "machine_state": decision_engine.machine_state,
                    "machine_color": decision_engine.state_color_key,
                    "decision_logs": decision_engine.log_entries,
                    "recording": False,
                    "rec_frames": 0,
                    "rec_secs": 0.0,
                    "audio_label": "TEST",
                    "mic_enabled": False,
                }
                vis = draw_overlay(frame.copy(), geom, dets, target, aim, state, draw_rec_ui=False)

                srv_now = self._sync_3d_srv
                if srv_now is not None:
                    srv_now.static_cam = bool(self._sync_static_cam)
                    if self._sync_static_cam:
                        v_yaw = 0.0
                        v_pitch = 0.0
                        v_gray = None
                    elif recompute:
                        if gyro_fn is None:
                            from taret.twin3d import estimate_visual_gyro_step
                            gyro_fn = estimate_visual_gyro_step
                        v_gray, v_yaw, v_pitch = gyro_fn(v_gray, frame, dets, geom.fx, geom.fy, v_yaw, v_pitch)
                    p_deg = max(5.0, min(175.0, 90.0 - v_yaw))
                    t_deg = max(-15.0, min(85.0, 45.0 + v_pitch))
                    state["pos"] = (p_deg, t_deg)
                    state["link"] = f"SENKRON %{int(pct_now)}"
                    srv_now.push_live_frame(
                        vis, geom, dets, target, state, self.cfg["servo"],
                        mode="VIDEO", source_label=vid_bn, video_progress=pct_now,
                        video_paused=self._pause_evt.is_set(),
                    )
                else:
                    v_gray = None
                self._last_sync_ctx = (vis, geom, dets, target, state, self.cfg["servo"], vid_bn, pct_now)
                sbs = make_side_by_side(old_frame, vis, frame_idx_cur / fps) if old_frame is not None else None
                disp = sbs if sbs is not None else vis
                with self._frame_lock:
                    self._latest_bgr = disp
                    self._latest_disp_bgr = disp
                return vis, sbs, disp

            while not self._stop_evt.is_set():
                if self._pending_seek_pct is not None:
                    req_pct = self._pending_seek_pct
                    self._pending_seek_pct = None
                    tgt_f = int(round((req_pct / 100.0) * max(1, total - 1)))
                    cap.set(cv2.CAP_PROP_POS_FRAMES, tgt_f)
                    if cap_old is not None:
                        cap_old.set(cv2.CAP_PROP_POS_FRAMES, tgt_f)
                    idx = tgt_f
                    v_gray = None
                    v_yaw = 0.0
                    v_pitch = 0.0
                    last_eval = None
                    det.reset_tracker()
                    rec.reset()
                    if self._sync_3d_srv is not None:
                        self._sync_3d_srv.mapper.reset_tracks()
                if self._pause_evt.is_set():
                    if self._sync_dirty and last_eval is not None:
                        self._sync_dirty = False
                        _eval_and_render(*last_eval, recompute=False)
                    time.sleep(0.05)
                    t_win = time.perf_counter()
                    next_frame_t = t_win
                    win_cnt = 0
                    continue
                ok, frame = cap.read()
                if not ok or frame is None:
                    break

                old_frame = None
                if cap_old is not None:
                    ok_o, fr_o = cap_old.read()
                    if ok_o and fr_o is not None:
                        old_frame = fr_o

                self._sync_dirty = False
                sim_t = (idx / fps) + 1.0
                dets = det.detect(frame)
                pct_now = 100.0 * (idx + 1) / max(1, total)
                vis, sbs, disp = _eval_and_render(frame, dets, old_frame, sim_t, idx, pct_now, recompute=True)
                last_eval = (frame, dets, old_frame, sim_t, idx, pct_now)

                if w_hud is not None:
                    w_hud.write(vis)

                if sbs is not None and w_cmp is not None:
                    w_cmp.write(sbs)

                if idx in snap_indices and opts["save_jpg"]:
                    snap_rows.append(disp.copy() if sbs is not None else cv2.resize(vis, (960, 540)))

                # Seçilen oynatma hızına göre kare zamanlaması (0.5x / 1x / 2x / Maks)
                spd = float(self._play_speed)
                if spd != prev_spd:
                    next_frame_t = time.perf_counter()
                    prev_spd = spd
                if spd > 0.0:
                    next_frame_t += 1.0 / (max(1.0, fps) * spd)
                    rem = next_frame_t - time.perf_counter()
                    if rem > 0.001:
                        time.sleep(min(rem, 0.25))
                    elif rem < -0.25:
                        next_frame_t = time.perf_counter()

                idx += 1
                win_cnt += 1
                now_t = time.perf_counter()
                if (now_t - t_win) >= 0.4:
                    live_fps = win_cnt / max(0.01, now_t - t_win)
                    t_win = now_t
                    win_cnt = 0
                elapsed = max(0.01, now_t - t0)
                cur_fps = live_fps if live_fps > 0 else (idx / elapsed)
                eta = max(0.0, (total - idx) / max(0.1, idx / elapsed))
                admin_cnt = sum(v for k, v in lbl_counts.items() if k != "YABANCI")
                admin_max = max((v for k, v in max_conf.items() if k != "YABANCI"), default=0.0)
                self._metrics.update({
                    "idx": idx, "fps": cur_fps, "eta": eta,
                    "admin": admin_cnt,
                    "yabanci": lbl_counts.get("YABANCI", 0),
                    "admin_max": admin_max,
                    "laser": laser_frames, "laser_dost": laser_dost,
                    "risk_y": max_risk_y, "risk_d": max_risk_d,
                })

            if w_hud is not None:
                w_hud.release(); w_hud = None
            if w_cmp is not None:
                w_cmp.release(); w_cmp = None

            out_dir = opts["out_dir"]
            os.makedirs(out_dir, exist_ok=True)
            stem = os.path.splitext(os.path.basename(opts["video"]))[0]
            short_tag = stem[4:] if stem.lower().startswith("ham_") else stem

            saved_main = ""
            if idx > 0 and (raw_hud or raw_cmp or snap_rows):
                self._metrics["status"] = "H.264 formatına dönüştürülüp kaydediliyor (lütfen bekleyin)..."
                if raw_hud and os.path.isfile(raw_hud):
                    dst = os.path.join(out_dir, f"TEST_GUNCEL_{short_tag}.mp4")
                    transcode_h264(raw_hud, dst)
                    saved_main = dst
                if raw_cmp and os.path.isfile(raw_cmp):
                    dst_c = os.path.join(out_dir, f"KIYAS_VIDEO_{short_tag}.mp4")
                    transcode_h264(raw_cmp, dst_c)
                    saved_main = dst_c
                if snap_rows and opts["save_jpg"]:
                    dst_j = os.path.join(out_dir, f"KIYAS_GORSEL_{short_tag}.jpg")
                    grid = np.vstack(snap_rows)
                    cv2.imencode(".jpg", grid, [int(cv2.IMWRITE_JPEG_QUALITY), 90])[1].tofile(dst_j)

            stopped_txt = "Durduruldu" if self._stop_evt.is_set() else "Tamamlandı"
            if saved_main:
                self._metrics["saved_path"] = saved_main
                self._metrics["status"] = f"{stopped_txt}! Kaydedildi -> {os.path.basename(saved_main)}"
                if opts["auto_open"] and not self._stop_evt.is_set():
                    try:
                        os.startfile(saved_main)
                    except Exception:
                        pass
            else:
                self._metrics["status"] = f"{stopped_txt}! ({idx} kare işlendi)"
        except Exception as exc:
            self._metrics["status"] = f"HATA: {exc}"
        finally:
            if cap is not None:
                cap.release()
            if cap_old is not None:
                cap_old.release()
            if w_hud is not None:
                w_hud.release()
            if w_cmp is not None:
                w_cmp.release()
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            self._stop_sync_3d()
            self._metrics["running"] = False
            self._metrics["done"] = True

    def _ui_tick(self):
        while True:
            try:
                fn = self._ui_q.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception:
                pass
        bgr = None
        with self._frame_lock:
            if self._latest_bgr is not None:
                bgr = self._latest_bgr
                self._latest_bgr = None

        if bgr is not None and self._view_mode == "2d":
            pw = max(320, self.preview_box.winfo_width() - 8)
            ph = max(200, self.preview_box.winfo_height() - 8)
            ih, iw = bgr.shape[:2]
            scale = min(pw / max(1, iw), ph / max(1, ih))
            nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
            rgb = cv2.cvtColor(cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            self._photo_ref = ImageTk.PhotoImage(image=Image.fromarray(rgb))
            self.lbl_video.config(image=self._photo_ref, text="")

        m = self._metrics
        tot = max(1, m["total"])
        pct = min(100.0, 100.0 * m["idx"] / tot) if m["total"] > 0 else 0.0
        self.progress["value"] = pct
        eta_s = f"{int(m['eta'])} sn" if m["running"] and m["idx"] > 5 else "--"
        spd_now = float(self._play_speed)
        spd_tag = "Maks" if spd_now <= 0 else f"{spd_now:g}×"
        self.lbl_prog.config(
            text=f"Kare: {m['idx']} / {m['total']} (%{pct:.0f})   |   Hız: {m['fps']:.1f} FPS ({spd_tag})   |   Kalan: {eta_s}"
        )

        admin_txt = f"ADMIN: {m['admin']} kare (%{m['admin_max']*100:.0f})"
        self.card_admin.config(text=admin_txt)
        self.card_stranger.config(text=f"{m['yabanci']} kare")
        self.card_laser.config(text=f"{m['laser']} kare  (DOST: {m['laser_dost']})")
        self.card_risk.config(text=f"Yab: {m['risk_y']:.1f}  |  Dost: {m['risk_d']:.1f}")
        self.lbl_status.config(text=m["status"])

        if m["running"]:
            exp_txt = "▶ Devam Et" if self._pause_evt.is_set() else "⏸ Duraklat"
            if self.btn_pause.cget("text") != exp_txt:
                self.btn_pause.config(text=exp_txt)

        if m["done"]:
            m["done"] = False
            self.btn_start.config(state="normal")
            self.btn_pause.config(state="disabled", text="⏸ Duraklat")
            self.btn_stop.config(state="disabled")
            if m["saved_path"] and os.path.isfile(m["saved_path"]):
                self._last_saved_video = m["saved_path"]
                self.btn_play_last.config(state="normal")

        self._ui_tick_n += 1
        if (self._ui_tick_n % 24) == 0 and self._active_3d_url and (not m["running"]) and (not self._sync_poll_busy):
            if (time.monotonic() - self._last_gui_cmd_ts) > 0.7:
                self._poll_standalone_3d_state()

        try:
            if not self.root.winfo_exists():
                return
            self.root.after(22, self._ui_tick)
        except tk.TclError:
            pass

    def _poll_standalone_3d_state(self):
        u = self._active_3d_url
        if not u:
            return
        self._sync_poll_busy = True
        def _bg(url=u):
            try:
                with urllib.request.urlopen(url + "/api/state", timeout=0.35) as resp:
                    if resp.status != 200:
                        return
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                tr = data.get("turret") or {}
                fm = str(tr.get("friend_mode", "") or "").lower()
                lm = str(tr.get("laser_mode", "") or "").lower()
                tp = str(tr.get("target_part", "") or "").lower()
                def _apply():
                    if (time.monotonic() - self._last_gui_cmd_ts) <= 0.7:
                        return
                    if fm in ("admin", "none") and fm != self._friend_mode:
                        self._friend_mode = fm
                        self.var_friend_mode.set(fm)
                    if lm in ("gate", "always", "off") and lm != self._laser_mode:
                        self._laser_mode = lm
                        self.var_laser_mode.set(lm)
                    if tp in ("chest", "head") and tp != self._target_part:
                        self._target_part = tp
                        self.var_target_part.set(tp)
                self._post_ui(_apply)
            except Exception:
                pass
            finally:
                self._sync_poll_busy = False
        threading.Thread(target=_bg, daemon=True).start()

    def shutdown(self):
        self._stop_evt.set()
        self._pause_evt.clear()
        for attr in ("_wv2_dock_proc", "_wv2_pop_proc"):
            p = getattr(self, attr, None)
            setattr(self, attr, None)
            if p is not None:
                self._terminate_wv2_proc(p, background=False)
        self._stop_sync_3d()
        self._stop_standalone_3d()
        if self._rec is not None:
            try:
                self._rec.close()
            except Exception:
                pass
            self._rec = None

    def _on_close(self):
        self.shutdown()
        self.root.destroy()


def main():
    try:
        init_vid = sys.argv[1] if len(sys.argv) > 1 else ""
        root = tk.Tk()
        VideoTestStudioApp(root, initial_video=init_vid)
        root.mainloop()
    except Exception:
        import traceback
        msg = traceback.format_exc()
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "Lazer Taret - Video Test Hatasi", 0x10)
        except Exception:
            print(msg)


if __name__ == "__main__":
    main()
