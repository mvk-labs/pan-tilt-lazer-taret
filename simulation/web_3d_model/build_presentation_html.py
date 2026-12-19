# -*- coding: utf-8 -*-
"""Builds standalone offline 60-FPS WebGL 3D Presentation Studio (PanTilt_3D_Sunum.html)
with:
  - Exact 36,690-triangle CAD scene (Pan-Tilt Turret + Rear Control Box + 5 Electronic Modules + 45° Louvered Lid)
  - Smooth animated 3-state Control Box Lid (Kapalı / Havada / Gizli) with zero Z-fighting
  - Direct 3D Raycast Click-to-Inspect on every electronic module inside the Rear Control Box + Turret
  - Interactive Rear Power Switch (toggles glowing 3D board LEDs, laser, and turret power!)
  - Floating Turkish Technical Inspector Card with live voltage/status readouts
"""

import base64
import os

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
JSON_PATH = os.path.join(OUT_DIR, "webgl_scene_data.json")
ATLAS_PATH = os.path.join(OUT_DIR, "pcb_labels_atlas.png")
HTML_PATH = os.path.join(OUT_DIR, "PanTilt_3D_Sunum.html")

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
<meta name="mobile-web-app-capable" content="yes" />
<title>Pan-Tilt Lazer Taret &amp; Kontrol Kutusu — 3D İnteraktif Sunum Stüdyosu</title>
<style>
  :root {
    --bg: #0e1117;
    --panel: rgba(20, 24, 33, 0.92);
    --panel-border: rgba(255, 255, 255, 0.11);
    --text: #eef2f8;
    --muted: #9aa5b8;
    --accent: #e11d62;
    --accent2: #38bdf8;
    --ok: #22c55e;
    --warn: #f59e0b;
    --btn: rgba(255, 255, 255, 0.06);
    --btn-hover: rgba(255, 255, 255, 0.15);
  }
  body.light {
    --bg: #edf1f7;
    --panel: rgba(255, 255, 255, 0.93);
    --panel-border: rgba(15, 23, 42, 0.13);
    --text: #0f172a;
    --muted: #475569;
    --btn: rgba(15, 23, 42, 0.06);
    --btn-hover: rgba(15, 23, 42, 0.12);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { width: 100%; height: 100%; overflow: hidden; background: var(--bg); color: var(--text); font-family: "Segoe UI", system-ui, -apple-system, sans-serif; }
  #glcanvas { display: block; width: 100%; height: 100%; cursor: grab; touch-action: none; }
  #glcanvas:active { cursor: grabbing; }

  .hud-top {
    position: fixed; top: 16px; left: 16px; z-index: 10;
    background: var(--panel); border: 1px solid var(--panel-border);
    backdrop-filter: blur(12px); border-radius: 14px; padding: 12px 16px;
    box-shadow: 0 10px 30px rgba(0,0,0,0.22); max-width: 470px;
  }
  .hud-top h1 { font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .badge { font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 99px; background: var(--accent); color: #fff; text-transform: uppercase; letter-spacing: 0.05em; }
  .badge-pwr { font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: 99px; background: var(--ok); color: #052e16; }
  .badge-pwr.off { background: #475569; color: #e2e8f0; }
  .hud-top p { font-size: 12px; color: var(--muted); margin-top: 3px; }
  .hud-quick { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
  .hud-quick button { padding: 4px 9px; font-size: 11px; }
  #btnShowUiFloat {
    position: fixed; top: 16px; right: 16px; z-index: 20; display: none;
    background: var(--panel); border: 1px solid var(--panel-border);
    backdrop-filter: blur(10px); padding: 7px 12px; border-radius: 10px;
  }
  body.clean-ui .hud-top, body.clean-ui .sidebar, body.clean-ui .hud-bottom, body.clean-ui .inspector-card, body.clean-ui #btnMenuToggle { display: none !important; }
  body.clean-ui #btnShowUiFloat { display: block; }

  /* Mobile & Tablet Responsive Drawer + Touch-Friendly Controls */
  #btnMenuToggle {
    position: fixed; right: 14px; bottom: 14px; z-index: 18;
    background: var(--accent); color: #fff; border: none;
    border-radius: 99px; padding: 10px 16px; font-size: 13px; font-weight: 700;
    box-shadow: 0 8px 24px rgba(225, 29, 98, 0.42); display: none;
  }
  .sidebar.collapsed { transform: translateX(115%); opacity: 0; pointer-events: none; }
  .sidebar { transition: transform 0.22s ease, opacity 0.2s ease; }

  @media (max-width: 900px) {
    #btnMenuToggle { display: block; }
    .hud-top {
      top: max(10px, env(safe-area-inset-top)); left: 10px; right: 10px; max-width: none;
      padding: 9px 12px; border-radius: 12px;
    }
    .hud-top h1 { font-size: 13.5px; flex-wrap: wrap; gap: 5px; }
    .hud-top p { display: none; }
    .hud-quick { margin-top: 6px; }
    .sidebar {
      top: auto; left: 10px; right: 10px; bottom: 62px; width: auto; max-height: 52vh;
      border-radius: 16px; padding: 12px;
    }
    .sidebar.collapsed { transform: translateY(120%); opacity: 0; pointer-events: none; }
    .inspector-card {
      left: 10px; right: 10px; width: auto; bottom: 62px; max-height: 44vh; overflow-y: auto;
    }
    .hud-bottom {
      left: 10px; bottom: 14px; padding: 6px 10px; font-size: 10.5px; gap: 8px;
      max-width: calc(100vw - 155px); flex-wrap: wrap;
    }
    .hud-bottom .desk-only { display: none; }
    button { padding: 8px 8px; font-size: 12px; }
    input[type=range] { height: 22px; }
  }
  @media (min-width: 901px) {
    .hud-bottom .mob-only { display: none; }
  }

  .inspector-card {
    position: fixed; left: 16px; bottom: 56px; z-index: 12; width: 350px;
    background: var(--panel); border: 1px solid rgba(56, 189, 248, 0.45);
    backdrop-filter: blur(14px); border-radius: 14px; padding: 14px 16px;
    box-shadow: 0 14px 36px rgba(0,0,0,0.34); display: none;
  }
  .inspector-card.show { display: block; }
  .ins-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
  .ins-title { font-size: 14px; font-weight: 700; color: var(--accent2); }
  .ins-close { background: none; border: none; color: var(--muted); font-size: 16px; cursor: pointer; padding: 0 4px; }
  .ins-desc { font-size: 12px; line-height: 1.48; color: var(--text); margin-bottom: 8px; }
  .ins-specs { display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 8px; }
  .ins-tag { font-size: 11px; padding: 2px 7px; border-radius: 6px; background: var(--btn); border: 1px solid var(--panel-border); color: var(--muted); font-family: ui-monospace, Consolas, monospace; }
  .ins-actions { display: flex; gap: 6px; flex-wrap: wrap; }

  .sidebar {
    position: fixed; top: 16px; right: 16px; bottom: 16px; width: 320px; z-index: 10;
    background: var(--panel); border: 1px solid var(--panel-border);
    backdrop-filter: blur(14px); border-radius: 16px; padding: 14px;
    box-shadow: 0 14px 40px rgba(0,0,0,0.28);
    display: flex; flex-direction: column; gap: 11px; overflow-y: auto;
  }
  .section { border-bottom: 1px solid var(--panel-border); padding-bottom: 10px; }
  .section:last-child { border-bottom: none; padding-bottom: 0; }
  .sec-title { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.07em; color: var(--muted); margin-bottom: 7px; display: flex; justify-content: space-between; align-items: center; }

  .slider-row { margin-bottom: 8px; }
  .slider-row:last-child { margin-bottom: 0; }
  .slider-lbl { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 3px; }
  .slider-val { font-family: ui-monospace, Consolas, monospace; font-weight: 600; color: var(--accent2); }
  input[type=range] { width: 100%; accent-color: var(--accent); cursor: pointer; height: 5px; }

  .btn-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; }
  .btn-grid-2 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 5px; }
  button {
    border: 1px solid var(--panel-border); background: var(--btn); color: var(--text);
    border-radius: 8px; padding: 6.5px 7px; font-size: 11.5px; font-weight: 600;
    cursor: pointer; transition: all 0.14s ease;
  }
  button:hover { background: var(--btn-hover); transform: translateY(-1px); }
  button.active { background: var(--accent); color: #fff; border-color: transparent; }
  button.active-blue { background: #0284c7; color: #fff; border-color: transparent; }
  button.active-green { background: #16a34a; color: #fff; border-color: transparent; }

  .bom-list { display: flex; flex-direction: column; gap: 2.5px; max-height: 205px; overflow-y: auto; padding-right: 2px; }
  .bom-item {
    display: flex; align-items: center; gap: 8px; padding: 4.5px 7px; border-radius: 7px;
    font-size: 11.5px; cursor: pointer; border: 1px solid transparent; transition: 0.12s;
  }
  .bom-item:hover { background: var(--btn-hover); }
  .bom-item.selected { background: rgba(56, 189, 248, 0.16); border-color: rgba(56, 189, 248, 0.45); color: var(--accent2); font-weight: 600; }
  .bom-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

  .hud-bottom {
    position: fixed; bottom: 16px; left: 16px; z-index: 10;
    background: var(--panel); border: 1px solid var(--panel-border);
    backdrop-filter: blur(10px); border-radius: 10px; padding: 7px 12px;
    font-size: 11.5px; color: var(--muted); display: flex; gap: 12px; align-items: center;
  }
  .hud-bottom b { color: var(--text); }

  #pinOverlay { position: fixed; inset: 0; pointer-events: none; z-index: 8; overflow: hidden; }
  .pin-tag {
    position: absolute; transform: translate(-50%, -100%);
    background: rgba(15, 23, 42, 0.88); color: #f8fafc;
    border: 1px solid rgba(56, 189, 248, 0.65); border-radius: 6px;
    padding: 2px 6px; font-size: 10.5px; font-weight: 700; white-space: nowrap;
    font-family: ui-monospace, Consolas, monospace;
    box-shadow: 0 4px 12px rgba(0,0,0,0.35);
  }
  .pin-tag.pwr { border-color: rgba(250, 204, 21, 0.8); color: #fef08a; }
  .pin-tag.sig { border-color: rgba(74, 222, 128, 0.8); color: #bbf7d0; }
  .pin-tag.lzr { border-color: rgba(248, 113, 113, 0.85); color: #fecaca; }
</style>
</head>
<body>
<canvas id="glcanvas"></canvas>
<div id="pinOverlay"></div>

<div class="hud-top">
  <h1>Pan-Tilt Lazer Taret &amp; Kontrol Kutusu <span class="badge">CAD 1:1</span> <span id="pwrBadge" class="badge-pwr">GÜÇ AÇIK • 8.2V</span></h1>
  <p>Kutu içindeki kartlara, pillere, anahtara veya kapağa <b>doğrudan 3B üzerinde tıklayarak</b> inceleyin.</p>
  <div class="hud-quick">
    <button id="btnPinsTop">🏷 Pin Yazıları: KAPALI</button>
    <button id="btnCleanUi">👁 Panelleri Gizle</button>
  </div>
</div>
<button id="btnShowUiFloat">👁 Panelleri Göster</button>

<div class="inspector-card" id="inspectorCard">
  <div class="ins-head">
    <span class="ins-title" id="insTitle">Modül</span>
    <button class="ins-close" id="insClose">✕</button>
  </div>
  <div class="ins-desc" id="insDesc"></div>
  <div class="ins-specs" id="insSpecs"></div>
  <div class="ins-actions" id="insActions"></div>
</div>

<div class="sidebar">
  <div class="section">
    <div class="sec-title">Arka Kontrol Kutusu (Tıklamalı)</div>
    <div class="btn-grid-2" style="margin-bottom:6px;">
      <button id="btnPower" class="active-green">⏻ Sistem Gücü: AÇIK</button>
      <button id="btnLid" class="active-blue">◫ Kapak: Kapalı</button>
    </div>
    <div class="btn-grid">
      <button data-mod="arduino">Arduino Uno</button>
      <button data-mod="pca9685">PCA9685</button>
      <button data-mod="mosfet">MOSFET</button>
      <button data-mod="battery">2× 18650 Pil</button>
      <button data-mod="buck">XL4016 Buck</button>
      <button data-mod="switch">Güç Anahtarı</button>
    </div>
  </div>

  <div class="section">
    <div class="sec-title">Kinematik Kontrol <span>2-DOF</span></div>
    <div class="slider-row">
      <div class="slider-lbl"><span>Pan (Yatay Eksen)</span><span class="slider-val" id="valPan">0°</span></div>
      <input type="range" id="slPan" min="-90" max="90" value="0" step="1" />
    </div>
    <div class="slider-row">
      <div class="slider-lbl"><span>Tilt (Dikey Eksen)</span><span class="slider-val" id="valTilt">+26°</span></div>
      <input type="range" id="slTilt" min="-32" max="62" value="26" step="1" />
    </div>
    <div class="slider-row">
      <div class="slider-lbl"><span>Patlatılmış Görünüm</span><span class="slider-val" id="valExp">0%</span></div>
      <input type="range" id="slExp" min="0" max="100" value="0" step="1" />
    </div>
  </div>

  <div class="section">
    <div class="sec-title">Sunum Modları</div>
    <div class="btn-grid-2">
      <button id="btnDemo">▶ Hedef Takip</button>
      <button id="btnLaser" class="active">● Lazer Işını</button>
      <button id="btnPins">🏷 Pin Yazıları: KAPALI</button>
      <button id="btnTurntable">⟳ 360° Döndür</button>
      <button id="btnWire">▦ Tel Kafes</button>
      <button id="btnTheme">☀ Açık Stüdyo</button>
      <button id="btnReset" style="grid-column: span 2;">↺ Görünümü Sıfırla</button>
    </div>
  </div>

  <div class="section">
    <div class="sec-title">Kamera Açıları</div>
    <div class="btn-grid">
      <button data-cam="iso">Komple</button>
      <button data-cam="box">Kutu İçi</button>
      <button data-cam="front">Ön</button>
      <button data-cam="side">Yan</button>
      <button data-cam="rear">Arka</button>
      <button data-cam="close">Lazer/Kam</button>
    </div>
  </div>

  <div class="section" style="flex:1; min-height:0;">
    <div class="sec-title">Parça Listesi (BOM) <span id="bomClear" style="cursor:pointer;color:var(--accent2);display:none;">Temizle</span></div>
    <div class="bom-list" id="bomList"></div>
  </div>
</div>

<div class="hud-bottom">
  <span class="desk-only"><b>Tıkla:</b> Parça / Anahtar Seç</span>
  <span class="desk-only"><b>Sürükle:</b> Döndür</span>
  <span class="desk-only"><b>Tekerlek:</b> Zoom</span>
  <span class="mob-only"><b>1 Parmak:</b> Döndür/Seç</span>
  <span class="mob-only"><b>2 Parmak:</b> Zoom/Kaydır</span>
  <span id="triInfo"></span>
</div>
<button id="btnMenuToggle">⚙ Kontroller</button>

<script>
const SCENE_DATA = __SCENE_JSON__;
const ATLAS_DATA_URI = "__ATLAS_URI__";

// 3D Floating Pinout Callouts (real hardware pinout from lazer_taret.ino!)
const PIN_CALLOUTS = [
  { pos: [-96, -224, 18], txt: 'USB-B (PC 115200)', cls: 'sig', eZ: 22 },
  { pos: [-54, -212, 16], txt: 'D9 → MOSFET PWM', cls: 'lzr', eZ: 22 },
  { pos: [-40, -258, 16], txt: 'A4(SDA) / A5(SCL) → I2C', cls: 'sig', eZ: 22 },
  { pos: [-78, -175, 16], txt: 'CH0:PAN | CH1:TILT', cls: 'sig', eZ: 28 },
  { pos: [-56, -190, 18], txt: 'PCA9685 V+(5V) / GND', cls: 'pwr', eZ: 28 },
  { pos: [-42, -142, 18], txt: 'MOSFET OUT± → LAZER', cls: 'lzr', eZ: 32 },
  { pos: [14,  -234, 19], txt: 'IN+ 8.2V → OUT+ 5.0V', cls: 'pwr', eZ: 24 },
  { pos: [72,  -234, 18], txt: 'V-ADJ / I-ADJ', cls: 'pwr', eZ: 24 },
  { pos: [44,  -172, 24], txt: '2× ORION 18650 (8.2V)', cls: 'pwr', eZ: 30 },
  { pos: [62,  -281, 27], txt: 'KCD1 GÜÇ ANAHTARI', cls: 'pwr', eZ: 24 },
];

// =========================================================================
// INTERACTIVE MODULE METADATA & 3D CLICKABLE HITBOXES (IN WORLD mm)
// =========================================================================
const MODULE_INFO = {
  arduino: {
    partMatch: 'Arduino Uno',
    title: 'Arduino Uno R3 (Ana Kontrolcü)',
    desc: 'Bilgisayardaki YOLO11n-Pose + BoT-SORT takip yazılımından USB seri port (115200 baud) ile Pan/Tilt açı ve lazer komutlarını alır. I2C (A4/A5) hattından PCA9685 servo sürücüyü ve dijital pin üzerinden MOSFET lazer modülünü yönetir.',
    specs: ['MCU: ATmega328P', 'Bağlantı: USB-B 115200', 'I2C: A4(SDA)/A5(SCL)', 'Besleme: 5V USB / Vin'],
    cam: { azim: 158, elev: 52, dist: 230, target: [-56, -234, 18] },
    boxMin: [-96, -264, 5], boxMax: [-25, -208, 22],
  },
  pca9685: {
    partMatch: 'PCA9685',
    title: 'PCA9685 16-Kanal 12-Bit PWM Sürücü',
    desc: 'Arduino’nun I2C hattından aldığı komutları 50 Hz yüksek çözünürlüklü donanımsal PWM sinyallerine çevirir. 2 adet DS3225 25Kg dijital servoyu 1000µF filtre kondansatörü ile titreşimsiz sürer.',
    specs: ['Kanal: 16-Ch (Pan+Tilt)', 'Çözünürlük: 12-Bit PWM', 'Servo Güç: 5.0V (V+)', 'Kapasitör: 1000µF'],
    cam: { azim: 162, elev: 54, dist: 215, target: [-56, -182, 18] },
    boxMin: [-90, -196, 5], boxMax: [-25, -168, 22],
  },
  mosfet: {
    partMatch: 'MOSFET',
    title: 'Çift MOSFET Lazer PWM Sürücü',
    desc: 'Arduino’dan gelen düşük akımlı tetik/PWM sinyali ile taret üstündeki 12 mm odaklanabilir lazer modülünün gücünü güvenli ve hızlı biçimde anahtarlar.',
    specs: ['Tip: Dual Power MOSFET', 'Kontrol: TTL / PWM', 'Klemens: 2× 2-Pin Mavi', 'Yük: 12mm Lazer Diyot'],
    cam: { azim: 160, elev: 52, dist: 205, target: [-56, -142, 18] },
    boxMin: [-75, -155, 5], boxMax: [-37, -129, 22],
    action: 'laser',
  },
  battery: {
    partMatch: 'Orion 18650',
    title: '2× Orion 18650 3.7V Li-Ion Pil Paketi (2S)',
    desc: 'Seri bağlı 2 adet şarj edilebilir Orion 18650 hücre (7.4V nominal / 8.4V tam şarj) ile yüksek torklu 25Kg servolar ve lazer için taşınabilir yüksek akım kaynağı sağlar.',
    specs: ['Dizilim: 2S1P (7.4V–8.4V)', 'Hücre: 2× Orion 18650', 'Bağlantı: Anahtar → XL4016'],
    cam: { azim: -158, elev: 52, dist: 235, target: [44, -172, 18] },
    boxMin: [4, -194, 3], boxMax: [84, -150, 26],
  },
  buck: {
    partMatch: 'XL4016',
    title: 'XL4016 300W 9A DC-DC Buck Konvertör',
    desc: '2S pil paketinden gelen 7.4V–8.4V gerilimi çift soğutuculu ve bakır toroid bobinli yüksek verimli devreyle DS3225 servolar ve lazer hattı için kararlı 5.0V yüksek akıma düşürür.',
    specs: ['Giriş: 7.4V–8.4V (2S)', 'Çıkış: 5.0V Regüle (Max 9A)', 'Bobin: Bakır Toroid', 'Ayar: 2× Mavi Trimpot'],
    cam: { azim: -155, elev: 52, dist: 235, target: [42, -234, 18] },
    boxMin: [8, -260, 5], boxMax: [76, -208, 30],
  },
  switch: {
    partMatch: 'XL4016',
    title: 'KCD1 Ana Güç Anahtarı (Rocker Switch)',
    desc: 'Pil paketi ile XL4016 güç katı arasına seri bağlı mekanik anahtar. Tıklayarak sistemin ana gücünü canlı olarak açıp kapatabilirsiniz.',
    specs: ['Konum: Arka Sağ Duvar', 'Tip: KCD1 SPST Rocker', 'Akım Kapasitesi: 10A'],
    cam: { azim: 172, elev: 24, dist: 210, target: [62, -278, 22] },
    boxMin: [50, -288, 10], boxMax: [74, -262, 32],
    action: 'power',
  },
  lid: {
    partMatch: 'Havalandırmalı Üst Kapak',
    title: '45° Diyagonal Havalandırmalı Üst Kapak',
    desc: '4 köşedeki neodimyum mıknatıslarla kutuya oturan 3B baskı üst kapak. 45° kanalları XL4016 soğutucuları için sürekli hava akışı sağlar.',
    specs: ['Ölçü: 200 × 160 × 3.5 mm', 'Sabitleme: 4× Neodimyum Mıknatıs', 'Kanal Açısı: 45°'],
    action: 'lid',
  }
};

// =========================================================================
// ZERO-DEPENDENCY 60 FPS PBR WEBGL ENGINE
// =========================================================================
const canvas = document.getElementById('glcanvas');
const gl = canvas.getContext('webgl', { antialias: true, alpha: false, preserveDrawingBuffer: true });
if (!gl) { document.body.innerHTML = '<div style="padding:40px">WebGL desteklenmiyor.</div>'; throw new Error('No WebGL'); }

const VS_SRC = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
attribute vec3 aPos;
attribute vec3 aNor;
attribute vec2 aUv;
uniform mat4 uModel;
uniform mat4 uViewProj;
uniform mat3 uNormalMat;
varying vec3 vWorldPos;
varying vec3 vNormal;
varying vec2 vUv;
void main() {
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  vec3 tn = uNormalMat * aNor;
  float nl = length(tn);
  vNormal = (nl > 1e-5) ? (tn / nl) : vec3(0.0, 0.0, 1.0);
  vUv = aUv;
  gl_Position = uViewProj * wp;
}`;

const FS_SRC = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec3 vWorldPos;
varying vec3 vNormal;
varying vec2 vUv;
uniform vec3 uCamPos;
uniform vec3 uBaseColor;
uniform sampler2D uTex;
uniform float uUseTex;
uniform float uMetallic;
uniform float uRoughness;
uniform float uHighlight;
uniform float uDim;
uniform float uUnlit;
uniform float uAlpha;

float safePow(float x, float e) {
  return (x > 0.0005) ? pow(x, e) : 0.0;
}

void main() {
  if (uUnlit > 0.5) {
    gl_FragColor = vec4(uBaseColor, uAlpha);
    return;
  }
  float nLen = length(vNormal);
  vec3 N = (nLen > 1e-5) ? (vNormal / nLen) : vec3(0.0, 0.0, 1.0);
  // Scale world delta by 0.01 before normalize so mediump (fp16 max 65504) NEVER overflows!
  vec3 dCam = (uCamPos - vWorldPos) * 0.01;
  float vLen = length(dCam);
  vec3 V = (vLen > 1e-5) ? (dCam / vLen) : vec3(0.0, 0.0, 1.0);
  if (dot(N, V) < 0.0) N = -N;

  vec3 L1 = normalize(vec3(0.45, 0.42, 0.78));   // Key top-front-right
  vec3 L2 = normalize(vec3(-0.72, 0.50, 0.48));  // Cool fill left-front
  vec3 L3 = normalize(vec3(-0.22, -0.75, 0.62)); // Rear rim/fill

  float diff1 = max(dot(N, L1), 0.0);
  float diff2 = max(dot(N, L2), 0.0);
  float diff3 = max(dot(N, L3), 0.0);
  float camFill = max(dot(N, V), 0.0);
  float hemi = 0.5 + 0.5 * N.z;
  float amb = 0.42 + 0.24 * hemi;

  vec3 H1 = normalize(L1 + V);
  vec3 H2 = normalize(L2 + V);
  vec3 H3 = normalize(L3 + V);
  float rgh = clamp(uRoughness, 0.05, 0.96);
  float shin = clamp(8.0 + safePow(1.0 - rgh, 2.0) * 110.0, 8.0, 128.0);
  float spec1 = safePow(dot(N, H1), shin);
  float spec2 = safePow(dot(N, H2), 24.0);
  float spec3 = safePow(dot(N, H3), 18.0);
  float fresnel = safePow(1.0 - camFill, 2.6);

  vec3 sampled = (uUseTex > 0.5) ? texture2D(uTex, vUv).rgb : uBaseColor;
  // Lift very dark matte-black PLA slightly so bevels, ribs, and shapes are clearly legible on phones & tablets!
  vec3 lifted = max(sampled, vec3(0.0)) + vec3(0.055) * (1.0 - max(sampled.r, max(sampled.g, sampled.b)));
  vec3 baseCol = mix(lifted, vec3(0.22, 0.78, 1.0), uHighlight * 0.42);
  vec3 specTint = mix(vec3(1.0), baseCol, uMetallic);
  float specStr = (0.24 + 0.72 * uMetallic) * (1.15 - 0.75 * rgh);

  vec3 col = baseCol * (amb + 0.72 * diff1 + 0.42 * diff2 + 0.28 * diff3 + 0.34 * camFill)
           + specTint * specStr * (0.85 * spec1 + 0.32 * spec2 + 0.35 * spec3)
           + (0.22 + 0.20 * uMetallic) * fresnel * vec3(0.84, 0.90, 1.0);
  if (uHighlight > 0.1) col += vec3(0.08, 0.30, 0.45) * uHighlight;
  if (uDim > 0.1) col = mix(col, vec3(0.22, 0.25, 0.30), uDim * 0.62);

  col = col / (1.0 + 0.16 * col);
  gl_FragColor = vec4(clamp(col, 0.0, 1.0), uAlpha);
}`;

function compile(type, src) {
  const s = gl.createShader(type);
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
  return s;
}
const prog = gl.createProgram();
gl.attachShader(prog, compile(gl.VERTEX_SHADER, VS_SRC));
gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, FS_SRC));
gl.linkProgram(prog);
gl.useProgram(prog);

const loc = {
  aPos: gl.getAttribLocation(prog, 'aPos'),
  aNor: gl.getAttribLocation(prog, 'aNor'),
  aUv: gl.getAttribLocation(prog, 'aUv'),
  uModel: gl.getUniformLocation(prog, 'uModel'),
  uViewProj: gl.getUniformLocation(prog, 'uViewProj'),
  uNormalMat: gl.getUniformLocation(prog, 'uNormalMat'),
  uCamPos: gl.getUniformLocation(prog, 'uCamPos'),
  uBaseColor: gl.getUniformLocation(prog, 'uBaseColor'),
  uTex: gl.getUniformLocation(prog, 'uTex'),
  uUseTex: gl.getUniformLocation(prog, 'uUseTex'),
  uMetallic: gl.getUniformLocation(prog, 'uMetallic'),
  uRoughness: gl.getUniformLocation(prog, 'uRoughness'),
  uHighlight: gl.getUniformLocation(prog, 'uHighlight'),
  uDim: gl.getUniformLocation(prog, 'uDim'),
  uUnlit: gl.getUniformLocation(prog, 'uUnlit'),
  uAlpha: gl.getUniformLocation(prog, 'uAlpha'),
};

// Load embedded 2048x2048 PCB Silkscreen & Battery Label Atlas into WebGL!
const atlasTex = gl.createTexture();
gl.activeTexture(gl.TEXTURE0);
gl.bindTexture(gl.TEXTURE_2D, atlasTex);
gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([180, 180, 180, 255]));
const atlasImg = new Image();
atlasImg.onload = () => {
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, atlasTex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, atlasImg);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  const ext = gl.getExtension('EXT_texture_filter_anisotropic');
  if (ext) gl.texParameterf(gl.TEXTURE_2D, ext.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, gl.getParameter(ext.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
};
atlasImg.src = ATLAS_DATA_URI;
gl.uniform1i(loc.uTex, 0);

const M4 = {
  ident: () => new Float32Array([1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]),
  mul(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++)
      o[c*4+r] = a[r]*b[c*4] + a[4+r]*b[c*4+1] + a[8+r]*b[c*4+2] + a[12+r]*b[c*4+3];
    return o;
  },
  translate(x, y, z) { const m = M4.ident(); m[12]=x; m[13]=y; m[14]=z; return m; },
  rotX(deg) { const a=deg*Math.PI/180, c=Math.cos(a), s=Math.sin(a); return new Float32Array([1,0,0,0, 0,c,s,0, 0,-s,c,0, 0,0,0,1]); },
  rotZ(deg) { const a=deg*Math.PI/180, c=Math.cos(a), s=Math.sin(a); return new Float32Array([c,s,0,0, -s,c,0,0, 0,0,1,0, 0,0,0,1]); },
  persp(fovDeg, asp, near, far) {
    const f = 1 / Math.tan(fovDeg * Math.PI / 360), nf = 1 / (near - far);
    return new Float32Array([f/asp,0,0,0, 0,f,0,0, 0,0,(far+near)*nf,-1, 0,0,2*far*near*nf,0]);
  },
  lookAt(eye, tgt, up) {
    const z = norm3(sub3(eye, tgt));
    const x = norm3(cross3(up, z));
    const y = cross3(z, x);
    return new Float32Array([
      x[0], y[0], z[0], 0,
      x[1], y[1], z[1], 0,
      x[2], y[2], z[2], 0,
      -dot3(x,eye), -dot3(y,eye), -dot3(z,eye), 1
    ]);
  },
  normalMat3(m) { return new Float32Array([m[0],m[1],m[2], m[4],m[5],m[6], m[8],m[9],m[10]]); }
};
const sub3 = (a,b) => [a[0]-b[0], a[1]-b[1], a[2]-b[2]];
const dot3 = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const cross3 = (a,b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const norm3 = (a) => { const l = Math.hypot(a[0],a[1],a[2]) || 1; return [a[0]/l, a[1]/l, a[2]/l]; };

// Build GPU buffers for all CAD parts + compute per-part local AABB for 3D raycast picking!
let totalTris = 0;
const gpuParts = SCENE_DATA.parts.map((part, pIdx) => {
  let minX=1e9, minY=1e9, minZ=1e9, maxX=-1e9, maxY=-1e9, maxZ=-1e9;
  const draws = part.batches.map(b => {
    const vRaw = b.v, idx = b.i, uvRaw = b.uv || null;
    const nTris = idx.length / 3;
    totalTris += nTris;
    const pos = new Float32Array(nTris * 9);
    const nor = new Float32Array(nTris * 9);
    const uvArr = uvRaw ? new Float32Array(nTris * 6) : null;
    const wire = new Float32Array(nTris * 18);
    for (let t = 0; t < nTris; t++) {
      const k0 = idx[t*3], k1 = idx[t*3+1], k2 = idx[t*3+2];
      const i0 = k0*3, i1 = k1*3, i2 = k2*3;
      const ax=vRaw[i0]*0.05, ay=vRaw[i0+1]*0.05, az=vRaw[i0+2]*0.05;
      const bx=vRaw[i1]*0.05, by=vRaw[i1+1]*0.05, bz=vRaw[i1+2]*0.05;
      const cx=vRaw[i2]*0.05, cy=vRaw[i2+1]*0.05, cz=vRaw[i2+2]*0.05;
      minX=Math.min(minX,ax,bx,cx); minY=Math.min(minY,ay,by,cy); minZ=Math.min(minZ,az,bz,cz);
      maxX=Math.max(maxX,ax,bx,cx); maxY=Math.max(maxY,ay,by,cy); maxZ=Math.max(maxZ,az,bz,cz);
      const e1x=bx-ax, e1y=by-ay, e1z=bz-az;
      const e2x=cx-ax, e2y=cy-ay, e2z=cz-az;
      let nx=e1y*e2z-e1z*e2y, ny=e1z*e2x-e1x*e2z, nz=e1x*e2y-e1y*e2x;
      const nl = Math.hypot(nx,ny,nz) || 1;
      nx/=nl; ny/=nl; nz/=nl;
      const o = t*9;
      pos[o]=ax; pos[o+1]=ay; pos[o+2]=az; pos[o+3]=bx; pos[o+4]=by; pos[o+5]=bz; pos[o+6]=cx; pos[o+7]=cy; pos[o+8]=cz;
      nor[o]=nx; nor[o+1]=ny; nor[o+2]=nz; nor[o+3]=nx; nor[o+4]=ny; nor[o+5]=nz; nor[o+6]=nx; nor[o+7]=ny; nor[o+8]=nz;
      if (uvArr) {
        const uo = t*6;
        uvArr[uo]=uvRaw[k0*2]/2048; uvArr[uo+1]=uvRaw[k0*2+1]/2048;
        uvArr[uo+2]=uvRaw[k1*2]/2048; uvArr[uo+3]=uvRaw[k1*2+1]/2048;
        uvArr[uo+4]=uvRaw[k2*2]/2048; uvArr[uo+5]=uvRaw[k2*2+1]/2048;
      }
      const wo = t*18;
      wire[wo]=ax; wire[wo+1]=ay; wire[wo+2]=az; wire[wo+3]=bx; wire[wo+4]=by; wire[wo+5]=bz;
      wire[wo+6]=bx; wire[wo+7]=by; wire[wo+8]=bz; wire[wo+9]=cx; wire[wo+10]=cy; wire[wo+11]=cz;
      wire[wo+12]=cx; wire[wo+13]=cy; wire[wo+14]=cz; wire[wo+15]=ax; wire[wo+16]=ay; wire[wo+17]=az;
    }
    const pBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, pBuf); gl.bufferData(gl.ARRAY_BUFFER, pos, gl.STATIC_DRAW);
    const nBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, nBuf); gl.bufferData(gl.ARRAY_BUFFER, nor, gl.STATIC_DRAW);
    const wBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, wBuf); gl.bufferData(gl.ARRAY_BUFFER, wire, gl.STATIC_DRAW);
    let uvBuf = null;
    if (uvArr) { uvBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, uvBuf); gl.bufferData(gl.ARRAY_BUFFER, uvArr, gl.STATIC_DRAW); }
    return { mat: SCENE_DATA.materials[b.m], pBuf, nBuf, wBuf, uvBuf, count: nTris * 3, wCount: nTris * 6 };
  });
  return { name: part.name, group: part.group, explode: part.explode, isLid: !!part.isLid, draws, idx: pIdx,
           aabb: [[minX,minY,minZ],[maxX,maxY,maxZ]] };
});
document.getElementById('triInfo').innerHTML = `<b>${totalTris.toLocaleString('tr-TR')}</b> üçgen`;

// Floor Grid Buffer
const gridLines = [];
for (let gx = -240; gx <= 240; gx += 20) gridLines.push(gx, -340, -0.3, gx, 180, -0.3);
for (let gy = -340; gy <= 180; gy += 20) gridLines.push(-240, gy, -0.3, 240, gy, -0.3);
const gridBuf = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(gridLines), gl.STATIC_DRAW);
const gridCount = gridLines.length / 3;

// Volumetric Laser Beam Buffer (core + subtle wider glow)
function makeBeamBuf(rB) {
  const beamPos = [];
  const segs = 12, y0B = 41.5, y1B = 340.0, zB = 44.5;
  for (let i = 0; i < segs; i++) {
    const a0 = 2*Math.PI*i/segs, a1 = 2*Math.PI*(i+1)/segs;
    const x0=rB*Math.cos(a0), z0=zB+rB*Math.sin(a0), x1=rB*Math.cos(a1), z1=zB+rB*Math.sin(a1);
    beamPos.push(x0,y0B,z0, x1,y0B,z1, x1,y1B,z1, x0,y0B,z0, x1,y1B,z1, x0,y1B,z0);
  }
  const b = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, b);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(beamPos), gl.STATIC_DRAW);
  return { buf: b, count: beamPos.length / 3 };
}
const beamCore = makeBeamBuf(1.65);
const beamGlow = makeBeamBuf(3.6);

