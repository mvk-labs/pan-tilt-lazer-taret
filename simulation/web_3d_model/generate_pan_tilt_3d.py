# -*- coding: utf-8 -*-
"""
Parametric 3D CAD Generator & Multi-Format Presentation Exporter
for the Pan-Tilt Laser Tracking Camera Turret (reconstructed from 20261125_124515.mp4).

Generates:
  - PanTilt_Lazer_Taret_Komple.3mf   (Full-color multi-object 3MF + embedded thumbnail)
  - PanTilt_Lazer_Taret_Sunum.glb    (PBR glTF 2.0 + DS3225 25Kg label texture + kinematic animation)
  - PanTilt_Lazer_Taret_Komple.obj   (+ .mtl + servo_label_25kg.png)
  - PanTilt_Lazer_Taret_Komple.stl   (Full assembly binary STL)
  - parcalar_stl/*.stl               (7 individual 3D-printable structural parts flat on Z=0)
  - renders/*.png                    (Studio 3D renders + video comparison sheet)
  - webgl_scene_data.json            (Compact kinematic mesh data for PanTilt_3D_Sunum.html)
"""

import io
import json
import math
import os
import struct
import zipfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
PARTS_STL_DIR = os.path.join(OUT_DIR, "parcalar_stl")
RENDERS_DIR = os.path.join(OUT_DIR, "renders")
os.makedirs(PARTS_STL_DIR, exist_ok=True)
os.makedirs(RENDERS_DIR, exist_ok=True)


# =============================================================================
# 1. MATERIALS DEFINITION (PBR + 3MF BaseMaterials + OBJ MTL)
# =============================================================================
@dataclass
class Material:
    name: str
    rgb: Tuple[int, int, int]
    metallic: float = 0.05
    roughness: float = 0.72
    alpha: float = 1.0
    textured: bool = False  # Uses servo_label_25kg.png


MATERIALS: List[Material] = [
    Material("PLA_Mat_Siyah", (32, 35, 41), metallic=0.04, roughness=0.78),             # 0: 3D printed matte black PLA/PETG
    Material("PLA_Dokulu_Siyah", (25, 28, 33), metallic=0.05, roughness=0.84),          # 1: Textured PEI plate finish
    Material("Servo_Plastik_Siyah", (22, 24, 28), metallic=0.08, roughness=0.45),       # 2: DS3225 top/bottom nylon shell
    Material("Servo_Aluminyum_Magenta", (184, 34, 96), metallic=0.62, roughness=0.34, textured=True),  # 3: DS3225 25Kg anodized middle
    Material("Servo_Aluminyum_Duz", (172, 28, 88), metallic=0.62, roughness=0.35),      # 4: DS3225 anodized sides (untextured)
    Material("Paslanmaz_Celik", (206, 212, 219), metallic=0.90, roughness=0.24),        # 5: M3/M4 screws, nuts, metal horn
    Material("Aluminyum_Gumus", (224, 228, 234), metallic=0.93, roughness=0.18),        # 6: Brushed silver laser barrel
    Material("Pirinc_Altin", (212, 174, 92), metallic=0.90, roughness=0.26),            # 7: Knurled brass focus ring
    Material("JST_Beyaz", (240, 242, 245), metallic=0.02, roughness=0.40),              # 8: White 4-pin JST-XH connector
    Material("PCB_Koyu_Yesil", (20, 74, 46), metallic=0.15, roughness=0.45),            # 9: 38x38mm USB camera PCB
    Material("Lens_Siyah", (18, 20, 24), metallic=0.10, roughness=0.50),                # 10: M12 lens barrel & hood
    Material("Lens_Optik_Cam", (22, 46, 86), metallic=0.20, roughness=0.08),            # 11: Multi-coated optical lens glass
    Material("Lazer_Diyot_Lens", (195, 28, 36), metallic=0.30, roughness=0.12),         # 12: Laser aperture diode optics
    Material("Kablo_Kirmizi", (208, 38, 38), metallic=0.04, roughness=0.55),            # 13: Red wire
    Material("Kablo_Siyah", (24, 25, 29), metallic=0.04, roughness=0.60),               # 14: Black wire / heat-shrink
    Material("Kablo_Yesil", (34, 156, 78), metallic=0.04, roughness=0.55),              # 15: Green USB D+ wire
    Material("Kablo_Beyaz", (232, 234, 238), metallic=0.04, roughness=0.55),            # 16: White USB D- wire
    Material("Kablo_Turuncu", (232, 148, 28), metallic=0.04, roughness=0.55),           # 17: Orange/Yellow PWM servo wire
    Material("Kablo_Kahve", (102, 56, 36), metallic=0.04, roughness=0.55),              # 18: Brown GND servo wire
    Material("PCB_Arduino_Mavi", (22, 86, 152), metallic=0.14, roughness=0.42),         # 19: Arduino Uno & MOSFET blue PCB
    Material("PCB_Koyu_Mavi", (24, 34, 58), metallic=0.14, roughness=0.45),             # 20: PCA9685 dark navy PCB
    Material("Klemens_Mavi", (26, 118, 210), metallic=0.05, roughness=0.48),            # 21: Blue screw terminals & trimpots
    Material("Klemens_Yesil", (38, 154, 72), metallic=0.06, roughness=0.46),            # 22: Green screw terminal & green caps
    Material("Bakir_Bobin", (202, 122, 54), metallic=0.88, roughness=0.26),             # 23: Copper toroidal inductor windings
    Material("Pil_Beyaz", (238, 240, 244), metallic=0.04, roughness=0.34),              # 24: Orion 18650 white body wrap
    Material("Pil_Mor", (118, 66, 178), metallic=0.08, roughness=0.38),                 # 25: Orion 18650 purple negative band
    Material("Kapasitor_Mavi", (42, 134, 214), metallic=0.20, roughness=0.30),          # 26: Light blue 1000uF cap
    Material("Kablo_Mor", (134, 58, 174), metallic=0.04, roughness=0.55),               # 27: Purple jumper wire
    Material("Kablo_Sari", (232, 198, 38), metallic=0.04, roughness=0.55),              # 28: Yellow jumper wire
    Material("Kablo_Mavi", (38, 112, 218), metallic=0.04, roughness=0.55),              # 29: Blue jumper wire
    Material("PCB_Silkscreen", (255, 255, 255), metallic=0.10, roughness=0.40, textured=True),  # 30: UV-mapped PCB & battery silkscreen atlas
]
MAT_IDX: Dict[str, int] = {m.name: i for i, m in enumerate(MATERIALS)}


# =============================================================================
# 2. MESH DATA STRUCTURE & GEOMETRY KERNEL (WATERPROOF, OUTWARD CCW NORMALS)
# =============================================================================
@dataclass
class Mesh:
    verts: np.ndarray        # (N, 3) float64 in mm (Z-up)
    faces: np.ndarray        # (M, 3) int32
    mat_ids: np.ndarray      # (M,) int32
    uvs: Optional[np.ndarray] = None  # (N, 2) float64

    def copy(self) -> "Mesh":
        return Mesh(
            self.verts.copy(),
            self.faces.copy(),
            self.mat_ids.copy(),
            None if self.uvs is None else self.uvs.copy(),
        )

    def translate(self, dx: float, dy: float, dz: float) -> "Mesh":
        self.verts = self.verts + np.array([dx, dy, dz], dtype=np.float64)
        return self

    def rotate_x(self, deg: float, origin=(0.0, 0.0, 0.0)) -> "Mesh":
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        R = np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)
        o = np.array(origin, dtype=np.float64)
        self.verts = (self.verts - o) @ R.T + o
        return self

    def rotate_y(self, deg: float, origin=(0.0, 0.0, 0.0)) -> "Mesh":
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)
        o = np.array(origin, dtype=np.float64)
        self.verts = (self.verts - o) @ R.T + o
        return self

    def rotate_z(self, deg: float, origin=(0.0, 0.0, 0.0)) -> "Mesh":
        a = math.radians(deg)
        c, s = math.cos(a), math.sin(a)
        R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)
        o = np.array(origin, dtype=np.float64)
        self.verts = (self.verts - o) @ R.T + o
        return self


def signed_volume(verts: np.ndarray, faces: np.ndarray) -> float:
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    return float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)


def ensure_outward(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    if signed_volume(verts, faces) < 0:
        faces = faces[:, [0, 2, 1]].copy()
    return faces


def clean_mesh(mesh: Mesh) -> Mesh:
    v0 = mesh.verts[mesh.faces[:, 0]]
    v1 = mesh.verts[mesh.faces[:, 1]]
    v2 = mesh.verts[mesh.faces[:, 2]]
    areas = np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    keep = areas > 1e-9
    return Mesh(mesh.verts, mesh.faces[keep], mesh.mat_ids[keep], mesh.uvs)


def merge_meshes(meshes: List[Mesh]) -> Mesh:
    if not meshes:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32), np.zeros((0,), dtype=np.int32), np.zeros((0, 2)))
    v_list, f_list, m_list, uv_list = [], [], [], []
    offset = 0
    for m in meshes:
        if len(m.faces) == 0:
            continue
        v_list.append(m.verts)
        f_list.append(m.faces + offset)
        m_list.append(m.mat_ids)
        if m.uvs is not None:
            uv_list.append(m.uvs)
        else:
            uv_list.append(np.zeros((len(m.verts), 2), dtype=np.float64))
        offset += len(m.verts)
    return Mesh(
        np.vstack(v_list),
        np.vstack(f_list).astype(np.int32),
        np.concatenate(m_list).astype(np.int32),
        np.vstack(uv_list),
    )


# --- Primitives ---
def make_box(sx: float, sy: float, sz: float, center=(0.0, 0.0, 0.0), mat="PLA_Mat_Siyah") -> Mesh:
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    cx, cy, cz = center
    v = np.array([
        [cx - hx, cy - hy, cz - hz],
        [cx + hx, cy - hy, cz - hz],
        [cx + hx, cy + hy, cz - hz],
        [cx - hx, cy + hy, cz - hz],
        [cx - hx, cy - hy, cz + hz],
        [cx + hx, cy - hy, cz + hz],
        [cx + hx, cy + hy, cz + hz],
        [cx - hx, cy + hy, cz + hz],
    ], dtype=np.float64)
    f = np.array([
        [0, 2, 1], [0, 3, 2],  # -Z
        [4, 5, 6], [4, 6, 7],  # +Z
        [0, 1, 5], [0, 5, 4],  # -Y
        [2, 3, 7], [2, 7, 6],  # +Y
        [0, 4, 7], [0, 7, 3],  # -X
        [1, 2, 6], [1, 6, 5],  # +X
    ], dtype=np.int32)
    f = ensure_outward(v, f)
    mid = np.full(len(f), MAT_IDX[mat], dtype=np.int32)
    return Mesh(v, f, mid)


