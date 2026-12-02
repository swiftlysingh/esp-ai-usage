"""Headless PNG previews of STL case parts.

Usage
-----
cad/.venv/bin/python cad/render.py OUT_PREFIX \\
    --mesh PATH[:COLOR[:OPACITY]] [--mesh ...] \\
    [--views iso,front,back,side,top,bottom,section-x,section-y] \\
    [--size 900] [--rotate-x DEG] [--grid]

Writes one PNG per view, named ``{OUT_PREFIX}-{view}.png``. With ``--grid``,
also writes ``{OUT_PREFIX}-grid.png`` (2 columns, or 3 when there are 5 or
more views).

Meshes are millimetres. +Z points out of the display, +Y is up, and the USB
port is toward -Y. ``front`` puts the camera on +Z looking along -Z. ``side``
is from +X. ``top`` looks down along -Y. ``section-x`` and ``section-y`` cut
on X=0 and Y=0, keep the half facing the camera, and fill the cut.

``--rotate-x`` spins every mesh about the X axis through the origin before
any view is drawn, so a tilted stand can sit upright in the frame.

PyVista offscreen is tried first. If that cannot draw, the script falls
back to matplotlib's 3D axes and decimates meshes to about 40k faces.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

# Set before pyvista or matplotlib import. A read-only home cache makes
# matplotlib rebuild its font list on every run.
if "MPLCONFIGDIR" not in os.environ:
    _mpl_cache = Path(tempfile.gettempdir()) / "esp-ai-usage-mpl"
    _mpl_cache.mkdir(parents=True, exist_ok=True)
    os.environ["MPLCONFIGDIR"] = str(_mpl_cache)

BG = "#17191c"
BG_RGB = (23, 25, 28)
CUT = "#e6a23c"
CUT_EDGE = "#8a5a12"
LABEL = "#e7e7e7"
DEFAULT_COLOR = "#d4d4d4"
DEFAULT_VIEWS = ("iso", "front", "back", "side", "top")
FACE_BUDGET = 40_000

# eye: world direction from the subject toward the camera.
# up: camera up axis.
# clip: plane normal through the origin, pointing at the camera. The half
# on the far side of that plane is what gets drawn.
VIEWS = {
    "front": {"eye": (0.0, 0.0, 1.0), "up": (0.0, 1.0, 0.0)},
    "back": {"eye": (0.0, 0.0, -1.0), "up": (0.0, 1.0, 0.0)},
    "side": {"eye": (1.0, 0.0, 0.0), "up": (0.0, 1.0, 0.0)},
    "top": {"eye": (0.0, 1.0, 0.0), "up": (0.0, 0.0, -1.0)},
    "bottom": {"eye": (0.0, -1.0, 0.0), "up": (0.0, 0.0, 1.0)},
    # More side than front, so the stack thickness reads in the 3/4 view.
    "iso": {"eye": (1.35, 0.72, 1.0), "up": (0.0, 1.0, 0.0)},
    # Front-left from higher up, and from behind: for stands with legs and back slots.
    "iso-left": {"eye": (-1.0, 0.9, 1.25), "up": (0.0, 1.0, 0.0)},
    "iso-back": {"eye": (1.1, 0.8, -1.2), "up": (0.0, 1.0, 0.0)},
    "section-x": {"eye": (1.0, 0.0, 0.0), "up": (0.0, 1.0, 0.0), "clip": (1.0, 0.0, 0.0)},
    "section-y": {"eye": (0.0, 1.0, 0.0), "up": (0.0, 0.0, 1.0), "clip": (0.0, 1.0, 0.0)},
}


def _unit(vector):
    arr = np.asarray(vector, dtype=float)
    length = float(np.linalg.norm(arr))
    if length == 0.0:
        raise ValueError("zero-length vector")
    return arr / length


def _is_color(text):
    import matplotlib.colors as mcolors

    return bool(mcolors.is_color_like(text))


def parse_mesh_spec(spec):
    """PATH, PATH:COLOR, or PATH:COLOR:OPACITY. COLOR is a hex or a name."""
    parts = spec.split(":")
    opacity = 1.0
    if len(parts) >= 3:
        try:
            opacity = float(parts[-1])
        except ValueError as exc:
            raise SystemExit(f"bad opacity in --mesh {spec!r}") from exc
        if not 0.0 <= opacity <= 1.0:
            raise SystemExit(f"opacity must be between 0 and 1 in --mesh {spec!r}")
        parts = parts[:-1]
    color = DEFAULT_COLOR
    if len(parts) >= 2 and _is_color(parts[-1]):
        color = parts[-1]
        parts = parts[:-1]
    elif len(parts) >= 2:
        raise SystemExit(f"not a color: {parts[-1]!r} in --mesh {spec!r}")
    path = ":".join(parts)
    if not path:
        raise SystemExit(f"missing STL path in --mesh {spec!r}")
    return path, color, opacity


def _combined_bounds(meshes):
    boxes = [mesh.bounds for mesh in meshes if mesh.n_cells]
    if not boxes:
        return np.array([-1.0, 1.0, -1.0, 1.0, -1.0, 1.0])
    stacked = np.vstack(boxes)
    return np.array(
        [
            stacked[:, 0].min(),
            stacked[:, 1].max(),
            stacked[:, 2].min(),
            stacked[:, 3].max(),
            stacked[:, 4].min(),
            stacked[:, 5].max(),
        ]
    )


def _plane_basis(normal):
    """Axes u, v on the plane such that u × v = normal (toward the camera)."""
    normal = _unit(normal)
    helper = np.array([1.0, 0.0, 0.0] if abs(normal[0]) < 0.9 else [0.0, 0.0, 1.0])
    u_axis = _unit(np.cross(helper, normal))
    v_axis = np.cross(normal, u_axis)
    return u_axis, v_axis


def _trace_loops(segments, points_2d):
    """Walk cut edges into closed loops, turning consistently at junctions."""
    adj = defaultdict(list)
    remaining = Counter()
    for start, end in segments:
        if start == end:
            continue
        adj[start].append(end)
        adj[end].append(start)
        key = (start, end) if start < end else (end, start)
        remaining[key] += 1

    def available(start, end):
        key = (start, end) if start < end else (end, start)
        return remaining[key] > 0

    def take(start, end):
        key = (start, end) if start < end else (end, start)
        if remaining[key] <= 0:
            return False
        remaining[key] -= 1
        return True

    def pick_next(current, previous):
        choices = [nbr for nbr in adj[current] if available(current, nbr)]
        if not choices:
            return None
        if previous is None or len(choices) == 1:
            return choices[0]
        back = points_2d[previous] - points_2d[current]
        back_angle = math.atan2(float(back[1]), float(back[0]))

        def clockwise(nbr):
            delta = points_2d[nbr] - points_2d[current]
            angle = math.atan2(float(delta[1]), float(delta[0]))
            return (back_angle - angle) % (2.0 * math.pi)

        return min(choices, key=clockwise)

    loops = []
    for key in list(remaining):
        if remaining[key] <= 0:
            continue
        start, end = key
        if not take(start, end):
            continue
        loop = [start, end]
        previous, current = start, end
        closed = False
        for _ in range(len(segments) + 2):
            nxt = pick_next(current, previous)
            if nxt is None or not take(current, nxt):
                break
            if nxt == loop[0]:
                closed = True
                break
            loop.append(nxt)
            previous, current = current, nxt
        if closed and len(loop) >= 3:
            loops.append(loop)
    return loops


def _signed_area(poly):
    x_coord = poly[:, 0]
    y_coord = poly[:, 1]
    return 0.5 * float(np.dot(x_coord, np.roll(y_coord, -1)) - np.dot(y_coord, np.roll(x_coord, -1)))


def _triangulate_loop(points_2d):
    """Ear-cut one planar loop. Returns (n, 3) indices, or an empty array."""
    import vtk

    count = len(points_2d)
    if count < 3:
        return np.empty((0, 3), dtype=np.int64)
    polygon = vtk.vtkPolygon()
    polygon.GetPointIds().SetNumberOfIds(count)
    vtk_points = vtk.vtkPoints()
    for index, (x_coord, y_coord) in enumerate(points_2d):
        polygon.GetPointIds().SetId(index, index)
        vtk_points.InsertNextPoint(float(x_coord), float(y_coord), 0.0)
    polygon.GetPoints().DeepCopy(vtk_points)
    out_ids = vtk.vtkIdList()
    if not polygon.TriangulateLocalIds(0, out_ids):
        return np.empty((0, 3), dtype=np.int64)
    flat = np.array([out_ids.GetId(i) for i in range(out_ids.GetNumberOfIds())], dtype=np.int64)
    if flat.size < 3 or flat.size % 3:
        return np.empty((0, 3), dtype=np.int64)
    return flat.reshape(-1, 3)


def clip_with_cap(mesh, clip_normal, origin=(0.0, 0.0, 0.0)):
    """Keep the half facing away from clip_normal and fill the cut.

    The board STL is not a closed manifold, so a closed-surface clip is
    refused and trimesh's capped slice needs packages that are not installed.
    The open boundary of a plane clip is the cut; those edges are filled here.
    """
    import pyvista as pv

    normal = _unit(clip_normal)
    origin = np.asarray(origin, dtype=float)
    # invert=True drops the half on the camera side of the plane.
    body = mesh.clip(normal=normal, origin=origin, invert=True, crinkle=False)
    if body.n_cells == 0:
        return body, None, None

    edges = body.extract_feature_edges(
        boundary_edges=True,
        feature_edges=False,
        manifold_edges=False,
        non_manifold_edges=False,
    )
    if edges.n_cells == 0:
        return body, None, None

    points = np.asarray(edges.points)
    distance = np.abs((points - origin) @ normal)
    on_plane = distance <= 0.05
    raw_lines = edges.lines
    segments = []
    cursor = 0
    while cursor < len(raw_lines):
        width = int(raw_lines[cursor])
        ids = raw_lines[cursor + 1 : cursor + 1 + width]
        cursor += width + 1
        for start, end in zip(ids[:-1], ids[1:]):
            start = int(start)
            end = int(end)
            if start != end and on_plane[start] and on_plane[end]:
                segments.append((start, end))
    if not segments:
        return body, None, None

    u_axis, v_axis = _plane_basis(normal)
    points_2d = np.column_stack((points @ u_axis, points @ v_axis))
    loops = _trace_loops(segments, points_2d)

    cap_points = []
    cap_faces = []
    line_cells = []
    for loop in loops:
        ring = points_2d[loop]
        area = _signed_area(ring)
        if abs(area) < 0.02:
            continue
        order = loop if area > 0.0 else list(reversed(loop))
        ring = points_2d[order]
        # Drop a repeated closing vertex and exact duplicates in a row.
        cleaned = [order[0]]
        for index in order[1:]:
            if np.linalg.norm(points[index] - points[cleaned[-1]]) > 1e-6:
                cleaned.append(index)
        if len(cleaned) >= 2 and np.linalg.norm(points[cleaned[0]] - points[cleaned[-1]]) <= 1e-6:
            cleaned.pop()
        if len(cleaned) < 3:
            continue
        triangles = _triangulate_loop(points_2d[cleaned])
        base = len(cap_points)
        cap_points.extend(points[index] for index in cleaned)
        for tri in triangles:
            if len(set(tri.tolist())) < 3:
                continue
            cap_faces.append([3, base + int(tri[0]), base + int(tri[1]), base + int(tri[2])])
        polyline = cleaned + [cleaned[0]]
        line_cells.append(len(polyline))
        line_cells.extend(polyline)

    cap = None
    if cap_faces:
        cap = pv.PolyData(np.asarray(cap_points), faces=np.hstack(cap_faces))
    outline = None
    if line_cells:
        outline = pv.PolyData(points, lines=np.asarray(line_cells, dtype=np.int64))
    return body, cap, outline


def _shade(mesh):
    """Point normals, with sharp CAD edges left unsmoothed."""
    if mesh.n_cells == 0:
        return mesh
    return mesh.compute_normals(
        cell_normals=False,
        point_normals=True,
        split_vertices=True,
        consistent_normals=False,
        auto_orient_normals=False,
        non_manifold_traversal=False,
        feature_angle=50.0,
        inplace=False,
    )


def _decimate_to(mesh, target_faces):
    import pyvista as pv

    if mesh.n_cells <= target_faces or mesh.n_cells == 0:
        return mesh
    reduction = min(0.99, max(0.0, 1.0 - target_faces / mesh.n_cells))
    try:
        reduced = mesh.decimate(reduction, progress_bar=False)
        if reduced.n_cells:
            return reduced
    except Exception:
        pass
    faces = mesh.faces.reshape(-1, 4)
    step = max(1, int(math.ceil(len(faces) / target_faces)))
    kept = faces[::step]
    return pv.PolyData(mesh.points, kept)


def decimate_parts(parts, budget=FACE_BUDGET):
    total = sum(part["mesh"].n_cells for part in parts)
    if total <= budget:
        return parts
    reduced = []
    for part in parts:
        share = max(800, int(round(budget * part["mesh"].n_cells / total)))
        copied = dict(part)
        copied["mesh"] = _decimate_to(part["mesh"], share)
        reduced.append(copied)
    return reduced


def _view_pieces(parts, view, shaded=True):
    """Meshes to draw for one view: body, optional cap, optional cut outline."""
    spec = VIEWS[view]
    pieces = []
    for part in parts:
        mesh = part["mesh"]
        cap = None
        outline = None
        if "clip" in spec:
            mesh, cap, outline = clip_with_cap(mesh, spec["clip"])
        if shaded and mesh.n_cells:
            mesh = _shade(mesh)
        pieces.append(
            {
                "mesh": mesh,
                "cap": cap,
                "outline": outline,
                "color": part["color"],
                "opacity": part["opacity"],
            }
        )
    return pieces


def _mpl_view(eye, up):
    """elev, azim for mplot3d with vertical_axis='y' and roll=0.

    With that axis, the eye direction is
    (cos(elev)*sin(azim), sin(elev), cos(elev)*cos(azim)).
    Straight along Y, azim is chosen so screen-up matches ``up``.
    """
    direction = _unit(eye)
    elev = math.degrees(math.asin(float(np.clip(direction[1], -1.0, 1.0))))
    horizontal = math.hypot(float(direction[0]), float(direction[2]))
    if horizontal < 1e-6:
        up_dir = _unit(up)
        if direction[1] > 0.0:
            azim = math.degrees(math.atan2(-float(up_dir[0]), -float(up_dir[2])))
        else:
            azim = math.degrees(math.atan2(float(up_dir[0]), float(up_dir[2])))
    else:
        azim = math.degrees(math.atan2(float(direction[0]), float(direction[2])))
    return elev, azim


def pyvista_offscreen_works():
    import pyvista as pv

    pv.OFF_SCREEN = True
    plotter = pv.Plotter(off_screen=True, window_size=(48, 48))
    try:
        plotter.add_mesh(pv.Cube(), color="#dddddd")
        handle, name = tempfile.mkstemp(suffix=".png")
        os.close(handle)
        try:
            plotter.screenshot(name)
            if os.path.getsize(name) < 32:
                raise RuntimeError("empty screenshot")
        finally:
            os.unlink(name)
    finally:
        plotter.close()


def render_pyvista(parts, views, size, prefix, focus=None, scale=None):
    import pyvista as pv

    pv.OFF_SCREEN = True
    plotter = pv.Plotter(off_screen=True, window_size=(size, size))
    written = []
    try:
        plotter.set_background(BG)
        if any(part["opacity"] < 0.999 for part in parts):
            try:
                plotter.enable_depth_peeling(number_of_peels=6, occlusion_ratio=0.0)
            except Exception:
                pass
        for view in views:
            plotter.clear()
            # clear() also removes every light (pyvista 0.49), which renders the parts flat
            plotter.enable_lightkit()
            plotter.set_background(BG)
            pieces = _view_pieces(parts, view, shaded=True)
            drawn = [piece["mesh"] for piece in pieces if piece["mesh"].n_cells]
            for piece in pieces:
                mesh = piece["mesh"]
                if mesh.n_cells == 0:
                    continue
                body_color = piece["color"]
                if "clip" in VIEWS[view]:
                    # dim what's behind the cut so the bright cut faces stand out
                    import matplotlib.colors as mcolors
                    rgb = np.array(mcolors.to_rgb(body_color))
                    body_color = tuple(rgb * 0.38 + np.array(BG_RGB) / 255 * 0.62)
                plotter.add_mesh(
                    mesh,
                    color=body_color,
                    opacity=piece["opacity"],
                    smooth_shading=True,
                    split_sharp_edges=True,  # keep pockets and steps readable
                    ambient=0.28,
                    diffuse=0.72,
                    specular=0.28,
                    specular_power=24,
                    show_edges=False,
                )
                try:
                    # Dark lines on sharp edges: flat-lit faces of one colour
                    # otherwise merge into a single blob.
                    edges = mesh.extract_feature_edges(
                        feature_angle=35, boundary_edges=False, non_manifold_edges=False,
                        manifold_edges=False)
                    if edges.n_cells:
                        plotter.add_mesh(edges, color="#3a2a10", line_width=1.2)
                except Exception:
                    pass
                try:
                    # decimate=0 keeps the real outline. A reduced silhouette
                    # turns the round glass into a faceted blob.
                    plotter.add_silhouette(mesh, color="#c5ced8", line_width=1.4, decimate=0)
                except Exception:
                    pass
                if piece["cap"] is not None and piece["cap"].n_cells:
                    plotter.add_mesh(
                        piece["cap"],
                        color=piece["color"],
                        opacity=1.0,
                        smooth_shading=False,
                        ambient=0.65,
                        diffuse=0.4,
                        specular=0.0,
                    )
                    drawn.append(piece["cap"])
                if piece["outline"] is not None and piece["outline"].n_cells:
                    plotter.add_mesh(piece["outline"], color=CUT_EDGE, line_width=2)
            plotter.add_text(
                view,
                position=(16, 14),
                font_size=14,
                color=LABEL,
                font="arial",
            )
            bounds = _combined_bounds(drawn)
            spec = VIEWS[view]
            eye = _unit(spec["eye"])
            center = np.array(
                [
                    (bounds[0] + bounds[1]) / 2,
                    (bounds[2] + bounds[3]) / 2,
                    (bounds[4] + bounds[5]) / 2,
                ]
            )
            span = max(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4], 1.0)
            plotter.camera.parallel_projection = True
            plotter.camera.up = spec["up"]
            plotter.camera.focal_point = center
            plotter.camera.position = center + eye * (span * 4.0)
            plotter.reset_camera(bounds=tuple(float(v) for v in bounds), render=False)
            plotter.camera.parallel_scale *= 1.14
            if focus is not None:
                f = np.array(focus, dtype=float)
                plotter.camera.focal_point = f
                plotter.camera.position = f + eye * (span * 4.0)
            if scale is not None:
                plotter.camera.parallel_scale = scale
            plotter.reset_camera_clipping_range()
            path = f"{prefix}-{view}.png"
            plotter.screenshot(path)
            written.append(path)
    finally:
        plotter.close()
    return written


def render_matplotlib(parts, views, size, prefix):
    import matplotlib

    matplotlib.use("Agg", force=True)
    import matplotlib.colors as mcolors
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection

    parts = decimate_parts(parts)
    written = []
    dpi = 100
    inches = size / dpi
    for view in views:
        pieces = _view_pieces(parts, view, shaded=False)
        fig = plt.figure(figsize=(inches, inches), dpi=dpi, facecolor=BG)
        ax = fig.add_subplot(111, projection="3d", computed_zorder=False)
        ax.set_facecolor(BG)
        clouds = []
        for piece in pieces:
            mesh = piece["mesh"]
            if mesh.n_cells == 0:
                continue
            faces = mesh.faces.reshape(-1, 4)[:, 1:]
            triangles = np.asarray(mesh.points)[faces]
            clouds.append(triangles.reshape(-1, 3))
            # A single RGBA tuple is shaded into a (0, 4) edge color and
            # matplotlib cannot broadcast it. Repeat one color per face.
            rgba = np.asarray(mcolors.to_rgba(piece["color"], piece["opacity"]), dtype=float)
            body = Poly3DCollection(
                triangles,
                facecolors=np.tile(rgba, (len(triangles), 1)),
                shade=True,
                linewidths=0,
            )
            ax.add_collection3d(body)
            if piece["cap"] is not None and piece["cap"].n_cells:
                cap_faces = piece["cap"].faces.reshape(-1, 4)[:, 1:]
                cap_tris = np.asarray(piece["cap"].points)[cap_faces]
                clouds.append(cap_tris.reshape(-1, 3))
                cap_rgba = np.asarray(mcolors.to_rgba(CUT, 1.0), dtype=float)
                cap_art = Poly3DCollection(
                    cap_tris,
                    facecolors=np.tile(cap_rgba, (len(cap_tris), 1)),
                    shade=False,
                    linewidths=0,
                )
                ax.add_collection3d(cap_art)
            if piece["outline"] is not None and piece["outline"].n_cells:
                segments = []
                raw = piece["outline"].lines
                pts = np.asarray(piece["outline"].points)
                cursor = 0
                while cursor < len(raw):
                    width = int(raw[cursor])
                    ids = raw[cursor + 1 : cursor + 1 + width]
                    cursor += width + 1
                    poly = pts[ids]
                    segments.extend(list(zip(poly[:-1], poly[1:])))
                if segments:
                    ax.add_collection3d(Line3DCollection(segments, colors=CUT_EDGE, linewidths=0.6))

        if clouds:
            stacked = np.vstack(clouds)
            lo = stacked.min(axis=0)
            hi = stacked.max(axis=0)
        else:
            lo = np.array([-1.0, -1.0, -1.0])
            hi = np.array([1.0, 1.0, 1.0])
        center = (lo + hi) / 2.0
        span = max(float((hi - lo).max()), 1.0) * 1.14
        half = span / 2.0
        ax.set_xlim(center[0] - half, center[0] + half)
        ax.set_ylim(center[1] - half, center[1] + half)
        ax.set_zlim(center[2] - half, center[2] + half)
        ax.set_box_aspect((1.0, 1.0, 1.0))
        ax.set_proj_type("ortho")
        ax.set_axis_off()
        ax.grid(False)
        for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
            axis.pane.set_facecolor((0, 0, 0, 0))
            axis.pane.set_edgecolor((0, 0, 0, 0))
        spec = VIEWS[view]
        elev, azim = _mpl_view(spec["eye"], spec["up"])
        ax.view_init(elev=elev, azim=azim, roll=0, vertical_axis="y")
        fig.text(0.02, 0.025, view, color=LABEL, fontsize=11, fontfamily="sans-serif")
        fig.subplots_adjust(0, 0, 1, 1)
        path = f"{prefix}-{view}.png"
        fig.savefig(path, dpi=dpi, facecolor=BG)
        plt.close(fig)
        written.append(path)
    return written


def write_grid(paths, destination):
    from PIL import Image

    images = [Image.open(path).convert("RGB") for path in paths]
    count = len(images)
    if count >= 5:
        columns = 3
    elif count > 1:
        columns = 2
    else:
        columns = 1
    rows = math.ceil(count / columns)
    width, height = images[0].size
    gap = 10
    canvas = Image.new(
        "RGB",
        (columns * width + (columns + 1) * gap, rows * height + (rows + 1) * gap),
        BG_RGB,
    )
    for index, image in enumerate(images):
        row, col = divmod(index, columns)
        canvas.paste(image, (gap + col * (width + gap), gap + row * (height + gap)))
    canvas.save(destination)
    for image in images:
        image.close()


def load_parts(specs, rotate_x):
    import pyvista as pv

    parts = []
    for spec in specs:
        path, color, opacity = parse_mesh_spec(spec)
        stl = Path(path)
        if not stl.is_file():
            raise SystemExit(f"STL not found: {stl}")
        mesh = pv.read(stl)
        if not isinstance(mesh, pv.PolyData):
            mesh = mesh.extract_surface()
        if rotate_x:
            mesh = mesh.rotate_x(rotate_x, point=(0.0, 0.0, 0.0), inplace=False)
        parts.append({"mesh": mesh, "color": color, "opacity": opacity, "path": str(stl)})
    return parts


def build_parser():
    parser = argparse.ArgumentParser(
        description="Render STL previews to PNG without a CAD GUI.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Example:\n"
            "  cad/.venv/bin/python cad/render.py /tmp/case/front \\\n"
            "      --mesh cad/ref/board-glass.stl:#9aa4b2:0.45 \\\n"
            "      --mesh cad/case.stl:#d8d8d8 \\\n"
            "      --views iso,front,section-y --grid"
        ),
    )
    parser.add_argument("out_prefix", help="Path prefix. Views are written as PREFIX-view.png")
    parser.add_argument(
        "--mesh",
        action="append",
        required=True,
        metavar="PATH[:COLOR[:OPACITY]]",
        help="STL in millimetres. Repeat for each part. Opacity is 0 to 1.",
    )
    parser.add_argument(
        "--views",
        default=",".join(DEFAULT_VIEWS),
        help="Comma-separated views. Default: " + ",".join(DEFAULT_VIEWS) + ". Choices: " + ",".join(VIEWS),
    )
    parser.add_argument("--size", type=int, default=900, help="Square image size in pixels (default 900).")
    parser.add_argument(
        "--rotate-x",
        type=float,
        default=0.0,
        help="Rotate every mesh about the X axis, in degrees, before rendering.",
    )
    parser.add_argument("--grid", action="store_true", help="Also write PREFIX-grid.png of every view.")
    parser.add_argument("--focus", help="Zoom: camera looks at this point, 'x,y,z' in mm (pyvista only).")
    parser.add_argument("--scale", type=float, help="Zoom: half the view height in mm (pyvista only).")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.size < 32:
        raise SystemExit("--size must be at least 32")
    views = [name.strip().lower() for name in args.views.split(",") if name.strip()]
    if not views:
        raise SystemExit("no views requested")
    unknown = [name for name in views if name not in VIEWS]
    if unknown:
        raise SystemExit(f"unknown view {unknown[0]!r}. Choices: {', '.join(VIEWS)}")

    prefix = args.out_prefix
    Path(prefix).parent.mkdir(parents=True, exist_ok=True)
    parts = load_parts(args.mesh, args.rotate_x)

    backend = "pyvista"
    try:
        pyvista_offscreen_works()
        focus = [float(v) for v in args.focus.split(",")] if args.focus else None
        written = render_pyvista(parts, views, args.size, prefix, focus, args.scale)
    except Exception as exc:
        backend = "matplotlib"
        print(f"render: matplotlib fallback ({exc})", file=sys.stderr)
        written = render_matplotlib(parts, views, args.size, prefix)
    else:
        print("render: pyvista offscreen", file=sys.stderr)

    for path in written:
        print(path, file=sys.stderr)
    if args.grid:
        grid_path = f"{prefix}-grid.png"
        write_grid(written, grid_path)
        print(grid_path, file=sys.stderr)
        written.append(grid_path)
    print(backend)
    return written


if __name__ == "__main__":
    main()