// Tiny Cube Buffer for Glowing 3D Status LEDs inside Rear Control Box!
const ledCubeVerts = new Float32Array([
  -1,-1,-1, 1,1,-1, 1,-1,-1, -1,-1,-1, -1,1,-1, 1,1,-1,
  -1,-1,1, 1,-1,1, 1,1,1, -1,-1,1, 1,1,1, -1,1,1,
  -1,-1,-1, 1,-1,-1, 1,-1,1, -1,-1,-1, 1,-1,1, -1,-1,1,
  -1,1,-1, -1,1,1, 1,1,1, -1,1,-1, 1,1,1, 1,1,-1,
  -1,-1,-1, -1,-1,1, -1,1,1, -1,-1,-1, -1,1,1, -1,1,-1,
  1,-1,-1, 1,1,-1, 1,1,1, 1,-1,-1, 1,1,1, 1,-1,1
].map(v => v * 1.4));
const ledBuf = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, ledBuf);
gl.bufferData(gl.ARRAY_BUFFER, ledCubeVerts, gl.STATIC_DRAW);

// State (lidMode: 0 = Kapalı, 1 = Havada (Kaldırılmış), 2 = Gizli)
const state = {
  azim: -38, elev: 23, dist: 560, target: [0, -72, 66],
  pan: 0, tilt: SCENE_DATA.defaultTiltDeg, explode: 0,
  powerOn: true, lidMode: 0, lidLiftAnim: 0, showPins: false,
  demo: false, laser: true, turntable: false, wire: false, light: false,
  selectedPart: -1,
};