def rounded_rect_2d(sx: float, sy: float, r: float, segs_per_corner: int = 8) -> np.ndarray:
    r = min(r, sx / 2.0 - 1e-4, sy / 2.0 - 1e-4)
    hx, hy = sx / 2.0 - r, sy / 2.0 - r
    pts = []
    corners = [
        (hx, hy, 0.0, math.pi / 2),
        (-hx, hy, math.pi / 2, math.pi),
        (-hx, -hy, math.pi, 3 * math.pi / 2),
        (hx, -hy, 3 * math.pi / 2, 2 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(segs_per_corner + 1):
            a = a0 + (a1 - a0) * i / segs_per_corner
            pts.append([cx + r * math.cos(a), cy + r * math.sin(a)])
    # Deduplicate adjacent identical points
    arr = np.array(pts, dtype=np.float64)
    keep = [0]
    for i in range(1, len(arr)):
        if np.linalg.norm(arr[i] - arr[keep[-1]]) > 1e-6:
            keep.append(i)
    if np.linalg.norm(arr[keep[-1]] - arr[keep[0]]) < 1e-6:
        keep.pop()
    return arr[keep]


def make_lofted_prism(rings: List[Tuple[np.ndarray, float]], mat="PLA_Mat_Siyah", cap_bottom=True, cap_top=True) -> Mesh:
    """Loft a closed solid through a sequence of (N, 2) 2D rings at heights z (monotonically increasing)."""
    n_rings = len(rings)
    n_pts = len(rings[0][0])
    verts = []
    for pts, z in rings:
        for p in pts:
            verts.append([p[0], p[1], z])
    faces = []
    # Side quads
    for r in range(n_rings - 1):
        b0 = r * n_pts
        b1 = (r + 1) * n_pts
        for i in range(n_pts):
            j = (i + 1) % n_pts
            faces.append([b0 + i, b0 + j, b1 + j])
            faces.append([b0 + i, b1 + j, b1 + i])
    # Caps (fan from centroid — valid for star-shaped / convex 2D profiles)
    if cap_bottom:
        pts0, z0 = rings[0]
        c_idx = len(verts)
        verts.append([float(np.mean(pts0[:, 0])), float(np.mean(pts0[:, 1])), z0])
        for i in range(n_pts):
            j = (i + 1) % n_pts
            faces.append([c_idx, j, i])
    if cap_top:
        pts1, z1 = rings[-1]
        c_idx = len(verts)
        b_top = (n_rings - 1) * n_pts
        verts.append([float(np.mean(pts1[:, 0])), float(np.mean(pts1[:, 1])), z1])
        for i in range(n_pts):
            j = (i + 1) % n_pts
            faces.append([c_idx, b_top + i, b_top + j])
    v = np.array(verts, dtype=np.float64)
    f = ensure_outward(v, np.array(faces, dtype=np.int32))
    return clean_mesh(Mesh(v, f, np.full(len(f), MAT_IDX[mat], dtype=np.int32)))


def make_rounded_box(sx: float, sy: float, sz: float, radius: float = 2.0, bevel: float = 0.5,
                     center=(0.0, 0.0, 0.0), segs: int = 8, mat="PLA_Mat_Siyah") -> Mesh:
    bevel = min(bevel, sz * 0.25, radius * 0.45)
    z0, z1 = -sz / 2.0, sz / 2.0
    if bevel > 1e-4:
        r_in = max(0.2, radius - bevel)
        p_in = rounded_rect_2d(sx - 2 * bevel, sy - 2 * bevel, r_in, segs)
        p_out = rounded_rect_2d(sx, sy, radius, segs)
        # Ensure identical vertex count
        if len(p_in) == len(p_out):
            rings = [
                (p_in, z0),
                (p_out, z0 + bevel),
                (p_out, z1 - bevel),
                (p_in, z1),
            ]
        else:
            rings = [(p_out, z0), (p_out, z1)]
    else:
        p_out = rounded_rect_2d(sx, sy, radius, segs)
        rings = [(p_out, z0), (p_out, z1)]
    m = make_lofted_prism(rings, mat=mat)
    return m.translate(*center)


def make_cylinder(r: float, h: float, segs: int = 40, center=(0.0, 0.0, 0.0),
                  bevel: float = 0.0, mat="PLA_Mat_Siyah") -> Mesh:
    angles = np.linspace(0, 2 * math.pi, segs, endpoint=False)
    unit = np.column_stack([np.cos(angles), np.sin(angles)])
    z0, z1 = -h / 2.0, h / 2.0
    if bevel > 1e-4 and bevel < min(r * 0.4, h * 0.35):
        rings = [
            (unit * (r - bevel), z0),
            (unit * r, z0 + bevel),
            (unit * r, z1 - bevel),
            (unit * (r - bevel), z1),
        ]
    else:
        rings = [(unit * r, z0), (unit * r, z1)]
    return make_lofted_prism(rings, mat=mat).translate(*center)


def make_frustum(r0: float, r1: float, h: float, segs: int = 40, center=(0.0, 0.0, 0.0), mat="PLA_Mat_Siyah") -> Mesh:
    angles = np.linspace(0, 2 * math.pi, segs, endpoint=False)
    unit = np.column_stack([np.cos(angles), np.sin(angles)])
    rings = [(unit * r0, -h / 2.0), (unit * r1, h / 2.0)]
    return make_lofted_prism(rings, mat=mat).translate(*center)


def make_hollow_tube(r_in: float, r_out: float, h: float, segs: int = 48, center=(0.0, 0.0, 0.0), mat="PLA_Mat_Siyah") -> Mesh:
    angles = np.linspace(0, 2 * math.pi, segs, endpoint=False)
    z0, z1 = -h / 2.0, h / 2.0
    verts = []
    for r, z in [(r_out, z0), (r_out, z1), (r_in, z1), (r_in, z0)]:
        for a in angles:
            verts.append([r * math.cos(a), r * math.sin(a), z])
    faces = []
    for ring in range(4):
        n_ring = (ring + 1) % 4
        b0 = ring * segs
        b1 = n_ring * segs
        for i in range(segs):
            j = (i + 1) % segs
            faces.append([b0 + i, b0 + j, b1 + j])
            faces.append([b0 + i, b1 + j, b1 + i])
    v = np.array(verts, dtype=np.float64)
    f = ensure_outward(v, np.array(faces, dtype=np.int32))
    return clean_mesh(Mesh(v, f, np.full(len(f), MAT_IDX[mat], dtype=np.int32))).translate(*center)


def make_knurled_ring(r_in: float, r_valley: float, r_peak: float, h: float, teeth: int = 36,
                      center=(0.0, 0.0, 0.0), mat="Pirinc_Altin") -> Mesh:
    """Real 3D axial-knurled brass ring with chamfered front/back rims and inner bore."""
    n = teeth * 2
    angles = np.linspace(0, 2 * math.pi, n, endpoint=False)
    r_knurl = np.array([r_peak if i % 2 == 0 else r_valley for i in range(n)])
    r_chamf = np.full(n, r_valley - 0.35)
    r_bore = np.full(n, r_in)

    z0, z1 = -h / 2.0, h / 2.0
    b = min(0.6, h * 0.12)
    profile = [
        (r_chamf, z0),
        (r_knurl, z0 + b),
        (r_knurl, z1 - b),
        (r_chamf, z1),
        (r_bore, z1),
        (r_bore, z0),
    ]
    verts = []
    for radii, z in profile:
        for i, a in enumerate(angles):
            verts.append([radii[i] * math.cos(a), radii[i] * math.sin(a), z])
    faces = []
    k = len(profile)
    for ring in range(k):
        n_ring = (ring + 1) % k
        b0 = ring * n
        b1 = n_ring * n
        for i in range(n):
            j = (i + 1) % n
            faces.append([b0 + i, b0 + j, b1 + j])
            faces.append([b0 + i, b1 + j, b1 + i])
    v = np.array(verts, dtype=np.float64)
    f = ensure_outward(v, np.array(faces, dtype=np.int32))
    return clean_mesh(Mesh(v, f, np.full(len(f), MAT_IDX[mat], dtype=np.int32))).translate(*center)


def make_socket_head_screw(d_head=5.5, h_head=3.0, d_shaft=3.0, h_shaft=2.0, mat="Paslanmaz_Celik") -> Mesh:
    """M3 Socket Head Cap Screw oriented along +Z (head base at Z=0, top at +h_head, shaft below at -h_shaft)."""
    parts = []
    # Outer cylinder head with chamfered top and recessed hex Allen socket
    segs = 24
    angles = np.linspace(0, 2 * math.pi, segs, endpoint=False)
    r_h = d_head / 2.0
    r_s = d_head * 0.28  # Allen hex across-corners
    # Hex radius mapped onto 24 angular samples for clean watertight single shell!
    r_hex = np.zeros(segs)
    for i, a in enumerate(angles):
        # Distance to hexagon boundary with circumradius r_s
        sector = (a % (math.pi / 3.0)) - math.pi / 6.0
        r_hex[i] = (r_s * math.cos(math.pi / 6.0)) / math.cos(sector)

    b = 0.35
    d_sock = h_head * 0.55
    profile = [
        (np.full(segs, r_h), 0.0),
        (np.full(segs, r_h), h_head - b),
        (np.full(segs, r_h - b), h_head),
        (r_hex, h_head),
        (r_hex, h_head - d_sock),
    ]
    verts = []
    for radii, z in profile:
        for i, a in enumerate(angles):
            verts.append([radii[i] * math.cos(a), radii[i] * math.sin(a), z])
    faces = []
    for ring in range(len(profile) - 1):
        b0 = ring * segs
        b1 = (ring + 1) * segs
        for i in range(segs):
            j = (i + 1) % segs
            faces.append([b0 + i, b0 + j, b1 + j])
            faces.append([b0 + i, b1 + j, b1 + i])
    # Cap bottom (Z=0) and socket bottom
    c_bot = len(verts)
    verts.append([0.0, 0.0, 0.0])
    for i in range(segs):
        j = (i + 1) % segs
        faces.append([c_bot, j, i])
    c_sock = len(verts)
    verts.append([0.0, 0.0, h_head - d_sock])
    b_last = (len(profile) - 1) * segs
    for i in range(segs):
        j = (i + 1) % segs
        faces.append([c_sock, b_last + i, b_last + j])

    v = np.array(verts, dtype=np.float64)
    f = ensure_outward(v, np.array(faces, dtype=np.int32))
    parts.append(clean_mesh(Mesh(v, f, np.full(len(f), MAT_IDX[mat], dtype=np.int32))))
    if h_shaft > 0.1:
        parts.append(make_cylinder(d_shaft / 2.0, h_shaft, segs=16, center=(0, 0, -h_shaft / 2.0), mat=mat))
    return merge_meshes(parts)


def make_pan_head_screw(d_head=6.4, h_head=2.4, d_shaft=3.2, h_shaft=1.5, mat="Paslanmaz_Celik") -> Mesh:
    """Phillips Pan-Head Stainless Screw oriented along +Z (seating face at Z=0)."""
    segs = 24
    angles = np.linspace(0, 2 * math.pi, segs, endpoint=False)
    unit = np.column_stack([np.cos(angles), np.sin(angles)])
    r = d_head / 2.0
    rings = [
        (unit * r, 0.0),
        (unit * r, h_head * 0.45),
        (unit * (r * 0.88), h_head * 0.78),
        (unit * (r * 0.62), h_head * 0.96),
        (unit * (r * 0.25), h_head),
    ]
    parts = [make_lofted_prism(rings, mat=mat)]
    # Subtle dark recessed Phillips cross mark (thin raised/embedded contrast strips just flush on dome)
    slot_w = d_head * 0.12
    slot_l = d_head * 0.56
    parts.append(make_box(slot_l, slot_w, 0.25, center=(0, 0, h_head - 0.02), mat="PLA_Mat_Siyah"))
    parts.append(make_box(slot_w, slot_l, 0.25, center=(0, 0, h_head - 0.02), mat="PLA_Mat_Siyah"))
    if h_shaft > 0.1:
        parts.append(make_cylinder(d_shaft / 2.0, h_shaft, segs=16, center=(0, 0, -h_shaft / 2.0), mat=mat))
    return merge_meshes(parts)


def make_hex_nut(across_flats=5.5, height=2.4, bore_r=1.5, mat="Paslanmaz_Celik") -> Mesh:
    r_out = across_flats / math.sqrt(3.0)
    return make_hollow_tube(bore_r, r_out, height, segs=6, mat=mat)


def make_cable_tube(ctrl_pts: List[Tuple[float, float, float]], radius: float = 0.8,
                    samples: int = 28, radial_segs: int = 10, mat="Kablo_Siyah") -> Mesh:
    """Smooth Catmull-Rom / quadratic-smoothed swept 3D tube with closed end caps."""
    pts = np.array(ctrl_pts, dtype=np.float64)
    # Piecewise smooth polyline via Catmull-Rom spline
    if len(pts) >= 3:
        ext = np.vstack([pts[0] * 2 - pts[1], pts, pts[-1] * 2 - pts[-2]])
        curve = []
        n_seg = len(pts) - 1
        per_seg = max(3, samples // n_seg)
        for i in range(n_seg):
            p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
            for s in range(per_seg):
                t = s / float(per_seg)
                t2, t3 = t * t, t * t * t
                q = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
                curve.append(q)
        curve.append(pts[-1])
        curve = np.array(curve, dtype=np.float64)
    else:
        curve = pts

    n_c = len(curve)
    tangents = np.zeros_like(curve)
    tangents[0] = curve[1] - curve[0]
    tangents[-1] = curve[-1] - curve[-2]
    for i in range(1, n_c - 1):
        tangents[i] = curve[i + 1] - curve[i - 1]
    norms = np.linalg.norm(tangents, axis=1, keepdims=True)
    tangents = tangents / np.maximum(norms, 1e-9)

    # Parallel-transport frames (Bishop frame) -> zero twist!
    ref = np.array([0.0, 0.0, 1.0]) if abs(tangents[0, 2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    N = np.cross(tangents[0], ref)
    N /= np.linalg.norm(N)
    B = np.cross(tangents[0], N)

    angles = np.linspace(0, 2 * math.pi, radial_segs, endpoint=False)
    ca, sa = np.cos(angles), np.sin(angles)
    verts = []
    for i in range(n_c):
        if i > 0:
            v = np.cross(tangents[i - 1], tangents[i])
            s_v = np.linalg.norm(v)
            if s_v > 1e-8:
                axis = v / s_v
                ang = math.atan2(s_v, float(np.dot(tangents[i - 1], tangents[i])))
                # Rodrigues rotation of N
                N = N * math.cos(ang) + np.cross(axis, N) * math.sin(ang) + axis * np.dot(axis, N) * (1 - math.cos(ang))
                N -= tangents[i] * np.dot(N, tangents[i])
                N /= np.linalg.norm(N)
                B = np.cross(tangents[i], N)
        for c, s in zip(ca, sa):
            verts.append(curve[i] + radius * (c * N + s * B))

    faces = []
    for i in range(n_c - 1):
        b0 = i * radial_segs
        b1 = (i + 1) * radial_segs
        for k in range(radial_segs):
            kn = (k + 1) % radial_segs
            faces.append([b0 + k, b0 + kn, b1 + kn])
            faces.append([b0 + k, b1 + kn, b1 + k])
    # End caps
    c0 = len(verts)
    verts.append(curve[0])
    for k in range(radial_segs):
        kn = (k + 1) % radial_segs
        faces.append([c0, kn, k])
    c1 = len(verts)
    verts.append(curve[-1])
    b_end = (n_c - 1) * radial_segs
    for k in range(radial_segs):
        kn = (k + 1) % radial_segs
        faces.append([c1, b_end + k, b_end + kn])

    v = np.array(verts, dtype=np.float64)
    f = ensure_outward(v, np.array(faces, dtype=np.int32))
    return clean_mesh(Mesh(v, f, np.full(len(f), MAT_IDX[mat], dtype=np.int32)))


# Atlas normalized UV rectangles (u0, v0, u1, v1) inside 2048x2048 pcb_labels_atlas.png
ATLAS_UV = {
    "servo_25kg":  (0.002, 0.002, 0.498, 0.248),
    "arduino_uno": (0.502, 0.002, 0.998, 0.330),
    "pca9685":     (0.002, 0.252, 0.498, 0.498),
    "mosfet":      (0.502, 0.334, 0.998, 0.584),
    "xl4016":      (0.002, 0.502, 0.498, 0.838),
    "orion_18650": (0.502, 0.588, 0.998, 0.838),
}


def make_uv_top_plate(sx: float, sy: float, z: float, cx: float, cy: float,
                      atlas_key: str, mat: str = "PCB_Silkscreen") -> Mesh:
    """Thin solid UV-mapped silkscreen layer sitting flush on top of a PCB (+Z face)."""
    hx, hy = sx / 2.0, sy / 2.0
    u0, v0, u1, v1 = ATLAS_UV[atlas_key]
    z0, z1 = z - 0.12, z + 0.08
    # Top (+Z) face with exact silkscreen UVs + minimal closed bottom shell so volume > 0
    verts = np.array([
        # Top face (0..3)
        [cx - hx, cy - hy, z1],  # bottom-left (-X, -Y) -> (u0, v1)
        [cx + hx, cy - hy, z1],  # bottom-right (+X, -Y) -> (u1, v1)
        [cx + hx, cy + hy, z1],  # top-right (+X, +Y) -> (u1, v0)
        [cx - hx, cy + hy, z1],  # top-left (-X, +Y) -> (u0, v0)
        # Bottom face (4..7)
        [cx - hx, cy - hy, z0],
        [cx + hx, cy - hy, z0],
        [cx + hx, cy + hy, z0],
        [cx - hx, cy + hy, z0],
    ], dtype=np.float64)
    uvs = np.array([
        [u0, v1], [u1, v1], [u1, v0], [u0, v0],
        [u0, v1], [u1, v1], [u1, v0], [u0, v0],
    ], dtype=np.float64)
    faces = np.array([
        [0, 1, 2], [0, 2, 3],  # +Z silkscreen top
        [4, 6, 5], [4, 7, 6],  # -Z bottom
        [4, 5, 1], [4, 1, 0],
        [5, 6, 2], [5, 2, 1],
        [6, 7, 3], [6, 3, 2],
        [7, 4, 0], [7, 0, 3],
    ], dtype=np.int32)
    mids = np.full(len(faces), MAT_IDX[mat], dtype=np.int32)
    return Mesh(verts, ensure_outward(verts, faces), mids, uvs)


def make_uv_battery_cylinder(r: float, length: float, segs: int = 32,
                             atlas_key: str = "orion_18650", mat: str = "PCB_Silkscreen") -> Mesh:
    """Horizontal cylinder along X (-length/2..+length/2) with cylindrical UV wrap for Orion 18650 label!"""
    u0, v0, u1, v1 = ATLAS_UV[atlas_key]
    hx = length / 2.0
    verts, uvs, faces = [], [], []
    # Side strip with (segs+1) columns so UV seam wraps cleanly without stretching
    for k in range(segs + 1):
        # Place logo center nicely facing +Z (top of battery!)
        ang = -math.pi * 0.5 + 2.0 * math.pi * k / segs
        cy_p = r * math.cos(ang)
        cz_p = r * math.sin(ang)
        vv = v0 + (v1 - v0) * (k / float(segs))
        verts.append([-hx, cy_p, cz_p])
        uvs.append([u0, vv])
        verts.append([hx, cy_p, cz_p])
        uvs.append([u1, vv])
    for k in range(segs):
        a0, a1 = 2 * k, 2 * k + 1
        b0, b1 = 2 * (k + 1), 2 * (k + 1) + 1
        faces.append([a0, a1, b1])
        faces.append([a0, b1, b0])
    # End caps
    c_l = len(verts); verts.append([-hx, 0.0, 0.0]); uvs.append([u0, 0.5 * (v0 + v1)])
    c_r = len(verts); verts.append([hx, 0.0, 0.0]); uvs.append([u1, 0.5 * (v0 + v1)])
    for k in range(segs):
        faces.append([c_l, 2 * (k + 1), 2 * k])
        faces.append([c_r, 2 * k + 1, 2 * (k + 1) + 1])
    v_arr = np.array(verts, dtype=np.float64)
    f_arr = ensure_outward(v_arr, np.array(faces, dtype=np.int32))
    return clean_mesh(Mesh(v_arr, f_arr, np.full(len(f_arr), MAT_IDX[mat], dtype=np.int32), np.array(uvs, dtype=np.float64)))


def make_textured_box_shell(sx: float, sy: float, sz: float, center=(0.0, 0.0, 0.0),
                            label_axes=("+Y", "-Y"), mat_label="Servo_Aluminyum_Magenta",
                            mat_side="Servo_Aluminyum_Duz") -> Mesh:
    """Anodized servo middle shell with dedicated UV-mapped quads pointing to Tile 1 of the atlas."""
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    cx, cy, cz = center
    u0, v0, u1, v1 = ATLAS_UV["servo_25kg"]
    face_defs = [
        ("-Z", [cx - hx, cy + hy, cz - hz], [cx + hx, cy + hy, cz - hz], [cx + hx, cy - hy, cz - hz], [cx - hx, cy - hy, cz - hz]),
        ("+Z", [cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz], [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz]),
        ("-Y", [cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz + hz], [cx - hx, cy - hy, cz + hz]),
        ("+Y", [cx + hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz + hz], [cx + hx, cy + hy, cz + hz]),
        ("-X", [cx - hx, cy + hy, cz - hz], [cx - hx, cy - hy, cz - hz], [cx - hx, cy - hy, cz + hz], [cx - hx, cy + hy, cz + hz]),
        ("+X", [cx + hx, cy - hy, cz - hz], [cx + hx, cy + hy, cz - hz], [cx + hx, cy + hy, cz + hz], [cx + hx, cy - hy, cz + hz]),
    ]
    verts, faces, mids, uvs = [], [], [], []
    for fname, p0, p1, p2, p3 in face_defs:
        idx = len(verts)
        verts.extend([p0, p1, p2, p3])
        faces.append([idx, idx + 1, idx + 2])
        faces.append([idx, idx + 2, idx + 3])
        is_lbl = fname in label_axes
        m_id = MAT_IDX[mat_label] if is_lbl else MAT_IDX[mat_side]
        mids.extend([m_id, m_id])
        if is_lbl:
            uvs.extend([[u0, v1], [u1, v1], [u1, v0], [u0, v0]])
        else:
            uvs.extend([[0.02, 0.02], [0.02, 0.02], [0.02, 0.02], [0.02, 0.02]])
    v = np.array(verts, dtype=np.float64)
    f = np.array(faces, dtype=np.int32)
    return Mesh(v, f, np.array(mids, dtype=np.int32), np.array(uvs, dtype=np.float64))


# =============================================================================
# 3. PROCEDURAL 2048x2048 SILKSCREEN & LABEL TEXTURE ATLAS (6 HIGH-RES TILES!)
# =============================================================================
def generate_pcb_labels_atlas(path: str) -> bytes:
    """
    Generates a razor-sharp 2048x2048 texture atlas containing realistic pinouts,
    inputs/outputs, silkscreen markings, and logos for ALL hardware modules:
      1. DS3225 25Kg DSSERVO Digital Servo (anodized magenta)
      2. Arduino Uno R3 (exact pinout: D9->LAZER, A4/A5->I2C, 5V, GND, VIN, USB-B)
      3. PCA9685 16-Ch PWM Driver (CH0 PAN, CH1 TILT, SCL/SDA/VCC/GND/V+, 0x40)
      4. Dual-MOSFET Laser Driver (DC+/DC-, PWM D9/GND, OUT+ LAZER+ / OUT- LAZER-)
      5. XL4016 300W Buck Converter (IN+ 8.2V, IN-, OUT+ 6.0V, OUT-, V-ADJ, I-ADJ)
      6. Orion Rechargeable 18650 3.7V Li-Ion Battery Wrap
    """
    S = 2048
    atlas = Image.new("RGB", (S, S), (28, 32, 38))

    def load_font(size, bold=True):
        cands = [
            "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf",
        ]
        for c in cands:
            if os.path.exists(c):
                return ImageFont.truetype(c, size)
        return ImageFont.load_default()

    # --- TILE 1: DS3225 25Kg DSSERVO (0..1024, 0..512) ---
    t1 = Image.new("RGB", (1024, 512), (176, 26, 86))
    arr = np.array(t1, dtype=np.float32)
    rng = np.random.default_rng(42)
    arr = np.clip(arr + np.linspace(-10, 14, 512)[:, None, None] + rng.normal(0, 2.2, (512, 1, 1)), 0, 255).astype(np.uint8)
    t1 = Image.fromarray(arr)
    d1 = ImageDraw.Draw(t1)
    d1.rectangle([18, 18, 1006, 494], outline=(232, 162, 192), width=4)
    d1.line([54, 290, 970, 290], fill=(240, 200, 218), width=5)
    f_big = load_font(225, True)
    for dx in (-5, -3, 0, 3, 5):
        for dy in (-5, -3, 0, 3, 5):
            d1.text((88 + dx, 42 + dy), "25", fill=(246, 232, 240), font=f_big)
    d1.text((88, 42), "25", fill=(168, 24, 82), font=f_big)
    d1.text((545, 76), "Kg", fill=(250, 238, 244), font=load_font(86, True))
    d1.text((545, 182), "Dc4.8-6.8v", fill=(244, 224, 234), font=load_font(48, False))
    cx, cy, rr = 148, 392, 62
    d1.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(248, 235, 242), width=8)
    d1.ellipse([cx - rr + 14, cy - rr + 14, cx + rr - 14, cy + rr - 14], outline=(248, 235, 242), width=5)
    d1.text((cx - 24, cy - 35), "S", fill=(250, 238, 244), font=load_font(62, True))
    d1.text((246, 326), "DSSERVO®", fill=(250, 238, 244), font=load_font(56, True))
    d1.text((246, 396), "DIGITAL SERVO", fill=(244, 220, 232), font=load_font(46, True))
    atlas.paste(t1, (0, 0))

    # --- TILE 2: ARDUINO UNO R3 SILKSCREEN (1024..2048, 0..680) ---
    t2 = Image.new("RGB", (1024, 680), (18, 82, 148))
    d2 = ImageDraw.Draw(t2)
    # Subtle copper trace grid & outer white silkscreen border
    for x in range(180, 960, 42):
        d2.line([x, 120, x + 28, 560], fill=(24, 96, 168), width=3)
    d2.rectangle([10, 10, 1014, 670], outline=(228, 238, 248), width=4)
    # Top Digital PWM Pin Silkscreen (matching exact Arduino Uno header order!)
    top_pins = ["SCL", "SDA", "AREF", "GND", "13", "12", "~11", "~10", "~9*", "8", "", "7", "~6", "~5", "4", "~3", "2", "TX1", "RX0"]
    f_pin = load_font(23, True)
    f_pin_sm = load_font(20, True)
    for i, lbl in enumerate(top_pins):
        if not lbl:
            continue
        px = 235 + i * 39
        is_used = lbl in ("~9*", "GND", "SCL", "SDA")
        pad_col = (250, 204, 21) if lbl == "~9*" else ((232, 184, 72) if is_used else (188, 198, 212))
        d2.ellipse([px - 9, 28, px + 9, 46], fill=pad_col, outline=(255, 255, 255), width=2)
        txt_col = (254, 240, 138) if lbl == "~9*" else (242, 248, 255)
        d2.text((px - 16, 56 + (i % 2) * 24), lbl, fill=txt_col, font=f_pin_sm)
    d2.text((430, 112), "DIGITAL  (PWM ~ )   |   D9 -> LAZER MOSFET", fill=(254, 240, 138), font=load_font(24, True))

    # Bottom Power & Analog Pin Silkscreen
    bot_pins = ["IOREF", "RST", "3.3V", "5V*", "GND*", "GND", "VIN", "", "A0", "A1", "A2", "A3", "A4*", "A5*"]
    for i, lbl in enumerate(bot_pins):
        if not lbl:
            continue
        px = 325 + i * 47
        is_hl = "*" in lbl
        pad_col = (250, 204, 21) if is_hl else (188, 198, 212)
        d2.ellipse([px - 9, 632, px + 9, 650], fill=pad_col, outline=(255, 255, 255), width=2)
        txt_col = (254, 240, 138) if is_hl else (242, 248, 255)
        d2.text((px - 18, 578 + (i % 2) * 24), lbl.replace("*", ""), fill=txt_col, font=f_pin_sm)
    d2.text((330, 540), "POWER (5V / GND -> PCA9685)", fill=(235, 244, 255), font=load_font(22, True))
    d2.text((690, 540), "ANALOG / I2C (A4:SDA A5:SCL)", fill=(254, 240, 138), font=load_font(22, True))

    # Left Port Labels (USB-B & DC Barrel Jack)
    d2.rounded_rectangle([24, 155, 230, 295], radius=10, outline=(235, 244, 255), width=3)
    d2.text((42, 188), "USB-B", fill=(255, 255, 255), font=load_font(38, True))
    d2.text((42, 236), "PC 115200", fill=(186, 230, 253), font=load_font(26, True))
    d2.rounded_rectangle([24, 440, 220, 575], radius=10, outline=(235, 244, 255), width=3)
    d2.text((42, 468), "DC IN", fill=(255, 255, 255), font=load_font(34, True))
    d2.text((42, 514), "7-12V", fill=(186, 230, 253), font=load_font(28, True))

    # Center Arduino Logo & Status LED Silkscreen
    d2.text((400, 235), "ARDUINO", fill=(248, 252, 255), font=load_font(74, True))
    d2.rounded_rectangle([760, 240, 910, 315], radius=12, fill=(248, 252, 255))
    d2.text((778, 252), "UNO", fill=(18, 82, 148), font=load_font(52, True))
    d2.text((406, 326), "R3  •  ATmega328P  •  LAZER TARET MCU", fill=(196, 224, 248), font=load_font(26, True))
    d2.text((310, 385), "ON ●   TX ●   RX ●   L ●", fill=(254, 240, 138), font=load_font(24, True))
    d2.text((820, 370), "ICSP", fill=(224, 236, 248), font=load_font(24, True))
    atlas.paste(t2, (1024, 0))

    # --- TILE 3: PCA9685 16-CH PWM SERVO DRIVER (0..1024, 512..1024) ---
    t3 = Image.new("RGB", (1024, 512), (20, 30, 54))
    d3 = ImageDraw.Draw(t3)
    d3.rectangle([10, 10, 1014, 502], outline=(216, 228, 244), width=4)
    # Top 4x4 Channel Banks Labels
    ch_groups = [("CH0:PAN  CH1:TILT  CH2  CH3", 95), ("CH4  CH5  CH6  CH7", 365), ("CH8  CH9  CH10  CH11", 590), ("CH12..CH15", 830)]
    for txt, gx in ch_groups:
        col = (254, 240, 138) if "PAN" in txt else (225, 236, 248)
        d3.text((gx, 32), txt, fill=col, font=load_font(22, True))
    d3.text((28, 84), "PWM", fill=(250, 204, 21), font=load_font(22, True))
    d3.text((28, 128), "V+", fill=(248, 113, 113), font=load_font(22, True))
    d3.text((28, 172), "GND", fill=(180, 195, 215), font=load_font(22, True))
    # Left I2C Input Header Silkscreen
    i2c_lbls = ["GND", "OE", "SCL(A5)", "SDA(A4)", "VCC(5V)", "V+"]
    for idx, il in enumerate(i2c_lbls):
        yy = 235 + idx * 42
        d3.ellipse([26, yy + 4, 42, yy + 20], fill=(232, 184, 72), outline=(255, 255, 255), width=2)
        d3.text((52, yy), il, fill=(254, 240, 138) if ("A4" in il or "A5" in il or "5V" in il) else (230, 238, 248), font=load_font(24, True))
    # Center Title & Power Terminal
    d3.text((255, 250), "PCA9685  16-Ch 12-Bit PWM", fill=(248, 252, 255), font=load_font(42, True))
    d3.text((255, 306), "I2C ADDR: 0x40   |   50 Hz SERVO DRIVER", fill=(147, 197, 253), font=load_font(28, True))
    d3.rounded_rectangle([420, 378, 660, 476], radius=8, outline=(134, 239, 172), width=3)
    d3.text((442, 392), "V+ (5V)   GND", fill=(134, 239, 172), font=load_font(28, True))
    d3.text((442, 434), "SERVO GÜÇ GİRİŞİ", fill=(220, 252, 231), font=load_font(22, True))
    d3.text((740, 412), "1000µF", fill=(186, 230, 253), font=load_font(34, True))
    atlas.paste(t3, (0, 512))

    # --- TILE 4: DUAL-MOSFET LASER DRIVER (1024..2048, 680..1200) ---
    t4 = Image.new("RGB", (1024, 520), (20, 88, 158))
    d4 = ImageDraw.Draw(t4)
    d4.rectangle([12, 12, 1012, 508], outline=(232, 242, 252), width=5)
    # Left Input Terminal Silkscreen
    d4.rounded_rectangle([32, 70, 275, 445], radius=12, outline=(186, 230, 253), width=4)
    d4.text((54, 110), "GİRİŞ", fill=(186, 230, 253), font=load_font(34, True))
    d4.text((54, 175), "VIN +", fill=(254, 202, 202), font=load_font(44, True))
    d4.text((54, 325), "GND -", fill=(226, 232, 240), font=load_font(44, True))
    # Right Output Terminal Silkscreen
    d4.rounded_rectangle([735, 70, 990, 445], radius=12, outline=(254, 240, 138), width=4)
    d4.text((758, 110), "LAZER", fill=(254, 240, 138), font=load_font(34, True))
    d4.text((758, 175), "OUT +", fill=(254, 202, 202), font=load_font(44, True))
    d4.text((758, 325), "OUT -", fill=(226, 232, 240), font=load_font(44, True))
    # Center Info + Trigger Input
    d4.text((318, 76), "DUAL MOSFET", fill=(255, 255, 255), font=load_font(52, True))
    d4.text((330, 144), "D4184  PWM  15A", fill=(186, 230, 253), font=load_font(38, True))
    d4.rounded_rectangle([320, 355, 695, 465], radius=10, outline=(254, 240, 138), width=3)
    d4.text((342, 372), "TRIG / PWM: Arduino D9", fill=(254, 240, 138), font=load_font(30, True))
    d4.text((342, 416), "GND -> ORTAK TOPRAK", fill=(226, 232, 240), font=load_font(26, True))
    atlas.paste(t4, (1024, 680))

    # --- TILE 5: XL4016 300W 9A BUCK CONVERTER (0..1024, 1024..1720) ---
    t5 = Image.new("RGB", (1024, 696), (22, 86, 52))
    d5 = ImageDraw.Draw(t5)
    d5.rectangle([12, 12, 1012, 684], outline=(228, 248, 236), width=5)
    # Left 4-Pin Terminal Markings
    terms = [("IN + (8.2V)", 155, (254, 202, 202)), ("IN - (GND)", 270, (226, 232, 240)),
             ("OUT + (5.0V)", 395, (254, 240, 138)), ("OUT - (GND)", 510, (226, 232, 240))]
    for txt, yy, col in terms:
        d5.text((28, yy), txt, fill=col, font=load_font(34, True))
    # Center Title & Ratings
    d5.text((285, 42), "XL4016  300W  9A  BUCK", fill=(250, 254, 252), font=load_font(44, True))
    d5.text((285, 610), "DC-DC STEP-DOWN  •  IN: 5-40V -> OUT: 5.0V", fill=(187, 247, 208), font=load_font(30, True))
    # Right Trimpot Labels
    d5.rounded_rectangle([760, 165, 995, 315], radius=10, outline=(147, 197, 253), width=3)
    d5.text((780, 192), "V-ADJ", fill=(147, 197, 253), font=load_font(42, True))
    d5.text((780, 250), "VOLTAJ", fill=(224, 242, 254), font=load_font(28, True))
    d5.rounded_rectangle([760, 365, 995, 515], radius=10, outline=(147, 197, 253), width=3)
    d5.text((780, 392), "I-ADJ", fill=(147, 197, 253), font=load_font(42, True))
    d5.text((780, 450), "AKIM", fill=(224, 242, 254), font=load_font(28, True))
    atlas.paste(t5, (0, 1024))

    # --- TILE 6: ORION RECHARGEABLE 18650 3.7V BATTERY WRAP (1024..2048, 1200..1720) ---
    t6 = Image.new("RGB", (1024, 520), (240, 242, 246))
    d6 = ImageDraw.Draw(t6)
    # Purple negative band on left (0..215)
    d6.rectangle([0, 0, 215, 520], fill=(116, 62, 178))
    d6.line([215, 0, 215, 520], fill=(32, 34, 40), width=6)
    d6.text((34, 185), "18650", fill=(248, 244, 255), font=load_font(44, True))
    d6.text((48, 245), "3.7V", fill=(248, 244, 255), font=load_font(42, True))
    d6.text((78, 305), "(-)", fill=(235, 225, 250), font=load_font(38, True))
    # White main wrap with bold black ORION RECHARGEABLE branding (matching 20261125_133338.jpg!)
    d6.text((285, 145), "—ORION—", fill=(18, 20, 26), font=load_font(118, True))
    d6.text((310, 286), "RECHARGEABLE", fill=(24, 28, 36), font=load_font(56, True))
    d6.text((335, 365), "Li-Ion  /  Lithium Ion Battery   (+)", fill=(70, 76, 88), font=load_font(32, True))
    atlas.paste(t6, (1024, 1200))

    atlas.save(path, format="PNG")
    # Also save legacy servo_label_25kg.png for backwards compatibility
    t1.save(os.path.join(os.path.dirname(path), "servo_label_25kg.png"), format="PNG")
    buf = io.BytesIO()
    atlas.save(buf, format="PNG")
    return buf.getvalue()


# =============================================================================
# 4. EXACT PARAMETRIC PARTS (FROM VIDEO FORENSIC ANALYSIS)
# =============================================================================
Z_BASE_TOP = 8.0          # Top of 200x200x8mm base plate
Z_PEDESTAL_LEDGE = 41.0   # Top flat flange ledge of conical pan pedestal
Z_PAN_HORN_TOP = 60.0     # Bottom of U-bracket sitting on Pan 25T horn
Z_TILT_PIVOT = 106.0      # Tilt rotation axis height above Z=0
DEFAULT_TILT_DEG = 26.0   # Iconic upward presentation pose matching the user's video!


def build_base_plate() -> Mesh:
    """01: 200x200x8mm rounded matte-black 3D-printed base plate (Z = 0..8)."""
    return make_rounded_box(200.0, 200.0, 8.0, radius=14.0, bevel=0.8,
                            center=(0.0, 0.0, 4.0), segs=12, mat="PLA_Dokulu_Siyah")


def build_conical_pan_pedestal() -> Mesh:
    """
    02: Distinctive flared conical Pan Servo Pedestal (Z = 8..41mm):
      - Ø116mm circular mounting flange (3.8mm thick)
      - Open front & rear windows showcasing the DS3225 25Kg magenta body
      - Left & right concave-swept buttress cheeks rising smoothly to the flat servo mounting ledges
      - Rectangular servo cable exit slot in the +X cheek (viewer's left from front)
    """
    parts = []
    # 1. Circular base flange (Z = 8.0..11.8)
    parts.append(make_cylinder(58.0, 3.8, segs=64, center=(0.0, 0.0, Z_BASE_TOP + 1.9), bevel=0.45, mat="PLA_Mat_Siyah"))

    # 2. Left (-X) and Right (+X) concave-swept buttress cheeks (Z = 11.4 .. 41.0)
    #    Each cheek starts at the circular flange arc and sweeps inward along a concave curve (1-t)^2.25
    #    to meet the horizontal servo mounting ledge (|X| = 20.5..31.5, Y = -12.5..+12.5) at Z = 41.0!
    n_z = 16
    n_arc = 14
    for sign_x in (-1.0, 1.0):
        # For the +X cheek (viewer's left in front view), split Z around the cable slot (Z = 16..26, Y = -4..+4)
        # by building a full swept solid buttress + recessed dark cable cutout recess or split pillars!
        # Building split front/back swept cheeks on the +X side leaves a REAL through-slot for the Pan servo cable!
        if sign_x > 0:
            # Lower solid skirt Z = 11.4..16.5, Middle split front/rear walls Z = 16.5..26.5 (cable slot in Y=[-4.5, +4.5]),
            # Upper solid bridge Z = 26.5..41.0!
            z_bands = [
                (11.4, 16.8, "full"),
                (16.6, 26.6, "front_half"),
                (16.6, 26.6, "rear_half"),
                (26.4, 41.0, "full"),
            ]
        else:
            z_bands = [(11.4, 41.0, "full")]

        for z_lo, z_hi, mode in z_bands:
            steps = max(5, int((z_hi - z_lo) / 2.2))
            rings = []
            for k in range(steps + 1):
                z = z_lo + (z_hi - z_lo) * k / steps
                t = (z - 11.4) / (41.0 - 11.4)
                curve = (1.0 - t) ** 2.25
                x_in = 20.4
                r_out_x = 31.2 + (50.5 - 31.2) * curve
                y_half_in = 12.2 + (22.0 - 12.2) * curve
                y_half_out = 11.2 + (36.0 - 11.2) * curve

                if mode == "full":
                    y_min_in, y_max_in = -y_half_in, y_half_in
                    y_min_out, y_max_out = -y_half_out, y_half_out
                elif mode == "front_half":
                    y_min_in, y_max_in = 4.2, y_half_in
                    y_min_out, y_max_out = 4.2, y_half_out
                else:  # rear_half
                    y_min_in, y_max_in = -y_half_in, -4.2
                    y_min_out, y_max_out = -y_half_out, -4.2

                # Build clean 2D contour for this slice (inner straight face + curved outer arc)
                pts = []
                # Inner edge (from y_min_in to y_max_in)
                pts.append([sign_x * x_in, y_min_in])
                # Curved transition along outer arc from y_min_out to y_max_out
                for a_i in range(n_arc + 1):
                    u = a_i / float(n_arc)
                    yy = y_min_out + (y_max_out - y_min_out) * u
                    # Subtle circular arc curvature matching the Ø116 base
                    arc_bow = math.sqrt(max(0.0, 1.0 - (yy / max(y_half_out * 1.18, 1.0)) ** 2))
                    xx = x_in + (r_out_x - x_in) * (0.45 + 0.55 * arc_bow)
                    pts.append([sign_x * xx, yy])
                pts.append([sign_x * x_in, y_max_in])
                pts_arr = np.array(pts, dtype=np.float64)
                if sign_x < 0:
                    pts_arr = pts_arr[::-1]
                rings.append((pts_arr, z))
            parts.append(make_lofted_prism(rings, mat="PLA_Mat_Siyah"))

    # 3. Front & Rear thin side-framing curved gusset ribs flanking the open 25Kg window
    #    (Visible in crop_base_front.jpg framing the left & right edges of the 25Kg label!)
    for sign_y in (-1.0, 1.0):
        for sign_x in (-1.0, 1.0):
            rings = []
            for k in range(11):
                t = k / 10.0
                z = 11.4 + (41.0 - 11.4) * t
                curve = (1.0 - t) ** 2.3
                y0 = 10.6
                y1 = 12.2 + (29.5 - 12.2) * curve
                x0 = 19.6
                x1 = 22.8 + (28.5 - 22.8) * curve
                pts = np.array([
                    [sign_x * x0, sign_y * y0],
                    [sign_x * x1, sign_y * y0],
                    [sign_x * x1, sign_y * y1],
                    [sign_x * x0, sign_y * y1],
                ], dtype=np.float64)
                if sign_x * sign_y < 0:
                    pts = pts[::-1]
                rings.append((pts, z))
            parts.append(make_lofted_prism(rings, mat="PLA_Mat_Siyah"))

    # 4. Internal floor shelf supporting the bottom of the Pan Servo (Z = 11.4..13.5)
    parts.append(make_box(42.0, 22.0, 2.2, center=(0.0, 0.0, 12.4), mat="PLA_Mat_Siyah"))

    return merge_meshes(parts)


def build_base_fasteners() -> Mesh:
    """4x M4 Pan-Head Base Screws (cardinal positions on Ø100 bolt circle) + 4x M3 Pan Servo Socket Screws."""
    parts = []
    # 4 base flange mounting screws (Front, Back, Left, Right at R = 49.5mm)
    for x, y in [(0, 49.5), (0, -49.5), (49.5, 0), (-49.5, 0)]:
        parts.append(make_pan_head_screw(d_head=7.4, h_head=2.7, d_shaft=3.8, h_shaft=1.0).translate(x, y, Z_BASE_TOP + 3.8))
    # 4 Pan Servo flange socket head cap screws sitting on top of DS3225 flanges (Z = 43.5)
    for sx in (-24.75, 24.75):
        for sy in (-5.0, 5.0):
            parts.append(make_socket_head_screw(d_head=5.2, h_head=2.8, d_shaft=2.8, h_shaft=1.5).translate(sx, sy, 43.5))
    return merge_meshes(parts)


def build_ds3225_servo(label_orientation="pan") -> Mesh:
    """
    High-fidelity DS3225MG 25Kg Digital Servo (40.0 x 20.0 x 40.5 mm body + 54.5mm flanges + spline).
    Local coords before orientation:
      - X: length 40.0mm (-20..+20), flanges -27.25..+27.25
      - Y: width  20.0mm (-10..+10)
      - Z: height 40.5mm (0..40.5):
           0.0..7.5   Bottom black cap
           7.5..27.5  Magenta anodized aluminum middle body (with UV-mapped 25Kg labels on +Y and -Y!)
           27.5..30.0 Mounting flanges
           30.0..40.5 Upper black cap
           40.5..42.5 Output boss + 42.5..46.5 25T brass spline
    """
    parts = []
    # Bottom black nylon cap (with subtle corner chamfer)
    parts.append(make_rounded_box(40.0, 20.0, 6.8, radius=1.2, bevel=0.35, center=(0, 0, 3.4), segs=4, mat="Servo_Plastik_Siyah"))
    # Magenta anodized aluminum middle shell (22.0mm height, UV-mapped on +Y and -Y faces!)
    parts.append(make_textured_box_shell(40.2, 20.1, 22.0, center=(0, 0, 17.8),
                                         label_axes=("+Y", "-Y"),
                                         mat_label="Servo_Aluminyum_Magenta",
                                         mat_side="Servo_Aluminyum_Duz"))
    # Upper black nylon housing (from mounting flange bottom up to top)
    parts.append(make_rounded_box(40.0, 20.0, 11.7, radius=1.2, bevel=0.4, center=(0, 0, 34.65), segs=4, mat="Servo_Plastik_Siyah"))
    # Left & Right mounting flanges (Z = 28.8..31.3)
    parts.append(make_rounded_box(54.5, 20.0, 2.5, radius=1.2, bevel=0.25, center=(0, 0, 30.05), segs=4, mat="Servo_Plastik_Siyah"))
    # Cable strain-relief grommet at +X end (Z = 5.0)
    parts.append(make_box(3.5, 6.0, 4.0, center=(21.2, 0.0, 5.2), mat="Servo_Plastik_Siyah"))
    # Output gear boss & 25T brass spline
    shaft_x = 0.0 if label_orientation == "pan" else -10.0
    parts.append(make_cylinder(6.0, 2.2, segs=24, center=(shaft_x, 0.0, 41.5), bevel=0.3, mat="Servo_Plastik_Siyah"))
    parts.append(make_cylinder(3.0, 4.5, segs=25, center=(shaft_x, 0.0, 44.2), bevel=0.2, mat="Pirinc_Altin"))
    # 4 tiny black case-assembly corner screws on bottom cap
    for sx in (-16.5, 16.5):
        for sy in (-6.5, 6.5):
            parts.append(make_cylinder(1.2, 0.8, segs=10, center=(sx, sy, 0.2), mat="Paslanmaz_Celik"))
    return merge_meshes(parts)


def build_pan_servo_placed() -> Mesh:
    """03: Pan DS3225 Servo placed inside the Conical Pedestal (Z_bottom = 12.2mm so flanges sit flush at Z=41.0)."""
    return build_ds3225_servo("pan").translate(0.0, 0.0, 12.2)


def build_u_bracket_yoke() -> Mesh:
    """
    04: 3D-printed matte-black U-Bracket Yoke sitting on the Pan Servo horn (Z = 60..124mm).
      - Outer span X = -29.0..+29.0 (58mm), inner span = 47.0mm (arm thickness 5.5mm)
      - Depth Y = -15.0..+15.0 (30mm)
      - Bottom horizontal web Z = 60.0..66.0 (6mm thick) with horn clearance recess
      - Arms rise to Z = 124.0 with rounded top corners (R = 3.5mm)
    """
    parts = []
    # Bottom horizontal plate (with bevel)
    parts.append(make_rounded_box(58.0, 30.0, 6.0, radius=2.5, bevel=0.5, center=(0.0, 0.0, 63.0), segs=6, mat="PLA_Mat_Siyah"))

    # Two vertical arms (extruded in X, rounded profile in Y-Z plane!)
    # Arm shape in Y-Z: Y in [-15, +15], Z in [63, 124], rounded top corners R=3.8mm
    arm_profile_yz = rounded_rect_2d(30.0, 61.0, r=3.8, segs_per_corner=6)
    for sign_x in (-1.0, 1.0):
        # Extrude along Z then rotate into Y-Z plane
        arm_raw = make_lofted_prism([(arm_profile_yz, -2.75), (arm_profile_yz, 2.75)], mat="PLA_Mat_Siyah")
        # Map local (x->Y, y->Z, z->X): rotate Y by 90°, then Z by 90°
        # Easier: directly transform vertices! (lx, ly, lz) -> (lz, lx, ly)
        v = arm_raw.verts.copy()
        new_v = np.column_stack([v[:, 2], v[:, 0], v[:, 1]])
        # Check orientation sign: det([[0,0,1],[1,0,0],[0,1,0]]) = +1 -> preserves outward winding!
        arm_raw.verts = new_v
        arm_raw.translate(sign_x * 26.25, 0.0, 93.5)
        parts.append(arm_raw)

    # Inner reinforcement fillets at the two 90° bottom corners of the U-bracket
    for sign_x in (-1.0, 1.0):
        parts.append(make_box(3.5, 29.0, 3.5, center=(sign_x * 22.0, 0.0, 67.2), mat="PLA_Mat_Siyah"))

    return merge_meshes(parts)


def build_25t_servo_horn() -> Mesh:
    """
    Shared DS3225MG 25T CNC Aluminum Clamping Single-Arm Servo Horn (identical part used for BOTH Pan & Tilt!).
    Local coordinates:
      - Spline clamping hub centered at (0, 0), height Z = -5.5..0.0 (Z=0.0 is flat mounting face against bracket)
      - Single tapered arm extends along -X from X = 0 to X = -24.5 mm (Z = -3.2..0.0, flush at Z=0.0!)
      - Includes split clamping hub collar with side pinch bolt + tapered arm with 2 M3 mounting holes/bosses.
    """
    parts = []
    # 1. Rounded spline clamping hub at (0, 0), Z = -5.5..0.0 (Ø9.8mm, flat top flush with bracket)
    parts.append(make_cylinder(4.9, 5.5, segs=28, center=(0.0, 0.0, -2.75), bevel=0.35, mat="Aluminyum_Gumus"))
    #    Side clamping lug extending slightly toward +X (+4.5..+7.2) with pinch split & miniature M2.5 socket screw
    parts.append(make_rounded_box(4.6, 8.2, 5.2, radius=1.2, bevel=0.3, center=(4.2, 0.0, -2.75), segs=4, mat="Aluminyum_Gumus"))
    parts.append(make_box(3.4, 0.9, 5.4, center=(5.2, 0.0, -2.75), mat="Servo_Plastik_Siyah"))  # split clamp gap
    parts.append(make_cylinder(1.5, 8.8, segs=14, mat="Paslanmaz_Celik").rotate_x(90).translate(5.0, 0.0, -2.75))

    # 2. Tapered single-arm tongue extending along -X (X = 0 .. -24.0, Z = -3.2..0.0)
    #    Smoothly lofted trapezoidal rounded arm (width 9.6mm at hub -> 6.8mm at tip)
    arm_pts = []
    n_tip = 10
    # Tip semicircle centered at (-21.0, 0), radius 3.4mm
    for i in range(n_tip + 1):
        a = math.pi / 2.0 + math.pi * i / n_tip
        arm_pts.append([-21.0 + 3.4 * math.cos(a), 3.4 * math.sin(a)])
    # Hub semicircle centered at (0, 0), radius 4.8mm
    for i in range(n_tip + 1):
        a = -math.pi / 2.0 + math.pi * i / n_tip
        arm_pts.append([4.8 * math.cos(a), 4.8 * math.sin(a)])
    arm_2d = np.array(arm_pts, dtype=np.float64)
    # Slight bevel on bottom edge (-3.2) and flush mounting face at Z = 0.0
    arm_in = arm_2d * 0.96
    parts.append(make_lofted_prism([
        (arm_in, -3.2),
        (arm_2d, -2.85),
        (arm_2d, -0.25),
        (arm_in, 0.0),
    ], mat="Aluminyum_Gumus"))

    #    Dark recessed M3 mounting hole indicators at X = -16.0 and X = -20.5 (standard DS3225 horn hole pitch!)
    for hx in (-16.0, -20.5):
        parts.append(make_cylinder(1.4, 3.3, segs=14, center=(hx, 0.0, -1.6), mat="Servo_Plastik_Siyah"))

    return merge_meshes(parts)


def build_yoke_hardware() -> Mesh:
    """
    Identical 25T CNC Aluminum Single-Arm Servo Horns for BOTH Pan and Tilt axes + matching U-bracket fasteners:
      1. Pan 25T Single-Arm Horn bolted horizontally underneath the U-bracket floor (arm along -X, 1x M3 Phillips screw at X=-16)
      2. Tilt 25T Single-Arm Horn bolted vertically inside the -X U-arm (arm along -Z, 1x M3 Phillips screw at Z=90 + nut)
      3. Smooth outer +X U-arm matching real video (tilt_horn_rear2_19.8s.jpg)
    """
    parts = []

    # 1. PAN 25T CNC Aluminum Single-Arm Servo Horn (identical part to Tilt horn!)
    #    Flat mounting face sits flush against underside of U-bracket floor at Z = 60.0, arm extending along -X!
    pan_horn = build_25t_servo_horn().translate(0.0, 0.0, Z_PAN_HORN_TOP)
    parts.append(pan_horn)
    #    Single silver M3 Phillips pan-head screw inside U-bracket floor at X = -16.0 (matching pan_horn_front_5.6s.jpg!)
    parts.append(make_pan_head_screw(d_head=5.8, h_head=2.1, d_shaft=3.0, h_shaft=8.5)
                 .translate(-16.0, 0.0, 66.0))
    #    Dark center spline access hole & recessed shaft screw at X = 0.0
    parts.append(make_cylinder(3.4, 0.7, segs=20, center=(0.0, 0.0, 65.8), mat="Servo_Plastik_Siyah"))
    parts.append(make_socket_head_screw(d_head=4.6, h_head=1.8, d_shaft=2.5, h_shaft=2.0, mat="Servo_Plastik_Siyah")
                 .translate(0.0, 0.0, 64.0))

    # 2. TILT 25T CNC Aluminum Single-Arm Servo Horn (EXACT SAME PART, rotated 90° onto inside of -X U-arm!)
    #    Map local horn (flat face Z=0 -> X=-23.5 inside -X arm, hub Z=-5.5..0 -> X=-18.0..-23.5, arm -X -> -Z downward!)
    #    rotate_y(-90): (x, y, z) -> (-z, y, x):
    #      local Z in [-5.5, 0] -> X in [0, +5.5] (wait: we want flat face at X = -23.5 and hub protruding to +X = -18.0!)
    #    rotate_y(+90): (x, y, z) -> (+z, y, -x):
    #      local Z = 0 -> X = 0, Z = -5.5 -> X = -5.5 (protrudes toward -X — backwards!)
    #    rotate_y(-90) then translate(-23.5, 0, Z_TILT_PIVOT):
    #      local Z = 0 -> X = 0 -> -23.5 (FLUSH against inside of -X arm!)
    #      local Z = -5.5 -> X = +5.5 -> -18.0 (protrudes toward +X onto Tilt servo spline at X=-17.5!)
    #      local X = -24.0 (arm tip) -> Z = -24.0 -> Z_TILT_PIVOT - 24.0 = 82.0 (arm extends straight DOWNWARD!)
    tilt_horn = build_25t_servo_horn().rotate_y(-90).translate(-23.5, 0.0, Z_TILT_PIVOT)
    parts.append(tilt_horn)

    #    Outer -X arm visible recessed center shaft screw (Z = 106) & single silver Phillips horn locking screw (Z = 90)
    parts.append(make_socket_head_screw(d_head=5.2, h_head=2.0, d_shaft=3.0, h_shaft=2.0, mat="Servo_Plastik_Siyah")
                 .rotate_y(-90).translate(-29.0, 0.0, Z_TILT_PIVOT))
    parts.append(make_pan_head_screw(d_head=5.8, h_head=2.1, d_shaft=3.0, h_shaft=9.5, mat="Paslanmaz_Celik")
                 .rotate_y(-90).translate(-29.0, 0.0, Z_TILT_PIVOT - 16.0))
    #    Inner M3 locking nut/washer protruding on inside of Tilt horn (matching tilt_horn_rear_17.0s.jpg!)
    parts.append(make_hex_nut(5.5, 2.5, 1.5).rotate_y(90).translate(-19.0, 0.0, Z_TILT_PIVOT - 16.0))

    # 3. Internal coaxial support boss on inside of +X arm (outer +X arm stays clean & smooth as in video!)
    parts.append(make_cylinder(4.0, 1.8, segs=20, mat="PLA_Mat_Siyah").rotate_y(90).translate(23.2, 0.0, Z_TILT_PIVOT))

    return merge_meshes(parts)


# --- Tilt-Local Components (Origin = Tilt Pivot (0, 0, 0), Optical Axis = +Y, Up = +Z) ---
def build_tilt_servo_local() -> Mesh:
    """
    05: Tilt DS3225 25Kg Servo in Tilt-local coordinates (centered on Tilt pivot at (0,0,0)):
      - Output shaft points to -X (at Y=0, Z=0) engaging the fixed aluminum horn on the -X arm!
      - 40mm body extends along Y: Y = -30.0 (rear cable exit) to Y = +10.0 (front)
      - 20mm thickness along Z: Z = -10.0..+10.0
      - 40.5mm height along X: X = -17.5 (top/shaft face) to X = +23.0 (bottom face)
      - Magenta 25Kg label sits cleanly on +Z (top/rear face) and -Z (bottom face)!
    """
    # Start with standard servo (X=40mm, Y=20mm, Z=40.5mm, shaft at (-10, 0, +42.5), labels on ±Y)
    s = build_ds3225_servo("tilt")
    # Transform local servo -> Tilt-local:
    #   Want servo +Z (top/shaft, 0..40.5) -> -X (so bottom at X=+23.0, top at X=-17.5)
    #   Want servo X (-20..+20, shaft at -10) -> -Y (Wait: shaft at Y=0, front at Y=+10, rear at Y=-30 -> servo_x=-10 maps to Y=0, servo_x=-20 maps to Y=+10, servo_x=+20 maps to Y=-30 -> Y = -(servo_x + 10)!)
    #   Want servo Y (-10..+10, labels!) -> +Z (-10..+10)
    # Check rotation matrix R:
    #   new_x = -z  (0 -> 0, 40.5 -> -40.5)
    #   new_y = -x  (-20 -> +20, +20 -> -20)
    #   new_z = +y  (-10 -> -10, +10 -> +10)
    # Check determinant of [[0,0,-1],[-1,0,0],[0,1,0]]: det = -1 * (0 - (-1)*0)... wait:
    #   row0=(0,0,-1), row1=(-1,0,0), row2=(0,1,0): det = -1 * ((-1)*1 - 0) = +1! Proper right-handed rotation!!
    v = s.verts
    new_v = np.column_stack([23.0 - v[:, 2], -(v[:, 0] + 10.0), v[:, 1]])
    s.verts = new_v
    return s


def build_camera_carrier_plate_local() -> Mesh:
    """
    06: 3D-printed Camera & Laser Carrier Plate + Rear Tilt Servo Saddle (Tilt-local coords):
      - Main Carrier Plate: 62 x 62 x 7mm (X = -31..+31, Y = +21.5..+28.5, Z = -30..+32)
      - Rear Servo Saddle/Sleeve wrapping around the front of the Tilt Servo (Y = +4..+22)
        with flange-mounting boss + 2x M3 socket screws visible in frame_05!
      - Top horizontal shelf (Y = +13..+28.5, Z = +26..+32) supporting the Laser Clamp!
    """
    parts = []
    # Main front textured square carrier plate
    parts.append(make_rounded_box(62.0, 7.0, 62.0, radius=1.8, bevel=0.5, center=(0.0, 25.0, 1.0), segs=4, mat="PLA_Dokulu_Siyah"))

    # Top horizontal mounting shelf for the Laser Clamp (protruding rearward at top of plate)
    parts.append(make_rounded_box(42.0, 16.5, 6.0, radius=1.5, bevel=0.4, center=(0.0, 20.0, 29.0), segs=4, mat="PLA_Mat_Siyah"))

    # Rear Servo Saddle / Adapter Block connecting Carrier Plate solidly to the Tilt Servo front flange & body
    # Center bridge behind plate (Y = +10.2..+22.0, X = -17.5..+22.5, Z = -12.5..+12.5)
    parts.append(make_rounded_box(40.0, 12.0, 24.5, radius=1.5, bevel=0.4, center=(2.5, 16.2, 0.0), segs=4, mat="PLA_Mat_Siyah"))
    # Upper & lower sleeve lips gripping the front 6mm of the Tilt Servo
    parts.append(make_box(40.5, 8.0, 3.2, center=(2.5, 8.0, 11.4), mat="PLA_Mat_Siyah"))
    parts.append(make_box(40.5, 8.0, 3.2, center=(2.5, 8.0, -11.4), mat="PLA_Mat_Siyah"))
    # Flange-clamping ear block (X = -12..-4.5, Y = +10..+21.5, Z = -10.5..+10.5) matching frame_05!
    parts.append(make_box(8.0, 11.5, 21.0, center=(-8.5, 15.8, 0.0), mat="PLA_Mat_Siyah"))
    # 2x M3 Socket Head Screws bolting Tilt Servo front flange into carrier block (visible in frame_05!)
    for sz in (-5.0, 5.0):
        parts.append(make_socket_head_screw(d_head=5.0, h_head=2.5, d_shaft=2.8, h_shaft=3.0)
                     .rotate_y(-90).translate(-12.5, 14.8, sz))

    # 4 corner standoff bosses on front face of carrier plate (Y = 28.5..30.5)
    for sx in (-16.5, 16.5):
        for sz in (-15.5, 17.5):
            parts.append(make_cylinder(4.2, 2.2, segs=18, mat="PLA_Mat_Siyah")
                         .rotate_x(90).translate(sx, 29.5, sz))

    return merge_meshes(parts)


def build_camera_back_frame_local() -> Mesh:
    """07a: Rear 44x44x4.5mm 3D-printed camera enclosure frame (Y = +30.5..+35.0, centered at Z=+1.0)."""
    return make_rounded_box(44.5, 4.5, 44.5, radius=3.5, bevel=0.4, center=(0.0, 32.75, 1.0), segs=8, mat="PLA_Mat_Siyah")


def build_camera_front_cover_local() -> Mesh:
    """
    07b: Front 44.5x44.5x5.0mm 3D-printed camera faceplate with:
      - Central 15x15mm square cutout for the M12 lens mount
      - Bottom-center 11.4x10mm notch for the White 4-pin JST-XH USB connector!
      Clean abutting blocks with ZERO interior gaps so PCB never bleeds through.
    """
    parts = []
    yc = 39.5  # spans Y = +37.0 .. +42.0 (5.0mm thick, cleanly in front of PCB at Y=35.4..36.8)
    zc = 1.0   # vertical center of camera module
    # Left cheek (X = -22.25 .. -7.2)
    parts.append(make_rounded_box(15.2, 5.0, 44.5, radius=3.0, bevel=0.3, center=(-14.65, yc, zc), segs=6, mat="PLA_Dokulu_Siyah"))
    # Right cheek (X = +7.2 .. +22.25)
    parts.append(make_rounded_box(15.2, 5.0, 44.5, radius=3.0, bevel=0.3, center=(14.65, yc, zc), segs=6, mat="PLA_Dokulu_Siyah"))
    # Top bridge above lens cutout (X = -10 .. +10, Z = +7.4 .. +23.25)
    parts.append(make_rounded_box(20.4, 5.0, 15.8, radius=1.2, bevel=0.3, center=(0.0, yc, zc + 14.35), segs=4, mat="PLA_Dokulu_Siyah"))
    # Divider bar between M12 lens cutout and JST connector notch (Z = -10.8 .. -7.2)
    parts.append(make_box(16.4, 5.0, 3.8, center=(0.0, yc, zc - 9.0), mat="PLA_Dokulu_Siyah"))
    # Side lips framing the JST connector notch (X = -8..-5.6 and +5.6..+8, Z = -22.25..-10.5)
    for sx in (-6.8, 6.8):
        parts.append(make_box(2.6, 5.0, 12.2, center=(sx, yc, zc - 16.15), mat="PLA_Dokulu_Siyah"))
    return merge_meshes(parts)


def build_camera_electronics_and_lens_local() -> Mesh:
    """07c: 38x38mm USB Camera PCB + M12 S-Mount Lens + Matte Black Lens Barrel/Cap + White 4-pin JST + 4x M3 Socket Screws."""
    parts = []
    zc = 1.0
    # 1. 38x38x1.5mm Camera PCB cleanly sandwiched between Rear Frame (Y=35.0) and Front Cover (Y=37.0)
    parts.append(make_box(38.0, 1.5, 38.0, center=(0.0, 35.95, zc), mat="PCB_Koyu_Yesil"))

    # 2. M12 Square S-Mount Lens Holder Base (14.4x14.4mm) with tiny bottom screw-lug (matching crop_front_cam_laser.jpg!)
    parts.append(make_rounded_box(14.4, 5.2, 14.4, radius=1.2, bevel=0.3, center=(0.0, 39.4, zc), segs=4, mat="Lens_Siyah"))
    parts.append(make_cylinder(2.2, 2.8, segs=14, mat="Lens_Siyah").rotate_x(90).translate(0.0, 40.6, zc - 7.8))

    # 3. M12 Threaded Barrel & Stepped Matte Black Lens Hood/Cap (Y = +42.0 .. +59.4)
    parts.append(make_cylinder(6.8, 7.6, segs=32, bevel=0.25, mat="Lens_Siyah").rotate_x(90).translate(0.0, 45.4, zc))
    #    Flared front lens cap / hood (Ø21.0mm x 9.6mm matching video silhouette!)
    parts.append(make_cylinder(10.5, 9.6, segs=40, bevel=0.65, mat="Lens_Siyah").rotate_x(90).translate(0.0, 53.6, zc))
    #    Crisp recessed front optical aperture bezel + coated glass element (ZERO coplanar overlap!)
    parts.append(make_hollow_tube(7.4, 10.1, 1.4, segs=40, mat="Lens_Siyah").rotate_x(90).translate(0.0, 58.9, zc))
    parts.append(make_cylinder(7.35, 0.7, segs=36, mat="Lens_Optik_Cam").rotate_x(90).translate(0.0, 58.65, zc))

    # 4. White 4-Pin JST-XH USB Connector sitting right in the bottom-front notch (matching crop_front_cam_laser.jpg!)
    parts.append(make_box(10.8, 6.2, 6.8, center=(0.0, 40.1, zc - 14.2), mat="JST_Beyaz"))
    #    Inner connector cavity + 4 tiny metal pins
    parts.append(make_box(8.8, 1.4, 3.5, center=(0.0, 42.6, zc - 14.2), mat="PLA_Mat_Siyah"))
    for px in (-3.0, -1.0, 1.0, 3.0):
        parts.append(make_cylinder(0.35, 3.0, segs=8, mat="Paslanmaz_Celik").rotate_x(90).translate(px, 42.1, zc - 14.2))

    # 5. 4x Iconic M3 Stainless Socket Head Cap Screws at corners of the 44x44 camera faceplate!
    for sx in (-16.5, 16.5):
        for sz in (-16.5, 16.5):
            # Screw head protruding toward +Y from front faceplate at Y = +42.0
            parts.append(make_socket_head_screw(d_head=5.6, h_head=3.2, d_shaft=3.0, h_shaft=12.0)
                         .rotate_x(-90).translate(sx, 42.0, zc + sz))

    return merge_meshes(parts)


def build_laser_clamp_local() -> Mesh:
    """
    08a: 3D-printed Split C-Ring Laser Clamp bolted onto the top shelf of the Carrier Plate (Z_base = 32.0):
      - Flat base flange 38 x 16 x 4.2mm
      - Split C-ring collar (ID = 12.2mm, OD = 19.2mm, depth 16mm along Y) centered at Z = +44.5
      - Two vertical top clamping ears (Z = +52..+60) separated by a 2.0mm air gap!
    """
    parts = []
    z_axis = 44.5
    y_c = 21.5
    depth = 16.0

    # Base mounting flange (Z = 32.0..36.2)
    parts.append(make_rounded_box(38.0, depth, 4.2, radius=1.8, bevel=0.35, center=(0.0, y_c, 34.1), segs=4, mat="PLA_Mat_Siyah"))
    # Neck pedestal connecting base flange cleanly to the bottom of the C-ring
    parts.append(make_box(16.0, depth, 6.0, center=(0.0, y_c, 37.5), mat="PLA_Mat_Siyah"))

    # Split C-Ring Collar (arc from angle +10° to +350° around 12 o'clock (+Z), leaving a real 2mm gap at top!)
    n_arc = 36
    r_in, r_out = 6.1, 9.6
    a_start = math.radians(12.0)
    a_end = math.radians(348.0)
    angles = np.linspace(a_start, a_end, n_arc)
    # Build 2D ring cross-section in X-Z plane (x = r*sin(a), z = z_axis + r*cos(a))
    # At a=0 (+Z), there is the top split gap!
    outer_xz = np.column_stack([r_out * np.sin(angles), z_axis + r_out * np.cos(angles)])
    inner_xz = np.column_stack([r_in * np.sin(angles[::-1]), z_axis + r_in * np.cos(angles[::-1])])
    ring_xz = np.vstack([outer_xz, inner_xz])
    # Extrude along Y from y_c - depth/2 to y_c + depth/2
    n_p = len(ring_xz)
    y0, y1 = y_c - depth / 2.0, y_c + depth / 2.0
    verts = []
    for y_val in (y0, y1):
        for p in ring_xz:
            verts.append([p[0], y_val, p[1]])
    faces = []
    # Side quads along perimeter
    for i in range(n_p):
        j = (i + 1) % n_p
        faces.append([i, j, n_p + j])
        faces.append([i, n_p + j, n_p + i])
    # Front (y1) & back (y0) annular quad strip between outer_xz[k] and inner_xz[n_arc-1-k]
    for k in range(n_arc - 1):
        o0, o1 = k, k + 1
        i0, i1 = 2 * n_arc - 1 - k, 2 * n_arc - 2 - k
        # Back face (y0)
        faces.append([o0, i0, i1])
        faces.append([o0, i1, o1])
        # Front face (y1)
        faces.append([n_p + o0, n_p + o1, n_p + i1])
        faces.append([n_p + o0, n_p + i1, n_p + i0])
    v_arr = np.array(verts, dtype=np.float64)
    f_arr = ensure_outward(v_arr, np.array(faces, dtype=np.int32))
    parts.append(clean_mesh(Mesh(v_arr, f_arr, np.full(len(f_arr), MAT_IDX["PLA_Mat_Siyah"], dtype=np.int32))))

    # Two vertical top clamping ears flanking the 2.0mm split gap (X = -5.5..-1.0 and +1.0..+5.5)
    for sign_x in (-1.0, 1.0):
        parts.append(make_rounded_box(4.5, 11.5, 9.5, radius=1.0, bevel=0.25,
                                      center=(sign_x * 3.35, y_c, z_axis + 11.2), segs=4, mat="PLA_Mat_Siyah"))

    return merge_meshes(parts)


def build_laser_module_and_hardware_local() -> Mesh:
    """
    08b: Focusable 12mm Silver Cylindrical Laser Module + Knurled Brass Focus Ring + Clamp Hardware:
      - Brushed silver aluminum cylinder Ø12.0 x 47mm (Y = -14.0..+33.0, Z = 44.5)
      - 3D Knurled Brass Focus Ring Ø14.0 x 8.5mm (Y = +33.0..+41.5) with recessed red diode lens
      - 2x M3 Phillips screws bolting clamp base to carrier top shelf
      - Horizontal M3 pinch screw (head on -X) + M3 hex nut (on +X) clamping the top split ears!
    """
    parts = []
    z_axis = 44.5
    y_c = 21.5

    # 1. Brushed Silver Aluminum Laser Barrel (Y = -14.0 .. +33.0)
    parts.append(make_cylinder(6.0, 47.0, segs=40, bevel=0.45, mat="Aluminyum_Gumus")
                 .rotate_x(90).translate(0.0, 9.5, z_axis))
    #    Rear dark end-cap insulator bushing (Y = -14.5..-13.5)
    parts.append(make_cylinder(4.8, 1.2, segs=24, mat="Servo_Plastik_Siyah")
                 .rotate_x(90).translate(0.0, -14.0, z_axis))

    # 2. Real 3D Knurled Brass / Gold Focus Ring (Y = +33.0 .. +41.5)
    #    Inner threaded neck connecting barrel to focus ring
    parts.append(make_cylinder(4.6, 4.0, segs=28, mat="Pirinc_Altin")
                 .rotate_x(90).translate(0.0, 32.5, z_axis))
    #    Knurled outer ring with recessed Ø5.0mm collimating aperture!
    parts.append(make_knurled_ring(r_in=2.6, r_valley=6.55, r_peak=7.15, h=8.5, teeth=36, mat="Pirinc_Altin")
                 .rotate_x(-90).translate(0.0, 37.25, z_axis))
    #    Inner brass lens bezel + ruby laser collimating lens inside the bore
    parts.append(make_cylinder(2.7, 3.0, segs=24, mat="Pirinc_Altin")
                 .rotate_x(90).translate(0.0, 35.5, z_axis))
    parts.append(make_cylinder(2.1, 1.2, segs=24, mat="Lazer_Diyot_Lens")
                 .rotate_x(90).translate(0.0, 37.2, z_axis))

    # 3. 2x M3 Phillips Pan-Head Screws bolting the Laser Clamp base to the Carrier Top Shelf
    for sx in (-14.0, 14.0):
        parts.append(make_pan_head_screw(d_head=5.8, h_head=2.1, d_shaft=3.0, h_shaft=3.0)
                     .translate(sx, y_c, 36.2))

    # 4. Horizontal Pinch Screw (-X head) + Threaded Rod + Hex Nut (+X) clamping the split ears!
    z_pinch = z_axis + 12.0
    parts.append(make_pan_head_screw(d_head=5.6, h_head=2.2, d_shaft=3.0, h_shaft=15.5)
                 .rotate_y(-90).translate(-5.6, y_c, z_pinch))
    parts.append(make_hex_nut(5.6, 2.6, 1.4).rotate_y(90).translate(6.8, y_c, z_pinch))

    return merge_meshes(parts)


# =============================================================================
# 4B. REAR CONTROL BOX, ELECTRONICS & LOUVERED LID (FROM 20261125_133338/50.jpg)
# =============================================================================
# Positioned centered behind the 200x200 Pan-Tilt Base Plate with a clean 20mm gap:
#   Pan-Tilt Base: X in [-100, +100], Y in [-100, +100], Z in [0, 8]
#   Control Box:   X in [-100, +100], Y in [-280, -120], Z in [0, 42] (Lid Z = 42..45.5)
BOX_Y_FRONT = -120.0
BOX_Y_REAR = -280.0
BOX_Y_CENTER = -200.0
BOX_W = 200.0
BOX_D = 160.0
BOX_H = 42.0


def build_control_box_body() -> Mesh:
    """
    15: 3D-printed matte-black Rear Control Enclosure (200x160x42mm):
      - 3.2mm floor + 3.6mm perimeter walls with real cutouts for:
          * Front-left cable pass-through notch (X=-64..-38, Z=22..42)
          * Left wall Arduino USB-B & DC jack cutout (Y=-260..-214, Z=7..24)
          * Rear-right rocker power switch cutout (X=+54..+70, Z=14..28)
      - 4 inner corner magnet pillars with press-fit silver neodymium magnets!
    """
    parts = []
    wt = 3.6
    fl = 3.2
    wh = BOX_H - fl  # 38.8mm wall height above floor
    z_mid = fl + wh / 2.0

    # Floor slab (Z = 0..3.2)
    parts.append(make_rounded_box(BOX_W, BOX_D, fl, radius=5.5, bevel=0.45,
                                  center=(0.0, BOX_Y_CENTER, fl / 2.0), segs=8, mat="PLA_Dokulu_Siyah"))

    # Right wall (+X = +100, solid)
    parts.append(make_box(wt, BOX_D - 8.0, wh, center=(100.0 - wt / 2.0, BOX_Y_CENTER, z_mid), mat="PLA_Mat_Siyah"))

    # Front wall (Y = -120, facing Pan-Tilt base) with cable pass-through U-notch at X in [-64, -38], Z in [22, 42]
    yf = BOX_Y_FRONT - wt / 2.0
    parts.append(make_box(36.0 - 4.0, wt, wh, center=(-80.0, yf, z_mid), mat="PLA_Mat_Siyah"))           # X = -96..-64
    parts.append(make_box(134.0, wt, wh, center=(29.0, yf, z_mid), mat="PLA_Mat_Siyah"))                 # X = -38..+96
    parts.append(make_box(26.4, wt, 19.0, center=(-51.0, yf, fl + 9.5), mat="PLA_Mat_Siyah"))            # sill under cable slot

    # Rear wall (Y = -280) with rocker switch cutout at X in [+54, +70], Z in [14, 28]
    yr = BOX_Y_REAR + wt / 2.0
    parts.append(make_box(150.0, wt, wh, center=(-21.0, yr, z_mid), mat="PLA_Mat_Siyah"))                # X = -96..+54
    parts.append(make_box(26.0, wt, wh, center=(83.0, yr, z_mid), mat="PLA_Mat_Siyah"))                  # X = +70..+96
    parts.append(make_box(16.4, wt, 11.0, center=(62.0, yr, fl + 5.5), mat="PLA_Mat_Siyah"))             # below switch
    parts.append(make_box(16.4, wt, 14.0, center=(62.0, yr, 35.0), mat="PLA_Mat_Siyah"))                 # above switch

    # Left wall (X = -100) with Arduino USB-B & DC jack cutout at Y in [-260, -214], Z in [7, 24]
    xl = -100.0 + wt / 2.0
    parts.append(make_box(wt, 90.0, wh, center=(xl, -169.0, z_mid), mat="PLA_Mat_Siyah"))                # Y = -214..-124
    parts.append(make_box(wt, 16.0, wh, center=(xl, -268.0, z_mid), mat="PLA_Mat_Siyah"))                # Y = -276..-260
    parts.append(make_box(wt, 46.4, 4.0, center=(xl, -237.0, fl + 2.0), mat="PLA_Mat_Siyah"))            # below USB cutout
    parts.append(make_box(wt, 46.4, 18.0, center=(xl, -237.0, 33.0), mat="PLA_Mat_Siyah"))               # above USB cutout

    # 4 Rounded outer corner columns + inner magnet bosses + gleaming silver neodymium magnets!
    for sx in (-1.0, 1.0):
        for sy_pos, sy_sign in [(BOX_Y_FRONT, 1.0), (BOX_Y_REAR, -1.0)]:
            cx_out = sx * (100.0 - 4.5)
            cy_out = sy_pos - sy_sign * 4.5
            parts.append(make_cylinder(4.5, wh, segs=18, center=(cx_out, cy_out, z_mid), mat="PLA_Mat_Siyah"))
            # Inner magnet boss pillar
            cx_m = sx * 92.0
            cy_m = sy_pos - sy_sign * 8.0
            parts.append(make_cylinder(5.8, wh - 0.5, segs=22, center=(cx_m, cy_m, z_mid - 0.25), mat="PLA_Mat_Siyah"))
            # Press-fit silver neodymium magnet flush at top of pillar!
            parts.append(make_cylinder(3.2, 2.4, segs=22, center=(cx_m, cy_m, BOX_H - 1.1), bevel=0.2, mat="Paslanmaz_Celik"))

    # Subtle internal PCB mounting standoffs under Arduino, PCA9685, MOSFET & Buck Converter
    for px, py in [(-88, -258), (-32, -258), (-88, -214), (-32, -214), (16, -254), (68, -254), (16, -214), (68, -214)]:
        parts.append(make_cylinder(2.6, 3.3, segs=12, center=(px, py, fl + 1.65), mat="PLA_Mat_Siyah"))

    return merge_meshes(parts)


def build_control_box_lid() -> Mesh:
    """
    16: 3D-printed Textured Matte-Black Ventilated Top Lid (200x160x3.5mm, Z = 42.35..45.85):
      - Clean +0.35mm seating offset above box rim (Z=42.0) to eliminate any WebGL coplanar Z-fighting
      - Solid 16mm outer frame border around all 4 edges
      - Real 3D 45-degree diagonal parallel ventilation louvers with open slots (matching 20261125_133350.jpg!)
    """
    parts = []
    lh = 3.5
    z_lid_bot = BOX_H + 0.35
    zc = z_lid_bot + lh / 2.0
    bw = 16.0  # border width

    # Outer 4 solid frame rails with rounded corners
    parts.append(make_rounded_box(BOX_W, bw, lh, radius=4.5, bevel=0.35,
                                  center=(0.0, BOX_Y_FRONT - bw / 2.0, zc), segs=6, mat="PLA_Mat_Siyah"))
    parts.append(make_rounded_box(BOX_W, bw, lh, radius=4.5, bevel=0.35,
                                  center=(0.0, BOX_Y_REAR + bw / 2.0, zc), segs=6, mat="PLA_Mat_Siyah"))
    parts.append(make_rounded_box(bw, BOX_D - 2 * bw + 4.0, lh, radius=2.0, bevel=0.35,
                                  center=(-100.0 + bw / 2.0, BOX_Y_CENTER, zc), segs=4, mat="PLA_Mat_Siyah"))
    parts.append(make_rounded_box(bw, BOX_D - 2 * bw + 4.0, lh, radius=2.0, bevel=0.35,
                                  center=(100.0 - bw / 2.0, BOX_Y_CENTER, zc), segs=4, mat="PLA_Mat_Siyah"))

    # 45-degree diagonal louver ribs clipped cleanly to the inner opening [-84.5..+84.5] x [-264.5..-135.5]
    x_min, x_max = -84.5, 84.5
    y_min, y_max = BOX_Y_REAR + bw - 0.5, BOX_Y_FRONT - bw + 0.5
    pitch = 11.2
    rib_half_w = 2.15  # 4.3mm rib, 6.9mm open ventilation slot!

    # Line family: u = x + (y - BOX_Y_CENTER) = c  (45-degree diagonal matching 20261125_133350.jpg!)
    def clip_halfspace(poly, a, b, rhs):
        """Sutherland-Hodgman clip polygon to a*x + b*y <= rhs."""
        if not poly:
            return []
        out = []
        n = len(poly)
        for i in range(n):
            p1, p2 = poly[i], poly[(i + 1) % n]
            d1 = a * p1[0] + b * p1[1] - rhs
            d2 = a * p2[0] + b * p2[1] - rhs
            if d1 <= 1e-7:
                out.append(p1)
                if d2 > 1e-7:
                    t = d1 / (d1 - d2)
                    out.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])))
            elif d2 <= 1e-7:
                t = d1 / (d1 - d2)
                out.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])))
        return out

    base_rect = [(x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max)]
    inv_s2 = 1.0 / math.sqrt(2.0)
    c_val = -165.0
    while c_val <= 165.0:
        poly = clip_halfspace(base_rect, inv_s2, inv_s2, c_val + rib_half_w + BOX_Y_CENTER * inv_s2)
        poly = clip_halfspace(poly, -inv_s2, -inv_s2, -(c_val - rib_half_w) - BOX_Y_CENTER * inv_s2)
        if len(poly) >= 3:
            pts_2d = np.array(poly, dtype=np.float64)
            parts.append(make_lofted_prism([(pts_2d, z_lid_bot + 0.12), (pts_2d, z_lid_bot + lh - 0.12)], mat="PLA_Mat_Siyah"))
        c_val += pitch

    return merge_meshes(parts)


