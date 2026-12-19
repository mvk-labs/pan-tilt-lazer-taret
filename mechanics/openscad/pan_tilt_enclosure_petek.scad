// ====================================================================
// PARAMETRIK PAN-TILT ELEKTRONIK KUTUSU (BAMBU LAB A1 ICIN OZEL TASARIM)
// GENISLETILMIS & FERAH KABLOLAMA KORIDORLU 5x2 mm MIKNATISLI SISTEM
// ====================================================================
// Bilesenler:
// 1. Arduino UNO (68.6 x 53.3 mm)
// 2. PCA9685 16-Kanal 12-Bit PWM Servo Surucu (62.0 x 25.4 mm)
// 3. XL4016 300W DC-DC Step-Down Konvertor (65.0 x 47.0 x 20.0 mm)
// 4. 600W 4-60V MOSFET PWM Tetikleme Modulu (46.0 x 29.0 x 15.0 mm)
// 5. 2S 18650 Ikili Pil Yuvasi (76.0 x 41.0 x 19.0 mm)
// 6. 5x2 mm Neodimyum Miknatislar (Cap: 5.0mm, Kalinlik: 2.0mm)
// ====================================================================

/* [Gorunum ve Parca Secimi] */
part = "all"; // [all:Alt Kutu ve Kapak (Yanyana), bottom:Sadece Alt Kutu, lid:Sadece Ust Kapak, assembled:Kapak Takili Birlikte, cutaway:Kesit Gorunumu, preview_internals:Icerik ve Modul Yerlesimi]

/* [Miknatis ve Baglanti Ayarlari] */
magnet_dia         = 5.25;        // 5mm miknatis icin yuva capi (+0.25mm FDM baski toleransi)
magnet_depth       = 2.15;        // 2mm miknatis icin derinlik (+0.15mm gomulu oturma payi)
mag_corner_offset  = 4.8;         // Kose miknatis merkezinin ic koseye mesafesi
magnet_blind_lid   = true;        // true: Kapagin dis ust yuzeyi puruzsuz kalir (Görünmez gizli miknatis)
magnet_air_release = true;        // Alt kutuda miknatis altinda hava/itme deligi (1.8mm)

/* [Kapak Havalandirma Izgarasi] */
enable_lid_vents   = true;        // Kapagin geneline yayilan havalandirma
grill_style        = "hex";       // [hex:Genisletilmis Petek Izgara (Takim Tasarim), diagonal:45 Derece Capraz Spor Cizgiler, capsule:Tugla Duzeni Kapsul Izgara]
vent_slot_w        = 3.2;         // Havalandirma yarigi genisligi (mm)
vent_rib_w         = 3.8;         // Izgara kaburga et kalinligi (mm - mukemmel rijitlik)
vent_margin        = 16.0;        // Dis kenarlardan birakilan saglam cerceve payi (mm)

/* [Yan Duvar Petek (Honeycomb) Deseni] */
enable_wall_hex    = true;        // Yan duvarlarda gomulu petek dokusu
wall_hex_depth     = 0.8;         // Petek oyuk derinligi (mm - 1.6mm et kalinligi saglam kalir)
wall_hex_r         = 2.8;         // Altigen hucre yaricapi (mm)
wall_hex_rib       = 1.2;         // Hucreler arasi kaburga kalinligi (mm)

/* [Genel Kutu Olculeri - GENISLETILMIS MODEL] */
inner_w = 192.0;         // Kutu ic genisligi (X ekseni: 176 -> 192 mm, +16mm ferah kablo koridoru)
inner_d = 156.0;         // Kutu ic derinligi (Y ekseni: 142 -> 156 mm, +14mm klemens rahatligi)
inner_h = 38.0;          // Kutu ic yuksekligi (Z ekseni: 36 -> 38 mm, kalin guc kablolari icin +2mm ferahlik)
wall_t  = 2.4;           // Duvar et kalinligi (Bambu Lab 0.4 nozul ile 6 cevre - mukemmel rijitlik)
floor_t = 2.4;           // Taban kalinligi
lid_t   = 3.0;           // Kapak ana et kalinligi
corner_r = 5.0;          // Dis kose radyusu (Alt ve ust kutuda %100 ayni kavis)

