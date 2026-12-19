"""YOLO11-Pose + BoT-SORT çoklu nesne takibi, iskelet tabanlı tehdit puanlama ve 512-D ArcFace kimlik tanıma."""

import hashlib
import os
import shutil
import sys
import tempfile
import threading
import types
from dataclasses import dataclass, field
from typing import Optional, Tuple

import numpy as np

# COCO 17 eklem iskelet bağlantıları (görselleştirme için)
POSE_SKELETON = (
    (0, 1), (0, 2), (1, 3), (2, 4),             # kafa / yüz
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),    # omuzlar ve kollar
    (5, 11), (6, 12), (11, 12),                 # gövde (omuz -> kalça)
    (11, 13), (13, 15), (12, 14), (14, 16),     # bacaklar
)


def _ensure_lap_shim():
    """lap paketi kurulu olmayan Python ortamlarında SciPy ile BoT-SORT uyumluluğu sağlar."""
    try:
        import lap
        if getattr(lap, "__version__", None):
            return
    except Exception:
        pass
    try:
        from scipy.optimize import linear_sum_assignment
    except Exception:
        return

    shim = types.ModuleType("lap")
    shim.__version__ = "0.5.12-scipy"

    def _lapjv(cost_matrix, extend_cost=True, cost_limit=np.inf):
        cm = np.asarray(cost_matrix, dtype=np.float64)
        n_rows, n_cols = cm.shape
        x = np.full(n_rows, -1, dtype=np.int32)
        y = np.full(n_cols, -1, dtype=np.int32)
        if n_rows == 0 or n_cols == 0:
            return 0.0, x, y
        if np.isfinite(cost_limit):
            # Eşik üstü maliyetleri engelleyerek lapjv(cost_limit=...) davranışını koru
            big = float(cost_limit) + 1e4
            padded = np.full((n_rows + n_cols, n_cols + n_rows), big, dtype=np.float64)
            capped = np.where(cm <= cost_limit, cm, big)
            padded[:n_rows, :n_cols] = capped
            padded[:n_rows, n_cols:] = float(cost_limit)
            padded[n_rows:, :n_cols] = float(cost_limit)
            padded[n_rows:, n_cols:] = 0.0
            ri, ci = linear_sum_assignment(padded)
            total = 0.0
            for r, c in zip(ri, ci):
                if r < n_rows and c < n_cols and cm[r, c] <= cost_limit:
                    x[r] = c
                    y[c] = r
                    total += cm[r, c]
            return float(total), x, y
        ri, ci = linear_sum_assignment(cm)
        total = 0.0
        for r, c in zip(ri, ci):
            x[r] = c
            y[c] = r
            total += cm[r, c]
        return float(total), x, y

    shim.lapjv = _lapjv
    sys.modules["lap"] = shim


@dataclass
class Detection:
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float
    cls: int
    name: str = ""
    track_id: Optional[int] = None                                    # BoT-SORT kalıcı takip kimliği
    head_box: Optional[Tuple[float, float, float, float]] = None      # (hx1, hy1, hx2, hy2)
    head_center: Optional[Tuple[float, float]] = None                 # (hx, hy)
    chest_box: Optional[Tuple[float, float, float, float]] = None     # (cx1, cy1, cx2, cy2)
    chest_center: Optional[Tuple[float, float]] = None                # (cx, cy)
    keypoints: Optional[np.ndarray] = field(default=None, compare=False, repr=False)  # (17, 3)
    body_scale: float = 0.0                                           # yakınlık ölçütü (piksel eşdeğeri)
    identity: str = "YABANCI"                                         # 'admin' veya 'YABANCI'
    identity_conf: float = 0.0
    is_friendly: bool = False
    facing_away: bool = False                                         # Sırtı kameraya dönük mü (iskelet yönü)
    last_stranger_face_t: float = 0.0                                 # Son net yabancı yüz doğrulama zamanı
    threat_score: float = 0.0                                         # 0-100 davranışsal tehdit puanı
    threat_level: str = "NORMAL"                                      # NORMAL / DIKKAT / TEHDIT / YUKSEK
    threat_reasons: Tuple[str, ...] = ()                              # Örn. ('ANI KOL', 'KOL YUKARI')
    threat_armed: bool = False                                        # Histerezisli lazer yetkisi (>=50 aç, <=35 kapat; config.json)

    @property
    def center(self):
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)

    @property
    def area(self):
        return max(0.0, self.x2 - self.x1) * max(0.0, self.y2 - self.y1)

    def aim_point(self, aim_y=0.45, target_part="chest"):
        """Kutunun içindeki nişan noktası: 'chest' (gövde/kalp), 'head' (kafa) veya 'center'."""
        if target_part == "chest":
            if self.chest_center is not None:
                return self.chest_center
            if self.head_center is not None:
                return (self.head_center[0], self.head_center[1] + (self.y2 - self.y1) * 0.18)
            return ((self.x1 + self.x2) / 2.0, self.y1 + 0.30 * (self.y2 - self.y1))
        if target_part == "head":
            if self.head_center is not None:
                return self.head_center
            return ((self.x1 + self.x2) / 2.0, self.y1 + 0.14 * (self.y2 - self.y1))
        return ((self.x1 + self.x2) / 2.0, self.y1 + aim_y * (self.y2 - self.y1))


def iou(a, b):
    ix1, iy1 = max(a.x1, b.x1), max(a.y1, b.y1)
    ix2, iy2 = min(a.x2, b.x2), min(a.y2, b.y2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0


def _resolve_file(path_str):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        path_str,
        os.path.join(here, path_str),
        os.path.join(here, "..", "models", os.path.basename(path_str)),
        os.path.join(here, "..", os.path.basename(path_str)),
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def _safe_native_path(path_str):
    """Ultralytics (tek tırnak ') ve OpenCV C++ DNN/YuNet/SFace (Türkçe Unicode
    karakterler / tek tırnak) yol hatalarını önlemek için dosyayı saf ASCII,
    tek tırnaksız bir yerel yola eşler."""
    if not path_str or not os.path.exists(path_str):
        return path_str
    ap = os.path.abspath(path_str)
    if ap.isascii() and "'" not in ap:
        return ap

    # 1) Windows 8.3 kısa yol dene (varsa ek kopya gerekmez)
    if os.name == "nt":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            n = ctypes.windll.kernel32.GetShortPathNameW(ap, buf, len(buf))
            if 0 < n < len(buf) and buf.value.isascii() and "'" not in buf.value and os.path.exists(buf.value):
                return buf.value
        except Exception:
            pass

    # 2) Saf ASCII ve tek tırnaksız yerel önbellek dizinlerinden ilk yazılabilir olanı kullan
    h = hashlib.sha1(os.path.dirname(ap).encode("utf-8", errors="replace")).hexdigest()[:10]
    cache_roots = [
        tempfile.gettempdir(),
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "AppData", "Local"),
        os.environ.get("ProgramData", r"C:\ProgramData"),
    ]
    for root in cache_roots:
        if not root or not root.isascii() or "'" in root:
            continue
        try:
            cache_dir = os.path.join(root, "lazer_taret_native_cache", h)
            os.makedirs(cache_dir, exist_ok=True)
            dst = os.path.join(cache_dir, os.path.basename(ap))
            src_st = os.stat(ap)
            need_copy = True
            if os.path.isfile(dst):
                dst_st = os.stat(dst)
                if dst_st.st_size == src_st.st_size and int(dst_st.st_mtime) == int(src_st.st_mtime):
                    need_copy = False
            if need_copy:
                shutil.copy2(ap, dst)
            if os.path.isfile(dst):
                return dst
        except Exception:
            continue

    # 3) Son çare: aynı sürücüde göreli yol dene
    try:
        rel = os.path.relpath(ap)
        if rel.isascii() and "'" not in rel and os.path.exists(rel):
            return rel
    except Exception:
        pass
    return ap


_safe_ultralytics_path = _safe_native_path


