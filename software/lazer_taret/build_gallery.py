"""ADMIN (ve isteğe bağlı YABANCI) referans 512-D ArcFace yüz galerisini oluşturur.

Klasör düzeni (varsayılan: face_dataset/):
    face_dataset/
        admin/       -> Yetkili (ADMIN) yüz fotoğrafları (.jpg/.png)
        yabanci/     -> (Opsiyonel) Negatif kontrol fotoğrafları

Kullanım:
    cd software
    python lazer_taret/build_gallery.py --data-dir ../face_dataset
"""

import argparse
import glob
import os
import cv2
import numpy as np

YUNET_PATH = os.path.join("lazer_taret", "models", "face_detection_yunet_2023mar.onnx")
ARCFACE_PATH = os.path.join("lazer_taret", "models", "arcface", "w600k_r50.onnx")
if not os.path.exists(ARCFACE_PATH):
    ARCFACE_PATH = os.path.join("lazer_taret", "models", "arcface", "w600k_mbf.onnx")
GALLERY_PATH = os.path.join("lazer_taret", "models", "face_gallery_arcface.npz")

ARCFACE_DST = np.array([
    [38.2946, 51.6963],
    [73.5318, 51.5014],
    [56.0252, 71.7366],
    [41.5493, 92.3655],
    [70.7299, 92.2041],
], dtype=np.float32)


def align_arcface(img, face_row):
    src = np.asarray(face_row[4:14], dtype=np.float32).reshape(5, 2)
    M, _ = cv2.estimateAffinePartial2D(src, ARCFACE_DST, method=cv2.LMEDS)
    if M is None:
        return None
    return cv2.warpAffine(img, M, (112, 112), borderValue=0.0)


def extract_arcface(net, aligned_112):
    blob = cv2.dnn.blobFromImage(
        aligned_112, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True
    )
    net.setInput(blob)
    feat = net.forward().flatten().astype(np.float32)
    norm = float(np.linalg.norm(feat))
    return (feat / norm) if norm > 1e-6 else None


def extract_folder(det, net, folder, max_imgs=80):
    if not os.path.isdir(folder):
        return np.zeros((0, 512), dtype=np.float32)
    files = sorted(glob.glob(os.path.join(folder, "**", "*.jpg"), recursive=True))
    files += sorted(glob.glob(os.path.join(folder, "**", "*.jpeg"), recursive=True))
    files += sorted(glob.glob(os.path.join(folder, "**", "*.png"), recursive=True))
    if not files:
        return np.zeros((0, 512), dtype=np.float32)
    step = max(1, len(files) // max_imgs)
    embs = []
    for p in files[::step][:max_imgs]:
        data = np.fromfile(p, dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            continue
        h, w = img.shape[:2]
        det.setInputSize((w, h))
        _, faces = det.detect(img)
        if faces is None or len(faces) == 0:
            continue
        face = max(faces, key=lambda f: f[2] * f[3])
        aligned = align_arcface(img, face)
        if aligned is None:
            continue
        feat = extract_arcface(net, aligned)
        if feat is not None:
            embs.append(feat)
    return np.array(embs, dtype=np.float32) if embs else np.zeros((0, 512), dtype=np.float32)


def clean_outliers(embs, min_sim=0.52):
    if len(embs) < 5:
        return embs
    c = embs.mean(axis=0)
    c /= (np.linalg.norm(c) + 1e-8)
    sims = embs @ c
    keep = sims >= min_sim
    return embs[keep] if int(keep.sum()) >= 10 else embs


def main():
    ap = argparse.ArgumentParser(description="512-D ArcFace ADMIN yüz galerisi oluşturucu")
    ap.add_argument("--data-dir", default=os.path.join("..", "face_dataset"),
                    help="İçinde sınıf alt klasörleri (ör. admin/) bulunan klasör")
    ap.add_argument("--label", default="admin",
                    help="Yetkili (ADMIN) sınıf etiketi (varsayılan: admin)")
    ap.add_argument("--min-sim", type=float, default=0.52,
                    help="Aykırı yüz temizleme benzerlik eşiği")
    args = ap.parse_args()

    det = cv2.FaceDetectorYN.create(YUNET_PATH, "", (320, 320), 0.72, 0.3, 5000)
    net = cv2.dnn.readNetFromONNX(ARCFACE_PATH)
    print(f"ArcFace modeli: {os.path.basename(ARCFACE_PATH)}")

    label = args.label.strip().lower()
    admin_dir = os.path.join(args.data_dir, label)
    if not os.path.isdir(admin_dir):
        print(f"[hata] Klasör bulunamadı: {admin_dir}")
        print(f"Lütfen '{admin_dir}' içine net yüz fotoğrafları ekleyip tekrar çalıştırın.")
        return

    admin_e = clean_outliers(extract_folder(det, net, admin_dir, max_imgs=100), min_sim=args.min_sim)
    stranger_e = extract_folder(det, net, os.path.join(args.data_dir, "yabanci"), max_imgs=80)

    if len(admin_e) == 0:
        print(f"[hata] '{admin_dir}' içinde kullanılabilir yüz bulunamadı.")
        return

    save_dict = {label: admin_e}
    if len(stranger_e) > 0:
        save_dict["yabanci"] = stranger_e
    os.makedirs(os.path.dirname(GALLERY_PATH), exist_ok=True)
    np.savez(GALLERY_PATH, **save_dict)
    print(f"ArcFace 512D temiz galeri kaydedildi -> {GALLERY_PATH} ({label}:{len(admin_e)}, yabanci:{len(stranger_e)})")


if __name__ == "__main__":
    main()
