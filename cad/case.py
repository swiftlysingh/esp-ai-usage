"""Desk stand for the Waveshare ESP32-S3-Touch-LCD-1.46 (cover-glass version).

Two printed parts:
  holder  A puck that holds the board. The cover glass rests on the rim and sits
          proud of it, fully exposed. Prints face-up with no supports.
          A neck below the puck holds a straight USB-C plug in a tunnel.
  base    A flat foot with a tilted socket for the neck. Prints flat.

The pocket comes straight from Waveshare's STEP model (cad/ref/board-glass.stl):
the board is sliced every 0.1 mm and the pocket outline at each height is the
union of every board section at or below it, plus clearance. So the board drops
in from the front, and the pocket never overhangs when printed face-up.

Board frame (same as the STL): +Z out of the display, glass top at Z=0,
+Y up, USB port at -Y, glass centered on the Z axis. Units: mm.

Usage:
    cad/.venv/bin/python cad/case.py            # writes cad/out/*.stl
Assembly: seat the board, add the M2 screws if used, push the USB-C plug up
through the base and neck into the port, then press the neck into the base.
"""

from __future__ import annotations

import math
import pathlib
import sys

import numpy as np
import shapely
import trimesh
from manifold3d import CrossSection, Manifold
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import polygonize, unary_union

ROOT = pathlib.Path(__file__).resolve().parent
BOARD_STL = ROOT / "ref" / "board-glass.stl"
OUT = ROOT / "out"

# --- Board facts (cad/ref/DIMENSIONS.md) ---------------------------------------
GLASS_R = 44.77 / 2          # cover glass radius
GLASS_BOTTOM = -1.60         # glass underside, the face that rests on the rim
BOARD_BOTTOM = -12.95        # lowest point: 2x10 header on the back
PCB_BACK = -7.40             # back face of the PCB
USB_Z = (-7.48 + -10.64) / 2  # middle of the USB-C shell
USB_FACE_Y = -23.00          # outer face of the USB-C receptacle
STANDOFFS = [(12.00, -14.95), (-11.54, -15.45), (0.00, 17.75)]  # M2, feet at Z=-10.91
STANDOFF_FOOT = -10.91
BUTTONS = [(14.33, 9.91), (14.74, -10.20)]  # PWR, BOOT on the PCB back

# --- Design parameters ---------------------------------------------------------
CLEAR = 0.30            # side clearance around the board
GLASS_CLEAR = 0.20      # side clearance around the glass (keeps it centered)
BACK_CLEAR = 0.40       # gap behind the lowest part
GLASS_PROUD = 1.00      # glass top stands this far above the rim (its edge is
                        # a straight cylinder only in the bottom 0.4 mm)
OUTER_R = 26.0          # puck outer radius (52 mm across)
BACK_WALL = 2.0
TOP_CHAMFER = 0.8
SLICE_STEP = 0.10

PLUG_W, PLUG_H = 13.0, 7.5   # USB-C plug overmold cross-section (+ slack)
NECK_WALL = 2.4
NECK_END_Y = -50.0           # neck tip (board frame); fits a ~27 mm rigid plug body
TILT_DEG = 15.0              # screen leans back this much

SCREWS = True                # M2 screws from the back into the board's standoffs
SCREW_HOLE = 2.3
SCREW_HEAD_D, SCREW_HEAD_DEPTH = 4.2, 1.6
BOSS_D = 5.0
BUTTON_HOLE = 3.0

BASE_W, BASE_FRONT, BASE_BACK = 62.0, -30.0, 40.0   # desk frame footprint
BASE_H, BASE_TOP, BASE_WALL, BASE_RADIUS = 16.0, 3.2, 2.4, 9.0
TIP_Z = 8.0              # height of the neck tip above the desk
SOCKET_CLEAR = 0.20
SLEEVE_WALL, LEDGE = 2.2, 2.0   # sleeve around the neck inside the base; stop under the tip
CABLE_NOTCH_W, CABLE_NOTCH_H = 9.0, 7.0

RIM_Z = -GLASS_PROUD  # rim top (Z)
CAVITY_BOTTOM = BOARD_BOTTOM - BACK_CLEAR
BACK_Z = CAVITY_BOTTOM - BACK_WALL


