#!/usr/bin/env python3
"""Lazer Taret — Tek Ekran Masaüstü Kontrol Merkezi.

Tüm modları tek pencereden 1 tıkla yönetir:
  1. Canlı Kamera + Arduino (CUDA GPU + 3D Stüdyo / Sadece Kamera)
  2. Hazır Videoları Test Et (.mp4) & 3D Stüdyo Canlı Simülasyon (Uygulama İçi)
  3. Canlı 3D Sanal Demo & Orijinal 3D Taret CAD Sunumu
  4. Tek Tıkla Durdur & Canlı Durum Günlüğü
"""

from __future__ import annotations

import ctypes
import glob
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_TARET_PARENT = os.path.join(ROOT_DIR, "lazer_taret")
if _TARET_PARENT not in sys.path:
    sys.path.insert(0, _TARET_PARENT)

from taret.config import (
    detect_gpu_name,
    ensure_local_ffmpeg,
    ensure_local_py_runtime,
    find_tez_dir as _shared_find_tez_dir,
    format_gpu_short,
    safe_ascii_cache_base,
)

_TAZ_PY_DIR = os.path.join(ROOT_DIR, "tasinabilir_python")
PY_EXE = ensure_local_py_runtime(_TAZ_PY_DIR, "python.exe") if os.path.isdir(_TAZ_PY_DIR) else sys.executable
PYW_EXE = ensure_local_py_runtime(_TAZ_PY_DIR, "pythonw.exe") if os.path.isdir(_TAZ_PY_DIR) else PY_EXE


def _enable_hidpi():
    """Windows 10/11 ekran ölçeklemesinde (%125/%150) bulanık bitmap büyütmeyi kapatır."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-Monitor DPI Aware
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def _setup_tcl_tk():
    """Taşınabilir Python ve Türkçe/kesme işaretli Drive yollarında Tkinter'in sorunsuz açılmasını sağlar."""
    py_dir = os.path.dirname(os.path.abspath(sys.executable))
    candidates = [
        os.path.join(py_dir, "tcl"),
        os.path.join(ROOT_DIR, "tasinabilir_python", "tcl"),
        os.path.join(sys.base_prefix, "tcl"),
    ]
    tcl_base = None
    for c in candidates:
        if os.path.isfile(os.path.join(c, "tcl8.6", "init.tcl")) and os.path.isfile(os.path.join(c, "tk8.6", "tk.tcl")):
            tcl_base = c
            break
    if not tcl_base:
        return

    # Google Drive yolunda Türkçe harf / kesme işareti varsa Tcl 8.6 için temiz ASCII önbellek kullan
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

# Renk Paleti (Koyu Stüdyo Mühendislik Teması — Yüksek Kontrast)
BG = "#0c111a"
CARD = "#141d2b"
CARD_BORDER = "#2a3b55"
INPUT_BG = "#0a0f17"
FG = "#f1f5f9"
MUTED = "#9eb2cc"
GREEN = "#16a34a"
GREEN_HOV = "#22c55e"
BLUE = "#0284c7"
BLUE_HOV = "#0ea5e9"
PURPLE = "#7c3aed"
PURPLE_HOV = "#8b5cf6"
RED = "#dc2626"
RED_HOV = "#ef4444"
AMBER = "#d97706"


def find_tez_dir() -> str | None:
    """Bilgisayardaki tüm konumlardan Google Drive 'Tez Projesi' klasörünü otomatik bulur."""
    return _shared_find_tez_dir(ROOT_DIR)


def discover_videos() -> list[tuple[str, str]]:
    """Hazır .mp4 test videolarını hızlıca tarar -> [(etiket, tam_yol), ...]."""
    tez = find_tez_dir()
    search_dirs = []
    if tez:
        search_dirs.append(os.path.join(tez, "07_Foto_ve_Videolar", "Hazir_Video_Test_Ciktilari"))
        search_dirs.append(os.path.join(tez, "07_Foto_ve_Videolar", "Test_Videolari"))
        search_dirs.append(os.path.join(tez, "07_Foto_ve_Videolar", "Ham_Videolar"))
    search_dirs.extend([
        os.path.join(ROOT_DIR, "logs"),
        os.path.join(ROOT_DIR, "assets"),
    ])
    out = []
    seen = set()
    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        try:
            entries = list(os.scandir(base))
        except OSError:
            continue
        for ent in entries:
            if not ent.is_file():
                continue
            bn = ent.name
            if not bn.lower().endswith(".mp4"):
                continue
            if bn.startswith("TEST_YOLO11") or bn in seen:
                continue
            try:
                mb = ent.stat().st_size / (1024 * 1024)
            except OSError:
                continue
            if mb < 1.5:
                continue
            seen.add(bn)
            out.append((f"{bn}  ({mb:.1f} MB)", ent.path))
    out.sort(key=lambda x: ("162548" not in x[0], x[0]))
    return out


