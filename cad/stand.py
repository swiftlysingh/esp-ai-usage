"""One-piece desk stand for the Waveshare ESP32-S3-Touch-LCD-1.46 (cover-glass version).

Prints in one go, standing on its two legs, with no supports and no screws.

  - The board drops into the round holder from the front. The glass rests on the
    rim and stands 1 mm proud of it, fully exposed.
  - The USB-C plug goes into a slot under the holder from behind and pushes up
    into the port. The slot's front wall stops the plug, and the plug stops the
    board, so the board can't come out the front while it's plugged in.
  - The slot is open at the back, so the cable leaves behind the stem and runs
    back along the desk between the legs.

Printing upright puts the round pocket on its side, so the top of the pocket gets
a hidden 45-degree roof with a short bridge on top. It sits behind the glass: the
board is about 20 mm in radius there and the glass 22.4 mm, so a ledge for the
glass is left all the way round. The stem flares into the holder at about 55 degrees.

Frames: the board frame from case.py (+Z out of the display, +Y up, USB at -Y).
The output is in the desk frame, which is also the print orientation: Z up, legs
on the bed, viewer at -Y.

Usage:
    cad/.venv/bin/python cad/stand.py        # writes cad/out/stand.stl and checks it
"""

from __future__ import annotations

import math
import sys

import numpy as np
import shapely
import trimesh
from manifold3d import Manifold
from shapely.ops import unary_union

import case
from case import (BACK_Z, BOARD_SLICES, BUTTON_HOLE, BUTTONS, CAVITY_BOTTOM, GLASS_BOTTOM,
                  GLASS_CLEAR, GLASS_R, OUT, OUTER_R, RIM_Z, SLICE_STEP, TOP_CHAMFER, USB_FACE_Y,
                  USB_Z, box, cyl, polys_of, pocket_bands, slab, to_trimesh)

# --- parameters (mm, degrees) -------------------------------------------------
TILT_DEG = 20.0                 # screen leans back this much on the desk

PLUG_W, PLUG_H = 13.0, 7.5      # slot for the plug body; most are about 12 x 6.5
PLUG_LEN = 27.0                 # longest rigid plug body (overmold + hard strain relief)
PLUG_TRAVEL = 6.6 + 1.0         # USB-C insertion depth plus margin: the plug slides up this far
SIDE_WALL, FRONT_WALL = 2.0, 2.2
STEM_W = PLUG_W + 2 * SIDE_WALL
STEM_Z0 = USB_Z - PLUG_H / 2 - 0.7          # back edge of the side walls
STEM_Z1 = USB_Z + PLUG_H / 2 + FRONT_WALL   # front face of the stem
SLOT_END_Y = USB_FACE_Y - PLUG_LEN - PLUG_TRAVEL
FOOT_Y = SLOT_END_Y - 6.0       # board-frame Y where the stem's front face meets the desk
FLARE_Y = -OUTER_R - 7.0        # the holder blends into the stem down to here (55 deg flare)
STEM_ROUND = 1.5                # radius on the stem's long edges

ROOF_GAP = 0.5                  # flat top of the hidden roof, above the board (room for sag)
MIN_LEDGE = 0.6                 # the glass must keep at least this much ledge under it

LEG_SPLAY = 30.0                # each leg, out from straight back
LEG_LEN = 50.0
LEG_W = 5.5
LEG_H0, LEG_H1 = 7.0, 4.0       # leg height at the stem and at the tip

# Stability estimate only.
BOARD_GRAMS = 25.0
PRINT_DENSITY = 0.75            # g/cm3: PLA at roughly 60% solid (walls + infill)
TYPICAL_PLUG = (12.2, 6.5)      # used for the plug clearance check


# --- pocket with a print-friendly roof -------------------------------------------
def roofed(g):
    """Outline plus a 45-degree roof capped just above it, so the top of the cavity
    prints upright without support. Only the part above the tangent points is added."""
    pts = np.array([c for p in polys_of(g) for c in p.exterior.coords])
    right, left = pts[:, 1] + pts[:, 0], pts[:, 1] - pts[:, 0]
    cr, cl = right.max(), left.max()
    y_tangent = min(pts[right.argmax(), 1], pts[left.argmax(), 1])
    apex = ((cr - cl) / 2, (cr + cl) / 2)
    hull = shapely.MultiPoint([tuple(p) for p in pts] + [apex]).convex_hull
    keep = shapely.box(-100, y_tangent, 100, pts[:, 1].max() + ROOF_GAP)
    return unary_union([g, hull.intersection(keep)])


