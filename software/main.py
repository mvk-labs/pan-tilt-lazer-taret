#!/usr/bin/env python3
"""
Lazer Taret: YOLO ile hedef takibi yapan pan-tilt kamera (Windows / PC)
Not: Seri port ("auto") olarak ayarlıdır; Arduino'yu hangi USB portuna
takarsan tak (COM3, COM5, COM20 vb.) otomatik olarak bulur ve bağlanır!

Çalıştırma:
    python main.py              # Arduino'yu otomatik bulur
    python main.py --sim        # Arduino olmadan (sanal servo) dene
    python main.py --camera 1   # farklı kamera

Tuşlar (görüntü penceresi seçiliyken):
    q / ESC  çıkış                     t  takibi aç/kapat
    l        lazer modu (Oto/Man/Kapa) h  başlangıç konumu (Pan=90°, Tilt=45°)
    TAB      sonraki hedefe geç        r  hedef kilidini sıfırla (otomatik mod)
    k        hedef bölgesi (Gövde-Kalp / Kafa)
    i        iskelet çizimini aç/kapat v / b  HAM+NORMAL sesli video çek / durdur
    m        mikrofonu aç/kapat (kayıt sırasında da canlı çalışır)
    u        ses kaynağı (PC+MIC / MIC / PC / SESSIZ)
    f        dost/hedef modu (ADMIN / Herkes Hedef)
    g        tehdit puanı lazer kapısını aç/kapat (Varsayılan: AÇIK >=50)
    c        otonom yüz kontrolü (aktif bakış) aç/kapat (Varsayılan: AÇIK)
    z        devriye tarama (kimse yokken odayı tarama) aç/kapat (Varsayılan: AÇIK)
    o        paralaks ofsetini aç/kapa p  dinamik/sabit ofset modu
    [ / ]    ofset yukarı / aşağı      , / . ofset sol / sağ
    x        yatay yönü çevir          y  dikey yönü çevir
    w a s d  elle hareket (takibi kapatır)
    3        canlı 3D Stüdyo Dijital İkiz ekranını aç
    n        3D oda şablonu taramasını yeniden başlat
    Fare sol tık: hedefe tıklanırsa kilitlenir, boşluğa tıklanırsa oraya döner
"""

import argparse
import os
import queue
import sys
import time

# Windows MSMF kameranın 1280x720@30fps modunu hızlı açması için
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")

# Hem kök dizinden (main.py) hem de lazer_taret/main.py içinden çalışabilmesi için:
_HERE = os.path.dirname(os.path.abspath(__file__))
_TARET_DIR = _HERE if os.path.isdir(os.path.join(_HERE, "taret")) else os.path.join(_HERE, "lazer_taret")
if _TARET_DIR not in sys.path:
    sys.path.insert(0, _TARET_DIR)

import cv2

from taret.camera import Camera
from taret.config import load_config
from taret.controller import CameraGeometry, TrackingController, LaserOffsetCalculator
from taret.decision import PatrolScanner, TacticalDecisionEngine
from taret.detector import ActiveFaceGlance, Detector, IdentityRecognizer, TargetSelector, ThreatAnalyzer, POSE_SKELETON
from taret.link import SerialLink, SimLink
from taret.recorder import DualAudioVideoRecorder
from taret.twin3d import Twin3DServer, run_standalone_demo

WINDOW = "Lazer Taret"
JOG_STEP = 2.0


def draw_text_with_outline(frame, text, pos, scale=0.5, color=(0, 255, 0), thickness=1):
    # Golge ile ana yazi ayni thickness degerini kullanir; boylece uzun satirlarda karakter genisligi kaymaz.
    x, y = int(pos[0]), int(pos[1])
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (2, 2)):
        cv2.putText(frame, text, (x + dx, y + dy), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thickness, cv2.LINE_AA)
    cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, thickness, cv2.LINE_AA)


def draw_skeleton(frame, det, kpt_conf=0.30, active=True):
    """YOLO-Pose eklem noktalarını ve kemik bağlantılarını çizer."""
    kpts = det.keypoints
    if kpts is None or len(kpts) < 17:
        return
    bone_col = (255, 220, 0) if active else (130, 235, 110)
    joint_col = (0, 255, 255) if active else (170, 255, 170)
    thick = 2 if active else 1
    rad = 3 if active else 2

    for a, b in POSE_SKELETON:
        xa, ya, ca = kpts[a]
        xb, yb, cb = kpts[b]
        if ca >= kpt_conf and cb >= kpt_conf and xa > 0 and ya > 0 and xb > 0 and yb > 0:
            cv2.line(frame, (int(xa), int(ya)), (int(xb), int(yb)), bone_col, thick, cv2.LINE_AA)

    for idx in range(len(kpts)):
        x, y, c = kpts[idx]
        if c >= kpt_conf and x > 0 and y > 0:
            cv2.circle(frame, (int(x), int(y)), rad, joint_col, -1, cv2.LINE_AA)


def _threat_color(score, threshold=50.0):
    if score >= 68.0:
        return (40, 40, 255)    # Kırmızı (YUKSEK)
    if score >= threshold:
        return (0, 140, 255)    # Turuncu (TEHDIT - lazer eşiği)
    if score >= 30.0:
        return (0, 225, 255)    # Sarı (DIKKAT)
    return (90, 230, 90)        # Yeşil (NORMAL)


def _draw_threat_badge(frame, det, threshold=50.0):
    """Kişi kutusunun alt kenarına kompakt tehdit çubuğu ve sebep etiketi çizer."""
    h, w = frame.shape[:2]
    sc = float(det.threat_score)
    col = _threat_color(sc, threshold)
    x1 = max(6, int(det.x1))
    bw = max(90, min(180, int(det.x2 - det.x1)))
    bar_y = min(h - 26, max(44, int(det.y2) + 6))

    # Arka plan ve doluluk çubuğu
    cv2.rectangle(frame, (x1, bar_y), (x1 + bw, bar_y + 8), (35, 35, 35), -1)
    fill_w = int(round(bw * max(0.0, min(1.0, sc / 100.0))))
    if fill_w > 0:
        cv2.rectangle(frame, (x1, bar_y), (x1 + fill_w, bar_y + 8), col, -1)
    # Eşik çizgisi (40 puan çizgisi)
    th_x = x1 + int(round(bw * max(0.0, min(1.0, threshold / 100.0))))
    cv2.line(frame, (th_x, bar_y - 1), (th_x, bar_y + 9), (255, 255, 255), 1)
    cv2.rectangle(frame, (x1, bar_y), (x1 + bw, bar_y + 8), (180, 180, 180), 1)

    reasons = "+".join(det.threat_reasons[:2]) if det.threat_reasons else det.threat_level
    lbl = f"RISK {int(round(sc))} [{reasons}]"
    draw_text_with_outline(frame, lbl, (x1, min(h - 6, bar_y + 22)), scale=0.45, color=col, thickness=1)