def build_arduino_uno_placed() -> Mesh:
    """17: Arduino Uno R3 (68.6 x 53.4mm Blue PCB + UV Silkscreen Pinout) in Rear-Left of Control Box."""
    parts = []
    cx, cy, z0 = -60.5, -236.0, 6.5
    # Main Blue PCB + Crisp Silkscreen Pinout Top Face!
    parts.append(make_rounded_box(68.6, 53.4, 1.6, radius=1.2, bevel=0.15, center=(cx, cy, z0 + 0.8), segs=4, mat="PCB_Arduino_Mavi"))
    parts.append(make_uv_top_plate(67.2, 52.0, z0 + 1.62, cx, cy, "arduino_uno"))
    # Silver USB-B port facing -X left wall (protruding slightly into wall cutout)
    parts.append(make_box(16.0, 12.0, 10.8, center=(cx - 28.5, cy + 12.0, z0 + 7.0), mat="Aluminyum_Gumus"))
    parts.append(make_box(2.0, 8.2, 7.2, center=(cx - 36.2, cy + 12.0, z0 + 7.0), mat="Servo_Plastik_Siyah"))
    # Black DC barrel jack facing -X left wall
    parts.append(make_box(14.0, 9.0, 10.8, center=(cx - 29.0, cy - 17.5, z0 + 7.0), mat="Servo_Plastik_Siyah"))
    # Top & Bottom Black Pin Header Rails
    parts.append(make_box(42.0, 2.8, 8.5, center=(cx + 4.0, cy + 23.6, z0 + 5.8), mat="Servo_Plastik_Siyah"))
    parts.append(make_box(38.0, 2.8, 8.5, center=(cx + 8.0, cy - 23.6, z0 + 5.8), mat="Servo_Plastik_Siyah"))
    # SMD ATmega328P MCU + Crystal + Voltage Regulator + Reset Button + ICSP
    parts.append(make_box(9.5, 9.5, 1.6, center=(cx + 8.0, cy - 2.0, z0 + 2.4), mat="Servo_Plastik_Siyah").rotate_z(45, (cx + 8.0, cy - 2.0, 0)))
    parts.append(make_cylinder(1.8, 2.4, segs=12, center=(cx - 6.0, cy + 3.0, z0 + 2.8), mat="Aluminyum_Gumus"))
    parts.append(make_box(5.0, 5.0, 2.2, center=(cx - 24.0, cy + 22.0, z0 + 2.7), mat="JST_Beyaz"))
    parts.append(make_cylinder(1.5, 1.5, segs=12, center=(cx - 24.0, cy + 22.0, z0 + 4.2), mat="Kablo_Kirmizi"))
    # 2 small silver SMD electrolytic caps near DC jack
    for dy_c in (-8.5, -1.5):
        parts.append(make_cylinder(3.2, 5.5, segs=16, center=(cx - 14.5, cy + dy_c, z0 + 4.3), mat="Aluminyum_Gumus"))
    return merge_meshes(parts)


