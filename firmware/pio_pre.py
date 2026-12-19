Import("env")
import os

# PlatformIO .ino -> .cpp derlemesi için build/src klasörünü garantiye al
os.makedirs(os.path.join(env.subst("$BUILD_DIR"), "src"), exist_ok=True)

# Bluetooth portlarını atlayarak gerçek Arduino / CH340 USB portunu otomatik bul
try:
    from serial.tools import list_ports
    KNOWN_VIDS = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}
    for p in list_ports.comports():
        desc = f"{p.description} {p.manufacturer or ''}".lower()
        if "bluetooth" in desc:
            continue
        if (p.vid in KNOWN_VIDS) or any(w in desc for w in ("arduino", "ch340", "ch341", "usb-serial", "usb serial", "ftdi", "cp210")):
            env.Replace(UPLOAD_PORT=p.device, MONITOR_PORT=p.device)
            print(f"[PlatformIO] Otomatik Arduino portu secildi: {p.device} ({p.description})")
            break
except Exception:
    pass