// Build floating 3D-tracked Pinout Callout DOM elements (OFF by default so PCB stays unobstructed!)
const pinOverlay = document.getElementById('pinOverlay');
const pinEls = PIN_CALLOUTS.map(c => {
  const d = document.createElement('div');
  d.className = 'pin-tag ' + c.cls;
  d.textContent = c.txt;
  d.style.display = 'none';
  pinOverlay.appendChild(d);
  return d;
});
const btnPins = document.getElementById('btnPins');
const btnPinsTop = document.getElementById('btnPinsTop');
function syncPinsUi() {
  const lbl = state.showPins ? '🏷 Pin Yazıları: AÇIK' : '🏷 Pin Yazıları: KAPALI';
  btnPins.textContent = lbl; btnPinsTop.textContent = lbl;
  btnPins.classList.toggle('active-blue', state.showPins);
  btnPinsTop.classList.toggle('active-blue', state.showPins);
}
function togglePins() { state.showPins = !state.showPins; syncPinsUi(); }
btnPins.onclick = togglePins;
btnPinsTop.onclick = togglePins;
syncPinsUi();

document.getElementById('btnCleanUi').onclick = () => document.body.classList.add('clean-ui');
document.getElementById('btnShowUiFloat').onclick = () => document.body.classList.remove('clean-ui');