# --- helpers ---------------------------------------------------------------------
def to_manifold(mesh: trimesh.Trimesh) -> Manifold:
    from manifold3d import Mesh

    return Manifold(Mesh(vert_properties=np.asarray(mesh.vertices, np.float32),
                         tri_verts=np.asarray(mesh.faces, np.uint32)))


def to_trimesh(m: Manifold) -> trimesh.Trimesh:
    mesh = m.to_mesh()
    return trimesh.Trimesh(vertices=np.asarray(mesh.vert_properties)[:, :3],
                           faces=np.asarray(mesh.tri_verts), process=True)


def polys_of(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    return [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]


def cross_section(geom) -> CrossSection:
    loops = []
    for p in polys_of(geom):
        p = shapely.geometry.polygon.orient(p, sign=1.0)  # outer CCW, holes CW
        loops.append([tuple(c) for c in np.asarray(p.exterior.coords)[:-1]])
        for hole in p.interiors:
            loops.append([tuple(c) for c in np.asarray(hole.coords)[:-1]])
    return CrossSection(loops)


def slab(geom, z0: float, z1: float) -> Manifold:
    return cross_section(geom).extrude(z1 - z0).translate((0, 0, z0))


def board_section(mesh: trimesh.Trimesh, z: float):
    """Filled outline of everything the plane Z=z cuts through."""
    segs = trimesh.intersections.mesh_plane(mesh, plane_normal=(0, 0, 1), plane_origin=(0, 0, z))
    if len(segs) == 0:
        return Polygon()
    # Snap to a 1 µm grid: neighbouring triangles give endpoints that differ by float
    # noise, and unsnapped loops don't close (big parts would vanish from the outline).
    lines = shapely.MultiLineString([np.round(s[:, :2] * 1000) / 1000 for s in segs])
    faces = list(polygonize(unary_union(lines)))
    filled = [Polygon(f.exterior) for f in faces if f.area > 1e-4]
    return unary_union(filled) if filled else Polygon()


def box(x0, x1, y0, y1, z0, z1) -> Manifold:
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def cyl(r, z0, z1, x=0.0, y=0.0, r_top=None, seg=96) -> Manifold:
    return Manifold.cylinder(z1 - z0, r, r if r_top is None else r_top, seg).translate((x, y, z0))


# --- pocket ----------------------------------------------------------------------
BOARD_SLICES: list[tuple[float, object]] = []  # raw sections, for the interference check


def pocket_bands(board: trimesh.Trimesh) -> list[tuple[float, float, object]]:
    """Drop-in pocket as (z0, z1, outline) layers: at each height, every board
    section at or below it, plus clearance."""
    zs = np.arange(BOARD_BOTTOM + 0.013, RIM_Z + SLICE_STEP, SLICE_STEP)
    glass_disc = shapely.Point(0, 0).buffer(GLASS_R + GLASS_CLEAR, quad_segs=64)
    secs = []
    for z in zs:
        s = board_section(board, z)
        BOARD_SLICES.append((z, s))
        if z >= GLASS_BOTTOM:
            # The glass gets its own tighter clearance; drop its slice and add the disc.
            s = unary_union([p for p in polys_of(s) if p.area < 0.9 * math.pi * GLASS_R**2])
        secs.append((z, s))
    cumulative, cum = Polygon(), []
    for z, s in secs:
        cumulative = unary_union([cumulative, s])
        cum.append(cumulative)
    # Behind the PCB, leave one open space the size of everything at PCB level instead
    # of hugging each part: real boards have solder, wires and a stuck-on speaker.
    pcb = next(i for i, (z, _) in enumerate(secs) if z >= PCB_BACK + 0.05)
    # Sanity: the display module and the PCB must slice to full ~20 mm-radius outlines.
    for label, zc in (("display module", -2.0), ("PCB", -6.8)):
        area = min(secs, key=lambda t: abs(t[0] - zc))[1].area
        if area < 1100:
            raise SystemExit(f"board slice for the {label} at Z={zc} is only {area:.0f} mm2; slicing failed")
    for i in range(pcb):
        cum[i] = cum[pcb]
    bands: list[tuple[float, float, object]] = []
    for (z, _), c in zip(secs, cum):
        outline = c.buffer(CLEAR, quad_segs=8)
        if z >= GLASS_BOTTOM:
            outline = unary_union([outline, glass_disc])
        outline = unary_union([Polygon(p.exterior) for p in polys_of(outline)]).simplify(0.02)
        z0, z1 = z - SLICE_STEP / 2, z + SLICE_STEP / 2
        if bands and bands[-1][2].symmetric_difference(outline).area < 1.0:
            # nearly the same: merge, keeping the union so clearance never shrinks
            bands[-1] = (bands[-1][0], z1, unary_union([bands[-1][2], outline]).simplify(0.02))
        else:
            bands.append((z0, z1, outline))
    # extend the bottom band down to the cavity floor and the top band above the rim
    bands[0] = (CAVITY_BOTTOM, bands[0][1], bands[0][2])
    bands[-1] = (bands[-1][0], RIM_Z + 5.0, bands[-1][2])
    print(f"pocket: {len(bands)} bands from Z={CAVITY_BOTTOM:.2f} to rim Z={RIM_Z:.2f}")
    return bands


def pocket(board: trimesh.Trimesh) -> Manifold:
    out = Manifold()
    for z0, z1, g in pocket_bands(board):
        out += slab(g, z0, z1)
    return out


# --- holder ----------------------------------------------------------------------
def holder(board: trimesh.Trimesh) -> Manifold:
    # puck with a small chamfer on the top edge
    body = cyl(OUTER_R, BACK_Z, RIM_Z - TOP_CHAMFER) + cyl(OUTER_R, RIM_Z - TOP_CHAMFER, RIM_Z,
                                                        r_top=OUTER_R - TOP_CHAMFER)
    # neck: from inside the puck down to the tip, flush with the back so it prints flat
    body += box(-NECK_X, NECK_X, NECK_END_Y, -OUTER_R + 6.0, BACK_Z, NECK_Z1)

    if SCREWS:
        for x, y in STANDOFFS:
            body += cyl(BOSS_D / 2, CAVITY_BOTTOM - 0.5, STANDOFF_FOOT - 0.1, x, y, seg=48)

    cut = pocket(board)
    # USB tunnel: straight from the port to the neck tip
    cut += box(-PLUG_W / 2, PLUG_W / 2, NECK_END_Y - 1, USB_FACE_Y + 0.5,
               USB_Z - PLUG_H / 2, USB_Z + PLUG_H / 2)
    if SCREWS:
        for x, y in STANDOFFS:
            cut += cyl(SCREW_HOLE / 2, BACK_Z - 1, STANDOFF_FOOT, x, y, seg=32)
            cut += cyl(SCREW_HEAD_D / 2, BACK_Z - 1, BACK_Z + SCREW_HEAD_DEPTH, x, y, seg=32)
    for x, y in BUTTONS:  # poke a pin through to press PWR / BOOT
        cut += cyl(BUTTON_HOLE / 2, BACK_Z - 1, CAVITY_BOTTOM + 0.5, x, y, seg=32)
    return body - cut


# --- stand ---------------------------------------------------------------------
NECK_X = PLUG_W / 2 + NECK_WALL
NECK_Z1 = USB_Z + PLUG_H / 2 + NECK_WALL


def board_to_desk() -> tuple[float, float, float]:
    """Rotation (degrees about X) and translation taking the board frame to the desk
    frame: Z up, viewer at -Y, screen leaning back, neck tip TIP_Z above the desk."""
    a = math.radians(90.0 - TILT_DEG)
    y, z = NECK_END_Y, (BACK_Z + NECK_Z1) / 2
    ty, tz = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    return 90.0 - TILT_DEG, -ty, TIP_Z - tz


def desk_transform(m: Manifold) -> Manifold:
    deg, dy, dz = board_to_desk()
    return m.rotate((deg, 0, 0)).translate((0, dy, dz))


def base() -> Manifold:
    r = BASE_RADIUS
    fp = shapely.box(-BASE_W / 2, BASE_FRONT, BASE_W / 2, BASE_BACK).buffer(-r).buffer(r, quad_segs=16)
    shell = slab(fp, 0, BASE_H - 1.0) + slab(fp.buffer(-1.0, quad_segs=16), BASE_H - 1.0, BASE_H)
    shell -= slab(fp.buffer(-BASE_WALL, quad_segs=16), -1, BASE_H - BASE_TOP)  # hollow, open below

    c, w = SOCKET_CLEAR, SLEEVE_WALL
    # sleeve: a tube around the neck from the top plate down to just past the tip
    sleeve = desk_transform(box(-NECK_X - c - w, NECK_X + c + w, NECK_END_Y - LEDGE, NECK_END_Y + 40,
                                BACK_Z - c - w, NECK_Z1 + c + w))
    sleeve = sleeve ^ slab(fp, 0.0, BASE_H - 0.5)
    socket = desk_transform(box(-NECK_X - c, NECK_X + c, NECK_END_Y, NECK_END_Y + 60,
                                BACK_Z - c, NECK_Z1 + c))
    # the tip rests on the ledge; the plug and cable pass through it
    through = desk_transform(box(-PLUG_W / 2, PLUG_W / 2, NECK_END_Y - 30, NECK_END_Y + 1,
                                 USB_Z - PLUG_H / 2, USB_Z + PLUG_H / 2))
    notch = box(-CABLE_NOTCH_W / 2, CABLE_NOTCH_W / 2, BASE_BACK - BASE_WALL - 2, BASE_BACK + 1,
                -1, CABLE_NOTCH_H)
    return shell + sleeve - socket - through - notch


def main() -> int:
    OUT.mkdir(exist_ok=True)
    import time
    t0 = time.time()
    board_mesh = trimesh.load(BOARD_STL, force="mesh")
    h = holder(board_mesh)
    print(f"holder built in {time.time()-t0:.1f}s")
    h_desk = desk_transform(h)
    b = base()

    outputs = {
        "holder.stl": h,                       # print face-up (as-is: back on the bed)
        "base.stl": b.rotate((180, 0, 0)).translate((0, 0, BASE_H)),  # print as-is (upside down)
        "base-desk.stl": b,                    # for previews
        "holder-desk.stl": h_desk,             # for previews
    }
    for name, m in outputs.items():
        to_trimesh(m).export(OUT / name)
    # board placed in the desk frame, for previews
    bd = board_mesh.copy()
    deg, dy, dz = board_to_desk()
    bd.apply_transform(trimesh.transformations.rotation_matrix(math.radians(deg), (1, 0, 0)))
    bd.apply_translation((0, dy, dz))
    bd.export(OUT / "board-desk.stl")

    # --- checks -----------------------------------------------------------------
    board_vol = Manifold()
    for z, sec in BOARD_SLICES:  # each slice fills exactly its own band
        if not sec.is_empty:
            board_vol += slab(sec, z - SLICE_STEP / 2, z + SLICE_STEP / 2)
    clash = (h ^ board_vol).volume()
    hb, bb = h.bounding_box(), b.bounding_box()
    hd = h_desk.bounding_box()
    print(f"holder: {hb[3]-hb[0]:.1f} x {hb[4]-hb[1]:.1f} x {hb[5]-hb[2]:.1f} mm, volume {h.volume()/1000:.1f} cm3")
    print(f"base:   {bb[3]-bb[0]:.1f} x {bb[4]-bb[1]:.1f} x {bb[5]-bb[2]:.1f} mm, volume {b.volume()/1000:.1f} cm3")
    print(f"screen top above desk: {hd[5]:.1f} mm; rim Z {RIM_Z:.2f}, glass proud {GLASS_PROUD} mm")
    print(f"holder/board clash volume: {clash:.3f} mm3 (want 0)")
    overlap = (h_desk ^ b).volume()
    print(f"holder/base overlap volume: {overlap:.3f} mm3 (want 0)")
    return 0 if clash < 0.01 and overlap < 0.01 else 1


if __name__ == "__main__":
    sys.exit(main())
