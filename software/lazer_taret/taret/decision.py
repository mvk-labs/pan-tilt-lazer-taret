"""Person of Interest ('The Machine') tarzı Otonom Taktik Karar Motoru ve Devriye Tarayıcı."""

from collections import deque
import time


class PatrolScanner:
    """Kamerada kimse yokken tareti yavaşça sağa-sola gezdirerek odayı otonom tarar."""

    def __init__(self, servo_cfg, patrol_cfg=None):
        pc = patrol_cfg or {}
        self.enabled = bool(pc.get("enabled", True))
        self.start_delay_s = max(0.5, float(pc.get("start_delay_s", 2.5)))
        self.speed_dps = max(4.0, min(60.0, float(pc.get("speed_dps", 18.0))))
        self.dwell_s = max(0.0, float(pc.get("dwell_s", 0.8)))

        s_pmin, s_pmax = float(servo_cfg["pan_min"]), float(servo_cfg["pan_max"])
        s_tmin, s_tmax = float(servo_cfg["tilt_min"]), float(servo_cfg["tilt_max"])
        self.pan_min = max(s_pmin, min(s_pmax, float(pc.get("pan_min_deg", 40.0))))
        self.pan_max = max(s_pmin, min(s_pmax, float(pc.get("pan_max_deg", 140.0))))
        if self.pan_min > self.pan_max:
            self.pan_min, self.pan_max = self.pan_max, self.pan_min
        self.tilt_deg = max(s_tmin, min(s_tmax, float(pc.get("tilt_deg", 30.0))))

        self.active = False
        self._pan = 0.5 * (self.pan_min + self.pan_max)
        self._dir = 1.0
        self._last_t = None
        self._dwell_until = 0.0

    def stop(self):
        self.active = False
        self._last_t = None
        self._dwell_until = 0.0

    def step(self, now, current_pos):
        """Devriye tarama adımını hesaplar ve (pan, tilt) komutu döndürür."""
        if not self.enabled:
            self.stop()
            return None

        if not self.active:
            self.active = True
            cur_p = float(current_pos[0]) if current_pos is not None else 90.0
            self._pan = max(self.pan_min, min(self.pan_max, cur_p))
            # Bulunduğu taraftan ters yöne doğru taramaya başla
            mid = 0.5 * (self.pan_min + self.pan_max)
            self._dir = -1.0 if self._pan >= mid else 1.0
            self._last_t = now
            self._dwell_until = 0.0
            return (self._pan, self.tilt_deg)

        dt = max(0.0, min(0.25, now - (self._last_t or now)))
        self._last_t = now

        if now < self._dwell_until:
            return (self._pan, self.tilt_deg)

        self._pan += self._dir * self.speed_dps * dt
        if self._pan >= self.pan_max:
            self._pan = self.pan_max
            self._dir = -1.0
            self._dwell_until = now + self.dwell_s
        elif self._pan <= self.pan_min:
            self._pan = self.pan_min
            self._dir = 1.0
            self._dwell_until = now + self.dwell_s

        return (self._pan, self.tilt_deg)