// Inspector Card UI
const insCard = document.getElementById('inspectorCard');
const insTitle = document.getElementById('insTitle');
const insDesc = document.getElementById('insDesc');
const insSpecs = document.getElementById('insSpecs');
const insActions = document.getElementById('insActions');
document.getElementById('insClose').onclick = () => { insCard.classList.remove('show'); state.selectedPart = -1; updateBOM(); };

function openModuleInspector(modKey, focusCam = true) {
  const info = MODULE_INFO[modKey];
  if (!info) return;
  const idx = gpuParts.findIndex(p => p.name.includes(info.partMatch));
  state.selectedPart = idx;
  updateBOM();
  if (modKey !== 'lid' && state.lidMode === 0 && focusCam) {
    state.lidMode = 2; // Open lid cleanly so user immediately sees clicked interior module
    syncLidBtn();
  }
  if (focusCam && info.cam) {
    state.azim = info.cam.azim; state.elev = info.cam.elev; state.dist = info.cam.dist; state.target = [...info.cam.target];
  }
  insTitle.textContent = info.title;
  insDesc.textContent = info.desc;
  insSpecs.innerHTML = info.specs.map(s => `<span class="ins-tag">${s}</span>`).join('');
  insActions.innerHTML = '';
  if (info.action === 'power') {
    const b = document.createElement('button');
    b.className = state.powerOn ? 'active-green' : '';
    b.textContent = state.powerOn ? '⏻ Gücü Kapat' : '⏻ Gücü Aç';
    b.onclick = () => { togglePower(); openModuleInspector('switch', false); };
    insActions.appendChild(b);
  } else if (info.action === 'laser') {
    const b = document.createElement('button');
    b.className = (state.laser && state.powerOn) ? 'active' : '';
    b.textContent = (state.laser && state.powerOn) ? '● Lazeri Kapat' : '● Lazeri Ateşle';
    b.onclick = () => { state.laser = !state.laser; syncLaserBtn(); openModuleInspector('mosfet', false); };
    insActions.appendChild(b);
  } else if (info.action === 'lid') {
    const b = document.createElement('button');
    b.className = 'active-blue';
    b.textContent = '◫ Kapak Durumunu Değiştir';
    b.onclick = () => { cycleLid(); };
    insActions.appendChild(b);
  }
  insCard.classList.add('show');
}

