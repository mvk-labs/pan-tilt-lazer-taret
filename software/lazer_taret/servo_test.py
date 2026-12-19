#!/usr/bin/env python3
"""
Basit Servo ve Lazer Test Aracı
-------------------------------
  A / D     : Yatay (Pan) Sola / Sağa döndür  (0° .. 180° arası)
  W / S     : Dikey (Tilt) Yukarı / Aşağı     (0° .. 90° arası)
  1 / 2 / 3 : Yatay doğrudan  0° / 90° / 180°
  4 / 5 / 6 : Dikey doğrudan  0° / 45° / 90°
  H (Boşluk): Merkeze getir (Pan=90°, Tilt=45°)
  L veya X  : Lazer Aç / Kapat
  Q / ESC   : Çıkış
"""

import os
import cv2
import numpy as np

from taret.link import SerialLink

WIN = "Basit Servo Test"


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

    link = SerialLink("auto", 115200)
    if not link.connect():
        print("Arduino bulunamadi! USB kablosunu kontrol edin.")
        return

    link.set_motion(120.0, 500.0)
    pan = 90.0
    tilt = 45.0
    laser = False
    laser_power = 5
    link.set_target(pan, tilt)
    print(__doc__)

    cv2.namedWindow(WIN)
    while True:
        img = np.zeros((300, 560, 3), np.uint8)
        pos = link.position() or (pan, tilt)

        lines = [
            f"Port : {link.ser.port}",
            f"YATAY (Pan) : {pan:5.1f} deg   (Sinir: 0 .. 180)",
            f"DIKEY (Tilt): {tilt:5.1f} deg   (Sinir: 0 .. 90)",
            f"Lazer       : {'ACIK (Guc=' + str(laser_power) + ')' if laser else 'KAPALI'}",
            "",
            "A / D : Yatay Sol / Sag     |  1 / 2 / 3 : 0 / 90 / 180",
            "S / W : Dikey Asagi / Yukari|  4 / 5 / 6 : 0 / 45 / 90",
            "H     : Merkeze Al (90, 45) |  L : Lazer (Guc=5) | Q : Cikis",
        ]
        y = 35
        for text in lines:
            cv2.putText(img, text, (16, y), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (0, 255, 0), 1)
            y += 33

        cv2.imshow(WIN, img)
        link.keepalive()

        key = cv2.waitKey(30)
        if key == -1:
            if cv2.getWindowProperty(WIN, cv2.WND_PROP_VISIBLE) < 1:
                break
            continue

        k = chr(key & 0xFF).lower() if (key & 0xFF) < 128 else ""
        if (key & 0xFF) == 27 or k == "q":
            break

        if k == "a":
            pan -= 5.0
        elif k == "d":
            pan += 5.0
        elif k == "s":
            tilt -= 5.0
        elif k == "w":
            tilt += 5.0
        elif k == "1":
            pan = 0.0
        elif k == "2":
            pan = 90.0
        elif k == "3":
            pan = 180.0
        elif k == "4":
            tilt = 0.0
        elif k == "5":
            tilt = 45.0
        elif k == "6":
            tilt = 90.0
        elif k in ("h", " "):
            pan, tilt = 90.0, 45.0
        elif k in ("l", "x"):
            laser = not laser
            link.set_laser(laser_power if laser else 0)
            continue
        else:
            continue

        # Kesin sınırlar: Yatay 0..180, Dikey 0..90
        pan = max(0.0, min(180.0, pan))
        tilt = max(0.0, min(90.0, tilt))
        link.set_target(pan, tilt)

    link.set_laser(0)
    link.close(home=None)
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
