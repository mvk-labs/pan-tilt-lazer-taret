// ====================================================================
// PAN-TILT TABAN PLAKASI - OZELLESTIRILEBILIR (230 x 230 x 10 mm)
// Bambu Lab A1 (256x256) & MakerWorld Parametric Model Maker Uyumlu
// ====================================================================
// Baski Mantigi (Tablaya Yuzustu / Face-Down):
// - On yuzey baski tablasina (Z=0) yuzustu bakar ve PEI doku alir.
// - Yazi ve Nazar Boncugu ilk 3 katmana (0.60 mm) gomuludur.
// - Yazilar baski tablasinda aynali gorunur; baski bitip cevirince duz okunur!
// ====================================================================

/* [1. Taban Olculeri (mm)] */
taban_genislik  = 230;    // [150:1:245] Bambu A1 icin 230 mm (23 cm)
taban_derinlik  = 230;    // [150:1:245]
taban_kalinlik  = 10;     // [4:0.5:20] Taban kalinligi (10 mm)
kose_yaricapi   = 23;     // [2:1:40] Kose yuvarlatma radyusu

/* [2. Yazilar (Isimler)] */
yazi_aktif      = true;
yazi_satir_1    = "AD SOYAD 1"; // Birinci satir
yazi_satir_2    = "AD SOYAD 2"; // Ikinci satir
yazi_font       = "Arial:style=Bold";  // [Arial:style=Bold:Arial Bold (Windows), Liberation Sans:style=Bold:Liberation Sans Bold (MakerWorld), Segoe UI:style=Bold:Segoe UI Bold, Bahnschrift:Bahnschrift, Impact:Impact]
yazi_hizalama   = "orta";  // [orta:Ortali, sol:Sola Hizali (Numaralar Alt Alta)]
yazi_boyut_1    = 7.5;    // [5:0.5:30] 1. satir punto/yukseklik (mm)
yazi_boyut_2    = 7.5;    // [5:0.5:25] 2. satir yukseklik (mm)
satir_araligi   = 15;     // [8:0.5:35] Iki satir arasi mesafe (mm)
yazi_x          = 0;      // [-90:1:90] Yatay konum (0 = ortali)
yazi_y          = -88;    // [-105:1:105] Dikey konum (-88 = on bolge, Pan-Tilt ayagindan acik)
yazi_aci        = 0;      // [-180:5:180] Dondurme acisi (derece)

/* [3. Ust Baslik (Iki Nazar Arasi)] */
ust_baslik_aktif = false;   // true: Ust iki nazar boncugu arasina baslik ekler
ust_baslik_yazi  = "PAN-TILT LAZER TARET";
ust_baslik_boyut = 15;      // [6:0.5:30] Ust baslik boyutu (mm)
ust_baslik_x     = 0;       // [-60:1:60]
ust_baslik_y     = 88;      // [65:1:105]

/* [4. Nazar Boncugu Motifi] */
nazar_aktif         = true;
nazar_simetrik_cift = true;   // true: Sag ve sol ust kosede simetrik 2 adet
nazar_cap           = 36;     // [16:1:60] Dis cap (mm)
nazar_x             = 85;     // [-100:1:100] Yatay konum (85 = koseye ortali)
nazar_y             = 85;     // [-100:1:100] Dikey konum (85 = ust kose)

/* [5. Gomme & Baski Ayarlari] */
gomme_derinlik  = 0.60;   // [0.2:0.2:1.2] 0.20mm katmanda 3 katman = 0.60 mm
baski_yonu      = "yuzustu"; // [yuzustu:Tablaya Yuzustu Baski (Aynali Z=0), onizleme:Ustten Duz Onizleme (Z=10)]
cikti_parcasi   = "hepsi";   // [hepsi:Tum Parcalar (Renkli Onizleme), taban_siyah:Sadece Siyah Taban (Oyuklu), taban_duz:Duz Taban (Oyuksuz), yazi_beyaz:Tum Yazi (Beyaz), yazi_satir1_beyaz:Yazi 1. Satir (Beyaz), yazi_satir2_beyaz:Yazi 2. Satir (Beyaz), ust_baslik_beyaz:Ust Baslik (Beyaz), nazar_lacivert:Nazar Lacivert Halka, nazar_beyaz:Nazar Beyaz Halka, nazar_acik_mavi:Nazar Acik Mavi Halka, nazar_siyah:Nazar Siyah Goz]

