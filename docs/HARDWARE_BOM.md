# Donanım ve Malzeme Listesi (BOM)

Sistemde kullanılan tüm elektronik, optik, motor, güç ve mekanik bileşenler aşağıdadır. *(Kişisel fatura veya ödeme bilgileri paylaşılmamıştır.)*

## 1. Ana Elektronik, Motor ve Optik Bileşenler

| Kategori | Bileşen | Adet | Teknik Özellik / Görev |
|---|---|---:|---|
| **Kamera** | **OV2710 USB 2.0 UVC Kamera** | 1 | `2 MP`, `1280×720` @ `30 FPS`, `HFOV ≈ 70°` (MJPG). Paket kaybını önlemek için doğrudan bilgisayarın USB portuna takılır. |
| **Pan Motoru** | **DS3225MG Dijital Servo (`25 kg·cm`)** | 1 | Yatay eksen (`PCA9685 CH0`), `0°..180°` (home `90°`, güvenli darbe `600–2400 µs`). |
| **Tilt Motoru** | **DS3225MG Dijital Servo (`25 kg·cm`)** | 1 | Dikey eksen (`PCA9685 CH1`), `-20°..+90°` (home `45°`, güvenli darbe `600–2400 µs`). |
| **Servo Sürücü** | **PCA9685 16-Kanal 12-Bit PWM Sürücü** | 1 | `I²C` (`0x40`, `400 kHz`), `50 Hz` servo PWM. [Datasheet](../hardware/datasheets/PCA9685.pdf) |
| **Mikrodenetleyici** | **Arduino Uno R3 (`ATmega328P`)** | 1 | USB seri port (`115200 baud`), `100 Hz` trapez hız profili, EEPROM kalibrasyon, `50 Hz` telemetri ve `1000 ms` lazer watchdog. |
| **Lazer Modülü** | **650 nm Odaklanabilir Lazer** | 1 | `200–250 mW` nominal *(yazılımda düşük güçlü test PWM değeri: `5/255`)*. |
| **Lazer Sürücü** | **MOSFET PWM Anahtarlama Modülü** | 1 | `4–60 V`, `600 W` PWM sürücü; Arduino `D9` pininden tetiklenir. |
| **Güç Kaynağı** | **2×18650 Li-Ion Pil (2S Yuva)** | 1 set | `7.4 V` nominal (`8.4 V` tam şarj); servo ve lazer için ayrı güç katmanı. |
| **Voltaj Regülatörü** | **XL4016 Step-Down (Buck) Regülatör** | 1 | `7.4 V → 5.0 V` sabit ayarlı çıkış (`8 A` / `250 W` maks.); `PCA9685 V+` ve `MOSFET` güç hattını besler. |
| **Güç Anahtarı** | **KCD11 Aç/Kapa Anahtarı** | 1 | Pil–regülatör hattını mekanik olarak keser. |
| **Mekanik Bağlantı** | **25T Metal/Baskı Servo Horn & Mıknatıs** | 1 set | Kontrol kutusu üst kapağı için `5×2 mm` neodyum mıknatıs yuvaları. |

## 2. Önemli Bağlantı Özeti

- **Arduino Uno ↔ PC:** USB (`115200 baud`, `auto` COM port keşfi)
- **Arduino Uno ↔ PCA9685:** `5V → VCC` (lojik), `GND → GND`, `A4 → SDA`, `A5 → SCL` (**ortak GND zorunlu**)
- **Arduino Uno ↔ MOSFET:** `D9 → PWM`, `GND → GND`
- **2×18650 → KCD11 → XL4016 (`5.0 V`) → `PCA9685 V+` & `MOSFET DC+`** *(ortak GND)*
- **PCA9685 `CH0` → Pan `DS3225MG`**, **`CH1` → Tilt `DS3225MG`**

Detaylı devre şeması için [`hardware/kicad/`](../hardware/kicad/) klasörüne ve [`docs/images/devre_semasi_tinkercad.png`](images/devre_semasi_tinkercad.png) görseline bakın.

## 3. 3D Baskı Parçaları ve Önerilen Ayarlar

- **Toplam:** `14` tekil STL/3MF dosya (`15` adet baskı; `03_kamera_lazer_tasiyici_plaka` ×2 adet).
- **Liste ve indirme:** [mechanics/README.md](../mechanics/README.md) · Birleşik 3MF: [PanTilt_Tum_Parcalar.3mf](../mechanics/baski_parcalari_3mf/PanTilt_Tum_Parcalar.3mf)
- **Önerilen baskı ayarları (Bambu Lab A1):** `0.20 mm` katman yüksekliği, `3–4` duvar (`wall loops`), `%15–20` Gyroid dolgu, desteksiz (`supportless`).

## 4. İşlem / Bilgisayar Tarafı

- Python `3.11+` (`requirements.txt`), CUDA 12.6 uyumlu NVIDIA GPU önerilir (NVIDIA yoksa otomatik CPU moduna geçer).
- Klon Arduino (CH340 çipli) kullanılıyorsa Windows için CH340 USB-seri sürücüsü (`CH341SER`) kurulmalıdır.
