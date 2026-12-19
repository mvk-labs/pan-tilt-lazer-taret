# Pan-Tilt Lazer Taret — Yapay Zeka Destekli Hedef Takip ve Taktik Karar Sistemi

2 eksenli (Pan–Tilt) servo kontrollü kamera tareti üzerinde gerçek zamanlı insan algılama, 17 eklem iskelet analizi, asenkron yüz kimlik doğrulama, davranışsal tehdit puanlama, otonom devriye tarama ve gömülü **3D Stüdyo** dijital ikiz görselleştirmesi sunan tez projesi deposu.

<p align="center">
  <a href="https://mvk-labs.github.io/pan-tilt-lazer-taret/">
    <img src="simulation/web_3d_model/renders/01_izometrik_on.png" alt="Canlı 3D CAD Sunumunu Aç" width="820"/>
  </a>
</p>

<p align="center">
  <a href="https://mvk-labs.github.io/pan-tilt-lazer-taret/">
    <img src="https://img.shields.io/badge/%F0%9F%8E%AE_CANLI_3D_KONTROL%C3%9C_A%C3%87-D%C3%B6nd%C3%BCr_%C2%B7_Patlat_%C2%B7_%C4%B0ncele-0284c7?style=for-the-badge" alt="Canlı 3D Kontrolü Aç"/>
  </a>
  &nbsp;
  <a href="https://github.com/mvk-labs/pan-tilt-lazer-taret/releases/latest">
    <img src="https://img.shields.io/badge/%E2%AC%87%EF%B8%8F_WINDOWS_%C4%B0ND%C4%B0R-v26_ZIP-16a34a?style=for-the-badge" alt="Windows İndir"/>
  </a>
  &nbsp;
  <a href="https://github.com/mvk-labs/pan-tilt-lazer-taret/releases/latest">
    <img src="https://img.shields.io/badge/%F0%9F%93%B1_ANDROID_APK-3D_CAD_Sunum-7c3aed?style=for-the-badge" alt="Android APK"/>
  </a>
</p>

<p align="center">
  <sub><i>GitHub güvenlik gereği <code>README.md</code> içinde doğrudan gömülü WebGL / JavaScript çalıştırmaz; yukarıdaki 3D görsele veya <b>CANLI 3D KONTROLÜ AÇ</b> butonuna tıklayarak etkileşimli modeli doğrudan tarayıcıda açabilirsiniz.</i></sub>
</p>

> **Not:** Videolar (`.mp4`), taşınabilir Python ortamı (`tasinabilir_python/`), büyük model ağırlıkları (`.pt` / `.onnx`), kişisel yüz veri setleri ve biyometrik galeri (`.npz`), imzalama anahtarları (`.jks`), faturalar ve telifli literatür PDF'leri Git geçmişine alınmaz. Windows başlatıcı (`LazerTaret.exe`) ve gömülü `3D Stüdyo` WebView2 dosyaları depoda doğrudan yer alır; Android `.apk` ve hazır `.zip` paketi **Releases** sayfasında paylaşılır.

---

## 📥 İndirme ve Tek Tık Çalıştırma (Kullanıcılar İçin)