class Detector:
    """YOLO11-Pose + dahili BoT-SORT (GMC hareketli kamera telafisi) insan algılayıcı ve takipçisi."""

    def __init__(self, model="yolo11n-pose.pt", confidence=0.22, imgsz=640, classes=None,
                 kpt_conf=0.30, tracker="botsort_taret.yaml"):
        _ensure_lap_shim()
        import torch
        from ultralytics import YOLO

        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.half = self.device != "cpu"
        self.conf = float(confidence)
        # CPU'da 480p ile ~2x hız (40 FPS potansiyeli), CUDA GPU aktifken tam 640p!
        self.imgsz = int(imgsz) if self.half else min(int(imgsz), 480)
        self.classes = list(classes) if classes else None
        self.kpt_conf = float(kpt_conf)
        self._pred_kwargs = {}

        raw_path = _resolve_file(model) or model
        raw_tracker = _resolve_file(tracker) or "botsort.yaml"
        path = _safe_ultralytics_path(raw_path)
        tracker_path = _safe_ultralytics_path(raw_tracker)
        self.tracker_cfg = tracker_path
        print(f"[yolo] model={raw_path} takipci={os.path.basename(raw_tracker)} cihaz={'GPU' if self.half else 'CPU'}")
        self.model = YOLO(path)

        # Isınma çağrısı (takipçi durumunu kirletmemek için predict ile)
        self.model.predict(np.zeros((480, 640, 3), dtype=np.uint8), verbose=False,
                           imgsz=self.imgsz, device=self.device, **self._pred_kwargs)

    def reset_tracker(self):
        """BoT-SORT takipçi geçmişini sıfırlar."""
        predictor = getattr(self.model, "predictor", None)
        if predictor is not None and hasattr(predictor, "trackers"):
            for trk in predictor.trackers:
                if hasattr(trk, "reset"):
                    trk.reset()

    def detect(self, frame, use_tracker=True):
        if use_tracker:
            res = self.model.track(
                frame, persist=True, tracker=self.tracker_cfg,
                verbose=False, conf=self.conf, iou=0.45, imgsz=self.imgsz,
                classes=self.classes, device=self.device, **self._pred_kwargs,
            )
        else:
            res = self.model.predict(
                frame, verbose=False, conf=self.conf, iou=0.45, imgsz=self.imgsz,
                classes=self.classes, device=self.device, **self._pred_kwargs,
            )

        out = []
        fh = frame.shape[0]
        for r in res:
            if r.boxes is None or len(r.boxes) == 0:
                continue
            xyxy = r.boxes.xyxy.cpu().numpy()
            confs = r.boxes.conf.cpu().numpy()
            clss = r.boxes.cls.cpu().numpy().astype(int)
            tids = r.boxes.id.int().cpu().numpy() if (r.boxes.id is not None) else None
            kpts_xy = r.keypoints.xy.cpu().numpy() if (r.keypoints is not None) else None
            kpts_cf = (r.keypoints.conf.cpu().numpy()
                       if (r.keypoints is not None and r.keypoints.conf is not None) else None)

            for i, ((x1, y1, x2, y2), c, k) in enumerate(zip(xyxy, confs, clss)):
                bw = float(x2 - x1)
                bh = float(y2 - y1)
                if bw < 28.0 or bh < 45.0:
                    continue
                # Yatakta uzanan yatay şekilleri / yorgan sahte kutularını ele (yakın gövde hariç)
                if bw > bh * 1.60 and bh < fh * 0.55:
                    continue
                if bw > bh * 1.40 and float(c) < 0.60:
                    continue

                track_id = int(tids[i]) if (tids is not None and i < len(tids)) else None
                head_box = None
                head_center = None
                chest_box = None
                chest_center = None
                full_kpts = None
                body_scale = bh
                facing_away = False

                if kpts_xy is not None and i < len(kpts_xy):
                    pts = kpts_xy[i]
                    kcf = kpts_cf[i] if (kpts_cf is not None and i < len(kpts_cf)) else np.where(pts[:, 0] > 0, 1.0, 0.0)
                    valid_mask = (pts[:, 0] > 0) & (pts[:, 1] > 0) & (kcf >= self.kpt_conf)
                    high_mask = (pts[:, 0] > 0) & (pts[:, 1] > 0) & (kcf >= 0.50)

                    # Tek kol/el, askıdaki kıyafet veya yastık sahte tespitlerini ele
                    n_head = int(valid_mask[:5].sum())
                    n_body = int(valid_mask[5:13].sum())
                    n_up50 = int(high_mask[:13].sum())
                    has_anchor = (n_head >= 1) or (bool(valid_mask[5]) and bool(valid_mask[6]))
                    if float(c) < 0.65 and (n_up50 < 3 or not has_anchor or (n_head == 0 and n_body < 4)):
                        continue

                    full_kpts = np.column_stack([pts, kcf])

                    # Kafa: burun, gözler ve kulaklar (0..4)
                    head_pts = pts[:5][valid_mask[:5]]
                    if len(head_pts) >= 1:
                        hx1, hy1 = np.min(head_pts, axis=0)
                        hx2, hy2 = np.max(head_pts, axis=0)
                        pad_w = max(20.0, (hx2 - hx1) * 0.45)
                        pad_h = max(22.0, (hy2 - hy1) * 0.65)
                        head_box = (
                            max(float(x1), float(hx1 - pad_w)),
                            max(float(y1), float(hy1 - pad_h)),
                            min(float(x2), float(hx2 + pad_w)),
                            min(float(y2), float(hy2 + pad_h * 0.5)),
                        )
                        head_center = (float((hx1 + hx2) / 2.0), float((hy1 + hy2) / 2.0))

                    # Gövde / Göğüs / Kalp: omuzlar (5, 6) ve kalçalar (11, 12)
                    sh_l_ok, sh_r_ok = bool(valid_mask[5]), bool(valid_mask[6])
                    hip_l_ok, hip_r_ok = bool(valid_mask[11]), bool(valid_mask[12])

                    # Sırtı kameraya dönük tespiti: burun/göz yok + omuzlar ters dizilimli (veya üst kenar kesik değilken yüz görünmüyor)
                    front_face_ok = bool(valid_mask[0] or valid_mask[1] or valid_mask[2])
                    if not front_face_ok:
                        if sh_l_ok and sh_r_ok:
                            sh_dx = float(pts[5, 0] - pts[6, 0])  # Ön cephede sol omuz(5) sağdadır (>0), arkada soldadır (<0)
                            sh_span = max(20.0, float(np.hypot(pts[5, 0] - pts[6, 0], pts[5, 1] - pts[6, 1])))
                            if sh_dx < -0.12 * sh_span:
                                facing_away = True
                            elif float(y1) > 22.0 and (bool(valid_mask[3]) or bool(valid_mask[4])):
                                facing_away = True
                        elif float(y1) > 22.0 and (bool(valid_mask[3]) or bool(valid_mask[4])):
                            facing_away = True

                    if sh_l_ok and sh_r_ok:
                        sh_x = float((pts[5, 0] + pts[6, 0]) * 0.5)
                        sh_y = float((pts[5, 1] + pts[6, 1]) * 0.5)
                        sh_w = float(np.hypot(pts[5, 0] - pts[6, 0], pts[5, 1] - pts[6, 1]))

                        if hip_l_ok and hip_r_ok:
                            torso_h = max(0.0, float((pts[11, 1] + pts[12, 1]) * 0.5) - sh_y)
                        elif hip_l_ok or hip_r_ok:
                            torso_h = max(0.0, float(pts[11, 1] if hip_l_ok else pts[12, 1]) - sh_y)
                        else:
                            torso_h = 0.0

                        if torso_h > 20.0:
                            cy = sh_y + 0.28 * torso_h
                            body_scale = torso_h * 3.1 + sh_w * 0.35
                        else:
                            cy = sh_y + 0.35 * max(20.0, abs(float(pts[5, 0] - pts[6, 0])))
                            if sh_w > 18.0:
                                body_scale = max(bh, sh_w * 3.8)

                        cx = sh_x
                        cw = max(22.0, sh_w * 0.40)
                        ch = max(18.0, cw * 0.75)
                        chest_center = (float(cx), float(cy))
                        chest_box = (
                            max(float(x1), float(cx - cw)),
                            max(float(y1), float(cy - ch)),
                            min(float(x2), float(cx + cw)),
                            min(float(y2), float(cy + ch)),
                        )
                    elif sh_l_ok or sh_r_ok:
                        sh_idx = 5 if sh_l_ok else 6
                        cx = (0.6 * head_center[0] + 0.4 * ((x1 + x2) * 0.5)) if head_center is not None else ((x1 + x2) * 0.5)
                        hip_y = float(pts[11, 1]) if hip_l_ok else (float(pts[12, 1]) if hip_r_ok else None)
                        if hip_y is not None and (hip_y - float(pts[sh_idx, 1])) > 20.0:
                            torso_h = hip_y - float(pts[sh_idx, 1])
                            cy = float(pts[sh_idx, 1]) + 0.28 * torso_h
                            body_scale = max(bh, torso_h * 3.2)
                        else:
                            cy = float(pts[sh_idx, 1]) + 0.14 * bh
                        cw = max(24.0, bw * 0.20)
                        ch = max(18.0, bh * 0.11)
                        chest_center = (float(cx), float(cy))
                        chest_box = (
                            max(float(x1), float(cx - cw)),
                            max(float(y1), float(cy - ch)),
                            min(float(x2), float(cx + cw)),
                            min(float(y2), float(cy + ch)),
                        )

                if head_box is None:
                    head_box = (float(x1 + bw * 0.2), float(y1), float(x2 - bw * 0.2), float(y1 + bh * 0.25))
                    head_center = (float((x1 + x2) / 2.0), float(y1 + bh * 0.14))

                if chest_box is None:
                    cx, cy = (x1 + x2) / 2.0, y1 + bh * 0.30
                    cw, ch = max(25.0, bw * 0.20), max(20.0, bh * 0.12)
                    chest_center = (float(cx), float(cy))
                    chest_box = (
                        max(float(x1), float(cx - cw)),
                        max(float(y1), float(cy - ch)),
                        min(float(x2), float(cx + cw)),
                        min(float(y2), float(cy + ch)),
                    )

                out.append(Detection(
                    float(x1), float(y1), float(x2), float(y2),
                    float(c), int(k), r.names.get(int(k), str(k)),
                    track_id=track_id,
                    head_box=head_box, head_center=head_center,
                    chest_box=chest_box, chest_center=chest_center,
                    keypoints=full_kpts, body_scale=float(body_scale),
                    facing_away=bool(facing_away),
                ))

        # Yakın çekimde aynı kişinin kolunun/elinin ayrı bir alt-kutu olarak bölünmesini engelle
        if len(out) > 1:
            out.sort(key=lambda d: d.conf, reverse=True)
            filtered = []
            for d in out:
                d_area = max(1.0, d.area)
                is_dup = False
                for kept in filtered:
                    ix1, iy1 = max(d.x1, kept.x1), max(d.y1, kept.y1)
                    ix2, iy2 = min(d.x2, kept.x2), min(d.y2, kept.y2)
                    if (max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1) / d_area) >= 0.65:
                        is_dup = True
                        break
                if not is_dup:
                    filtered.append(d)
            out = filtered
        return out