def stand_pocket(board: trimesh.Trimesh) -> Manifold:
    glass_limit = GLASS_R + GLASS_CLEAR - MIN_LEDGE
    out = Manifold()
    worst = 0.0
    for z0, z1, g in pocket_bands(board):
        if z0 < GLASS_BOTTOM - SLICE_STEP:  # behind the glass: add the roof
            g = roofed(g)
            upper = g.intersection(shapely.box(-100, 0, 100, 100))
            r = max(math.hypot(x, y) for p in polys_of(upper) for x, y in p.exterior.coords)
            worst = max(worst, r)
        out += slab(g, z0, z1)
    ledge = GLASS_R + GLASS_CLEAR - worst
    print(f"roof: widest point {worst:.2f} mm from center, glass ledge left {ledge:.2f} mm")
    if worst > glass_limit:
        raise SystemExit(f"roof leaves only {ledge:.2f} mm of ledge under the glass (want {MIN_LEDGE})")
    return out


# --- body in the board frame ------------------------------------------------------
def stem_piece(y0: float, y1: float) -> Manifold:
    """Stem between two heights: a rounded rectangle in X-Z, extruded along Y."""
    r = STEM_ROUND
    sec = shapely.box(-STEM_W / 2 + r, STEM_Z0 + r, STEM_W / 2 - r, STEM_Z1 - r).buffer(r, quad_segs=8)
    # slab() extrudes along Z; build it there, then turn Z into -Y.
    return slab(sec, -y1, -y0).rotate((90, 0, 0))


def body_board_frame(board: trimesh.Trimesh) -> Manifold:
    puck = (cyl(OUTER_R, BACK_Z, RIM_Z - TOP_CHAMFER)
            + cyl(OUTER_R, RIM_Z - TOP_CHAMFER, RIM_Z, r_top=OUTER_R - TOP_CHAMFER))
    neck = stem_piece(FLARE_Y - 0.1, FLARE_Y)
    body = Manifold.batch_hull([puck, neck])
    body += stem_piece(FOOT_Y - 25, FLARE_Y)

    cut = stand_pocket(board)
    # plug slot: from just inside the port all the way down and out the bottom
    cut += box(-PLUG_W / 2, PLUG_W / 2, FOOT_Y - 40, USB_FACE_Y + 1.2,
               USB_Z - PLUG_H / 2, USB_Z + PLUG_H / 2)
    # open back, so the plug goes in from behind and the cable leaves behind the stem
    back = USB_Z - PLUG_H / 2 + 0.01
    cut += box(-PLUG_W / 2, PLUG_W / 2, FOOT_Y - 40, USB_FACE_Y, BACK_Z - 5, back)
    # pointed top on that opening instead of a flat bridge
    gable = shapely.Polygon([(-PLUG_W / 2, USB_FACE_Y - 0.01), (PLUG_W / 2, USB_FACE_Y - 0.01),
                             (0, USB_FACE_Y + PLUG_W / 2)])
    cut += slab(gable, BACK_Z - 5, back)
    for x, y in BUTTONS:  # pinholes to press PWR / BOOT from the back
        cut += cyl(BUTTON_HOLE / 2, BACK_Z - 1, CAVITY_BOTTOM + 0.5, x, y, seg=32)
    return body - cut


# --- desk frame ---------------------------------------------------------------------
def to_desk_params() -> tuple[float, float, float]:
    """Rotation about X and translation: the stem's front face at FOOT_Y lands on the
    desk at the origin."""
    deg = 90.0 - TILT_DEG
    a = math.radians(deg)
    y, z = FOOT_Y, STEM_Z1
    ty, tz = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    return deg, -ty, -tz


def to_desk(m: Manifold) -> Manifold:
    deg, dy, dz = to_desk_params()
    return m.rotate((deg, 0, 0)).translate((0, dy, dz))


def legs(foot: tuple[float, float, float, float]) -> Manifold:
    """Two straight legs from the sides of the stem's foot, back and outward.
    Each is a rounded bar that tapers from LEG_H0 to LEG_H1 tall."""
    _, y0, _, y1 = foot
    out = Manifold()
    a = math.radians(LEG_SPLAY)
    r = LEG_W / 2
    for s in (-1, 1):
        cx = s * (PLUG_W / 2 + 0.1 + r)     # inner edge stays clear of the plug slot
        cy = y0 + r                         # from the front of the foot: wider stance
        start = cyl(r, 0, LEG_H0, cx, cy, seg=48)
        tip = cyl(r, 0, LEG_H1, cx + s * LEG_LEN * math.sin(a), cy + LEG_LEN * math.cos(a), seg=48)
        out += Manifold.batch_hull([start, tip])
    return out


def board_volume() -> Manifold:
    vol = Manifold()
    for z, sec in BOARD_SLICES:  # each slice fills exactly its own band
        if not sec.is_empty:
            vol += slab(sec, z - SLICE_STEP / 2, z + SLICE_STEP / 2)
    return vol


def plug(dy: float = 0.0) -> Manifold:
    """A typical plug body, fully inserted (dy=0) or pulled down by dy."""
    w, h = TYPICAL_PLUG
    return box(-w / 2, w / 2, USB_FACE_Y - PLUG_LEN - dy, USB_FACE_Y - dy,
               USB_Z - h / 2, USB_Z + h / 2)