_POI_COLORS = {
    "ADMIN":  (0, 220, 255),    # Sarı (Person of Interest: Admin / Dost)
    "THREAT": (45, 45, 255),    # Kırmızı (Tehdit Kilit)
    "WATCH":  (240, 240, 240),  # Beyaz (Analiz / Sakin İzleme)
    "YELLOW": (0, 220, 255),
    "RED":    (60, 70, 255),
    "WHITE":  (235, 235, 235),
    "CYAN":   (255, 230, 80),
}


def _draw_poi_reticle(frame, x1, y1, x2, y2, color, active=True):
    """Person of Interest ('The Machine') tarzı köşeli taktik retikül çizer."""
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    cl = max(12, min(32, int(min(bw, bh) * 0.16)))
    # İnce dış çerçeve
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 1)
    # Kalın köşe braketleri
    t = 3 if active else 2
    cv2.line(frame, (x1, y1), (x1 + cl, y1), color, t, cv2.LINE_AA)
    cv2.line(frame, (x1, y1), (x1, y1 + cl), color, t, cv2.LINE_AA)
    cv2.line(frame, (x2, y1), (x2 - cl, y1), color, t, cv2.LINE_AA)
    cv2.line(frame, (x2, y1), (x2, y1 + cl), color, t, cv2.LINE_AA)
    cv2.line(frame, (x1, y2), (x1 + cl, y2), color, t, cv2.LINE_AA)
    cv2.line(frame, (x1, y2), (x1, y2 - cl), color, t, cv2.LINE_AA)
    cv2.line(frame, (x2, y2), (x2 - cl, y2), color, t, cv2.LINE_AA)
    cv2.line(frame, (x2, y2), (x2, y2 - cl), color, t, cv2.LINE_AA)