class TargetSelector:
    """BoT-SORT Track ID destekli akıllı hedef yöneticisi:
    - Otomatik mod: Tehdit (YABANCI) önceliklidir; eşit mesafede kilit sadakatiyle en yakına odaklanır.
    - Manuel mod (TAB veya Fare): Kullanıcının seçtiği hedefe sadık kalır.
    - Reset (R): Otomatik en yakın hedef moduna geri döner.
    """

    def __init__(self, mode="closest", hysteresis_factor=1.28, switch_frames=12, max_jump_frac=0.45,
                 priority_min_score=45.0, priority_margin=15.0):
        self.mode = mode
        self.hysteresis_factor = float(hysteresis_factor)
        self.switch_frames = max(1, int(switch_frames))
        self.max_jump_frac = float(max_jump_frac)
        self.priority_min_score = float(priority_min_score)
        self.priority_margin = float(priority_margin)
        self.current = None
        self.is_manual = False
        self.all_targets = []
        self.active_idx = 0
        self._cand_streak = 0
        self._threat_streak = 0
        self._high_threat_streak = 0
        self._prev_scores = []  # [(Detection, smoothed_score), ...]
        self.switched = False

    def reset(self):
        self.current = None
        self.is_manual = False
        self.all_targets = []
        self.active_idx = 0
        self._cand_streak = 0
        self._threat_streak = 0
        self._high_threat_streak = 0
        self._prev_scores = []
        self.switched = False

    def _match_target(self, target, detections, frame_w, frame_h):
        """Mevcut hedefi önce BoT-SORT Track ID, yoksa IoU/mesafe ile eşleştirir."""
        if not detections or target is None:
            return None
        if target.track_id is not None:
            for d in detections:
                if d.track_id == target.track_id:
                    return d
        best = max(detections, key=lambda d: iou(d, target))
        if iou(best, target) >= 0.12:
            return best
        cx, cy = target.center
        best = min(detections, key=lambda d: (d.center[0] - cx) ** 2 + (d.center[1] - cy) ** 2)
        dist = np.hypot(best.center[0] - cx, best.center[1] - cy)
        if dist <= self.max_jump_frac * np.hypot(frame_w, frame_h):
            return best
        return None

    def _threat_score(self, d, frame_w, frame_h):
        if self.mode == "center":
            cx, cy = frame_w / 2.0, frame_h / 2.0
            dist = np.hypot(d.center[0] - cx, d.center[1] - cy)
            return 1.0 - min(1.0, dist / max(1.0, np.hypot(cx, cy)))
        return d.body_scale if d.body_scale > 0 else max(0.0, d.y2 - d.y1)

    def _compute_smoothed_scores(self, detections, frame_w, frame_h):
        raw_scores = [self._threat_score(d, frame_w, frame_h) for d in detections]
        if self.mode == "center" or not self._prev_scores:
            self._prev_scores = list(zip(detections, raw_scores))
            return {id(d): sc for d, sc in self._prev_scores}

        prev_dets = [pd for pd, _ in self._prev_scores]
        scores = {}
        new_prev = []
        used_prev = set()
        for d, raw in zip(detections, raw_scores):
            avail = [pd for idx, pd in enumerate(prev_dets) if idx not in used_prev]
            pm = self._match_target(d, avail, frame_w, frame_h) if avail else None
            if pm is not None:
                p_idx = prev_dets.index(pm)
                used_prev.add(p_idx)
                smooth = 0.72 * self._prev_scores[p_idx][1] + 0.28 * raw
            else:
                smooth = raw
            scores[id(d)] = smooth
            new_prev.append((d, smooth))
        self._prev_scores = new_prev
        return scores

    def update(self, detections, frame_w, frame_h):
        self.switched = False
        if not detections:
            self.all_targets = []
            self.current = None
            self._cand_streak = 0
            self._threat_streak = 0
            self._prev_scores = []
            return None

        scores = self._compute_smoothed_scores(detections, frame_w, frame_h)
        sorted_dets = sorted(
            detections,
            key=lambda d: (
                0 if d.is_friendly else 1,
                1 if (not d.is_friendly and d.threat_armed) else 0,
                1 if (not d.is_friendly and d.threat_score >= self.priority_min_score) else 0,
                d.threat_score if (not d.is_friendly and (d.threat_armed or d.threat_score >= self.priority_min_score)) else 0.0,
                scores[id(d)],
            ),
            reverse=True,
        )
        self.all_targets = sorted_dets
        threats = [d for d in sorted_dets if not d.is_friendly]

        prev_current = self.current
        matched = self._match_target(self.current, sorted_dets, frame_w, frame_h)

        if self.is_manual:
            self._cand_streak = 0
            self._threat_streak = 0
            self._high_threat_streak = 0
            if matched is not None:
                self.current = matched
            else:
                self.is_manual = False
                self.current = sorted_dets[0]
                self.switched = True
        else:
            if matched is None:
                self.current = sorted_dets[0]
                self._cand_streak = 0
                self._threat_streak = 0
                self._high_threat_streak = 0
                self.switched = (prev_current is not None)
            elif matched.is_friendly and threats:
                self._cand_streak = 0
                self._high_threat_streak = 0
                self._threat_streak += 1
                # KIRMIZI tehditte anında (4 kare ~0.2sn), sakin yabancıda ping-pong önlemek için 18 kare (~1.0sn) bekle
                top_th = threats[0]
                is_urgent = bool(top_th.threat_armed or top_th.threat_score >= self.priority_min_score)
                need_frames = 4 if is_urgent else 18
                if self._threat_streak >= need_frames:
                    self.current = top_th
                    self._threat_streak = 0
                    self.switched = True
                else:
                    self.current = matched
            elif self.mode == "sticky":
                self.current = matched
                self._cand_streak = 0
                self._threat_streak = 0
                self._high_threat_streak = 0
            else:
                self._threat_streak = 0
                pool = threats if (not matched.is_friendly and threats) else sorted_dets

                # Önce KIRMIZI (threat_armed) tehdit önceliği: sakin hedeften 4 karede (~0.2sn) anında KIRMIZI'ya dön!
                red_cands = [d for d in pool if (not d.is_friendly) and d.threat_armed]
                top_risk = max(red_cands, key=lambda d: d.threat_score) if red_cands else max(pool, key=lambda d: d.threat_score)
                want_red_urgent = (
                    (not matched.threat_armed)
                    and (not top_risk.is_friendly)
                    and top_risk.threat_armed
                    and (top_risk is not matched)
                )
                want_higher_risk = (
                    (not top_risk.is_friendly)
                    and (top_risk is not matched)
                    and (top_risk.threat_score >= self.priority_min_score)
                    and (top_risk.threat_score >= matched.threat_score + self.priority_margin)
                )
                if want_red_urgent or want_higher_risk:
                    self._high_threat_streak += 1
                    self._cand_streak = 0
                    need_f = 4 if want_red_urgent else 6
                    if self._high_threat_streak >= need_f:
                        self.current = top_risk
                        self._high_threat_streak = 0
                        self.switched = True
                    else:
                        self.current = matched
                else:
                    self._high_threat_streak = 0
                    # Davranışsal fark yoksa mevcut Akıllı En Yakın (mesafe histerezisi) kuralı
                    best_cand = max(pool, key=lambda d: scores[id(d)])
                    if best_cand is matched:
                        self._cand_streak = 0
                        self.current = matched
                    else:
                        cur_score = scores[id(matched)]
                        best_score = scores[id(best_cand)]
                        if best_score > cur_score * self.hysteresis_factor:
                            self._cand_streak += 1
                            if self._cand_streak >= self.switch_frames:
                                self.current = best_cand
                                self._cand_streak = 0
                                self.switched = True
                            else:
                                self.current = matched
                        else:
                            self._cand_streak = 0
                            self.current = matched

        try:
            self.active_idx = self.all_targets.index(self.current)
        except ValueError:
            self.active_idx = 0
        return self.current

    def cycle_target(self):
        if not self.all_targets:
            return None
        self.is_manual = True
        self._cand_streak = 0
        self._threat_streak = 0
        self.active_idx = (self.active_idx + 1) % len(self.all_targets)
        self.current = self.all_targets[self.active_idx]
        return self.current, self.active_idx + 1, len(self.all_targets)

    def select_at_point(self, px, py):
        for idx, d in enumerate(self.all_targets):
            if d.x1 <= px <= d.x2 and d.y1 <= py <= d.y2:
                self.is_manual = True
                self._cand_streak = 0
                self._threat_streak = 0
                self.active_idx = idx
                self.current = d
                return d, idx + 1, len(self.all_targets)
        return None, 0, 0