# --- checks -------------------------------------------------------------------------
def overhang_report(mesh: trimesh.Trimesh) -> tuple[float, float]:
    """Downward-facing area steeper than 47 degrees from vertical, split into flat
    ceilings (bridges) and sloped overhangs. Faces on the bed don't count."""
    nz = mesh.face_normals[:, 2]
    zc = mesh.triangles_center[:, 2]
    off_bed = zc > 0.2
    bridges = mesh.area_faces[off_bed & (nz < -0.98)].sum()
    sloped = mesh.area_faces[off_bed & (nz < -0.73) & (nz >= -0.98)].sum()
    return bridges, sloped


def stability(stand: trimesh.Trimesh, board: trimesh.Trimesh) -> dict[str, float]:
    """Tilt (degrees) the desk would need before it tips, in each direction."""
    m_stand = stand.volume / 1000 * PRINT_DENSITY
    com = (stand.center_mass * m_stand + board.center_mass * BOARD_GRAMS) / (m_stand + BOARD_GRAMS)
    v = stand.vertices
    contact = shapely.MultiPoint(v[v[:, 2] < 0.05][:, :2]).convex_hull
    p = np.array(com[:2])
    if not contact.contains(shapely.Point(*p)):
        raise SystemExit("center of mass is outside the feet: it would fall over")
    tips = {"forward": 90.0, "backward": 90.0, "sideways": 90.0}
    ring = np.asarray(shapely.geometry.polygon.orient(contact, 1.0).exterior.coords)
    for a, b in zip(ring[:-1], ring[1:]):
        d = b - a
        n = np.array([d[1], -d[0]]) / np.hypot(*d)   # outward for a CCW ring
        dist = float(np.dot(a - p, n))
        side = "forward" if n[1] < -0.7 else "backward" if n[1] > 0.7 else "sideways"
        tips[side] = min(tips[side], math.degrees(math.atan2(dist, com[2])))
    print(f"weight: stand ~{m_stand:.0f} g + board ~{BOARD_GRAMS:.0f} g; center of mass "
          f"{com[2]:.0f} mm up, {com[1]:.0f} mm behind the front of the stem")
    print("tips over at a desk tilt of: " + ", ".join(f"{k} {v:.0f} deg" for k, v in tips.items()))
    return tips


def main() -> int:
    OUT.mkdir(exist_ok=True)
    board_mesh = trimesh.load(case.BOARD_STL, force="mesh")
    body = to_desk(body_board_frame(board_mesh))
    body = body ^ box(-200, 200, -200, 200, 0, 300)  # flat bottom on the desk

    foot_slice = (body ^ box(-200, 200, -200, 200, 0, 0.5)).bounding_box()
    stand = body + legs((foot_slice[0], foot_slice[1], foot_slice[3], foot_slice[4]))

    board_vol = to_desk(board_volume())
    mesh = to_trimesh(stand)
    mesh.export(OUT / "stand.stl")
    to_trimesh(to_desk(plug())).export(OUT / "stand-plug.stl")
    bd = board_mesh.copy()
    deg, dy, dz = to_desk_params()
    bd.apply_transform(trimesh.transformations.rotation_matrix(math.radians(deg), (1, 0, 0)))
    bd.apply_translation((0, dy, dz))
    bd.export(OUT / "stand-board.stl")

    sb = stand.bounding_box()
    screen_top = to_trimesh(board_vol).bounds[1][2]
    print(f"stand: {sb[3]-sb[0]:.1f} wide x {sb[4]-sb[1]:.1f} deep x {sb[5]-sb[2]:.1f} tall, "
          f"{stand.volume()/1000:.1f} cm3; screen top {screen_top:.1f} mm above the desk")
    print(f"stem: {STEM_W:.1f} mm wide; plug slot {PLUG_W} x {PLUG_H} mm, "
          f"{USB_FACE_Y - SLOT_END_Y:.1f} mm long (plug up to {PLUG_LEN:.0f} mm + push-in travel)")

    clash = (stand ^ board_vol).volume()
    plug_in = (stand ^ to_desk(plug())).volume()
    plug_out = (stand ^ to_desk(plug(PLUG_TRAVEL - 1.0))).volume()
    print(f"stand/board clash: {clash:.3f} mm3 (want 0)")
    print(f"stand/plug clash: plugged in {plug_in:.3f}, while pushing in {plug_out:.3f} mm3 (want 0)")

    bridges, sloped = overhang_report(mesh)
    print(f"downward faces steeper than 47 deg: {bridges + sloped:.0f} mm2 "
          "(expected: ~190 mm2 hidden roof top, ~20 mm2 glass lip, pinhole edges)")
    stability(mesh, to_trimesh(board_vol))
    return 0 if clash < 0.01 and plug_in < 0.01 and plug_out < 0.01 else 1


if __name__ == "__main__":
    sys.exit(main())
