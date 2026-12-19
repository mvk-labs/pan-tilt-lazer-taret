/*
  ============================================================================
   LAZER TARET FIRMWARE
   Arduino (Uno/Nano) + PCA9685 + 2x DS3225MG servo + MOSFET ile lazer (D9)
  ============================================================================

   Bağlantılar
   -----------
   PCA9685  VCC -> Arduino 5V   (sadece lojik besleme)
   PCA9685  GND -> Arduino GND  (ORTAK GND şart)
   PCA9685  SDA -> A4 (Uno/Nano)
   PCA9685  SCL -> A5 (Uno/Nano)
   PCA9685  V+  -> 5V regülatör çıkışı (servo gücü)
   Kanal 0      -> PAN  servo (yatay, sağ/sol)   -> 0..180° ile sınırlı
   Kanal 1      -> TILT servo (dikey, yukarı/aşağı) -> -20..90° ile sınırlı
   D9           -> Lazer MOSFET gate
*/

#include <Arduino.h>
#include <Wire.h>
#include <EEPROM.h>
#include <Adafruit_PWMServoDriver.h>

// ----------------------------- Donanım ayarları -----------------------------
#define PCA_ADDR        0x40
#define PAN_CH          0
#define TILT_CH         1
#define LASER_PIN       9

#define PCA_OSC_HZ      26000000UL
#define SERVO_HZ        50

// DS3225MG güvenli darbe aralığı (600..2400 us):
// 500/2500 us uç sınırda potansiyometre ölü bölgesine girip servonun
// tam tur dönmesine sebep olabildiği için 600..2400 us kullanılır (0..180°).
#define DEFAULT_US0     600
#define DEFAULT_US180   2400
#define US_LIMIT_LOW    400
#define US_LIMIT_HIGH   2500

// ------------------------------ Açı sınırları ------------------------------
const float PAN_MIN   = 0.0;
const float PAN_MAX   = 180.0;
const float TILT_MIN  = -20.0;   // yere eğilme payı (-20 dereceye kadar inebilir)
const float TILT_MAX  = 90.0;    // dikey eksen -20..90 ile sınırlı
const float PAN_HOME  = 90.0;
const float TILT_HOME = 45.0;

// ------------------------------ Hareket profili ------------------------------
float maxSpeed = 150.0;          // °/s
float maxAccel = 600.0;          // °/s²
const unsigned long MOTION_PERIOD_US = 10000UL;   // 100 Hz hareket güncellemesi
const unsigned long TELEMETRY_MS     = 20;        // 50 Hz konum bildirimi
const unsigned long LINK_TIMEOUT_MS  = 1000;      // lazer bekçisi

// ---------------------------------------------------------------------------
Adafruit_PWMServoDriver pca = Adafruit_PWMServoDriver(PCA_ADDR);

struct Calibration {
  uint16_t magic;
  uint16_t us0[2];
  uint16_t us180[2];
};
const uint16_t CAL_MAGIC = 0xD327;
Calibration cal;

struct Axis {
  uint8_t ch;
  float minA, maxA;
  float pos;       // anlık komut edilen açı
  float vel;       // °/s
  float target;    // hedef açı
  int16_t lastTicks;
};

Axis axes[2] = {
  { PAN_CH,  PAN_MIN,  PAN_MAX,  PAN_HOME,  0.0, PAN_HOME,  -1 },
  { TILT_CH, TILT_MIN, TILT_MAX, TILT_HOME, 0.0, TILT_HOME, -1 }
};

float tickUs = 4.88;
uint8_t laserLevel = 0;
unsigned long lastRxMs = 0;
unsigned long lastMotionUs = 0;
unsigned long lastTelemetryMs = 0;

char rxBuf[64];
uint8_t rxLen = 0;

