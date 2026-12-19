function LazerTaret_AkisDiyagrami()
% =========================================================================
% Lazer Taret Sistemi — Akis Diyagrami (Sekil 3.12)
% MATLAB R2025b'de F5 (Run) ile calistirarak figur penceresinde acabilir,
% kutu/metin/ok koordinatlarini duzenleyebilir veya .fig dosyasini acabilirsiniz.
% =========================================================================

fig = figure('Name', 'Lazer Taret Akis Diyagrami (Sekil 3.12)', ...
    'NumberTitle', 'off', 'Visible', 'on', 'Color', 'w', ...
    'Units', 'pixels', 'Position', [80, 60, 1440, 960]);
ax = axes(fig, 'Position', [0.01 0.01 0.98 0.98]);
axis(ax, [0 150 0 108]);
axis(ax, 'off');
hold(ax, 'on');

% --- Kulvar (Lane) Cerceveleri ---
rectangle(ax, 'Position', [3, 4, 84, 100], 'Curvature', 0.02, ...
    'FaceColor', [0.96 0.98 1.0], 'EdgeColor', [0.15 0.35 0.62], 'LineWidth', 1.6);
rectangle(ax, 'Position', [3, 98.5, 84, 5.5], 'Curvature', 0.02, ...
    'FaceColor', [0.10 0.24 0.44], 'EdgeColor', 'none');
text(ax, 45, 101.2, 'ÜST SEVİYE YAZILIM — PC (Python / YOLO11n-Pose + BoT-SORT)', ...
    'Color', 'w', 'FontSize', 11.5, 'FontWeight', 'bold', 'FontName', 'Segoe UI', ...
    'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle');

rectangle(ax, 'Position', [92, 4, 55, 100], 'Curvature', 0.02, ...
    'FaceColor', [0.95 0.99 0.97], 'EdgeColor', [0.12 0.48 0.34], 'LineWidth', 1.6);
rectangle(ax, 'Position', [92, 98.5, 55, 5.5], 'Curvature', 0.02, ...
    'FaceColor', [0.08 0.38 0.27], 'EdgeColor', 'none');
text(ax, 119.5, 101.2, 'ALT SEVİYE FIRMWARE — Arduino Uno', ...
    'Color', 'w', 'FontSize', 11.5, 'FontWeight', 'bold', 'FontName', 'Segoe UI', ...
    'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle');

% --- PC Katmani Kutulari ---
drawCapsule(ax, 34, 93, 24, 4.4, 'BAŞLA', [0.10 0.24 0.44]);
drawBox(ax, 34, 83, 50, 7.6, 'Başlatma ve Donanım Bağlantısı', 'config.json + YOLO11n-Pose • ArcFace • Seri Port', 'w', [0.22 0.42 0.68]);
drawBox(ax, 34, 71.5, 50, 7.6, 'Algılama, Takip ve Asenkron Kimlik', 'YOLO11n-Pose (17 eklem) • BoT-SORT GMC • YuNet+ArcFace', 'w', [0.22 0.42 0.68]);
drawBox(ax, 34, 60, 50, 7.6, 'Tehdit Analizi & Karar Motoru', '0–100 risk • %28 histerezis • ADMIN/ANALİZ/TEHDİT', 'w', [0.22 0.42 0.68]);
drawDiamond(ax, 34, 47.5, 28, 9.2, 'Hedef var mı?', [1.0 0.96 0.85], [0.78 0.50 0.08]);

% EVET Kolu
drawBox(ax, 22, 35.5, 34, 7.2, 'Paralaks & Gecikme Telafisi', 'Dinamik ofset (EMA) • Servo(ts - 60ms)', 'w', [0.16 0.48 0.34]);
drawBox(ax, 22, 24.8, 34, 7.2, 'Mutlak Açı + Alfa-Beta Öngörü', 'θservo +- Δθ • 20 ms ileri kestirim', 'w', [0.16 0.48 0.34]);
drawBox(ax, 22, 14.2, 34, 7.2, 'Komut Gönderimi (30 Hz)', '0,7° ölü bölge • "T pan tilt" & "L" (risk>=50)', 'w', [0.16 0.48 0.34]);

