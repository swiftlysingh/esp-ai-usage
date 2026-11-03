"""One-piece desk stand for the Waveshare ESP32-S3-Touch-LCD-1.46 (cover-glass version).

Prints in one go, standing on its feet, with no supports and no screws.

  - Seen head-on you only see the glass: the holder is a ring just inside the glass
    edge, and the glass rests on its front face. The one exception is the bottom,
    where the board itself (USB port and the display's flex tab) sticks out up to
    1.8 mm past the glass. A small chin covers that and runs into the stem.
  - The board drops into the holder from the front.
  - The USB-C plug goes into a slot under the holder from behind and pushes up
    into the port. The slot's front wall stops the plug, and the plug stops the
    board, so the board can't come out the front while it's plugged in.
  - The slot is open at the back, so the cable leaves behind the stem and runs
    back along the desk between the legs.

Printing upright puts the round pocket on its side. Rather than roof it over, the
ring is left open across the top (hidden behind the glass). Below, the ring and chin
flare into the stem at 45 degrees.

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
from shapely.affinity import translate
from shapely.ops import unary_union

import case
from case import (BACK_Z, BOARD_SLICES, BUTTON_HOLE, BUTTONS, CAVITY_BOTTOM, GLASS_BOTTOM,
                  GLASS_R, OUT, SLICE_STEP, USB_FACE_Y, USB_Z, box, cyl, polys_of, pocket_bands,
                  slab, to_trimesh)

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
STEM_ROUND = 1.5                # radius on the stem's long edges

R_OUT = GLASS_R - 0.3           # holder radius: 0.3 mm inside the glass edge, so it's hidden
Z_FRONT = GLASS_BOTTOM - 0.05   # front face of the holder; the glass rests on it
CHIN_WALL = 1.2                 # wall around the parts of the board that stick out past the glass
OPEN_TOP = 45.0                 # the ring is open this many degrees either side of 12 o'clock
FLARE_DEG = 45.0                # slope of everything that hangs under the holder (the limit
                                # at a 20 deg tilt is about 41 deg)
BLEND = 6.0                     # the holder's depth narrows to the stem's over this length
MIN_LEDGE = 1.0                 # the glass must keep at least this much ledge under it

LEG_ATTACH = 24.0              # centre of the joint above the desk
LEG_BACK, LEG_OUT = 54.0, 40.0  # pad centres: behind the stem origin, and either side
LEG_W = 7.0                    # horizontal width across each strut
LEG_V_DEG = 50.0               # lower diamond faces, across the strut
FOOT_D, FOOT_H = 9.0, 2.5
FRONT_TOE = 9.0                # short bed-supported toes preserve forward stability
FOOT_CHAMFER = 0.8             # top edge slopes inward, never overhangs

# Stability estimate only.
BOARD_GRAMS = 25.0
PRINT_DENSITY = 0.75            # g/cm3: PLA at roughly 60% solid (walls + infill)
TYPICAL_PLUG = (12.2, 6.5)      # used for the plug clearance check


# --- holder outline (board plane) --------------------------------------------------
def column(y0: float, y1: float):
    """The stem's footprint in the board plane."""
    return shapely.box(-STEM_W / 2, y0, STEM_W / 2, y1)


def supported(s, slope_deg: float = FLARE_DEG, depth: float = 20.0, step: float = 0.2):
    """Smallest superset of a 2D shape whose underside prints without support (up is
    +Y): a point stays only if the row under it, `step` lower, reaches at least
    step / tan(slope) past it on both sides. Assumes each row of the shape is one piece."""
    drop = math.tan(math.radians(slope_deg))
    parts = [s]
    for t in np.arange(step, depth + step / 2, step):
        row = s.intersection(translate(s, t)).intersection(translate(s, -t))
        if row.is_empty:
            break
        parts.append(translate(row, 0, -t * drop))
    # fill the tiny steps between the shifted copies
    return unary_union(parts).buffer(0.3, quad_segs=8).buffer(-0.3, quad_segs=8)


def holder_outline(behind) -> tuple[object, float]:
    """Outline of the holder seen head-on, and the height where it narrows to the stem.
    A disc just inside the glass, a wall around the board where it sticks out past
    that, and the stem, filled in underneath so it all prints. `behind` is the pocket
    outline behind the glass."""
    shape = unary_union([shapely.Point(0, 0).buffer(R_OUT, quad_segs=64),
                         behind.buffer(CHIN_WALL, quad_segs=8),
                         column(-60, 0)])
    out = supported(shape)
    extra = [p for p in polys_of(out.difference(column(-100, 0).buffer(0.05))) if p.area > 0.01]
    y_low = min(p.bounds[1] for p in extra)
    return out.intersection(shapely.box(-100, y_low, 100, 100)), y_low


