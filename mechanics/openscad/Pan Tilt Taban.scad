// 25x25 boyutlarında köşeleri yuvarlatılmış tabla
x_uzunlugu = 25;
y_uzunlugu = 25;
kalinlik = 2; // Tabla kalınlığı
kose_yaricapi = 3; // Köşe yuvarlatma yarıçapı (radius)
$fn = 50; // Eğrilerin daha pürüzsüz çıkması için

// Silindirlerin merkezleri yarıçap kadar içeri kaydırılır
x_merkez = (x_uzunlugu / 2) - kose_yaricapi;
y_merkez = (y_uzunlugu / 2) - kose_yaricapi;

// hull() komutu içindeki şekillerin dış sınırlarını birleştirir
hull() {
    // Sol alt köşe
    translate([-x_merkez, -y_merkez, 0])
        cylinder(h=kalinlik, r=kose_yaricapi, center=true);
        
    // Sağ alt köşe
    translate([x_merkez, -y_merkez, 0])
        cylinder(h=kalinlik, r=kose_yaricapi, center=true);
        
    // Sağ üst köşe
    translate([x_merkez, y_merkez, 0])
        cylinder(h=kalinlik, r=kose_yaricapi, center=true);
        
    // Sol üst köşe
    translate([-x_merkez, y_merkez, 0])
        cylinder(h=kalinlik, r=kose_yaricapi, center=true);
}