// Populate BOM list
const bomList = document.getElementById('bomList');
const bomClear = document.getElementById('bomClear');
gpuParts.forEach((p, idx) => {
  const rgb = p.draws[0].mat.rgb;
  const div = document.createElement('div');
  div.className = 'bom-item';
  div.innerHTML = `<span class="bom-dot" style="background:rgb(${rgb[0]},${rgb[1]},${rgb[2]})"></span><span>${idx+1}. ${p.name}</span>`;
  div.onclick = () => {
    state.selectedPart = (state.selectedPart === idx) ? -1 : idx;
    updateBOM();
    // If matching a box module, open its inspector too!
    const found = Object.keys(MODULE_INFO).find(k => p.name.includes(MODULE_INFO[k].partMatch));
    if (found && state.selectedPart >= 0) openModuleInspector(found, false);
    else insCard.classList.remove('show');
  };
  bomList.appendChild(div);
});
function updateBOM() {
  [...bomList.children].forEach((el, i) => el.classList.toggle('selected', i === state.selectedPart));
  bomClear.style.display = state.selectedPart >= 0 ? 'inline' : 'none';
}
bomClear.onclick = () => { state.selectedPart = -1; insCard.classList.remove('show'); updateBOM(); };

// Controls wiring
const slPan = document.getElementById('slPan'), slTilt = document.getElementById('slTilt'), slExp = document.getElementById('slExp');
const valPan = document.getElementById('valPan'), valTilt = document.getElementById('valTilt'), valExp = document.getElementById('valExp');
function syncSliders() {
  slPan.value = Math.round(state.pan); valPan.textContent = `${state.pan>=0?'+':''}${Math.round(state.pan)}°`;
  slTilt.value = Math.round(state.tilt); valTilt.textContent = `${state.tilt>=0?'+':''}${Math.round(state.tilt)}°`;
  slExp.value = Math.round(state.explode * 100); valExp.textContent = `${Math.round(state.explode * 100)}%`;
}
slPan.oninput = () => { state.demo = false; document.getElementById('btnDemo').classList.remove('active-blue'); state.pan = +slPan.value; syncSliders(); };
slTilt.oninput = () => { state.demo = false; document.getElementById('btnDemo').classList.remove('active-blue'); state.tilt = +slTilt.value; syncSliders(); };
slExp.oninput = () => { state.explode = +slExp.value / 100; syncSliders(); };