/* [Hassaslik] */
$fn = 72;

// ====================================================================
// YARDIMCI MODULLER
// ====================================================================

module yuvarlak_taban_2d(w, d, r) {
    r_safe = min(r, min(w, d)/2 - 0.1);
    hull() {
        for (sx = [-1, 1], sy = [-1, 1]) {
            translate([sx * (w/2 - r_safe), sy * (d/2 - r_safe)])
                circle(r = r_safe);
        }
    }
}

module yazi_satir_sec_2d(satir_no = 0) {
    if (yazi_aktif) {
        has1 = len(yazi_satir_1) > 0;
        has2 = len(yazi_satir_2) > 0;
        sol_hiza = (yazi_hizalama == "sol");
        h_align = sol_hiza ? "left" : "center";
        // Sola hizali blokta yaklasik metin genisliginin yarisi kadar sola kaydirarak tabana ortala
        x_off = sol_hiza ? -(max(len(yazi_satir_1) * yazi_boyut_1, len(yazi_satir_2) * yazi_boyut_2) * 0.36) : 0;
        translate([yazi_x, yazi_y])
        rotate([0, 0, yazi_aci])
        translate([x_off, 0]) {
            if (has1 && has2) {
                if (satir_no == 0 || satir_no == 1)
                    translate([0, satir_araligi / 2])
                        text(yazi_satir_1, size=yazi_boyut_1, font=yazi_font, halign=h_align, valign="center", $fn=32);
                if (satir_no == 0 || satir_no == 2)
                    translate([0, -satir_araligi / 2])
                        text(yazi_satir_2, size=yazi_boyut_2, font=yazi_font, halign=h_align, valign="center", $fn=32);
            } else if (has1 && (satir_no == 0 || satir_no == 1)) {
                text(yazi_satir_1, size=yazi_boyut_1, font=yazi_font, halign=h_align, valign="center", $fn=32);
            } else if (has2 && (satir_no == 0 || satir_no == 2)) {
                text(yazi_satir_2, size=yazi_boyut_2, font=yazi_font, halign=h_align, valign="center", $fn=32);
            }
        }
    }
}

module yazi_2d() {
    yazi_satir_sec_2d(0);
}

module ust_baslik_2d() {
    if (ust_baslik_aktif && len(ust_baslik_yazi) > 0) {
        translate([ust_baslik_x, ust_baslik_y])
            text(ust_baslik_yazi, size=ust_baslik_boyut, font=yazi_font, halign="center", valign="center", $fn=32);
    }
}

// Non-overlapping concentric nazar rings (no Z-fighting / no overlap)
module tek_nazar_halka_2d(nx, ny, r_dis, r_ic) {
    translate([nx, ny])
    difference() {
        circle(r = r_dis);
        if (r_ic > 0) circle(r = r_ic);
    }
}

module nazar_halka_2d(r_dis, r_ic) {
    if (nazar_aktif) {
        tek_nazar_halka_2d(nazar_x, nazar_y, r_dis, r_ic);
        if (nazar_simetrik_cift && nazar_x != 0) {
            tek_nazar_halka_2d(-nazar_x, nazar_y, r_dis, r_ic);
        }
    }
}

r1 = nazar_cap / 2;         // Dis lacivert
r2 = nazar_cap * 0.62 / 2;  // Beyaz halka
r3 = nazar_cap * 0.44 / 2;  // Acik mavi halka
r4 = nazar_cap * 0.23 / 2;  // Siyah goz

module tum_gomme_2d() {
    yazi_2d();
    ust_baslik_2d();
    if (nazar_aktif) {
        translate([nazar_x, nazar_y])
            circle(r = r1);
        if (nazar_simetrik_cift && nazar_x != 0) {
            translate([-nazar_x, nazar_y])
                circle(r = r1);
        }
    }
}

