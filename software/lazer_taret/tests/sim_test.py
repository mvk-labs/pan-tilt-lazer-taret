#!/usr/bin/env python3
"""
Donanımsız kapalı çevrim testi: sanal bir hedef hareket ettirilir, sanal kamera
pikseli üretir, kontrolcü + servo profili hedefi takip eder. Salınım ve hata ölçülür.

    python tests/sim_test.py
"""

import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from taret.config import DEFAULTS
from taret.controller import CameraGeometry, TrackingController
from taret.link import SimLink


def run(pattern, seconds=12.0, det_hz=12.0, latency=0.08, noise_px=4.0, seed=1):
    random.seed(seed)
    S, C = dict(DEFAULTS["servo"]), dict(DEFAULTS["control"])
    S["pan_invert"] = False
    S["tilt_invert"] = False
    W, H = 1280, 720
    geom = CameraGeometry(W, H, 70.0)
    ctrl = TrackingController(S, C, geom)

    dt = 0.005
    pos = [S["pan_home"], S["tilt_home"]]
    vel = [0.0, 0.0]
    target = list(pos)
    hist = []                      # (t, pan, tilt)
    last_cmd = tuple(pos)
    t, next_det, last_send = 0.0, 0.0, -1.0
    errors, reversals, last_sign = [], 0, 0

    while t < seconds:
        # Gerçek hedef yönü (servo açısı cinsinden)
        if pattern == "sabit":
            wp, wt = 120.0, 60.0
        elif pattern == "yuruyen":
            wp, wt = 60.0 + 10.0 * t, 40.0 + 1.0 * t
        else:  # "sinus"
            wp, wt = 90.0 + 30.0 * math.sin(0.6 * t), 45.0 + 15.0 * math.sin(0.4 * t)

        # Servo hareketi (firmware profili)
        for i in range(2):
            pos[i], vel[i] = SimLink.step_axis(pos[i], vel[i], target[i],
                                               S["max_speed_dps"], S["max_accel_dps2"], dt)
        hist.append((t, pos[0], pos[1]))

        if t >= next_det:
            next_det += 1.0 / det_hz
            # Kare 'latency' saniye önce çekildi
            t_frame = t - latency
            fp = min(hist, key=lambda h: abs(h[0] - t_frame))
            # Kamerada hedefin pikseli
            ax, ay = wp - fp[1], wt - fp[2]
            if abs(ax) < 34 and abs(ay) < 20:
                px = W / 2 + geom.fx * math.tan(math.radians(ax)) + random.gauss(0, noise_px)
                py = H / 2 - geom.fy * math.tan(math.radians(ay)) + random.gauss(0, noise_px)
                ctrl.on_measurement(px, py, (fp[1], fp[2]), t_frame)
                if t - last_send >= 1.0 / C["send_hz"]:
                    cmd = ctrl.command(t, last_cmd)
                    if cmd:
                        target[:] = cmd
                        last_cmd = cmd
                        last_send = t

        if t > 4.0:
            err = math.hypot(wp - pos[0], wt - pos[1])
            errors.append(err)
            s = 1 if vel[0] > 1 else (-1 if vel[0] < -1 else 0)
            if s and last_sign and s != last_sign:
                reversals += 1
            if s:
                last_sign = s
        t += dt

    rms = math.sqrt(sum(e * e for e in errors) / len(errors))
    return rms, max(errors), reversals


if __name__ == "__main__":
    ok = True
    for pattern, rms_lim, rev_lim in (("sabit", 1.0, 2), ("yuruyen", 3.0, 3), ("sinus", 4.0, 12)):
        rms, mx, rev = run(pattern)
        good = rms < rms_lim and rev <= rev_lim
        ok &= good
        print(f"{pattern:8s} RMS hata={rms:5.2f}°  maks={mx:5.2f}°  pan yön değişimi={rev:3d}  "
              f"{'OK' if good else 'KÖTÜ'}")
    sys.exit(0 if ok else 1)