const btnPower = document.getElementById('btnPower'), pwrBadge = document.getElementById('pwrBadge');
function togglePower() {
  state.powerOn = !state.powerOn;
  btnPower.textContent = state.powerOn ? '⏻ Sistem Gücü: AÇIK' : '⏻ Sistem Gücü: KAPALI';
  btnPower.classList.toggle('active-green', state.powerOn);
  pwrBadge.textContent = state.powerOn ? 'GÜÇ AÇIK • 8.2V' : 'GÜÇ KAPALI • 0.0V';
  pwrBadge.classList.toggle('off', !state.powerOn);
  if (!state.powerOn) { state.demo = false; document.getElementById('btnDemo').classList.remove('active-blue'); }
}
btnPower.onclick = togglePower;

const btnLid = document.getElementById('btnLid');
const LID_LABELS = ['◫ Kapak: Kapalı', '◫ Kapak: Havada', '◫ Kapak: Gizli'];
function syncLidBtn() {
  btnLid.textContent = LID_LABELS[state.lidMode];
  btnLid.classList.toggle('active-blue', state.lidMode !== 2);
}
function cycleLid() { state.lidMode = (state.lidMode + 1) % 3; syncLidBtn(); }
syncLidBtn();
btnLid.onclick = cycleLid;

const btnLaser = document.getElementById('btnLaser');
function syncLaserBtn() { btnLaser.classList.toggle('active', state.laser); }
btnLaser.onclick = () => { state.laser = !state.laser; syncLaserBtn(); };

document.getElementById('btnDemo').onclick = (e) => {
  if (!state.powerOn) togglePower();
  state.demo = !state.demo;
  e.target.classList.toggle('active-blue', state.demo);
};
document.getElementById('btnTurntable').onclick = (e) => { state.turntable = !state.turntable; e.target.classList.toggle('active-blue', state.turntable); };
document.getElementById('btnWire').onclick = (e) => { state.wire = !state.wire; e.target.classList.toggle('active-blue', state.wire); };
document.getElementById('btnTheme').onclick = (e) => {
  state.light = !state.light;
  document.body.classList.toggle('light', state.light);
  e.target.textContent = state.light ? '☾ Koyu Stüdyo' : '☀ Açık Stüdyo';
};
document.getElementById('btnReset').onclick = () => {
  Object.assign(state, { azim: -38, elev: 23, dist: 560, target: [0, -72, 66], pan: 0, tilt: SCENE_DATA.defaultTiltDeg, explode: 0, demo: false, lidMode: 0, turntable: false, selectedPart: -1 });
  document.getElementById('btnDemo').classList.remove('active-blue');
  document.getElementById('btnTurntable').classList.remove('active-blue');
  insCard.classList.remove('show');
  syncLidBtn(); syncSliders(); updateBOM();
};

document.querySelectorAll('[data-mod]').forEach(btn => {
  btn.onclick = () => openModuleInspector(btn.dataset.mod, true);
});

const CAM_PRESETS = {
  iso:   { azim: -38, elev: 23, dist: 560, target: [0, -72, 66] },
  box:   { azim: 168, elev: 56, dist: 330, target: [0, -198, 22] },
  front: { azim: 0,   elev: 11, dist: 420, target: [0, 8, 84] },
  side:  { azim: 88,  elev: 11, dist: 560, target: [0, -82, 68] },
  rear:  { azim: 145, elev: 26, dist: 550, target: [0, -78, 64] },
  close: { azim: -28, elev: 14, dist: 210, target: [0, 26, 128] },
};
document.querySelectorAll('[data-cam]').forEach(btn => {
  btn.onclick = () => {
    const p = CAM_PRESETS[btn.dataset.cam];
    state.azim = p.azim; state.elev = p.elev; state.dist = p.dist; state.target = [...p.target];
  };
});

// =========================================================================
// 3D RAYCAST CLICK PICKING (CLICK DIRECTLY ON MODULES / SWITCH / LID!)
// =========================================================================
let lastCamPos = [0, 0, 0], lastRight = [1, 0, 0], lastUp = [0, 1, 0], lastFwd = [0, 0, -1];
function rayBoxIntersect(ro, rd, bmin, bmax) {
  let tmin = -1e9, tmax = 1e9;
  for (let i = 0; i < 3; i++) {
    const invD = 1.0 / (Math.abs(rd[i]) < 1e-8 ? 1e-8 : rd[i]);
    let t0 = (bmin[i] - ro[i]) * invD, t1 = (bmax[i] - ro[i]) * invD;
    if (t0 > t1) { const tmp = t0; t0 = t1; t1 = tmp; }
    tmin = Math.max(tmin, t0); tmax = Math.min(tmax, t1);
    if (tmax < tmin) return null;
  }
  return tmin > 0 ? tmin : (tmax > 0 ? tmax : null);
}

function handleCanvasClick(clientX, clientY) {
  const rect = canvas.getBoundingClientRect();
  const ndcX = ((clientX - rect.left) / rect.width) * 2 - 1;
  const ndcY = 1 - ((clientY - rect.top) / rect.height) * 2;
  const asp = rect.width / Math.max(1, rect.height);
  const tanHalf = Math.tan(35 * Math.PI / 360);
  const rd = norm3([
    lastFwd[0] + lastRight[0] * ndcX * asp * tanHalf + lastUp[0] * ndcY * tanHalf,
    lastFwd[1] + lastRight[1] * ndcX * asp * tanHalf + lastUp[1] * ndcY * tanHalf,
    lastFwd[2] + lastRight[2] * ndcX * asp * tanHalf + lastUp[2] * ndcY * tanHalf,
  ]);
  const e = state.explode;
  let bestKey = null, bestT = 1e9;

  // Test clickable Rear Control Box modules first!
  for (const [key, info] of Object.entries(MODULE_INFO)) {
    if (!info.boxMin) continue;
    const zShift = (key === 'arduino' ? 22 : key === 'pca9685' ? 28 : key === 'mosfet' ? 32 : key === 'battery' ? 30 : 24) * e;
    const yShift = -18 * e;
    const bmin = [info.boxMin[0], info.boxMin[1] + yShift, info.boxMin[2] + zShift];
    const bmax = [info.boxMax[0], info.boxMax[1] + yShift, info.boxMax[2] + zShift];
    const t = rayBoxIntersect(lastCamPos, rd, bmin, bmax);
    if (t !== null && t < bestT) { bestT = t; bestKey = key; }
  }
  // Test lid if visible (lidMode 0 or 1)
  if (state.lidMode !== 2) {
    const zLid = 42.35 + state.lidLiftAnim + 72 * e;
    const tLid = rayBoxIntersect(lastCamPos, rd, [-100, -280 - 18*e, zLid], [100, -120 - 18*e, zLid + 3.6]);
    if (tLid !== null && tLid < bestT) { bestT = tLid; bestKey = 'lid'; }
  }

  if (bestKey === 'switch') {
    togglePower();
    openModuleInspector('switch', false);
  } else if (bestKey === 'lid') {
    cycleLid();
    openModuleInspector('lid', false);
  } else if (bestKey) {
    openModuleInspector(bestKey, false);
  }
}