/* [Gecme Kenari ve Baglanti Toleranslari] */
lip_h = 2.5;             // Kapak ic kilitleme tirnagi derinligi (Yanal kaymayi tamamen onler)
lip_clearance = 0.25;    // Gecme boslugu (Bambu A1 icin 0.25mm)

/* [Yukseltme Ayaklari (Standoffs)] */
standoff_h = 4.0;        // PCB yukseltme ayagi yuksekligi
standoff_od = 6.2;       // Standoff dis capi

/* [Panel Ozellikleri] */
enable_switch_cutout = true;  // Acma/kapama anahtar yuvasi
switch_type = "mini_rocker";  // [mini_rocker:KCD11 Mini (13.5x9mm), rocker:KCD1 Standart (19.5x13mm), toggle:6mm Yuvarlak]

/* [Hassaslik Ayari] */
$fn = 36;

// ====================================================================
// HESAPLANAN DEGISKENLER
// ====================================================================
outer_w = inner_w + 2 * wall_t;
outer_d = inner_d + 2 * wall_t;
total_h = inner_h + floor_t;

// 4 Kose 5x2 mm Miknatis Pozisyonlari
magnet_positions = [
    [mag_corner_offset, mag_corner_offset],                         // Sol-On Kose
    [inner_w - mag_corner_offset, mag_corner_offset],               // Sag-On Kose
    [inner_w - mag_corner_offset, inner_d - mag_corner_offset],     // Sag-Arka Kose
    [mag_corner_offset, inner_d - mag_corner_offset]                // Sol-Arka Kose
];

// ====================================================================
// MODUL YERLESIM KOORDINATLARI (Ferah ve Genis Koridorlu)
// ====================================================================
// 1. Arduino UNO: Sol onde, USB ve DC girisi sol duvara sifir
uno_x = 0.0;
uno_y = 12.0;
uno_w = 68.6;
uno_d = 53.3;

// 2. PCA9685 16-Kanal Servo Surucu: Sol ortada
pca_x = 6.0;
pca_y = 78.0;
pca_w = 62.0;
pca_d = 25.4;

// 3. 600W MOSFET PWM Modulu: Sol arkada
mos_x = 14.0;
mos_y = 116.0;
mos_w = 46.0;
mos_d = 29.0;

// 4. XL4016 300W DC-DC Step-Down: Sag onde (Etrafi klemens ve kalin kablolar icin tamamen acik)
xl_x = 100.0; // Merkezi koridor 31.4 mm genisledi! Klemens vidalarina tornavida cok rahat girer.
xl_y = 14.0;  // On duvardan 14mm uzakta
xl_w = 65.0;
xl_d = 47.0;

// 5. 18650 Ikili Pil Yuvasi: Sag arkada (XL4016 ile arasi 25mm acildi)
bat_x = 98.0;
bat_y = 86.0;
bat_w = 76.8;
bat_d = 41.8;

// ====================================================================
// YARDIMCI GEOMETRI FONKSIYONLARI
// ====================================================================

// 2D Yuvarlatilmis Dikdortgen
module rounded_rect_2d(w, d, r) {
    hull() {
        translate([-w/2 + r, -d/2 + r]) circle(r=r);
        translate([ w/2 - r, -d/2 + r]) circle(r=r);
        translate([ w/2 - r,  d/2 - r]) circle(r=r);
        translate([-w/2 + r,  d/2 - r]) circle(r=r);
    }
}

// 3D Yuvarlatilmis Kutu
module rounded_box_3d(w, d, h, r) {
    translate([w/2, d/2, 0])
        linear_extrude(height=h)
            rounded_rect_2d(w, d, r);
}