def _draw_machine_panel(frame, state):
    """Sağ üst köşeye 'THE MACHINE // KARAR MOTORU' canlı durum ve karar günlüğü paneli çizer."""
    h, w = frame.shape[:2]
    logs = state.get("decision_logs", [])
    m_state = state.get("machine_state", "HAZIR")
    m_col = _POI_COLORS.get(state.get("machine_color", "WHITE"), (235, 235, 235))
    patrol_en = bool(state.get("patrol_enabled", True))

    pw = min(430, max(300, w // 3))
    n_lines = min(4, len(logs))
    ph = 56 + n_lines * 19 + (22 if state.get("laser") else 0)
    x2 = w - 12
    x1 = max(12, x2 - pw)
    y1 = 10
    y2 = min(h - 70, y1 + ph)

    # Yarı saydam koyu cam arka plan
    roi = frame[y1:y2, x1:x2]
    if roi.size > 0:
        dark = roi.copy()
        dark[:] = (16, 18, 22)
        cv2.addWeighted(dark, 0.65, roi, 0.35, 0.0, roi)
    cv2.rectangle(frame, (x1, y1), (x2, y2), m_col, 1)
    cv2.line(frame, (x1, y1), (x1 + 18, y1), m_col, 2)
    cv2.line(frame, (x2 - 18, y1), (x2, y1), m_col, 2)

    hdr = f"KARAR MOTORU // {m_state}"
    cv2.putText(frame, hdr, (x1 + 10, y1 + 21), cv2.FONT_HERSHEY_SIMPLEX, 0.50, m_col, 1, cv2.LINE_AA)
    sub = f"Devriye: {'ACIK' if patrol_en else 'KAPALI'} (z) | OtoYuz: {'ACIK' if state.get('glance_enabled', True) else 'KAPALI'} (c)"
    cv2.putText(frame, sub, (x1 + 10, y1 + 39), cv2.FONT_HERSHEY_SIMPLEX, 0.39, (185, 200, 210), 1, cv2.LINE_AA)
    cv2.line(frame, (x1 + 8, y1 + 46), (x2 - 8, y1 + 46), (70, 75, 85), 1)

    ly = y1 + 63
    for ts, msg, ckey in logs[-4:]:
        lcol = _POI_COLORS.get(ckey, (220, 220, 220))
        txt = f"[{ts}] {msg}"
        if len(txt) > 52:
            txt = txt[:49] + "..."
        cv2.putText(frame, txt, (x1 + 10, ly), cv2.FONT_HERSHEY_SIMPLEX, 0.40, lcol, 1, cv2.LINE_AA)
        ly += 19

    if state.get("laser"):
        cv2.circle(frame, (x1 + 16, ly - 2), 5, (0, 0, 255), -1)
        cv2.putText(frame, "LAZER AKTIF - TEHDIT KILITLI", (x1 + 28, ly + 3),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, (60, 70, 255), 2, cv2.LINE_AA)


def draw_overlay(frame, geom, dets, target, aim, state, draw_rec_ui=True):
    h, w = frame.shape[:2]
    cx, cy = w // 2, h // 2

    all_targets = state.get("all_targets", [])
    target_part = state.get("target_part", "chest")
    part_name = "KAFA" if target_part == "head" else "GOVDE / KALP"
    show_skel = state.get("show_skeleton", True)
    kpt_conf = state.get("kpt_conf", 0.30)
    threat_enabled = state.get("threat_enabled", True)
    threat_thresh = float(state.get("threat_threshold", 40.0))

    for d in dets:
        is_active = (target is not None and d is target)
        idx_num = (all_targets.index(d) + 1) if (d in all_targets) else None
        target_sub_box = d.head_box if target_part == "head" else d.chest_box
        id_name = (d.identity or "YABANCI").upper()
        id_tag = f"{id_name} %{int(round(d.identity_conf * 100))}" if d.identity_conf > 0 else id_name
        tid_tag = f" ID:{d.track_id}" if d.track_id is not None else ""
        poi_role = getattr(d, "poi_role", "ADMIN" if d.is_friendly else "WATCH")
        box_col = _POI_COLORS.get(poi_role, (240, 240, 240))

        if show_skel:
            draw_skeleton(frame, d, kpt_conf=kpt_conf, active=is_active)

        _draw_poi_reticle(frame, d.x1, d.y1, d.x2, d.y2, box_col, active=is_active)

        if target_sub_box is not None and (is_active or poi_role == "THREAT"):
            bx1, by1, bx2, by2 = [int(v) for v in target_sub_box]
            sub_col = (45, 45, 255) if poi_role == "THREAT" else (0, 220, 255)
            cv2.rectangle(frame, (bx1, by1), (bx2, by2), sub_col, 2 if is_active else 1)
            if is_active:
                draw_text_with_outline(frame, part_name, (bx1, max(18, by1 - 6)),
                                       scale=0.48, color=sub_col, thickness=1)

        if poi_role == "ADMIN":
            m_lbl = "MANUEL" if (is_active and state.get("manual_target")) else ("TAKIP" if is_active else "DOST")
            hdr = f"ADMIN [{m_lbl}]{tid_tag} - {id_tag}"
        elif poi_role == "THREAT":
            m_lbl = "MANUEL" if (is_active and state.get("manual_target")) else "TEHDIT KILIT"
            hdr = f"#{idx_num} [{m_lbl}]{tid_tag} - {id_tag}" if idx_num else f"[{m_lbl}]{tid_tag} - {id_tag}"
        else:
            p_tag = getattr(d, "poi_tag", "IZLEME")
            if is_active:
                hdr = f"#{idx_num} [{p_tag}]{tid_tag} - {id_tag}" if idx_num else f"[{p_tag}]{tid_tag} - {id_tag}"
            else:
                hdr = f"#{idx_num} [TAB:{p_tag}]{tid_tag}" if idx_num else f"[{p_tag}]{tid_tag}"

        draw_text_with_outline(
            frame, hdr, (int(d.x1), max(22, int(d.y1) - 8)),
            scale=0.54 if is_active else 0.48, color=box_col, thickness=2 if is_active else 1,
        )

        if threat_enabled:
            _draw_threat_badge(frame, d, threshold=threat_thresh)

    # Lazer nişangahı koordinatları (Kamera merkezi + Paralaks ofseti)
    aim_cx = int(cx + state["offset"][0])
    aim_cy = int(cy + state["offset"][1])

    # Kamera optik merkezini hafif gri artı ile göster
    cv2.drawMarker(frame, (cx, cy), (120, 120, 120), cv2.MARKER_CROSS, 16, 1)

    # Lazer nişangahı ve ölü bölge dairesi
    db_px = max(3, int(geom.angle_to_pixels(state["deadband"])))
    laser_color = (0, 0, 255) if state["laser"] else (255, 160, 0)
    cv2.circle(frame, (aim_cx, aim_cy), db_px, laser_color, 1)
    cv2.drawMarker(frame, (aim_cx, aim_cy), laser_color, cv2.MARKER_CROSS, 28, 2)
    cv2.putText(frame, "LAZER", (aim_cx + 8, aim_cy - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, laser_color, 1)

    if aim is not None:
        ax, ay = int(aim[0]), int(aim[1])
        cv2.drawMarker(frame, (ax, ay), (255, 0, 255), cv2.MARKER_CROSS, 24, 2)
        # Hedef ile lazer nişangahı arasına çizgi çek
        cv2.line(frame, (aim_cx, aim_cy), (ax, ay), (255, 0, 255), 1)

    # Hedef durumu metni
    if target is not None:
        t_idx = state.get("target_idx", 1)
        t_tot = state.get("target_total", 1)
        m_txt = "MANUEL (TAB)" if state.get("manual_target") else "OTO (EN YAKIN)"
        role_lbl = "Dost" if target.is_friendly else "Hedef"
        target_str = f"{role_lbl} #{t_idx}/{t_tot} [{m_txt}]"
    else:
        target_str = "YOK"

    part_desc = "GOVDE / KALP" if target_part == "chest" else "KAFA / YUZ"
    if state.get("glancing"):
        part_row = "YUZ KONTROLU [OTONOM] (c)"
    else:
        g_tag = "OtoYuz:ACIK" if state.get("glance_enabled", True) else "OtoYuz:KAPALI"
        part_row = f"{part_desc} (k) | {g_tag} (c)"
    if not threat_enabled:
        threat_str = "KAPALI (g: ac)"
    elif target is not None:
        r_txt = "+".join(target.threat_reasons[:2]) if target.threat_reasons else target.threat_level
        threat_str = f"{int(round(target.threat_score))}/100 [{r_txt}] (esik:{int(threat_thresh)}, g)"
    else:
        threat_str = f"BEKLEMEDE (esik:{int(threat_thresh)}, g: kapa)"

    rows = [
        ("FPS:",      f"{state['fps']:.1f}"),
        ("Takip:",    "ACIK" if state["tracking"] else "KAPALI"),
        ("Hedef:",    target_str),
        ("Tehdit:",   threat_str),
        ("Kimlik:",   f"{state.get('friend_mode_desc', 'KAPALI')} (f: degistir)"),
        ("Bolge:",    part_row),
        ("Lazer:",    f"{state['laser_desc']}"),
        ("Ofset:",    f"x={state['offset'][0]:+4.1f} y={state['offset'][1]:+4.1f} px ({state['offset_mode']})"),
        ("Baglanti:", f"{state['link']}"),
        ("Servo:",    f"Pan={state['pos'][0]:6.1f}  Tilt={state['pos'][1]:5.1f}"),
        ("Komut:",    f"Pan={state['cmd'][0]:6.1f}  Tilt={state['cmd'][1]:5.1f}"),
        ("Hata:",     f"x={state['err'][0]:+5.1f} deg  y={state['err'][1]:+5.1f} deg"),
    ]
    y = 26
    for lbl, val in rows:
        draw_text_with_outline(frame, lbl, (12, y), scale=0.52, color=(150, 255, 150), thickness=1)
        draw_text_with_outline(frame, val, (104, y), scale=0.52, color=(0, 255, 0), thickness=1)
        y += 23

    _draw_machine_panel(frame, state)

    if draw_rec_ui:
        _draw_record_controls(frame, state)

    if state["status"]:
        cv2.putText(frame, state["status"], (10, h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
    return frame


def _draw_record_controls(frame, state):
    """Sağ alt köşeye MIC, VIDEO CEK ve DURDUR butonlarını çizer (HAM+NORMAL + PC+MIC ses)."""
    h, w = frame.shape[:2]
    btn_mic, btn_rec, btn_stop = _record_button_rects(w, h)
    audio_lbl = state.get("audio_label", "PC+MIC")
    mic_on = bool(state.get("mic_enabled", True))
    if mic_on:
        _draw_button(frame, btn_mic, "MIC: ACIK", (30, 105, 115), (70, 230, 240), (255, 255, 255))
    else:
        _draw_button(frame, btn_mic, "MIC: KAPALI", (45, 40, 120), (100, 100, 235), (235, 235, 235))

    is_rec = bool(state.get("recording"))
    if is_rec:
        secs = int(state.get("rec_secs", 0))
        rec_info = f"KAYIT {secs // 60:02d}:{secs % 60:02d} [{audio_lbl}]"
        cv2.circle(frame, (btn_mic[0] + 10, btn_mic[1] - 14), 6, (0, 0, 255), -1)
        draw_text_with_outline(frame, rec_info, (btn_mic[0] + 22, btn_mic[1] - 9),
                               scale=0.50, color=(120, 140, 255), thickness=1)
        _draw_button(frame, btn_rec, "KAYITTA...", (30, 30, 170), (80, 80, 255), (255, 255, 255))
        _draw_button(frame, btn_stop, "DURDUR", (0, 110, 235), (0, 210, 255), (255, 255, 255))
    else:
        draw_text_with_outline(frame, f"HAM+NORMAL [{audio_lbl}] (m: mic, u: ses)",
                               (btn_mic[0], btn_mic[1] - 9),
                               scale=0.45, color=(190, 235, 190), thickness=1)
        _draw_button(frame, btn_rec, "VIDEO CEK", (28, 125, 42), (0, 240, 90), (255, 255, 255))
        _draw_button(frame, btn_stop, "DURDUR", (45, 45, 52), (105, 105, 115), (155, 155, 165))


def _record_button_rects(w, h):
    """Pencere sağ altında (MIC, VIDEO CEK, DURDUR) buton koordinatlarını döndürür."""
    btn_mic = (max(10, w - 472), max(10, h - 56), max(120, w - 320), max(46, h - 14))
    btn_rec = (max(130, w - 310), max(10, h - 56), max(250, w - 166), max(46, h - 14))
    btn_stop = (max(260, w - 156), max(10, h - 56), max(370, w - 14), max(46, h - 14))
    return btn_mic, btn_rec, btn_stop


def _draw_button(frame, rect, text, bg_color, border_color, text_color):
    x1, y1, x2, y2 = rect
    cv2.rectangle(frame, (x1, y1), (x2, y2), bg_color, -1)
    cv2.rectangle(frame, (x1, y1), (x2, y2), border_color, 2)
    sz, _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.58, 2)
    tx = x1 + max(4, ((x2 - x1) - sz[0]) // 2)
    ty = y1 + max(18, ((y2 - y1) + sz[1]) // 2)
    cv2.putText(frame, text, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.58, text_color, 2, cv2.LINE_AA)


def main():
    os.chdir(_TARET_DIR)

    ap = argparse.ArgumentParser(description="YOLO lazer taret")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--sim", action="store_true", help="Arduino olmadan sanal servo ile çalış")
    ap.add_argument("--camera", type=int, help="Kamera index (config'i ezer)")
    ap.add_argument("--port", help="Seri port, ör. COM20 (config'i ezer; varsayılan: auto)")
    ap.add_argument("--no-track", action="store_true", help="Takip kapalı başla")
    ap.add_argument("--record", action="store_true",
                    help="Başlangıçta yazısız/kutusuz temiz video kaydı başlat")
    ap.add_argument("--veri-modu", action="store_true",
                    help="Eğitim verisi çekim modu (lazer kapalı bekler, VIDEO CEK / DURDUR butonlarıyla kaydeder)")
    ap.add_argument("--person", default="ADMIN",
                    help="Kayıt klasörü kişi/etiket adı (varsayılan: ADMIN)")
    ap.add_argument("--record-dir", default=None,
                    help="Kayıtların yazılacağı özel klasör yolu")
    ap.add_argument("--record-laser", action="store_true",
                    help="--record modunda lazeri açık tut (varsayılan: eğitim temizliği için kapalı)")
    ap.add_argument("--no-3d", action="store_true",
                    help="Arka planda çalışan canlı 3D dijital ikizi kapat")
    ap.add_argument("--3d-mode", dest="mode_3d", choices=("auto", "web"), default="web",
                    help="3D motor seçimi: web (3D Stüdyo — varsayılan)")
    ap.add_argument("--no-open-3d", action="store_true",
                    help="3D dijital ikiz penceresini başlangıçta otomatik açma ('3' tuşuyla elle açılır)")
    ap.add_argument("--demo-3d", action="store_true",
                    help="Kamera/Arduino olmadan canlı 3D taktik simülasyon demosunu başlat")
    ap.add_argument("--video", default=None,
                    help="Gerçek test videosu (.mp4) ile canlı 3D simülasyon & oda haritalama")
    ap.add_argument("--all-target", action="store_true",
                    help="Video simülasyonunda dost tanımayı kapat (herkesi hedef say)")
    ap.add_argument("--friend-mode", dest="friend_mode", choices=("admin", "none"), default=None,
                    help="Dost/hedef modu: admin (ADMIN Dost), none (Herkes Hedef)")
    ap.add_argument("--laser-mode", dest="laser_mode", choices=("gate", "always", "off"), default=None,
                    help="Lazer modu: gate (Risk>=50), always (Her yabanci), off (Kapali)")
    ap.add_argument("--target-part", dest="target_part", choices=("chest", "head"), default=None,
                    help="Hedef bolgesi: chest (Govde/Kalp), head (Kafa/Yuz)")
    ap.add_argument("--no-skeleton", action="store_true", help="Iskelet cizimini baslangicta kapat")
    ap.add_argument("--static-cam", action="store_true",
                    help="Video simülasyonunda sabit kamera varsay")
    ap.add_argument("--speed", type=float, default=1.0,
                    help="Video simülasyonu oynatma hızı (0.5, 1.0, 2.0; 0=Maks)")
    ap.add_argument("--port-3d", type=int, default=8765,
                    help="Canlı 3D simülasyon web arayüzü portu (varsayılan: 8765)")
    args = ap.parse_args()

    init_fmode = "none" if args.all_target else (args.friend_mode or "admin")
    init_lmode = args.laser_mode or "gate"
    init_tpart = args.target_part or "chest"
    init_skel = not bool(args.no_skeleton)
    if args.demo_3d or args.video:
        run_standalone_demo(
            port=args.port_3d, open_browser=(not args.no_open_3d), video_path=args.video,
            all_target=args.all_target, static_cam=args.static_cam, speed=args.speed,
            friend_mode=init_fmode, laser_mode=init_lmode,
            target_part=init_tpart, show_skeleton=init_skel,
        )
        return

    cfg = load_config(args.config)
    if args.camera is not None:
        cfg["camera"]["index"] = args.camera
    if args.port:
        cfg["serial"]["port"] = args.port
    S, C, L = cfg["servo"], cfg["control"], cfg["laser"]
    home = (S["pan_home"], S["tilt_home"])

    # --- 1) YOLO-Pose + BoT-SORT modeli
    dc = cfg["detector"]
    kpt_conf = float(dc.get("kpt_conf", 0.30))
    detector = Detector(
        dc["model"], dc["confidence"], dc["imgsz"], dc["classes"],
        kpt_conf=kpt_conf, tracker=dc.get("tracker", "botsort_taret.yaml"),
    )
    ic = cfg.get("identity", {})
    if ic.get("enabled", True) and not args.veri_modu:
        identity_rec = IdentityRecognizer(
            yunet_model=ic.get("yunet_model", "models/face_detection_yunet_2023mar.onnx"),
            arcface_model=ic.get("arcface_model", "models/arcface/w600k_r50.onnx"),
            sface_model=ic.get("sface_model", "models/face_recognition_sface_2021dec.onnx"),
            gallery=ic.get("gallery", "models/face_gallery_arcface.npz"),
            verify_threshold=float(ic.get("verify_threshold", 0.34)),
            recheck_interval_s=float(ic.get("recheck_interval_s", 0.45)),
        )
    else:
        identity_rec = None

    cfg_friends = [str(x).strip().lower() for x in ic.get("friendly_classes", ["admin"])]
    friend_modes = [
        ("DOST: ADMIN", cfg_friends),
        ("HERKES HEDEF", []),
    ]
    if not (identity_rec and identity_rec.enabled):
        friend_mode_idx = 1
    else:
        friend_mode_idx = {"admin": 0, "none": 1}.get(init_fmode, 0)
    tg = cfg.get("targeting", {})
    th = cfg.get("threat", {})
    ag = cfg.get("active_glance", {})
    threat_analyzer = ThreatAnalyzer(
        enabled=(False if init_lmode == "always" else bool(th.get("enabled", True))),
        laser_threshold=float(th.get("laser_threshold", 50.0)),
        laser_release=float(th.get("laser_release", 35.0)),
        decay_per_sec=float(th.get("decay_per_sec", 18.0)),
        kpt_conf=max(0.35, kpt_conf),
    )
    face_glance = ActiveFaceGlance(
        enabled=bool(ag.get("enabled", True)),
        initial_delay_s=float(ag.get("initial_delay_s", 0.8)),
        max_duration_s=float(ag.get("max_duration_s", 2.8)),
        cooldown_s=float(ag.get("cooldown_s", 7.0)),
        min_rel_scale=float(ag.get("min_rel_scale", 0.36)),
        top_margin_frac=float(ag.get("top_margin_frac", 0.16)),
    )
    patrol = PatrolScanner(S, cfg.get("patrol", {}))
    decision_engine = TacticalDecisionEngine(max_logs=5)
    selector = TargetSelector(
        mode=tg.get("mode", "closest"),
        hysteresis_factor=float(tg.get("hysteresis_factor", 1.28)),
        switch_frames=int(tg.get("switch_frames", 12)),
        max_jump_frac=0.45,
        priority_min_score=float(th.get("priority_min_score", 52.0)),
        priority_margin=float(th.get("priority_margin", 15.0)),
    )

    # --- 2) Kamera & Kontrolcü & Paralaks Ofseti
    cc = cfg["camera"]
    cam = Camera(cc["index"], cc["width"], cc["height"], cc["fps"],
                 cc["flip_horizontal"], cc["flip_vertical"])
    if not cam.open():
        sys.exit(1)
    geom = CameraGeometry(cam.width, cam.height, cc["hfov_deg"])
    ctrl = TrackingController(S, C, geom)
    offset_calc = LaserOffsetCalculator(cfg.get("offset", {}))
    latency = cc["latency_s"]

    twin3d = None
    if not args.no_3d:
        twin3d = Twin3DServer(port=args.port_3d, hfov_deg=geom.hfov, vfov_deg=geom.vfov, demo_mode=False)
        if twin3d.start():
            if not args.no_open_3d:
                twin3d.open_browser(app_mode=True)
                print("[3D-TWIN] Canlı 3D Stüdyo penceresi açıldı.", flush=True)
            else:
                print("[3D-TWIN] Uygulama içi 3D Stüdyo bağlantısı hazır.", flush=True)
        else:
            twin3d = None

    # --- 3) Arduino (Otomatik port bulma)
    link = None
    if not args.sim:
        link = SerialLink(cfg["serial"]["port"], cfg["serial"]["baudrate"])
        if not link.connect():
            print("[uyarı] Arduino bulunamadı -> SİMÜLASYON modunda devam ediliyor")
            link = None
    if link is None:
        link = SimLink(home, ((S["pan_min"], S["pan_max"]), (S["tilt_min"], S["tilt_max"])),
                       S["max_speed_dps"], S["max_accel_dps2"])
    link.set_motion(S["max_speed_dps"], S["max_accel_dps2"])
    link.set_target(*home)
    link_name = "SIMULASYON" if link.simulated else str(link.ser.port)

    tracking = not args.no_track
    target_part = str(args.target_part or tg.get("target_part", "chest"))
    show_skeleton = False if args.no_skeleton else bool(tg.get("show_skeleton", True))
    auto_laser = False if (init_lmode == "off" or ((args.record or args.veri_modu) and not args.record_laser)) else bool(L.get("auto_laser", True))
    laser_on = False
    twin3d_cmd_q = queue.Queue()
    if twin3d is not None:
        twin3d.friend_mode = ("none" if friend_mode_idx == 1 else "admin")
        twin3d.laser_mode = ("off" if not auto_laser else ("gate" if threat_analyzer.enabled else "always"))
        twin3d.target_part = target_part
        twin3d.show_skeleton = bool(show_skeleton)
        twin3d.external_cmd_cb = lambda c: (twin3d_cmd_q.put(c) or {"ok": True})
    last_cmd = home
    last_send = 0.0
    last_seen = None
    went_home = True
    status = ""
    status_until = 0.0
    fps = 0.0
    last_seq = -1
    t_prev = time.monotonic()

    rec_armed = bool(args.record)
    rec_fps = min(30.0, max(15.0, float(cc.get("fps", 25.0) or 25.0)))
    audio_modes = [
        ("PC+MIC", True, True),
        ("SADECE MIC", False, True),
        ("SADECE PC", True, False),
        ("SESSIZ", False, False),
    ]
    audio_mode_idx = 0

    def set_status(msg, dur=2.5):
        nonlocal status, status_until
        status, status_until = msg, time.monotonic() + dur
        print(f"[durum] {msg}")

    recorder = DualAudioVideoRecorder(
        fps=rec_fps,
        base_dir=args.record_dir,
        fallback_root=_TARET_DIR,
        record_desktop=True,
        record_mic=True,
        status_cb=set_status,
    )

    def send_cmd(pan, tilt):
        nonlocal last_cmd, last_send
        pan, tilt = ctrl.clamp(pan, tilt)
        link.set_target(pan, tilt)
        last_cmd = (pan, tilt)
        last_send = time.monotonic()

    def on_mouse(event, x, y, flags, param):
        nonlocal tracking, went_home, last_seen, rec_armed
        if event == cv2.EVENT_LBUTTONDOWN:
            btn_mic, btn_rec, btn_stop = _record_button_rects(cam.width, cam.height)
            if btn_mic[0] <= x <= btn_mic[2] and btn_mic[1] <= y <= btn_mic[3]:
                now_on = recorder.toggle_mic()
                set_status(f"Mikrofon: {'ACIK' if now_on else 'KAPALI (SUSTURULDU)'}")
                return
            if btn_rec[0] <= x <= btn_rec[2] and btn_rec[1] <= y <= btn_rec[3]:
                if rec_armed or recorder.active:
                    set_status("Zaten kayit aliniyor (bitirmek icin DURDUR'a bas)")
                else:
                    rec_armed = True
                return
            if btn_stop[0] <= x <= btn_stop[2] and btn_stop[1] <= y <= btn_stop[3]:
                if rec_armed or recorder.active:
                    rec_armed = False
                    recorder.stop()
                else:
                    set_status("Aktif video kaydi yok (baslatmak icin VIDEO CEK'e bas)")
                return
            clicked_target, idx, total = selector.select_at_point(x, y)
            if clicked_target is not None:
                tracking = True
                ctrl.reset()
                last_seen = time.monotonic()
                went_home = False
                set_status(f"Hedef #{idx}/{total} secildi ve kilitlendi! (Manuel Kilit)")
            else:
                pos = link.position() or last_cmd
                cur_ofs = offset_calc.current()
                wp, wt, _ = ctrl.world_angles(x, y, pos, offset=cur_ofs)
                tracking = False
                ctrl.reset()
                went_home = False
                send_cmd(wp, wt)
                set_status(f"Tiklanan noktaya: pan={wp:.1f} tilt={wt:.1f}")

    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, min(1280, cam.width), min(720, cam.height))
    cv2.setMouseCallback(WINDOW, on_mouse)
    print(__doc__)

    try:
        while True:
            while not twin3d_cmd_q.empty():
                try:
                    c3 = twin3d_cmd_q.get_nowait()
                except queue.Empty:
                    break
                act3 = str(c3.get("action", "")).strip()
                if act3 == "set_friend_mode":
                    if identity_rec is not None and identity_rec.enabled:
                        fm3 = str(c3.get("mode", "admin")).strip().lower()
                        friend_mode_idx = {"admin": 0, "none": 1}.get(fm3, 0)
                        selector.reset()
                        ctrl.reset()
                        last_seen = None
                        set_status(f"Kimlik Modu: {friend_modes[friend_mode_idx][0]}")
                    else:
                        set_status("Kimlik tanima modeli aktif degil")
                elif act3 == "set_laser_mode":
                    lm3 = str(c3.get("mode", "gate")).strip().lower()
                    if lm3 == "gate":
                        auto_laser = True
                        threat_analyzer.enabled = True
                        threat_analyzer.reset()
                        set_status(f"Lazer Modu: OTO (Tehdit >= {int(threat_analyzer.laser_threshold)})")
                    elif lm3 == "always":
                        auto_laser = True
                        threat_analyzer.enabled = False
                        threat_analyzer.reset()
                        set_status("Lazer Modu: OTO (HER YABANCI)")
                    elif lm3 == "off":
                        auto_laser = False
                        laser_on = False
                        link.set_laser(0)
                        set_status("Lazer Modu: KAPALI")
                elif act3 == "set_target_part":
                    target_part = "head" if str(c3.get("part", "chest")).strip().lower() == "head" else "chest"
                    ctrl.reset()
                    set_status(f"Hedef Bolgesi: {'KAFA / YUZ' if target_part == 'head' else 'GOVDE / KALP'}")
                elif act3 == "set_skeleton":
                    show_skeleton = bool(c3.get("show", True))
                    set_status(f"Iskelet Cizimi: {'ACIK' if show_skeleton else 'KAPALI'}")

            seq, frame, ts = cam.read()
            if frame is None or seq == last_seq:
                link.keepalive()
                key = cv2.waitKey(2) & 0xFF
                if key in (ord("q"), 27):
                    break
                continue
            last_seq = seq
            frame = frame.copy()
            raw_frame = frame.copy()

            # İkili kayıt başlatma (HAM + NORMAL + PC+MIC ses)
            fh, fw = frame.shape[:2]
            if rec_armed and not recorder.active:
                if not recorder.start(fw, fh):
                    rec_armed = False

            dets = detector.detect(frame)
            now = time.monotonic()
            cur_mode_label, cur_friendly = friend_modes[friend_mode_idx]
            if identity_rec is not None and identity_rec.enabled:
                identity_rec.update(
                    frame, dets, now=now, friendly_classes=cur_friendly,
                    priority_tid=face_glance.glancing_tid,
                )
            threat_analyzer.update(dets, now=now, frame_h=cam.height, frame_w=cam.width)
            has_active_threat = decision_engine.classify_scene(
                dets, now=now, threat_enabled=threat_analyzer.enabled,
            )
            # Dost kişiler de takip edilir; ancak otomatik lazer yalnızca tehdit oluşturan yabancı hedefte açılır
            target_pool = dets
            target, aim = None, None
            glancing = False
            patrolling = False
            cur_offset = offset_calc.current()

            if tracking:
                target = selector.update(target_pool, cam.width, cam.height)
                # Sahnede aktif KIRMIZI tehdit varsa yüz kontrolüne vakit harcama -> doğrudan tehdide kilitlen!
                id_active = bool(identity_rec is not None and identity_rec.enabled and len(cur_friendly) > 0)
                glancing, glance_aim = face_glance.update(
                    target, now=now, frame_w=cam.width, frame_h=cam.height,
                    target_part=target_part,
                    identity_active=(id_active and not has_active_threat),
                    aim_err_deg=ctrl.last_error_deg,
                )
                if face_glance.last_event:
                    set_status(face_glance.last_event, 2.5)

                if target is not None:
                    was_patrolling = patrol.active
                    patrol.stop()
                    if selector.switched or face_glance.just_changed or was_patrolling:
                        # Hedef değiştiyse, yüz kontrolüne geçildiyse veya devriyeden çıkıldıysa hız kestirimini sıfırla
                        ctrl.reset()

                    # Dinamik ofset güncelleme (iskelet/kutu mesafe ölçeği ile)
                    scale_h = target.body_scale if target.body_scale > 0 else (target.y2 - target.y1)
                    cur_offset = offset_calc.update(scale_h)

                    if glancing and glance_aim is not None:
                        aim = glance_aim
                        # Yüz kontrolünde kameranın tam optik merkezini yüze çevir (lazer ofseti kapalı)
                        aim_offset = (0.0, 0.0)
                    else:
                        aim = target.aim_point(C["aim_y"], target_part=target_part)
                        aim_offset = cur_offset
                    t_frame = ts - latency
                    servo_at = link.position_at(t_frame) or last_cmd
                    ctrl.on_measurement(aim[0], aim[1], servo_at, t_frame, offset=aim_offset)
                    last_seen = now
                    went_home = False

                    # Otomatik lazer tetikleme: dostta ve yüz kontrolünde KESİNLİKLE kapalı, yabancıda tehdit eşiği (>=50, config.json: laser_threshold)
                    if auto_laser:
                        if target.is_friendly:
                            if laser_on:
                                laser_on = False
                                link.set_laser(0)
                                set_status("Dost takip ediliyor -> Lazer KAPALI")
                        elif glancing:
                            if laser_on:
                                laser_on = False
                                link.set_laser(0)
                        elif threat_analyzer.enabled and not target.threat_armed:
                            if laser_on:
                                laser_on = False
                                link.set_laser(0)
                                set_status(f"Tehdit azaldi (RISK:{int(round(target.threat_score))}) -> Lazer KAPALI")
                        elif not laser_on:
                            laser_on = True
                            link.set_laser(L["power"])
                            if threat_analyzer.enabled:
                                set_status(f"TEHDIT ALGILANDI (RISK:{int(round(target.threat_score))}) -> Lazer ACIK")
                            else:
                                set_status("Hedef yakalandi -> Lazer ACIK")

                    if (now - last_send) >= 1.0 / C["send_hz"]:
                        cmd = ctrl.command(now, last_cmd)
                        if cmd is not None:
                            send_cmd(*cmd)
                else:
                    # Hedef yoksa (veya dost olarak ayrıldıysa) eski hızla boşluğa kaymayı hemen kes
                    ctrl.reset()
                    cur_offset = offset_calc.current()
                    lost_for = (now - last_seen) if last_seen else 1e9
                    if lost_for > C["lost_hold_s"]:
                        selector.reset()
                        # Hedef kayboldu -> lazeri söndür
                        if laser_on and (auto_laser or L["auto_off_when_lost"]):
                            laser_on = False
                            link.set_laser(0)
                            set_status("Hedef kayboldu -> Lazer KAPALI")
                    if patrol.enabled and lost_for >= patrol.start_delay_s:
                        # Kimse yok: otonom devriye taraması (lazer kesinlikle kapalı)
                        p_cmd = patrol.step(now, link.position() or last_cmd)
                        if p_cmd is not None:
                            patrolling = True
                            went_home = False
                            if (now - last_send) >= 1.0 / C["send_hz"]:
                                send_cmd(*p_cmd)
                    elif lost_for > C["lost_home_s"] and not went_home:
                        patrol.stop()
                        send_cmd(*home)
                        went_home = True
                        set_status("Hedef yok, baslangic konumuna donuluyor")
            else:
                patrol.stop()
                # Takip kapalıyken otomatik lazer de kapalı kalsın
                if auto_laser and laser_on:
                    laser_on = False
                    link.set_laser(0)

            decision_engine.update_machine_state(
                tracking=tracking, target=target, glancing=glancing,
                patrolling=patrolling, manual_target=selector.is_manual,
            )

            link.keepalive()

            # FPS
            dt = now - t_prev
            t_prev = now
            if dt > 0:
                fps = 0.9 * fps + 0.1 * (1.0 / dt) if fps else 1.0 / dt

            pos = link.position() or last_cmd

            # Lazer durumu metni
            if auto_laser:
                if laser_on:
                    laser_desc = "OTO (YANIYOR)"
                elif glancing:
                    laser_desc = "OTO (YUZ KONTROL - KAPALI)"
                elif target is not None and target.is_friendly:
                    laser_desc = "OTO (DOST - KAPALI)"
                elif target is not None and threat_analyzer.enabled and not target.threat_armed:
                    laser_desc = f"OTO (SAKIN <{int(threat_analyzer.laser_threshold)} - KAPALI)"
                else:
                    laser_desc = "OTO (BEKLEMEDE)"
            else:
                laser_desc = "MANUEL ACIK" if laser_on else "MANUEL KAPALI"

            if not offset_calc.enabled:
                offset_mode = "KAPALI"
            elif offset_calc.dynamic:
                offset_mode = "DINAMIK"
            else:
                offset_mode = "SABIT"

            state = {
                "fps": fps,
                "tracking": tracking,
                "laser": laser_on or link.laser_level > 0,
                "laser_desc": laser_desc,
                "auto_laser": auto_laser,
                "offset": cur_offset,
                "offset_mode": offset_mode,
                "link": link_name,
                "pos": pos,
                "cmd": last_cmd,
                "err": ctrl.last_error_deg if target is not None else (0.0, 0.0),
                "deadband": C["deadband_deg"],
                "status": status if now < status_until else "",
                "manual_target": selector.is_manual,
                "target_idx": selector.active_idx + 1,
                "target_total": len(selector.all_targets),
                "all_targets": selector.all_targets,
                "target_part": target_part,
                "show_skeleton": show_skeleton,
                "kpt_conf": kpt_conf,
                "friend_mode": ("none" if (not (identity_rec and identity_rec.enabled) or friend_mode_idx == 1) else "admin"),
                "laser_mode": ("off" if not auto_laser else ("gate" if threat_analyzer.enabled else "always")),
                "friend_mode_desc": cur_mode_label if (identity_rec and identity_rec.enabled) else "KAPALI",
                "threat_enabled": threat_analyzer.enabled,
                "threat_threshold": threat_analyzer.laser_threshold,
                "glancing": glancing,
                "glance_enabled": face_glance.enabled,
                "patrol_enabled": patrol.enabled,
                "patrolling": patrolling,
                "machine_state": decision_engine.machine_state,
                "machine_color": decision_engine.state_color_key,
                "decision_logs": decision_engine.log_entries,
                "recording": recorder.active,
                "rec_frames": recorder.frames,
                "rec_secs": recorder.elapsed_s,
                "audio_label": recorder.audio_label,
                "mic_enabled": recorder.mic_enabled,
            }
            vis = draw_overlay(frame, geom, dets, target, aim, state, draw_rec_ui=False)
            if twin3d is not None:
                twin3d.push_live_frame(frame, geom, dets, target, state, S)
            if recorder.active:
                recorder.write_pair(raw_frame, vis, time.monotonic())
            _draw_record_controls(vis, state)
            cv2.imshow(WINDOW, vis)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break

            if key in (9, ord("\t")):
                res = selector.cycle_target()
                if res is not None:
                    _, idx, total = res
                    ctrl.reset()
                    last_seen = time.monotonic()
                    went_home = False
                    set_status(f"Manuel Hedef: Hedef #{idx}/{total} (TAB: Sonraki, R: Otomatik)")
                else:
                    set_status("Gecilecek baska hedef yok")
            elif key == ord("t"):
                tracking = not tracking
                ctrl.reset()
                selector.reset()
                last_seen = None
                set_status(f"Takip {'ACIK' if tracking else 'KAPALI'}")
            elif key == ord("l"):
                # Lazer modu geçişi: OTO -> MANUEL ACIK -> MANUEL KAPALI
                if auto_laser:
                    auto_laser = False
                    laser_on = True
                    link.set_laser(L["power"])
                    set_status(f"Lazer: MANUEL ACIK (Guc={L['power']})")
                elif laser_on:
                    laser_on = False
                    link.set_laser(0)
                    set_status("Lazer: MANUEL KAPALI")
                else:
                    auto_laser = True
                    laser_on = False
                    link.set_laser(0)
                    set_status("Lazer: OTOMATIK MOD (hedef gorunce yanacak)")
            elif key == ord("o"):
                offset_calc.enabled = not offset_calc.enabled
                set_status(f"Paralaks Ofseti: {'ACIK' if offset_calc.enabled else 'KAPALI'}")
            elif key == ord("p"):
                offset_calc.dynamic = not offset_calc.dynamic
                set_status(f"Ofset Modu: {'DINAMIK (mesafeye gore)' if offset_calc.dynamic else 'SABIT'}")
            elif key == ord("["):
                offset_calc.adjust(dy=-2.0)
                set_status(f"Ofset Y: {offset_calc.curr_y:.1f} px (yukari alindi)")
            elif key == ord("]"):
                offset_calc.adjust(dy=2.0)
                set_status(f"Ofset Y: {offset_calc.curr_y:.1f} px (asagi alindi)")
            elif key == ord(","):
                offset_calc.adjust(dx=-2.0)
                set_status(f"Ofset X: {offset_calc.curr_x:.1f} px (sola alindi)")
            elif key == ord("."):
                offset_calc.adjust(dx=2.0)
                set_status(f"Ofset X: {offset_calc.curr_x:.1f} px (saga alindi)")
            elif key == ord("h"):
                tracking = False
                patrol.stop()
                ctrl.reset()
                send_cmd(*home)
                went_home = True
                set_status("Baslangic konumu (takip kapali)")
            elif key == ord("r"):
                selector.reset()
                face_glance.reset()
                patrol.stop()
                ctrl.reset()
                last_seen = None
                set_status("Hedef kilidi sifirlandi -> Otomatik En Yakin moduna donuldu")
            elif key == ord("c"):
                face_glance.enabled = not face_glance.enabled
                face_glance.reset()
                set_status(f"Otonom Yuz Kontrolu (Aktif Bakis): {'ACIK' if face_glance.enabled else 'KAPALI'}")
            elif key == ord("z"):
                patrol.enabled = not patrol.enabled
                if not patrol.enabled:
                    patrol.stop()
                set_status(f"Otonom Devriye Tarama: {'ACIK' if patrol.enabled else 'KAPALI'}")
            elif key == ord("k"):
                target_part = "head" if target_part == "chest" else "chest"
                ctrl.reset()
                set_status(f"Hedef Bolgesi: {'GOVDE / KALP' if target_part == 'chest' else 'KAFA / YUZ'}")
            elif key == ord("i"):
                show_skeleton = not show_skeleton
                set_status(f"Iskelet Cizimi: {'ACIK' if show_skeleton else 'KAPALI'}")
            elif key == ord("f"):
                if identity_rec is not None and identity_rec.enabled:
                    friend_mode_idx = (friend_mode_idx + 1) % len(friend_modes)
                    selector.reset()
                    ctrl.reset()
                    last_seen = None
                    set_status(f"Kimlik Modu: {friend_modes[friend_mode_idx][0]}")
                else:
                    set_status("Kimlik tanima modeli aktif degil")
            elif key == ord("g"):
                threat_analyzer.enabled = not threat_analyzer.enabled
                threat_analyzer.reset()
                if threat_analyzer.enabled:
                    set_status(f"Tehdit Puani Kapisi: ACIK (Lazer >= {int(threat_analyzer.laser_threshold)})")
                else:
                    set_status("Tehdit Puani Kapisi: KAPALI (Her yabancida lazer acilir)")
            elif key == ord("m"):
                now_on = recorder.toggle_mic()
                set_status(f"Mikrofon: {'ACIK' if now_on else 'KAPALI (SUSTURULDU)'}")
            elif key == ord("u"):
                if rec_armed or recorder.active:
                    set_status("Masaustu sesini degistirmek icin once kaydi durdurun (Mikrofon icin 'm' canli calisir)")
                else:
                    audio_mode_idx = (audio_mode_idx + 1) % len(audio_modes)
                    a_lbl, a_desk, a_mic = audio_modes[audio_mode_idx]
                    recorder.record_desktop = a_desk
                    recorder.set_mic_enabled(a_mic)
                    set_status(f"Ses Kaynagi: {a_lbl}")
            elif key == ord("v"):
                if not (rec_armed or recorder.active):
                    rec_armed = True
                else:
                    set_status("Kayit zaten acik (durdurmak icin 'b' veya DURDUR butonuna bas)")
            elif key == ord("b"):
                if rec_armed or recorder.active:
                    rec_armed = False
                    recorder.stop()
            elif key == ord(" "):
                if rec_armed or recorder.active:
                    rec_armed = False
                    recorder.stop()
                else:
                    rec_armed = True
            elif key == ord("x"):
                ctrl.pan_sign *= -1.0
                ctrl.reset()
                set_status(f"Yatay (Pan) yonu ters cevrildi ({'+' if ctrl.pan_sign > 0 else '-'})")
            elif key == ord("y"):
                ctrl.tilt_sign *= -1.0
                ctrl.reset()
                set_status(f"Dikey (Tilt) yonu ters cevrildi ({'+' if ctrl.tilt_sign > 0 else '-'})")
            elif key == ord("3"):
                if twin3d is not None:
                    twin3d.open_browser()
                    set_status("3D Stüdyo Dijital İkiz penceresi acildi")
                else:
                    set_status("3D Dijital Ikiz kapali (--no-3d ile baslatildi)")
            elif key == ord("n"):
                if twin3d is not None:
                    twin3d.mapper.trigger_scan()
                    set_status("3D oda sablonu taramasi yeniden baslatildi")
            elif key in (ord("w"), ord("a"), ord("s"), ord("d")):
                tracking = False
                ctrl.reset()
                dp = {ord("a"): -JOG_STEP, ord("d"): JOG_STEP}.get(key, 0.0) * ctrl.pan_sign
                dtl = {ord("w"): JOG_STEP, ord("s"): -JOG_STEP}.get(key, 0.0) * ctrl.tilt_sign
                send_cmd(last_cmd[0] + dp, last_cmd[1] + dtl)
                went_home = False
    except KeyboardInterrupt:
        pass
    finally:
        if twin3d is not None:
            twin3d.stop()
        recorder.close()
        if identity_rec is not None:
            identity_rec.close()
        print("Kapatılıyor: lazer kapatılıyor, servolar başlangıç konumuna dönüyor...")
        link.close(home=home)
        cam.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