// Mobile/Tablet Collapsible Control Sheet (starts collapsed on narrow phone screens!)
const sidebarEl = document.querySelector('.sidebar');
const btnMenuToggle = document.getElementById('btnMenuToggle');
let menuOpen = window.innerWidth > 900;
function syncMenu() {
  if (window.innerWidth <= 900) {
    sidebarEl.classList.toggle('collapsed', !menuOpen);
    btnMenuToggle.textContent = menuOpen ? '✕ Kapat' : '⚙ Kontroller';
  } else {
    sidebarEl.classList.remove('collapsed');
  }
}
btnMenuToggle.onclick = () => { menuOpen = !menuOpen; syncMenu(); };
window.addEventListener('resize', syncMenu);
syncMenu();

// Multi-Touch (1-finger Orbit/Tap, 2-finger Pinch Zoom + Pan) & Mouse Controls
const activePtrs = new Map();
let dragMode = 0, lx = 0, ly = 0, downX = 0, downY = 0, hadMultiTouch = false;
let prevPinchDist = 0, prevMidX = 0, prevMidY = 0;
canvas.addEventListener('contextmenu', e => e.preventDefault());
canvas.addEventListener('pointerdown', e => {
  canvas.setPointerCapture(e.pointerId);
  activePtrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (activePtrs.size === 1) {
    hadMultiTouch = false;
    dragMode = (e.button === 2 || e.shiftKey) ? 2 : 1;
    lx = downX = e.clientX; ly = downY = e.clientY;
  } else if (activePtrs.size === 2) {
    hadMultiTouch = true;
    const pts = [...activePtrs.values()];
    prevPinchDist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
    prevMidX = (pts[0].x + pts[1].x) * 0.5;
    prevMidY = (pts[0].y + pts[1].y) * 0.5;
  }
});
canvas.addEventListener('pointermove', e => {
  if (!activePtrs.has(e.pointerId)) return;
  activePtrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (activePtrs.size === 2) {
    const pts = [...activePtrs.values()];
    const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
    const midX = (pts[0].x + pts[1].x) * 0.5;
    const midY = (pts[0].y + pts[1].y) * 0.5;
    if (prevPinchDist > 1) {
      const scale = prevPinchDist / Math.max(1, dist);
      state.dist = Math.max(120, Math.min(1100, state.dist * scale));
    }
    const dx = midX - prevMidX, dy = midY - prevMidY;
    const az = state.azim * Math.PI / 180;
    const rx = Math.cos(az), ry = -Math.sin(az);
    const sc = state.dist * 0.0015;
    state.target[0] -= dx * rx * sc;
    state.target[1] -= dx * ry * sc;
    state.target[2] += dy * sc;
    prevPinchDist = dist; prevMidX = midX; prevMidY = midY;
    return;
  }
  if (!dragMode || hadMultiTouch) return;
  const dx = e.clientX - lx, dy = e.clientY - ly;
  lx = e.clientX; ly = e.clientY;
  if (dragMode === 1) {
    state.azim -= dx * 0.45;
    state.elev = Math.max(-25, Math.min(88, state.elev + dy * 0.40));
  } else {
    const az = state.azim * Math.PI / 180;
    const rx = Math.cos(az), ry = -Math.sin(az);
    const sc = state.dist * 0.0014;
    state.target[0] -= dx * rx * sc;
    state.target[1] -= dx * ry * sc;
    state.target[2] += dy * sc;
  }
});
function endPtr(e) {
  if (!activePtrs.has(e.pointerId)) return;
  const wasSingle = (activePtrs.size === 1 && !hadMultiTouch);
  activePtrs.delete(e.pointerId);
  if (wasSingle && dragMode === 1) {
    const moved = Math.hypot(e.clientX - downX, e.clientY - downY);
    if (moved < 8) handleCanvasClick(e.clientX, e.clientY);
  }
  if (activePtrs.size === 0) { dragMode = 0; hadMultiTouch = false; }
  else if (activePtrs.size === 1) {
    const rem = [...activePtrs.values()][0];
    lx = rem.x; ly = rem.y;
  }
}
canvas.addEventListener('pointerup', endPtr);
canvas.addEventListener('pointercancel', endPtr);
canvas.addEventListener('wheel', e => {
  e.preventDefault();
  state.dist = Math.max(120, Math.min(1100, state.dist * (1 + e.deltaY * 0.001)));
}, { passive: false });

function resize() {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.floor(window.innerWidth * dpr);
  canvas.height = Math.floor(window.innerHeight * dpr);
  gl.viewport(0, 0, canvas.width, canvas.height);
}
window.addEventListener('resize', resize);
resize();