// PCB Yukseltme Ayagi (Standoff)
module pcb_standoff(pos, hole_d=2.6, height=standoff_h, od=standoff_od) {
    translate([pos[0], pos[1], 0]) {
        difference() {
            cylinder(h=height, d1=od + 1.2, d2=od);
            translate([0, 0, -0.5])
                cylinder(h=height + 1, d=hole_d);
        }
    }
}

// ====================================================================
// KUTU DUVARIYLA BITISIK ENTEGRE KOSE MIKNATIS BLOGU (SEAMLESS BOSS)
// ====================================================================
module inside_corner_boss(cx, cy, dx, dy) {
    arm = 9.0;
    mx = cx + dx * mag_corner_offset;
    my = cy + dy * mag_corner_offset;
    
    hull() {
        translate([cx, cy, 0])
            cube([0.1, 0.1, inner_h]);
        translate([dx > 0 ? cx : cx - arm, dy > 0 ? cy : cy - 0.1, 0])
            cube([arm, 0.1, inner_h]);
        translate([dx > 0 ? cx : cx - 0.1, dy > 0 ? cy : cy - arm, 0])
            cube([0.1, arm, inner_h]);
        translate([mx, my, 0])
            cylinder(h=inner_h, d=magnet_dia + 3.8);
    }
}

// ====================================================================
// MODUL: ALT KUTU (BOTTOM BOX)
// ====================================================================
module bottom_box() {
    difference() {
        union() {
            // 1. Ana kutu kabugu (Kose radius'u disaridan corner_r)
            difference() {
                translate([-wall_t, -wall_t, -floor_t])
                    rounded_box_3d(outer_w, outer_d, total_h, corner_r);
                
                // Ic hacim
                translate([0, 0, 0])
                    cube([inner_w, inner_d, inner_h + 10]);
            }
            
            // 2. Ic Kose Miknatis Bloklari
            inside_corner_boss(0, 0, 1, 1);
            inside_corner_boss(inner_w, 0, -1, 1);
            inside_corner_boss(inner_w, inner_d, -1, -1);
            inside_corner_boss(0, inner_d, 1, -1);
            
            // 3. PCB Montaj Ayaklari (Standoffs)
            all_standoffs();
            
            // 4. 18650 Pil Yuvasi Cercevesi (Cradle)
            battery_cradle();
            
            // 5. Kablo baglama kopruleri (Zip-tie mounts - 3 adet genis hat boyunca)
            cable_tie_mounts();
        }
        
        // 6. 5x2 mm MIKNATIS YUVALARI (Ust yuzeyden 2.15mm asagi oyuk)
        for (p = magnet_positions) {
            translate([p[0], p[1], inner_h - magnet_depth])
                cylinder(h=magnet_depth + 0.5, d=magnet_dia);
                
            if (magnet_air_release) {
                translate([p[0], p[1], inner_h - magnet_depth - 14.0])
                    cylinder(h=15.0, d=1.8);
            }
        }
        
        // 7. Arduino Port Bosaltmalari (Sol Duvar)
        arduino_port_cutouts();
        
        // 8. On Panel Acma/Kapama Anahtar Yuvasi
        if (enable_switch_cutout) {
            power_switch_cutout();
        }
        
        // 9. Arka Panel Servo Kablo Cikis Yuvasi (Acik U-Kanal)
        rear_servo_cable_slot();
        
        // 10. XL4016 Alt Taban Sogutma Izgaralari (Yeni XL4016 konumuna tam ortali)
        bottom_cooling_vents();
        
        // 11. Pil Yuvasi Cirt Kelepce Gecis Kanallari
        battery_strap_slots();
        
        // 12. Parmak / Tirnak ile Kapak Acma Centigi
        translate([inner_w/2 - 8.0, -wall_t - 0.5, inner_h - 1.2])
            cube([16.0, 1.5, 2.0]);
            
        // 13. Yan Duvar Petek (Honeycomb) Deseni Panelleri
        if (enable_wall_hex) {
            side_wall_honeycomb_cutouts();
        }
    }
}

