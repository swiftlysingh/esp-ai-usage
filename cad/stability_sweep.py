"""Compare leg proportions without overwriting the exported stand.

Run: cad/.venv/bin/python cad/stability_sweep.py
The original bars are kept here only to make the before/after reproducible.
"""
import contextlib
import io
import math

import trimesh
from manifold3d import Manifold

import stand as s


def original_legs(foot):
    _, y0, _, _ = foot
    out = Manifold()
    r = 5.5 / 2
    for sign in (-1, 1):
        x, y = sign * (s.PLUG_W / 2 + 0.1 + r), y0 + r
        start = s.cyl(r, 0, 7, x, y, seg=48)
        tip = s.cyl(r, 0, 4, x + sign * 50 * math.sin(math.radians(30)),
                    y + 50 * math.cos(math.radians(30)), seg=48)
        out += Manifold.batch_hull([start, tip])
    return out


def main():
    with contextlib.redirect_stdout(io.StringIO()):
        source = trimesh.load(s.case.BOARD_STL, force="mesh")
        body = s.to_desk(s.body_board_frame(source)) ^ s.box(-200, 200, -200, 200, 0, 300)
        board = s.to_desk(s.board_volume())
    bb = (body ^ s.box(-200, 200, -200, 200, 0, 0.5)).bounding_box()
    foot = (bb[0], bb[1], bb[3], bb[4])
    candidates = [("Original", 50, 30, 7, 0),
                  ("Tall roots only", 50, 30, 18, 0),
                  ("Longer low fins", 60, 30, 7, 4),
                  ("Compact fins", 55, 30, 18, 4),
                  ("Chosen fins", 60, 30, 18, 4),
                  ("Wider fins", 60, 35, 18, 4),
                  ("Long fins", 65, 30, 18, 4)]
    print("| Layout | Length/splay/root/toe | Tilt F/B/S, deg | Press/pull/swipe, N | Stand, g | Footprint, mm | Overhang, mm² |")
    print("|---|---|---|---|---|---|---|")
    for name, length, splay, height, toe in candidates:
        s.LEG_LEN, s.LEG_SPLAY, s.LEG_H0, s.LEG_FRONT = length, splay, height, toe
        legs = original_legs(foot) if name == "Original" else s.legs(foot)
        solid = body + legs
        mesh = s.to_trimesh(solid)
        mesh.update_faces(mesh.nondegenerate_faces())
        mesh.remove_unreferenced_vertices()
        with contextlib.redirect_stdout(io.StringIO()):
            result = s.stability(mesh, s.to_trimesh(board))
        clashes = [(solid ^ board).volume()]
        clashes += [(solid ^ s.to_desk(s.plug(float(travel)))).volume()
                    for travel in (i * s.PLUG_TRAVEL / 8 for i in range(9))]
        # A 4 mm cable running down the open stem and back along the desk.
        cable = s.box(-2, 2, bb[4], 100, 0, 4)
        clashes.append((solid ^ cable).volume())
        assert max(clashes) < 0.01, (name, clashes)
        assert solid.status().name == "NoError" and len(solid.decompose()) == 1, name
        assert mesh.is_watertight, name
        assert sum(s.overhang_report(mesh)) < 31, name
        # Every new leg underside is >=45 degrees from horizontal, away from bed.
        lm = s.to_trimesh(legs)
        assert not ((lm.face_normals[:, 2] < -math.sqrt(0.5) - 1e-5)
                    & (lm.triangles_center[:, 2] > 0.2)).any(), name
        tilt = "/".join(f"{result[k]:.1f}" for k in ("forward", "backward", "sideways"))
        forces = "/".join(f"{result[k]:.3f}" for k in ("backward press", "forward pull", "sideways swipe"))
        size = mesh.extents
        print(f"| {name} | {length}/{splay}/{height}/{toe} | {tilt} | {forces} | "
              f"{mesh.volume / 1000 * s.PRINT_DENSITY:.1f} | {size[0]:.1f} × {size[1]:.1f} | "
              f"{sum(s.overhang_report(mesh)):.1f} |")


if __name__ == "__main__":
    main()