// Render Loop
let t0 = performance.now();
function frame(now) {
  const dt = Math.min(0.05, (now - t0) * 0.001);
  t0 = now;
  const sec = now * 0.001;

  if (state.demo && state.powerOn) {
    state.pan = 48 * Math.sin(sec * 0.85) + 12 * Math.sin(sec * 2.1);
    state.tilt = 22 + 24 * Math.sin(sec * 1.15);
    syncSliders();
  }
  if (state.turntable) state.azim += dt * 24;

  // Smoothly animate lid lift height when lidMode === 1
  const targetLift = (state.lidMode === 1) ? 58.0 : 0.0;
  state.lidLiftAnim += (targetLift - state.lidLiftAnim) * Math.min(1.0, dt * 10.0);

  if (state.light) gl.clearColor(0.92, 0.94, 0.97, 1.0);
  else gl.clearColor(0.055, 0.068, 0.095, 1.0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST);
  gl.depthFunc(gl.LEQUAL);
  gl.disable(gl.CULL_FACE);

  const az = state.azim * Math.PI / 180, el = state.elev * Math.PI / 180;
  const camPos = [
    state.target[0] + state.dist * Math.sin(az) * Math.cos(el),
    state.target[1] + state.dist * Math.cos(az) * Math.cos(el),
    state.target[2] + state.dist * Math.sin(el),
  ];
  lastCamPos = camPos;
  lastFwd = norm3(sub3(state.target, camPos));
  lastRight = norm3(cross3(lastFwd, [0, 0, 1]));
  lastUp = cross3(lastRight, lastFwd);

  const proj = M4.persp(35, canvas.width / Math.max(1, canvas.height), 4, 3200);
  const view = M4.lookAt(camPos, state.target, [0, 0, 1]);
  const vp = M4.mul(proj, view);
  gl.uniformMatrix4fv(loc.uViewProj, false, vp);
  gl.uniform3fv(loc.uCamPos, new Float32Array(camPos));
  gl.uniform1f(loc.uAlpha, 1.0);

  // Draw Floor Grid
  gl.uniformMatrix4fv(loc.uModel, false, M4.ident());
  gl.uniform1f(loc.uUnlit, 1.0);
  gl.uniform1f(loc.uUseTex, 0.0);
  gl.uniform3fv(loc.uBaseColor, state.light ? [0.68, 0.73, 0.80] : [0.18, 0.23, 0.31]);
  gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
  gl.enableVertexAttribArray(loc.aPos);
  gl.vertexAttribPointer(loc.aPos, 3, gl.FLOAT, false, 0, 0);
  gl.disableVertexAttribArray(loc.aNor);
  gl.vertexAttrib3f(loc.aNor, 0.0, 0.0, 1.0);
  gl.disableVertexAttribArray(loc.aUv);
  gl.vertexAttrib2f(loc.aUv, 0.0, 0.0);
  gl.drawArrays(gl.LINES, 0, gridCount);

  // Draw All Kinematic CAD Parts
  gl.uniform1f(loc.uUnlit, 0.0);
  gl.enableVertexAttribArray(loc.aNor);
  const e = state.explode;
  const panMat = M4.rotZ(state.pan);
  const tiltBase = M4.mul(panMat, M4.mul(M4.translate(0, 0, SCENE_DATA.tiltPivotZ + 76 * e), M4.rotX(state.tilt)));

  for (const part of gpuParts) {
    if (part.isLid && state.lidMode === 2) continue;
    const extraZ = part.isLid ? state.lidLiftAnim : 0.0;
    const expT = M4.translate(part.explode[0]*e, part.explode[1]*e, part.explode[2]*e + extraZ);
    let model;
    if (part.group === 'base') model = expT;
    else if (part.group === 'pan') model = M4.mul(panMat, expT);
    else model = M4.mul(tiltBase, expT);

    gl.uniformMatrix4fv(loc.uModel, false, model);
    gl.uniformMatrix3fv(loc.uNormalMat, false, M4.normalMat3(model));
    const isSel = (state.selectedPart === part.idx);
    const isDim = (state.selectedPart >= 0 && !isSel);
    gl.uniform1f(loc.uHighlight, isSel ? 1.0 : 0.0);
    gl.uniform1f(loc.uDim, isDim ? 1.0 : 0.0);

    for (const d of part.draws) {
      const m = d.mat;
      // Subtle contrast lift on lid so 45-deg ribs stay crystal clear from every angle
      const boost = part.isLid ? 1.32 : 1.0;
      gl.uniform3f(loc.uBaseColor, Math.min(1, m.rgb[0]/255*boost), Math.min(1, m.rgb[1]/255*boost), Math.min(1, m.rgb[2]/255*boost));
      gl.uniform1f(loc.uMetallic, m.met);
      gl.uniform1f(loc.uRoughness, m.rgh);
      if (state.wire) {
        gl.uniform1f(loc.uUnlit, 1.0);
        gl.uniform1f(loc.uUseTex, 0.0);
        gl.uniform3f(loc.uBaseColor, 0.25, 0.78, 0.98);
        gl.bindBuffer(gl.ARRAY_BUFFER, d.wBuf);
        gl.vertexAttribPointer(loc.aPos, 3, gl.FLOAT, false, 0, 0);
        gl.disableVertexAttribArray(loc.aNor);
        gl.vertexAttrib3f(loc.aNor, 0.0, 0.0, 1.0);
        gl.disableVertexAttribArray(loc.aUv);
        gl.vertexAttrib2f(loc.aUv, 0.0, 0.0);
        gl.drawArrays(gl.LINES, 0, d.wCount);
        gl.enableVertexAttribArray(loc.aNor);
        gl.uniform1f(loc.uUnlit, 0.0);
      } else {
        gl.uniform1f(loc.uUseTex, d.uvBuf ? 1.0 : 0.0);
        gl.bindBuffer(gl.ARRAY_BUFFER, d.pBuf);
        gl.vertexAttribPointer(loc.aPos, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, d.nBuf);
        gl.vertexAttribPointer(loc.aNor, 3, gl.FLOAT, false, 0, 0);
        if (d.uvBuf) {
          gl.enableVertexAttribArray(loc.aUv);
          gl.bindBuffer(gl.ARRAY_BUFFER, d.uvBuf);
          gl.vertexAttribPointer(loc.aUv, 2, gl.FLOAT, false, 0, 0);
        } else {
          gl.disableVertexAttribArray(loc.aUv);
        }
        gl.drawArrays(gl.TRIANGLES, 0, d.count);
      }
    }
  }

  // Draw Live Glowing 3D Status LEDs inside Rear Control Box when Power = ON!
  if (state.powerOn && !state.wire) {
    const blink = (Math.sin(sec * 7.0) > 0.0);
    const leds = [
      { pos: [-45, -225 - 18*e, 9.5 + 22*e], col: [0.15, 1.0, 0.35] },              // Arduino Green PWR
      { pos: [-45, -231 - 18*e, 9.5 + 22*e], col: blink ? [1.0, 0.65, 0.1] : [0.3, 0.2, 0.05] }, // Arduino TX/RX
      { pos: [-78, -187 - 18*e, 9.5 + 28*e], col: [0.15, 1.0, 0.35] },              // PCA9685 Green PWR
      { pos: [-56, -135 - 18*e, 9.5 + 32*e], col: state.laser ? [1.0, 0.15, 0.18] : [0.25, 0.06, 0.06] }, // MOSFET Red Laser LED
      { pos: [60,  -220 - 18*e, 9.5 + 24*e], col: [0.15, 0.65, 1.0] },              // XL4016 Blue PWR LED
    ];
    gl.uniform1f(loc.uUnlit, 1.0);
    gl.uniform1f(loc.uUseTex, 0.0);
    gl.bindBuffer(gl.ARRAY_BUFFER, ledBuf);
    gl.vertexAttribPointer(loc.aPos, 3, gl.FLOAT, false, 0, 0);
    gl.disableVertexAttribArray(loc.aNor);
    gl.vertexAttrib3f(loc.aNor, 0.0, 0.0, 1.0);
    gl.disableVertexAttribArray(loc.aUv);
    gl.vertexAttrib2f(loc.aUv, 0.0, 0.0);
    for (const led of leds) {
      gl.uniformMatrix4fv(loc.uModel, false, M4.translate(led.pos[0], led.pos[1], led.pos[2]));
      gl.uniform3fv(loc.uBaseColor, led.col);
      gl.drawArrays(gl.TRIANGLES, 0, 36);
    }
  }

  // Draw Red Laser Beam (only when Power = ON & Laser = ON!)
  if (state.powerOn && state.laser && !state.wire) {
    const laserExp = M4.translate(0, 14*e, 44*e);
    const beamModel = M4.mul(tiltBase, laserExp);
    gl.uniformMatrix4fv(loc.uModel, false, beamModel);
    gl.uniform1f(loc.uUnlit, 1.0);
    gl.uniform1f(loc.uUseTex, 0.0);
    gl.disableVertexAttribArray(loc.aNor);
    gl.vertexAttrib3f(loc.aNor, 0.0, 0.0, 1.0);
    gl.disableVertexAttribArray(loc.aUv);
    gl.vertexAttrib2f(loc.aUv, 0.0, 0.0);

    // Core beam
    gl.uniform1f(loc.uAlpha, 1.0);
    gl.uniform3f(loc.uBaseColor, 1.0, 0.16, 0.22);
    gl.bindBuffer(gl.ARRAY_BUFFER, beamCore.buf);
    gl.vertexAttribPointer(loc.aPos, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, beamCore.count);

    // Translucent outer red glow
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.depthMask(false);
    gl.uniform1f(loc.uAlpha, 0.30);
    gl.uniform3f(loc.uBaseColor, 1.0, 0.10, 0.15);
    gl.bindBuffer(gl.ARRAY_BUFFER, beamGlow.buf);
    gl.vertexAttribPointer(loc.aPos, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, beamGlow.count);
    gl.depthMask(true);
    gl.disable(gl.BLEND);
    gl.uniform1f(loc.uAlpha, 1.0);
  }

  // Update 3D-projected floating Pinout Callouts (visible when lid is lifted/open or exploded!)
  const showCallouts = state.showPins && (state.lidMode !== 0 || state.explode > 0.25);
  const wCss = window.innerWidth, hCss = window.innerHeight;
  for (let i = 0; i < PIN_CALLOUTS.length; i++) {
    const elDom = pinEls[i];
    if (!showCallouts) { elDom.style.display = 'none'; continue; }
    const c = PIN_CALLOUTS[i];
    const px = c.pos[0], py = c.pos[1] - 18*e, pz = c.pos[2] + c.eZ*e;
    const cx = vp[0]*px + vp[4]*py + vp[8]*pz + vp[12];
    const cy = vp[1]*px + vp[5]*py + vp[9]*pz + vp[13];
    const cw = vp[3]*px + vp[7]*py + vp[11]*pz + vp[15];
    if (cw > 10) {
      const sx = (cx / cw * 0.5 + 0.5) * wCss;
      const sy = (0.5 - cy / cw * 0.5) * hCss;
      if (sx > 20 && sx < wCss - 335 && sy > 70 && sy < hCss - 50) {
        elDom.style.display = 'block';
        elDom.style.left = sx + 'px';
        elDom.style.top = sy + 'px';
        continue;
      }
    }
    elDom.style.display = 'none';
  }

  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
</script>
</body>
</html>
"""

with open(JSON_PATH, "r", encoding="utf-8") as fp:
    scene_json = fp.read()
with open(ATLAS_PATH, "rb") as fp:
    atlas_b64 = "data:image/png;base64," + base64.b64encode(fp.read()).decode("ascii")

html_out = HTML_TEMPLATE.replace("__SCENE_JSON__", scene_json).replace("__ATLAS_URI__", atlas_b64)
with open(HTML_PATH, "w", encoding="utf-8") as fp:
    fp.write(html_out)

print(f"Created standalone offline 3D presentation viewer: {HTML_PATH} ({len(html_out)/1024:.1f} KB)")