// Tum Bilesenler Icin Standoff'lar
module all_standoffs() {
    // 1. Arduino UNO Standoffs
    uno_holes = [
        [uno_x + 14.0, uno_y + 50.8],
        [uno_x + 64.8, uno_y + 38.1],
        [uno_x + 64.8, uno_y + 10.2],
        [uno_x + 15.3, uno_y + 2.5]
    ];
    for (h = uno_holes) {
        pcb_standoff(h, hole_d=2.6, height=standoff_h, od=standoff_od);
    }
    
    // 2. PCA9685 16-Kanal Servo Surucu Standoffs
    pca_holes = [
        [pca_x + 2.5,        pca_y + 2.5],
        [pca_x + pca_w - 2.5, pca_y + 2.5],
        [pca_x + pca_w - 2.5, pca_y + pca_d - 2.5],
        [pca_x + 2.5,        pca_y + pca_d - 2.5]
    ];
    for (h = pca_holes) {
        pcb_standoff(h, hole_d=2.4, height=standoff_h, od=standoff_od - 0.5);
    }
    
    // 3. MOSFET PWM Modulu Standoffs
    mos_holes = [
        [mos_x + 2.5,        mos_y + 2.5],
        [mos_x + mos_w - 2.5, mos_y + 2.5],
        [mos_x + mos_w - 2.5, mos_y + mos_d - 2.5],
        [mos_x + 2.5,        mos_y + mos_d - 2.5]
    ];
    for (h = mos_holes) {
        pcb_standoff(h, hole_d=2.4, height=standoff_h, od=standoff_od - 0.5);
    }
    
    // 4. XL4016 300W DC-DC Step Down Modulu Standoffs (Enine 37mm, Boyuna 59mm delik araligi)
    xl_holes = [
        [xl_x + 3.0,        xl_y + 5.0],
        [xl_x + xl_w - 3.0, xl_y + 5.0],
        [xl_x + xl_w - 3.0, xl_y + xl_d - 5.0],
        [xl_x + 3.0,        xl_y + xl_d - 5.0]
    ];
    for (h = xl_holes) {
        pcb_standoff(h, hole_d=2.8, height=standoff_h, od=standoff_od);
    }
}

// 18650 Pil Cercevesi (Cradle)
module battery_cradle() {
    cradle_wall_t = 1.6;
    cradle_h = 10.0;
    
    translate([bat_x - cradle_wall_t, bat_y - cradle_wall_t, 0]) {
        difference() {
            cube([bat_w + 2*cradle_wall_t, bat_d + 2*cradle_wall_t, cradle_h]);
            translate([cradle_wall_t, cradle_wall_t, 0])
                cube([bat_w, bat_d, cradle_h + 1]);
            translate([-1, cradle_wall_t + bat_d/2 - 4, 0])
                cube([cradle_wall_t + 2, 8, cradle_h + 1]);
            translate([cradle_wall_t + bat_w/2 - 12, -1, 3])
                cube([24, cradle_wall_t + 2, cradle_h]);
        }
    }
}

// Pil Sabitleme Cirt Bant / Velcro Kanallari
module battery_strap_slots() {
    slot_w = 20.0;
    slot_d = 2.5;
    translate([bat_x + 18.0, bat_y + 5.0, -floor_t - 1])
        cube([slot_w, slot_d, floor_t + 2]);
    translate([bat_x + 18.0, bat_y + bat_d - 7.5, -floor_t - 1])
        cube([slot_w, slot_d, floor_t + 2]);
}

// Kablo Baglama Kopruleri (Zip-Tie Mounts - 3 adet merkezi ana yol boyunca)
module cable_tie_mounts() {
    tie_positions = [
        [83.0, 36.0],
        [83.0, 75.0],
        [83.0, 115.0]
    ];
    for (tp = tie_positions) {
        translate([tp[0], tp[1], 0]) {
            difference() {
                cube([8.0, 12.0, 4.0]);
                translate([-1, 3.5, 1.2])
                    cube([10.0, 5.0, 2.5]);
            }
        }
    }
}