_ARCFACE_DST = np.array([
    [38.2946, 51.6963],
    [73.5318, 51.5014],
    [56.0252, 71.7366],
    [41.5493, 92.3655],
    [70.7299, 92.2041],
], dtype=np.float32)


class IdentityRecognizer:
    """Olay tabanlı 512-D ArcFace kimlik tanıyıcı (BoT-SORT Track ID kilidi ile).

    - Yalnızca kimliği henüz bilinmeyen BoT-SORT ID'lerinin kafa kırpıntısında YuNet + ArcFace çalıştırır.
    - Bir Track ID 'admin' olarak onaylandığında kilitlenir; kişi ekranda kaldığı sürece
      bir daha yüz aramaz (ters ışıkta/arkası dönükken asla YABANCI'ya düşmez).
    """

    def __init__(self, model=None, confidence=0.40, imgsz=416,
                 every_n_frames=3, hold_s=1.0,
                 yunet_model="models/face_detection_yunet_2023mar.onnx",
                 arcface_model="models/arcface/w600k_r50.onnx",
                 sface_model="models/face_recognition_sface_2021dec.onnx",
                 gallery="models/face_gallery_arcface.npz",
                 verify_threshold=0.40,
                 recheck_interval_s=0.45):
        self.enabled = False
        self.verify_threshold = float(verify_threshold)
        self.recheck_interval_s = float(recheck_interval_s)
        # track_id -> {"label": str, "conf": float, "locked": bool, "face_confirmed": bool, ...}
        self._id_map = {}
        # Oturum içi geçici ADMIN gövde renk imzası (arkası dönük ID kopmasında ADMIN devri için)
        self._admin_appear = {}
        self._lock = threading.Lock()
        self._job_event = threading.Event()
        self._pending_jobs = None
        self._busy = False
        self._stop = False
        self._worker = None

        self._yunet = None
        self._arcface = None
        self._sface = None
        self._gallery = {}
        self._centroids = {}

        yp = _safe_native_path(_resolve_file(yunet_model))
        ap = _safe_native_path(_resolve_file(arcface_model) or _resolve_file("models/arcface/w600k_mbf.onnx"))
        sp = _safe_native_path(_resolve_file(sface_model))
        gp = _resolve_file(gallery)
        if not (yp and gp and (ap or sp)):
            print("[kimlik] uyari: YuNet/ArcFace veya galeri bulunamadi, kimlik tanima devre disi")
            return

        try:
            import cv2
            self._yunet = cv2.FaceDetectorYN.create(yp, "", (320, 320), 0.55, 0.3, 5000)
            data = np.load(gp)
            feat_dim = 0
            for k in data.files:
                arr = np.asarray(data[k], dtype=np.float32)
                if arr.ndim == 2 and len(arr) > 0:
                    key = k.strip().lower()
                    self._gallery[key] = arr
                    c = arr.mean(axis=0)
                    cn = float(np.linalg.norm(c))
                    if cn > 1e-6:
                        self._centroids[key] = c / cn
                    feat_dim = arr.shape[1]
            if feat_dim == 512 and ap:
                self._arcface = cv2.dnn.readNetFromONNX(ap)
                m_tag = "R50" if "r50" in os.path.basename(ap).lower() else "MBF"
                backend_name = f"ArcFace-512D-{m_tag}"
            elif feat_dim == 128 and sp:
                self._sface = cv2.FaceRecognizerSF.create(sp, "")
                backend_name = "SFace-128D"
            else:
                self._gallery.clear()
                self._centroids.clear()
                print("[kimlik] uyari: galeri boyutu ve model uyumsuz, kimlik tanima devre disi")
                return
            counts = ", ".join(f"{k}:{len(v)}" for k, v in self._gallery.items())
            print(f"[kimlik] Olay tabanli {backend_name} aktif ({counts}, esik={self.verify_threshold:.3f})")
        except Exception as e:
            print(f"[kimlik] yukleme hatasi: {e}")
            return

        self.enabled = True
        self._worker = threading.Thread(target=self._worker_loop, daemon=True, name="identity-worker")
        self._worker.start()

    def reset(self):
        with self._lock:
            self._id_map.clear()
            self._admin_appear.clear()

    def close(self):
        self._stop = True
        self._job_event.set()
        if self._worker is not None:
            self._worker.join(timeout=1.0)
            self._worker = None

    def _extract_embedding(self, cv2, img, face_row):
        if self._arcface is not None:
            src = np.asarray(face_row[4:14], dtype=np.float32).reshape(5, 2)
            M, _ = cv2.estimateAffinePartial2D(src, _ARCFACE_DST, method=cv2.LMEDS)
            if M is None:
                return None
            aligned = cv2.warpAffine(img, M, (112, 112), borderValue=0.0)
            blob = cv2.dnn.blobFromImage(
                aligned, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True
            )
            self._arcface.setInput(blob)
            feat = self._arcface.forward().flatten().astype(np.float32)
        else:
            aligned = self._sface.alignCrop(img, face_row)
            feat = self._sface.feature(aligned).flatten().astype(np.float32)
        norm = float(np.linalg.norm(feat))
        return (feat / norm) if norm > 1e-6 else None

    @staticmethod
    def _extract_torso_sig(frame, d):
        """Kişinin kendi gövde (üst kıyafet) bölgesinden hafif, normalize HSV+LAB renk imzası çıkarır."""
        import cv2
        fh, fw = frame.shape[:2]
        if d.chest_box is not None:
            x1, y1, x2, y2 = d.chest_box
            bh = max(20.0, d.y2 - d.y1)
            # Göğüsten bele doğru iç bölge (arka plan kenarlarından uzak)
            rx1 = max(0, int(x1))
            ry1 = max(0, int(y1))
            rx2 = min(fw, int(x2))
            ry2 = min(fh, int(min(d.y2 - 0.10 * bh, y2 + 0.18 * bh)))
        else:
            bw, bh = max(20.0, d.x2 - d.x1), max(40.0, d.y2 - d.y1)
            rx1 = max(0, int(d.x1 + 0.25 * bw))
            rx2 = min(fw, int(d.x2 - 0.25 * bw))
            ry1 = max(0, int(d.y1 + 0.22 * bh))
            ry2 = min(fh, int(d.y1 + 0.58 * bh))
        if (rx2 - rx1) < 20 or (ry2 - ry1) < 20:
            return None
        patch = frame[ry1:ry2, rx1:rx2]
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB)
        h_hist = cv2.calcHist([hsv], [0], None, [16], [0, 180]).flatten()
        s_hist = cv2.calcHist([hsv], [1], None, [8], [0, 256]).flatten()
        a_hist = cv2.calcHist([lab], [1], None, [8], [0, 256]).flatten()
        b_hist = cv2.calcHist([lab], [2], None, [8], [0, 256]).flatten()
        vec = np.concatenate([h_hist, s_hist, a_hist, b_hist]).astype(np.float32)
        norm = float(np.linalg.norm(vec))
        return (vec / norm) if norm > 1e-6 else None

    def _recognize_crop(self, crop, target_rel_center, rel_head_box=None):
        """Yalnızca hedef kişinin kendi baş kutusu içindeki yüz üzerinde YuNet + ArcFace çalıştırır."""
        import cv2
        ch, cw = crop.shape[:2]
        if ch < 24 or cw < 24:
            return None

        # Uzak/küçük yüzlerde YuNet hassasiyetini artırmak için ufak kırpıntıyı 220px civarına büyüt
        scale = 1.0
        if max(cw, ch) < 180:
            scale = min(2.2, 220.0 / max(1, max(cw, ch)))
        elif max(cw, ch) > 420:
            scale = 420.0 / max(cw, ch)

        if scale != 1.0:
            det_img = cv2.resize(crop, (int(round(cw * scale)), int(round(ch * scale))))
        else:
            det_img = crop

        dh, dw = det_img.shape[:2]
        self._yunet.setInputSize((dw, dh))
        _, faces = self._yunet.detect(det_img)
        if faces is None or len(faces) == 0:
            return None

        # Arka plandaki başka bir kişinin (omuz arkasından bakan) yüzünü ele!
        tcx = target_rel_center[0] * scale
        tcy = target_rel_center[1] * scale
        valid_faces = []
        if rel_head_box is not None:
            hx1, hy1, hx2, hy2 = [v * scale for v in rel_head_box]
            hw = max(20.0, hx2 - hx1)
            hh = max(20.0, hy2 - hy1)
            mx, my = 0.28 * hw, 0.30 * hh
            for f in faces:
                fcx = float(f[0] + 0.5 * f[2])
                fcy = float(f[1] + 0.5 * f[3])
                if (hx1 - mx <= fcx <= hx2 + mx) and (hy1 - my <= fcy <= hy2 + my) and float(f[2]) >= 0.28 * hw:
                    valid_faces.append(f)
        else:
            valid_faces = list(faces)

        if not valid_faces:
            return None

        best_face = min(
            valid_faces,
            key=lambda f: float(np.hypot((f[0] + 0.5 * f[2]) - tcx, (f[1] + 0.5 * f[3]) - tcy)),
        )
        face_det_score = float(best_face[-1])

        f_crop = best_face.copy()
        if scale != 1.0:
            f_crop[:14] = f_crop[:14] / scale
        feat = self._extract_embedding(cv2, crop, f_crop)
        if feat is None:
            return None

        scores = {}
        for k, embs in self._gallery.items():
            sims = embs @ feat
            k_top = min(5, len(sims))
            top5 = float(np.mean(np.partition(sims, -k_top)[-k_top:]))
            cent = float(self._centroids[k] @ feat) if k in self._centroids else top5
            scores[k] = 0.55 * top5 + 0.45 * cent

        neg_sim = scores.pop("yabanci", -1.0)
        if not scores:
            return None
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        best_lbl, best_sim = ranked[0]
        second_sim = ranked[1][1] if len(ranked) > 1 else 0.0

        if neg_sim >= best_sim or best_sim < self.verify_threshold or (best_sim - second_sim) < 0.03:
            return ("YABANCI", float(best_sim), face_det_score)
        return (best_lbl, float(best_sim), face_det_score)

    def _run_jobs(self, jobs, job_now):
        results = []
        for tid, crop, rel_center, rel_hbox in jobs:
            res = self._recognize_crop(crop, rel_center, rel_head_box=rel_hbox)
            results.append((tid, res))

        with self._lock:
            for tid, res in results:
                rec = self._id_map.get(tid)
                if rec is None:
                    rec = {"label": "YABANCI", "conf": 0.0, "locked": False,
                           "face_confirmed": False, "last_check": job_now,
                           "last_seen": job_now, "bad_streak": 0,
                           "last_stranger_face_t": 0.0}
                    self._id_map[tid] = rec
                rec["last_check"] = job_now
                if res is None:
                    # Yüz görünmüyorsa (arkası dönük / ters ışık) mevcut kilidi koru
                    continue
                lbl, sim, det_score = res
                if lbl != "YABANCI":
                    # Yüksek skorda (>=0.52) anında kilitle; sınır bölgede (0.40..0.52) 2 ardışık onay iste
                    if sim < 0.52 and (not rec["locked"]):
                        if rec.get("cand_lbl") == lbl:
                            rec["cand_streak"] = rec.get("cand_streak", 0) + 1
                        else:
                            rec["cand_lbl"] = lbl
                            rec["cand_streak"] = 1
                        if rec["cand_streak"] < 2:
                            continue
                    # Aynı anda başka bir eski Track ID'de aynı kimlik kalmasın (1-e-1 benzersizlik)
                    for other_tid, other_rec in self._id_map.items():
                        if other_tid != tid and other_rec["label"] == lbl:
                            other_rec["label"] = "YABANCI"
                            other_rec["conf"] = 0.0
                            other_rec["locked"] = False
                            other_rec["face_confirmed"] = False
                            other_rec["bad_streak"] = 0
                    rec["label"] = lbl
                    rec["conf"] = sim
                    rec["locked"] = True
                    rec["face_confirmed"] = True
                    rec["cand_streak"] = 0
                    rec["bad_streak"] = 0
                else:
                    rec["cand_streak"] = 0
                    if det_score >= 0.65:
                        rec["last_stranger_face_t"] = job_now
                    if rec["locked"]:
                        # Kıyafet devriyle (yüzsüz) atanmışsa 2 net yabancı yüzle hemen aç; yüzle onaylı ADMIN'de 4 cephe yüzü şart
                        is_fc = rec.get("face_confirmed", True)
                        need_det = 0.82 if is_fc else 0.72
                        need_sim = 0.16 if is_fc else 0.24
                        need_cnt = 4 if is_fc else 2
                        if det_score >= need_det and sim < need_sim:
                            rec["bad_streak"] = rec.get("bad_streak", 0) + 1
                            if rec["bad_streak"] >= need_cnt:
                                rec["label"] = "YABANCI"
                                rec["conf"] = 0.0
                                rec["locked"] = False
                                rec["face_confirmed"] = False
                                rec["bad_streak"] = 0
                        else:
                            rec["bad_streak"] = 0

    def _worker_loop(self):
        while not self._stop:
            if not self._job_event.wait(timeout=0.5):
                continue
            with self._lock:
                payload = self._pending_jobs
                self._pending_jobs = None
                self._job_event.clear()
            if payload is None:
                continue
            try:
                self._busy = True
                jobs, job_now = payload
                self._run_jobs(jobs, job_now)
            except Exception as e:
                print(f"[kimlik] arka plan hatasi: {e}")
            finally:
                self._busy = False

    def _make_head_crop(self, frame, d):
        """Daraltılmış kafa kırpıntısı + hedef kişinin kendi baş kutusu sınırlarını döndürür."""
        fh, fw = frame.shape[:2]
        if d.head_box is not None:
            hx1, hy1, hx2, hy2 = d.head_box
            hw = max(24.0, hx2 - hx1)
            hh = max(24.0, hy2 - hy1)
            pad_x = max(16.0, 0.32 * hw)
            pad_y = max(20.0, 0.42 * hh)
            cx1 = max(0, int(hx1 - pad_x))
            cy1 = max(0, int(hy1 - pad_y))
            cx2 = min(fw, int(hx2 + pad_x))
            cy2 = min(fh, int(hy2 + pad_y))
            hcx, hcy = d.head_center if d.head_center is not None else (0.5 * (hx1 + hx2), 0.5 * (hy1 + hy2))
            rel_hbox = (hx1 - cx1, hy1 - cy1, hx2 - cx1, hy2 - cy1)
        else:
            bw, bh = max(20.0, d.x2 - d.x1), max(40.0, d.y2 - d.y1)
            cx1 = max(0, int(d.x1 + 0.10 * bw))
            cy1 = max(0, int(d.y1 - 8))
            cx2 = min(fw, int(d.x2 - 0.10 * bw))
            cy2 = min(fh, int(d.y1 + 0.36 * bh))
            hcx, hcy = 0.5 * (d.x1 + d.x2), d.y1 + 0.15 * bh
            rel_hbox = (0.0, 0.0, float(cx2 - cx1), float(cy2 - cy1))
        if cx2 <= cx1 + 20 or cy2 <= cy1 + 20:
            return None, None, None
        return frame[cy1:cy2, cx1:cx2].copy(), (hcx - cx1, hcy - cy1), rel_hbox

    def update(self, frame, dets, now, friendly_classes=None, sync=False, priority_tid=None):
        """Her BoT-SORT ID'sine kilitli kimlik uygular; arka dönük ID kopmasında oturum içi gövde imzasıyla ADMIN devreder."""
        friendly_set = {str(c).strip().lower() for c in (friendly_classes or [])}
        for d in dets:
            d.identity = "YABANCI"
            d.identity_conf = 0.0
            d.is_friendly = False
            d.last_stranger_face_t = 0.0

        if not self.enabled or not dets:
            with self._lock:
                stale = [tid for tid, r in self._id_map.items() if (now - r["last_seen"]) > 15.0]
                for tid in stale:
                    del self._id_map[tid]
            return

        fh, fw = frame.shape[:2]
        jobs = []
        with self._lock:
            stale = [tid for tid, r in self._id_map.items() if (now - r["last_seen"]) > 15.0]
            for tid in stale:
                del self._id_map[tid]

            # 1) Şu an ekranda hangi ADMIN etiketleri zaten aktif?
            active_admins = set()
            for d in dets:
                tid = d.track_id
                if tid is not None and tid in self._id_map:
                    lbl = self._id_map[tid]["label"].strip().lower()
                    if lbl in friendly_set:
                        active_admins.add(lbl)

            for d in dets:
                tid = d.track_id
                if tid is None:
                    continue
                rec = self._id_map.get(tid)
                if rec is None:
                    rec = {"label": "YABANCI", "conf": 0.0, "locked": False,
                           "face_confirmed": False, "last_check": 0.0,
                           "last_seen": now, "bad_streak": 0,
                           "last_stranger_face_t": 0.0}
                    self._id_map[tid] = rec
                else:
                    rec["last_seen"] = now

                # 2) Yüzle onaylanmış ADMIN için oturum içi geçici gövde imzasını güncelle
                cur_lbl = rec["label"].strip().lower()
                if rec["locked"] and rec.get("face_confirmed", False) and cur_lbl in friendly_set:
                    if (now - self._admin_appear.get(cur_lbl, {}).get("hist_t", 0.0)) >= 0.5:
                        sig = self._extract_torso_sig(frame, d)
                        if sig is not None:
                            ap = self._admin_appear.get(cur_lbl)
                            if ap is None:
                                self._admin_appear[cur_lbl] = {
                                    "hist": sig, "center": d.center, "last_t": now, "hist_t": now,
                                }
                            else:
                                blended = 0.80 * ap["hist"] + 0.20 * sig
                                bn = float(np.linalg.norm(blended))
                                if bn > 1e-6:
                                    ap["hist"] = blended / bn
                                ap["center"] = d.center
                                ap["last_t"] = now
                                ap["hist_t"] = now
                    elif cur_lbl in self._admin_appear:
                        self._admin_appear[cur_lbl]["center"] = d.center
                        self._admin_appear[cur_lbl]["last_t"] = now

                # 3) Arkası dönükken veya yeni ID kopmasında oturum içi gövde imzasıyla ADMIN devri
                if (not rec["locked"]) and (d.facing_away or rec["last_stranger_face_t"] <= 0.0) and self._admin_appear:
                    sig = self._extract_torso_sig(frame, d)
                    if sig is not None:
                        cands = []
                        for a_lbl, ap in self._admin_appear.items():
                            if a_lbl not in friendly_set or a_lbl in active_admins:
                                continue
                            if (now - ap["last_t"]) > 12.0:
                                continue
                            dist = float(np.hypot(d.center[0] - ap["center"][0], d.center[1] - ap["center"][1]))
                            if (not d.facing_away) and dist > 0.28 * fw:
                                continue
                            sim_h = float(np.dot(sig, ap["hist"]))
                            cands.append((sim_h, a_lbl))
                        if cands:
                            cands.sort(reverse=True)
                            best_h, best_a = cands[0]
                            second_h = cands[1][0] if len(cands) > 1 else 0.0
                            if best_h >= 0.92 and (best_h - second_h) >= 0.10:
                                rec["label"] = best_a
                                rec["conf"] = 0.0
                                rec["locked"] = True
                                rec["face_confirmed"] = False
                                rec["bad_streak"] = 0
                                active_admins.add(best_a)
                                self._admin_appear[best_a]["center"] = d.center
                                self._admin_appear[best_a]["last_t"] = now

                # 4) Yüz kontrolü zamanlaması (arkası dönük kilitli ADMIN'de gereksiz yüz araması yapma)
                if rec["locked"] and d.facing_away:
                    continue
                if rec["locked"] and rec.get("face_confirmed", True):
                    interval = 2.0
                elif priority_tid is not None and tid == priority_tid:
                    interval = min(0.15, self.recheck_interval_s)
                else:
                    interval = self.recheck_interval_s
                if (now - rec["last_check"]) >= interval:
                    crop, rel_c, rel_hb = self._make_head_crop(frame, d)
                    if crop is not None:
                        jobs.append((tid, crop, rel_c, rel_hb))
                        rec["last_check"] = now

        if jobs:
            if sync:
                self._run_jobs(jobs, now)
            elif not self._busy:
                with self._lock:
                    self._pending_jobs = (jobs, now)
                    self._job_event.set()

        with self._lock:
            for d in dets:
                tid = d.track_id
                if tid is not None and tid in self._id_map:
                    rec = self._id_map[tid]
                    d.identity = rec["label"]
                    d.identity_conf = rec["conf"]
                    d.last_stranger_face_t = rec.get("last_stranger_face_t", 0.0)
                d.is_friendly = d.identity.strip().lower() in friendly_set