def discover_cameras() -> list[tuple[str, int]]:
    """Windows'taki kameraları gerçek adlarıyla ve index sırasıyla bulur -> [(etiket, idx), ...]."""
    names: list[str] = []
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        import imageio_ffmpeg
        ff = ensure_local_ffmpeg(imageio_ffmpeg.get_ffmpeg_exe())
        p = subprocess.run(
            [ff, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True, text=True, timeout=4, creationflags=flags,
        )
        for line in (p.stderr or "").splitlines():
            m = re.search(r'"([^"]+)"\s*\(([^)]+)\)', line)
            if not m:
                continue
            dev_name, kind = m.group(1).strip(), m.group(2).strip().lower()
            if kind in ("video", "none"):
                names.append(dev_name)
    except Exception:
        pass

    if not names:
        try:
            ps = "Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -eq 'Camera' -and $_.Status -eq 'OK' } | ForEach-Object { $_.Name }"
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps],
                stderr=subprocess.DEVNULL, text=True, timeout=4, creationflags=flags,
            )
            for line in out.splitlines():
                s = line.strip()
                if s:
                    names.append(s)
        except Exception:
            pass

    if not names:
        return [("0 — Otomatik / Varsayılan Kamera", 0),
                ("1 — Harici USB Kamera (Varsa)", 1),
                ("2 — İkinci Harici Kamera", 2)]

    out: list[tuple[str, int]] = []
    for i, nm in enumerate(names):
        low = nm.lower()
        tag = " (Sanal)" if "obs" in low or "virtual" in low else ""
        out.append((f"{i} — {nm}{tag}", i))
    if len(out) < 2:
        out.append((f"{len(out)} — Harici USB Kamera (Takılınca Algılanır)", len(out)))
    return out