// ---------------------------------------------------------------------------
static float clampf(float v, float lo, float hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

void setLaser(int level) {
  if (level < 0) level = 0;
  if (level > 255) level = 255;
  laserLevel = (uint8_t)level;
  if (laserLevel == 0)        digitalWrite(LASER_PIN, LOW);
  else if (laserLevel == 255) digitalWrite(LASER_PIN, HIGH);
  else                        analogWrite(LASER_PIN, laserLevel);
}

void loadCalibration() {
  EEPROM.get(0, cal);
  bool ok = (cal.magic == CAL_MAGIC);
  for (uint8_t i = 0; i < 2 && ok; i++) {
    if (cal.us0[i] < US_LIMIT_LOW || cal.us0[i] > US_LIMIT_HIGH ||
        cal.us180[i] < US_LIMIT_LOW || cal.us180[i] > US_LIMIT_HIGH ||
        cal.us0[i] == cal.us180[i]) {
      ok = false;
    }
  }
  if (!ok) {
    cal.magic = CAL_MAGIC;
    for (uint8_t i = 0; i < 2; i++) {
      cal.us0[i] = DEFAULT_US0;
      cal.us180[i] = DEFAULT_US180;
    }
  }
}

void printCalibration() {
  Serial.print(F("C "));
  Serial.print(cal.us0[0]);   Serial.print(' ');
  Serial.print(cal.us180[0]); Serial.print(' ');
  Serial.print(cal.us0[1]);   Serial.print(' ');
  Serial.println(cal.us180[1]);
}

// Açıyı (derece) PCA9685 tick değerine çevirip servoya yaz.
// Servo verilen açıda sabit durur, geri dönmez ve sınır dışına çıkmaz.
void writeAxis(Axis &a, uint8_t idx) {
  float posClamped = clampf(a.pos, a.minA, a.maxA);
  float us = cal.us0[idx] + (posClamped / 180.0) * ((float)cal.us180[idx] - (float)cal.us0[idx]);
  us = clampf(us, (float)US_LIMIT_LOW, (float)US_LIMIT_HIGH);
  int16_t ticks = (int16_t)(us / tickUs + 0.5);
  if (ticks != a.lastTicks) {
    pca.setPWM(a.ch, 0, ticks);
    a.lastTicks = ticks;
  }
}

// Trapez hız profili: hedefe yumuşakça gider ve hedef açıda sabit kalır.
void stepAxis(Axis &a, float dt) {
  a.target = clampf(a.target, a.minA, a.maxA);
  float err = a.target - a.pos;
  float absErr = fabs(err);

  if (absErr < 0.05 && fabs(a.vel) < 5.0) {
    a.pos = a.target;
    a.vel = 0.0;
    return;
  }

  float vDes = sqrt(2.0 * maxAccel * absErr);
  if (vDes > maxSpeed) vDes = maxSpeed;
  if (err < 0) vDes = -vDes;

  float dv = vDes - a.vel;
  float dvMax = maxAccel * dt;
  dv = clampf(dv, -dvMax, dvMax);
  a.vel += dv;

  float step = a.vel * dt;
  if ((err > 0 && step >= err) || (err < 0 && step <= err)) {
    a.pos = a.target;
    a.vel = 0.0;
  } else {
    a.pos += step;
  }
  a.pos = clampf(a.pos, a.minA, a.maxA);
}

void setTarget(uint8_t idx, float angle) {
  axes[idx].target = clampf(angle, axes[idx].minA, axes[idx].maxA);
}

// ------------------------------ Komut işleme ------------------------------
void handleLine(char *line) {
  while (*line == ' ') line++;
  if (*line == '\0') return;

  char cmd = line[0];
  char *args = line + 1;
  char *tok1 = strtok(args, " ,");
  char *tok2 = tok1 ? strtok(NULL, " ,") : NULL;
  char *tok3 = tok2 ? strtok(NULL, " ,") : NULL;

  switch (cmd) {
    case 'T':
      if (tok1 && tok2) {
        setTarget(0, atof(tok1));
        setTarget(1, atof(tok2));
      } else {
        Serial.println(F("E T_ARGS"));
      }
      break;

    case 'L':
      if (tok1) setLaser(atoi(tok1));
      break;

    case 'H':
      setTarget(0, PAN_HOME);
      setTarget(1, TILT_HOME);
      break;

    case 'V':
      if (tok1 && tok2) {
        maxSpeed = clampf(atof(tok1), 5.0, 600.0);
        maxAccel = clampf(atof(tok2), 10.0, 5000.0);
      }
      break;

    case 'U':
      if (tok1 && tok2 && tok3) {
        int ch = atoi(tok1);
        long u0 = atol(tok2);
        long u1 = atol(tok3);
        if ((ch == 0 || ch == 1) &&
            u0 >= US_LIMIT_LOW && u0 <= US_LIMIT_HIGH &&
            u1 >= US_LIMIT_LOW && u1 <= US_LIMIT_HIGH && u0 != u1) {
          cal.us0[ch] = (uint16_t)u0;
          cal.us180[ch] = (uint16_t)u1;
          axes[ch].lastTicks = -1;
          writeAxis(axes[ch], ch);
          printCalibration();
        } else {
          Serial.println(F("E U_RANGE"));
        }
      }
      break;

    case 'S':
      cal.magic = CAL_MAGIC;
      EEPROM.put(0, cal);
      Serial.println(F("OK SAVED"));
      break;

    case 'D':
      for (uint8_t i = 0; i < 2; i++) {
        cal.us0[i] = DEFAULT_US0;
        cal.us180[i] = DEFAULT_US180;
        axes[i].lastTicks = -1;
        writeAxis(axes[i], i);
      }
      printCalibration();
      break;

    case 'C':
      printCalibration();
      break;

    case 'P':
      Serial.println(F("READY"));
      break;

    case 'K':
      break;

    default:
      Serial.println(F("E UNKNOWN"));
      break;
  }
}

void readSerial() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    lastRxMs = millis();
    if (c == '\r') continue;
    if (c == '\n') {
      rxBuf[rxLen] = '\0';
      handleLine(rxBuf);
      rxLen = 0;
    } else if (rxLen < sizeof(rxBuf) - 1) {
      rxBuf[rxLen++] = c;
    } else {
      rxLen = 0;
    }
  }
}