// Arduino Port Bosluklari (Sol Duvar: X = -wall_t)
module arduino_port_cutouts() {
    usb_y_center = uno_y + 37.5;
    usb_w = 14.5;
    usb_h = 12.5;
    usb_z = standoff_h + 1.6;
    
    translate([-wall_t - 1, usb_y_center - usb_w/2, usb_z])
        cube([wall_t + 2, usb_w, usb_h]);
        
    dc_y_center = uno_y + 7.5;
    dc_w = 11.5;
    dc_h = 12.5;
    dc_z = standoff_h + 1.6;
    
    translate([-wall_t - 1, dc_y_center - dc_w/2, dc_z])
        cube([wall_t + 2, dc_w, dc_h]);
}

// On Panel Anahtar Yuvasi
module power_switch_cutout() {
    sw_x = 150.0;
    sw_z = 14.0;
    
    if (switch_type == "mini_rocker") {
        translate([sw_x, -wall_t - 1, sw_z])
            cube([13.8, wall_t + 2, 9.2]);
    } else if (switch_type == "rocker") {
        translate([sw_x, -wall_t - 1, sw_z - 2])
            cube([19.8, wall_t + 2, 13.2]);
    } else {
        translate([sw_x + 5, -wall_t - 1, sw_z + 4])
            rotate([-90, 0, 0])
                cylinder(h=wall_t + 2, d=6.5);
    }
}

// Arka Panel Servo Kablo Cikis Yuvasi (Acik U-Kanal)
module rear_servo_cable_slot() {
    slot_w = 26.0;
    slot_h = 12.0;
    translate([35.0, inner_d - 1, inner_h - slot_h])
        cube([slot_w, wall_t + 2, slot_h + 2]);
}

// XL4016 Alt Taban Sogutma Izgaralari (Yeni XL4016 konumuna gore)
module bottom_cooling_vents() {
    vent_x_start = xl_x + 8.0;
    vent_y_start = xl_y + 8.0;
    for (i = [0 : 5]) {
        translate([vent_x_start + i * 8.0, vent_y_start, -floor_t - 1])
            rounded_box_3d(3.5, 30.0, floor_t + 2, 1.5);
    }
}

// Yan Duvar Petek Oyma Modulu
module wall_honeycomb_cutout(pw, ph, depth=wall_hex_depth, hex_r=wall_hex_r, rib=wall_hex_rib, cr=2.5) {
    linear_extrude(height = depth + 0.5) {
        intersection() {
            rounded_rect_2d(pw, ph, cr);
            hex_grid_2d(pw, ph, hex_r, rib);
        }
    }
}

// 4 Duvara Petek Panellerinin Yerlesimi (Port ve Anahtarlara Asla Degmez)
module side_wall_honeycomb_cutouts() {
    z_center = (inner_h - floor_t) / 2;
    
    // 1. Sag Duvar Paneli (Tamamen bos ve acik alan)
    translate([inner_w + wall_t - wall_hex_depth, inner_d / 2, z_center])
        rotate([0, 90, 0])
            rotate([0, 0, 90])
                wall_honeycomb_cutout(115.0, 22.0);
                
    // 2. On Duvar Paneli (Anahtar harici alan: X=20 ile X=125 arasi)
    translate([70.0, -wall_t + wall_hex_depth, z_center])
        rotate([90, 0, 0])
            wall_honeycomb_cutout(92.0, 20.0);
            
    // 3. Sol Duvar Paneli (USB ve DC portlari arkasi: Y=68 ile Y=140 arasi)
    translate([-wall_t + wall_hex_depth, 104.0, z_center])
        rotate([0, -90, 0])
            rotate([0, 0, -90])
                wall_honeycomb_cutout(64.0, 20.0);
                
    // 4. Arka Duvar Paneli (Servo kablo cikisi yani: X=75 ile X=170 arasi)
    translate([122.0, inner_d + wall_t - wall_hex_depth, z_center])
        rotate([-90, 0, 0])
            wall_honeycomb_cutout(86.0, 20.0);
}

// ====================================================================
// MODUL: UST KAPAK (TOP LID)
// ====================================================================
module top_lid() {
    lip_thickness = 1.6;
    