def build_pca9685_placed() -> Mesh:
    """18: PCA9685 16-Channel PWM Servo Driver (62.5 x 25.4mm + UV Silkscreen Pinout) in Middle-Left."""
    parts = []
    cx, cy, z0 = -58.0, -182.0, 6.5
    parts.append(make_rounded_box(62.5, 25.4, 1.6, radius=1.2, bevel=0.15, center=(cx, cy, z0 + 0.8), segs=4, mat="PCB_Koyu_Mavi"))
    parts.append(make_uv_top_plate(61.2, 24.2, z0 + 1.62, cx, cy, "pca9685"))
    # Green 2-pin V+/GND power screw terminal
    parts.append(make_box(10.5, 8.2, 10.0, center=(cx + 2.0, cy - 7.0, z0 + 6.6), mat="Klemens_Yesil"))
    for dx_s in (-2.5, 2.5):
        parts.append(make_cylinder(1.6, 0.8, segs=12, center=(cx + 2.0 + dx_s, cy - 7.0, z0 + 11.8), mat="Paslanmaz_Celik"))
    # Light-blue 1000uF electrolytic capacitor
    parts.append(make_cylinder(4.2, 10.5, segs=20, center=(cx + 18.0, cy - 5.5, z0 + 6.8), mat="Kapasitor_Mavi"))
    parts.append(make_cylinder(3.6, 0.6, segs=18, center=(cx + 18.0, cy - 5.5, z0 + 12.2), mat="Aluminyum_Gumus"))
    # 4x4 Servo 3-Pin Header Banks (black bases + silver pins)
    for bx in (-22.0, -9.0, 5.0, 18.0):
        parts.append(make_box(10.4, 8.2, 2.6, center=(cx + bx, cy + 6.2, z0 + 2.9), mat="Servo_Plastik_Siyah"))
        parts.append(make_box(9.6, 7.0, 5.8, center=(cx + bx, cy + 6.2, z0 + 7.1), mat="Paslanmaz_Celik"))
    # Center TSSOP PCA9685 IC
    parts.append(make_box(9.5, 5.0, 1.4, center=(cx - 12.0, cy - 6.0, z0 + 2.3), mat="Servo_Plastik_Siyah"))
    return merge_meshes(parts)