void sendTelemetry() {
  Serial.print(F("A "));
  Serial.print(axes[0].pos, 2);
  Serial.print(' ');
  Serial.print(axes[1].pos, 2);
  Serial.print(' ');
  Serial.println(laserLevel);
}

// ---------------------------------------------------------------------------
void setup() {
  pinMode(LASER_PIN, OUTPUT);
  digitalWrite(LASER_PIN, LOW);

  Serial.begin(115200);
  loadCalibration();

  pca.begin();
  pca.setOscillatorFrequency(PCA_OSC_HZ);
  pca.setPWMFreq(SERVO_HZ);
  Wire.setClock(400000);

  float prescale = floor(((float)PCA_OSC_HZ / (SERVO_HZ * 4096.0)) + 0.5) - 1.0;
  tickUs = (prescale + 1.0) * 1000000.0 / (float)PCA_OSC_HZ;

  delay(10);
  for (uint8_t i = 0; i < 2; i++) writeAxis(axes[i], i);

  lastMotionUs = micros();
  lastRxMs = millis();
  Serial.println(F("READY"));
  printCalibration();
}

void loop() {
  readSerial();

  if (laserLevel > 0 && (millis() - lastRxMs) > LINK_TIMEOUT_MS) {
    setLaser(0);
    Serial.println(F("E LINK_TIMEOUT"));
  }

  unsigned long nowUs = micros();
  if (nowUs - lastMotionUs >= MOTION_PERIOD_US) {
    float dt = (nowUs - lastMotionUs) / 1000000.0;
    if (dt > 0.05) dt = 0.05;
    lastMotionUs = nowUs;
    for (uint8_t i = 0; i < 2; i++) {
      stepAxis(axes[i], dt);
      writeAxis(axes[i], i);
    }
  }

  unsigned long nowMs = millis();
  if (nowMs - lastTelemetryMs >= TELEMETRY_MS) {
    lastTelemetryMs = nowMs;
    sendTelemetry();
  }
}