% HAYIR Kolu
drawBox(ax, 64, 34.0, 36, 10.5, 'Hedef Kayıp Zamanlayıcısı', ...
    {'> 0,4 s: Filtre sıfırla + "L 0"', '> 2,5 s: Devriye | > 6,0 s: Home (90°, 45°)'}, ...
    [1.0 0.94 0.94], [0.72 0.22 0.22]);

% Alt HUD Cubugu
drawBox(ax, 45, 6.8, 76, 4.4, ...
    'Canlı Arayüz (HUD) & Keepalive ("K", 300 ms) — Çıkış değilse kare döngüsüne dön', ...
    '', [0.94 0.96 0.99], [0.22 0.42 0.68]);

% --- Arduino Katmani Kutulari ---
drawCapsule(ax, 119.5, 93, 28, 4.4, 'ARDUINO BAŞLA', [0.08 0.38 0.27]);
drawBox(ax, 119.5, 83, 46, 7.6, 'Donanım Başlatma & EEPROM', 'D9 = LOW • PCA9685 (400 kHz) • Home', 'w', [0.14 0.52 0.38]);
drawBox(ax, 119.5, 70, 46, 7.6, 'Seri Komut Okuma (115200 baud)', 'T / L / H / K çöz • lastRxMs güncelle', 'w', [0.14 0.52 0.38]);
drawDiamond(ax, 119.5, 55, 34, 10.5, {'Lazer açık ve', 'iletişim > 1 s?'}, [1.0 0.94 0.94], [0.75 0.20 0.20]);
drawBox(ax, 134, 39.5, 22, 7.0, 'Acil Kesme', 'D9 -> LOW', [1.0 0.92 0.92], [0.78 0.15 0.15]);
drawBox(ax, 119.5, 27, 46, 8.2, '100 Hz Trapez Hız Profili', '150°/s, 600°/s² • Kalibrasyonlu us -> PCA9685', 'w', [0.14 0.52 0.38]);
drawBox(ax, 119.5, 13.5, 46, 8.2, '50 Hz Konum Telemetrisi', 'Gönder: "A pan tilt lazer"', [0.94 0.97 1.0], [0.18 0.42 0.68]);

% --- Oklar ---
drawArrow(ax, [34 34], [90.8 86.8]);
drawArrow(ax, [34 34], [79.2 75.3]);
drawArrow(ax, [34 34], [67.7 63.8]);
drawArrow(ax, [34 34], [56.2 52.1]);

drawArrow(ax, [20 20 20], [47.5 47.5 39.1], [0.10 0.50 0.30], '-', 1.5);
text(ax, 16.0, 49.3, 'EVET', 'Color', [0.10 0.50 0.30], 'FontSize', 8.5, 'FontWeight', 'bold');
drawArrow(ax, [22 22], [31.9 28.4], [0.10 0.50 0.30]);
drawArrow(ax, [22 22], [21.2 17.8], [0.10 0.50 0.30]);
drawArrow(ax, [22 22], [10.6 9.0], [0.10 0.50 0.30]);

drawArrow(ax, [48 64 64], [47.5 47.5 39.3], [0.72 0.20 0.20], '-', 1.5);
text(ax, 54.0, 49.3, 'HAYIR', 'Color', [0.72 0.20 0.20], 'FontSize', 8.5, 'FontWeight', 'bold');
drawArrow(ax, [64 64], [28.7 9.0], [0.72 0.20 0.20]);
drawArrow(ax, [7, 4.5, 4.5, 9], [6.8, 6.8, 71.5, 71.5], [0.22 0.42 0.68], '--', 1.3);

drawArrow(ax, [119.5 119.5], [90.8 86.8], [0.14 0.52 0.38]);
drawArrow(ax, [119.5 119.5], [79.2 73.8], [0.14 0.52 0.38]);
drawArrow(ax, [119.5 119.5], [66.2 60.2], [0.14 0.52 0.38]);

drawArrow(ax, [136.5 139.5 139.5], [55 55 43.0], [0.75 0.18 0.18], '-', 1.5);
text(ax, 138.0, 56.8, 'EVET', 'Color', [0.75 0.18 0.18], 'FontSize', 8.5, 'FontWeight', 'bold');
drawArrow(ax, [134 134 134], [36.0 33.5 31.1], [0.75 0.18 0.18]);