def open_top():
    """Wedge over 12 o'clock: the ring is left open here, so there's no ceiling to print."""
    a = math.radians(OPEN_TOP)
    return shapely.Polygon([(0, 0), (60 * math.sin(a), 60 * math.cos(a)),
                            (-60 * math.sin(a), 60 * math.cos(a))])


def report_outline(outline, behind) -> None:
    glass = shapely.Point(0, 0).buffer(GLASS_R, quad_segs=128)
    beside = outline.difference(glass).difference(column(-100, 0))
    pts = np.array([c for p in polys_of(outline) for c in p.exterior.coords])
    past = np.hypot(pts[:, 0], pts[:, 1]) - GLASS_R
    chin = outline.difference(glass.buffer(0.2))
    x0, _, x1, _ = chin.bounds
    print(f"head-on: outside the glass only the chin and stem, {x1 - x0:.1f} mm wide 0.2 mm below the glass, "
          f"up to {past.max():.1f} mm past its edge ({beside.area:.0f} mm2 beside the stem)")
    # ledge under the glass, away from the chin and the open top
    ring = shapely.Point(0, 0).buffer(R_OUT, quad_segs=64).difference(open_top())
    ring = ring.difference(shapely.box(-100, -100, 100, -12))
    inner = max(math.hypot(x, y) for p in polys_of(behind.intersection(ring))
                for x, y in p.exterior.coords)
    ledge = R_OUT - inner
    print(f"glass ledge: at least {ledge:.2f} mm wide (ring {R_OUT:.2f} mm radius)")
    if ledge < MIN_LEDGE:
        raise SystemExit(f"ledge under the glass is only {ledge:.2f} mm (want {MIN_LEDGE})")


# --- body in the board frame ------------------------------------------------------
def stem_piece(y0: float, y1: float) -> Manifold:
    """Stem between two heights: a rounded rectangle in X-Z, extruded along Y."""
    r = STEM_ROUND
    sec = shapely.box(-STEM_W / 2 + r, STEM_Z0 + r, STEM_W / 2 - r, STEM_Z1 - r).buffer(r, quad_segs=8)
    # slab() extrudes along Z; build it there, then turn Z into -Y.
    return slab(sec, -y1, -y0).rotate((90, 0, 0))


