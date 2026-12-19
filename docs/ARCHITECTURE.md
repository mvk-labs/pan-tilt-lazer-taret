# Sistem Mimarisi (v26)

Bu doküman, Pan-Tilt Lazer Taret sisteminin aktif yazılım, kontrol, karar motoru, dijital ikiz ve gömülü firmware mimarisini özetler.

---

## 1. Yazılım Modülleri (`software/`)

| Dosya | Görev |
|---|---|
| `kontrol_paneli.py` | Tek pencere HiDPI Kontrol Merkezi; canlı sistem başlatma ve gömülü hazır video testi (`.mp4`) sekmelerini yönetir. |
| `main.py` | Ana gerçek zamanlı döngü: kamera okuma, algılama, kimlik, tehdit analizi, karar motoru, kontrolcü, seri haberleşme, kayıt ve 3D sunucu entegrasyonu. |
| `lazer_taret/video_test_gui.py` | Kayıtlı `.mp4` dosyaları üzerinde `0.5× / 1× / 2× / Maks` hızda test, dost modu ve lazer modu seçimi, senkron `3D Stüdyo` kontrolü. |
| `lazer_taret/build_gallery.py` | Yerel yüz fotoğrafı klasörlerinden aykırı değer temizlemeli (`clean_outliers(min_sim=0.52)`) 512-D ArcFace referans galerisi (`.npz`) üretir. |
| `lazer_taret/taret/config.py` | `config.json` yükleme, donanım açı sınırlarına sıkıştırma, GPU/yol keşfi ve yerel ASCII önbellek yönetimi. |
| `lazer_taret/taret/camera.py` | USB kamera okuma ve kırık MSMF/USB karesi eleme (`_is_corrupted_frame`). |
| `lazer_taret/taret/detector.py` | `YOLO11n-Pose + BoT-SORT (GMC)`, sahte kutu filtreleri, asenkron `YuNet + 512-D ArcFace`, `ThreatAnalyzer`, `ActiveFaceGlance` ve `TargetSelector`. |
| `lazer_taret/taret/decision.py` | `TacticalDecisionEngine` (`ADMIN` / `ANALIZ` / `TEHDIT` durum makinesi, karar günlüğü) ve `PatrolScanner` (otonom devriye tarama). |
| `lazer_taret/taret/controller.py` | `CameraGeometry`, alfa-beta süzgeçli `TrackingController` ve dinamik `LaserOffsetCalculator` (kamera–lazer paralaks telafisi). |
| `lazer_taret/taret/link.py` | Arduino seri haberleşme (`SerialLink`, `115200 baud`) ve donanımsız simülasyon (`SimLink`). |
| `lazer_taret/taret/recorder.py` | Eşzamanlı temiz (`Ham`) + HUD'lu (`Normal`) video ve Windows WASAPI Loopback + mikrofon ses kaydı (`DualAudioVideoRecorder`). |
| `lazer_taret/taret/twin3d.py` / `twin3d_ui.html` | Gömülü WebGL **3D Stüdyo** dijital ikiz sunucusu ve kullanıcı arayüzü; çift yönlü komut senkronizasyonu (`SSE` + HTTP API). |
| `lazer_taret/webview2/LazerTaret3DView.cs` | 3D Stüdyo'yu Kontrol Merkezi sağ paneline gömen Edge WebView2 yardımcı uygulama kaynağı. |

---

## 2. Algılama, Kimlik ve Tehdit Hattı

### Aşama 1 — Algılama ve Takip
- **Model:** `yolo11n-pose.pt` (`imgsz=640`, `confidence=0.22`, `kpt_conf=0.30`).
- **Takipçi:** `software/lazer_taret/botsort_taret.yaml` (`botsort`, `gmc_method: sparseOptFlow`, `track_high_thresh: 0.22`, `track_low_thresh: 0.10`, `track_buffer: 45`, `match_thresh: 0.80`, `with_reid: False`).
- **Sahte Kutu Filtreleri:** İç içe yinelenen kutu bastırma, yatay nesne oranı elemesi ve düşük güvende baş/omuz eklem çıpası şartı.

### Aşama 2 — Olay Tabanlı Kimlik Tanıma
- **Modeller:** `face_detection_yunet_2023mar.onnx` + `w600k_r50.onnx` (512-D ResNet50 ArcFace; hafif alternatif `w600k_mbf.onnx`).
- Arka plan iş parçacığında yalnızca kimliği henüz doğrulanmamış `track_id`'lerin daraltılmış kafa kırpımında çalışır (`recheck_interval_s=0.45`, `verify_threshold=0.40`).
- Birebir (1-to-1) dost tekillik kuralı ve sırtı dönük (`facing_away`) kilit koruma uygulanır.

