# -*- coding: utf-8 -*-
"""
Zero-bloat native Android APK builder for PanTilt_3D_Sunum.html.
Uses installed JDK 17 + Android SDK Build-Tools 35 (aapt2, d8, zipalign, apksigner)
to produce a signed, hardware-accelerated, offline phone & tablet APK!
"""

import os
import shutil
import subprocess
import sys
import zipfile
from PIL import Image, ImageDraw

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(ROOT_DIR, "android_app")
BUILD_DIR = os.path.join(APP_DIR, "build")
RES_DIR = os.path.join(APP_DIR, "res")
ASSETS_DIR = os.path.join(APP_DIR, "assets")
OUT_APK = os.path.join(ROOT_DIR, "PanTilt_3D_Sunum.apk")

JDK_BIN = os.path.join(os.environ.get("JAVA_HOME", ""), "bin") if os.environ.get("JAVA_HOME") else shutil.which("javac") and os.path.dirname(shutil.which("javac")) or r"C:\Program Files\Microsoft\jdk-17\bin"
SDK_DIR = (
    os.environ.get("ANDROID_HOME")
    or os.environ.get("ANDROID_SDK_ROOT")
    or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk")
)
BT_DIR = os.path.join(SDK_DIR, "build-tools", "35.0.0")
ANDROID_JAR = os.path.join(SDK_DIR, "platforms", "android-35", "android.jar")

JAVAC = os.path.join(JDK_BIN, "javac.exe")
KEYTOOL = os.path.join(JDK_BIN, "keytool.exe")
AAPT2 = os.path.join(BT_DIR, "aapt2.exe")
D8 = os.path.join(BT_DIR, "d8.bat")
ZIPALIGN = os.path.join(BT_DIR, "zipalign.exe")
APKSIGNER = os.path.join(BT_DIR, "apksigner.bat")

ENV = os.environ.copy()
ENV["JAVA_HOME"] = os.path.dirname(JDK_BIN)
ENV["PATH"] = JDK_BIN + os.pathsep + ENV.get("PATH", "")


def run(cmd, label):
    print(f"  -> {label}...")
    res = subprocess.run(cmd, env=ENV, capture_output=True, text=True)
    if res.returncode != 0:
        print("STDOUT:", res.stdout)
        print("STDERR:", res.stderr)
        raise RuntimeError(f"Failed step: {label}")
    return res.stdout