def build_mosfet_module_placed() -> Mesh:
    """19: Dual-MOSFET Laser PWM Switch Module (36 x 24mm Blue PCB + UV Silkscreen + 2x Blue Terminals)."""
    parts = []
    cx, cy, z0 = -56.0, -142.0, 6.5
    parts.append(make_rounded_box(36.0, 24.0, 1.6, radius=1.0, bevel=0.15, center=(cx, cy, z0 + 0.8), segs=4, mat="PCB_Arduino_Mavi"))
    parts.append(make_uv_top_plate(34.8, 22.8, z0 + 1.62, cx, cy, "mosfet"))
    # Two blue 2-pin screw terminals on left (-X) and right (+X) ends
    for sx in (-13.5, 13.5):
        parts.append(make_box(8.0, 16.0, 10.2, center=(cx + sx, cy, z0 + 6.7), mat="Klemens_Mavi"))
        for sy in (-3.8, 3.8):
            parts.append(make_cylinder(1.7, 0.8, segs=12, center=(cx + sx, cy + sy, z0 + 12.0), mat="Paslanmaz_Celik"))
    # Dual black SMD MOSFETs + optocoupler
    for sy in (-5.0, 5.0):
        parts.append(make_box(6.5, 6.2, 2.4, center=(cx, cy + sy, z0 + 2.8), mat="Servo_Plastik_Siyah"))
    return merge_meshes(parts)


def build_battery_pack_placed() -> Mesh:
    """20: 2x 18650 Battery Holder + 2x UV-Mapped ORION Rechargeable 3.7V Li-Ion Cells in Front-Right."""
    parts = []
    cx, cy, z0 = 44.0, -172.0, 3.2
    # Black 2-cell 18650 holder tray (77 x 42 x 19mm)
    parts.append(make_box(77.0, 42.0, 2.4, center=(cx, cy, z0 + 1.2), mat="Servo_Plastik_Siyah"))
    for sx in (-37.3, 37.3):
        parts.append(make_box(2.4, 42.0, 19.0, center=(cx + sx, cy, z0 + 10.7), mat="Servo_Plastik_Siyah"))
    for sy in (-20.0, 0.0, 20.0):
        parts.append(make_box(77.0, 2.0, 15.0, center=(cx, cy + sy, z0 + 8.7), mat="Servo_Plastik_Siyah"))

    # Two 18650 Li-Ion Cells (Ø18.2 x 65mm, UV-wrapped with exact ORION RECHARGEABLE 18650 3.7V graphics!)
    for idx, dy_cell in enumerate((-10.0, 10.0)):
        zc_bat = z0 + 11.8
        cell = make_uv_battery_cylinder(9.1, 64.5, segs=32, atlas_key="orion_18650")
        if idx == 1:
            cell.rotate_z(180.0)  # antiparallel polarity matching 20261125_133338.jpg!
        parts.append(cell.translate(cx, cy + dy_cell, zc_bat))
        sign_dir = 1.0 if idx == 0 else -1.0
        parts.append(make_cylinder(4.2, 2.2, segs=18, mat="Aluminyum_Gumus")
                     .rotate_y(90).translate(cx + sign_dir * 33.0, cy + dy_cell, zc_bat))
        parts.append(make_cylinder(6.5, 1.5, segs=18, mat="Paslanmaz_Celik")
                     .rotate_y(90).translate(cx - sign_dir * 33.0, cy + dy_cell, zc_bat))
    return merge_meshes(parts)