### Tehdit Puanlama (`ThreatAnalyzer`) ve Karar Motoru (`TacticalDecisionEngine`)
Kamera dönüşünden bağımsız çalışması için eklem hareketleri kişinin omuz merkezine göre ve gövde ölçeğine bölünerek ölçülür (`0–100` puan):
- **Yakınlık** (`0–15`)
- **Hızlı yaklaşma** (`0–30`)
- **Ani kol/bilek savurma** (`0–28`)
- **Tehdit duruşu** (`0–27`)

Varsayılan `config.json` davranış kuralları:
- **`ADMIN` (Sarı):** Doğrulanmış dost; puan yalnızca bilgi amaçlı gösterilir, lazer **kesinlikle kapalıdır**.
- **`ANALİZ / İZLEME` (Beyaz):** Sakin yabancı; takip edilir, lazer kapalıdır.
- **`TEHDİT KİLİT` (Kırmızı):** Yabancı puanı `>= 50.0` olduğunda lazer açılır, `<= 35.0` altına düştüğünde kapanır (histerezis). Çoklu yabancıda yüksek tehdit (`>= 52.0` ve mevcut hedeften `+15.0` fazla) öncelik alır.
- **Otonom Yüz Kontrolü (`active_glance`):** Yakın mesafede yüz kesik/doğrulanmamışsa `0.8 sn` sonra lazer kapalı olarak kısa süreli (`<= 2.8 sn`) yukarı bakıp kimlik doğrular (`cooldown_s=7.0`).
- **Otonom Devriye (`patrol`):** Kimse yokken `2.5 sn` sonra `Pan 40° ↔ 140°`, `Tilt 30°`, `18°/sn` hızda lazer kapalı tarama yapar.

---

## 3. Donanım ve Arduino Seri Protokolü (`firmware/lazer_taret.ino`)

### Pin ve Donanım Haritası
| Bileşen | Bağlantı | Not |
|---|---|---|
| PCA9685 | `VCC → 5V` (lojik), `SDA → A4`, `SCL → A5`, `GND → Ortak GND`, `I2C 0x40` | `V+` harici regüle servo beslemesi |
| Pan Servo (`DS3225MG`) | PCA9685 `CH0` | `0°..180°` (home `90°`, `600..2400 us` güvenli darbe) |
| Tilt Servo (`DS3225MG`) | PCA9685 `CH1` | `-20°..90°` (home `45°`, `600..2400 us` güvenli darbe) |
| Lazer MOSFET Gate | Arduino `D9` | PWM (`0..255`, yazılımda varsayılan `power=5`) |

### Seri Komutlar (`115200 baud`, `\n` sonlandırmalı)
| Komut | Anlamı |
|---|---|
| `T <pan> <tilt>` | Hedef açıları (derece) ayarlar; donanım sınırlarına sıkıştırılır. |
| `L <0..255>` | Lazer PWM çıkışını ayarlar (`1000 ms` veri gelmezse otomatik `0` olur). |
| `H` | Tareti home (`90°`, `45°`) konumuna gönderir. |
| `V <maxSpeed> <maxAccel>` | Hız (`°/s`) ve ivme (`°/s²`) profilini günceller. |
| `U <ch> <us0> <us180>` | Kanal kalibrasyon darbe sınırlarını günceller (`400..2500 us`). |
| `S` / `D` / `C` | Kalibrasyonu EEPROM'a kaydet / varsayılana dön / yazdır. |
| `P` / `K` | Bağlantı yoklama (`READY`) / watchdog canlı tutma (`keep-alive`). |
| *(Telemetri, `50 Hz`)* | `A <pan> <tilt> <laserPwm>` |

---

## 4. Temel Yapılandırma (`software/lazer_taret/config.json`)

```json
"camera": { "width": 1280, "height": 720, "fps": 30, "hfov_deg": 70.0 },
"servo":  { "pan_min": 0.0, "pan_max": 180.0, "tilt_min": -20.0, "tilt_max": 90.0, "max_speed_dps": 130.0, "max_accel_dps2": 500.0 },
"threat": { "laser_threshold": 50.0, "laser_release": 35.0, "priority_min_score": 52.0, "priority_margin": 15.0 },
"patrol": { "start_delay_s": 2.5, "pan_min_deg": 40.0, "pan_max_deg": 140.0, "tilt_deg": 30.0, "speed_dps": 18.0 },
"offset": { "enabled": true, "dynamic": true, "ref_bbox_height": 480.0, "offset_x_ref": 8.0, "offset_y_ref": -77.0 }
```
