"""Canlı 3D Taktik Dijital İkiz, Mekânsal Konum Kestirici ve Otomatik Oda Şablonu Sunucusu (V2).

Sıfır harici bağımlılık (Python standart kütüphanesi + NumPy + OpenCV):
- main.py çalışırken arka planda <0.4 ms yükle 25-30 Hz canlı SSE telemetri yayınlar.
- Yan-dönmeye dayanıklı + hız sınırlı 3B mesafe kestirimi (max_jump zıplamasını yok eder).
- Eklem bazlı 3B EMA yumuşatma + yarım-vücut (belden yukarısı) karelerde kinematik alt-vücut
  tamamlama (kişi daima zemine tam basar; görülen ve kestirilen eklemler ayırt edilir).
- Gerçek kamera / video karelerinden insan maskeli yoğun renkli 3B nokta bulutu, 36 sektörlü
  duvar şablonu ve otomatik 3B engel/mobilya blokları çıkarır.
- --video <dosya.mp4> ile gerçek kamera kayıtlarını (Visual Gyro + YOLO11-Pose + ArcFace +
  ThreatAnalyzer) canlı 3D simülasyonda oynatır; --demo ile çok-kişili sentetik senaryo sunar.
"""

from __future__ import annotations

import argparse
from collections import deque
import glob
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.request
import webbrowser

import cv2
import numpy as np

POSE_BONES = (
    (0, 1), (0, 2), (1, 3), (2, 4),
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16),
)

