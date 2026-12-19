# Kurulum ve Kullanım Rehberi

## 1. Python Ortamı (Windows)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

- **NVIDIA GPU (CUDA 12.6 — önerilen):**
  ```powershell
  pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
  pip install -r requirements.txt
  ```
- **Sadece CPU:**
  ```powershell
  pip install -r requirements.txt
  ```

---

## 2. Yapay Zeka Modellerini İndirme

Büyük ağırlık dosyaları Git geçmişinde tutulmaz. Aşağıdaki betik temel modelleri `software/lazer_taret/` içine indirir:

```powershell
python scripts/download_models.py
```

Daha hafif MobileFaceNet ArcFace modeli (`w600k_mbf.onnx`) isterseniz:

```powershell
python scripts/download_models.py --pack buffalo_sc
```

> **Not:** `w600k_mbf.onnx` kullanırsanız `software/lazer_taret/config.json` içinde `identity.arcface_model` değerini `"models/arcface/w600k_mbf.onnx"` olarak güncelleyin.

---

## 3. Kendi Yüz Galerisi (Opsiyonel)

Kişisel veri gizliliği nedeniyle bu depoda örnek yüz fotoğrafları veya `face_gallery_arcface.npz` bulunmaz. Dost/ADMIN tanıma kullanmak için:

1. `software/lazer_taret/config.json` içindeki `identity.friendly_classes` listesi varsayılan olarak `["admin"]` şeklindedir.
2. `face_dataset/admin/` klasörüne yetkili (`ADMIN`) kişinin net yüz fotoğraflarını ekleyin (isteğe bağlı olarak `face_dataset/yabanci/` altına negatif fotoğraflar konabilir).
3. `software/` dizininden çalıştırarak `software/lazer_taret/models/face_gallery_arcface.npz` dosyasını üretin:
   ```powershell
   cd software
   python lazer_taret/build_gallery.py --data-dir ../face_dataset
   ```

---

## 4. Donanım & Arduino Sürücüsü

1. `firmware/lazer_taret.ino` dosyasını Arduino IDE veya PlatformIO ile kartınıza yükleyin (`Adafruit_PWMServoDriver` kütüphanesi gerekir).
2. Klon Arduino (CH340 çipi) kullanıyorsanız Windows için CH340 USB-seri sürücüsünü (`CH341SER`) kurun.
3. `config.json` içinde `serial.port` değeri `"auto"` olduğu için COM portu otomatik bulunur.
4. **USB Kamera İpucu:** `1280×720` MJPG akışında paket/kare bozulmasını önlemek için USB 2.0 kamerayı uzatma kablosu veya hub yerine **doğrudan bilgisayarın kendi USB portuna** bağlayın.

---

## 5. Çalıştırma

- **Kapalı çevrim simülasyon testi (donanımsız):**
  ```powershell
  python software/lazer_taret/tests/sim_test.py
  ```
- **Kontrol Merkezi arayüzü (Canlı Sistem + Hazır Video Testi):**
  ```powershell
  python software/kontrol_paneli.py
  ```
- **Doğrudan ana takip penceresi:**
  ```powershell
  python software/main.py
  ```
- **Donanımsız video üzerinde 3D Stüdyo testi:**
  ```powershell
  python software/main.py --video ornek.mp4 --3d-mode web
  ```

---

## 6. Klavye Kısayolları (`main.py` Canlı Pencere)

| Tuş | İşlev |
|---|---|
| `q` / `ESC` | Güvenli çıkış (lazer kapanır, servolar home konumuna döner) |
| `t` | Takibi aç / kapat |
| `h` | Home konumuna dön (`90°`, `45°`) |
| `TAB` / `r` / Sol Tık | Hedef değiştir / otomatik en yakın moda dön / kutuya tıkla |
| `k` / `i` | Hedef bölgesi (`Gövde` ↔ `Kafa`) / iskelet çizimi |
| `l` | Lazer modu (`Oto` / `Man Açık` / `Man Kapalı`) |
| `g` | Tehdit puanı lazer kapısını aç / kapat |
| `c` / `z` | Otonom yüz kontrolü / otonom devriye tarama |
| `v` / `b` / `Space` | Eşzamanlı Ham + HUD video kaydını başlat / durdur |
| `m` / `u` | Mikrofon aç-kapat / ses kaynağı (`PC+MIC`, `MIC`, `PC`, `SESSIZ`) |
| `w a s d` / `x y` / `o p [ ] , .` | Manuel kontrol, eksen yönü ve paralaks ofset ayarı |

---

## 7. Gömülü 3D Stüdyo (`LazerTaret3DView.cs`)

WebGL `3D Stüdyo` varsayılan olarak yerel HTTP üzerinden açılır. Kontrol Merkezi içine gömülü WebView2 penceresi kullanmak isterseniz `software/lazer_taret/webview2/LazerTaret3DView.cs` dosyasını Microsoft Edge WebView2 SDK DLL'leriyle (`Microsoft.Web.WebView2.Core.dll`, `Microsoft.Web.WebView2.WinForms.dll`, `WebView2Loader.dll`) derleyebilirsiniz.
