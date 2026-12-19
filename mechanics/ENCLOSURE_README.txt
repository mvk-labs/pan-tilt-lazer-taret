# PAN-TILT SISTEM ELEKTRONIK KUTUSU - DOSYA DIZINI
Bu klasor, Pan-Tilt mekanizmasi arkasinda konumlanan elektronik kontrol kutusunun 3D tasarim, baski ve bilesen dosyalarini icerir.

## KLASOR YAPISI

### 01_Baski_Dosyalari_STL_3MF/
* **Standart_Model/**:
  - `pan_tilt_alt_kutu.stl`: 192x156x38 mm genisletilmis ic hacimli, 5x2 mm miknatis yuvali, kablo koprulu alt kutu.
  - `pan_tilt_ust_kapak.stl`: 45 derece capraz spor havalandirma izgarali, gizli miknatisli ust kapak.
  - `pan_tilt_alt_kutu.3mf`: Dilimleyici / 3MF proje dosyasi.
* **Petek_Desenli_Model/**:
  - `pan_tilt_alt_kutu_petek.stl`: Yan duvarlarinda 0.8 mm gomulu altigen petek desenli alt kutu.
  - `pan_tilt_ust_kapak_petek.stl`: Petek havalandirma izgarali takim ust kapak.

### 02_Tasarim_Kaynak_Kodlari_OpenSCAD/
* `pan_tilt_enclosure.scad`: Standart modelin parametrik kaynak kodu.
* `pan_tilt_enclosure_petek.scad`: Petek desenli modelin parametrik kaynak kodu.
* `test_pattern_diag.scad`: Izgara desen test calismasi.

### 03_Gorsel_Onizlemeler/
Kutunun 3D bilesen yerlesimi, kesit goruntuleri ve model render fotograflari.

### 04_Bilesen_Olculeri_ve_Referanslar/
Kutu icine yerlestirilen kart ve modullerin (Arduino UNO, PCA9685, XL4016, MOSFET, 18650 Pil) teknik resimleri ve katalog fotograflari.

---
Bambu Lab A1 icin onerilen baski ayarlari: 0.20 mm Standard Katman, 3-4 Duvar (Wall Loops), %15-20 Gyroid Dolgu, Desteksiz (Supportless).