class TacticalDecisionEngine:
    """Person of Interest ('The Machine') tarzı otonom karar mekanizması.

    Sınıflandırma (Renk Kodları):
      - ADMIN  (SARI)   : Yetkili dost (ADMIN) — takip edilir, lazer KESİNLİKLE KAPALI.
      - WATCH  (BEYAZ)  : Sakin yabancı — analiz / izleme altında, lazer KAPALI.
      - THREAT (KIRMIZI): Tehdit oluşturan yabancı (RISK >= 50, varsayılan laser_threshold) — en yüksek öncelik,
                          aktif yüz bakışını anında iptal eder, LAZER AÇIK.
    """

    def __init__(self, max_logs=5):
        self._logs = deque(maxlen=max(3, int(max_logs)))
        self._known = {}        # tid -> {"role": str, "identity": str, "first_seen": float, "last_seen": float}
        self.machine_state = "BEKLEMEDE"
        self.state_color_key = "WHITE"
        self._prev_machine_state = None
        self._log("SISTEM BASLATILDI -> HAZIR", "WHITE")

    @property
    def log_entries(self):
        return list(self._logs)

    def reset(self):
        self._known.clear()
        self.machine_state = "BEKLEMEDE"
        self.state_color_key = "WHITE"

    def _log(self, msg, color_key="WHITE"):
        ts = time.strftime("%H:%M:%S")
        # Aynı mesajı art arda tekrarlama
        if self._logs and self._logs[-1][1] == msg:
            return
        self._logs.append((ts, msg, color_key))

    def log_event(self, msg, color_key="WHITE"):
        self._log(msg, color_key)

    def classify_scene(self, dets, now, threat_enabled=True):
        """Sahnedeki tüm kişileri ADMIN / WATCH / THREAT olarak sınıflandırır ve değişiklikleri loglar.

        Dönüş: has_active_threat (bool) — sahnede KIRMIZI tehdit varsa True (yüz bakışını bastırmak için).
        """
        stale = [tid for tid, st in self._known.items() if (now - st["last_seen"]) > 15.0]
        for tid in stale:
            del self._known[tid]

        has_active_threat = False
        for idx, d in enumerate(dets):
            tid = d.track_id if d.track_id is not None else -(idx + 1)
            prev = self._known.get(tid)
            if prev is None:
                prev = {"role": None, "identity": "YABANCI", "first_seen": now, "last_seen": now}
                self._known[tid] = prev
            else:
                prev["last_seen"] = now

            if d.is_friendly:
                role = "ADMIN"
                tag = f"ADMIN: {(d.identity or 'DOST').upper()}"
            elif (not threat_enabled) or d.threat_armed:
                role = "THREAT"
                reasons = "+".join(d.threat_reasons[:2]) if d.threat_reasons else "TEHDIT"
                tag = f"TEHDIT [{reasons}]"
                has_active_threat = True
            else:
                role = "WATCH"
                analyzing = (d.last_stranger_face_t <= 0.0) and ((now - prev["first_seen"]) < 2.2)
                tag = "ANALIZ..." if analyzing else "IZLEME (SAKIN)"

            d.poi_role = role
            d.poi_tag = tag

            # Yalnızca gerçek durum geçişlerini canlı karar günlüğüne kaydet
            old_role = prev["role"]
            if old_role is None:
                if role == "ADMIN":
                    self._log(f"ID:{tid} -> ADMIN ONAYLANDI ({(d.identity or 'DOST').upper()})", "YELLOW")
                elif role == "THREAT":
                    r_txt = "+".join(d.threat_reasons[:2]) if d.threat_reasons else "RISK"
                    self._log(f"ID:{tid} -> TEHDIT ({r_txt}) -> KILIT", "RED")
                else:
                    self._log(f"ID:{tid} YENI KISI -> ANALIZ [BEYAZ]", "WHITE")
            elif role != old_role:
                if role == "ADMIN":
                    self._log(f"ID:{tid} -> ADMIN ONAYLANDI ({(d.identity or 'DOST').upper()})", "YELLOW")
                elif role == "THREAT":
                    r_txt = "+".join(d.threat_reasons[:2]) if d.threat_reasons else f"RISK {int(round(d.threat_score))}"
                    self._log(f"ID:{tid} TEHDIT ({r_txt}) -> LAZER ACIK", "RED")
                elif old_role == "THREAT" and role == "WATCH":
                    self._log(f"ID:{tid} SAKINLESTI -> IZLEME [BEYAZ]", "WHITE")
                elif old_role == "ADMIN" and role == "WATCH":
                    self._log(f"ID:{tid} KIMLIK YENIDEN ANALIZDE", "WHITE")

            prev["role"] = role
            prev["identity"] = d.identity

        return has_active_threat

    def update_machine_state(self, tracking, target, glancing, patrolling, manual_target=False):
        """Üst düzey sistem durumunu (DEVRIYE / TEHDIT KILIT / ADMIN TAKIP / IZLEME / YUZ KONTROLU) günceller."""
        if not tracking:
            st, col = "MANUEL / TAKIP KAPALI", "WHITE"
        elif patrolling and target is None:
            st, col = "DEVRIYE TARAMA", "CYAN"
        elif target is None:
            st, col = "BEKLEMEDE (HEDEF YOK)", "WHITE"
        elif glancing:
            st, col = "OTONOM YUZ KONTROLU", "CYAN"
        else:
            role = getattr(target, "poi_role", "WATCH")
            if role == "THREAT":
                st, col = "TEHDIT KILIT [LAZER]", "RED"
            elif role == "ADMIN":
                st, col = "ADMIN TAKIP [GUVENLI]", "YELLOW"
            else:
                st, col = "SAKIN IZLEME [ANALIZ]", "WHITE"
            if manual_target:
                st += " (MAN)"

        if st != self._prev_machine_state:
            if st == "DEVRIYE TARAMA":
                self._log("KIMSE YOK -> DEVRIYE TARAMA BASLADI", "CYAN")
            elif self._prev_machine_state == "DEVRIYE TARAMA" and target is not None:
                self._log(f"DEVRIYE -> HEDEF TESPIT (ID:{target.track_id})", "WHITE")
            elif st == "OTONOM YUZ KONTROLU" and target is not None:
                self._log(f"OTONOM BAKIS -> ID:{target.track_id} YUZ KONTROL", "CYAN")
            self._prev_machine_state = st

        self.machine_state = st
        self.state_color_key = col
        return st, col
