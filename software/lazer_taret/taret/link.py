"""Arduino ile seri haberleşme (ve donanım yokken simülasyon)."""

import bisect
import math
import threading
import time
from collections import deque

try:
    import serial
    import serial.tools.list_ports
except ImportError:  # pragma: no cover
    serial = None

# Bilinen USB-seri çip üretici ID'leri: Arduino, CH340, FTDI, CP210x
KNOWN_VIDS = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}
KNOWN_WORDS = ("arduino", "ch340", "ch341", "usb-serial", "usb serial", "ftdi", "cp210")


class _PositionHistory:
    """Zaman damgalı servo konum geçmişi; geçmiş bir anın konumunu verir."""

    def __init__(self, maxlen=400):
        self._t = deque(maxlen=maxlen)
        self._p = deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def add(self, t, pan, tilt):
        with self._lock:
            self._t.append(t)
            self._p.append((pan, tilt))

    def latest(self):
        with self._lock:
            return self._p[-1] if self._p else None

    def at(self, t):
        with self._lock:
            if not self._t:
                return None
            times = list(self._t)
            pos = list(self._p)
        i = bisect.bisect_left(times, t)
        if i <= 0:
            return pos[0]
        if i >= len(times):
            return pos[-1]
        t0, t1 = times[i - 1], times[i]
        k = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
        (p0, q0), (p1, q1) = pos[i - 1], pos[i]
        return (p0 + k * (p1 - p0), q0 + k * (q1 - q0))


class SerialLink:
    """Arduino lazer taret firmware'i ile konuşur."""

    def __init__(self, port="auto", baudrate=115200):
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.connected = False
        self.simulated = False
        self.history = _PositionHistory()
        self.laser_level = 0
        self.calibration = None          # [us0_pan, us180_pan, us0_tilt, us180_tilt]
        self.last_error = ""
        self._write_lock = threading.Lock()
        self._reader = None
        self._running = False
        self._ready = threading.Event()
        self._last_tx = 0.0

    # ------------------------------------------------------------------ bağlantı
    @staticmethod
    def candidate_ports():
        if serial is None:
            return []
        good, rest = [], []
        for p in serial.tools.list_ports.comports():
            desc = f"{p.description} {p.manufacturer or ''}".lower()
            if "bluetooth" in desc:
                continue
            if (p.vid in KNOWN_VIDS) or any(w in desc for w in KNOWN_WORDS):
                good.append(p.device)
            else:
                rest.append(p.device)
        return good + rest

    def connect(self, timeout=4.0):
        if serial is None:
            print("[seri] pyserial kurulu değil")
            return False
        ports = self.candidate_ports() if self.port == "auto" else [self.port]
        if not ports:
            print("[seri] Arduino portu bulunamadı")
            return False
        for port in ports:
            if self._try_port(port, timeout):
                print(f"[seri] Arduino bağlandı: {port}")
                return True
        print(f"[seri] Hiçbir portta firmware cevap vermedi: {ports}")
        return False

    def _try_port(self, port, timeout):
        try:
            self.ser = serial.Serial(port, self.baudrate, timeout=0.01, write_timeout=0.2)
        except Exception as e:
            print(f"[seri] {port} açılamadı: {e}")
            return False
        # Port açılınca Arduino resetlenir; READY bekle
        self._ready.clear()
        self._running = True
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        t_end = time.time() + timeout
        next_ping = time.time() + 1.5
        while time.time() < t_end:
            if self._ready.wait(0.1):
                self.connected = True
                self.send("C")
                return True
            if time.time() >= next_ping:
                self.send("P", force=True)
                next_ping = time.time() + 0.5
        self._running = False
        self._reader.join(timeout=0.5)
        try:
            self.ser.close()
        except Exception:
            pass
        self.ser = None
        return False

    def _read_loop(self):
        buf = b""
        while self._running and self.ser is not None:
            try:
                # Yalnızca tamponda hazır bayt varken oku; Windows COM port yazma/okuma kilitlenmesini önler
                n = self.ser.in_waiting
                if n <= 0:
                    time.sleep(0.003)
                    continue
                chunk = self.ser.read(n)
            except Exception as e:
                self.last_error = str(e)
                self.connected = False
                break
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode("ascii", errors="ignore").strip()
                if line:
                    self._handle_line(line)

    def _handle_line(self, line):
        parts = line.split()
        tag = parts[0]
        try:
            if tag == "A" and len(parts) >= 4:
                self.history.add(time.monotonic(), float(parts[1]), float(parts[2]))
                self.laser_level = int(parts[3])
            elif tag == "READY":
                self._ready.set()
            elif tag == "C" and len(parts) >= 5:
                self.calibration = [int(x) for x in parts[1:5]]
            elif tag == "E":
                self.last_error = line
                print(f"[arduino] {line}")
            else:
                print(f"[arduino] {line}")
        except ValueError:
            pass

    # ------------------------------------------------------------------ komutlar
    def send(self, line, force=False):
        if self.ser is None or (not self.connected and not force):
            return False
        try:
            with self._write_lock:
                self.ser.write((line + "\n").encode("ascii"))
                self._last_tx = time.monotonic()
            return True
        except Exception as e:
            self.last_error = str(e)
            return False

    def set_target(self, pan, tilt):
        return self.send(f"T {pan:.2f} {tilt:.2f}")

    def set_laser(self, level):
        return self.send(f"L {int(max(0, min(255, level)))}")

    def set_motion(self, max_speed, max_accel):
        return self.send(f"V {max_speed:.1f} {max_accel:.1f}")

    def set_calibration(self, ch, us0, us180):
        return self.send(f"U {int(ch)} {int(us0)} {int(us180)}")

    def save_calibration(self):
        return self.send("S")

    def reset_calibration(self):
        return self.send("D")

    def request_calibration(self):
        return self.send("C")

    def keepalive(self, interval=0.3):
        if time.monotonic() - self._last_tx > interval:
            self.send("K")

    def position(self):
        return self.history.latest()

    def position_at(self, t):
        return self.history.at(t)

    def close(self, home=None):
        if self.connected:
            self.set_laser(0)
            if home is not None:
                self.set_target(*home)
                time.sleep(0.8)
            time.sleep(0.05)
        self._running = False
        if self._reader:
            self._reader.join(timeout=0.5)
        if self.ser is not None:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        self.connected = False