def build_buck_converter_and_switch_placed() -> Mesh:
    """21: XL4016 300W 9A DC-DC Buck Converter (UV Silkscreen + Dual Finned Heatsinks + Copper Toroid) + Rocker Switch."""
    parts = []
    cx, cy, z0 = 42.0, -234.0, 6.5
    # Green 65 x 48mm PCB + Crisp Silkscreen IN+/OUT+/V-ADJ/I-ADJ Top Face!
    parts.append(make_rounded_box(65.0, 48.0, 1.8, radius=1.2, bevel=0.15, center=(cx, cy, z0 + 0.9), segs=4, mat="PCB_Koyu_Yesil"))
    parts.append(make_uv_top_plate(63.6, 46.6, z0 + 1.82, cx, cy, "xl4016"))

    # Dual Black Finned Aluminum Heatsinks on Front (+Y) and Rear (-Y) edges!
    for sy_sign in (-1.0, 1.0):
        yh = cy + sy_sign * 20.0
        parts.append(make_box(54.0, 4.2, 21.0, center=(cx, yh, z0 + 12.3), mat="Servo_Plastik_Siyah"))
        # 10 real vertical cooling fins extending outward
        for f_i in range(10):
            fx = cx - 24.5 + f_i * 5.45
            parts.append(make_box(1.8, 5.5, 21.0, center=(fx, yh + sy_sign * 3.2, z0 + 12.3), mat="Servo_Plastik_Siyah"))

    # Iconic Large Copper-Wound Toroidal Inductor Coil (Ø22mm, right-center of PCB!)
    tx, ty, tz = cx + 10.0, cy, z0 + 10.5
    parts.append(make_hollow_tube(6.0, 10.5, 11.0, segs=28, center=(tx, ty, tz), mat="Kablo_Sari"))
    # 18 radial copper wire loops wrapping around the toroid!
    for w_i in range(18):
        ang = 2.0 * math.pi * w_i / 18.0
        wx = tx + 8.3 * math.cos(ang)
        wy = ty + 8.3 * math.sin(ang)
        parts.append(make_cylinder(1.35, 12.4, segs=10, center=(wx, wy, tz), mat="Bakir_Bobin"))
        parts.append(make_box(5.6, 1.9, 1.9, center=(wx, wy, tz + 6.0), mat="Bakir_Bobin").rotate_z(math.degrees(ang), (wx, wy, 0)))

    # 4x Green/Silver Cylindrical Electrolytic Capacitors (left-center of PCB)
    for dx_c, dy_c in [(-14.0, 7.0), (-5.0, 7.0), (-14.0, -7.0), (-5.0, -7.0)]:
        parts.append(make_cylinder(4.2, 12.5, segs=20, center=(cx + dx_c, cy + dy_c, z0 + 8.0), mat="Klemens_Yesil"))
        parts.append(make_cylinder(3.7, 0.7, segs=18, center=(cx + dx_c, cy + dy_c, z0 + 14.5), mat="Aluminyum_Gumus"))

    # 2x Blue Multi-Turn Potentiometer Trimpots with Brass Screws on +X edge
    for dy_p in (-7.0, 7.0):
        parts.append(make_box(5.0, 9.5, 10.0, center=(cx + 28.5, cy + dy_p, z0 + 6.8), mat="Klemens_Mavi"))
        parts.append(make_cylinder(1.4, 1.6, segs=12, center=(cx + 28.5, cy + dy_p + 2.5, z0 + 12.4), mat="Pirinc_Altin"))

    # Blue 4-Pin Screw Terminal Block on -X edge
    parts.append(make_box(8.5, 22.0, 10.5, center=(cx - 27.5, cy, z0 + 7.0), mat="Klemens_Mavi"))
    for sy_t in (-7.5, -2.5, 2.5, 7.5):
        parts.append(make_cylinder(1.5, 0.8, segs=12, center=(cx - 27.5, cy + sy_t, z0 + 12.5), mat="Paslanmaz_Celik"))

    # Rear-Right Wall Black Rocker Power Switch (KCD1, X=+62, Y=-280, Z=21)
    sx, sy, sz = 62.0, BOX_Y_REAR + 1.5, 21.0
    parts.append(make_box(16.0, 11.0, 13.5, center=(sx, sy + 4.5, sz), mat="Servo_Plastik_Siyah"))
    parts.append(make_box(18.5, 2.6, 15.5, center=(sx, BOX_Y_REAR - 0.8, sz), mat="Servo_Plastik_Siyah"))
    # Tilted rocker toggle paddle protruding slightly rearward
    parts.append(make_box(11.5, 4.5, 9.5, center=(sx, BOX_Y_REAR - 2.6, sz), mat="PLA_Mat_Siyah").rotate_x(16, (sx, BOX_Y_REAR - 2.6, sz)))
    # 2 silver spade terminals inside the box
    for dx_sp in (-3.2, 3.2):
        parts.append(make_box(1.0, 5.5, 4.2, center=(sx + dx_sp, sy + 11.5, sz), mat="Paslanmaz_Celik"))

    return merge_meshes(parts)


def build_cables_static() -> Mesh:
    """
    Neat Pan Servo & Inter-Box Cable Harness + Tidy Internal Control Box Wiring:
      - Bridges cleanly across the 20mm gap between Pan-Tilt Base (Y=-100) and Control Box (Y=-120)!
      - Internal color-coded jumpers connecting Batteries -> Switch -> Buck -> PCA9685 / Arduino / MOSFET.
    """
    parts = []
    # 1. Pan Servo 3-wire ribbon exiting +X pedestal slot -> curving cleanly around back into Control Box slot (X=-51, Y=-120)!
    for idx, mat in enumerate(("Kablo_Kahve", "Kablo_Kirmizi", "Kablo_Turuncu")):
        off = (idx - 1) * 1.4
        pts = [
            (21.0, off, 20.0),
            (40.0, off - 2.0, 20.5),
            (54.0, -28.0 + off, 12.0),
            (32.0, -76.0 + off, 10.5),
            (-18.0 + off, -96.0, 11.0),
            (-48.0 + off, -110.0, 26.0),
            (-52.0 + off, -126.0, 27.0),
            (-52.0 + off, -172.0, 18.0),
        ]
        parts.append(make_cable_tube(pts, radius=0.62, samples=34, radial_segs=8, mat=mat))

    # 2. Tilt Servo & Laser bridge bundle crossing the 20mm gap from Turret rear into Control Box slot!
    for dx_b, mat in [(-4.0, "Kablo_Kirmizi"), (-2.5, "Kablo_Siyah"), (2.0, "Kablo_Turuncu"), (3.5, "Kablo_Kirmizi"), (5.0, "Kablo_Kahve")]:
        pts = [
            (-16.0 + dx_b, -46.0, 11.0),
            (-36.0 + dx_b, -86.0, 12.0),
            (-50.0 + dx_b, -110.0, 27.5),
            (-51.0 + dx_b, -126.0, 27.5),
            (-52.0 + dx_b, -142.0, 18.5),
        ]
        parts.append(make_cable_tube(pts, radius=0.58, samples=26, radial_segs=8, mat=mat))

    # 3. Internal Box Power & Signal Jumper Harness (Battery -> Switch -> Buck -> PCA9685 / Arduino)
    internal_wires = [
        ("Kablo_Kirmizi", [(80.0, -182.0, 16.0), (84.0, -222.0, 24.0), (65.0, -264.0, 21.0)]),
        ("Kablo_Kirmizi", [(59.0, -264.0, 21.0), (22.0, -264.0, 16.0), (14.0, -242.0, 16.0)]),
        ("Kablo_Mavi",    [(80.0, -162.0, 16.0), (22.0, -198.0, 18.0), (14.0, -236.0, 16.0)]),
        ("Kablo_Kirmizi", [(14.0, -228.0, 17.0), (-14.0, -206.0, 22.0), (-54.0, -189.0, 17.0)]),
        ("Kablo_Siyah",   [(14.0, -224.0, 16.0), (-12.0, -200.0, 20.0), (-58.0, -189.0, 17.0)]),
        ("Kablo_Sari",    [(-52.0, -214.0, 16.0), (-30.0, -198.0, 23.0), (-42.0, -184.0, 16.0)]),
        ("Kablo_Yesil",   [(-48.0, -214.0, 16.0), (-26.0, -194.0, 22.0), (-38.0, -184.0, 16.0)]),
        ("Kablo_Mor",     [(-40.0, -214.0, 16.0), (-24.0, -168.0, 24.0), (-42.0, -144.0, 17.0)]),
        ("Kablo_Beyaz",   [(-44.0, -214.0, 16.0), (-28.0, -172.0, 23.0), (-42.0, -138.0, 17.0)]),
    ]
    for mat, pts in internal_wires:
        parts.append(make_cable_tube(pts, radius=0.65, samples=18, radial_segs=8, mat=mat))

    return merge_meshes(parts)


def build_cables_tilt_local() -> Mesh:
    """Tidy presentation cable stubs on the Tilt Head: 4-wire USB stub + 2-wire Laser leads + Tilt servo ribbon."""
    parts = []
    # 1. USB Camera 4-wire JST stub -> black heat-shrink strain relief
    usb_wires = [
        (-3.0, "Kablo_Kirmizi"),
        (-1.0, "Kablo_Beyaz"),
        (1.0, "Kablo_Yesil"),
        (3.0, "Kablo_Siyah"),
    ]
    for wx, mat in usb_wires:
        pts = [
            (wx, 42.5, -13.2),
            (wx * 0.9, 46.0, -16.5),
            (wx * 0.45, 47.0, -23.5),
            (wx * 0.2, 46.5, -28.0),
        ]
        parts.append(make_cable_tube(pts, radius=0.52, samples=16, radial_segs=8, mat=mat))
    # Black heat-shrink sleeve + short neat USB cable tail
    parts.append(make_cable_tube([
        (0.0, 46.5, -27.0),
        (0.0, 46.0, -37.0),
        (-2.0, 44.0, -45.0),
    ], radius=2.1, samples=12, radial_segs=12, mat="Kablo_Siyah"))

    # 2. Laser Module Red & Black power wires curving cleanly from rear of silver barrel down beside Tilt Servo
    for dx, mat in [(-0.8, "Kablo_Kirmizi"), (0.8, "Kablo_Siyah")]:
        pts = [
            (dx, -14.2, 44.5),
            (dx - 2.0, -24.0, 40.5),
            (dx - 3.5, -31.0, 26.0),
            (dx - 2.0, -34.0, 8.0),
            (dx, -32.0, -10.0),
        ]
        parts.append(make_cable_tube(pts, radius=0.58, samples=22, radial_segs=8, mat=mat))

    # 3. Tilt Servo 3-wire ribbon stub exiting rear end of Tilt Servo (Y = -30)
    for dx, mat in [(-1.2, "Kablo_Kahve"), (0.0, "Kablo_Kirmizi"), (1.2, "Kablo_Turuncu")]:
        pts = [
            (17.0 + dx, -30.5, 0.0),
            (16.0 + dx, -37.0, -6.0),
            (12.0 + dx, -36.0, -18.0),
            (8.0 + dx, -28.0, -26.0),
        ]
        parts.append(make_cable_tube(pts, radius=0.58, samples=18, radial_segs=8, mat=mat))

    return merge_meshes(parts)


# =============================================================================
# 5. BUILD COMPLETE KINEMATIC SCENE PARTS
# =============================================================================
def build_all_components(pan_deg: float = 0.0, tilt_deg: float = DEFAULT_TILT_DEG, explode: float = 0.0,
                         include_box_lid: bool = True) -> Dict[str, Mesh]:
    """
    Builds every named component in world coordinates (Z-up, mm), supporting live
    pan_deg, tilt_deg, exploded-view offset (explode in 0..1), and removable control-box lid!
    """
    e = explode
    # Static Base group
    base_plate = build_base_plate().translate(0, 0, -22.0 * e)
    pedestal = build_conical_pan_pedestal().translate(0, 0, 0.0 * e)
    base_fasteners = build_base_fasteners().translate(0, 0, 12.0 * e)
    pan_servo = build_pan_servo_placed().translate(0, 0, 26.0 * e)
    cables_base = build_cables_static().translate(0.0, -10.0 * e, 16.0 * e)

    # Rear Control Box & Electronics (explode smoothly rearward & upward so interior is showcased!)
    box_body = build_control_box_body().translate(0, -18.0 * e, -12.0 * e)
    box_lid = build_control_box_lid().translate(0, -18.0 * e, 64.0 * e)
    arduino = build_arduino_uno_placed().translate(0, -18.0 * e, 18.0 * e)
    pca9685 = build_pca9685_placed().translate(0, -18.0 * e, 24.0 * e)
    mosfet = build_mosfet_module_placed().translate(0, -18.0 * e, 28.0 * e)
    batteries = build_battery_pack_placed().translate(0, -18.0 * e, 26.0 * e)
    buck_sw = build_buck_converter_and_switch_placed().translate(0, -18.0 * e, 20.0 * e)

    # Pan-rotating group (U-bracket + horns + tilt pivot hardware)
    u_yoke = build_u_bracket_yoke().translate(0, 0, 56.0 * e).rotate_z(pan_deg)
    yoke_hw = build_yoke_hardware().translate(0, 0, 48.0 * e).rotate_z(pan_deg)

    # Tilt-rotating group (built in tilt-local coords, exploded along local axes, then pitched & panned!)
    def place_tilt(m: Mesh, local_shift=(0.0, 0.0, 0.0)) -> Mesh:
        m = m.copy().translate(local_shift[0] * e, local_shift[1] * e, local_shift[2] * e)
        m.rotate_x(tilt_deg)
        m.translate(0.0, 0.0, Z_TILT_PIVOT + 76.0 * e)
        m.rotate_z(pan_deg)
        return m

    tilt_servo = place_tilt(build_tilt_servo_local(), (0.0, -18.0, 0.0))
    carrier_plate = place_tilt(build_camera_carrier_plate_local(), (0.0, 14.0, 0.0))
    cam_back = place_tilt(build_camera_back_frame_local(), (0.0, 32.0, 0.0))
    cam_front = place_tilt(build_camera_front_cover_local(), (0.0, 54.0, 0.0))
    cam_elec = place_tilt(build_camera_electronics_and_lens_local(), (0.0, 44.0, 0.0))
    laser_clamp = place_tilt(build_laser_clamp_local(), (0.0, 14.0, 24.0))
    laser_mod = place_tilt(build_laser_module_and_hardware_local(), (0.0, 14.0, 42.0))
    cables_tilt = place_tilt(build_cables_tilt_local(), (0.0, 8.0, -6.0))

    out = {
        "01_Alt_Taban_Plakasi": base_plate,
        "02_Konik_Pan_Servo_Kaidesi": pedestal,
        "03_Taban_ve_Servo_Vidalari": base_fasteners,
        "04_Pan_DS3225_25kg_Servo": pan_servo,
        "05_U_Tipi_Pan_Tilt_Yoke": u_yoke,
        "06_Servo_Horn_ve_Mafsal_Donanimi": yoke_hw,
        "07_Tilt_DS3225_25kg_Servo": tilt_servo,
        "08_Kamera_Lazer_Tasiyici_Plaka": carrier_plate,
        "09_Kamera_Arka_Cerceve": cam_back,
        "10_Kamera_On_Kapak": cam_front,
        "11_USB_Kamera_PCB_Lens_JST": cam_elec,
        "12_Lazer_Kelepcesi": laser_clamp,
        "13_Lazer_Modulu_ve_Pirinc_Halka": laser_mod,
        "14_Kablo_Tesisati": merge_meshes([cables_base, cables_tilt]),
        "15_Kontrol_Kutusu_Govdesi": box_body,
        "17_Arduino_Uno_R3": arduino,
        "18_PCA9685_Servo_Surucu": pca9685,
        "19_MOSFET_Lazer_Surucu": mosfet,
        "20_Orion_2x18650_Pil_Paketi": batteries,
        "21_XL4016_Buck_Konvertor_ve_Anahtar": buck_sw,
    }
    if include_box_lid:
        out["16_Kontrol_Kutusu_Havalandirmali_Kapak"] = box_lid
    return out


# =============================================================================
# 6. EXPORTERS: 3MF (FULL COLOR + THUMBNAIL), GLB (PBR + TEXTURE + ANIM), OBJ+MTL, STL
# =============================================================================
def export_stl_binary(mesh: Mesh, path: str):
    v = mesh.verts
    f = mesh.faces
    n_tris = len(f)
    v0, v1, v2 = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.maximum(norms, 1e-12)

    dtype = np.dtype([
        ("normal", "<f4", 3),
        ("v0", "<f4", 3),
        ("v1", "<f4", 3),
        ("v2", "<f4", 3),
        ("attr", "<u2"),
    ])
    buf = np.zeros(n_tris, dtype=dtype)
    buf["normal"] = normals.astype(np.float32)
    buf["v0"] = v0.astype(np.float32)
    buf["v1"] = v1.astype(np.float32)
    buf["v2"] = v2.astype(np.float32)

    header = b"Pan-Tilt Laser Turret 3D CAD Model (mm)" + b" " * 41
    with open(path, "wb") as fp:
        fp.write(header[:80])
        fp.write(struct.pack("<I", n_tris))
        fp.write(buf.tobytes())


def export_individual_printable_stls():
    """Exports the 7 custom 3D-printed structural parts oriented flat on Z=0 build plate!"""
    def seat_on_z0(m: Mesh) -> Mesh:
        m = m.copy()
        min_z = float(np.min(m.verts[:, 2]))
        cx = 0.5 * (float(np.min(m.verts[:, 0])) + float(np.max(m.verts[:, 0])))
        cy = 0.5 * (float(np.min(m.verts[:, 1])) + float(np.max(m.verts[:, 1])))
        return m.translate(-cx, -cy, -min_z)

    printable = {
        "01_Alt_Taban_Plakasi.stl": seat_on_z0(build_base_plate()),
        "02_Konik_Pan_Servo_Kaidesi.stl": seat_on_z0(build_conical_pan_pedestal()),
        "03_U_Tipi_Pan_Tilt_Yoke.stl": seat_on_z0(build_u_bracket_yoke()),
        "04_Kamera_Lazer_Tasiyici_Plaka.stl": seat_on_z0(build_camera_carrier_plate_local().rotate_x(90)),
        "05_Kamera_Arka_Cerceve.stl": seat_on_z0(build_camera_back_frame_local().rotate_x(90)),
        "06_Kamera_On_Kapak.stl": seat_on_z0(build_camera_front_cover_local().rotate_x(90)),
        "07_Lazer_Kelepcesi.stl": seat_on_z0(build_laser_clamp_local()),
        "08_Kontrol_Kutusu_Govdesi.stl": seat_on_z0(build_control_box_body()),
        "09_Kontrol_Kutusu_Kapagi.stl": seat_on_z0(build_control_box_lid()),
    }
    for fname, mesh in printable.items():
        export_stl_binary(mesh, os.path.join(PARTS_STL_DIR, fname))


def export_3mf(components: Dict[str, Mesh], path: str, thumbnail_png: Optional[bytes] = None):
    """
    Exports a 100% 3MF Core Spec compliant multi-object, full-color .3mf archive
    with BaseMaterials and optional OPC thumbnail (supported by Windows 3D Viewer,
    PowerPoint, Bambu Studio, PrusaSlicer, OrcaSlicer, Fusion 360, Blender).
    """
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
        '  <metadata name="Title">Pan-Tilt Lazer Taret Kamera Sistemi</metadata>',
        '  <metadata name="Designer">TrackingPanTiltCam 3D CAD</metadata>',
        '  <metadata name="Description">2-Eksenli DS3225 25kg Servo Pan-Tilt Lazer ve USB Kamera Sistemi</metadata>',
        '  <resources>',
        '    <basematerials id="1">',
    ]
    for m in MATERIALS:
        hex_col = f"#{m.rgb[0]:02X}{m.rgb[1]:02X}{m.rgb[2]:02X}FF"
        lines.append(f'      <base name="{m.name}" displaycolor="{hex_col}" />')
    lines.append('    </basematerials>')

    obj_ids = []
    next_id = 2
    for name, mesh in components.items():
        if len(mesh.faces) == 0:
            continue
        oid = next_id
        next_id += 1
        obj_ids.append(oid)
        dom_mat = int(np.bincount(mesh.mat_ids).argmax())
        lines.append(f'    <object id="{oid}" name="{name}" type="model" pid="1" pindex="{dom_mat}">')
        lines.append('      <mesh>')
        lines.append('        <vertices>')
        for v in mesh.verts:
            lines.append(f'          <vertex x="{v[0]:.4f}" y="{v[1]:.4f}" z="{v[2]:.4f}" />')
        lines.append('        </vertices>')
        lines.append('        <triangles>')
        for tri, mid in zip(mesh.faces, mesh.mat_ids):
            if mid != dom_mat:
                lines.append(f'          <triangle v1="{tri[0]}" v2="{tri[1]}" v3="{tri[2]}" pid="1" pindex="{mid}" />')
            else:
                lines.append(f'          <triangle v1="{tri[0]}" v2="{tri[1]}" v3="{tri[2]}" />')
        lines.append('        </triangles>')
        lines.append('      </mesh>')
        lines.append('    </object>')

    lines.append('  </resources>')
    lines.append('  <build>')
    for oid in obj_ids:
        lines.append(f'    <item objectid="{oid}" />')
    lines.append('  </build>')
    lines.append('</model>')
    model_xml = "\n".join(lines).encode("utf-8")

    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml" />\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml" />\n'
        '  <Default Extension="png" ContentType="image/png" />\n'
        '</Types>\n'
    ).encode("utf-8")

    rel_thumb = (
        '  <Relationship Target="/Metadata/thumbnail.png" Id="rel-2" '
        'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail" />\n'
        if thumbnail_png else ""
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" />\n'
        f'{rel_thumb}'
        '</Relationships>\n'
    ).encode("utf-8")

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", model_xml)
        if thumbnail_png:
            zf.writestr("Metadata/thumbnail.png", thumbnail_png)


def export_obj_mtl(components: Dict[str, Mesh], obj_path: str, mtl_path: str, tex_filename: str):
    mtl_lines = ["# Pan-Tilt Laser Turret Material Library"]
    for m in MATERIALS:
        r, g, b = m.rgb[0] / 255.0, m.rgb[1] / 255.0, m.rgb[2] / 255.0
        spec = 0.2 + 0.7 * (1.0 - m.roughness)
        ns = max(8.0, (1.0 - m.roughness) ** 2 * 400.0)
        mtl_lines.append(f"\nnewmtl {m.name}")
        mtl_lines.append(f"Ka {r*0.2:.4f} {g*0.2:.4f} {b*0.2:.4f}")
        mtl_lines.append(f"Kd {r:.4f} {g:.4f} {b:.4f}")
        mtl_lines.append(f"Ks {spec:.4f} {spec:.4f} {spec:.4f}")
        mtl_lines.append(f"Ns {ns:.1f}")
        mtl_lines.append("illum 2")
        if m.textured:
            mtl_lines.append(f"map_Kd {tex_filename}")
    with open(mtl_path, "w", encoding="utf-8") as fp:
        fp.write("\n".join(mtl_lines) + "\n")

    obj_lines = [
        "# Pan-Tilt Laser Tracking Camera Turret (Units: mm, Z-up)",
        f"mtllib {os.path.basename(mtl_path)}",
    ]
    v_off = 1
    vt_off = 1
    for name, mesh in components.items():
        if len(mesh.faces) == 0:
            continue
        obj_lines.append(f"\no {name}")
        for v in mesh.verts:
            obj_lines.append(f"v {v[0]:.4f} {v[1]:.4f} {v[2]:.4f}")
        uvs = mesh.uvs if mesh.uvs is not None else np.zeros((len(mesh.verts), 2))
        for uv in uvs:
            # OBJ V=0 is bottom, flip V from glTF top-down convention
            obj_lines.append(f"vt {uv[0]:.4f} {1.0 - uv[1]:.4f}")
        # Group faces by material
        for mid in np.unique(mesh.mat_ids):
            obj_lines.append(f"usemtl {MATERIALS[mid].name}")
            mask = mesh.mat_ids == mid
            for tri in mesh.faces[mask]:
                a, b, c = tri[0] + v_off, tri[1] + v_off, tri[2] + v_off
                ta, tb, tc = tri[0] + vt_off, tri[1] + vt_off, tri[2] + vt_off
                obj_lines.append(f"f {a}/{ta} {b}/{tb} {c}/{tc}")
        v_off += len(mesh.verts)
        vt_off += len(uvs)
    with open(obj_path, "w", encoding="utf-8") as fp:
        fp.write("\n".join(obj_lines) + "\n")