drawArrow(ax, [102.5 99 99 106], [55 55 27 27], [0.10 0.50 0.30], '-', 1.5);
text(ax, 96.5, 56.8, 'HAYIR', 'Color', [0.10 0.50 0.30], 'FontSize', 8.5, 'FontWeight', 'bold');

drawArrow(ax, [119.5 119.5], [22.9 17.6], [0.14 0.52 0.38]);
drawArrow(ax, [142.5, 145.5, 145.5, 142.5], [13.5, 13.5, 70, 70], [0.14 0.52 0.38], '--', 1.3);

drawArrow(ax, [83, 89.5, 89.5, 96.5], [6.8, 6.8, 70, 70], [0.12 0.38 0.65], '--', 1.6);
text(ax, 89.5, 58, {'UART 30 Hz', '(T / L / K)'}, 'Color', [0.12 0.38 0.65], ...
    'FontSize', 8.0, 'FontWeight', 'bold', 'BackgroundColor', 'w', 'HorizontalAlignment', 'center');

drawArrow(ax, [96.5, 88, 88, 42.5, 42.5, 39], [13.5, 13.5, 19.5, 19.5, 35.5, 35.5], [0.10 0.45 0.32], '--', 1.6);
text(ax, 66, 21.3, '50 Hz Telemetri ("A pan tilt")', 'Color', [0.10 0.45 0.32], ...
    'FontSize', 8.0, 'FontWeight', 'bold', 'BackgroundColor', 'w', 'HorizontalAlignment', 'center');

end

function drawBox(ax, cx, cy, w, h, titleTxt, subTxt, fc, ec)
    rectangle(ax, 'Position', [cx - w/2, cy - h/2, w, h], 'Curvature', 0.08, 'FaceColor', fc, 'EdgeColor', ec, 'LineWidth', 1.4);
    if isempty(subTxt)
        text(ax, cx, cy, titleTxt, 'Color', [0.08 0.12 0.20], 'FontSize', 9.5, 'FontWeight', 'bold', 'FontName', 'Segoe UI', 'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle');
    else
        text(ax, cx, cy + h*0.20, titleTxt, 'Color', [0.08 0.12 0.20], 'FontSize', 9.3, 'FontWeight', 'bold', 'FontName', 'Segoe UI', 'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle');
        text(ax, cx, cy - h*0.18, subTxt, 'Color', [0.28 0.34 0.42], 'FontSize', 8.0, 'FontName', 'Segoe UI', 'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle');
    end
end

function drawCapsule(ax, cx, cy, w, h, txt, fc)
    rectangle(ax, 'Position', [cx - w/2, cy - h/2, w, h], 'Curvature', [1 1], 'FaceColor', fc, 'EdgeColor', 'none');
    text(ax, cx, cy, txt, 'Color', 'w', 'FontSize', 9.5, 'FontWeight', 'bold', 'FontName', 'Segoe UI', 'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle');
end

function drawDiamond(ax, cx, cy, w, h, txt, fc, ec)
    px = [cx, cx + w/2, cx, cx - w/2];
    py = [cy + h/2, cy, cy - h/2, cy];
    patch(ax, px, py, fc, 'EdgeColor', ec, 'LineWidth', 1.5);
    text(ax, cx, cy, txt, 'Color', [0.15 0.10 0.02], 'FontSize', 8.8, 'FontWeight', 'bold', 'FontName', 'Segoe UI', 'HorizontalAlignment', 'center', 'VerticalAlignment', 'middle');
end

function drawArrow(ax, xs, ys, col, ls, lw)
    if nargin < 4, col = [0.20 0.32 0.50]; end
    if nargin < 5, ls = '-'; end
    if nargin < 6, lw = 1.4; end
    plot(ax, xs, ys, 'Color', col, 'LineStyle', ls, 'LineWidth', lw);
    x1 = xs(end-1); y1 = ys(end-1);
    x2 = xs(end);   y2 = ys(end);
    dx = x2 - x1; dy = y2 - y1;
    L = hypot(dx, dy);
    if L > 0
        ux = dx / L; uy = dy / L;
        ah = 1.6; aw = 0.9;
        px = [x2, x2 - ah*ux + aw*uy, x2 - ah*ux - aw*uy];
        py = [y2, y2 - ah*uy - aw*ux, y2 - ah*uy + aw*ux];
        patch(ax, px, py, col, 'EdgeColor', 'none');
    end
end