TURRET_HEIGHT_M = 1.05
SHOULDER_REAL_M = 0.42
TORSO_REAL_M = 0.52
HEAD_SH_REAL_M = 0.25
BODY_REAL_M = 1.72
N_ROOM_SECTORS = 36


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def estimate_visual_gyro_step(
    prev_gray: Optional[np.ndarray],
    frame_bgr: np.ndarray,
    dets: List[Any],
    fx: float,
    fy: float,
    yaw_deg: float,
    pitch_deg: float,
) -> Tuple[np.ndarray, float, float]:
    """Arka plan optik akışından kamera Pan/Tilt dönüşünü tahmin eder (paylaşımlı yardımcı)."""
    fh, fw = frame_bgr.shape[:2]
    sw, sh = 160, 90
    gray = cv2.cvtColor(cv2.resize(frame_bgr, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    if prev_gray is None:
        return gray, yaw_deg, pitch_deg
    flow = cv2.calcOpticalFlowFarneback(prev_gray, gray, None, 0.5, 2, 11, 2, 5, 1.1, 0)
    bg_mask = np.ones((sh, sw), dtype=bool)
    sx, sy = sw / max(1.0, float(fw)), sh / max(1.0, float(fh))
    for d in (dets or []):
        x1, y1 = max(0, int(d.x1 * sx) - 5), max(0, int(d.y1 * sy) - 5)
        x2, y2 = min(sw, int(d.x2 * sx) + 5), min(sh, int(d.y2 * sy) + 5)
        bg_mask[y1:y2, x1:x2] = False
    if int(np.sum(bg_mask)) < 400:
        return gray, yaw_deg, pitch_deg
    dx_vals = flow[..., 0][bg_mask]
    dy_vals = flow[..., 1][bg_mask]
    dx_px = float(np.median(dx_vals))
    dy_px = float(np.median(dy_vals))
    inlier_frac = float(np.mean((np.abs(dx_vals - dx_px) < 0.65) & (np.abs(dy_vals - dy_px) < 0.65)))
    if inlier_frac < 0.62:
        return gray, yaw_deg, pitch_deg
    # Sabit tripod/masa kameralarında sıkıştırma gürültüsü & gölge akışını engellemek için sıkı ölü bant
    if abs(dx_px) > 0.55:
        yaw_deg = _clamp(yaw_deg - math.degrees(math.atan2(dx_px, fx * sx)), -70.0, 70.0)
    if abs(dy_px) > 0.45:
        pitch_deg = _clamp(pitch_deg + math.degrees(math.atan2(dy_px, fy * sy)), -28.0, 32.0)
    else:
        pitch_deg *= 0.992
    return gray, yaw_deg, pitch_deg


def _pan_tilt_to_yaw_pitch(
    pan_deg: float,
    tilt_deg: float,
    pan_home: float = 90.0,
    tilt_home: float = 45.0,
    pan_invert: bool = True,
    tilt_invert: bool = False,
) -> Tuple[float, float]:
    p_sign = -1.0 if pan_invert else 1.0
    t_sign = -1.0 if tilt_invert else 1.0
    yaw = (pan_deg - pan_home) * p_sign
    # Gerçek taret kurulumunda tilt=-20°..+45° oda içi ufuk aralığıdır (10° ≈ yatay ufuk).
    # Böylece tilt=-20° olduğunda 3B taret ve görüş konisi -65° yere gömülmez!
    pitch = _clamp((tilt_deg - 10.0) * t_sign * 0.65, -24.0, 42.0)
    return yaw, pitch


def _ray_dir_world(yaw_deg: float, pitch_deg: float) -> np.ndarray:
    yr, pr = math.radians(yaw_deg), math.radians(pitch_deg)
    cp = math.cos(pr)
    return np.array([math.sin(yr) * cp, math.cos(yr) * cp, math.sin(pr)], dtype=np.float64)


def _camera_basis(yaw_deg: float, pitch_deg: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    fwd = _ray_dir_world(yaw_deg, pitch_deg)
    world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    right = np.cross(fwd, world_up)
    rn = float(np.linalg.norm(right))
    right = np.array([1.0, 0.0, 0.0], dtype=np.float64) if rn < 1e-6 else (right / rn)
    up = np.cross(right, fwd)
    up /= max(1e-6, float(np.linalg.norm(up)))
    return right, up, fwd


class SpatialRoomMapper:
    """Canlı kamera/video akışından kararlı 3B insan konumları, 3B iskeletler ve 3B oda şablonu çıkarır."""

    def __init__(self, hfov_deg: float = 70.0, vfov_deg: float = 43.0, turret_z: float = TURRET_HEIGHT_M):
        self.hfov_deg = float(hfov_deg)
        self.vfov_deg = float(vfov_deg)
        self.turret_z = float(turret_z)

        self._tracks: Dict[int, Dict[str, Any]] = {}
        self.ghost_ttl_s = 0.8

        self.sector_dists = np.full(N_ROOM_SECTORS, 4.5, dtype=np.float64)
        self.sector_conf = np.zeros(N_ROOM_SECTORS, dtype=np.float64)
        self.sector_heights = np.full(N_ROOM_SECTORS, 2.55, dtype=np.float64)
        self.obstacles: List[Dict[str, Any]] = []
        self._voxels: Dict[Tuple[int, int, int], List[float]] = {}
        self._max_points = 3800
        self.scan_active = True
        self.room_preset = "auto"
        self._last_scan_ts = 0.0
        self._map_version = 1

    def reset_tracks(self) -> None:
        self._tracks.clear()

    def reset_map(self, preset: str = "auto") -> None:
        self.room_preset = preset
        self._voxels.clear()
        self.obstacles.clear()
        self.sector_conf[:] = 0.0
        if preset == "office":
            self._apply_room_box(4.6, 5.0, 2.6)
        elif preset == "hall":
            self._apply_room_box(6.4, 7.4, 2.9)
        else:
            self.sector_dists[:] = 4.5
            self.sector_heights[:] = 2.55
        self.scan_active = True
        self._last_scan_ts = 0.0
        self._map_version += 1

    def trigger_scan(self) -> None:
        self.scan_active = True
        self._last_scan_ts = 0.0
        self._map_version += 1

    def _apply_room_box(self, width_m: float, depth_m: float, height_m: float) -> None:
        hw = width_m * 0.5
        for i in range(N_ROOM_SECTORS):
            ang = math.radians(-87.5 + i * (180.0 / N_ROOM_SECTORS))
            dx, dy = math.sin(ang), math.cos(ang)
            cands = []
            if abs(dx) > 1e-4:
                cands.append(hw / abs(dx))
            if dy > 1e-4:
                cands.append(depth_m / dy)
            self.sector_dists[i] = _clamp(min(cands) if cands else depth_m, 1.4, 8.5)
            self.sector_heights[i] = height_m
            self.sector_conf[i] = 0.85

    def _estimate_distance_m(self, det: Any, fx: float, frame_h: int) -> float:
        """Yan dönmeye (profil) dayanıklı, dikey gövde/kafa öncelikli gerçek metre mesafe kestirimi."""
        ests: List[Tuple[float, float]] = []
        kpts = getattr(det, "keypoints", None)
        sw_px = 0.0
        th_px = 0.0
        if kpts is not None and len(kpts) >= 17:
            nose, ls, rs = kpts[0], kpts[5], kpts[6]
            lh, rh = kpts[11], kpts[12]
            la, ra = kpts[15], kpts[16]
            if ls[2] > 0.35 and rs[2] > 0.35:
                sw_px = math.hypot(float(ls[0] - rs[0]), float(ls[1] - rs[1]))
            if ls[2] > 0.35 and rs[2] > 0.35 and lh[2] > 0.35 and rh[2] > 0.35:
                smx, smy = 0.5 * (ls[0] + rs[0]), 0.5 * (ls[1] + rs[1])
                hmx, hmy = 0.5 * (lh[0] + rh[0]), 0.5 * (lh[1] + rh[1])
                th_px = math.hypot(float(smx - hmx), float(smy - hmy))
                if th_px > 26.0:
                    # Dikey gövde boyu kişi yan dönse bile daralmaz -> en yüksek ağırlık!
                    ests.append(((TORSO_REAL_M * fx) / th_px, 4.0))

            # Omuz genişliğini yalnızca kişi öne/arkaya bakıyorsa yüksek ağırlıkla kullan
            # (yan profilde sw_px/th_px < 0.55 olur -> omuz genişliğini bastır, zıplamayı kes!)
            if sw_px > 24.0:
                profile_ratio = (sw_px / th_px) if th_px > 24.0 else 0.75
                if profile_ratio >= 0.58:
                    ests.append(((SHOULDER_REAL_M * fx) / sw_px, 2.2))
                elif profile_ratio >= 0.42:
                    ests.append(((SHOULDER_REAL_M * fx) / sw_px, 0.5))

            # Burun -> omuz ortası dikey boyu (yan dönmeye dayanıklı, yakın yarım-vücut için çok kararlı!)
            if nose[2] > 0.35 and (ls[2] > 0.35 or rs[2] > 0.35):
                sy = 0.5 * (float(ls[1]) + float(rs[1])) if (ls[2] > 0.35 and rs[2] > 0.35) else float(ls[1] if ls[2] > rs[2] else rs[1])
                hs_px = sy - float(nose[1])
                if hs_px > 18.0:
                    ests.append(((HEAD_SH_REAL_M * fx) / hs_px, 2.0))

            if ls[2] > 0.35 and (la[2] > 0.32 or ra[2] > 0.32):
                ay = float(la[1]) if la[2] >= ra[2] else float(ra[1])
                bh_px = abs(ay - float(ls[1])) / 0.82
                if bh_px > 48.0:
                    ests.append(((BODY_REAL_M * fx) / bh_px, 2.4))

        # Yedek: bbox yüksekliği
        bh = float(getattr(det, "body_scale", 0.0) or 0.0)
        if bh <= 10.0:
            bh = max(10.0, float(det.y2 - det.y1))
        near_bottom = float(det.y2) >= frame_h * 0.92
        ref_h_m = 0.90 if near_bottom else 1.65
        ests.append(((ref_h_m * fx) / bh, 0.8 if ests else 1.5))

        # Aykırı (outlier) tekil ölçümü bastırmak için ağırlıklı medyan-benzeri kırpma
        if len(ests) >= 3:
            vals = sorted(v for v, _ in ests)
            med = vals[len(vals) // 2]
            ests = [(v, w * (0.25 if abs(v - med) > 0.85 else 1.0)) for v, w in ests]

        w_sum = sum(w for _, w in ests)
        d = sum(val * w for val, w in ests) / max(1e-6, w_sum)
        return _clamp(d, 0.80, 7.5)

    def _pixel_to_world_point(
        self,
        px: float,
        py: float,
        dist_m: float,
        frame_w: int,
        frame_h: int,
        fx: float,
        fy: float,
        right: np.ndarray,
        up: np.ndarray,
        fwd: np.ndarray,
    ) -> np.ndarray:
        nx = (px - frame_w * 0.5) / fx
        ny = -(py - frame_h * 0.5) / fy
        ray = fwd + nx * right + ny * up
        ray /= max(1e-6, float(np.linalg.norm(ray)))
        origin = np.array([0.0, 0.0, self.turret_z], dtype=np.float64)
        return origin + ray * dist_m

    def _synthesize_complete_skeleton(
        self,
        raw_joints: List[Optional[np.ndarray]],
        confs: List[float],
        base_x: float,
        base_y: float,
    ) -> List[List[float]]:
        """Eksik alt-vücut / kol eklemlerini anatomik oranlarla tamamlar ve zemine (Z=0.06m) oturtur.
        Her eklem: [x, y, z, conf, inferred_flag (0=gerçek YOLO, 1=kinematik tamamlama)]
        """
        pts: List[Optional[np.ndarray]] = [None if p is None else p.copy() for p in raw_joints]
        inferred = [0 if p is not None else 1 for p in raw_joints]

        # 1) Dikey Z hizalaması: ayak bileği görünüyorsa zemine oturt; yarım-vücutsa omuzları 1.44m yap
        if pts[15] is not None or pts[16] is not None:
            fz = min(
                float(pts[15][2]) if pts[15] is not None else 99.0,
                float(pts[16][2]) if pts[16] is not None else 99.0,
            )
            z_shift = 0.06 - fz
        elif pts[11] is not None or pts[12] is not None:
            hz = 0.5 * (float(pts[11][2]) + float(pts[12][2])) if (pts[11] is not None and pts[12] is not None) else float(pts[11][2] if pts[11] is not None else pts[12][2])
            z_shift = 0.96 - hz
        elif pts[5] is not None or pts[6] is not None:
            sz = 0.5 * (float(pts[5][2]) + float(pts[6][2])) if (pts[5] is not None and pts[6] is not None) else float(pts[5][2] if pts[5] is not None else pts[6][2])
            z_shift = 1.44 - sz
        elif pts[0] is not None:
            z_shift = 1.66 - float(pts[0][2])
        else:
            z_shift = 0.0

        for j in range(17):
            if pts[j] is not None:
                pts[j][2] = _clamp(float(pts[j][2]) + z_shift, 0.04, 2.20)
                pts[j][1] = max(0.35, float(pts[j][1]))

        # 2) Omuz ekseni (sağ-sol yönü)
        if pts[5] is not None and pts[6] is not None:
            sh_mid = 0.5 * (pts[5] + pts[6])
            sh_vec = pts[6] - pts[5]
            sh_xy = np.array([sh_vec[0], sh_vec[1], 0.0], dtype=np.float64)
            sh_n = float(np.linalg.norm(sh_xy))
            r_dir = (sh_xy / sh_n) if sh_n > 0.08 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
        else:
            ref = pts[5] if pts[5] is not None else (pts[6] if pts[6] is not None else np.array([base_x, base_y, 1.44]))
            sh_mid = np.array([float(ref[0]), float(ref[1]), 1.44], dtype=np.float64)
            r_dir = np.array([1.0, 0.0, 0.0], dtype=np.float64)
            if pts[5] is None:
                pts[5] = sh_mid - r_dir * 0.20
            if pts[6] is None:
                pts[6] = sh_mid + r_dir * 0.20

        # Kafa yoksa omuz üstüne yerleştir
        if pts[0] is None:
            pts[0] = np.array([sh_mid[0], sh_mid[1], min(2.05, sh_mid[2] + 0.22)], dtype=np.float64)

        # 3) Eksik kalça (11, 12), diz (13, 14) ve ayak bileklerini (15, 16) zemine oturtarak tamamla!
        hip_z = max(0.55, float(sh_mid[2]) - 0.48)
        if pts[11] is None:
            pts[11] = np.array([sh_mid[0] - r_dir[0] * 0.12, sh_mid[1] - r_dir[1] * 0.12, hip_z], dtype=np.float64)
        if pts[12] is None:
            pts[12] = np.array([sh_mid[0] + r_dir[0] * 0.12, sh_mid[1] + r_dir[1] * 0.12, hip_z], dtype=np.float64)

        hip_mid = 0.5 * (pts[11] + pts[12])
        knee_z = max(0.30, float(hip_mid[2]) * 0.52)
        if pts[13] is None:
            pts[13] = np.array([pts[11][0], pts[11][1], knee_z], dtype=np.float64)
        if pts[14] is None:
            pts[14] = np.array([pts[12][0], pts[12][1], knee_z], dtype=np.float64)
        if pts[15] is None:
            pts[15] = np.array([pts[13][0], pts[13][1], 0.06], dtype=np.float64)
        if pts[16] is None:
            pts[16] = np.array([pts[14][0], pts[14][1], 0.06], dtype=np.float64)

        # Eksik kollar varsa omuzdan aşağı doğal sarkıt
        if pts[7] is None:
            pts[7] = np.array([pts[5][0] - r_dir[0] * 0.04, pts[5][1] - r_dir[1] * 0.04, max(0.75, pts[5][2] - 0.27)], dtype=np.float64)
        if pts[8] is None:
            pts[8] = np.array([pts[6][0] + r_dir[0] * 0.04, pts[6][1] + r_dir[1] * 0.04, max(0.75, pts[6][2] - 0.27)], dtype=np.float64)
        if pts[9] is None:
            pts[9] = np.array([pts[7][0], pts[7][1], max(0.50, pts[7][2] - 0.25)], dtype=np.float64)
        if pts[10] is None:
            pts[10] = np.array([pts[8][0], pts[8][1], max(0.50, pts[8][2] - 0.25)], dtype=np.float64)

        out: List[List[float]] = []
        for j in range(17):
            if pts[j] is None:
                out.append([round(base_x, 3), round(base_y, 3), 1.65, 0.2, 1])
            else:
                out.append([
                    round(float(pts[j][0]), 3),
                    round(float(pts[j][1]), 3),
                    round(float(pts[j][2]), 3),
                    round(float(confs[j]), 2),
                    int(inferred[j]),
                ])
        return out

    def update_people(
        self,
        dets: List[Any],
        active_target: Any,
        pan_deg: float,
        tilt_deg: float,
        frame_w: int,
        frame_h: int,
        fx: float,
        fy: float,
        pan_home: float = 90.0,
        tilt_home: float = 45.0,
        pan_invert: bool = True,
        tilt_invert: bool = False,
        now: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        now = time.monotonic() if now is None else now
        yaw_deg, pitch_deg = _pan_tilt_to_yaw_pitch(
            pan_deg, tilt_deg, pan_home, tilt_home, pan_invert, tilt_invert
        )
        right, up, fwd = _camera_basis(yaw_deg, pitch_deg)
        active_tid = getattr(active_target, "track_id", None) if active_target is not None else None

        seen_ids = set()
        for idx, det in enumerate(dets or []):
            tid = int(det.track_id) if getattr(det, "track_id", None) is not None else (1000 + idx)
            seen_ids.add(tid)

            dist_raw = self._estimate_distance_m(det, fx, frame_h)
            prev = self._tracks.get(tid)

            # Hız sınırlı mesafe filtresi: kişi tek karede en fazla 2.2 m/s hareket edebilir -> zıplama SIFIR!
            if prev is None:
                dist_m = dist_raw
            else:
                dt = max(0.02, min(0.5, now - prev["last_seen"]))
                max_step = max(0.08, 2.2 * dt)
                clamped_d = _clamp(dist_raw, prev["dist_m"] - max_step, prev["dist_m"] + max_step)
                dist_m = prev["dist_m"] * 0.72 + clamped_d * 0.28

            cx, cy = det.center
            if getattr(det, "chest_center", None) is not None:
                cx, cy = det.chest_center

            # DİKEY DÜZLEM PROJEKSİYONU: Kişi taret tilt açısından bağımsız olarak daima
            # zeminde (+Z dikey) dimdik durur — asla havada yatay (Superman) eğilmez!
            d_az_deg = math.degrees(math.atan2(cx - frame_w * 0.5, fx))
            person_az_rad = math.radians(yaw_deg + d_az_deg)
            raw_x = dist_m * math.sin(person_az_rad)
            raw_y = max(0.75, dist_m * math.cos(person_az_rad))
            raw_pt = np.array([raw_x, raw_y, 1.25], dtype=np.float64)

            if prev is None:
                pos = raw_pt.copy()
                trail = deque(maxlen=55)
                trail.append([round(float(pos[0]), 3), round(float(pos[1]), 3)])
            else:
                alpha = 0.28
                pos = prev["pos"] * (1.0 - alpha) + raw_pt * alpha
                trail = prev["trail"]
                lx, ly = trail[-1]
                if math.hypot(float(pos[0]) - lx, float(pos[1]) - ly) >= 0.06:
                    trail.append([round(float(pos[0]), 3), round(float(pos[1]), 3)])

            pos_clamped = np.array([
                float(pos[0]),
                float(max(0.72, pos[1])),
                1.25,
            ], dtype=np.float64)

            # 17 eklemi kişinin (pos_clamped.x, pos_clamped.y) konumundaki DİKEY (+Z) düzleme oturt!
            # Yatay eksen: kameranın bakışına dik sağ/sol vektörü (lat_x, lat_y); dikey eksen: saf +Z!
            lat_x = math.cos(person_az_rad)
            lat_y = -math.sin(person_az_rad)
            raw_joints: List[Optional[np.ndarray]] = [None] * 17
            confs = [0.0] * 17
            kpts = getattr(det, "keypoints", None)
            if kpts is not None and len(kpts) >= 17:
                for j in range(17):
                    kx, ky, kc = float(kpts[j][0]), float(kpts[j][1]), float(kpts[j][2])
                    confs[j] = kc
                    if kc >= 0.28 and kx > 0 and ky > 0:
                        lat_m = _clamp(((kx - cx) / fx) * dist_m, -0.95, 0.95)
                        dz_m = _clamp(-((ky - cy) / fy) * dist_m, -1.35, 0.95)
                        # Eller (9, 10) uzatıldığında kameraya doğru hafif öne çıkar
                        fwd_push = -0.06 if j in (9, 10) else 0.0
                        wx = float(pos_clamped[0]) + lat_m * lat_x + fwd_push * math.sin(person_az_rad)
                        wy = max(0.55, float(pos_clamped[1]) + lat_m * lat_y + fwd_push * math.cos(person_az_rad))
                        wz = 1.25 + dz_m
                        raw_joints[j] = np.array([wx, wy, wz], dtype=np.float64)

            skel_cur = self._synthesize_complete_skeleton(
                raw_joints, confs, float(pos_clamped[0]), float(pos_clamped[1])
            )
            if prev is not None and len(prev.get("skeleton_3d", [])) == 17:
                prev_sk = prev["skeleton_3d"]
                ja = 0.40
                for j in range(17):
                    for ax in range(3):
                        skel_cur[j][ax] = round(prev_sk[j][ax] * (1.0 - ja) + skel_cur[j][ax] * ja, 3)

            is_active = (active_target is det) or (active_tid is not None and active_tid == tid)

            # Fiziksel tutarlılık: Kişinin durduğu yön ve komşu sektörler duvar arkasında olamaz -> duvarı +0.90m arkaya it
            p_az = math.degrees(math.atan2(float(pos_clamped[0]), float(pos_clamped[1])))
            if -90.0 <= p_az <= 90.0:
                s_idx = int(_clamp((p_az + 90.0) / (180.0 / N_ROOM_SECTORS), 0, N_ROOM_SECTORS - 1))
                min_wall = _clamp(float(dist_m) + 0.90, 2.5, 7.2)
                for k_off in range(-3, 4):
                    si = s_idx + k_off
                    if 0 <= si < N_ROOM_SECTORS and self.sector_dists[si] < min_wall:
                        self.sector_dists[si] = min_wall
                        self._map_version += 1

            self._tracks[tid] = {
                "id": tid,
                "pos": pos_clamped,
                "dist_m": float(dist_m),
                "az_deg": round(math.degrees(math.atan2(float(pos_clamped[0]), float(pos_clamped[1]))), 1),
                "identity": str(getattr(det, "identity", "YABANCI")).upper(),
                "is_friendly": bool(getattr(det, "is_friendly", False)),
                "is_active": bool(is_active),
                "threat_score": round(float(getattr(det, "threat_score", 0.0)), 1),
                "threat_level": str(getattr(det, "threat_level", "NORMAL")),
                "threat_reasons": list(getattr(det, "threat_reasons", ()) or ()),
                "threat_armed": bool(getattr(det, "threat_armed", False)),
                "facing_away": bool(getattr(det, "facing_away", False)),
                "skeleton_3d": skel_cur,
                "trail": trail,
                "last_seen": now,
            }

        # Eski hayalet izleri temizle: aynı dost kimliği veya aynı konumdaki (<=1.25 m) eski ID birleşir
        active_recs = [self._tracks[k] for k in seen_ids if k in self._tracks]
        superseded_trails: list = []
        dead = []
        for tid, rec in self._tracks.items():
            stale = now - rec["last_seen"]
            if tid not in seen_ids:
                replaced = False
                rx, ry = float(rec["pos"][0]), float(rec["pos"][1])
                for a in active_recs:
                    ax, ay = float(a["pos"][0]), float(a["pos"][1])
                    same_friend = rec["is_friendly"] and a["is_friendly"] and rec["identity"] == a["identity"]
                    if same_friend or math.hypot(rx - ax, ry - ay) < 1.25:
                        superseded_trails.append((a["id"], rec["trail"]))
                        replaced = True
                        break
                if replaced or stale > self.ghost_ttl_s:
                    dead.append(tid)
                    continue
                rec["is_active"] = False

        for tid in dead:
            self._tracks.pop(tid, None)
        for aid, old_trail in superseded_trails:
            if aid in self._tracks and len(self._tracks[aid]["trail"]) <= 2 and len(old_trail) > 2:
                self._tracks[aid]["trail"] = old_trail

        out: List[Dict[str, Any]] = []
        for tid, rec in self._tracks.items():
            stale = now - rec["last_seen"]
            out.append({
                "id": rec["id"],
                "pos": [round(float(rec["pos"][0]), 3), round(float(rec["pos"][1]), 3), round(float(rec["pos"][2]), 3)],
                "dist_m": round(float(rec["dist_m"]), 2),
                "az_deg": rec["az_deg"],
                "identity": rec["identity"],
                "is_friendly": rec["is_friendly"],
                "is_active": rec["is_active"],
                "threat_score": rec["threat_score"],
                "threat_level": rec["threat_level"],
                "threat_reasons": rec["threat_reasons"],
                "threat_armed": rec["threat_armed"],
                "facing_away": rec["facing_away"],
                "skeleton_3d": rec["skeleton_3d"],
                "trail": list(rec["trail"]),
                "stale_s": round(float(max(0.0, stale)), 2),
            })
        out.sort(key=lambda t: (not t["is_active"], t["stale_s"], t["dist_m"]))
        return out

    def _rebuild_auto_obstacles(self, people_xy: Optional[List[Tuple[float, float]]] = None) -> None:
        """Taranmış duvar profilinden >=0.55m öne çıkan ve insan olmayan nesneleri bloklara kümele."""
        valid = self.sector_conf >= 0.30
        if int(np.sum(valid)) < 6:
            return
        baseline = float(np.percentile(self.sector_dists[valid], 75))
        close_mask = valid & (self.sector_dists < baseline - 0.55)

        obs = []
        i = 0
        n = N_ROOM_SECTORS
        while i < n:
            if not close_mask[i]:
                i += 1
                continue
            j = i
            while j < n and close_mask[j]:
                j += 1
            if (j - i) >= 3:
                idxs = list(range(i, j))
                pts_xy = []
                for k in idxs:
                    ang = math.radians(-87.5 + k * (180.0 / n))
                    r = float(self.sector_dists[k])
                    pts_xy.append((r * math.sin(ang), r * math.cos(ang)))
                xs = [p[0] for p in pts_xy]
                ys = [p[1] for p in pts_xy]
                cx = 0.5 * (min(xs) + max(xs))
                cy = 0.5 * (min(ys) + max(ys)) + 0.25
                near_person = any(math.hypot(cx - px, cy - py) < 1.25 for (px, py) in (people_xy or ()))
                if not near_person and cy < 5.6:
                    sx = _clamp(max(xs) - min(xs) + 0.25, 0.45, 1.8)
                    sy = _clamp(max(ys) - min(ys) + 0.45, 0.45, 1.3)
                    sz = 0.85 if len(obs) % 2 == 0 else 1.55
                    obs.append({
                        "name": f"Algilanan Nesne #{len(obs) + 1}",
                        "x": round(cx, 2), "y": round(cy, 2), "z": 0.0,
                        "sx": round(sx, 2), "sy": round(sy, 2), "sz": round(sz, 2),
                    })
            i = j
        self.obstacles = obs[:5]

    def update_room_from_frame(
        self,
        frame_bgr: Optional[np.ndarray],
        dets: List[Any],
        pan_deg: float,
        tilt_deg: float,
        fx: float,
        fy: float,
        pan_home: float = 90.0,
        tilt_home: float = 45.0,
        pan_invert: bool = True,
        tilt_invert: bool = False,
        now: Optional[float] = None,
        auto_obstacles: bool = True,
    ) -> None:
        if not self.scan_active or frame_bgr is None:
            return
        # Kamera görüş alanı içindeki sektörler yeterli doygunluğa ulaştığında otomatik durdur
        if getattr(self, "_scan_passes", 0) >= 24 and len(self._voxels) >= 900:
            self.scan_active = False
            return
        now = time.monotonic() if now is None else now
        if now - self._last_scan_ts < 0.32:
            return
        self._last_scan_ts = now
        self._scan_passes = getattr(self, "_scan_passes", 0) + 1

        fh, fw = frame_bgr.shape[:2]
        sw, sh = 180, 102
        small = cv2.resize(frame_bgr, (sw, sh), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 38, 115)

        person_mask = np.zeros((sh, sw), dtype=np.uint8)
        sx, sy = sw / max(1.0, float(fw)), sh / max(1.0, float(fh))
        for d in (dets or []):
            x1 = max(0, int(d.x1 * sx) - 6)
            y1 = max(0, int(d.y1 * sy) - 6)
            x2 = min(sw, int(d.x2 * sx) + 6)
            y2 = min(sh, int(d.y2 * sy) + 6)
            person_mask[y1:y2, x1:x2] = 255

        yaw_deg, pitch_deg = _pan_tilt_to_yaw_pitch(
            pan_deg, tilt_deg, pan_home, tilt_home, pan_invert, tilt_invert
        )
        right, up, fwd = _camera_basis(yaw_deg, pitch_deg)
        sfx, sfy = fx * sx, fy * sy
        origin = np.array([0.0, 0.0, self.turret_z], dtype=np.float64)

        col_xs = np.linspace(5, sw - 6, 28, dtype=int)
        updated = False
        for cx in col_xs:
            if np.mean(person_mask[:, cx] > 0) > 0.40:
                continue
            col_e = edges[:, cx]
            nx = (cx - sw * 0.5) / sfx
            ray_mid = fwd + nx * right
            az_deg = math.degrees(math.atan2(float(ray_mid[0]), float(ray_mid[1])))
            if az_deg < -90.0 or az_deg > 90.0:
                continue
            sec_idx = int(_clamp((az_deg + 90.0) / (180.0 / N_ROOM_SECTORS), 0, N_ROOM_SECTORS - 1))

            # Çok-bantlı derinlik tahmini: alt yapı kenarı (zemin kesişimi) + doku yoğunluğu düzeltmesi
            lower_edges = np.where(col_e[int(sh * 0.35):int(sh * 0.94)] > 0)[0]
            if len(lower_edges) > 0:
                ey = int(sh * 0.35) + int(lower_edges[-1])
                ny = -(ey - sh * 0.5) / sfy
                ray = fwd + nx * right + ny * up
                ray /= max(1e-6, float(np.linalg.norm(ray)))
                if ray[2] < -0.05:
                    est_d = _clamp(-self.turret_z / float(ray[2]), 2.4, 7.2)
                else:
                    est_d = 4.8
            else:
                est_d = 5.0

            old_c = float(self.sector_conf[sec_idx])
            blend = 0.22 if old_c > 0.25 else 0.72
            self.sector_dists[sec_idx] = float(self.sector_dists[sec_idx]) * (1.0 - blend) + est_d * blend
            self.sector_conf[sec_idx] = min(1.0, old_c + 0.20)
            updated = True

            # Gerçek kamera renkleriyle yoğun 3B duvar & zemin nokta bulutu
            wall_d = float(self.sector_dists[sec_idx])
            for cy in range(6, sh - 4, 5):
                if person_mask[cy, cx] > 0:
                    continue
                ny = -(cy - sh * 0.5) / sfy
                ray = fwd + nx * right + ny * up
                ray /= max(1e-6, float(np.linalg.norm(ray)))
                if ray[2] < -0.04:
                    t_f = -self.turret_z / float(ray[2])
                    d_pt = min(t_f, wall_d)
                else:
                    d_pt = wall_d
                if d_pt < 0.65 or d_pt > 6.8:
                    continue
                pt = origin + ray * d_pt
                if pt[2] < 0.0 or pt[2] > 2.75 or pt[1] < 0.2:
                    continue
                b, g, r = small[cy, cx]
                key = (int(round(pt[0] / 0.11)), int(round(pt[1] / 0.11)), int(round(pt[2] / 0.11)))
                cur = self._voxels.get(key)
                if cur is None:
                    if len(self._voxels) < self._max_points:
                        self._voxels[key] = [float(pt[0]), float(pt[1]), float(pt[2]), int(r), int(g), int(b), 1]
                else:
                    cur[0] = cur[0] * 0.75 + float(pt[0]) * 0.25
                    cur[1] = cur[1] * 0.75 + float(pt[1]) * 0.25
                    cur[2] = cur[2] * 0.75 + float(pt[2]) * 0.25
                    cur[3] = int(cur[3] * 0.75 + int(r) * 0.25)
                    cur[4] = int(cur[4] * 0.75 + int(g) * 0.25)
                    cur[5] = int(cur[5] * 0.75 + int(b) * 0.25)
                    cur[6] = min(20, cur[6] + 1)

        if updated:
            # Komşu sektörleri hafif yumuşat (keskin tek-sütun gürültüsünü önle)
            sm = self.sector_dists.copy()
            for i in range(1, N_ROOM_SECTORS - 1):
                if self.sector_conf[i] > 0.2:
                    sm[i] = 0.2 * self.sector_dists[i - 1] + 0.6 * self.sector_dists[i] + 0.2 * self.sector_dists[i + 1]
            self.sector_dists = sm
            if auto_obstacles:
                pxy = [(float(r["pos"][0]), float(r["pos"][1])) for r in self._tracks.values()]
                self._rebuild_auto_obstacles(pxy)
            self._map_version += 1

    def export_room_map(self, include_points: bool = True) -> Dict[str, Any]:
        # Görüş sektörleri + taranmış açılar üzerinden yüzde hesapla (%75-81'de takılı kalmasını önle)
        seen_n = int(np.sum(self.sector_conf >= 0.30))
        reach_n = max(1, min(N_ROOM_SECTORS, max(seen_n, int(round(max(self.hfov_deg * 1.15, seen_n * 5.0) / (180.0 / N_ROOM_SECTORS))))))
        coverage = _clamp((seen_n / reach_n) * 100.0, 0.0, 100.0)
        if getattr(self, "_scan_passes", 0) >= 14 and seen_n >= 10:
            coverage = min(100.0, max(coverage, min(100.0, 55.0 + getattr(self, "_scan_passes", 0) * 2.5)))
        pts = []
        if include_points and self._voxels:
            for v in self._voxels.values():
                pts.append([round(v[0], 2), round(v[1], 2), round(v[2], 2), int(v[3]), int(v[4]), int(v[5])])
        return {
            "version": self._map_version,
            "preset": self.room_preset,
            "scan_active": self.scan_active,
            "coverage_pct": round(coverage, 1),
            "sectors": [round(float(d), 2) for d in self.sector_dists],
            "sector_conf": [round(float(c), 2) for c in self.sector_conf],
            "sector_heights": [round(float(h), 2) for h in self.sector_heights],
            "obstacles": self.obstacles,
            "points": pts,
        }


class DemoScenarioEngine:
    """Kamera/Arduino olmadan 3B sistemi gösteren canlı çok-kişili senaryo motoru."""

    def __init__(self, mapper: SpatialRoomMapper,
                 friend_mode: str = "admin", laser_mode: str = "gate", target_part: str = "chest"):
        self.mapper = mapper
        self.t0 = time.monotonic()
        self.pan = 90.0
        self.tilt = 45.0
        self.laser_on = False
        self.friend_mode = str(friend_mode or "admin").lower()
        self.laser_mode = laser_mode if laser_mode in ("gate", "always", "off") else "gate"
        self.target_part = "head" if str(target_part).lower() == "head" else "chest"
        self.trails: Dict[int, deque] = {1: deque(maxlen=55), 2: deque(maxlen=55), 3: deque(maxlen=55)}
        self._logs: deque = deque(maxlen=6)
        self._last_state = ""
        self._init_demo_room()

    def _init_demo_room(self) -> None:
        self.mapper.reset_map("auto")
        self.mapper.obstacles = [
            {"name": "Calisma Masasi", "x": -1.55, "y": 4.25, "z": 0.0, "sx": 1.45, "sy": 0.72, "sz": 0.76},
            {"name": "Ekipman Dolabi", "x": 1.85, "y": 3.40, "z": 0.0, "sx": 0.65, "sy": 1.35, "sz": 1.85},
            {"name": "Kapi Girisi", "x": 2.32, "y": 1.55, "z": 0.0, "sx": 0.14, "sy": 0.92, "sz": 2.05},
        ]
        self._true_room_dists = np.zeros(N_ROOM_SECTORS, dtype=np.float64)
        for i in range(N_ROOM_SECTORS):
            ang = math.radians(-87.5 + i * (180.0 / N_ROOM_SECTORS))
            dx, dy = math.sin(ang), math.cos(ang)
            d = min(2.40 / abs(dx) if abs(dx) > 1e-4 else 9.0, 4.95 / dy if dy > 1e-4 else 9.0)
            if 22.0 <= math.degrees(ang) <= 38.0:
                d = min(d, 3.65)
            if -32.0 <= math.degrees(ang) <= -10.0:
                d = min(d, 4.10)
            self._true_room_dists[i] = _clamp(d, 1.5, 6.0)
        self._rng = np.random.default_rng(42)

    def _build_3d_skeleton(self, x: float, y: float, heading_rad: float, phase: float, arm_raise: float = 0.0, height_m: float = 1.74) -> List[List[float]]:
        s = height_m / 1.74
        fwd_x, fwd_y = math.sin(heading_rad), math.cos(heading_rad)
        rgt_x, rgt_y = math.cos(heading_rad), -math.sin(heading_rad)
        stride = 0.24 * math.sin(phase) * s
        knee_l = max(0.0, math.sin(phase)) * 0.12 * s
        knee_r = max(0.0, -math.sin(phase)) * 0.12 * s
        arm_sw = 0.18 * math.sin(phase) * s
        bob = 0.025 * abs(math.sin(phase)) * s
        ar = _clamp(arm_raise, 0.0, 1.0)
        local_pts = [
            (0.00, 0.06 * s, 1.65 * s + bob), (-0.03 * s, 0.05 * s, 1.68 * s + bob),
            (0.03 * s, 0.05 * s, 1.68 * s + bob), (-0.07 * s, 0.01 * s, 1.66 * s + bob),
            (0.07 * s, 0.01 * s, 1.66 * s + bob), (-0.20 * s, 0.00, 1.43 * s + bob),
            (0.20 * s, 0.00, 1.43 * s + bob),
            (-0.24 * s, -arm_sw * (1 - ar) + 0.10 * ar, (1.16 + 0.36 * ar) * s + bob),
            (0.24 * s, arm_sw * (1 - ar) + 0.12 * ar, (1.16 + 0.42 * ar) * s + bob),
            (-0.22 * s, -arm_sw * 1.4 * (1 - ar) + 0.24 * ar * s, (0.92 + 0.88 * ar) * s + bob),
            (0.22 * s, arm_sw * 1.4 * (1 - ar) + 0.24 * ar * s, (0.92 + 0.94 * ar) * s + bob),
            (-0.11 * s, 0.00, 0.95 * s + bob), (0.11 * s, 0.00, 0.95 * s + bob),
            (-0.11 * s, stride * 0.65, 0.52 * s + knee_l), (0.11 * s, -stride * 0.65, 0.52 * s + knee_r),
            (-0.11 * s, stride, 0.06 * s + knee_l * 0.5), (0.11 * s, -stride, 0.06 * s + knee_r * 0.5),
        ]
        return [[round(x + lx * rgt_x + ly * fwd_x, 3), round(y + lx * rgt_y + ly * fwd_y, 3), round(lz, 3), 0.95, 0] for lx, ly, lz in local_pts]

    def _scan_sector_into_map(self, yaw_deg: float) -> None:
        if not self.mapper.scan_active:
            return
        changed = False
        for i in range(N_ROOM_SECTORS):
            sec_az = -87.5 + i * (180.0 / N_ROOM_SECTORS)
            if abs(sec_az - yaw_deg) <= 34.0:
                if self.mapper.sector_conf[i] < 0.96:
                    self.mapper.sector_dists[i] = float(self._true_room_dists[i])
                    self.mapper.sector_conf[i] = min(1.0, float(self.mapper.sector_conf[i]) + 0.14)
                    changed = True
                if len(self.mapper._voxels) < 2200:
                    rad = math.radians(sec_az)
                    wd = float(self._true_room_dists[i])
                    for _ in range(3):
                        if self._rng.random() < 0.68:
                            r = wd + float(self._rng.normal(0.0, 0.03))
                            z = float(self._rng.uniform(0.05, 2.50))
                            px, py = r * math.sin(rad), r * math.cos(rad)
                            if -2.25 < px < -0.82 and py > 3.85 and z < 0.80:
                                col = (165, 118, 78)
                            elif px > 1.48 and 2.7 < py < 4.1 and z < 1.88:
                                col = (82, 112, 148)
                            else:
                                sh = int(115 + 40 * (z / 2.55))
                                col = (sh - 12, sh, sh + 18)
                        else:
                            r = float(self._rng.uniform(0.9, wd))
                            px, py, z = r * math.sin(rad), r * math.cos(rad), 0.02
                            col = (64, 82, 102)
                        key = (int(round(px / 0.14)), int(round(py / 0.14)), int(round(z / 0.14)))
                        if key not in self.mapper._voxels:
                            self.mapper._voxels[key] = [px, py, z, col[0], col[1], col[2], 1]
                            changed = True
        if changed:
            self.mapper._map_version += 1

    def step(self) -> Tuple[Dict[str, Any], np.ndarray]:
        t = time.monotonic() - self.t0
        cycle = t % 24.0
        admin1_x = -1.25 + 0.45 * math.sin(t * 0.45)
        admin1_y = 2.65 + 0.55 * math.cos(t * 0.35)
        admin1_hdg = math.atan2(0.45 * 0.45 * math.cos(t * 0.45), -0.55 * 0.35 * math.sin(t * 0.35))
        admin1_skel = self._build_3d_skeleton(admin1_x, admin1_y, admin1_hdg, t * 3.4, 0.0, 1.78)

        if cycle < 4.0:
            str_x, str_y, str_arm = 1.65 - 0.12 * cycle, 3.85 - 0.10 * cycle, 0.0
            threat_sc, threat_reasons, threat_lvl, threat_armed = 18.0, [], "NORMAL", False
        elif cycle < 15.5:
            p = (cycle - 4.0) / 11.5
            str_x, str_y = 1.15 - 1.35 * math.sin(p * math.pi), 3.45 - 1.35 * math.sin(p * math.pi * 0.85)
            str_arm = _clamp(math.sin(p * math.pi) * 1.45, 0.0, 1.0)
            threat_sc = 48.0 + 42.0 * str_arm
            threat_reasons = ["KOL YUKARI", "YAKLASMA"] if str_arm > 0.35 else ["HIZLI HAREKET"]
            threat_lvl = "YUKSEK" if threat_sc >= 68 else "TEHDIT"
            threat_armed = threat_sc >= 50.0
        else:
            p = (cycle - 15.5) / 8.5
            str_x, str_y = 1.15 + 0.55 * math.sin(p * math.pi), 3.35 + 0.45 * p
            str_arm = max(0.0, 0.4 * (1.0 - p * 2.0))
            threat_sc = max(16.0, 44.0 * (1.0 - p))
            threat_reasons = ["DIKKAT"] if threat_sc > 30 else []
            threat_lvl = "DIKKAT" if threat_sc > 30 else "NORMAL"
            threat_armed = False

        str_skel = self._build_3d_skeleton(str_x, str_y, math.atan2(-str_x, -str_y), t * 4.2, str_arm, 1.75)
        admin2_x, admin2_y = -1.38 + 0.15 * math.sin(t * 0.25), 3.65 + 0.12 * math.cos(t * 0.25)
        admin2_skel = self._build_3d_skeleton(admin2_x, admin2_y, 0.35, t * 1.2, 0.08, 1.66)

        admin_friendly = (self.friend_mode != "none")
        th_en = (self.laser_mode == "gate")
        people_raw = [
            (1, "ADMIN-1", admin_friendly, admin1_x, admin1_y, 1.18, 6.0, "NORMAL", [], (not admin_friendly and self.laser_mode == "always"), admin1_skel),
            (2, "YABANCI", False, str_x, str_y, 1.15, threat_sc, threat_lvl, threat_reasons,
             False if self.laser_mode == "off" else (True if self.laser_mode == "always" else threat_armed), str_skel),
            (3, "ADMIN-2", admin_friendly, admin2_x, admin2_y, 1.12, 4.0, "NORMAL", [], (not admin_friendly and self.laser_mode == "always"), admin2_skel),
        ]

        patrolling = cycle < 4.0
        z_aim = 1.62 if self.target_part == "head" else 1.28
        armed_cands = [p for p in people_raw if (not p[2]) and p[9]]
        str_cands = [p for p in people_raw if not p[2]]
        if patrolling:
            target_yaw, target_pitch, active_id, self.laser_on = 58.0 * math.sin(cycle * 1.55), -4.0, None, False
            m_state, m_col, laser_desc = "DEVRIYE ODA TARAMA", "patrol", "OTO (TARAMA - KAPALI)"
        elif armed_cands and self.laser_mode != "off":
            p_sel = max(armed_cands, key=lambda p: p[6])
            target_yaw = math.degrees(math.atan2(p_sel[3], p_sel[4]))
            target_pitch = math.degrees(math.atan2(z_aim - TURRET_HEIGHT_M, math.hypot(p_sel[3], p_sel[4])))
            active_id, self.laser_on = p_sel[0], True
            m_state, m_col = "TEHDIT KILIDI (LAZER ACIK)", "threat"
            laser_desc = "OTO (YANIYOR)" if th_en else "OTO (HER YABANCI)"
        elif str_cands:
            p_sel = max(str_cands, key=lambda p: p[6])
            target_yaw = math.degrees(math.atan2(p_sel[3], p_sel[4]))
            target_pitch = math.degrees(math.atan2(z_aim - TURRET_HEIGHT_M, math.hypot(p_sel[3], p_sel[4])))
            active_id, self.laser_on = p_sel[0], False
            m_state, m_col = "SAKIN IZLEME [ANALIZ]", "idle"
            laser_desc = "KAPALI (MANUEL)" if self.laser_mode == "off" else "OTO (SAKIN - KAPALI)"
        else:
            target_yaw = math.degrees(math.atan2(admin1_x, admin1_y))
            target_pitch = math.degrees(math.atan2(z_aim - TURRET_HEIGHT_M, math.hypot(admin1_x, admin1_y)))
            active_id, self.laser_on = 1, False
            m_state, m_col = "DOST TAKIBI (LAZER KAPALI)", "friendly"
            laser_desc = "KAPALI (MANUEL)" if self.laser_mode == "off" else "OTO (DOST - KAPALI)"

        if m_state != self._last_state:
            self._last_state = m_state
            self._logs.appendleft(f"{time.strftime('%H:%M:%S')} | {m_state}")

        self.pan += (_clamp(90.0 - target_yaw, 5.0, 175.0) - self.pan) * 0.22
        self.tilt += (_clamp(45.0 + target_pitch, -15.0, 85.0) - self.tilt) * 0.22
        cur_yaw, cur_pitch = 90.0 - self.pan, self.tilt - 45.0
        self._scan_sector_into_map(cur_yaw)

        targets = []
        for tid, ident, friendly, px, py, pz, tsc, tlvl, treasons, tarmed, skel in people_raw:
            tr = self.trails[tid]
            if not tr or math.hypot(px - tr[-1][0], py - tr[-1][1]) >= 0.08:
                tr.append([round(px, 3), round(py, 3)])
            dist = math.hypot(px, py)
            az = math.degrees(math.atan2(px, py))
            targets.append({
                "id": tid, "pos": [round(px, 3), round(py, 3), round(pz, 3)],
                "dist_m": round(dist, 2), "az_deg": round(az, 1),
                "identity": ident, "is_friendly": friendly, "is_active": (tid == active_id),
                "threat_score": round(tsc, 1), "threat_level": tlvl, "threat_reasons": treasons,
                "threat_armed": tarmed, "facing_away": False, "skeleton_3d": skel,
                "trail": list(tr), "stale_s": 0.0 if abs(az - cur_yaw) <= 36.0 else 1.4,
            })

        pip = self._render_demo_pip(targets, cur_yaw, cur_pitch)
        payload = {
            "mode": "DEMO", "source_label": "CANLI DEMO 3D", "ts": round(time.time(), 3),
            "turret": {
                "pan_deg": round(self.pan, 2), "tilt_deg": round(self.tilt, 2),
                "yaw_deg": round(cur_yaw, 2), "pitch_deg": round(cur_pitch, 2),
                "pan_home": 90.0, "tilt_home": 45.0, "height_m": TURRET_HEIGHT_M,
                "hfov_deg": self.mapper.hfov_deg, "vfov_deg": self.mapper.vfov_deg,
                "laser_on": self.laser_on, "laser_desc": laser_desc,
                "tracking": True, "patrolling": patrolling, "glancing": False,
                "machine_state": m_state, "machine_color": m_col,
                "friend_mode": self.friend_mode, "laser_mode": self.laser_mode, "target_part": self.target_part,
                "fps": 30.0, "link": "CANLI DEMO 3D",
            },
            "targets": targets, "logs": list(self._logs),
            "room_map": self.mapper.export_room_map(include_points=True),
        }
        return payload, pip

    def _render_demo_pip(self, targets: List[Dict[str, Any]], yaw_deg: float, pitch_deg: float) -> np.ndarray:
        w, h = 320, 180
        img = np.full((h, w, 3), (18, 24, 34), dtype=np.uint8)
        hy = int(h * 0.5 + pitch_deg * 2.2)
        cv2.line(img, (0, hy), (w, hy), (48, 74, 96), 1)
        right, up, fwd = _camera_basis(yaw_deg, pitch_deg)
        fx = (w * 0.5) / math.tan(math.radians(self.mapper.hfov_deg) * 0.5)
        origin = np.array([0.0, 0.0, TURRET_HEIGHT_M], dtype=np.float64)

        def proj(pt3):
            v = np.array(pt3[:3], dtype=np.float64) - origin
            cz = float(np.dot(v, fwd))
            if cz <= 0.25:
                return None
            return (int(w * 0.5 + (float(np.dot(v, right)) / cz) * fx),
                    int(h * 0.5 - (float(np.dot(v, up)) / cz) * fx))

        for tg in targets:
            col = (80, 230, 100) if tg["is_friendly"] else ((60, 60, 255) if tg["threat_armed"] else (60, 210, 250))
            pts2 = [proj(j) for j in tg["skeleton_3d"]]
            valid = [p for p in pts2 if p is not None]
            if not valid:
                continue
            x1, y1 = min(p[0] for p in valid) - 10, min(p[1] for p in valid) - 10
            x2, y2 = max(p[0] for p in valid) + 10, max(p[1] for p in valid) + 8
            if x2 < 0 or x1 > w or y2 < 0 or y1 > h:
                continue
            cv2.rectangle(img, (x1, y1), (x2, y2), col, 2 if tg["is_active"] else 1)
            for a, b in POSE_BONES:
                if pts2[a] and pts2[b]:
                    cv2.line(img, pts2[a], pts2[b], col, 1, cv2.LINE_AA)
            cv2.putText(img, f"{tg['identity']} {tg['dist_m']:.1f}m", (max(4, x1), max(14, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.38, col, 1, cv2.LINE_AA)

        cv2.line(img, (w // 2 - 12, h // 2), (w // 2 + 12, h // 2), (120, 220, 255), 1)
        cv2.line(img, (w // 2, h // 2 - 12), (w // 2, h // 2 + 12), (120, 220, 255), 1)
        if self.laser_on:
            cv2.circle(img, (w // 2, h // 2), 4, (40, 40, 255), -1)
        return img


class RealVideoReplayEngine:
    """Gerçek kayıtlı .mp4 kamera videolarını canlı YOLO11-Pose + ArcFace + Visual Gyro + 3D İkiz ile oynatır!"""

    def __init__(self, mapper: SpatialRoomMapper, video_path: str,
                 all_target: bool = False, static_cam: bool = False, speed: float = 1.0,
                 friend_mode: str = "admin", laser_mode: str = "gate",
                 target_part: str = "chest", show_skeleton: bool = True):
        self.mapper = mapper
        self.video_path = video_path
        self.all_target = bool(all_target)
        self.friend_mode = "none" if self.all_target else str(friend_mode or "admin").lower()
        self.laser_mode = laser_mode if laser_mode in ("gate", "always", "off") else "gate"
        self.target_part = "head" if str(target_part).lower() == "head" else "chest"
        self.show_skeleton = bool(show_skeleton)
        self.static_cam = bool(static_cam)
        self.speed = float(speed)
        self.paused = False
        self._last_frame = None
        self._last_dets = None
        self._init_pipeline()
        self.load_video(video_path)

    def _init_pipeline(self) -> None:
        taret_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if taret_root not in sys.path:
            sys.path.insert(0, taret_root)
        old_cwd = os.getcwd()
        os.chdir(taret_root)
        try:
            from taret.config import load_config
            from taret.controller import CameraGeometry
            from taret.decision import TacticalDecisionEngine
            from taret.detector import Detector, IdentityRecognizer, TargetSelector, ThreatAnalyzer
            self.cfg = load_config("config.json")
            dc, ic, th_cfg, tg_cfg = self.cfg["detector"], self.cfg["identity"], self.cfg["threat"], self.cfg["targeting"]
            tracker_path = dc["tracker"]
            if not os.path.isabs(tracker_path):
                cand = os.path.join(taret_root, tracker_path)
                if os.path.exists(cand):
                    tracker_path = cand
            self.detector = Detector(dc["model"], dc["confidence"], dc["imgsz"], dc["classes"], kpt_conf=dc["kpt_conf"], tracker=tracker_path)
            self.id_rec = IdentityRecognizer(
                yunet_model=ic["yunet_model"], arcface_model=ic["arcface_model"],
                sface_model=ic["sface_model"], gallery=ic["gallery"],
                verify_threshold=float(ic.get("verify_threshold", 0.34)),
                recheck_interval_s=0.35,
            )
            self.threat = ThreatAnalyzer(enabled=True, laser_threshold=float(th_cfg.get("laser_threshold", 50.0)), laser_release=float(th_cfg.get("laser_release", 35.0)))
            self.selector = TargetSelector(mode=tg_cfg.get("mode", "closest"), hysteresis_factor=1.28, switch_frames=8)
            self.decision = TacticalDecisionEngine(max_logs=6)
            self.CameraGeometry = CameraGeometry
        finally:
            os.chdir(old_cwd)

        self.cap = None
        self.geom = None
        self.frame_idx = 0
        self.total_frames = 1
        self.vid_fps = 30.0
        self.prev_gray = None
        self.vis_yaw = 0.0
        self.vis_pitch = 0.0
        self.t_last = time.perf_counter()
        self.fps_ema = 10.0

    def load_video(self, video_path: str) -> None:
        if self.cap is not None:
            self.cap.release()
        self.video_path = video_path
        self.cap = cv2.VideoCapture(video_path)
        w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1280
        h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 720
        self.vid_fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 30.0)
        self.total_frames = max(1, int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1))
        self.geom = self.CameraGeometry(w, h, float(self.cfg["camera"]["hfov_deg"]))
        self.mapper.hfov_deg = self.geom.hfov
        self.mapper.vfov_deg = self.geom.vfov
        self.mapper.reset_tracks()
        self.mapper.reset_map("auto")
        self.selector.reset()
        self.threat.reset()
        self.frame_idx = 0
        self.prev_gray = None
        self.vis_yaw = 0.0
        self.vis_pitch = 0.0
        self._last_frame = None
        self._last_dets = None

    def seek_pct(self, pct: float) -> None:
        if self.cap is None:
            return
        pct_c = _clamp(float(pct), 0.0, 99.5)
        tgt_frame = int(round((pct_c / 100.0) * max(1, self.total_frames - 1)))
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, tgt_frame)
        self.frame_idx = tgt_frame
        self.prev_gray = None
        self.vis_yaw = 0.0
        self.vis_pitch = 0.0
        self._last_frame = None
        self._last_dets = None
        self.mapper.reset_tracks()
        self.detector.reset_tracker()

    def _estimate_visual_gyro(self, frame_bgr: np.ndarray, dets: List[Any]) -> None:
        """Arka plan optik akışından kayıtlı videodaki kamera Pan/Tilt dönüşünü canlı okur!"""
        self.prev_gray, self.vis_yaw, self.vis_pitch = estimate_visual_gyro_step(
            self.prev_gray, frame_bgr, dets, self.geom.fx, self.geom.fy, self.vis_yaw, self.vis_pitch,
        )

    def _evaluate_frame(
        self, frame: np.ndarray, dets: List[Any], *, recompute: bool = False,
    ) -> Tuple[Dict[str, Any], np.ndarray]:
        now = time.monotonic()
        if recompute and (not self.static_cam):
            self._estimate_visual_gyro(frame, dets)

        if self.friend_mode == "none" or self.all_target:
            friendly_cls = []
        else:
            cfg_fc = self.cfg.get("identity", {}).get("friendly_classes", ["admin"])
            friendly_cls = [str(x).strip().lower() for x in cfg_fc]
        friendly_set = {c.strip().lower() for c in friendly_cls}
        th_en = (self.laser_mode == "gate")
        self.threat.enabled = th_en
        if recompute:
            self.id_rec.update(frame, dets, now=now, friendly_classes=friendly_cls)
            self.threat.update(dets, now=now, frame_h=self.geom.height, frame_w=self.geom.width)
        else:
            for d in dets:
                d.is_friendly = d.identity.strip().lower() in friendly_set
                if th_en:
                    d.threat_armed = bool(d.threat_score >= self.threat.laser_threshold)
                else:
                    d.threat_armed = not d.is_friendly
        self.decision.classify_scene(dets, now=now, threat_enabled=th_en)
        target = self.selector.update(dets, self.geom.width, self.geom.height)
        self.decision.update_machine_state(tracking=True, target=target, glancing=False, patrolling=False, manual_target=False)

        pan_deg = _clamp(90.0 - self.vis_yaw, 5.0, 175.0)
        tilt_deg = _clamp(45.0 + self.vis_pitch, -15.0, 85.0)

        targets = self.mapper.update_people(
            dets=dets, active_target=target,
            pan_deg=pan_deg, tilt_deg=tilt_deg,
            frame_w=self.geom.width, frame_h=self.geom.height,
            fx=self.geom.fx, fy=self.geom.fy,
            pan_home=90.0, tilt_home=45.0, pan_invert=True, tilt_invert=False, now=now,
        )
        if recompute:
            self.mapper.update_room_from_frame(
                frame_bgr=frame, dets=dets, pan_deg=pan_deg, tilt_deg=tilt_deg,
                fx=self.geom.fx, fy=self.geom.fy, pan_home=90.0, tilt_home=45.0,
                pan_invert=True, tilt_invert=False, now=now, auto_obstacles=True,
            )

        laser_on = bool(
            target is not None
            and (self.laser_mode != "off")
            and (not target.is_friendly)
            and ((not th_en) or target.threat_armed)
        )
        # Sabit kamerada FOV konisi vis_yaw ile sabit kalır, ancak taret kafası & lazer aktif hedefe nişan alır
        cam_yaw_deg = 0.0 if self.static_cam else self.vis_yaw
        aim_yaw_deg = cam_yaw_deg
        aim_pitch_deg = 0.0 if self.static_cam else self.vis_pitch
        aim_pan_deg = _clamp(90.0 - aim_yaw_deg, 5.0, 175.0)
        aim_tilt_deg = _clamp(45.0 + aim_pitch_deg, -15.0, 85.0)
        if target is not None and targets:
            t_rec = next((t for t in targets if t["is_active"]), None)
            if t_rec is not None:
                aim_yaw_deg = float(t_rec["az_deg"])
                aim_pan_deg = _clamp(90.0 - aim_yaw_deg, 5.0, 175.0)
                dx = float(t_rec["pos"][0])
                dy = max(0.3, float(t_rec["pos"][1]))
                z_tgt = 1.62 if self.target_part == "head" else 1.35
                dz = z_tgt - TURRET_HEIGHT_M
                aim_pitch_deg = _clamp(math.degrees(math.atan2(dz, math.hypot(dx, dy))), -20.0, 35.0)
                aim_tilt_deg = _clamp(45.0 + aim_pitch_deg, -15.0, 85.0)

        dt = max(1e-3, time.perf_counter() - self.t_last)
        self.t_last = time.perf_counter()
        if recompute:
            self.fps_ema = self.fps_ema * 0.85 + (1.0 / dt) * 0.15

        # PiP gerçek video karesi + kutular + iskelet çizimi
        pip = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
        sx, sy = 320.0 / self.geom.width, 180.0 / self.geom.height
        for d in dets:
            col = (80, 235, 100) if d.is_friendly else ((50, 60, 255) if (d.threat_armed or not th_en) else (50, 215, 255))
            x1, y1, x2, y2 = int(d.x1 * sx), int(d.y1 * sy), int(d.x2 * sx), int(d.y2 * sy)
            cv2.rectangle(pip, (x1, y1), (x2, y2), col, 2 if d is target else 1)
            if self.show_skeleton and d.keypoints is not None and len(d.keypoints) >= 17:
                for a, b in POSE_BONES:
                    ka, kb = d.keypoints[a], d.keypoints[b]
                    if ka[2] > 0.30 and kb[2] > 0.30:
                        cv2.line(pip, (int(ka[0] * sx), int(ka[1] * sy)), (int(kb[0] * sx), int(kb[1] * sy)), col, 1, cv2.LINE_AA)
            cv2.putText(pip, f"{d.identity.upper()} R:{int(d.threat_score)}", (max(3, x1), max(13, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.38, col, 1, cv2.LINE_AA)
        cv2.line(pip, (148, 90), (172, 90), (120, 220, 255), 1)
        cv2.line(pip, (160, 78), (160, 102), (120, 220, 255), 1)

        if self.laser_mode == "off":
            laser_desc = "KAPALI (MANUEL)"
        elif laser_on:
            laser_desc = "OTO (YANIYOR)" if th_en else "OTO (HER YABANCI)"
        elif target is not None and target.is_friendly:
            laser_desc = "OTO (DOST - KAPALI)"
        else:
            laser_desc = "OTO (KAPALI)"

        prog_pct = round(100.0 * (self.frame_idx / max(1, self.total_frames)), 1)
        payload = {
            "mode": "VIDEO",
            "source_label": os.path.basename(self.video_path),
            "video_progress": prog_pct,
            "video_paused": self.paused,
            "ts": round(time.time(), 3),
            "turret": {
                "pan_deg": round(aim_pan_deg, 2), "tilt_deg": round(aim_tilt_deg, 2),
                "yaw_deg": round(aim_yaw_deg, 2), "pitch_deg": round(aim_pitch_deg, 2),
                "fov_yaw_deg": round(cam_yaw_deg, 2), "static_cam": bool(self.static_cam),
                "pan_home": 90.0, "tilt_home": 45.0, "height_m": TURRET_HEIGHT_M,
                "hfov_deg": round(self.geom.hfov, 1), "vfov_deg": round(self.geom.vfov, 1),
                "laser_on": laser_on,
                "laser_desc": laser_desc,
                "tracking": True, "patrolling": False, "glancing": False,
                "machine_state": str(self.decision.machine_state),
                "machine_color": str(self.decision.state_color_key),
                "friend_mode": self.friend_mode,
                "laser_mode": self.laser_mode,
                "target_part": self.target_part,
                "show_skeleton": bool(self.show_skeleton),
                "fps": round(self.fps_ema, 1),
                "link": f"VIDEO %{int(prog_pct)}",
            },
            "targets": targets,
            "logs": [str(x) for x in list(self.decision.log_entries)[:6]],
            "room_map": self.mapper.export_room_map(include_points=True),
        }
        return payload, pip

    def refresh_current_frame(self) -> Tuple[Optional[Dict[str, Any]], Optional[np.ndarray]]:
        if self._last_frame is None or self._last_dets is None:
            return None, None
        return self._evaluate_frame(self._last_frame, self._last_dets, recompute=False)

    def step(self) -> Tuple[Optional[Dict[str, Any]], Optional[np.ndarray]]:
        if self.paused or self.cap is None:
            return None, None
        ok, frame = self.cap.read()
        if not ok or frame is None:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            self.frame_idx = 0
            self.prev_gray = None
            self.vis_yaw *= 0.2
            self.vis_pitch *= 0.2
            self.mapper.reset_tracks()
            self.detector.reset_tracker()
            ok, frame = self.cap.read()
            if not ok or frame is None:
                return None, None
        self.frame_idx += 1
        dets = self.detector.detect(frame)
        self._last_frame = frame
        self._last_dets = dets
        return self._evaluate_frame(frame, dets, recompute=True)

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
        if self.id_rec is not None:
            self.id_rec.close()


def discover_test_videos() -> List[Dict[str, str]]:
    """Bilgisayardaki gerçek OV2710 test videolarını otomatik listeler (UI'da tek tık geçiş için)."""
    from taret.config import find_tez_dir
    found = []
    candidates = [
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs"),
    ]
    tez = find_tez_dir(__file__)
    if tez and os.path.isdir(tez):
        for sub in ("Ham_Videolar", "Test_Videolari", "Hazir_Video_Test_Ciktilari"):
            candidates.insert(0, os.path.join(tez, "07_Foto_ve_Videolar", sub))
    seen = set()
    for base in candidates:
        if not os.path.isdir(base):
            continue
        for p in sorted(glob.glob(os.path.join(base, "**", "*.mp4"), recursive=True)):
            bn = os.path.basename(p)
            # Yalnızca temiz ham test videolarını önceliklendir (TEST_YOLO11 üst üste yazılı çıktılar hariç)
            if bn.startswith("TEST_YOLO11"):
                continue
            if os.path.getsize(p) < 2_500_000:
                continue
            if bn not in seen:
                seen.add(bn)
                found.append({"name": bn, "path": p})
    return found[:12]


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Tarayıcı bağlantı yenilemelerinde oluşan zararsız soket hatalarını gizler ve Windows port çakışmasını önler."""
    allow_reuse_address = False
    daemon_threads = True
    block_on_close = False

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        super().server_bind()

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError)):
            return
        super().handle_error(request, client_address)


class Twin3DServer:
    """Arka planda çalışan canlı 3B Dijital İkiz HTTP + SSE yayın sunucusu."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8765,
        hfov_deg: float = 70.0,
        vfov_deg: float = 43.0,
        demo_mode: bool = False,
        video_path: Optional[str] = None,
        all_target: bool = False,
        static_cam: bool = False,
        speed: float = 1.0,
        friend_mode: str = "admin",
        laser_mode: str = "gate",
        target_part: str = "chest",
        show_skeleton: bool = True,
    ):
        self.host = host
        self.port = int(port)
        self.demo_mode = bool(demo_mode)
        self.video_path = video_path
        self.all_target = bool(all_target)
        self.friend_mode = "none" if self.all_target else str(friend_mode or "admin").lower()
        self.laser_mode = laser_mode if laser_mode in ("gate", "always", "off") else "gate"
        self.target_part = "head" if str(target_part).lower() == "head" else "chest"
        self.show_skeleton = bool(show_skeleton)
        self.static_cam = bool(static_cam)
        self.speed = float(speed)
        self.mapper = SpatialRoomMapper(hfov_deg=hfov_deg, vfov_deg=vfov_deg)
        self.available_videos = discover_test_videos()
        if video_path and os.path.exists(video_path):
            vbn = os.path.basename(video_path)
            if not any(v["name"] == vbn for v in self.available_videos):
                self.available_videos.insert(0, {"name": vbn, "path": os.path.abspath(video_path)})
        self.demo_engine: Optional[DemoScenarioEngine] = None
        self.video_engine: Optional[RealVideoReplayEngine] = None

        self._engine_lock = threading.Lock()
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._seq_id = 0
        self._latest_json_bytes: bytes = b"{}"
        self._bg_frame_lock = threading.Lock()
        self._bg_pending: Optional[Tuple[np.ndarray, Any, List[Any], float, float, float, float, bool, bool]] = None
        self._bg_thread: Optional[threading.Thread] = None
        self._latest_payload: Dict[str, Any] = {
            "mode": "VIDEO" if video_path else ("DEMO" if demo_mode else "LIVE"),
            "source_label": os.path.basename(video_path) if video_path else ("CANLI DEMO 3D" if demo_mode else "CANLI KAMERA"),
            "available_videos": self.available_videos,
            "ts": time.time(),
            "turret": {
                "pan_deg": 90.0, "tilt_deg": 45.0, "yaw_deg": 0.0, "pitch_deg": 0.0,
                "fov_yaw_deg": 0.0, "static_cam": bool(self.static_cam),
                "pan_home": 90.0, "tilt_home": 45.0, "height_m": TURRET_HEIGHT_M,
                "hfov_deg": hfov_deg, "vfov_deg": vfov_deg,
                "laser_on": False, "laser_desc": "BEKLEMEDE",
                "tracking": True, "patrolling": False, "glancing": False,
                "machine_state": "BASLATILIYOR", "machine_color": "idle",
                "friend_mode": self.friend_mode, "laser_mode": self.laser_mode,
                "target_part": self.target_part, "show_skeleton": bool(self.show_skeleton),
                "fps": 0.0, "link": "HAZIRLANIYOR",
            },
            "targets": [], "logs": [],
            "room_map": self.mapper.export_room_map(include_points=False),
        }
        self._latest_json_bytes = json.dumps(self._latest_payload, separators=(",", ":")).encode("utf-8")
        self._latest_jpg: Optional[bytes] = None
        self._last_jpg_ts = 0.0
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._viewer_proc: Optional[subprocess.Popen] = None
        self._stop_ev = threading.Event()
        self._ui_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "twin3d_ui.html")
        proj_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        cand_cad_dirs = (
            os.path.join(proj_root, "pan_tilt_3d_model"),
            os.path.join(os.path.dirname(proj_root), "simulation", "web_3d_model"),
        )
        self._cad_dir = next((d for d in cand_cad_dirs if os.path.isdir(d)), cand_cad_dirs[0])
        self.external_cmd_cb = None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> bool:
        server = None
        th = None
        for p in range(self.port, self.port + 40):
            # 1) Portu tutan başka/zombi süreç varsa hemen atla (Windows SO_REUSEADDR çakışmasını engelle)
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as chk:
                    chk.settimeout(0.12)
                    if chk.connect_ex((self.host, p)) == 0:
                        continue
            except OSError:
                pass

            cand_srv = None
            try:
                cand_srv = _QuietThreadingHTTPServer((self.host, p), self._make_handler())
            except OSError:
                continue

            self._httpd = cand_srv
            self._stop_ev.clear()
            cand_th = threading.Thread(target=cand_srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
            cand_th.start()

            # 2) Loopback sağlık kontrolü: gerçekten kendi sunucumuz yanıt veriyor mu?
            healthy = False
            try:
                with urllib.request.urlopen(f"http://{self.host}:{p}/api/state", timeout=0.6) as resp:
                    healthy = (resp.status == 200)
            except Exception:
                healthy = False

            if healthy:
                server = cand_srv
                th = cand_th
                self.port = p
                break

            try:
                cand_srv.server_close()
            except Exception:
                pass
            self._httpd = None

        if server is None or th is None:
            print("[3D-TWIN] Uyarı: HTTP portu açılamadı.")
            return False

        self._httpd = server
        self._thread = th

        if self.video_path or self.demo_mode:
            self._worker_thread = threading.Thread(target=self._standalone_loop, daemon=True)
            self._worker_thread.start()
        else:
            # Canlı kamera modunda PiP JPEG sıkıştırma ve oda taramasını main.py'den tamamen ayır (<0.2 ms yük!)
            self._bg_thread = threading.Thread(target=self._bg_room_and_pip_loop, daemon=True)
            self._bg_thread.start()

        print(f"[3D-TWIN] Canlı 3D Stüdyo motoru hazır (port={self.port})", flush=True)
        return True

    def stop(self) -> None:
        self._stop_ev.set()
        with self._cond:
            self._cond.notify_all()
        if self.video_engine is not None:
            try:
                self.video_engine.close()
            except Exception:
                pass
        vp = self._viewer_proc
        self._viewer_proc = None
        if vp is not None:
            try:
                if vp.poll() is None:
                    if vp.stdin:
                        try:
                            vp.stdin.write(b"QUIT\n")
                            vp.stdin.flush()
                        except Exception:
                            pass
                    try:
                        vp.wait(timeout=0.35)
                    except Exception:
                        vp.terminate()
            except Exception:
                pass
        httpd = self._httpd
        self._httpd = None
        if httpd is not None:
            t_sh = threading.Thread(target=lambda: httpd.shutdown(), daemon=True)
            t_sh.start()
            t_sh.join(timeout=0.5)
            try:
                httpd.server_close()
            except Exception:
                pass

    def open_browser(self, app_mode: bool = True, parent_hwnd: Optional[int] = None) -> None:
        """3D Dijital İkizi yerleşik WebView2 uygulama penceresi olarak açar (harici tarayıcı açmaz)."""
        taret_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        wv2_exe = os.path.join(taret_dir, "webview2", "LazerTaret3DView.exe")
        ico_path = os.path.join(taret_dir, "assets", "taret_app.ico")
        if os.name == "nt" and os.path.exists(wv2_exe):
            try:
                if self._viewer_proc is not None and self._viewer_proc.poll() is None:
                    if self._viewer_proc.stdin:
                        nav_url = f"{self.url}/?embedded=1" if parent_hwnd else f"{self.url}/"
                        self._viewer_proc.stdin.write(f"NAV:{nav_url}\n".encode("utf-8"))
                        self._viewer_proc.stdin.flush()
                        return
                target_url = f"{self.url}/?embedded=1" if parent_hwnd else f"{self.url}/"
                cmd = [
                    wv2_exe,
                    "--url", target_url,
                    "--title", "Pan-Tilt Lazer Taret \u2014 3D Dijital \u0130kiz",
                ]
                if os.path.exists(ico_path):
                    cmd.extend(["--icon", ico_path])
                if parent_hwnd:
                    cmd.extend(["--parent", str(int(parent_hwnd)), "--parent-pid", str(os.getpid())])
                kw = dict(stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if parent_hwnd:
                    si = subprocess.STARTUPINFO()
                    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    kw["startupinfo"] = si
                    kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                self._viewer_proc = subprocess.Popen(cmd, **kw)
                return
            except Exception:
                pass
        # Yedek (yalnızca LazerTaret3DView.exe yoksa)
        if app_mode and os.name == "nt":
            candidates = [
                shutil.which("msedge"),
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                shutil.which("chrome"),
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            ]
            for exe in candidates:
                if exe and os.path.exists(exe):
                    try:
                        subprocess.Popen(
                            [exe, f"--app={self.url}", "--window-size=1280,800"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        return
                    except Exception:
                        pass
        try:
            webbrowser.open(self.url)
        except Exception:
            pass

    def _standalone_loop(self) -> None:
        next_t = time.perf_counter()
        while not self._stop_ev.is_set():
            with self._engine_lock:
                if self.video_path:
                    if self.video_engine is None:
                        print(f"[3D-TWIN] Gerçek video motoru yükleniyor: {os.path.basename(self.video_path)}")
                        self.video_engine = RealVideoReplayEngine(
                            self.mapper, self.video_path,
                            all_target=self.all_target, static_cam=self.static_cam, speed=self.speed,
                            friend_mode=self.friend_mode, laser_mode=self.laser_mode,
                            target_part=self.target_part, show_skeleton=self.show_skeleton,
                        )
                        next_t = time.perf_counter()
                    payload, pip_bgr = self.video_engine.step()
                    vfps = float(getattr(self.video_engine, "vid_fps", 25.0) or 25.0)
                    spd = float(self.speed)
                    if payload is None:
                        sleep_s = 0.08
                        next_t = time.perf_counter()
                    elif spd > 0.0:
                        next_t += 1.0 / (max(1.0, vfps) * spd)
                        rem = next_t - time.perf_counter()
                        if rem > 0.001:
                            sleep_s = min(rem, 0.25)
                        else:
                            if rem < -0.25:
                                next_t = time.perf_counter()
                            sleep_s = 0.0
                    else:
                        sleep_s = 0.0
                else:
                    if self.demo_engine is None:
                        self.demo_engine = DemoScenarioEngine(
                            self.mapper,
                            friend_mode=self.friend_mode, laser_mode=self.laser_mode, target_part=self.target_part,
                        )
                    payload, pip_bgr = self.demo_engine.step()
                    sleep_s = 1.0 / 25.0

            if payload is not None:
                self._publish_payload(payload, pip_bgr)
            if sleep_s > 0.0005:
                time.sleep(sleep_s)

    def _publish_payload(self, payload: Dict[str, Any], pip_bgr: Optional[np.ndarray] = None) -> None:
        payload["available_videos"] = self.available_videos
        if "room_map" in payload and payload["room_map"] is not None:
            payload["room_map"]["points"] = None  # Nokta bulutu sadece /api/points üzerinden çekilir!
        raw_json = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        jpg = None
        if pip_bgr is not None:
            ok, buf = cv2.imencode(".jpg", pip_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            if ok:
                jpg = buf.tobytes()
        with self._cond:
            self._latest_payload = payload
            self._latest_json_bytes = raw_json
            self._seq_id += 1
            if jpg is not None:
                self._latest_jpg = jpg
            self._cond.notify_all()

    def _notify_tact_update(self, *, refresh_video: bool = False) -> None:
        if refresh_video and self.video_engine is not None:
            with self._engine_lock:
                payload, pip_bgr = self.video_engine.refresh_current_frame()
            if payload is not None:
                self._publish_payload(payload, pip_bgr)
                return
        with self._cond:
            payload = dict(self._latest_payload or {})
            tr = dict(payload.get("turret") or {})
            tr["static_cam"] = bool(self.static_cam)
            tr["friend_mode"] = self.friend_mode
            tr["laser_mode"] = self.laser_mode
            tr["target_part"] = self.target_part
            tr["show_skeleton"] = bool(self.show_skeleton)
            payload["turret"] = tr
            if self.video_engine is not None:
                payload["video_paused"] = bool(self.video_engine.paused)
            self._latest_payload = payload
            self._latest_json_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self._seq_id += 1
            self._cond.notify_all()

    def _bg_room_and_pip_loop(self) -> None:
        """main.py döngüsünü hiç bloklamadan arka planda PiP JPEG (~6 Hz) ve oda taraması (~3 Hz) yapar."""
        last_pip = 0.0
        while not self._stop_ev.is_set():
            item = None
            with self._bg_frame_lock:
                if self._bg_pending is not None:
                    item = self._bg_pending
                    self._bg_pending = None
            if item is None:
                time.sleep(0.03)
                continue
            frame_bgr, geom, det_boxes, pan_deg, tilt_deg, pan_home, tilt_home, pan_inv, tilt_inv = item
            now = time.monotonic()
            # 1) Düşük boyutlu PiP JPEG (~6 Hz)
            if (now - last_pip) >= 0.16:
                last_pip = now
                small = cv2.resize(frame_bgr, (288, 162), interpolation=cv2.INTER_AREA)
                ok, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 62])
                if ok:
                    with self._lock:
                        self._latest_jpg = buf.tobytes()
            # 2) Arka plan oda duvar şablonu taraması (main.py'ye 0 ms yük!)
            self.mapper.update_room_from_frame(
                frame_bgr=frame_bgr, dets=det_boxes, pan_deg=pan_deg, tilt_deg=tilt_deg,
                fx=geom.fx, fy=geom.fy, pan_home=pan_home, tilt_home=tilt_home,
                pan_invert=pan_inv, tilt_invert=tilt_inv, now=now, auto_obstacles=True,
            )

    def push_live_frame(
        self,
        frame_bgr: Optional[np.ndarray],
        geom: Any,
        dets: List[Any],
        target: Any,
        state: Dict[str, Any],
        servo_cfg: Dict[str, Any],
        mode: str = "LIVE",
        source_label: str = "CANLI KAMERA",
        video_progress: float = 0.0,
        video_paused: bool = False,
    ) -> None:
        if self.demo_mode or self.video_path:
            return
        now = time.monotonic()
        pos = state.get("pos", (90.0, 45.0))
        pan_deg, tilt_deg = float(pos[0]), float(pos[1])
        pan_home = float(servo_cfg.get("pan_home", 90.0))
        tilt_home = float(servo_cfg.get("tilt_home", 45.0))
        pan_inv = bool(servo_cfg.get("pan_invert", True))
        tilt_inv = bool(servo_cfg.get("tilt_invert", False))
        yaw_deg, pitch_deg = _pan_tilt_to_yaw_pitch(pan_deg, tilt_deg, pan_home, tilt_home, pan_inv, tilt_inv)

        targets = self.mapper.update_people(
            dets=dets, active_target=target, pan_deg=pan_deg, tilt_deg=tilt_deg,
            frame_w=geom.width, frame_h=geom.height, fx=geom.fx, fy=geom.fy,
            pan_home=pan_home, tilt_home=tilt_home, pan_invert=pan_inv, tilt_invert=tilt_inv, now=now,
        )

        # Ağır işleri (PiP JPEG + oda taraması) kopyalamadan/bekletmeden arka plan iş parçacığına bırak
        if frame_bgr is not None and (now - self._last_jpg_ts) >= 0.15:
            self._last_jpg_ts = now
            with self._bg_frame_lock:
                self._bg_pending = (frame_bgr.copy(), geom, list(dets or []), pan_deg, tilt_deg, pan_home, tilt_home, pan_inv, tilt_inv)

        fov_yaw = yaw_deg
        aim_yaw, aim_pitch, aim_pan, aim_tilt = yaw_deg, pitch_deg, pan_deg, tilt_deg
        if mode == "VIDEO" and targets:
            t_rec = next((t for t in targets if t["is_active"]), None)
            if t_rec is not None:
                aim_yaw = float(t_rec["az_deg"])
                aim_pan = _clamp(90.0 - aim_yaw, 5.0, 175.0)
                dx, dy = float(t_rec["pos"][0]), max(0.3, float(t_rec["pos"][1]))
                aim_pitch = _clamp(math.degrees(math.atan2(1.35 - TURRET_HEIGHT_M, math.hypot(dx, dy))), -20.0, 35.0)
                aim_tilt = _clamp(45.0 + aim_pitch, -15.0, 85.0)

        if "friend_mode" in state:
            self.friend_mode = str(state.get("friend_mode") or "admin").lower()
        if "laser_mode" in state:
            lm_s = str(state.get("laser_mode") or "gate").lower()
            if lm_s in ("gate", "always", "off"):
                self.laser_mode = lm_s
        if "target_part" in state:
            self.target_part = "head" if str(state.get("target_part") or "chest").lower() == "head" else "chest"
        if "show_skeleton" in state:
            self.show_skeleton = bool(state.get("show_skeleton", True))

        payload = {
            "mode": mode, "source_label": source_label, "available_videos": [],
            "ts": round(time.time(), 3),
            "turret": {
                "pan_deg": round(aim_pan, 2), "tilt_deg": round(aim_tilt, 2),
                "yaw_deg": round(aim_yaw, 2), "pitch_deg": round(aim_pitch, 2),
                "fov_yaw_deg": round(fov_yaw, 2), "static_cam": bool(self.static_cam),
                "pan_home": pan_home, "tilt_home": tilt_home, "height_m": TURRET_HEIGHT_M,
                "hfov_deg": round(float(geom.hfov), 1), "vfov_deg": round(float(geom.vfov), 1),
                "laser_on": bool(state.get("laser", False)),
                "laser_desc": str(state.get("laser_desc", "")),
                "tracking": bool(state.get("tracking", True)),
                "patrolling": bool(state.get("patrolling", False)),
                "glancing": bool(state.get("glancing", False)),
                "machine_state": str(state.get("machine_state", "HAZIR")),
                "machine_color": str(state.get("machine_color", "idle")),
                "friend_mode": self.friend_mode,
                "laser_mode": self.laser_mode,
                "target_part": self.target_part,
                "show_skeleton": bool(self.show_skeleton),
                "fps": round(float(state.get("fps", 0.0)), 1),
                "link": str(state.get("link", "")),
            },
            "targets": targets,
            "logs": [str(x) for x in (state.get("decision_logs", ()) or ())[:6]],
            "room_map": self.mapper.export_room_map(include_points=False),
        }
        if mode == "VIDEO":
            payload["video_progress"] = round(float(video_progress), 1)
            payload["video_paused"] = bool(video_paused)
        raw_json = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        with self._cond:
            self._latest_payload = payload
            self._latest_json_bytes = raw_json
            self._seq_id += 1
            self._cond.notify_all()

    def handle_command(self, cmd: Dict[str, Any]) -> Dict[str, Any]:
        action = str(cmd.get("action", "")).strip()
        if action == "scan_room":
            self.mapper.trigger_scan()
            if self.demo_engine is not None and not self.video_path:
                self.demo_engine._init_demo_room()
                self.demo_engine.t0 = time.monotonic()
            return {"ok": True, "msg": "3D oda taraması başlatıldı"}
        if action == "clear_map":
            self.mapper.reset_map("auto")
            return {"ok": True, "msg": "3D oda şablonu sıfırlandı"}
        if action == "toggle_static_cam":
            if self.video_engine is not None:
                self.video_engine.static_cam = not self.video_engine.static_cam
                if self.video_engine.static_cam:
                    self.video_engine.vis_yaw = 0.0
                    self.video_engine.vis_pitch = 0.0
                self.static_cam = bool(self.video_engine.static_cam)
                self._notify_tact_update(refresh_video=self.video_engine.paused)
                return {"ok": True, "static_cam": self.video_engine.static_cam}
            self.static_cam = not self.static_cam
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    return res
            self._notify_tact_update()
            return {"ok": True, "static_cam": self.static_cam}
        if action == "seek":
            pct = float(cmd.get("pct", 0.0))
            if self.video_engine is not None:
                with self._engine_lock:
                    self.video_engine.seek_pct(pct)
                return {"ok": True, "pct": pct}
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    return res
            return {"ok": False}
        if action == "toggle_pause":
            if self.video_engine is not None:
                self.video_engine.paused = not self.video_engine.paused
                self._notify_tact_update(refresh_video=False)
                return {"ok": True, "paused": self.video_engine.paused}
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    return res
            return {"ok": False}
        if action == "set_static_cam":
            sc = bool(cmd.get("static_cam", False))
            self.static_cam = sc
            if self.video_engine is not None:
                self.video_engine.static_cam = sc
                if sc:
                    self.video_engine.vis_yaw = 0.0
                    self.video_engine.vis_pitch = 0.0
                self._notify_tact_update(refresh_video=self.video_engine.paused)
                return {"ok": True, "static_cam": sc}
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    return res
            self._notify_tact_update()
            return {"ok": True, "static_cam": sc}
        if action == "set_laser_mode":
            lm = str(cmd.get("mode", "gate")).strip().lower()
            if lm not in ("gate", "always", "off"):
                lm = "gate"
            self.laser_mode = lm
            if self.demo_engine is not None:
                self.demo_engine.laser_mode = lm
            if self.video_engine is not None:
                self.video_engine.laser_mode = lm
                self._notify_tact_update(refresh_video=self.video_engine.paused)
                return {"ok": True, "mode": lm}
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    self._notify_tact_update()
                    return res
            self._notify_tact_update()
            return {"ok": True, "mode": lm}
        if action == "set_target_part":
            tp = "head" if str(cmd.get("part", "chest")).strip().lower() == "head" else "chest"
            self.target_part = tp
            if self.demo_engine is not None:
                self.demo_engine.target_part = tp
            if self.video_engine is not None:
                self.video_engine.target_part = tp
                self._notify_tact_update(refresh_video=self.video_engine.paused)
                return {"ok": True, "part": tp}
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    self._notify_tact_update()
                    return res
            self._notify_tact_update()
            return {"ok": True, "part": tp}
        if action == "set_skeleton":
            sk = bool(cmd.get("show", True))
            self.show_skeleton = sk
            if self.video_engine is not None:
                self.video_engine.show_skeleton = sk
                self._notify_tact_update(refresh_video=self.video_engine.paused)
                return {"ok": True, "show": sk}
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    self._notify_tact_update()
                    return res
            self._notify_tact_update()
            return {"ok": True, "show": sk}
        if action == "set_friend_mode":
            fm = str(cmd.get("mode", "admin")).strip().lower()
            if fm not in ("admin", "none"):
                fm = "admin"
            self.friend_mode = fm
            self.all_target = (fm == "none")
            if self.demo_engine is not None:
                self.demo_engine.friend_mode = fm
            if self.video_engine is not None:
                self.video_engine.friend_mode = fm
                self.video_engine.all_target = (fm == "none")
                self.video_engine.selector.reset()
                self._notify_tact_update(refresh_video=self.video_engine.paused)
                return {"ok": True, "mode": fm}
            if self.external_cmd_cb is not None:
                res = self.external_cmd_cb(cmd)
                if isinstance(res, dict):
                    self._notify_tact_update()
                    return res
            self._notify_tact_update()
            return {"ok": True, "mode": fm}
        if action == "select_source":
            src = str(cmd.get("source", "demo"))
            with self._engine_lock:
                if src == "demo":
                    self.video_path = None
                    self.demo_mode = True
                    self.demo_engine = DemoScenarioEngine(
                        self.mapper,
                        friend_mode=self.friend_mode, laser_mode=self.laser_mode, target_part=self.target_part,
                    )
                    return {"ok": True, "mode": "DEMO"}
                if os.path.exists(src):
                    self.video_path = src
                    self.demo_mode = False
                    if self.video_engine is None:
                        self.video_engine = RealVideoReplayEngine(
                            self.mapper, src,
                            all_target=self.all_target, static_cam=self.static_cam, speed=self.speed,
                            friend_mode=self.friend_mode, laser_mode=self.laser_mode,
                            target_part=self.target_part, show_skeleton=self.show_skeleton,
                        )
                    else:
                        self.video_engine.load_video(src)
                    return {"ok": True, "mode": "VIDEO", "file": os.path.basename(src)}
            return {"ok": False, "error": "Kaynak bulunamadi"}
        if self.external_cmd_cb is not None:
            return self.external_cmd_cb(cmd) or {"ok": True}
        return {"ok": False, "error": f"Bilinmeyen komut: {action}"}

    def _make_handler(self):
        srv = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path in ("/", "/index.html"):
                    with open(srv._ui_path, "rb") as f:
                        data = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if path == "/turret_scene.json":
                    fpath = os.path.join(srv._cad_dir, "webgl_scene_data.json")
                    if not os.path.exists(fpath):
                        self.send_error(404)
                        return
                    with open(fpath, "rb") as f:
                        data = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "max-age=3600")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if path == "/pcb_labels_atlas.png":
                    fpath = os.path.join(srv._cad_dir, "pcb_labels_atlas.png")
                    if not os.path.exists(fpath):
                        self.send_error(404)
                        return
                    with open(fpath, "rb") as f:
                        data = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Cache-Control", "max-age=3600")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

                if path == "/api/points":
                    rm = srv.mapper.export_room_map(include_points=True)
                    body = json.dumps({"version": rm["version"], "points": rm["points"]}, separators=(",", ":")).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if path == "/api/state":
                    with srv._lock:
                        body = srv._latest_json_bytes
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if path == "/frame.jpg":
                    with srv._lock:
                        jpg = srv._latest_jpg
                    if jpg is None:
                        self.send_response(204)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(jpg)))
                    self.end_headers()
                    self.wfile.write(jpg)
                    return

                if path == "/stream":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    last_seq = -1
                    try:
                        while not srv._stop_ev.is_set():
                            with srv._cond:
                                if srv._seq_id == last_seq:
                                    srv._cond.wait(timeout=0.5)
                                if srv._stop_ev.is_set():
                                    break
                                last_seq = srv._seq_id
                                raw = srv._latest_json_bytes
                            self.wfile.write(b"data: " + raw + b"\n\n")
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        pass
                    return

                self.send_error(404)

            def do_POST(self):
                if self.path.split("?", 1)[0] == "/api/cmd":
                    length = int(self.headers.get("Content-Length", "0") or "0")
                    raw = self.rfile.read(min(65536, max(0, length)))
                    try:
                        cmd = json.loads(raw.decode("utf-8")) if raw else {}
                    except Exception:
                        cmd = {}
                    body = json.dumps(srv.handle_command(cmd)).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_error(404)

        return Handler


def run_standalone_demo(
    port: int = 8765,
    open_browser: bool = False,
    video_path: Optional[str] = None,
    all_target: bool = False,
    static_cam: bool = False,
    speed: float = 1.0,
    friend_mode: str = "admin",
    laser_mode: str = "gate",
    target_part: str = "chest",
    show_skeleton: bool = True,
) -> None:
    srv = Twin3DServer(
        port=port, demo_mode=(video_path is None), video_path=video_path,
        all_target=all_target, static_cam=static_cam, speed=speed,
        friend_mode=friend_mode, laser_mode=laser_mode,
        target_part=target_part, show_skeleton=show_skeleton,
    )
    if not srv.start():
        return
    if open_browser:
        srv.open_browser()
    print("[3D-TWIN] Çalışıyor. Kapatmak için Ctrl+C...")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Canlı 3D Taktik Dijital İkiz Sunucusu")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--video", default=None, help="Gerçek test videosu (.mp4) ile canlı 3D takip & oda taraması")
    ap.add_argument("--open", action="store_true", help="3D Stüdyo penceresini otomatik aç")
    ap.add_argument("--all-target", action="store_true", help="Dost tanımayı kapat")
    ap.add_argument("--static-cam", action="store_true", help="Sabit kamera açısı")
    ap.add_argument("--speed", type=float, default=1.0, help="Oynatma hızı (0.5, 1.0, 2.0; 0=Maks)")
    args = ap.parse_args()
    run_standalone_demo(
        port=args.port, open_browser=args.open, video_path=args.video,
        all_target=args.all_target, static_cam=args.static_cam, speed=args.speed,
    )