class ThreatAnalyzer:
    """YOLO11-Pose 17 eklemi üzerinden kamera dönüşünden bağımsız davranışsal tehdit puanlayıcı (0-100).

    4 bileşen:
      1) Yakınlık (0-15): temel mesafe bağlamı (tek başına asla lazeri tetiklemez)
      2) Hızlı yaklaşma (0-30): yumuşatılmış omuz/gövde ölçeğinin kararlı büyüme hızı
      3) Ani kol/bilek savurma (0-28): omuz merkezine göre bağıl bilek hızı (taret dönüşünden bağımsız)
      4) Tehdit duruşu (0-27): kol/bilek omuz-kafa üstünde veya dirsekler kalkık nişan duruşu
    """

    def __init__(self, enabled=True, laser_threshold=50.0, laser_release=35.0,
                 decay_per_sec=20.0, kpt_conf=0.40):
        self.enabled = bool(enabled)
        self.laser_threshold = float(laser_threshold)
        self.laser_release = min(float(laser_release), self.laser_threshold - 2.0)
        self.decay_per_sec = max(2.0, float(decay_per_sec))
        self.kpt_conf = float(kpt_conf)
        # tid -> state dict
        self._tracks = {}

    def reset(self):
        self._tracks.clear()

    @staticmethod
    def _clamp(val, lo, hi):
        return lo if val < lo else (hi if val > hi else val)

    def _body_frame(self, d):
        """Kişinin omuz orta noktasını (sh_cx, sh_cy), omuz genişliğini ve kararlı ölçeği döndürür."""
        kpts = d.keypoints
        if kpts is None or len(kpts) < 13:
            return None
        c_min = self.kpt_conf
        sl_ok = kpts[5, 0] > 0 and kpts[5, 1] > 0 and kpts[5, 2] >= c_min
        sr_ok = kpts[6, 0] > 0 and kpts[6, 1] > 0 and kpts[6, 2] >= c_min
        if not (sl_ok or sr_ok):
            return None

        if sl_ok and sr_ok:
            sh_cx = 0.5 * (float(kpts[5, 0]) + float(kpts[6, 0]))
            sh_cy = 0.5 * (float(kpts[5, 1]) + float(kpts[6, 1]))
            sh_w = float(np.hypot(kpts[5, 0] - kpts[6, 0], kpts[5, 1] - kpts[6, 1]))
            has_both_sh = True
        else:
            idx = 5 if sl_ok else 6
            sh_cx, sh_cy = float(kpts[idx, 0]), float(kpts[idx, 1])
            sh_w = max(25.0, 0.55 * (d.x2 - d.x1))
            has_both_sh = False

        # Omuz genişliği masa/yatak arkasında bile kaybolmadığı için kalçaya göre çok daha kararlıdır
        norm_scale = max(1.45 * sh_w, 0.30 * max(d.body_scale, d.y2 - d.y1), 45.0)
        return sh_cx, sh_cy, max(sh_w, 25.0), norm_scale, has_both_sh

    def _posture_score(self, kpts, sh_cx, sh_cy, sh_w, norm_scale):
        """Tehdit duruşu (0-27): kol/bilek yukarı kaldırma veya dirsekler kalkık nişan duruşu."""
        c_min = self.kpt_conf
        best = 0.0
        reason = None

        nose_ok = kpts[0, 0] > 0 and kpts[0, 1] > 0 and kpts[0, 2] >= c_min
        nose_y = float(kpts[0, 1]) if nose_ok else (sh_cy - 0.35 * norm_scale)

        wrists = {}
        elbows = {}
        for side, (e_idx, w_idx) in (("L", (7, 9)), ("R", (8, 10))):
            if kpts[e_idx, 0] > 0 and kpts[e_idx, 1] > 0 and kpts[e_idx, 2] >= c_min:
                elbows[side] = (float(kpts[e_idx, 0]), float(kpts[e_idx, 1]))
            if kpts[w_idx, 0] > 0 and kpts[w_idx, 1] > 0 and kpts[w_idx, 2] >= c_min:
                wrists[side] = (float(kpts[w_idx, 0]), float(kpts[w_idx, 1]))

        # 1) Kol / bilek omuz veya kafa hizasının üstünde (saldırı kaldırma)
        raised_sides = 0
        above_head_sides = 0
        for side, (wx, wy) in wrists.items():
            above_sh = (sh_cy - wy) / norm_scale
            if above_sh > 0.08:
                el_ok = True
                if side in elbows:
                    el_below = (elbows[side][1] - sh_cy) / norm_scale
                    el_ok = el_below < 0.32
                if el_ok:
                    raised_sides += 1
                    pts = 16.0 + 12.0 * self._clamp((above_sh - 0.08) / 0.35, 0.0, 1.0)
                    if wy <= nose_y:
                        above_head_sides += 1
                        pts = max(pts, 27.0)
                    if pts > best:
                        best = pts
                        reason = "KOL YUKARI"

        if raised_sides >= 2:
            best = max(best, 34.0)
            reason = "KOL YUKARI"

        # 2) İki elle omuz/çene hizasında nişan duruşu (telefon/bardak tutmayı elemek için yüksek dirsek + bilek şartı)
        if "L" in wrists and "R" in wrists and "L" in elbows and "R" in elbows:
            lx, ly = wrists["L"]
            rx, ry = wrists["R"]
            w_dist = float(np.hypot(lx - rx, ly - ry))
            mid_y = 0.5 * (ly + ry)
            rel_y = (mid_y - sh_cy) / norm_scale
            el_l_rel = (elbows["L"][1] - sh_cy) / norm_scale
            el_r_rel = (elbows["R"][1] - sh_cy) / norm_scale
            wrists_up = (ly <= elbows["L"][1] + 0.04 * norm_scale) and (ry <= elbows["R"][1] + 0.04 * norm_scale)
            if (-0.18 <= rel_y <= 0.16) and (w_dist < 0.58 * sh_w) and el_l_rel < 0.26 and el_r_rel < 0.26 and wrists_up:
                pts = 24.0
                if pts > best:
                    best = pts
                    reason = "NISAN"

        # 3) Tek kol omuz hizasında gergin ileri/yana uzatma (silah/nesne doğrultma)
        for side, (wx, wy) in wrists.items():
            if side not in elbows:
                continue
            ex, ey = elbows[side]
            sh_idx = 5 if side == "L" else 6
            if kpts[sh_idx, 2] < c_min:
                continue
            sx, sy = float(kpts[sh_idx, 0]), float(kpts[sh_idx, 1])
            rel_wy = abs(wy - sy) / norm_scale
            rel_ey = abs(ey - sy) / norm_scale
            reach = float(np.hypot(wx - sx, wy - sy)) / norm_scale
            if rel_wy < 0.20 and rel_ey < 0.24 and reach > 0.72:
                pts = 20.0
                if pts > best:
                    best = pts
                    reason = "KOL UZATMA"

        return self._clamp(best, 0.0, 36.0), reason, (raised_sides >= 2 or above_head_sides >= 1)

    def update(self, dets, now, frame_h, frame_w=None):
        """Tüm algılamalar için 0-100 tehdit puanı, seviye ve lazer yetkisi hesaplar."""
        if not self.enabled:
            for d in dets:
                d.threat_score = 0.0
                d.threat_level = "NORMAL"
                d.threat_reasons = ()
                d.threat_armed = True
            return

        stale = [tid for tid, st in self._tracks.items() if (now - st["last_seen"]) > 10.0]
        for tid in stale:
            del self._tracks[tid]

        fh = max(1.0, float(frame_h))
        fw = float(frame_w) if frame_w else None
        for idx, d in enumerate(dets):
            tid = d.track_id if d.track_id is not None else -(idx + 1)
            st = self._tracks.get(tid)
            if st is None:
                st = {
                    "first_seen": now,
                    "last_seen": now,
                    "score": 0.0,
                    "armed": False,
                    "norm_ema": None,
                    "appr_hist": [],       # [(t, smooth_approach_scale)]
                    "wrists": {},          # side -> (t, rx, ry)
                    "fast_streak": 0,
                    "raise_dur": 0.0,
                    "motion_ema": 0.0,
                    "reasons": (),
                }
                self._tracks[tid] = st

            dt = max(1e-3, now - st["last_seen"])
            st["last_seen"] = now

            # Arkası dönük kişide sol/sağ eklem takası sahte tehdit oluşturmasın (maks. 20, lazer KAPALI)
            if d.facing_away:
                scale = float(d.body_scale) if d.body_scale > 0 else float(d.y2 - d.y1)
                prox_cap = min(15.0, 15.0 * self._clamp(((scale / fh) - 0.18) / 0.65, 0.0, 1.0))
                st["score"] = min(20.0, max(prox_cap, st["score"] - self.decay_per_sec * 1.5 * dt))
                st["armed"] = False
                st["motion_ema"] = 0.0
                st["fast_streak"] = 0
                st["raise_dur"] = 0.0
                st["wrists"].clear()
                st["reasons"] = ("ARKA DONUK",)
                d.threat_score = st["score"]
                d.threat_level = "NORMAL"
                d.threat_reasons = st["reasons"]
                d.threat_armed = False
                continue

            bf = self._body_frame(d)

            # 1) Yakınlık puanı (0-15): sadece bağlam puanı, sakin oturan kişide tek başına asla 40'a yaklaşmaz
            scale = float(d.body_scale) if d.body_scale > 0 else float(d.y2 - d.y1)
            rel_scale = scale / fh
            prox_pts = 15.0 * self._clamp((rel_scale - 0.18) / 0.65, 0.0, 1.0)

            # Kararlı ölçek EMA (kalça/masa kapanmasından kaynaklanan sahte sıçramaları engeller)
            raw_norm = bf[3] if bf is not None else max(0.32 * scale, 45.0)
            if st["norm_ema"] is None:
                st["norm_ema"] = raw_norm
            else:
                st["norm_ema"] = 0.78 * st["norm_ema"] + 0.22 * raw_norm
            stable_norm = st["norm_ema"]

            # 2) Hızlı yaklaşma (0-30): yalnızca iki omuz görünürken ve kadraj kenarından kesilmemişken ölçülür
            approach_pts = 0.0
            clipped_edge = (fw is not None) and (d.x1 < 12.0 or d.x2 > fw - 12.0)
            if bf is not None and bf[4] and not clipped_edge:
                appr_val = 0.70 * bf[2] + 0.30 * (0.28 * scale)
                hist = st["appr_hist"]
                if hist:
                    appr_val = 0.65 * hist[-1][1] + 0.35 * appr_val
                hist.append((now, appr_val))
                while len(hist) > 2 and (now - hist[0][0]) > 0.75:
                    hist.pop(0)
                if len(hist) >= 5:
                    t0, s0 = hist[0]
                    span = now - t0
                    if span >= 0.30 and s0 > 20.0:
                        growth_rate = ((appr_val - s0) / s0) / span
                        # Saniyede %28 üzeri kararlı büyüme gerçek yaklaşmadır (otururken eğilme elenir)
                        if growth_rate > 0.28 and appr_val > hist[-3][1]:
                            approach_pts = 30.0 * self._clamp((growth_rate - 0.28) / 0.55, 0.0, 1.0)

            # 3) Ani kol/bilek savurma (0-28) & 4) Tehdit duruşu (0-27)
            motion_pts = 0.0
            posture_pts = 0.0
            posture_reason = None

            if bf is not None:
                sh_cx, sh_cy, sh_w, _, _ = bf
                kpts = d.keypoints

                # Bağıl bilek hızı (taret dönüşü tamamen iptal; stable_norm ile kalça titremesi iptal)
                peak_vel = 0.0
                for side, w_idx in (("L", 9), ("R", 10)):
                    if kpts[w_idx, 0] > 0 and kpts[w_idx, 1] > 0 and kpts[w_idx, 2] >= max(0.45, self.kpt_conf):
                        rx = (float(kpts[w_idx, 0]) - sh_cx) / stable_norm
                        ry = (float(kpts[w_idx, 1]) - sh_cy) / stable_norm
                        prev_w = st["wrists"].get(side)
                        if prev_w is not None:
                            w_dt = now - prev_w[0]
                            if 0.02 <= w_dt <= 0.40:
                                v = float(np.hypot(rx - prev_w[1], ry - prev_w[2])) / w_dt
                                if v <= 10.0 and v > peak_vel:
                                    peak_vel = v
                        st["wrists"][side] = (now, rx, ry)

                # Günlük el/telefon/kettle hareketlerini (<1.65 gövde/sn) ve tek kare sıçramasını ele
                if peak_vel > 1.65:
                    st["fast_streak"] = min(10, st["fast_streak"] + 1)
                else:
                    st["fast_streak"] = max(0, st["fast_streak"] - 1)

                raw_m = (
                    28.0 * self._clamp((peak_vel - 1.65) / 2.60, 0.0, 1.0)
                    if st["fast_streak"] >= 2 else 0.0
                )
                if raw_m >= st["motion_ema"]:
                    st["motion_ema"] = 0.55 * raw_m + 0.45 * st["motion_ema"]
                else:
                    st["motion_ema"] = max(raw_m, st["motion_ema"] - 24.0 * dt)
                motion_pts = st["motion_ema"]

                posture_pts, posture_reason, high_raise = self._posture_score(kpts, sh_cx, sh_cy, sh_w, stable_norm)
                # İki el yukarıda veya tek el kafa üstünde kararlı (>=0.35sn) tutuluyorsa uzaktan bile 50+ yakalasın
                if high_raise:
                    st["raise_dur"] = min(2.0, st.get("raise_dur", 0.0) + dt)
                    if st["raise_dur"] >= 0.35:
                        bonus = 14.0 * self._clamp((st["raise_dur"] - 0.35) / 0.35, 0.0, 1.0)
                        posture_pts = min(48.0, posture_pts + bonus)
                else:
                    st["raise_dur"] = max(0.0, st.get("raise_dur", 0.0) - 2.0 * dt)

            # Toplam anlık ham puan (0-100)
            raw_total = self._clamp(prox_pts + approach_pts + motion_pts + posture_pts, 0.0, 100.0)

            # Hızlı tepki (yükseliş) + yumuşak sönümleme (düşüş)
            prev_sc = st["score"]
            if raw_total >= prev_sc:
                new_sc = prev_sc + 0.45 * (raw_total - prev_sc)
            else:
                new_sc = max(raw_total, prev_sc - self.decay_per_sec * dt)
            st["score"] = self._clamp(new_sc, 0.0, 100.0)

            # Yeni ID için 0.8 sn kimlik doğrulama bekleme süresi (ArcFace bitmeden anlık sahte lazeri engeller)
            age_s = now - st.get("first_seen", now)
            if age_s < 0.80:
                st["armed"] = False
            elif st["armed"]:
                if st["score"] <= self.laser_release:
                    st["armed"] = False
            else:
                if st["score"] >= self.laser_threshold:
                    st["armed"] = True

            reasons = []
            if posture_reason and posture_pts >= 12.0:
                reasons.append(posture_reason)
            if motion_pts >= 10.0:
                reasons.append("ANI KOL")
            if approach_pts >= 10.0:
                reasons.append("YAKLASMA")
            if prox_pts >= 13.0 and not reasons:
                reasons.append("YAKIN")
            if reasons:
                st["reasons"] = tuple(reasons)
            elif st["score"] < 25.0:
                st["reasons"] = ()

            sc = st["score"]
            if sc >= 65.0:
                lvl = "YUKSEK"
            elif sc >= self.laser_threshold:
                lvl = "TEHDIT"
            elif sc >= 25.0:
                lvl = "DIKKAT"
            else:
                lvl = "NORMAL"

            d.threat_score = sc
            d.threat_level = lvl
            d.threat_reasons = st["reasons"]
            d.threat_armed = st["armed"]


