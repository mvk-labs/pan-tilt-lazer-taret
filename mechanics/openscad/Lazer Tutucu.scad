// Yatay Montajlı (Kafaya Paralel) Sıkıştırmalı Lazer Tutucu
$fn = 100;

// Ana Parametreler
lazer_cap = 12.4; // LÜTFEN LAZER ÇAPINI BURADAN DEĞİŞTİRİN
govde_uzunluk = 15; // Lazerin kavranacağı uzunluk
duvar_kalinligi = 3.5; 
govde_dis_cap = lazer_cap + (duvar_kalinligi * 2);

// Taban ve Montaj Kulakçıkları
taban_kalinlik = 4;
kulakci_uzunluk = 12; // Gövdeden sağa ve sola taşan kısımlar
vida_delik_cap = 3.4; // Plakaya montaj için M3 delikler

// Üst Sıkıştırma Mekanizması
ust_kulak_kalinlik = 4;
ust_kulak_uzunluk = 10;
sikistirma_vida_cap = 3.4; // Sıkıştırma için yatay M3 vida deliği
yarik_genislik = 2.5;

difference() {
    union() {
        // Ana Gövde (Lazer artık Y ekseninde, tabana paralel yatıyor)
        translate([0, 0, govde_dis_cap/2])
            rotate([90, 0, 0])
            cylinder(d=govde_dis_cap, h=govde_uzunluk, center=true);

        // Taban (Lazerin altını doldurarak düz bir yüzey oluşturur)
        translate([0, 0, taban_kalinlik/2])
            cube([govde_dis_cap, govde_uzunluk, taban_kalinlik], center=true);

        // Sol Montaj Kulağı
        translate([-(govde_dis_cap/2 + kulakci_uzunluk/2), 0, taban_kalinlik/2])
            cube([kulakci_uzunluk, govde_uzunluk, taban_kalinlik], center=true);
        translate([-(govde_dis_cap/2 + kulakci_uzunluk), 0, 0])
            cylinder(d=govde_uzunluk, h=taban_kalinlik);

        // Sağ Montaj Kulağı
        translate([(govde_dis_cap/2 + kulakci_uzunluk/2), 0, taban_kalinlik/2])
            cube([kulakci_uzunluk, govde_uzunluk, taban_kalinlik], center=true);
        translate([(govde_dis_cap/2 + kulakci_uzunluk), 0, 0])
            cylinder(d=govde_uzunluk, h=taban_kalinlik);
            
        // Üst Sıkıştırma Kulakçıkları
        translate([-(yarik_genislik/2 + ust_kulak_kalinlik/2), 0, govde_dis_cap - 2])
            cube([ust_kulak_kalinlik, govde_uzunluk, ust_kulak_uzunluk], center=true);
        translate([(yarik_genislik/2 + ust_kulak_kalinlik/2), 0, govde_dis_cap - 2])
            cube([ust_kulak_kalinlik, govde_uzunluk, ust_kulak_uzunluk], center=true);
    }

    // Lazerin Gireceği Merkez Delik (Yatay)
    translate([0, 0, govde_dis_cap/2])
        rotate([90, 0, 0])
        cylinder(d=lazer_cap, h=govde_uzunluk + 2, center=true);

    // Sol Montaj Vida Deliği
    translate([-(govde_dis_cap/2 + kulakci_uzunluk), 0, -1])
        cylinder(d=vida_delik_cap, h=taban_kalinlik + 2);

    // Sağ Montaj Vida Deliği
    translate([(govde_dis_cap/2 + kulakci_uzunluk), 0, -1])
        cylinder(d=vida_delik_cap, h=taban_kalinlik + 2);

    // Üstten Esneme/Sıkıştırma Yarığı (DÜZELTİLDİ: Artık tabanı kesmiyor)
    translate([0, 0, govde_dis_cap])
        cube([yarik_genislik, govde_uzunluk + 2, govde_dis_cap], center=true);

    // Sıkıştırma Kulağı Yatay Vida Deliği (X ekseninde deliyor)
    translate([0, 0, govde_dis_cap + 1])
        rotate([0, 90, 0])
        cylinder(d=sikistirma_vida_cap, h=20, center=true);
}