    difference() {
        union() {
            // 1. Ana kapak plakasi (3.0mm kalinlik - Dis kose radius'u corner_r)
            translate([-wall_t, -wall_t, 0])
                rounded_box_3d(outer_w, outer_d, lid_t, corner_r);
            
            // 2. Kutu icine gecen kilitleme kenarlari (Erkek-Disi Gecme / Yanal Kilit)
            translate([11.0, lip_clearance, -lip_h])
                cube([inner_w - 22.0, lip_thickness, lip_h]);
                
            translate([11.0, inner_d - lip_clearance - lip_thickness, -lip_h])
                cube([inner_w - 22.0, lip_thickness, lip_h]);
                
            translate([lip_clearance, 11.0, -lip_h])
                cube([lip_thickness, inner_d - 22.0, lip_h]);
                
            translate([inner_w - lip_clearance - lip_thickness, 11.0, -lip_h])
                cube([lip_thickness, inner_d - 22.0, lip_h]);
        }
        
        // 3. Kapak Alt Yuzeyindeki 5x2 mm Miknatis Yuvalari
        for (p = magnet_positions) {
            translate([p[0], p[1], -0.1])
                cylinder(h=magnet_depth + 0.1, d=magnet_dia);
                
            if (!magnet_blind_lid) {
                translate([p[0], p[1], -1])
                    cylinder(h=lid_t + 2, d=1.8);
            }
        }
        
        // 4. Kapagin Geneline Yayilan Spor Havalandirma Izgarasi
        if (enable_lid_vents) {
            lid_full_ventilation();
        }
    }
}

// Tum Kapaga Yayilan Havalandirma Modulu
module lid_full_ventilation() {
    gw = outer_w - 2 * vent_margin;
    gd = outer_d - 2 * vent_margin;
    
    translate([inner_w/2, inner_d/2, -lip_h - 1]) {
        linear_extrude(lid_t + lip_h + 2) {
            intersection() {
                rounded_rect_2d(gw, gd, 4.0);
                
                if (grill_style == "diagonal") {
                    diagonal_slots_2d(gw, gd, vent_slot_w, vent_rib_w);
                } else if (grill_style == "capsule") {
                    capsule_slots_2d(gw, gd, vent_slot_w, vent_rib_w);
                } else {
                    hex_grid_2d(gw, gd, 3.4, 1.4);
                }
            }
        }
    }
}

// 45 Derece Capraz Spor Yariklar
module diagonal_slots_2d(gw, gd, slot_w, rib_w) {
    step = slot_w + rib_w;
    diag_span = sqrt(gw*gw + gd*gd);
    num_slots = floor(diag_span / step) + 2;
    
    for (i = [-num_slots : num_slots]) {
        rotate([0, 0, 45])
            translate([i * step, 0])
                hull() {
                    translate([0, -diag_span]) circle(d=slot_w);
                    translate([0,  diag_span]) circle(d=slot_w);
                }
    }
}

// Tugla Duzeni Kapsul Izgara
module capsule_slots_2d(gw, gd, slot_w, rib_w) {
    slot_len = 24.0;
    step_x = slot_len + 6.0;
    step_y = slot_w + rib_w;
    nx = floor(gw / step_x) + 2;
    ny = floor(gd / step_y) + 2;
    
    for (row = [-ny : ny]) {
        y = row * step_y;
        x_offset = (abs(row) % 2 == 1) ? step_x / 2 : 0;
        for (col = [-nx : nx]) {
            x = col * step_x + x_offset;
            hull() {
                translate([x - slot_len/2 + slot_w/2, y]) circle(d=slot_w);
                translate([x + slot_len/2 - slot_w/2, y]) circle(d=slot_w);
            }
        }
    }
}

