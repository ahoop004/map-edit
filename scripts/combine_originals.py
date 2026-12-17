"""Build two closed circuits from aligned marl_race maps, without rescaling."""

import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np
import yaml
from shapely.geometry import LinearRing, Point, Polygon

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from map_editor.models.annotations import Point2D
from map_editor.services.offline_export import rasterize_corridor
from map_editor.services.procedural_track import _write_png, _write_pgm
from map_editor.services.wall_extraction import export_walls_csv
from map_editor.services import characteristics
from map_editor.services import difficulty

# Forward distances from each source gate, wrapping through zero when needed.
RECIPES = {
    "Budapest_Hockenheim_extended": (("Budapest", 370, 340), ("Hockenheim", 105, 60)),
    "Spa_Silverstone_sectors": (("Spa", 50, 145), ("Silverstone", 330, 445)),
}


def unit(v):
    return v / np.linalg.norm(v)


def distances(p):
    return np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]


def section(p, i, j):
    return p[i : j + 1] if i < j else np.vstack((p[i:], p[: j + 1]))


def tangents(p):
    return unit(p[1] - p[0]), unit(p[-1] - p[-2])


def sector(root, recipe, side, gap):
    name, start, end = recipe
    base = root / (name + "_map") / (name + "_map")
    p = np.loadtxt(
        str(base) + "_centerline.csv", delimiter=",", skiprows=1, usecols=(0, 1)
    )
    s = distances(np.vstack((p, p[0])))
    i, j = np.searchsorted(s, [start, end])
    center = section(p, i, j)
    entry, leave = tangents(center)
    paths = [center, None, None]
    data = np.loadtxt(
        str(base) + "_walls.csv", delimiter=",", skiprows=1, usecols=(0, 2, 3)
    )
    for k in range(2):
        w = data[(data[:, 0] == k) & np.isfinite(data[:, 1]), 1:]
        if np.allclose(w[0], w[-1]):
            w = w[:-1]
        # Follow each wall in the same direction as the source centerline.
        a, b = [np.linalg.norm(w - q, axis=1).argmin() for q in center[[0, -1]]]
        if (w[(a + 5) % len(w)] - w[a - 5]) @ entry < 0:
            w = w[::-1]
            a, b = len(w) - 1 - a, len(w) - 1 - b
        left = (w[a] - center[0]) @ [-entry[1], entry[0]] > 0
        paths[1 if left else 2] = section(w, a, b)

    # Face the two openings towards each other, with opposing traffic lanes.
    x, y = unit(leave - entry) * side
    rotation = np.array([[x, -y], [y, x]])
    offset = np.array([-side * gap / 2, 0]) - center[[0, -1]].mean(axis=0) @ rotation
    info = dict(
        source=name,
        source_start_m=s[i],
        source_end_m=s[j],
        source_lap_m=s[-1],
        rotation_rad=np.arctan2(-y, x),
        translation_m=offset.tolist(),
    )
    return [path @ rotation + offset for path in paths], info


def bridge(a, b):
    u, v = tangents(a[0])[1], tangents(b[0])[0]
    length = np.linalg.norm(b[0][0] - a[0][-1])
    t = np.linspace(0, 1, int(np.ceil(length / 0.15)) + 1)[:, None]
    # Matching endpoint derivatives on all three curves interpolate the width.
    return [
        (1 - t) ** 2 * (1 + 2 * t) * p[-1]
        + t**2 * (3 - 2 * t) * q[0]
        + length * t * (1 - t) * ((1 - t) * u - t * v)
        for p, q in zip(a, b)
    ]