def export_glb_animated(path: str, tex_png: bytes):
    """
    Exports a 100% spec-compliant glTF 2.0 Binary (.glb) presentation model:
      - Standard glTF Y-Up right-handed coordinates in meters (so PowerPoint / Windows 3D Viewer show it upright facing forward!)
      - Full PBR Metallic-Roughness materials + embedded 1024x512 DS3225 25Kg PNG texture!
      - True Kinematic Hierarchy:
          Root -> Base_Static
               -> Pan_Axis (rotates around Y-up!)
                  -> U_Bracket_Yoke
                  -> Tilt_Axis (at Y = 0.106m, rotates around X!)
                     -> Camera_Laser_Head
      - Built-in smooth Pan-Tilt target-tracking animation (playable directly inside PowerPoint & Windows 3D Viewer)!
    """
    # Coordinate transform: CAD (X right, Y forward, Z up, mm) -> glTF (X right, Y up, Z forward-toward-viewer, meters)
    # Wait: in glTF, +Z faces the default front camera!
    # Check right-handed determinant for (gx, gy, gz) = (-x, z, y) / 1000:
    #   row0=(-1,0,0), row1=(0,0,1), row2=(0,1,0) -> det = -1 * (0 - 1) = +1!!
    #   AND +Y_cad (optical lens forward!) maps to +Z_gltf (facing the front viewer directly!!),
    #   AND +Z_cad (up!) maps to +Y_gltf (upright!!),
    #   AND +X_cad (camera's right) maps to -X_gltf (viewer's left — exact mirror-free front view!!).
    def cad_to_gltf(verts_mm: np.ndarray) -> np.ndarray:
        return np.column_stack([-verts_mm[:, 0], verts_mm[:, 2], verts_mm[:, 1]]) / 1000.0

    def compute_smooth_or_flat_buffers(mesh: Mesh):
        """Split triangles by material with crisp face normals (creased CAD look) & UVs."""
        prims = []
        v_gltf = cad_to_gltf(mesh.verts)
        uv_arr = mesh.uvs if mesh.uvs is not None else np.zeros((len(mesh.verts), 2), dtype=np.float64)
        for mid in np.unique(mesh.mat_ids):
            f_sub = mesh.faces[mesh.mat_ids == mid]
            if len(f_sub) == 0:
                continue
            # Unroll vertices per triangle for razor-sharp CAD facet shading (smooth where dense tessellation!)
            p0 = v_gltf[f_sub[:, 0]]
            p1 = v_gltf[f_sub[:, 1]]
            p2 = v_gltf[f_sub[:, 2]]
            n = np.cross(p1 - p0, p2 - p0)
            nl = np.linalg.norm(n, axis=1, keepdims=True)
            n = n / np.maximum(nl, 1e-12)

            n_tri = len(f_sub)
            pos = np.empty((n_tri * 3, 3), dtype=np.float32)
            pos[0::3] = p0
            pos[1::3] = p1
            pos[2::3] = p2

            nor = np.repeat(n.astype(np.float32), 3, axis=0)

            uv_out = np.empty((n_tri * 3, 2), dtype=np.float32)
            uv_out[0::3] = uv_arr[f_sub[:, 0]]
            uv_out[1::3] = uv_arr[f_sub[:, 1]]
            uv_out[2::3] = uv_arr[f_sub[:, 2]]

            idx = np.arange(n_tri * 3, dtype=np.uint32)
            prims.append((int(mid), pos, nor, uv_out, idx))
        return prims

    # Build the kinematic sub-assemblies in their local frames!
    mesh_base = merge_meshes([
        build_base_plate(),
        build_conical_pan_pedestal(),
        build_base_fasteners(),
        build_pan_servo_placed(),
        build_cables_static(),
    ])
    mesh_box = merge_meshes([
        build_control_box_body(),
        build_arduino_uno_placed(),
        build_pca9685_placed(),
        build_mosfet_module_placed(),
        build_battery_pack_placed(),
        build_buck_converter_and_switch_placed(),
    ])
    mesh_box_lid = build_control_box_lid()
    mesh_pan = merge_meshes([
        build_u_bracket_yoke(),
        build_yoke_hardware(),
    ])
    mesh_tilt = merge_meshes([
        build_tilt_servo_local(),
        build_camera_carrier_plate_local(),
        build_camera_back_frame_local(),
        build_camera_front_cover_local(),
        build_camera_electronics_and_lens_local(),
        build_laser_clamp_local(),
        build_laser_module_and_hardware_local(),
        build_cables_tilt_local(),
    ])

    bin_chunks = bytearray()
    buffer_views = []
    accessors = []

    def add_buffer_view(data: bytes, target: Optional[int] = None) -> int:
        # 4-byte alignment
        while len(bin_chunks) % 4 != 0:
            bin_chunks.append(0)
        off = len(bin_chunks)
        bin_chunks.extend(data)
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target is not None:
            bv["target"] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    def add_accessor(arr: np.ndarray, comp_type: int, acc_type: str, target: Optional[int] = None,
                     with_minmax: bool = False) -> int:
        bv_idx = add_buffer_view(arr.tobytes(), target=target)
        acc = {
            "bufferView": bv_idx,
            "componentType": comp_type,
            "count": int(arr.shape[0]),
            "type": acc_type,
        }
        if with_minmax:
            if arr.ndim == 1:
                acc["min"] = [float(np.min(arr))]
                acc["max"] = [float(np.max(arr))]
            else:
                acc["min"] = [float(x) for x in np.min(arr, axis=0)]
                acc["max"] = [float(x) for x in np.max(arr, axis=0)]
        idx = len(accessors)
        accessors.append(acc)
        return idx

    # Embed PNG texture in binary buffer
    tex_bv = add_buffer_view(tex_png, target=None)
    images = [{"bufferView": tex_bv, "mimeType": "image/png", "name": "DS3225_25Kg_Label"}]
    samplers = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}]
    textures = [{"sampler": 0, "source": 0}]

    # Build glTF PBR materials
    gltf_materials = []
    for m in MATERIALS:
        # Convert sRGB to linear for glTF 2.0 baseColorFactor
        def srgb_to_lin(c):
            x = c / 255.0
            return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

        pbr = {
            "metallicFactor": m.metallic,
            "roughnessFactor": m.roughness,
        }
        if m.textured:
            pbr["baseColorTexture"] = {"index": 0}
            pbr["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        else:
            pbr["baseColorFactor"] = [srgb_to_lin(m.rgb[0]), srgb_to_lin(m.rgb[1]), srgb_to_lin(m.rgb[2]), m.alpha]
        gltf_materials.append({"name": m.name, "pbrMetallicRoughness": pbr})

    # Convert the kinematic meshes to glTF meshes
    gltf_meshes = []
    for m_name, m_obj in [
        ("Taban_ve_Pan_Servo", mesh_base),
        ("U_Tipi_Pan_Yoke", mesh_pan),
        ("Tilt_Kamera_ve_Lazer_Kafasi", mesh_tilt),
        ("Kontrol_Kutusu_ve_Elektronik", mesh_box),
        ("Kontrol_Kutusu_Havalandirmali_Kapak", mesh_box_lid),
    ]:
        prims_json = []
        for mid, pos, nor, uv_out, idx in compute_smooth_or_flat_buffers(m_obj):
            acc_pos = add_accessor(pos, 5126, "VEC3", target=34962, with_minmax=True)
            acc_nor = add_accessor(nor, 5126, "VEC3", target=34962)
            acc_uv = add_accessor(uv_out, 5126, "VEC2", target=34962)
            acc_idx = add_accessor(idx, 5125, "SCALAR", target=34963)
            prims_json.append({
                "attributes": {"POSITION": acc_pos, "NORMAL": acc_nor, "TEXCOORD_0": acc_uv},
                "indices": acc_idx,
                "material": mid,
            })
        gltf_meshes.append({"name": m_name, "primitives": prims_json})

    # Helper quaternion from axis-angle (x, y, z, w)
    def quat_y(deg):
        a = math.radians(deg) / 2.0
        return [0.0, math.sin(a), 0.0, math.cos(a)]

    def quat_x(deg):
        # In glTF coords (-x, z, y): pitching +Z_gltf (camera forward) UP toward +Y_gltf is a NEGATIVE X rotation!
        # Verify: rotate (0,0,1) by angle a around +X -> (0, -sin(a), cos(a)). So a = -tilt_rad pitches UP!
        a = -math.radians(deg) / 2.0
        return [math.sin(a), 0.0, 0.0, math.cos(a)]

    # Kinematic Scene Graph Nodes
    nodes = [
        {"name": "PanTilt_Lazer_Taret_Root", "children": [1, 2, 4, 5]},
        {"name": "01_Sabit_Taban_ve_Pan_Servo", "mesh": 0},
        {"name": "02_Pan_Eksen_Grubu", "mesh": 1, "rotation": quat_y(0.0), "children": [3]},
        {
            "name": "03_Tilt_Eksen_Kamera_Lazer",
            "mesh": 2,
            "translation": [0.0, Z_TILT_PIVOT / 1000.0, 0.0],
            "rotation": quat_x(DEFAULT_TILT_DEG),
        },
        {"name": "04_Arka_Kontrol_Kutusu_ve_Elektronik", "mesh": 3},
        {"name": "05_Kontrol_Kutusu_Havalandirmali_Kapak", "mesh": 4},
    ]

    # Playable glTF 2.0 Animation: Smooth Target-Tracking Pan-Tilt Sweep (8-second loop)
    n_keys = 49
    times = np.linspace(0.0, 8.0, n_keys, dtype=np.float32)
    pan_quats = np.zeros((n_keys, 4), dtype=np.float32)
    tilt_quats = np.zeros((n_keys, 4), dtype=np.float32)
    for i, t in enumerate(times):
        phase = 2.0 * math.pi * t / 8.0
        p_deg = 42.0 * math.sin(phase)
        t_deg = DEFAULT_TILT_DEG + 18.0 * math.sin(phase * 2.0)
        pan_quats[i] = quat_y(p_deg)
        tilt_quats[i] = quat_x(t_deg)

    acc_time = add_accessor(times, 5126, "SCALAR", with_minmax=True)
    acc_pan_q = add_accessor(pan_quats, 5126, "VEC4")
    acc_tilt_q = add_accessor(tilt_quats, 5126, "VEC4")

    animations = [{
        "name": "Pan_Tilt_Hedef_Takip_Taramasi",
        "channels": [
            {"sampler": 0, "target": {"node": 2, "path": "rotation"}},
            {"sampler": 1, "target": {"node": 3, "path": "rotation"}},
        ],
        "samplers": [
            {"input": acc_time, "interpolation": "LINEAR", "output": acc_pan_q},
            {"input": acc_time, "interpolation": "LINEAR", "output": acc_tilt_q},
        ],
    }]

    while len(bin_chunks) % 4 != 0:
        bin_chunks.append(0)

    gltf_json = {
        "asset": {"version": "2.0", "generator": "TrackingPanTiltCam Parametric CAD Exporter"},
        "scene": 0,
        "scenes": [{"name": "PanTilt_Sunum", "nodes": [0]}],
        "nodes": nodes,
        "meshes": gltf_meshes,
        "materials": gltf_materials,
        "textures": textures,
        "images": images,
        "samplers": samplers,
        "animations": animations,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_chunks)}],
    }

    json_bytes = json.dumps(gltf_json, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_chunks)
    with open(path, "wb") as fp:
        fp.write(struct.pack("<4sII", b"glTF", 2, total_len))
        fp.write(struct.pack("<I4s", len(json_bytes), b"JSON"))
        fp.write(json_bytes)
        fp.write(struct.pack("<I4s", len(bin_chunks), b"BIN\x00"))
        fp.write(bin_chunks)


# =============================================================================
# 7. PIXEL-EXACT Z-BUFFER PBR STUDIO 3D RENDERER (ZERO SORTING ARTIFACTS!)
# =============================================================================
def render_studio_view(components: Dict[str, Mesh], out_path: str,
                       cam_azim_deg: float = -36.0, cam_elev_deg: float = 22.0,
                       cam_dist: float = 440.0, target=(0.0, 0.0, 78.0),
                       size=(1200, 900), title_badge: Optional[str] = None,
                       tex_img_rgb: Optional[np.ndarray] = None,
                       draw_laser_beam: bool = False,
                       tilt_deg: float = DEFAULT_TILT_DEG, pan_deg: float = 0.0) -> bytes:
    """True per-pixel Z-buffered PBR-lit studio renderer with 1.5x SSAA and exact UV texture sampling."""
    ss = 1.5
    W, H = int(size[0] * ss), int(size[1] * ss)

    # Clean light-studio radial vignette backdrop
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W * 0.5) / (W * 0.55)
    ny = (yy - H * 0.44) / (H * 0.62)
    rad = np.clip(nx * nx + ny * ny, 0.0, 1.8)
    bg_r = np.clip(246.0 - 38.0 * rad, 195, 248)
    bg_g = np.clip(248.0 - 35.0 * rad, 200, 250)
    bg_b = np.clip(252.0 - 28.0 * rad, 210, 254)
    canvas = np.stack([bg_b, bg_g, bg_r], axis=-1).astype(np.uint8)  # BGR
    zbuf = np.full((H, W), 1e9, dtype=np.float32)

    # Camera setup (Z-up)
    az = math.radians(cam_azim_deg)
    el = math.radians(cam_elev_deg)
    tgt = np.array(target, dtype=np.float64)
    cam_pos = tgt + cam_dist * np.array([
        math.sin(az) * math.cos(el),
        math.cos(az) * math.cos(el),
        math.sin(el),
    ])
    fwd = tgt - cam_pos
    fwd /= np.linalg.norm(fwd)
    world_up = np.array([0.0, 0.0, 1.0])
    right = np.cross(fwd, world_up)
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)

    fov_y = math.radians(34.0)
    f_px = (H / 2.0) / math.tan(fov_y / 2.0)

    def project(pts3d: np.ndarray):
        rel = pts3d - cam_pos
        xc = rel @ right
        yc = rel @ up
        zc = rel @ fwd
        zc_safe = np.maximum(zc, 1.0)
        u = W * 0.5 + f_px * (xc / zc_safe)
        v = H * 0.5 - f_px * (yc / zc_safe)
        return u, v, zc

    # Perspective studio floor grid & soft ambient ground shadow under base plate
    grid_col = (218, 222, 228)
    for g in range(-180, 181, 30):
        p_a = np.array([[g, -180.0, -0.2], [g, 180.0, -0.2]])
        ua, va, za = project(p_a)
        if np.all(za > 5):
            cv2.line(canvas, (int(ua[0]), int(va[0])), (int(ua[1]), int(va[1])), grid_col, 1, cv2.LINE_AA)
        p_b = np.array([[-180.0, g, -0.2], [180.0, g, -0.2]])
        ub, vb, zb = project(p_b)
        if np.all(zb > 5):
            cv2.line(canvas, (int(ub[0]), int(vb[0])), (int(ub[1]), int(vb[1])), grid_col, 1, cv2.LINE_AA)

    sh_pts = rounded_rect_2d(212.0, 212.0, 16.0, 8)
    sh_3d = np.column_stack([sh_pts[:, 0] + 8.0, sh_pts[:, 1] - 8.0, np.full(len(sh_pts), -0.1)])
    us, vs, _ = project(sh_3d)
    shadow_layer = canvas.copy()
    cv2.fillConvexPoly(shadow_layer, np.column_stack([us, vs]).astype(np.int32), (170, 176, 186), cv2.LINE_AA)
    canvas = cv2.addWeighted(shadow_layer, 0.38, canvas, 0.62, 0)

    all_mesh = merge_meshes(list(components.values()))
    verts = all_mesh.verts
    faces = all_mesh.faces
    mids = all_mesh.mat_ids
    uvs = all_mesh.uvs if all_mesh.uvs is not None else np.zeros((len(verts), 2), dtype=np.float64)

    u_all, v_all, z_all = project(verts)
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    centers = (v0 + v1 + v2) / 3.0
    normals = np.cross(v1 - v0, v2 - v0)
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)

    view_dirs = cam_pos - centers
    view_dirs /= np.maximum(np.linalg.norm(view_dirs, axis=1, keepdims=True), 1e-12)
    ndotv = np.einsum("ij,ij->i", normals, view_dirs)
    vis = (ndotv > -0.01) & (z_all[faces[:, 0]] > 5) & (z_all[faces[:, 1]] > 5) & (z_all[faces[:, 2]] > 5)

    faces_v = faces[vis]
    mids_v = mids[vis]
    normals_v = normals[vis]
    view_v = view_dirs[vis]

    # 3-Point Studio Lighting (Key, Cool Fill, Rim)
    l_key = right * 0.55 + up * 0.72 - fwd * 0.42
    l_key /= np.linalg.norm(l_key)
    l_fill = -right * 0.75 + up * 0.35 - fwd * 0.55
    l_fill /= np.linalg.norm(l_fill)
    l_rim = -right * 0.25 + up * 0.65 + fwd * 0.72
    l_rim /= np.linalg.norm(l_rim)

    mat_rgb = np.array([m.rgb for m in MATERIALS], dtype=np.float32) / 255.0
    mat_met = np.array([m.metallic for m in MATERIALS], dtype=np.float32)
    mat_rgh = np.array([m.roughness for m in MATERIALS], dtype=np.float32)

    base_col = mat_rgb[mids_v]
    met = mat_met[mids_v][:, None]
    rgh = mat_rgh[mids_v][:, None]

    diff_key = np.clip(normals_v @ l_key, 0.0, 1.0)[:, None]
    diff_fill = np.clip(normals_v @ l_fill, 0.0, 1.0)[:, None]
    hemi = 0.5 + 0.5 * normals_v[:, 2:3]
    ambient = 0.24 + 0.16 * hemi

    h_key = l_key + view_v
    h_key /= np.maximum(np.linalg.norm(h_key, axis=1, keepdims=True), 1e-12)
    shin = np.clip(6.0 + (1.0 - rgh) ** 2.2 * 140.0, 6.0, 160.0)
    spec_key = np.power(np.clip(np.einsum("ij,ij->i", normals_v, h_key), 0.0, 1.0)[:, None], shin)

    h_rim = l_rim + view_v
    h_rim /= np.maximum(np.linalg.norm(h_rim, axis=1, keepdims=True), 1e-12)
    spec_rim = np.power(np.clip(np.einsum("ij,ij->i", normals_v, h_rim), 0.0, 1.0)[:, None], 18.0)

    fresnel = np.power(1.0 - np.clip(np.einsum("ij,ij->i", normals_v, view_v), 0.0, 1.0)[:, None], 3.0)
    spec_tint = (1.0 - met) * np.array([1.0, 1.0, 1.0]) + met * base_col
    spec_strength = (0.18 + 0.72 * met) * (1.15 - 0.85 * rgh)

    light_mul = (ambient + 0.78 * diff_key + 0.34 * diff_fill)[:, 0]
    col_lin = (
        base_col * (ambient + 0.78 * diff_key + 0.34 * diff_fill)
        + spec_tint * spec_strength * (0.95 * spec_key + 0.35 * spec_rim)
        + (0.15 + 0.18 * met) * fresnel * np.array([0.85, 0.90, 1.0])
    )
    col_lin = col_lin / (1.0 + 0.22 * col_lin)
    col_bgr = np.clip(col_lin[:, ::-1] * 255.0, 0, 255).astype(np.uint8)

    # Pixel-exact Z-buffer rasterization!
    textured_mids = {i for i, m in enumerate(MATERIALS) if m.textured}
    tex_bgr = cv2.cvtColor(tex_img_rgb, cv2.COLOR_RGB2BGR) if tex_img_rgb is not None else None
    th, tw = (tex_bgr.shape[:2] if tex_bgr is not None else (0, 0))

    i0, i1, i2 = faces_v[:, 0], faces_v[:, 1], faces_v[:, 2]
    x0, y0, z0 = u_all[i0], v_all[i0], z_all[i0]
    x1, y1, z1 = u_all[i1], v_all[i1], z_all[i1]
    x2, y2, z2 = u_all[i2], v_all[i2], z_all[i2]

    # Precompute 2D signed areas & integer bounding boxes
    area2 = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    valid = np.abs(area2) > 0.25

    min_x = np.maximum(0, np.floor(np.minimum(np.minimum(x0, x1), x2)).astype(np.int32))
    max_x = np.minimum(W - 1, np.ceil(np.maximum(np.maximum(x0, x1), x2)).astype(np.int32))
    min_y = np.maximum(0, np.floor(np.minimum(np.minimum(y0, y1), y2)).astype(np.int32))
    max_y = np.minimum(H - 1, np.ceil(np.maximum(np.maximum(y0, y1), y2)).astype(np.int32))

    # Perspective-correct 1/z and u/z, v/z for textured triangles
    inv_z0, inv_z1, inv_z2 = 1.0 / z0, 1.0 / z1, 1.0 / z2

    for k in np.where(valid)[0]:
        lx0, lx1, ly0, ly1 = min_x[k], max_x[k], min_y[k], max_y[k]
        if lx0 > lx1 or ly0 > ly1:
            continue
        ax, ay = x0[k], y0[k]
        bx, by = x1[k], y1[k]
        cx, cy = x2[k], y2[k]
        inv_a = 1.0 / area2[k]

        gx = np.arange(lx0, lx1 + 1, dtype=np.float32) + 0.5
        gy = np.arange(ly0, ly1 + 1, dtype=np.float32) + 0.5
        px, py = gx[None, :], gy[:, None]

        w0 = ((bx - px) * (cy - py) - (by - py) * (cx - px)) * inv_a
        w1 = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) * inv_a
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            continue

        iz = w0 * inv_z0[k] + w1 * inv_z1[k] + w2 * inv_z2[k]
        z_pix = 1.0 / np.maximum(iz, 1e-9)

        zb_sub = zbuf[ly0:ly1 + 1, lx0:lx1 + 1]
        closer = inside & (z_pix < zb_sub)
        if not np.any(closer):
            continue

        zb_sub[closer] = z_pix[closer]
        cv_sub = canvas[ly0:ly1 + 1, lx0:lx1 + 1]

        if tex_bgr is not None and int(mids_v[k]) in textured_mids:
            uv0, uv1, uv2 = uvs[i0[k]], uvs[i1[k]], uvs[i2[k]]
            u_persp = (w0[closer] * uv0[0] * inv_z0[k] + w1[closer] * uv1[0] * inv_z1[k] + w2[closer] * uv2[0] * inv_z2[k]) * z_pix[closer]
            v_persp = (w0[closer] * uv0[1] * inv_z0[k] + w1[closer] * uv1[1] * inv_z1[k] + w2[closer] * uv2[1] * inv_z2[k]) * z_pix[closer]
            tx = np.clip((u_persp * (tw - 1)).astype(np.int32), 0, tw - 1)
            ty = np.clip((v_persp * (th - 1)).astype(np.int32), 0, th - 1)
            sh = float(np.clip(light_mul[k], 0.48, 1.12))
            cv_sub[closer] = np.clip(tex_bgr[ty, tx].astype(np.float32) * sh, 0, 255).astype(np.uint8)
        else:
            cv_sub[closer] = col_bgr[k]

    # Optional glowing red laser beam in hero presentation render!
    if draw_laser_beam:
        t_rad = math.radians(tilt_deg)
        p_rad = math.radians(pan_deg)
        def xform_pt(pt):
            x, y, z = pt
            y2 = y * math.cos(t_rad) - z * math.sin(t_rad)
            z2 = y * math.sin(t_rad) + z * math.cos(t_rad) + Z_TILT_PIVOT
            x3 = x * math.cos(p_rad) - y2 * math.sin(p_rad)
            y3 = x * math.sin(p_rad) + y2 * math.cos(p_rad)
            return np.array([x3, y3, z2])
        p_start = xform_pt((0.0, 41.5, 44.5))
        p_end = xform_pt((0.0, 210.0, 44.5))
        ul, vl, _ = project(np.vstack([p_start, p_end]))
        pt0, pt1 = (int(ul[0]), int(vl[0])), (int(ul[1]), int(vl[1]))
        glow = canvas.copy()
        cv2.line(glow, pt0, pt1, (45, 45, 255), 11, cv2.LINE_AA)
        canvas = cv2.addWeighted(glow, 0.36, canvas, 0.64, 0)
        cv2.line(canvas, pt0, pt1, (145, 145, 255), 3, cv2.LINE_AA)

    final = cv2.resize(canvas, size, interpolation=cv2.INTER_AREA)

    if title_badge:
        pil_img = Image.fromarray(cv2.cvtColor(final, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img)
        font_path = "C:/Windows/Fonts/segoeuib.ttf"
        f_title = ImageFont.truetype(font_path, 21) if os.path.exists(font_path) else ImageFont.load_default()
        f_sub = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 14) if os.path.exists("C:/Windows/Fonts/segoeui.ttf") else ImageFont.load_default()
        sub_txt = "Pan-Tilt Lazer Taret 3D CAD  |  2x DS3225 25Kg  |  1:1 mm"
        tb1 = draw.textbbox((0, 0), title_badge, font=f_title)
        tb2 = draw.textbbox((0, 0), sub_txt, font=f_sub)
        box_w = max(tb1[2] - tb1[0], tb2[2] - tb2[0]) + 40
        draw.rounded_rectangle([24, 20, 24 + box_w, 80], radius=10, fill=(22, 26, 34), outline=(66, 76, 94), width=1)
        draw.text((42, 28), title_badge, fill=(244, 247, 252), font=f_title)
        draw.text((42, 55), sub_txt, fill=(168, 178, 196), font=f_sub)
        final = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    cv2.imwrite(out_path, final)
    ok, png_buf = cv2.imencode(".png", final)
    return png_buf.tobytes() if ok else b""