def body_board_frame(board: trimesh.Trimesh) -> Manifold:
    bands = pocket_bands(board)
    behind = unary_union([g for z0, _, g in bands if z0 < Z_FRONT])
    outline, y_low = holder_outline(behind)
    report_outline(outline, behind)

    body = slab(outline, BACK_Z, Z_FRONT)
    # below the holder the stem is thinner (front to back): taper over BLEND
    body += Manifold.batch_hull([slab(column(y_low, y_low + 0.1), BACK_Z, Z_FRONT),
                                 stem_piece(y_low - BLEND - 0.1, y_low - BLEND)])
    body += stem_piece(FOOT_Y - 25, y_low - BLEND)

    cut = Manifold()
    for z0, z1, g in bands:
        cut += slab(g, z0, z1)
    cut += slab(open_top(), CAVITY_BOTTOM, Z_FRONT + 1)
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
    """Diamond struts leave the stem halfway up, with air beneath them.

    Sweep a vertical diamond along each straight leg. Its pointed underside has
    50-degree lower faces across the leg, so even a shallow leg needs no support.
    The stem with its front toes and two rear pads form the desk contacts.
    """
    _, y0, _, _ = foot
    out = Manifold()
    half_h = LEG_W / 2 * math.tan(math.radians(LEG_V_DEG))
    for sign in (-1, 1):
        # Keep the inner root inside the side wall, outside the plug opening.
        root = np.array([sign * 10.3,
                         y0 + 2.75 + LEG_ATTACH * math.tan(math.radians(TILT_DEG)),
                         LEG_ATTACH])
        end = np.array([sign * LEG_OUT, LEG_BACK, half_h])
        delta = end - root
        across = np.array([-delta[1], delta[0], 0.0])
        across *= LEG_W / 2 / np.linalg.norm(across)
        offsets = [across, -across, np.array([0, 0, half_h]), np.array([0, 0, -half_h])]
        out += Manifold.hull_points([point + offset for point in (root, end) for offset in offsets])
        pad = cyl(FOOT_D / 2, 0, FOOT_H - FOOT_CHAMFER, end[0], end[1], seg=48)
        pad += Manifold.batch_hull([
            cyl(FOOT_D / 2, FOOT_H - FOOT_CHAMFER - 0.01, FOOT_H - FOOT_CHAMFER, end[0], end[1], seg=48),
            cyl(FOOT_D / 2 - FOOT_CHAMFER, FOOT_H - 0.01, FOOT_H, end[0], end[1], seg=48)])
        out += pad
        # Short front toes join the stem at desk level. No web fills the rear gap.
        out += Manifold.batch_hull([
            cyl(2.75, 0, 2.5, sign * 9.35, y0 + 2.75, seg=48),
            cyl(2.75, 0, 2.5, sign * 12.0, y0 + 2.75 - FRONT_TOE, seg=48)])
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
    """Rigid-body tipping estimates, without cable load, adhesion or inertia.
    Tilt numbers are conservative minima over edges grouped by outward normal."""
    m_stand = stand.volume / 1000 * PRINT_DENSITY
    com = (stand.center_mass * m_stand + board.center_mass * BOARD_GRAMS) / (m_stand + BOARD_GRAMS)
    v = stand.vertices
    contact = shapely.MultiPoint(v[v[:, 2] < 0.05][:, :2]).convex_hull
    p = np.array(com[:2])
    if not contact.contains(shapely.Point(*p)):
        raise SystemExit("center of mass is outside the feet: it would fall over")
    tips = {"forward": 90.0, "backward": 90.0, "sideways": 90.0}
    ring = np.asarray(shapely.geometry.polygon.orient(contact, 1.0).exterior.coords)
    edges = []
    for a, b in zip(ring[:-1], ring[1:]):
        d = b - a
        n = np.array([d[1], -d[0]]) / np.hypot(*d)   # outward for a CCW ring
        dist = float(np.dot(a - p, n))
        edges.append((a, n, dist))
        side = "forward" if n[1] < -0.7 else "backward" if n[1] > 0.7 else "sideways"
        tips[side] = min(tips[side], math.degrees(math.atan2(dist, com[2])))
    print(f"weight: stand ~{m_stand:.0f} g + board ~{BOARD_GRAMS:.0f} g; center of mass "
          f"{com[2]:.0f} mm up, {com[1]:.0f} mm behind the front of the stem")
    print("tips over at a desk tilt of: " + ", ".join(f"{k} {v:.0f} deg" for k, v in tips.items()))
    weight = (m_stand + BOARD_GRAMS) * 9.80665 / 1000
    deg, dy, dz = to_desk_params()
    rot = trimesh.transformations.rotation_matrix(math.radians(deg), (1, 0, 0))[:3, :3]
    # The glass front is Z=0 in the source model. Swipe at its rightmost edge.
    centre = rot @ np.array([0.0, 0.0, 0.0]) + [0, dy, dz]
    edge = centre + [GLASS_R, 0, 0]
    inward = rot @ np.array([0.0, 0.0, -1.0])
    loads = [("backward press", centre, inward),
             ("forward pull", centre, -inward),
             ("sideways swipe", edge, np.array([1.0, 0.0, 0.0]))]
    for name, point, direction in loads:
        # About each desk edge: F * (height * outward force - offset * vertical force).
        limits = []
        for a, n, dist in edges:
            lever = point[2] * np.dot(direction[:2], n) - np.dot(point[:2] - a, n) * direction[2]
            if lever > 1e-9:
                limits.append(weight * dist / lever)
        force = min(limits)
        tips[name] = force
        # Example friction coefficients, not measured material constants. N = W - Fz.
        slide = [mu * weight / (np.linalg.norm(direction[:2]) + mu * direction[2])
                 for mu in (0.3, 0.8)]
        print(f"{name}: tips at {force:.3f} N; slides at {slide[0]:.3f} N (mu=0.3), "
              f"{slide[1]:.3f} N (mu=0.8)")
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
    # Float32 conversion can collapse tiny triangles on the unchanged holder rim.
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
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

    cable = box(-3, 3, foot_slice[4], 100, 0, 6)
    cable_clash = (stand ^ cable).volume()
    print(f"stand/6 mm desk cable corridor clash: {cable_clash:.3f} mm3 (want 0)")
    bridges, sloped = overhang_report(mesh)
    print(f"downward faces steeper than 47 deg: {bridges + sloped:.0f} mm2 "
          "(expected: ~30 mm2, the tops of the two button pinholes)")
    stability(mesh, to_trimesh(board_vol))
    return 0 if clash < 0.01 and plug_in < 0.01 and plug_out < 0.01 and cable_clash < 0.01 else 1


if __name__ == "__main__":
    sys.exit(main())
