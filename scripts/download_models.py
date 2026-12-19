#!/usr/bin/env python3
"""
Pan-Tilt Lazer Taret — Yapay Zeka Modellerini Indirme Yardimcisi

Buyuk model agirliklari Git deposunda tutulmaz. Bu betik:
  1) YOLO11n-Pose (ultralytics uzerinden) agirligini software/lazer_taret/ altina alir.
  2) YuNet yuz algilayici ONNX dosyasini resmi OpenCV Zoo deposundan indirir.
  3) InsightFace model paketini (varsayilan: buffalo_l -> w600k_r50.onnx,
     hafif alternatif: --pack buffalo_sc -> w600k_mbf.onnx) indirip ayiklar.

Kullanim:
    python scripts/download_models.py
    python scripts/download_models.py --pack buffalo_sc
"""

import argparse
import io
import os
import shutil
import sys
import urllib.request
import zipfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LT_DIR = os.path.join(ROOT_DIR, "software", "lazer_taret")
MODELS_DIR = os.path.join(LT_DIR, "models")
ARCFACE_DIR = os.path.join(MODELS_DIR, "arcface")

YUNET_URL = (
    "https://github.com/opencv/opencv_zoo/raw/refs/heads/main/"
    "models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
)
INSIGHTFACE_PACKS = {
    "buffalo_l": {
        "url": "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip",
        "onnx_name": "w600k_r50.onnx",
    },
    "buffalo_sc": {
        "url": "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_sc.zip",
        "onnx_name": "w600k_mbf.onnx",
    },
}


def download_file(url: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        print(f"[atlandi] zaten var: {dst}")
        return
    print(f"[indiriliyor] {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dst, "wb") as out:
        shutil.copyfileobj(resp, out)
    size_mb = os.path.getsize(dst) / (1024 * 1024)
    print(f"[ok] {dst} ({size_mb:.2f} MB)")


def download_yolo() -> None:
    target = os.path.join(LT_DIR, "yolo11n-pose.pt")
    if os.path.exists(target) and os.path.getsize(target) > 0:
        print(f"[atlandi] zaten var: {target}")
        return
    try:
        from ultralytics import YOLO
    except ImportError:
        print("[uyari] 'ultralytics' kurulu degil. Once 'pip install -r requirements.txt' calistirin.")
        return
    cwd = os.getcwd()
    try:
        os.makedirs(LT_DIR, exist_ok=True)
        os.chdir(LT_DIR)
        print("[indiriliyor] yolo11n-pose.pt (ultralytics)...")
        YOLO("yolo11n-pose.pt")
        print(f"[ok] {target}")
    finally:
        os.chdir(cwd)


def download_arcface(pack: str) -> None:
    info = INSIGHTFACE_PACKS[pack]
    dst = os.path.join(ARCFACE_DIR, info["onnx_name"])
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        print(f"[atlandi] zaten var: {dst}")
        return
    os.makedirs(ARCFACE_DIR, exist_ok=True)
    print(f"[indiriliyor] {info['url']} ...")
    req = urllib.request.Request(info["url"], headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = resp.read()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        matches = [n for n in zf.namelist() if os.path.basename(n) == info["onnx_name"]]
        if not matches:
            raise RuntimeError(f"{pack}.zip icinde {info['onnx_name']} bulunamadi.")
        with zf.open(matches[0]) as src, open(dst, "wb") as out:
            shutil.copyfileobj(src, out)
    size_mb = os.path.getsize(dst) / (1024 * 1024)
    print(f"[ok] {dst} ({size_mb:.2f} MB)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--pack",
        choices=sorted(INSIGHTFACE_PACKS.keys()),
        default="buffalo_l",
        help="InsightFace ArcFace modeli: buffalo_l (ResNet50, onerilen) veya buffalo_sc (MobileFaceNet)",
    )
    args = ap.parse_args()

    os.makedirs(MODELS_DIR, exist_ok=True)
    try:
        download_yolo()
        download_file(YUNET_URL, os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx"))
        download_arcface(args.pack)
    except Exception as exc:
        print(f"[hata] Model indirme basarisiz: {exc}", file=sys.stderr)
        print("Manuel indirme kaynaklari:", file=sys.stderr)
        print(f"  - YuNet: {YUNET_URL}", file=sys.stderr)
        print("  - InsightFace: https://github.com/deepinsight/insightface/releases", file=sys.stderr)
        print("  - YOLO11n-Pose: Ultralytics otomatik indirir (ilk calistirmada).", file=sys.stderr)
        return 1

    print("\nTum temel modeller hazir.")
    print("Kendi dost yuz galerinizi olusturmak icin docs/SETUP.md adimlarini izleyin.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