| Ne Yapmak İstiyorsun? | İndir / Tıkla | Açıklama |
|---|---|---|
| **İnteraktif 3D CAD Sunumu (Tarayıcı)** | **[Canlı 3D Sunum](https://mvk-labs.github.io/pan-tilt-lazer-taret/)** *(veya [`docs/index.html`](docs/index.html))* | Hiçbir şey kurmadan tarayıcıda döndürülebilir, patlatılabilir, tıklanıp incelenebilir 3B model |
| **Windows Masaüstü Programı** | **[Releases → `PanTilt-LazerTaret-v26-Windows.zip`](https://github.com/mvk-labs/pan-tilt-lazer-taret/releases/latest)** *(veya `Code → Download ZIP`)* | ZIP'i çıkar → kurulumdan sonra **[`LazerTaret.exe`](LazerTaret.exe)** dosyasına çift tıkla |
| **Gömülü 3D Stüdyo** | Repo içinde hazır (`software/lazer_taret/webview2/`) | `LazerTaret3DView.exe` + WebView2 DLL'leri dahildir; harici tarayıcı açmadan çalışır |
| **Donanımsız Canlı 3D Demo** | **[`demo_3d.bat`](demo_3d.bat)** | Kamera/Arduino olmadan 3B taret ve taktik karar motorunu dene |
| **Terminalden Başlat / Hata Gör** | **[`baslat.bat`](baslat.bat)** | `software/kontrol_paneli.py` çıktısını konsolla birlikte açar |
| **Android 3D CAD Sunumu** | **[Releases → `PanTilt_3D_Sunum.apk`](https://github.com/mvk-labs/pan-tilt-lazer-taret/releases/latest)** | Telefon/tablette internetsiz interaktif 3B taret modeli |
| **3D Baskı Parçaları (STL & 3MF)** | **[`mechanics/README.md`](mechanics/README.md)** | 14 tekil STL/3MF + birleşik [PanTilt_Tum_Parcalar.3mf](mechanics/baski_parcalari_3mf/PanTilt_Tum_Parcalar.3mf) |
| **Yapay Zeka Modelleri** | `python scripts/download_models.py` | `YOLO11n-Pose`, `YuNet` ve `512-D ArcFace (w600k_r50.onnx)` modellerini indirir |

---

## 🎨 İnteraktif 3D Sunum ve Sistem Galerisi

GitHub `README.md` sayfası güvenlik nedeniyle doğrudan gömülü JavaScript/WebGL çalıştırmadığı için **tamamen çevrimdışı tek dosya WebGL sunum** [`docs/index.html`](docs/index.html) konumuna yerleştirilmiştir (`Settings → Pages → main / /docs` seçildiğinde GitHub Pages üzerinden canlı link olarak açılır; ayrıca indirip tarayıcıda çift tıklayarak da açabilirsiniz).

<table>
  <tr>
    <td align="center" width="50%">
      <a href="https://mvk-labs.github.io/pan-tilt-lazer-taret/"><img src="simulation/web_3d_model/renders/02_izometrik_arka.png" alt="Komple Sistem Arka İzometrik" width="100%"/></a><br/>
      <b>Komple Sistem — Arka İzometrik (Kontrol Kutusu &amp; Taret)</b>
    </td>
    <td align="center" width="50%">
      <a href="https://mvk-labs.github.io/pan-tilt-lazer-taret/"><img src="simulation/web_3d_model/renders/05_patlatilmis_gorunum.png" alt="Patlatılmış Komple Montaj" width="100%"/></a><br/>
      <b>Patlatılmış Komple Montaj (Exploded View)</b>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/sekil_3_2_bilesen_yerlesimi.png" alt="Mekanik ve Optik Bileşen Yerleşimi" width="100%"/><br/>
      <b>Mekanik ve Optik Bileşen Yerleşimi</b>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/sekil_3_3_kontrol_kutusu.png" alt="Kontrol Kutusu İç Elektronik Yerleşim" width="100%"/><br/>
      <b>Arka Kontrol Kutusu — İç Elektronik Yerleşim</b>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/devre_semasi_tinkercad.png" alt="Renk Kodlu Devre Şeması" width="100%"/><br/>
      <b>Devre Şeması ve Güç Hattı (Arduino Uno + PCA9685 + XL4016)</b>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/sekil_3_3_akis_diyagrami.png" alt="Yazılım ve Arduino Akış Diyagramı" width="100%"/><br/>
      <b>Yazılım &amp; Firmware Akış Diyagramı (v26)</b>
    </td>
  </tr>
</table>

> **Canlı 3D Sunum Linki:** **[https://mvk-labs.github.io/pan-tilt-lazer-taret/](https://mvk-labs.github.io/pan-tilt-lazer-taret/)** *(GitHub Pages `/docs` üzerinden yayınlanır; `.html` içinde sıfır harici CDN / bağlantı vardır, indirip çift tıklayarak da çevrimdışı açabilirsiniz).*

---

## 🔩 Kullanılan Donanım ve Malzeme Listesi (BOM)

| Kategori | Bileşen | Adet | Temel Özellik / Görev |
|---|---|---:|---|
| **Kamera** | **OV2710 USB 2.0 UVC Kamera** | 1 | `1280×720` @ `30 FPS`, `HFOV ≈ 70°`, MJPG |
| **Motorlar (Pan / Tilt)** | **DS3225MG Dijital Servo (`25 kg·cm`)** | 2 | Pan `0°..180°` (`CH0`), Tilt `-20°..+90°` (`CH1`), `600–2400 µs` |
| **Servo Sürücü** | **PCA9685 16-Kanal 12-Bit PWM** | 1 | `I²C` (`0x40`, `400 kHz`), `50 Hz` servo çıkışı ([Datasheet](hardware/datasheets/PCA9685.pdf)) |
| **Mikrodenetleyici** | **Arduino Uno R3 (`ATmega328P`)** | 1 | `115200 baud`, `100 Hz` trapez profil, `50 Hz` telemetri, `1 s` lazer watchdog |
| **Lazer** | **650 nm Odaklanabilir Lazer Modülü** | 1 | `200–250 mW` nominal *(test modu PWM: `5/255`)* |
| **Lazer Sürücü** | **MOSFET PWM Modülü (`600 W`)** | 1 | `4–60 V` anahtarlama, Arduino `D9` PWM tetikli |
| **Güç Kaynağı** | **2×18650 Li-Ion Pil (2S Yuva)** | 1 set | `7.4 V` nominal (`8.4 V` tam şarj) |
| **Regülatör** | **XL4016 Step-Down (Buck)** | 1 | `7.4 V → 5.0 V` sabit çıkış (`8 A` / `250 W`) |
| **Anahtar & Kutu** | **KCD11 Anahtar + `5×2 mm` Mıknatıs** | 1 + 4 çift | Ana güç anahtarı ve kontrol kutusu kapak tutucuları |
| **3D Baskı** | **14 Tekil Parça (15 Adet Baskı)** | 15 | `0.20 mm` katman, 3–4 duvar, `%15–20` Gyroid ([Parça Listesi](mechanics/README.md)) |

> Detaylı pin bağlantıları, güç hattı ve baskı ayarları için **[docs/HARDWARE_BOM.md](docs/HARDWARE_BOM.md)** dosyasına bakın.

---

## Sistem Nasıl Çalışıyor?

```mermaid
flowchart LR
    CAM["USB Kamera (1280x720) / MP4"] --> FILTER["camera.py<br/>Kırık-Kare Filtresi"]
    FILTER --> DET["YOLO11n-Pose + BoT-SORT<br/>(17 Eklem İskelet + GMC)"]
    DET --> ID["Arka Plan Thread<br/>YuNet + 512-D ArcFace"]
    DET --> THREAT["ThreatAnalyzer<br/>(0-100 Davranışsal Risk)"]
    ID --> DEC["TacticalDecisionEngine<br/>ADMIN / ANALİZ / TEHDİT"]
    THREAT --> DEC
    DEC --> CTRL["TrackingController +<br/>Paralaks Ofseti +<br/>PatrolScanner / ActiveFaceGlance"]
    CTRL -->|"Serial 115200 baud<br/>T pan tilt / L pwm"| ARD["Arduino Uno + PCA9685<br/>100 Hz Trapez Profil<br/>1 sn Lazer Watchdog"]
    ARD --> HW["2x DS3225MG Servo<br/>(Pan 0..180° / Tilt -20..90°)<br/>+ D9 MOSFET Lazer"]
    DEC --> UI["Kontrol Merkezi +<br/>3D Stüdyo (WebGL/WebView2) +<br/>Çift Sesli Video Kayıt"]
```

![Sistem Blok Şeması](docs/images/sekil_3_1_blok_sema.png)

### Temel Aşamalar
1. **Algılama & Sürekli Takip (`YOLO11n-Pose + BoT-SORT`):** Her karede kişiler ve 17 vücut eklemi çıkarılır. `BoT-SORT (sparseOptFlow GMC)` hareketli taret kamerasında arka plan hareketini telafi ederek kararlı `track_id` tutar.
2. **Asenkron Kimlik Doğrulama (`YuNet + 512-D ArcFace`):** Canlı FPS'i düşürmemek için arka plan iş parçacığında yalnızca kimliği bilinmeyen `track_id`'lerin kafa kırpımında çalışır. Onaylanan yetkili kişiler (`ADMIN`) üzerinde lazer **her zaman kapalı** kalır.
3. **Davranışsal Tehdit Puanlama & Karar Motoru:** Kamera dönüşünden bağımsız 4 kriterle (`0–100`: yakınlık, hızlı yaklaşma, ani kol savurma, tehdit duruşu) risk hesaplanır. `config.json` varsayılan eşikleriyle (`>= 50` aç / `<= 35` kapat) histerezisli tehdit kilidi çalışır; sahnede kimse yokken `PatrolScanner` devriye taraması yapar.
4. **Kontrol & Donanım Güvenliği:** `TrackingController` dinamik paralaks ofsetiyle açı komutlarını `115200 baud` seri porttan iletir. [firmware/lazer_taret.ino](firmware/lazer_taret.ino) `100 Hz` trapez hız profili, `50 Hz` telemetri ve bağlantı kopmasına karşı `1000 ms` otomatik lazer kapatma bekçisi uygular.
5. **3D Dijital İkiz & Kapalı Çevrim Test:** `twin3d.py` + `twin3d_ui.html` canlı kamera veya kayıtlı `.mp4` testlerini eşzamanlı 3B sahnede (gerçek 22 parçalı CAD modeliyle) gösterir. Donanım olmadan kontrolcü performansı `sim_test.py` ile doğrulanır.

---

## Ana Kod ve Arayüz Dosyaları

Tüm aktif kaynak kodlar ve arayüzler [`software/`](software/) ve [`firmware/`](firmware/) klasörlerindedir:

| Dosya | Satır | Görev |
|---|---:|---|
| [software/kontrol_paneli.py](software/kontrol_paneli.py) | 1005 | Tek pencere koyu temalı **Kontrol Merkezi** masaüstü arayüzü (Canlı Sistem + Hazır Video Testi + kamera önizleme + donanım rozetleri) |
| [software/main.py](software/main.py) | 1067 | Ana gerçek zamanlı takip, kimlik, tehdit kapısı, seri haberleşme, kayıt ve 3D sunucu döngüsü |
| [software/lazer_taret/video_test_gui.py](software/lazer_taret/video_test_gui.py) | 1869 | Kayıtlı `.mp4` test, `0.5× / 1× / 2× / Maks` hız, `ADMIN/Lazer/Bölge` tuşları ve senkron `3D Stüdyo` arayüzü |
| [software/lazer_taret/taret/detector.py](software/lazer_taret/taret/detector.py) | 1634 | `YOLO11n-Pose + BoT-SORT GMC`, asenkron `YuNet + 512-D ArcFace`, `ThreatAnalyzer`, `ActiveFaceGlance`, `TargetSelector` |
| [software/lazer_taret/taret/decision.py](software/lazer_taret/taret/decision.py) | 202 | `TacticalDecisionEngine` (`ADMIN` / `ANALİZ` / `TEHDİT`) ve `PatrolScanner` (otonom devriye) |
| [software/lazer_taret/taret/controller.py](software/lazer_taret/taret/controller.py) | 215 | `CameraGeometry`, alfa-beta süzgeçli `TrackingController` ve dinamik `LaserOffsetCalculator` |
| [software/lazer_taret/taret/camera.py](software/lazer_taret/taret/camera.py) | 204 | USB kamera yakalama ve kırık-kare eleme filtresi |
| [software/lazer_taret/taret/link.py](software/lazer_taret/taret/link.py) | 316 | Arduino seri haberleşme (`SerialLink`, `115200 baud`) ve sanal servo (`SimLink`) |
| [software/lazer_taret/taret/recorder.py](software/lazer_taret/taret/recorder.py) | 621 | Eşzamanlı temiz (`Ham`) + HUD'lu (`Normal`) video ve WASAPI/mikrofon ses kaydı |
| [software/lazer_taret/taret/twin3d.py](software/lazer_taret/taret/twin3d.py) | 2110 | Canlı WebGL **3D Stüdyo** HTTP/SSE sunucusu, oda haritalama ve video tekrar motoru |
| [software/lazer_taret/taret/twin3d_ui.html](software/lazer_taret/taret/twin3d_ui.html) | 1630 | WebGL **3D Stüdyo** arayüzü (kuş bakışı radar, taktik tuşlar, PiP kamera, 22 parçalı CAD taret) |
| [software/launcher/LazerTaret.cs](software/launcher/LazerTaret.cs) | 267 | Kök dizindeki [`LazerTaret.exe`](LazerTaret.exe) başlatıcısının açık kaynak C# kodu (`.venv` / `tasinabilir_python` / sistem Python otomatik bulur) |
| [software/lazer_taret/webview2/LazerTaret3DView.cs](software/lazer_taret/webview2/LazerTaret3DView.cs) | 436 | Kontrol Merkezi içine gömülü WebView2 3D görüntüleyici (`LazerTaret3DView.exe` + 3 WebView2 DLL depoda hazır) |
| [software/lazer_taret/build_gallery.py](software/lazer_taret/build_gallery.py) | 129 | Kendi yüz fotoğraflarınızdan 512-D ArcFace `ADMIN` galerisi (`.npz`) üretme aracı |
| [software/lazer_taret/tests/sim_test.py](software/lazer_taret/tests/sim_test.py) | 94 | Donanımsız kapalı çevrim takip ve salınım testi |
| [firmware/lazer_taret.ino](firmware/lazer_taret.ino) | 343 | Arduino Uno + PCA9685 + `100 Hz` trapez profil + EEPROM kalibrasyon + `1000 ms` lazer watchdog |

### Ana Takip ve Lazer Güvenlik Mantığı (`software/main.py`)

```python
t_frame = ts - latency
servo_at = link.position_at(t_frame) or last_cmd
ctrl.on_measurement(aim[0], aim[1], servo_at, t_frame, offset=aim_offset)

# Otomatik lazer tetikleme: dostta ve yüz kontrolünde KESİNLİKLE kapalı, yabancıda tehdit eşiği (>=50, config.json: laser_threshold)
if auto_laser:
    if target.is_friendly:
        if laser_on:
            laser_on = False
            link.set_laser(0)
            set_status("Dost takip ediliyor -> Lazer KAPALI")
    elif glancing:
        if laser_on:
            laser_on = False
            link.set_laser(0)
    elif threat_analyzer.enabled and not target.threat_armed:
        if laser_on:
            laser_on = False
            link.set_laser(0)
            set_status(f"Tehdit azaldi (RISK:{int(round(target.threat_score))}) -> Lazer KAPALI")
    elif not laser_on:
        laser_on = True
        link.set_laser(L["power"])
```

### Donanım Watchdog Güvenliği (`firmware/lazer_taret.ino`)

```cpp
if (laserLevel > 0 && (millis() - lastRxMs) > LINK_TIMEOUT_MS) {
  setLaser(0);
  Serial.println(F("E LINK_TIMEOUT"));
}
```

---

## Doğrulanmış Sonuçlar

![Kapalı Çevrim Testleri ve YOLO11n-Pose Kıyaslaması](docs/images/sekil_4_1_sonuclar.png)

- **Kapalı Çevrim Simülasyon (`sim_test.py`):** Sabit `RMS = 0.44°`, Doğrusal Hareketli `RMS = 1.45°`, Sinüzoidal `RMS = 2.04°`.
- **Algılama Modeli Kıyaslaması (90 gerçek `1280×720` kare, CPU):** `YOLO11n-pose` (`2.87M` param., `39.5 FPS`, kutu güveni `0.745`, eklem güveni `0.853`) vs. `YOLOv8n-pose` (`3.30M` param., `36.9 FPS`, kutu güveni `0.730`, eklem güveni `0.825`).

---

## Klasör Yapısı

```text
pan-tilt-lazer-taret/
├── LazerTaret.exe               # Tek tık Kontrol Merkezi başlatıcı (siyah konsolsuz, HiDPI)
├── baslat.bat                   # Terminalden Kontrol Merkezi başlatıcı
├── demo_3d.bat                  # Donanımsız Canlı 3D Stüdyo demosu
├── requirements.txt             # Python bağımlılıkları
├── software/
│   ├── launcher/LazerTaret.cs   # LazerTaret.exe açık kaynak C# kodu
│   ├── kontrol_paneli.py        # Kontrol Merkezi masaüstü arayüzü
│   ├── main.py                  # Ana takip, karar motoru ve 3D sunucu döngüsü
│   └── lazer_taret/
│       ├── config.json          # Kamera, servo, takip, tehdit, devriye ve ofset ayarları
│       ├── botsort_taret.yaml   # BoT-SORT (sparseOptFlow GMC) takip konfigürasyonu
│       ├── video_test_gui.py    # Kayıtlı .mp4 test ve kıyaslama arayüzü
│       ├── build_gallery.py     # Kendi yüz veri setinizden ArcFace galerisi oluşturma
│       ├── servo_test.py        # Basit servo doğrulama aracı
│       ├── taret/               # camera, detector, decision, controller, link, recorder, twin3d
│       ├── tests/sim_test.py    # Donanımsız kapalı çevrim simülasyon testi
│       ├── webview2/            # LazerTaret3DView.cs/.exe + WebView2 DLL'leri
│       └── models/.gitkeep      # Model ağırlıkları bu klasöre indirilir (git dışı)
├── firmware/
│   ├── lazer_taret.ino          # Arduino Uno + PCA9685 + 2x DS3225MG + D9 MOSFET lazer
│   └── pio_pre.py
├── hardware/
│   ├── kicad/                   # KiCad devre şeması (.kicad_sch, .kicad_pro, PDF, PNG)
│   └── datasheets/              # PCA9685 teknik dokümanı
├── mechanics/
│   ├── README.md                # 14 tekil parça tablosu (adet, boyut, üçgen sayısı)
│   ├── baski_parcalari_stl/     # Her parçanın ayrı temiz binary STL dosyası (14 dosya)
│   ├── baski_parcalari_3mf/     # Her parçanın ayrı 3MF + PanTilt_Tum_Parcalar.3mf (15 dosya)
│   ├── openscad/                # Parametrik OpenSCAD kaynak kodları
│   ├── dimensions/              # Elektronik bileşen ölçü referansları
│   └── renders/                 # Kutu/montaj önizleme görselleri
├── simulation/
│   ├── matlab_simulink/         # Güncel akış diyagramı ve Vize dönemi Simulink arşivi
│   ├── blender_scenes/          # Patlatılmış görünüm ve kontrol kutusu sahneleri
│   └── web_3d_model/            # İnteraktif WebGL 3D sunum ve Android kaynak kodu (.jks/.apk hariç)
├── scripts/
│   └── download_models.py       # YOLO11n-Pose, YuNet ve ArcFace modellerini indirme betiği
└── docs/
    ├── index.html               # GitHub Pages canlı interaktif 3D CAD sunumu (offline)
    ├── .nojekyll                # GitHub Pages statik yayın ayarı
    ├── HARDWARE_BOM.md          # Donanım, motor, kamera, güç ve baskı malzeme listesi
    ├── ARCHITECTURE.md          # Detaylı yazılım/donanım mimarisi ve seri protokol
    ├── SETUP.md                 # Kurulum, sürücüler, yüz galerisi ve klavye kısayolları
    ├── REFERENCES.md            # Kullanılan açık kaynak kütüphane ve model referansları
    └── images/                  # Teknik diyagram ve render görselleri
```

---

## Hızlı Başlangıç

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_models.py
```

- **Windows tek tık başlatma:** [`LazerTaret.exe`](LazerTaret.exe) (konsolsuz Kontrol Merkezi), [`baslat.bat`](baslat.bat) (terminalli) veya [`demo_3d.bat`](demo_3d.bat) (donanımsız Canlı 3D Demo)
- **Komut satırından:**
  ```bash
  python software/lazer_taret/tests/sim_test.py   # kapalı çevrim testi
  python software/kontrol_paneli.py               # Kontrol Merkezi arayüzü
  python software/main.py --demo-3d               # donanımsız 3D Stüdyo demosu
  ```

Detaylı kurulum (CUDA 12.6 GPU, CH340 Arduino sürücüsü, kendi yüz galerinizi oluşturma ve kısayol tuşları) için [docs/SETUP.md](docs/SETUP.md) ve mimari detaylar için [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) dosyalarına bakın.

---

## Güvenlik & Gizlilik Notları

- **Lazer güvenliği:** Lazer çıkışı düşük güçlü test modunda (`power=5`) ve yazılımsal/donanımsal bekçi zaman aşımıyla (`1000 ms`) çalışır. Göz temasına karşı gerekli önlemleri alın.
- **Kişisel veriler:** Bu depo kimlik doğrulama için örnek yüz fotoğrafı veya gömme vektörü (`.npz`) içermez. Yerel kullanımda `software/lazer_taret/build_gallery.py` ile kendi referans galerinizi üretebilirsiniz.