class ControlPanelApp(tk.Tk):
    def __init__(self):
        super().__init__()
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LazerTaret.KontrolMerkezi.v1")
        except Exception:
            pass
        self.title("Pan-Tilt Lazer Taret — Canlı 3D Kontrol Merkezi")
        try:
            dpi = float(self.winfo_fpixels("1i") or 96.0)
            self.tk.call("tk", "scaling", dpi / 72.0)
        except Exception:
            dpi = 96.0
        self._ui_scale = max(1.0, min(1.8, dpi / 96.0))
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        wx, wy, ww_area, wh_area = 0, 0, sw, sh - 48
        if os.name == "nt":
            try:
                class _RECT(ctypes.Structure):
                    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
                rc = _RECT()
                if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rc), 0):
                    wx, wy = int(rc.left), int(rc.top)
                    ww_area = max(800, int(rc.right - rc.left))
                    wh_area = max(600, int(rc.bottom - rc.top))
            except Exception:
                pass
        # Başlık çubuğu ve pencere çerçevesi için (~48 px) pay bırak -> asla görev çubuğunun altına taşmaz
        win_w = min(ww_area - 24, int(round(1220 * self._ui_scale)))
        win_h = min(wh_area - 48, int(round(730 * self._ui_scale)))
        pos_x = wx + max(6, (ww_area - win_w) // 2)
        pos_y = wy + max(4, (wh_area - win_h - 38) // 2)
        self.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
        self.minsize(min(ww_area - 32, int(round(1040 * self._ui_scale))),
                     min(wh_area - 56, int(round(650 * self._ui_scale))))
        self.configure(bg=BG)

        ico_path = os.path.join(ROOT_DIR, "lazer_taret", "assets", "taret_app.ico")
        if os.path.isfile(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

        self._proc: subprocess.Popen | None = None
        self._active_mode = ""
        self._log_q: queue.Queue[str] = queue.Queue()
        self._ui_q: queue.Queue = queue.Queue()
        self._cam_map: dict[str, int] = {"0 — Taranıyor...": 0}
        self._preview_win = None
        self._preview_photo = None
        self._vtest_app = None

        self._configure_ttk()
        self._build_ui()
        self._start_hw_probe()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(40, self._drain_logs)

    def _px(self, val: int) -> int:
        return max(1, int(round(val * self._ui_scale)))

    def _configure_ttk(self):
        # Açılır menü (Combobox Listbox) parlak beyaz yerine koyu temaya uyumlu olsun
        self.option_add("*TCombobox*Listbox.background", INPUT_BG)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", BLUE)
        self.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.option_add("*TCombobox*Listbox.borderWidth", "0")
        self.option_add("*TCombobox*Listbox.highlightThickness", "0")
        self.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))

        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(
            "Dark.TCombobox",
            fieldbackground=INPUT_BG,
            background="#1e293b",
            foreground=FG,
            arrowcolor="#93c5fd",
            bordercolor=CARD_BORDER,
            lightcolor=CARD_BORDER,
            darkcolor=CARD_BORDER,
            insertcolor=FG,
            padding=(self._px(6), self._px(4)),
        )
        st.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", INPUT_BG)],
            foreground=[("readonly", FG)],
            background=[("active", "#2a3b55"), ("readonly", "#1e293b")],
            selectbackground=[("readonly", INPUT_BG)],
            selectforeground=[("readonly", FG)],
        )
        for sb_style in ("Dark.Vertical.TScrollbar", "Vertical.TScrollbar"):
            st.configure(
                sb_style,
                gripcount=0,
                background="#2d3f5e",
                darkcolor="#2d3f5e",
                lightcolor="#2d3f5e",
                troughcolor=INPUT_BG,
                bordercolor=INPUT_BG,
                arrowcolor="#8fa3be",
                relief="flat",
                width=self._px(12),
            )
            st.map(
                sb_style,
                background=[("active", "#3e5780"), ("pressed", BLUE)],
                arrowcolor=[("active", FG)],
            )

    def _bind_dark_combo(self, cmb: ttk.Combobox):
        cmb.configure(cursor="hand2")
        def _clear_sel(_evt=None):
            def _do():
                try:
                    cmb.selection_clear()
                except Exception:
                    pass
            try:
                self.after_idle(_do)
            except Exception:
                pass
        cmb.bind("<<ComboboxSelected>>", _clear_sel)

    def _make_card(self, parent, title: str, subtitle: str = "") -> tk.Frame:
        outer = tk.Frame(parent, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1)
        outer.pack(fill="x", pady=(0, self._px(11)))
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="both", expand=True, padx=self._px(14), pady=self._px(11))

        hdr = tk.Frame(inner, bg=CARD)
        hdr.pack(fill="x", pady=(0, self._px(7)))
        tk.Label(hdr, text=title, bg=CARD, fg=FG, font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, self._px(10)))
        if subtitle:
            self._last_sub_lbl = tk.Label(hdr, text=subtitle, bg=CARD, fg=MUTED, font=("Segoe UI", 9))
            self._last_sub_lbl.pack(side="right")
        else:
            self._last_sub_lbl = None
        return inner

    def _make_btn(self, parent, text: str, bg: str, hov: str, cmd, height: int = 1, font_sz: int = 10) -> tk.Button:
        b = tk.Button(
            parent, text=text, command=cmd,
            bg=bg, fg="#ffffff", activebackground=hov, activeforeground="#ffffff",
            relief="flat", bd=0, cursor="hand2",
            font=("Segoe UI", font_sz, "bold"),
            padx=self._px(12), pady=self._px(7 if height == 1 else 10),
        )
        b.bind("<Enter>", lambda _e: b.configure(bg=hov))
        b.bind("<Leave>", lambda _e: b.configure(bg=bg))
        return b

    def _build_ui(self):
        # --- ÜST BAŞLIK + DONANIM ROZETLERİ (Tek Ekran — Sekmesiz Sade Düzen) ---
        top = tk.Frame(self, bg="#111827", highlightbackground=CARD_BORDER, highlightthickness=1)
        top.pack(fill="x")
        top_in = tk.Frame(top, bg="#111827")
        top_in.pack(fill="x", padx=self._px(14), pady=self._px(8))

        left_t = tk.Frame(top_in, bg="#111827")
        left_t.pack(side="left")
        tk.Label(
            left_t, text="PAN-TİLT LAZER TARET — KONTROL MERKEZİ",
            bg="#111827", fg=FG, font=("Segoe UI", 12, "bold"),
        ).pack(side="left")

        badges = tk.Frame(top_in, bg="#111827")
        badges.pack(side="right")
        self.lbl_gpu = tk.Label(badges, text="GPU: Kontrol...", bg="#1e293b", fg="#e2e8f0",
                                font=("Segoe UI", 9, "bold"), padx=self._px(9), pady=self._px(4))
        self.lbl_gpu.pack(side="left", padx=self._px(4))
        self.lbl_3d = tk.Label(badges, text="3D: Uygulama İçi Stüdyo", bg="#0c4a6e", fg="#7dd3fc",
                               font=("Segoe UI", 9, "bold"), padx=self._px(9), pady=self._px(4))
        self.lbl_3d.pack(side="left", padx=self._px(4))
        self.lbl_com = tk.Label(badges, text="Arduino: Taranıyor...", bg="#1e293b", fg="#e2e8f0",
                                font=("Segoe UI", 9, "bold"), padx=self._px(9), pady=self._px(4))
        self.lbl_com.pack(side="left", padx=self._px(4))

        # --- TEK EKRAN İKİ SÜTUNLU ANA GÖVDE ---
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=self._px(12), pady=self._px(10))
        body.columnconfigure(0, weight=0, minsize=self._px(420))
        body.columnconfigure(1, weight=1, minsize=self._px(580))
        body.rowconfigure(0, weight=1)

        col_l = tk.Frame(body, bg=BG, width=self._px(420))
        col_l.grid(row=0, column=0, sticky="nsew", padx=(0, self._px(10)))
        col_l.grid_propagate(False)
        col_r = tk.Frame(body, bg=BG)
        col_r.grid(row=0, column=1, sticky="nsew")

        # === SEÇENEK 1: CANLI SİSTEMİ BAŞLAT ===
        c1 = self._make_card(col_l, "1. CANLI SİSTEMİ BAŞLAT", "Donanım Kontrol Ediliyor...")
        self.lbl_c1_sub = self._last_sub_lbl

        mode_row = tk.Frame(c1, bg=CARD)
        mode_row.pack(fill="x", pady=(0, self._px(6)))
        tk.Label(mode_row, text="3D Ekran:", bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, self._px(4)))
        self.var_3d_mode = tk.StringVar(value="web")
        rb_opts = dict(
            variable=self.var_3d_mode, bg=CARD, fg=FG, selectcolor=INPUT_BG,
            activebackground=CARD, activeforeground=FG, font=("Segoe UI", 9),
            cursor="hand2", padx=self._px(2),
        )
        tk.Radiobutton(mode_row, text="3D Stüdyo (İç Ekran)", value="web", **rb_opts).pack(side="left", padx=(0, self._px(10)))
        tk.Radiobutton(mode_row, text="3D Kapalı", value="off", **rb_opts).pack(side="left")

        cam_row = tk.Frame(c1, bg=CARD)
        cam_row.pack(fill="x", pady=(0, self._px(6)))
        tk.Label(cam_row, text="Kamera:  ", bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, self._px(6)))
        self.var_cam_idx = tk.StringVar(value="0 — Kameralar taranıyor...")
        self.cmb_cam = ttk.Combobox(
            cam_row, textvariable=self.var_cam_idx, values=("0 — Kameralar taranıyor...",),
            state="readonly", style="Dark.TCombobox", font=("Segoe UI", 9),
        )
        self.cmb_cam.pack(side="left", fill="x", expand=True, padx=(0, self._px(4)))
        self._bind_dark_combo(self.cmb_cam)
        self._make_btn(cam_row, "🔄", "#334155", "#475569", self._refresh_devices, font_sz=9).pack(side="left", padx=(0, self._px(4)))
        self._make_btn(cam_row, "👁 Bak", "#1e3a5f", "#2563eb", self._preview_selected_camera, font_sz=9).pack(side="left")

        opt_row1 = tk.Frame(c1, bg=CARD)
        opt_row1.pack(fill="x", pady=(0, self._px(7)))
        self.var_sim_servo = tk.BooleanVar(value=False)
        tk.Checkbutton(
            opt_row1, text="Arduino olmadan sanal servo ile test et (--sim)",
            variable=self.var_sim_servo, bg=CARD, fg=FG, selectcolor=INPUT_BG,
            activebackground=CARD, activeforeground=FG, font=("Segoe UI", 9),
        ).pack(side="left")

        self._make_btn(c1, "▶  CANLI SİSTEMİ BAŞLAT", GREEN, GREEN_HOV, self._start_live, height=1, font_sz=10).pack(fill="x")

        # === SEÇENEK 2: HAZIR VİDEO TESTİ (.mp4) (Tek Yer — Hem 2D Test Hem 3D Stüdyo) ===
        c2_outer = tk.Frame(col_l, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1)
        c2_outer.pack(fill="both", expand=True)
        c2 = tk.Frame(c2_outer, bg=CARD)
        c2.pack(fill="both", expand=True, padx=self._px(12), pady=self._px(10))
        hdr2 = tk.Frame(c2, bg=CARD)
        hdr2.pack(fill="x", pady=(0, self._px(5)))
        self.lbl_main_title_end = None
        tk.Label(hdr2, text="2. HAZIR VİDEO TESTİ (.mp4)", bg=CARD, fg=FG, font=("Segoe UI", 11, "bold")).pack(side="left")
        tk.Label(hdr2, text="2D Test + 3D Stüdyo", bg=CARD, fg=MUTED, font=("Segoe UI", 8)).pack(side="right")

        # === SAĞ SÜTUN: ÜST DURUM + CANLI VİDEO ÖNİZLEME + KOMPAKT LOG ===
        status_card = tk.Frame(col_r, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1)
        status_card.pack(fill="x", pady=(0, self._px(8)))
        st_in = tk.Frame(status_card, bg=CARD)
        st_in.pack(fill="x", padx=self._px(12), pady=self._px(7))
        tk.Label(st_in, text="SİSTEM:", bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, self._px(8)))
        self.lbl_state = tk.Label(st_in, text="● HAZIR", bg=CARD, fg="#22c55e", font=("Segoe UI", 10, "bold"))
        self.lbl_state.pack(side="left")
        self.btn_stop = self._make_btn(st_in, "⏹  ÇALIŞAN SİSTEMİ DURDUR", RED, RED_HOV, self._stop_running, height=1, font_sz=9)
        self.btn_stop.pack(side="right")

        vtest_right = tk.Frame(col_r, bg=BG)
        vtest_right.pack(fill="both", expand=True, pady=(0, self._px(8)))

        lt_dir = os.path.join(ROOT_DIR, "lazer_taret")
        for p in (ROOT_DIR, lt_dir):
            if p not in sys.path:
                sys.path.insert(0, p)
        import video_test_gui
        self._vtest_app = video_test_gui.VideoTestStudioApp(
            self,
            embedded=True,
            ui_scale=self._ui_scale,
            on_launch_3d=self._launch_video_3d,
            on_stop_3d=self._stop_running,
            left_host=c2,
            right_host=vtest_right,
            bg_left=CARD,
        )

        # Kompakt Canlı Konsol Günlüğü
        log_card = tk.Frame(col_r, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1)
        log_card.pack(fill="x")
        lg_in = tk.Frame(log_card, bg=CARD)
        lg_in.pack(fill="x", padx=self._px(10), pady=self._px(6))

        lhdr = tk.Frame(lg_in, bg=CARD)
        lhdr.pack(fill="x", pady=(0, self._px(3)))
        tk.Label(lhdr, text="CANLI ÇIKTI & LOG", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(
            lhdr,
            text="Kısayol: [3] 3D  [t] Takip  [l] Lazer  [f] Dost  [k] Bölge  [g] Tehdit  [i] İskelet  [v] Kayıt  [q] Çık",
            bg=CARD, fg=MUTED, font=("Segoe UI", 8),
        ).pack(side="left", padx=(self._px(8), 0))
        tk.Button(
            lhdr, text="Temizle", command=self._clear_log,
            bg="#1e293b", fg=MUTED, relief="flat", bd=0, font=("Segoe UI", 8),
            padx=self._px(8), pady=self._px(1), cursor="hand2",
        ).pack(side="right")

        log_box = tk.Frame(lg_in, bg=INPUT_BG)
        log_box.pack(fill="x")
        self.txt_log = tk.Text(
            log_box, bg=INPUT_BG, fg="#e2e8f0", insertbackground=FG,
            relief="flat", bd=0, highlightthickness=0, height=4,
            font=("Consolas", 8), wrap="word", state="disabled",
            padx=self._px(6), pady=self._px(4),
        )
        sb = ttk.Scrollbar(log_box, orient="vertical", style="Dark.Vertical.TScrollbar", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt_log.pack(side="left", fill="both", expand=True)

    def _log(self, msg: str):
        self._log_q.put(msg)

    def _post_ui(self, fn):
        self._ui_q.put(fn)

    def _clear_log(self):
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _drain_logs(self):
        try:
            while True:
                fn = self._ui_q.get_nowait()
                try:
                    fn()
                except Exception as exc:
                    self._log(f"[UYARI] Arayüz güncelleme hatası: {exc}")
        except queue.Empty:
            pass

        try:
            while True:
                line = self._log_q.get_nowait()
                self.txt_log.configure(state="normal")
                self.txt_log.insert("end", line + "\n")
                self.txt_log.see("end")
                self.txt_log.configure(state="disabled")
        except queue.Empty:
            pass

        if self._proc is not None and self._proc.poll() is not None:
            rc = self._proc.returncode
            self._proc = None
            if self._vtest_app is not None and not self._vtest_app._metrics.get("running"):
                self._vtest_app.clear_embedded_3d()
                try:
                    self._vtest_app.btn_stop.config(state="disabled")
                except Exception:
                    pass
            self._set_running_ui(False)
            self._log(f"[BİLGİ] İşlem sonlandı (kod={rc}).")

        v_run = bool(self._vtest_app is not None and self._vtest_app._metrics.get("running"))
        try:
            if not self.winfo_exists():
                return
            if self._proc is None:
                if v_run:
                    self._set_running_ui(True, "Hazır Video Testi")
                elif "Video Testi" in self.lbl_state.cget("text"):
                    self._set_running_ui(False)
            self.after(60, self._drain_logs)
        except tk.TclError:
            pass

    def _set_running_ui(self, running: bool, label: str = ""):
        if running:
            self.lbl_state.configure(text=f"● ÇALIŞIYOR: {label}", fg="#38bdf8")
        else:
            self.lbl_state.configure(text="● HAZIR", fg="#22c55e")

    def _start_hw_probe(self):
        def probe():
            # Hafif & anlık kontrol: 3.9 GB Torch DLL'lerini Drive üzerinden yüklemeden GPU/COM tespit eder!
            try:
                sp = os.path.join(os.path.dirname(os.path.dirname(PY_EXE)), "Lib", "site-packages")
                if not os.path.isdir(sp):
                    sp = os.path.join(ROOT_DIR, "tasinabilir_python", "Lib", "site-packages")

                gpu = detect_gpu_name(sp)

                ports_str = "YOK"
                try:
                    import serial.tools.list_ports as lp
                    known_vids = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}
                    known_words = ("arduino", "ch340", "ch341", "usb-serial", "usb serial", "usb", "ftdi", "cp210", "silicon")
                    ports = []
                    for p in lp.comports():
                        desc = f"{p.description or ''} {p.manufacturer or ''}".lower()
                        if "bluetooth" in desc:
                            continue
                        if (getattr(p, "vid", None) in known_vids) or any(w in desc for w in known_words):
                            ports.append(p.device)
                    if ports:
                        ports_str = ",".join(ports)
                except Exception:
                    pass

                # Üst rozetleri anında güncelle (kameralar taranırken bekleme)
                self._post_ui(lambda g=gpu, p=ports_str: self._apply_hw_badges(g, p, None, log_ready=False))

                cams = discover_cameras()
                self._post_ui(lambda g=gpu, p=ports_str, c=cams: self._apply_hw_badges(g, p, c, log_ready=True))
            except Exception as exc:
                self._post_ui(lambda e=str(exc): self._log(f"[UYARI] Donanım kontrolü: {e}"))

        threading.Thread(target=probe, daemon=True).start()

    def _refresh_devices(self):
        self._log("[TARAMA] Kameralar ve Arduino COM portu yeniden taranıyor...")
        self._start_hw_probe()

    def _apply_hw_badges(self, gpu: str, ports: str, cams=None, log_ready: bool = True):
        if cams:
            had_cams = bool(getattr(self, "_cam_map", None))
            cur_sel = self.var_cam_idx.get().strip()
            self._cam_map = {lbl: idx for lbl, idx in cams}
            vals = [lbl for lbl, _ in cams]
            self.cmb_cam["values"] = vals
            # Varsa öncelikle taret USB kamerasını (OV2710 / USB) öne seç; kullanıcı yenilerken mevcut geçerli seçimini koru
            if had_cams and cur_sel in vals and "taranıyor" not in cur_sel.lower():
                pref = cur_sel
            else:
                pref = vals[0]
                for pat_grp in (("ov2710", "usb"), ("hd", "camera", "webcam")):
                    hit = next(
                        (lbl for lbl, _ in cams
                         if "sanal" not in lbl.lower() and any(p in lbl.lower() for p in pat_grp)),
                        None,
                    )
                    if hit is not None:
                        pref = hit
                        break
                else:
                    for lbl, _ in cams:
                        if "sanal" not in lbl.lower():
                            pref = lbl
                            break
            self.var_cam_idx.set(pref)
            self._log("[KAMERA] " + " | ".join(vals))
        short_gpu = format_gpu_short(gpu)
        if short_gpu != "CPU":
            self.lbl_gpu.configure(text=f"GPU: {short_gpu} (CUDA)", bg="#14532d", fg="#86efac")
            try:
                self.lbl_c1_sub.configure(text=f"{short_gpu} · Kamera Hazır")
            except Exception:
                pass
        else:
            self.lbl_gpu.configure(text="GPU: CPU Modu", bg="#78350f", fg="#fde68a")
            try:
                self.lbl_c1_sub.configure(text="CPU Modu · Kamera Hazır")
            except Exception:
                pass
        lbl_3d_txt = "3D: Uygulama İçi Stüdyo"
        self.lbl_3d.configure(text=lbl_3d_txt, bg="#0c4a6e", fg="#7dd3fc")
        if ports != "YOK":
            self.lbl_com.configure(text=f"Arduino: {ports}", bg="#14532d", fg="#86efac")
        else:
            self.lbl_com.configure(text="Arduino: Bağlı Değil (Sim)", bg="#334155", fg="#e2e8f0")
        if log_ready:
            self._log(f"[HAZIR] GPU={gpu} ({short_gpu}) | {lbl_3d_txt} | Seri Port={ports}")

    def _stop_running(self, keep_vtest: bool = False):
        stopped_any = False
        if not keep_vtest and self._vtest_app is not None:
            if self._vtest_app._metrics.get("running"):
                self._vtest_app.stop_test()
                stopped_any = True
            elif self._vtest_app._sync_3d_srv is not None:
                self._vtest_app._stop_sync_3d()
                stopped_any = True
            elif self._vtest_app._active_3d_url is not None or self._vtest_app._wv2_dock_proc is not None:
                self._vtest_app.clear_embedded_3d()
                stopped_any = True
        if self._proc is None:
            if not stopped_any and not keep_vtest:
                self._log("[BİLGİ] Şu an çalışan bir işlem yok.")
            return
        pid = getattr(self._proc, "pid", None)
        try:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                if os.name == "nt" and pid:
                    try:
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    except Exception:
                        pass
        except Exception:
            pass
        self._proc = None
        if not keep_vtest and self._vtest_app is not None:
            try:
                self._vtest_app.clear_embedded_3d()
            except Exception:
                pass
            if not self._vtest_app._metrics.get("running"):
                try:
                    self._vtest_app.btn_stop.config(state="disabled")
                except Exception:
                    pass
        self._set_running_ui(False)
        self._log("[DURDURULDU] Çalışan sistem kapatıldı.")

    def _launch_cmd(self, cmd: list[str], mode_label: str, dock_3d: bool = False):
        if self._proc is not None and self._proc.poll() is None:
            self._stop_running()
            time.sleep(0.3)
        self._log(f"\n>>> Başlatılıyor: {mode_label}")
        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"
            self._proc = subprocess.Popen(
                cmd,
                cwd=ROOT_DIR,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            messagebox.showerror("Başlatma Hatası", str(exc))
            return

        self._active_mode = mode_label
        self._set_running_ui(True, mode_label)

        def reader(proc):
            docked = False
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    s = line.rstrip()
                    if not s:
                        continue
                    if dock_3d and not docked and "[3D-TWIN]" in s and self._vtest_app is not None:
                        m = re.search(r"(?:port=|127\.0\.0\.1:)(\d+)", s)
                        if m:
                            port_n = int(m.group(1))
                            docked = True
                            self._post_ui(
                                lambda pn=port_n: self._vtest_app.dock_3d_url(f"http://127.0.0.1:{pn}", switch=True)
                            )
                            self._log("[3D STÜDYO] Uygulama içi 3D ekran bağlandı.")
                            continue
                    s = re.sub(r"\s*\(port=\d+\)", "", s)
                    s = re.sub(r"(?<!\+)https?://127\.0\.0\.1:\d+/?", "3D Stüdyo", s)
                    self._log(s)
            except Exception:
                pass

        threading.Thread(target=reader, args=(self._proc,), daemon=True).start()

    def _selected_cam_index(self) -> int:
        val = self.var_cam_idx.get().strip()
        if val in self._cam_map:
            return int(self._cam_map[val])
        head = val.split("—")[0].strip()
        return int(head) if head.isdigit() else 0

    def _preview_selected_camera(self):
        idx = self._selected_cam_index()
        cam_lbl = self.var_cam_idx.get()
        self._log(f"[KAMERA TEST] #{idx} ({cam_lbl}) canlı önizleme açılıyor...")
        if hasattr(self, "_cam_prev_stop") and self._cam_prev_stop is not None:
            self._cam_prev_stop.set()

        stop_evt = threading.Event()
        self._cam_prev_stop = stop_evt

        from PIL import Image, ImageTk
        win = tk.Toplevel(self)
        win.title(f"Kamera Önizleme — {cam_lbl}")
        win.configure(bg=BG)
        pw, ph = self._px(640), self._px(360)

        prev_box = tk.Frame(win, bg="#000000", width=pw, height=ph)
        prev_box.pack(padx=self._px(10), pady=(self._px(10), self._px(6)))
        prev_box.pack_propagate(False)
        lbl_img = tk.Label(prev_box, bg="#000000", text="Kamera açılıyor...", fg=MUTED, font=("Segoe UI", 10))
        lbl_img.pack(fill="both", expand=True)
        lbl_info = tk.Label(
            win, text=f"Kamera #{idx} bağlanıyor ({cam_lbl})...",
            bg=BG, fg=FG, font=("Segoe UI", 9, "bold"), justify="center", wraplength=pw,
        )
        lbl_info.pack(padx=self._px(10), pady=(0, self._px(8)))

        def close_prev():
            stop_evt.set()
            try:
                win.destroy()
            except Exception:
                pass

        win.protocol("WM_DELETE_WINDOW", close_prev)
        self._make_btn(win, "Tamam / Kapat", BLUE, BLUE_HOV, close_prev, font_sz=9).pack(pady=(0, self._px(10)))

        def worker():
            import cv2
            import numpy as np
            os.environ["OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS"] = "0"
            backends = [getattr(cv2, "CAP_DSHOW", 0), getattr(cv2, "CAP_MSMF", 0), cv2.CAP_ANY]
            cap = None
            be_name = ""
            best_fr = None
            for be in backends:
                be_lbl = "DSHOW" if be == getattr(cv2, "CAP_DSHOW", -1) else ("MSMF" if be == getattr(cv2, "CAP_MSMF", -1) else "ANY")
                for use_mjpg in (True, False):
                    c = cv2.VideoCapture(idx, be)
                    if not c.isOpened():
                        c.release()
                        break
                    if use_mjpg:
                        c.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                        c.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                        c.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                    c.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    fr = None
                    for _ in range(12):
                        ok, f = c.read()
                        if ok and f is not None:
                            fr = f
                            if float(fr.std()) >= 2.0 or float(fr.mean()) >= 18.0:
                                break
                        time.sleep(0.03)
                    if fr is None:
                        c.release()
                        continue
                    cap = c
                    best_fr = fr
                    be_name = be_lbl
                    if float(fr.std()) >= 2.0 or float(fr.mean()) >= 18.0:
                        break
                    c.release()
                    cap = None
                if cap is not None:
                    break

            # Tüm sürücüler karanlık döndüyse bile en azından veri gönderen akışı aç
            if cap is None and best_fr is not None:
                for be in backends:
                    c = cv2.VideoCapture(idx, be)
                    if c.isOpened():
                        c.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                        c.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                        c.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                        cap = c
                        be_name = "DSHOW" if be == getattr(cv2, "CAP_DSHOW", -1) else "MSMF"
                        break

            if cap is None:
                def on_fail():
                    if stop_evt.is_set() or not win.winfo_exists():
                        return
                    self._log(f"[KAMERA TEST] #{idx} başarısız: Bu slotta açık kamera bulunamadı")
                    close_prev()
                    is_virt = ("sanal" in cam_lbl.lower() or "obs" in cam_lbl.lower() or "virtual" in cam_lbl.lower())
                    detail = (
                        "Bu cihaz bir sanal kameradır. Görüntü gelmesi için önce ilgili uygulamada (ör. OBS Studio → 'Sanal Kamerayı Başlat') yayını açın veya taret için gerçek kamerayı seçin."
                        if is_virt else
                        "Kameranın başka bir uygulama tarafından kilitlenmediğinden ve kablolu/USB bağlantısının aktif olduğundan emin olun, ardından 🔄 ile yenileyin."
                    )
                    messagebox.showwarning(
                        "Kamera Görüntüsü Alınamadı",
                        f"Seçili kamera (#{idx}): {cam_lbl}\n\n{detail}",
                    )
                self._post_ui(on_fail)
                return

            try:
                logged_once = False
                while not stop_evt.is_set():
                    ok, fr = cap.read()
                    if ok and fr is not None:
                        h, w = fr.shape[:2]
                        mean_v = float(fr.mean())
                        std_v = float(fr.std())
                        is_dark = (std_v < 2.0 and mean_v < 20.0)
                        rgb = cv2.cvtColor(cv2.resize(fr, (pw, ph), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
                        im = Image.fromarray(rgb)

                        def push_frame(img_pil=im, w_=w, h_=h, dark=is_dark, mv=mean_v, sv=std_v, bn=be_name):
                            if stop_evt.is_set() or not win.winfo_exists():
                                return
                            photo = ImageTk.PhotoImage(img_pil)
                            win._preview_photo = photo
                            lbl_img.configure(image=photo, text="")
                            if dark:
                                lbl_info.configure(
                                    text=f"⚠ Kamera #{idx} ({bn}, {w_}x{h_}) veri gönderiyor fakat görüntü TAMAMEN KARANLIK (parlaklık={mv:.1f}, sapma={sv:.2f}).\n"
                                         "Lens kapağı/önü kapalı olabilir veya kamerayı Type-C hub yerine doğrudan PC USB portuna takın.",
                                    fg="#fbbf24",
                                )
                            else:
                                lbl_info.configure(
                                    text=f"Kamera #{idx} canlı ve çalışıyor ({w_}x{h_} · {bn}) — Doğru kameraysa kapatıp 'CANLI SİSTEMİ BAŞLAT'a bas.",
                                    fg="#86efac",
                                )

                        self._post_ui(push_frame)
                        if not logged_once:
                            logged_once = True
                            self._log(f"[KAMERA TEST] #{idx} açıldı ({w}x{h} {be_name}, parlaklık={mean_v:.1f}, sapma={std_v:.2f}).")
                    time.sleep(0.06)
            finally:
                cap.release()

        threading.Thread(target=worker, daemon=True).start()

    def _start_live(self):
        if hasattr(self, "_cam_prev_stop") and self._cam_prev_stop is not None:
            self._cam_prev_stop.set()
        cmd = [PY_EXE, "-u", os.path.join(ROOT_DIR, "main.py")]
        if self.var_sim_servo.get():
            cmd.append("--sim")
        cam_i = str(self._selected_cam_index())
        if cam_i != "0":
            cmd.extend(["--camera", cam_i])
        m3d = self.var_3d_mode.get() or "web"
        dock_3d = False
        if m3d == "off":
            cmd.append("--no-3d")
        elif m3d == "web":
            cmd.extend(["--3d-mode", "web", "--no-open-3d"])
            dock_3d = True
        else:
            cmd.extend(["--3d-mode", m3d])
        lbl_m = {"web": "3D Stüdyo", "off": "Sadece Kamera"}.get(m3d, m3d)
        self._launch_cmd(cmd, f"Canlı Kamera ({lbl_m})", dock_3d=dock_3d)

    def _launch_video_3d(self, vpath: str, speed: float = 1.0,
                         all_target: bool = False, static_cam: bool = False,
                         engine: str = "web", friend_mode: str = "admin",
                         laser_mode: str = "gate", target_part: str = "chest",
                         show_skeleton: bool = True):
        if not vpath or not os.path.exists(vpath):
            messagebox.showwarning("Video Seçilmedi", "Lütfen geçerli bir .mp4 video dosyası seçin.")
            return
        spd_lbl = "Maks" if speed <= 0 else f"{speed:g}×"
        fm = "none" if all_target else str(friend_mode or "admin").strip().lower()
        if fm not in ("admin", "none"):
            fm = "admin"
        lm = str(laser_mode or "gate").strip().lower()
        if lm not in ("gate", "always", "off"):
            lm = "gate"
        tp = "head" if str(target_part or "chest").strip().lower() == "head" else "chest"
        cmd = [
            PY_EXE, "-u", os.path.join(ROOT_DIR, "main.py"),
            "--video", vpath, "--3d-mode", "web", "--no-open-3d",
            "--speed", f"{speed:g}", "--friend-mode", fm,
            "--laser-mode", lm, "--target-part", tp,
        ]
        if not show_skeleton:
            cmd.append("--no-skeleton")
        if static_cam:
            cmd.append("--static-cam")
        self._launch_cmd(cmd, f"3D Stüdyo ({spd_lbl} · {os.path.basename(vpath)})", dock_3d=True)

    def _on_close(self):
        if hasattr(self, "_cam_prev_stop") and self._cam_prev_stop is not None:
            self._cam_prev_stop.set()
        if self._vtest_app is not None:
            try:
                self._vtest_app.shutdown()
            except Exception:
                pass
        if self._proc is not None and self._proc.poll() is None:
            self._stop_running()
        self.destroy()


if __name__ == "__main__":
    try:
        app = ControlPanelApp()
        app.mainloop()
    except Exception:
        import traceback
        msg = traceback.format_exc()
        try:
            ctypes.windll.user32.MessageBoxW(0, msg, "Pan-Tilt Lazer Taret — Başlatma Hatası", 0x10)
        except Exception:
            print(msg)
