"""Takip kontrolü.

Ana fikir: kameranın kendisi döndüğü için hedefin piksel konumu GÖRECELİDİR.
Bu yüzden her karede hedefin MUTLAK yönünü (servo açısı cinsinden) hesaplıyoruz:

    hedef_açı = (kare çekildiği andaki servo açısı) + (pikselden hesaplanan açı farkı)

Mutlak açı, kamera hareketinden etkilenmez. Böylece eski projedeki geri besleme
salınımı oluşmaz. Bu mutlak açı alfa-beta filtresiyle yumuşatılır (hız tahmini de
yapar) ve gecikmeyi telafi etmek için biraz ileriye kestirilir.
"""

import math


class CameraGeometry:
    """Piksel ofsetini açıya çevirir (iğne deliği kamera modeli)."""

    def __init__(self, width, height, hfov_deg):
        self.width = width
        self.height = height
        self.hfov = hfov_deg
        self.fx = (width / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
        self.fy = self.fx                                   # kare piksel varsayımı
        self.vfov = math.degrees(2.0 * math.atan((height / 2.0) / self.fy))

    def pixel_to_angle(self, px, py, offset_x=0.0, offset_y=0.0):
        """(sağa +, yukarı +) derece cinsinden açı farkı döndürür."""
        aim_cx = self.width / 2.0 + offset_x
        aim_cy = self.height / 2.0 + offset_y
        dx = px - aim_cx
        dy = py - aim_cy
        ax = math.degrees(math.atan2(dx, self.fx))
        ay = -math.degrees(math.atan2(dy, self.fy))
        return ax, ay

    def angle_to_pixels(self, deg):
        """Merkez yakınında 'deg' derecenin kaç piksel ettiği (çizim için)."""
        return self.fx * math.tan(math.radians(deg))


class LaserOffsetCalculator:
    """Mesafe değişimine (YOLO kutu boyutu) göre lazer paralaks ofsetini dinamik hesaplar."""

    def __init__(self, cfg=None):
        cfg = cfg or {}
        self.enabled = bool(cfg.get("enabled", True))
        self.dynamic = bool(cfg.get("dynamic", True))
        self.ref_h = float(cfg.get("ref_bbox_height", 480.0))
        self.ref_x = float(cfg.get("offset_x_ref", 8.0))
        self.ref_y = float(cfg.get("offset_y_ref", -77.0))
        self.min_y = float(cfg.get("min_offset_y", -150.0))
        self.max_y = float(cfg.get("max_offset_y", -20.0))
        self.alpha = float(cfg.get("smooth_alpha", 0.15))

        self.curr_x = self.ref_x
        self.curr_y = self.ref_y

    def update(self, bbox_h):
        if not self.enabled:
            return 0.0, 0.0
        if not self.dynamic or bbox_h <= 10.0 or self.ref_h <= 0.0:
            return self.curr_x, self.curr_y

        scale = bbox_h / self.ref_h
        scale = max(0.2, min(2.5, scale))

        target_x = self.ref_x * scale
        target_y = self.ref_y * scale
        target_y = max(self.min_y, min(self.max_y, target_y))

        # Yumuşatma filtresi (EMA)
        self.curr_x = (1.0 - self.alpha) * self.curr_x + self.alpha * target_x
        self.curr_y = (1.0 - self.alpha) * self.curr_y + self.alpha * target_y
        return self.curr_x, self.curr_y

    def current(self):
        if not self.enabled:
            return 0.0, 0.0
        return self.curr_x, self.curr_y

    def adjust(self, dx=0.0, dy=0.0):
        """Kullanıcının klavyeden ince ayar yapabilmesi için."""
        self.ref_x += dx
        self.ref_y += dy
        self.curr_x += dx
        self.curr_y += dy


class AlphaBetaFilter:
    """Konum + hız tahmini yapan hafif filtre (hız sönümlemeli, salınımsız)."""

    def __init__(self, alpha=0.38, beta=0.02, max_vel=180.0, vel_damp=0.88):
        self.alpha = alpha
        self.beta = beta
        self.max_vel = max_vel
        self.vel_damp = vel_damp
        self.reset()

    def reset(self):
        self.x = None
        self.v = 0.0
        self.t = None

    @property
    def initialized(self):
        return self.x is not None

    def update(self, z, t):
        if self.x is None:
            self.x, self.v, self.t = z, 0.0, t
            return self.x
        dt = max(1e-3, min(0.5, t - self.t))
        xp = self.x + self.v * dt
        r = z - xp
        self.x = xp + self.alpha * r
        # Hız sönümlemesi: hedef durduğunda sanal hız birikmesini ve aşım salınımını önler
        self.v = self.v * self.vel_damp + (self.beta / dt) * r
        self.v = max(-self.max_vel, min(self.max_vel, self.v))
        self.t = t
        return self.x

    def predict(self, t):
        if self.x is None:
            return None
        # Aşırı ileri kestirimle hedefi geçmeyi engellemek için ufku 0.15s ile sınırla
        dt = max(0.0, min(0.15, t - self.t))
        return self.x + self.v * dt


class TrackingController:
    def __init__(self, servo_cfg, control_cfg, geometry):
        self.s = servo_cfg
        self.c = control_cfg
        self.geom = geometry
        self.pan_sign = -1.0 if servo_cfg["pan_invert"] else 1.0
        self.tilt_sign = -1.0 if servo_cfg["tilt_invert"] else 1.0
        a = float(control_cfg.get("filter_alpha", 0.36))
        b = float(control_cfg.get("filter_beta", 0.012))
        vd = float(control_cfg.get("vel_damp", 0.78))
        self.f_pan = AlphaBetaFilter(a, b, vel_damp=vd)
        self.f_tilt = AlphaBetaFilter(a, b, vel_damp=vd)
        self.last_error_deg = (0.0, 0.0)
        self._settled = [False, False]

    def reset(self):
        self.f_pan.reset()
        self.f_tilt.reset()
        self._settled = [False, False]

    def clamp(self, pan, tilt):
        pan = max(self.s["pan_min"], min(self.s["pan_max"], pan))
        tilt = max(self.s["tilt_min"], min(self.s["tilt_max"], tilt))
        return pan, tilt

    def world_angles(self, px, py, servo_at_frame, offset=(0.0, 0.0)):
        """Pikseldeki noktanın mutlak servo açısı karşılığı."""
        ox, oy = offset
        ax, ay = self.geom.pixel_to_angle(px, py, ox, oy)
        pan0, tilt0 = servo_at_frame
        return pan0 + self.pan_sign * ax, tilt0 + self.tilt_sign * ay, (ax, ay)

    def on_measurement(self, px, py, servo_at_frame, t_frame, offset=(0.0, 0.0)):
        _, _, err = self.world_angles(px, py, servo_at_frame, offset)
        self.last_error_deg = err
        ax, ay = err
        # Yumuşak yaklaşma freni: büyük sıçramalarda gecikme kaynaklı aşımı önlemek için
        # geniş hatalarda adım kazancını azaltır, hedefe yaklaşınca 1.0 ile tam merkeze oturur.
        far_deg = float(self.c.get("far_err_deg", 3.5))
        far_gain = float(self.c.get("far_gain", 0.68))
        gx = far_gain if abs(ax) > far_deg else 1.0
        gy = far_gain if abs(ay) > far_deg else 1.0
        pan0, tilt0 = servo_at_frame
        wp = pan0 + self.pan_sign * (gx * ax)
        wt = tilt0 + self.tilt_sign * (gy * ay)
        self.f_pan.update(wp, t_frame)
        self.f_tilt.update(wt, t_frame)

    def _apply_deadband(self, val, last_val, axis_idx):
        db = float(self.c.get("deadband_deg", 0.7))
        wake_db = float(self.c.get("wake_deadband_deg", 1.2))
        err_now = abs(self.last_error_deg[axis_idx])
        thresh = wake_db if self._settled[axis_idx] else db
        if abs(val - last_val) < thresh:
            # Yalnızca gerçek piksel hatası da küçükse "yerleşti" kilidine geç
            if err_now < wake_db:
                self._settled[axis_idx] = True
            return last_val
        self._settled[axis_idx] = False
        return val

    def command(self, now, last_cmd):
        """Gönderilecek yeni hedef (pan, tilt); değişiklik gerekmiyorsa None."""
        if not self.f_pan.initialized:
            return None
        lead = self.c["lead_s"]
        pan = self.f_pan.predict(now + lead)
        tilt = self.f_tilt.predict(now + lead)
        pan, tilt = self.clamp(pan, tilt)

        if last_cmd is None:
            return pan, tilt

        lp, lt = last_cmd
        # Histerezisli ölü bölge: sabitlendikten sonra küçük keypoint oynamalarında titremez
        pan = self._apply_deadband(pan, lp, 0)
        tilt = self._apply_deadband(tilt, lt, 1)

        # Tek seferde aşırı sıçrama yapma
        ms = self.c["max_step_deg"]
        pan = lp + max(-ms, min(ms, pan - lp))
        tilt = lt + max(-ms, min(ms, tilt - lt))
        if pan == lp and tilt == lt:
            return None
        return self.clamp(pan, tilt)
