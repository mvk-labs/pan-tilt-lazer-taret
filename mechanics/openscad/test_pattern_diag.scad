=32;
w = 160; d = 125; h = 3;
// Option 1: 45 degree diagonal slots
module diag_slots() {
    intersection() {
        square([w, d], center=true);
        union() {
            for (i = [-35 : 35]) {
                rotate([0, 0, 45])
                    translate([i * 7, 0])
                        hull() {
                            translate([0, -120]) circle(d=3.5);
                            translate([0, 120]) circle(d=3.5);
                        }
            }
        }
    }
}
linear_extrude(h) difference() {
    square([w+20, d+20], center=true);
    diag_slots();
}