# =============================================================================
# 8. EXPORT COMPACT KINEMATIC JSON FOR OFFLINE WEBGL 3D PRESENTATION STUDIO
# =============================================================================
def export_webgl_scene_json(path: str):
    """Exports the 3 kinematic groups + per-part metadata as compact quantized arrays for WebGL."""
    # Group each logical part with its kinematic parent ('base', 'pan', 'tilt') and explode vector!
    specs = [
        ("Alt Taban Plakası (200×200×8 mm)", "base", (0, 0, -24), False, build_base_plate()),
        ("Konik Pan Servo Kaidesi", "base", (0, 0, 0), False, build_conical_pan_pedestal()),
        ("Taban & Pan Servo Vidaları (M4/M3)", "base", (0, 0, 14), False, build_base_fasteners()),
        ("Pan Servo — DS3225 25Kg Dijital", "base", (0, 0, 28), False, build_pan_servo_placed()),
        ("Pan-Tilt & Kontrol Kutusu Kabloları", "base", (0, -10, 16), False, build_cables_static()),
        ("U-Tipi Pan-Tilt Boyunduruğu (Yoke)", "pan", (0, 0, 56), False, build_u_bracket_yoke()),
        ("25T Alüminyum Horn & Mafsal Donanımı", "pan", (0, 0, 48), False, build_yoke_hardware()),
        ("Tilt Servo — DS3225 25Kg Dijital", "tilt", (0, -22, 0), False, build_tilt_servo_local()),
        ("Kamera & Lazer Taşıyıcı Plaka", "tilt", (0, 14, 0), False, build_camera_carrier_plate_local()),
        ("Kamera Arka Çerçevesi", "tilt", (0, 34, 0), False, build_camera_back_frame_local()),
        ("Kamera Ön Kapağı (JST Çentikli)", "tilt", (0, 58, 0), False, build_camera_front_cover_local()),
        ("UVC USB Kamera PCB, M12 Lens & JST", "tilt", (0, 46, 0), False, build_camera_electronics_and_lens_local()),
        ("Üst Lazer Kelepçesi (Split C-Ring)", "tilt", (0, 14, 24), False, build_laser_clamp_local()),
        ("Odaklanabilir 12mm Lazer & Pirinç Halka", "tilt", (0, 14, 44), False, build_laser_module_and_hardware_local()),
        ("Kamera, Lazer & Tilt Kablo Tesisatı", "tilt", (0, 6, -10), False, build_cables_tilt_local()),
        ("Arka Kontrol Kutusu Gövdesi (200×160)", "base", (0, -18, -12), False, build_control_box_body()),
        ("Havalandırmalı Üst Kapak (45° Kanallı)", "base", (0, -18, 72), True, build_control_box_lid()),
        ("Arduino Uno R3 Kontrol Kartı", "base", (0, -18, 22), False, build_arduino_uno_placed()),
        ("PCA9685 16-Kanal Servo Sürücü", "base", (0, -18, 28), False, build_pca9685_placed()),
        ("Çift MOSFET Lazer Sürücü Modülü", "base", (0, -18, 32), False, build_mosfet_module_placed()),
        ("2× Orion 18650 3.7V Pil Paketi", "base", (0, -18, 30), False, build_battery_pack_placed()),
        ("XL4016 300W Buck Konvertör & Anahtar", "base", (0, -18, 24), False, build_buck_converter_and_switch_placed()),
    ]

    parts_out = []
    for title, group, exp_vec, is_lid, mesh in specs:
        # Pack per-triangle positions (rounded to 0.05mm -> compact!), flat normals, and material indices
        v = mesh.verts
        f = mesh.faces
        mids = mesh.mat_ids
        p0, p1, p2 = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
        n = np.cross(p1 - p0, p2 - p0)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)

        # Group by material inside each part for minimal JSON size (shared vertex indices per material + UVs for textured mats!)
        sub_batches = []
        uv_arr = mesh.uvs if mesh.uvs is not None else np.zeros((len(v), 2), dtype=np.float64)
        for mid in np.unique(mids):
            mask = mids == mid
            f_sub = f[mask]
            # Compact vertex indexing
            uniq, inv = np.unique(f_sub.reshape(-1), return_inverse=True)
            v_sub = np.round(v[uniq] * 20.0).astype(int).reshape(-1).tolist()  # quantized 0.05mm ints!
            i_sub = inv.astype(int).tolist()
            batch = {"m": int(mid), "v": v_sub, "i": i_sub}
            if MATERIALS[int(mid)].textured:
                batch["uv"] = np.round(uv_arr[uniq] * 2048.0).astype(int).reshape(-1).tolist()
            sub_batches.append(batch)
        parts_out.append({
            "name": title,
            "group": group,
            "explode": list(exp_vec),
            "isLid": is_lid,
            "batches": sub_batches,
        })

    payload = {
        "tiltPivotZ": Z_TILT_PIVOT,
        "defaultTiltDeg": DEFAULT_TILT_DEG,
        "materials": [
            {"name": m.name, "rgb": list(m.rgb), "met": m.metallic, "rgh": m.roughness, "tex": m.textured}
            for m in MATERIALS
        ],
        "parts": parts_out,
    }
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, separators=(",", ":"))


# =============================================================================
# 9. MAIN PIPELINE + VALIDATION
# =============================================================================
def validate_and_report(components: Dict[str, Mesh], path_3mf: str, path_glb: str):
    print("\n=== 3D CAD VALIDATION REPORT ===")
    total_v, total_f = 0, 0
    neg_vols = []
    for name, m in components.items():
        vol = signed_volume(m.verts, m.faces)
        total_v += len(m.verts)
        total_f += len(m.faces)
        if vol < 0:
            neg_vols.append((name, vol))
        print(f"  {name:34s} | verts={len(m.verts):5d} | tris={len(m.faces):5d} | vol={vol:9.1f} mm^3")
    merged = merge_meshes(list(components.values()))
    bmin = np.min(merged.verts, axis=0)
    bmax = np.max(merged.verts, axis=0)
    dims = bmax - bmin
    print(f"TOTAL: {total_v:,} vertices, {total_f:,} triangles")
    print(f"Bounding Box (mm): X=[{bmin[0]:.1f}, {bmax[0]:.1f}], Y=[{bmin[1]:.1f}, {bmax[1]:.1f}], Z=[{bmin[2]:.1f}, {bmax[2]:.1f}]")
    print(f"Overall Size (mm): {dims[0]:.1f} x {dims[1]:.1f} x {dims[2]:.1f} mm")
    assert not neg_vols, f"Inverted winding detected: {neg_vols}"

    # Verify 3MF ZIP & XML integrity
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(path_3mf, "r") as zf:
        names = zf.namelist()
        assert "[Content_Types].xml" in names and "_rels/.rels" in names and "3D/3dmodel.model" in names
        root = ET.fromstring(zf.read("3D/3dmodel.model"))
        print(f"3MF OK: {os.path.getsize(path_3mf)/1024:.1f} KB, entries={names}")

    # Verify GLB header & JSON chunk
    with open(path_glb, "rb") as fp:
        magic, ver, length = struct.unpack("<4sII", fp.read(12))
        assert magic == b"glTF" and ver == 2 and length == os.path.getsize(path_glb)
        jlen, jtype = struct.unpack("<I4s", fp.read(8))
        assert jtype == b"JSON"
        g = json.loads(fp.read(jlen).decode("utf-8"))
        print(f"GLB OK: {length/1024:.1f} KB, nodes={len(g['nodes'])}, meshes={len(g['meshes'])}, animations={len(g['animations'])}")


def build_comparison_sheet(out_path: str):
    """Creates a clean side-by-side comparison sheet: Real Hardware Video vs. Reconstructed 3D CAD Renders."""
    vid_path = os.environ.get("TARET_REF_VIDEO", "")
    if not vid_path or not os.path.exists(vid_path):
        return
    cap = cv2.VideoCapture(vid_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
    pairs = [
        ("Ön-İzometrik Görünüm", 11.3, (260, 1460, 40, 1040), os.path.join(RENDERS_DIR, "01_izometrik_on.png")),
        ("Arka Servo & Lazer Görünümü", 17.0, (320, 1520, 140, 1060), os.path.join(RENDERS_DIR, "02_izometrik_arka.png")),
        ("Ön Kamera & Lazer Hizası", 5.6, (300, 1500, 40, 1040), os.path.join(RENDERS_DIR, "04_on_gorunum.png")),
    ]
    cell_w, cell_h = 560, 440
    margin, header_h = 28, 76
    W = margin * 3 + cell_w * 2
    H = header_h + margin * 4 + cell_h * 3
    sheet = Image.new("RGB", (W, H), (242, 245, 250))
    draw = ImageDraw.Draw(sheet)
    f_h = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 26) if os.path.exists("C:/Windows/Fonts/segoeuib.ttf") else ImageFont.load_default()
    f_l = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 17) if os.path.exists("C:/Windows/Fonts/segoeuib.ttf") else ImageFont.load_default()
    draw.rectangle([0, 0, W, header_h], fill=(20, 24, 32))
    draw.text((margin, 22), "Gerçek Prototip (Video)  vs.  3D CAD Modeli (.3MF / .GLB)", fill=(245, 248, 252), font=f_h)

    for row, (label, t_sec, (y1, y2, x1, x2), r_path) in enumerate(pairs):
        y_top = header_h + margin * (row + 1) + cell_h * row
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t_sec * fps))
        ret, frame = cap.read()
        if ret and os.path.exists(r_path):
            crop = frame[y1:y2, x1:x2]
            real_pil = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)).resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            cad_pil = Image.open(r_path).convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            sheet.paste(real_pil, (margin, y_top))
            sheet.paste(cad_pil, (margin * 2 + cell_w, y_top))
            draw.rectangle([margin, y_top, margin + cell_w, y_top + cell_h], outline=(185, 192, 205), width=2)
            draw.rectangle([margin * 2 + cell_w, y_top, margin * 2 + cell_w * 2, y_top + cell_h], outline=(185, 192, 205), width=2)
            draw.rounded_rectangle([margin + 12, y_top + cell_h - 38, margin + 270, y_top + cell_h - 10], radius=6, fill=(20, 24, 32))
            draw.text((margin + 22, y_top + cell_h - 34), f"Gerçek Video — {label}", fill=(242, 246, 252), font=f_l)
    cap.release()
    sheet.save(out_path, format="PNG")


def main():
    print("1/6 Generating 2048x2048 PCB silkscreen, battery & DS3225 25Kg texture atlas...")
    tex_path = os.path.join(OUT_DIR, "pcb_labels_atlas.png")
    tex_png = generate_pcb_labels_atlas(tex_path)
    tex_rgb = np.array(Image.open(io.BytesIO(tex_png)).convert("RGB"))

    print("2/6 Building parametric 3D CAD assembly...")
    components = build_all_components(pan_deg=0.0, tilt_deg=DEFAULT_TILT_DEG, explode=0.0, include_box_lid=True)
    components_open = build_all_components(pan_deg=0.0, tilt_deg=DEFAULT_TILT_DEG, explode=0.0, include_box_lid=False)
    components_exploded = build_all_components(pan_deg=0.0, tilt_deg=20.0, explode=0.92, include_box_lid=True)
    merged_all = merge_meshes(list(components.values()))

    print("3/6 Rendering studio 3D preview views & 3MF thumbnail...")
    render_studio_view(
        components, os.path.join(RENDERS_DIR, "01_izometrik_on.png"),
        cam_azim_deg=-38.0, cam_elev_deg=22.0, cam_dist=560.0, target=(0, -68, 66),
        size=(1200, 900), title_badge="Komple Sistem — İzometrik Ön Görünüm",
        tex_img_rgb=tex_rgb, draw_laser_beam=True, tilt_deg=DEFAULT_TILT_DEG
    )
    # Smaller 512x512 square thumbnail for 3MF package
    thumb_sq = render_studio_view(
        components, os.path.join(RENDERS_DIR, "_tmp_thumb.png"),
        cam_azim_deg=-36.0, cam_elev_deg=22.0, cam_dist=540.0, target=(0, -64, 68),
        size=(512, 512), title_badge=None, tex_img_rgb=tex_rgb, draw_laser_beam=False
    )
    if os.path.exists(os.path.join(RENDERS_DIR, "_tmp_thumb.png")):
        os.remove(os.path.join(RENDERS_DIR, "_tmp_thumb.png"))

    render_studio_view(
        components, os.path.join(RENDERS_DIR, "02_izometrik_arka.png"),
        cam_azim_deg=142.0, cam_elev_deg=26.0, cam_dist=560.0, target=(0, -78, 64),
        size=(1200, 900), title_badge="Arka İzometrik — Kontrol Kutusu & Taret",
        tex_img_rgb=tex_rgb, draw_laser_beam=False
    )
    render_studio_view(
        components, os.path.join(RENDERS_DIR, "03_yan_profil.png"),
        cam_azim_deg=88.0, cam_elev_deg=11.0, cam_dist=560.0, target=(0, -82, 68),
        size=(1200, 900), title_badge="Yan Profil — Taret & Arka Kontrol Kutusu",
        tex_img_rgb=tex_rgb, draw_laser_beam=True, tilt_deg=DEFAULT_TILT_DEG
    )
    render_studio_view(
        components, os.path.join(RENDERS_DIR, "04_on_gorunum.png"),
        cam_azim_deg=-4.0, cam_elev_deg=12.0, cam_dist=420.0, target=(0, 8, 84),
        size=(1200, 900), title_badge="Ön Görünüm (USB Kamera & Lazer Hizası)",
        tex_img_rgb=tex_rgb, draw_laser_beam=False
    )
    render_studio_view(
        components_exploded, os.path.join(RENDERS_DIR, "05_patlatilmis_gorunum.png"),
        cam_azim_deg=-40.0, cam_elev_deg=22.0, cam_dist=760.0, target=(0, -68, 92),
        size=(1200, 900), title_badge="Patlatılmış Komple Montaj (Exploded View)",
        tex_img_rgb=tex_rgb, draw_laser_beam=False
    )
    render_studio_view(
        components_open, os.path.join(RENDERS_DIR, "07_kontrol_kutusu_ici.png"),
        cam_azim_deg=168.0, cam_elev_deg=56.0, cam_dist=340.0, target=(0, -198, 22),
        size=(1200, 900), title_badge="Arka Kontrol Kutusu — İç Elektronik Yerleşim",
        tex_img_rgb=tex_rgb, draw_laser_beam=False
    )

    # Build a crisp Side-by-Side Real Video vs 3D CAD Model presentation sheet!
    build_comparison_sheet(os.path.join(RENDERS_DIR, "06_video_karsilastirma.png"))

    print("4/6 Exporting .3mf, .glb, .obj/.mtl, and .stl files...")
    path_3mf = os.path.join(OUT_DIR, "PanTilt_Lazer_Taret_Komple.3mf")
    path_glb = os.path.join(OUT_DIR, "PanTilt_Lazer_Taret_Sunum.glb")
    path_obj = os.path.join(OUT_DIR, "PanTilt_Lazer_Taret_Komple.obj")
    path_mtl = os.path.join(OUT_DIR, "PanTilt_Lazer_Taret_Komple.mtl")
    path_stl = os.path.join(OUT_DIR, "PanTilt_Lazer_Taret_Komple.stl")

    export_3mf(components, path_3mf, thumbnail_png=thumb_sq)
    export_glb_animated(path_glb, tex_png)
    export_obj_mtl(components, path_obj, path_mtl, "pcb_labels_atlas.png")
    export_stl_binary(merged_all, path_stl)
    export_individual_printable_stls()

    print("5/6 Exporting compact kinematic scene JSON for interactive WebGL studio...")
    export_webgl_scene_json(os.path.join(OUT_DIR, "webgl_scene_data.json"))

    print("6/6 Validating all exported 3D meshes & archives...")
    validate_and_report(components, path_3mf, path_glb)
    print("\nALL DONE!")


if __name__ == "__main__":
    main()