class SimLink(SerialLink):
    """Arduino yokken aynı hareket profilini taklit eden sanal taret."""

    def __init__(self, home=(90.0, 45.0), limits=((0, 180), (0, 90)),
                 max_speed=150.0, max_accel=600.0):
        super().__init__(port="sim")
        self.simulated = True
        self.connected = True
        self.limits = limits
        self.pos = list(home)
        self.vel = [0.0, 0.0]
        self.target = list(home)
        self.max_speed = max_speed
        self.max_accel = max_accel
        self.calibration = [500, 2500, 500, 2500]
        self._lock = threading.Lock()
        self._running = True
        self.history.add(time.monotonic(), *self.pos)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def connect(self, timeout=0):
        return True

    @staticmethod
    def step_axis(pos, vel, target, max_speed, max_accel, dt):
        """Firmware'deki trapez profilin Python karşılığı."""
        err = target - pos
        if abs(err) < 0.05 and abs(vel) < 5.0:
            return target, 0.0
        v_des = min(math.sqrt(2.0 * max_accel * abs(err)), max_speed)
        v_des = v_des if err > 0 else -v_des
        dv = max(-max_accel * dt, min(max_accel * dt, v_des - vel))
        vel += dv
        step = vel * dt
        if (err > 0 and step >= err) or (err < 0 and step <= err):
            return target, 0.0
        return pos + step, vel

    def _loop(self):
        last = time.monotonic()
        while self._running:
            time.sleep(0.01)
            now = time.monotonic()
            dt = min(0.05, now - last)
            last = now
            with self._lock:
                for i in range(2):
                    self.pos[i], self.vel[i] = self.step_axis(
                        self.pos[i], self.vel[i], self.target[i],
                        self.max_speed, self.max_accel, dt)
                p = tuple(self.pos)
            self.history.add(now, *p)

    def send(self, line, force=False):
        parts = line.split()
        if not parts:
            return True
        tag = parts[0]
        with self._lock:
            if tag == "T" and len(parts) >= 3:
                self.target[0] = max(self.limits[0][0], min(self.limits[0][1], float(parts[1])))
                self.target[1] = max(self.limits[1][0], min(self.limits[1][1], float(parts[2])))
            elif tag == "L" and len(parts) >= 2:
                self.laser_level = int(parts[1])
            elif tag == "V" and len(parts) >= 3:
                self.max_speed, self.max_accel = float(parts[1]), float(parts[2])
            elif tag == "U" and len(parts) >= 4:
                ch = int(parts[1])
                self.calibration[ch * 2] = int(parts[2])
                self.calibration[ch * 2 + 1] = int(parts[3])
        self._last_tx = time.monotonic()
        return True

    def close(self, home=None):
        self.laser_level = 0
        self._running = False
        self.connected = False