// Altigen Petek Deseni
module hex_grid_2d(gw, gd, hex_r, wall) {
    dx = hex_r * sqrt(3) + wall;
    dy = (hex_r * 1.5) + (wall * sqrt(3)/2);
    nx = floor(gw / dx) + 2;
    ny = floor(gd / dy) + 2;
    for (row = [-ny : ny]) {
        y_pos = row * dy;
        x_offset = (abs(row) % 2 == 1) ? dx/2 : 0;
        for (col = [-nx : nx]) {
            x_pos = col * dx + x_offset;
            translate([x_pos, y_pos])
                circle(r=hex_r, $fn=6);
        }
    }
}

// ====================================================================
// BILESENLERIN GORSEL ONIZLEMESI (COMPONENTS 3D PREVIEW)
// ====================================================================
module preview_components() {
    translate([uno_x, uno_y, standoff_h]) {
        color([0.1, 0.5, 0.8, 0.8]) cube([uno_w, uno_d, 1.6]);
        color([0.8, 0.8, 0.8]) translate([-2, 37.5 - 6, 1.6]) cube([16, 12, 11]);
        color([0.2, 0.2, 0.2]) translate([-2, 7.5 - 4.5, 1.6]) cube([14, 9, 11]);
    }
    translate([pca_x, pca_y, standoff_h]) {
        color([0.1, 0.3, 0.7, 0.8]) cube([pca_w, pca_d, 1.6]);
        color([0.9, 0.8, 0.2]) translate([10, 2, 1.6]) cube([48, 12, 9]);
    }
    translate([mos_x, mos_y, standoff_h]) {
        color([0.2, 0.3, 0.6, 0.8]) cube([mos_w, mos_d, 1.6]);
        color([0.2, 0.4, 0.9]) {
            translate([2, 2, 1.6]) cube([8, 25, 12]);
            translate([mos_w - 10, 2, 1.6]) cube([8, 25, 12]);
        }
    }
    translate([xl_x, xl_y, standoff_h]) {
        color([0.1, 0.6, 0.3, 0.8]) cube([xl_w, xl_d, 1.6]);
        color([0.15, 0.15, 0.15]) {
            translate([0, 0, 1.6]) cube([xl_w, 15, 18.4]);
            translate([0, xl_d - 15, 1.6]) cube([xl_w, 15, 18.4]);
        }
        color([0.8, 0.4, 0.1]) translate([xl_w/2, xl_d/2, 1.6 + 8]) rotate([90, 0, 0]) cylinder(h=14, r=8, center=true);
    }
    translate([bat_x, bat_y, 0]) {
        color([0.1, 0.1, 0.1, 0.9]) cube([bat_w, bat_d, 19]);
        color([0.2, 0.8, 0.2]) {
            translate([4, 11, 9.5]) rotate([0, 90, 0]) cylinder(h=68, d=18);
            translate([4, 30.5, 9.5]) rotate([0, 90, 0]) cylinder(h=68, d=18);
        }
    }
    for (p = magnet_positions) {
        color([0.85, 0.85, 0.9, 0.95]) translate([p[0], p[1], inner_h - 2.0]) cylinder(h=2.0, d=5.0);
    }
}

// ====================================================================
// ANA CIZIM SECICI (MAIN RENDER LOGIC)
// ====================================================================
if (part == "bottom") {
    bottom_box();
}
else if (part == "lid") {
    rotate([180, 0, 0])
        translate([0, 0, -lid_t])
            top_lid();
}
else if (part == "all") {
    bottom_box();
    translate([0, outer_d + 12, lid_t])
        rotate([180, 0, 0])
            top_lid();
}
else if (part == "assembled") {
    bottom_box();
    translate([0, 0, inner_h])
        top_lid();
}
else if (part == "cutaway") {
    difference() {
        union() {
            bottom_box();
            translate([0, 0, inner_h])
                color([0.9, 0.9, 0.9, 0.5])
                    top_lid();
            preview_components();
        }
        translate([-wall_t - 5, -wall_t - 5, -floor_t - 5])
            cube([inner_w/2 + wall_t + 5, inner_d/2 + wall_t + 5, total_h + lid_t + 20]);
    }
}
else if (part == "preview_internals") {
    %bottom_box();
    preview_components();
}