class ActiveFaceGlance:
    """Otonom Aktif Bakış (Active Perception) karar mekanizması.

    Yakın mesafede gövdeye odaklanılırken yüz kadrajın üstünden kesilmişse veya kimlik
    henüz doğrulanamadıysa, lazeri kapalı tutarak kamerayı doğrudan yüze kaldırıp sabitler;
    DOST onaylandığında anında, yabancı ise ancak yüz kadraja tam oturup net doğrulandıktan
    sonra gövde takibine döner.
    """

    def __init__(self, enabled=True, initial_delay_s=0.8, max_duration_s=2.8,
                 cooldown_s=7.0, min_rel_scale=0.36, top_margin_frac=0.16):
        self.enabled = bool(enabled)
        self.initial_delay_s = max(0.2, float(initial_delay_s))
        self.max_duration_s = max(1.0, float(max_duration_s))
        self.cooldown_s = max(1.5, float(cooldown_s))
        self.min_rel_scale = float(min_rel_scale)
        self.top_margin_frac = float(top_margin_frac)

        self._history = {}       # tid -> {"first_seen": t, "last_end": t|None, "last_seen": t}
        self.active = False
        self.glancing_tid = None
        self.glance_start = 0.0
        self._settled_t = None
        self._stranger_checks = 0
        self._last_counted_face_t = 0.0
        self.just_changed = False
        self.last_event = ""

    def reset(self):
        self._history.clear()
        self.active = False
        self.glancing_tid = None
        self.glance_start = 0.0
        self._settled_t = None
        self._stranger_checks = 0
        self._last_counted_face_t = 0.0
        self.just_changed = False
        self.last_event = ""

    def _compute_glance_aim(self, d, frame_w, frame_h):
        """Yüz görünüyorsa yüz merkezini, üstten kesikse baş yönünde sanal yukarı noktayı döndürür."""
        if d.head_center is not None:
            hx, hy = float(d.head_center[0]), float(d.head_center[1])
            # Kafa hala üst şeritte sıkışmışsa biraz daha yukarı çekip kameranın tam ortasına oturt
            if hy < 0.18 * frame_h:
                hy = max(-0.10 * frame_h, hy - 0.09 * frame_h)
            return (hx, hy)

        # Kafa tamamen üst kenarın dışında: omuz yatay ekseni boyunca doğrudan yukarı bak
        gx = 0.5 * (float(d.x1) + float(d.x2))
        if d.keypoints is not None and len(d.keypoints) >= 7:
            sl_ok = d.keypoints[5, 0] > 0 and d.keypoints[5, 2] >= 0.35
            sr_ok = d.keypoints[6, 0] > 0 and d.keypoints[6, 2] >= 0.35
            if sl_ok and sr_ok:
                gx = 0.5 * (float(d.keypoints[5, 0]) + float(d.keypoints[6, 0]))
            elif sl_ok or sr_ok:
                gx = float(d.keypoints[5, 0] if sl_ok else d.keypoints[6, 0])
        gx = max(0.0, min(float(frame_w), gx))
        gy = max(-0.26 * frame_h, float(d.y1) - 0.20 * frame_h)
        return (gx, gy)

    def _end_glance(self, tid, now, msg):
        if tid is not None and tid in self._history:
            self._history[tid]["last_end"] = now
        self.active = False
        self.glancing_tid = None
        self.glance_start = 0.0
        self._settled_t = None
        self._stranger_checks = 0
        self._last_counted_face_t = 0.0
        self.just_changed = True
        self.last_event = msg

    def update(self, target, now, frame_w, frame_h, target_part="chest",
               identity_active=True, aim_err_deg=None):
        """(is_glancing, glance_aim_xy) döndürür."""
        self.just_changed = False
        self.last_event = ""

        stale = [k for k, v in self._history.items() if (now - v["last_seen"]) > 20.0]
        for k in stale:
            del self._history[k]

        if (not self.enabled) or (not identity_active) or target_part != "chest" or target is None or target.facing_away:
            if self.active:
                self._end_glance(self.glancing_tid, now, "")
            return False, None

        tid = target.track_id if target.track_id is not None else -1
        rec = self._history.get(tid)
        if rec is None:
            rec = {"first_seen": now, "last_end": None, "last_seen": now}
            self._history[tid] = rec
        else:
            rec["last_seen"] = now

        if self.active and self.glancing_tid != tid:
            self._end_glance(self.glancing_tid, now, "")

        # Hedef DOST olarak onaylandıysa bakışı anında bitirip gövdeye dön
        if target.is_friendly:
            if self.active:
                self._end_glance(
                    tid, now,
                    f"Kimlik onaylandi ({(target.identity or 'DOST').upper()}) -> Govde takibine donuluyor",
                )
            return False, None

        fh = max(1.0, float(frame_h))

        # Aktif bakış durumundaysa: kamera yüze TAM OTURANA kadar erken iptal etme!
        if self.active:
            elapsed = now - self.glance_start
            head_in_frame = (
                target.head_center is not None
                and (0.16 * fh <= float(target.head_center[1]) <= 0.82 * fh)
            )
            err_ok = True
            if aim_err_deg is not None:
                err_ok = (abs(float(aim_err_deg[0])) <= 7.0) and (abs(float(aim_err_deg[1])) <= 7.0)

            # Yüz kadrajın içine oturup kamera sabitlendiğinde kararlı okuma zamanını başlat
            if head_in_frame and err_ok:
                if self._settled_t is None:
                    self._settled_t = now
                if (
                    target.last_stranger_face_t > self._last_counted_face_t
                    and target.last_stranger_face_t >= self._settled_t
                ):
                    self._last_counted_face_t = target.last_stranger_face_t
                    self._stranger_checks += 1
                # Kamera yüze tam sabitlendikten sonra en az 2 net yabancı yüz okuması + 0.55 sn bekle
                if self._stranger_checks >= 2 and (now - self._settled_t) >= 0.55:
                    self._end_glance(tid, now, "Yuz kontrol edildi (YABANCI) -> Govde takibine donuluyor")
                    return False, None
                # Sabitlendikten sonra 1.3 sn geçtiyse yeterli
                if (now - self._settled_t) >= 1.30:
                    self._end_glance(tid, now, "Yuz kontrolu tamamlandi -> Govde takibine donuluyor")
                    return False, None

            if elapsed >= self.max_duration_s:
                self._end_glance(tid, now, "Yuz kontrolu tamamlandi -> Govde takibine donuluyor")
                return False, None
            return True, self._compute_glance_aim(target, frame_w, frame_h)

        # Henüz bakışta değiliz: yüz kontrolüne ihtiyaç var mı?
        scale = float(target.body_scale) if target.body_scale > 0 else float(target.y2 - target.y1)
        rel_scale = scale / fh

        head_clipped = (
            target.head_box is None
            or target.head_center is None
            or float(target.head_center[1]) < self.top_margin_frac * fh
            or (float(target.y1) < 16.0 and float(target.head_center[1]) < 0.24 * fh)
        )
        close_unverified = (rel_scale >= self.min_rel_scale) and (target.last_stranger_face_t <= 0.0)
        needs_check = head_clipped or close_unverified

        if not needs_check:
            return False, None

        if target.last_stranger_face_t > 0.0 and (now - target.last_stranger_face_t) < self.cooldown_s:
            return False, None

        if rec["last_end"] is None:
            ready = (now - rec["first_seen"]) >= self.initial_delay_s
        else:
            ready = (now - rec["last_end"]) >= self.cooldown_s

        if not ready:
            return False, None

        # Otonom Yüz Kontrolü (Aktif Bakış) BAŞLAT!
        self.active = True
        self.glancing_tid = tid
        self.glance_start = now
        self._settled_t = None
        self._stranger_checks = 0
        self._last_counted_face_t = target.last_stranger_face_t
        self.just_changed = True
        self.last_event = "Otonom Yuz Kontrolu: Kamera yuze odaklanip kimlik dogruluyor..."
        return True, self._compute_glance_aim(target, frame_w, frame_h)