module parca_yerlestir(z_start, h, ayna_yap) {
    if (ayna_yap) {
        // Y ekseni etrafinda 180 derece cevirme ile ayni sonuc:
        // On taraf (-Y) onde kalir, X aynalanir -> Z=0 tablada yuzustu baski!
        mirror([1, 0, 0])
        translate([0, 0, z_start])
            children();
    } else {
        translate([0, 0, z_start])
            children();
    }
}

// ====================================================================
// ANA GEOMETRI
// ====================================================================
yuzustu = (baski_yonu == "yuzustu");
inlay_z = yuzustu ? 0 : (taban_kalinlik - gomme_derinlik);

module taban_oyuklu() {
    difference() {
        linear_extrude(height = taban_kalinlik)
            yuvarlak_taban_2d(taban_genislik, taban_derinlik, kose_yaricapi);
        parca_yerlestir(yuzustu ? -0.05 : (taban_kalinlik - gomme_derinlik), gomme_derinlik + 0.05, yuzustu)
            linear_extrude(height = gomme_derinlik + 0.05)
                tum_gomme_2d();
    }
}

module taban_duz() {
    linear_extrude(height = taban_kalinlik)
        yuvarlak_taban_2d(taban_genislik, taban_derinlik, kose_yaricapi);
}

module yazi_3d(satir_no = 0) {
    parca_yerlestir(inlay_z, gomme_derinlik, yuzustu)
        linear_extrude(height = gomme_derinlik)
            yazi_satir_sec_2d(satir_no);
}

module ust_baslik_3d() {
    parca_yerlestir(inlay_z, gomme_derinlik, yuzustu)
        linear_extrude(height = gomme_derinlik)
            ust_baslik_2d();
}

module nazar_lacivert_3d() {
    parca_yerlestir(inlay_z, gomme_derinlik, yuzustu)
        linear_extrude(height = gomme_derinlik)
            nazar_halka_2d(r1, r2);
}

module nazar_beyaz_3d() {
    parca_yerlestir(inlay_z, gomme_derinlik, yuzustu)
        linear_extrude(height = gomme_derinlik)
            nazar_halka_2d(r2, r3);
}

module nazar_acik_mavi_3d() {
    parca_yerlestir(inlay_z, gomme_derinlik, yuzustu)
        linear_extrude(height = gomme_derinlik)
            nazar_halka_2d(r3, r4);
}

module nazar_siyah_3d() {
    parca_yerlestir(inlay_z, gomme_derinlik, yuzustu)
        linear_extrude(height = gomme_derinlik)
            nazar_halka_2d(r4, 0);
}

// ====================================================================
// CIKTI SECIMI
// ====================================================================
if (cikti_parcasi == "hepsi") {
    color("#1F1F1F") taban_oyuklu();
    color("#FFFFFF") yazi_3d();
    color("#FFFFFF") ust_baslik_3d();
    color("#0A2E8A") nazar_lacivert_3d();
    color("#FFFFFF") nazar_beyaz_3d();
    color("#38B6FF") nazar_acik_mavi_3d();
    color("#1F1F1F") nazar_siyah_3d();
} else if (cikti_parcasi == "taban_siyah") {
    taban_oyuklu();
} else if (cikti_parcasi == "taban_duz") {
    taban_duz();
} else if (cikti_parcasi == "yazi_beyaz") {
    yazi_3d(0);
} else if (cikti_parcasi == "yazi_satir1_beyaz") {
    yazi_3d(1);
} else if (cikti_parcasi == "yazi_satir2_beyaz") {
    yazi_3d(2);
} else if (cikti_parcasi == "ust_baslik_beyaz") {
    ust_baslik_3d();
} else if (cikti_parcasi == "nazar_lacivert") {
    nazar_lacivert_3d();
} else if (cikti_parcasi == "nazar_beyaz") {
    nazar_beyaz_3d();
} else if (cikti_parcasi == "nazar_acik_mavi") {
    nazar_acik_mavi_3d();
} else if (cikti_parcasi == "nazar_siyah") {
    nazar_siyah_3d();
}
