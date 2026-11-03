"""Compare leg proportions without overwriting the exported stand.

Run: cad/.venv/bin/python cad/stability_sweep.py
The previous fins are kept here only to make the before/after reproducible.
"""
import contextlib
import io
import math

import trimesh
from manifold3d import Manifold

import stand as s


def fin_legs(foot):
    """Previous committed 60 mm fins, retained only as the comparison baseline."""
    _, y0, _, _ = foot
    out = Manifold()
    r = 5.5 / 2
    for sign in (-1, 1):
        x, y = sign * (s.PLUG_W / 2 + 0.1 + r), y0 + r - 4
        start = s.cyl(r, 0, 4, x, y, seg=48)
        root_y = y0 + r + 18 * math.tan(math.radians(20))
        root = s.cyl(r, 17.9, 18, x, root_y, seg=48)
        tip = s.cyl(r, 0, 4, x + sign * 30, y + 60 * math.cos(math.radians(30)), seg=48)
        out += Manifold.batch_hull([start, root, tip])
    return out


def main():
    with contextlib.redirect_stdout(io.StringIO()):
        source = trimesh.load(s.case.BOARD_STL, force="mesh")
        body = s.to_desk(s.body_board_frame(source)) ^ s.box(-200, 200, -200, 200, 0, 300)
        board = s.to_desk(s.board_volume())
    bb = (body ^ s.box(-200, 200, -200, 200, 0, 0.5)).bounding_box()
    foot = (bb[0], bb[1], bb[3], bb[4])
    candidates = [("Previous fins", 18, 0, 0),
                  ("Chosen struts", 24, 54, 40),
                  ("Balanced struts", 24, 56, 42),
                  ("Low struts", 20, 58, 46),
                  ("Mid struts", 24, 58, 46),
                  ("High struts", 28, 58, 46),
                  ("Rear reach", 24, 62, 46),
                  ("Long/wide struts", 24, 62, 50),
                  ("Wide struts", 24, 62, 54)]
    print("| Layout | Attach/back/out, mm | Tilt F/B/S, deg | Press/pull/swipe, N | Stand, g | Footprint, mm | Overhang, mm² |")
    print("|---|---|---|---|---|---|---|")
    for name, height, back, out in candidates:
        s.LEG_ATTACH, s.LEG_BACK, s.LEG_OUT = height, back, out
        legs = fin_legs(foot) if name == "Previous fins" else s.legs(foot)
        solid = body + legs
        mesh = s.to_trimesh(solid)
        mesh.update_faces(mesh.nondegenerate_faces())
        mesh.remove_unreferenced_vertices()
        with contextlib.redirect_stdout(io.StringIO()):
            result = s.stability(mesh, s.to_trimesh(board))
        clashes = [(solid ^ board).volume()]
        clashes += [(solid ^ s.to_desk(s.plug(float(travel)))).volume()
                    for travel in (i * s.PLUG_TRAVEL / 8 for i in range(9))]
        # Bring the withdrawn plug in from behind before sliding it upward.
        clashes += [(solid ^ s.to_desk(s.plug(s.PLUG_TRAVEL).translate((0, 0, -distance)))).volume()
                    for distance in range(0, 31, 3)]
        # A 6 mm cable running down the open stem and back along the desk.
        cable = s.box(-3, 3, bb[4], 100, 0, 6)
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
        print(f"| {name} | {height}/{back}/{out} | {tilt} | {forces} | "
              f"{mesh.volume / 1000 * s.PRINT_DENSITY:.1f} | {size[0]:.1f} × {size[1]:.1f} | "
              f"{sum(s.overhang_report(mesh)):.1f} |")


if __name__ == "__main__":
    main()