def build(root, name):
    gap = 48 if name == "Spa_Silverstone_sectors" else 32
    first, second = RECIPES[name]
    a, info_a = sector(root, first, 1, gap)
    b, info_b = sector(root, second, -1, gap)
    pieces = [a, bridge(a, b), b, bridge(b, a)]
    intervals = [info_a, dict(source="connector"), info_b, dict(source="connector")]
    start = 0.0
    for info, paths in zip(intervals, pieces):
        end = start + distances(paths[0])[-1]
        info.update(start_m=start, end_m=end)
        start = end
    paths = [np.vstack([part[:-1] for part in parts]) for parts in zip(*pieces)]
    center, inner, outer = paths
    road = Polygon(outer, [inner])
    line = LinearRing(center)
    if (
        not road.is_valid
        or not line.is_simple
        or not road.contains(line)
        or road.boundary.distance(line) < 0.7
    ):
        raise ValueError(f"Invalid or narrow corridor for {name}")
    return paths, intervals


def corridor_raster(paths):
    _, inner, outer = paths
    walls = [[Point2D(*p) for p in wall] for wall in (outer, inner)]
    resolution = 0.065
    pixels, width, height, ox, oy = rasterize_corridor(
        walls, resolution=resolution, padding=3.0
    )
    return walls, resolution, pixels, width, height, ox, oy


def export(directory, name, paths, intervals, *, advanced=False, grid_offset=0.48):
    center, inner, outer = paths
    walls, resolution, pixels, width, height, ox, oy = corridor_raster(paths)
    folder = directory / name
    folder.mkdir(parents=True, exist_ok=True)
    _write_png(pixels, width, height, folder / (name + ".png"))
    _write_pgm(pixels, width, height, folder / (name + ".pgm"))
    export_walls_csv(walls, folder / (name + "_walls.csv"))
    delta = np.roll(center, -1, axis=0) - center
    yaw = np.arctan2(delta[:, 1], delta[:, 0])
    with (folder / (name + "_centerline.csv")).open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["x", "y", "theta", "velocity"])
        writer.writerows((x, y, angle, "") for (x, y), angle in zip(center, yaw))
    direction = unit(delta[0])
    normal = np.array([-direction[1], direction[0]])
    gate = dict(
        version=1,
        start=(center[0] - 1.5 * normal).tolist(),
        end=(center[0] + 1.5 * normal).tolist(),
        direction=direction.tolist(),
        min_speed=0.1,
        hysteresis=0.5,
    )
    s = distances(np.vstack((center, center[0])))
    road = Polygon(outer, [inner])
    spawns = []
    for k in range(10):
        i = np.searchsorted(s, s[-1] - 9 + 1.6 * (k // 2))
        pos = center[i] + (-grid_offset if k % 2 else grid_offset) * np.array(
            [-np.sin(yaw[i]), np.cos(yaw[i])]
        )
        if not road.contains(Point(pos).buffer(0.35)):
            raise ValueError(f"Insufficient spawn clearance at {pos}")
        spawns.append(dict(name=f"spawn_{k + 1}", pose=[*pos.tolist(), float(yaw[i])]))
    meta = dict(
        image=name + ".png",
        resolution=resolution,
        origin=[float(ox), float(oy), 0.0],
        occupied_thresh=0.45,
        free_thresh=0.196,
        negate=0,
        occupancy=dict(
            mode="corridor", outside_track="occupied", marl_race_track_inverted=False
        ),
        annotations=dict(finish_line=gate, spawn_points=spawns),
    )
    path = folder / (name + ".yaml")
    path.write_text(yaml.safe_dump(meta, sort_keys=False))
    (folder / (name + "_sectors.json")).write_text(
        json.dumps(intervals, indent=2) + "\n"
    )
    source = characteristics.source_geometry(path)
    difficulty.generate(source, characteristics.generate(source), advanced=advanced)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps", type=Path, default=Path("../marl_race/maps"))
    parser.add_argument("--output", type=Path, default=Path("generated_maps/combined"))
    args = parser.parse_args()
    for name in RECIPES:
        paths, intervals = build(args.maps, name)
        export(args.output, name, paths, intervals)
        print(name, intervals[-1]["end_m"])


if __name__ == "__main__":
    main()