def generate_app_icons():
    """Creates crisp rounded-square launcher icons from our 3D Turret studio render."""
    src = os.path.join(ROOT_DIR, "renders", "01_izometrik_on.png")
    img = Image.open(src).convert("RGBA")
    # Center-crop tightly around the Pan-Tilt Turret & Control Box
    w, h = img.size
    side = int(min(w, h) * 0.86)
    cx, cy = int(w * 0.48), int(h * 0.54)
    crop = img.crop((max(0, cx - side // 2), max(0, cy - side // 2),
                     min(w, cx + side // 2), min(h, cy + side // 2)))

    densities = [
        ("mipmap-mdpi", 48),
        ("mipmap-hdpi", 72),
        ("mipmap-xhdpi", 96),
        ("mipmap-xxhdpi", 144),
        ("mipmap-xxxhdpi", 192),
    ]
    for folder, sz in densities:
        d = os.path.join(RES_DIR, folder)
        os.makedirs(d, exist_ok=True)
        resized = crop.resize((sz, sz), Image.Resampling.LANCZOS)
        # Apply sleek dark rounded-square frame with subtle magenta accent border
        mask = Image.new("L", (sz, sz), 0)
        rad = max(8, int(sz * 0.22))
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, sz - 1, sz - 1], radius=rad, fill=255)
        icon = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        icon.paste(resized, (0, 0), mask)
        ImageDraw.Draw(icon).rounded_rectangle(
            [1, 1, sz - 2, sz - 2], radius=rad, outline=(225, 29, 98, 220), width=max(2, sz // 32)
        )
        icon.save(os.path.join(d, "ic_launcher.png"), format="PNG")


def main():
    print("1/7 Rebuilding mobile/tablet-ready PanTilt_3D_Sunum.html...")
    run([sys.executable, os.path.join(ROOT_DIR, "build_presentation_html.py")], "Build HTML")

    print("2/7 Preparing Android assets and launcher icons...")
    if os.path.exists(BUILD_DIR):
        shutil.rmtree(BUILD_DIR)
    os.makedirs(BUILD_DIR, exist_ok=True)
    os.makedirs(ASSETS_DIR, exist_ok=True)
    shutil.copy2(os.path.join(ROOT_DIR, "PanTilt_3D_Sunum.html"), os.path.join(ASSETS_DIR, "PanTilt_3D_Sunum.html"))
    generate_app_icons()

    print("3/7 Compiling Android resources with aapt2...")
    res_zip = os.path.join(BUILD_DIR, "res.zip")
    run([AAPT2, "compile", "--dir", RES_DIR, "-o", res_zip], "aapt2 compile")

    unaligned_apk = os.path.join(BUILD_DIR, "unaligned.apk")
    gen_src = os.path.join(BUILD_DIR, "gen")
    os.makedirs(gen_src, exist_ok=True)
    run([
        AAPT2, "link",
        "-o", unaligned_apk,
        "-I", ANDROID_JAR,
        "--manifest", os.path.join(APP_DIR, "AndroidManifest.xml"),
        "-A", ASSETS_DIR,
        "--java", gen_src,
        "--min-sdk-version", "24",
        "--target-sdk-version", "35",
        res_zip,
    ], "aapt2 link")

    print("4/7 Compiling MainActivity.java (JDK 17 -> bytecode 11)...")
    classes_dir = os.path.join(BUILD_DIR, "classes")
    os.makedirs(classes_dir, exist_ok=True)
    java_files = [
        os.path.join(APP_DIR, "src", "com", "pantilt", "lazertaret3d", "MainActivity.java"),
        os.path.join(gen_src, "com", "pantilt", "lazertaret3d", "R.java"),
    ]
    run([
        JAVAC, "--release", "11",
        "-classpath", ANDROID_JAR,
        "-d", classes_dir,
        *java_files,
    ], "javac")

    print("5/7 Converting JVM classes to Android DEX (d8)...")
    dex_dir = os.path.join(BUILD_DIR, "dex")
    os.makedirs(dex_dir, exist_ok=True)
    class_files = []
    for root, _, files in os.walk(classes_dir):
        for f in files:
            if f.endswith(".class"):
                class_files.append(os.path.join(root, f))
    run([D8, "--min-api", "24", "--lib", ANDROID_JAR, "--output", dex_dir, *class_files], "d8")

    print("6/7 Packaging classes.dex & zipaligning APK...")
    with zipfile.ZipFile(unaligned_apk, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(os.path.join(dex_dir, "classes.dex"), "classes.dex")

    aligned_apk = os.path.join(BUILD_DIR, "aligned.apk")
    run([ZIPALIGN, "-f", "-p", "4", unaligned_apk, aligned_apk], "zipalign")

    print("7/7 Signing APK (v1 + v2 + v3) & verifying signature...")
    ks_path = os.path.join(APP_DIR, "pantilt_release.jks")
    if not os.path.exists(ks_path):
        run([
            KEYTOOL, "-genkeypair", "-v",
            "-keystore", ks_path,
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
            "-alias", "pantilt3d",
            "-storepass", "pantilt2026",
            "-keypass", "pantilt2026",
            "-dname", "CN=PanTilt3D, OU=Robotics, O=TrackingPanTiltCam, L=TR, C=TR",
        ], "keytool generate keystore")

    run([
        APKSIGNER, "sign",
        "--ks", ks_path,
        "--ks-key-alias", "pantilt3d",
        "--ks-pass", "pass:pantilt2026",
        "--key-pass", "pass:pantilt2026",
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--out", OUT_APK,
        aligned_apk,
    ], "apksigner sign")

    verify_out = run([APKSIGNER, "verify", "--verbose", OUT_APK], "apksigner verify")
    print(verify_out.strip())
    print(f"\nAPK READY: {OUT_APK} ({os.path.getsize(OUT_APK) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
