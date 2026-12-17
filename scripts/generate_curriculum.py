"""Build and rank original F110 practice tracks. Run with requirements-dev installed."""

import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from combine_originals import export
from generate_profile_round import candidate, clean_raster, xy
from shapely.geometry import LinearRing, Polygon

from map_editor.services import characteristics, difficulty
from map_editor.services.track_characterization import characterize

SERIES = (
    *difficulty.TAGS,
    "straight",
    "sweeper",
    "hairpin",
    "chicane",
    "s_curve",
    "composite",
    "f110",
)


def motif(tag, rng, t):
    """Return a sector's repetition count and straight/turn elements. Turns use signed degrees."""
    n = int(rng.choice([3, 4, 5]))
    run = rng.uniform(21, 28) + (1 - t) * 19
    r = 5.5 - 3.6 * t

    def bend(angle, radius, shape="arc"):
        return angle, radius, shape

    def pair(angle, radius, gap):
        return [bend(-angle, radius), gap, bend(angle, radius)]

    if tag in ("decreasing_radius", "increasing_radius", "double_apex"):
        n = int(rng.choice([2, 3, 4]))
        return n, [run, bend(360 / n, 4 - 2 * t, tag)]
    if tag in ("rapid_reversal", "chicane", "s_curve", "technical_sequence"):
        a = rng.uniform(43, 65)
        radius = {"chicane": 2.95 - 0.95 * t, "s_curve": 5.6 - 1.1 * t}.get(
            tag, 4.4 - 2.5 * t
        )
        gap = 1.7 if tag != "rapid_reversal" else 0.6
        seq = pair(a, radius, gap)
        if tag in ("technical_sequence", "rapid_reversal"):
            seq += [rng.uniform(1, 2.4), *pair(a * 0.85, radius + 0.3, gap)]
        return n, [
            run,
            *seq,
            2.4 if tag == "technical_sequence" else rng.uniform(5, 11),
            bend(360 / n, r),
        ]
    if tag == "hairpin":
        return 2, [run, bend(180, r)]
    if tag == "sweeper":
        return n, [run, bend(-42, 8.5 - t), 6.0, bend(42 + 360 / n, 11 - 4.5 * t)]
    if tag == "straight":
        return 2, [rng.uniform(72, 110), bend(90, r), rng.uniform(12, 33), bend(90, r)]
    if tag == "high_speed_section":
        return n, [run + 20, bend(-25, 14), 10.0, bend(25 + 360 / n, 10 - 7 * t)]
    if tag == "recovery_zone":
        return n, [run + 24, *pair(40 + t * 25, r, 2.0), 9.0, bend(360 / n, r + 0.7)]
    if tag == "heavy_braking_zone":
        return n, [run + 9, bend(360 / n + 32, 3.3 - 1.5 * t), 10.0, bend(-32, 5.0)]
    if tag == "acceleration_zone":
        return n, [run, bend(360 / n + 45, r), rng.uniform(15, 22), bend(-45, r + 0.3)]
    if tag == "high_speed_entry":
        return n, [
            run + 5,
            bend(-53, 4 - t),
            rng.uniform(16, 23),
            bend(360 / n + 53, 4 - 2 * t),
        ]
    if tag == "low_speed_section":
        return n, [
            run,
            bend(-58, 2.65 - 0.8 * t),
            4.0,
            bend(360 / n + 58, 2.55 - 0.7 * t),
        ]
    if tag == "high_steering_demand":
        return n, [
            run,
            bend(360 / n + 65, 2.38 - 0.58 * t),
            7.0,
            bend(-65, 2.32 - 0.52 * t),
        ]
    if tag == "composite":
        # Mix tight linked bends and progressive radii with longer speed sections.
        a = rng.uniform(42, 72)
        n = int(rng.choice([2, 2, 3, 4]))
        turn = 360 / n
        b = turn * rng.uniform(0.32, 0.68)
        c = rng.uniform(45, 97)
        blocks = [
            pair(a * rng.choice([-1, 1]), 2.7 - 0.7 * t, 1.65),
            [bend(b, r + 0.3)],
            pair(c * rng.choice([-1, 1]), r + 0.3, rng.uniform(2, 6)),
            [bend(turn - b, 3.7 - t * 1.6, rng.choice(difficulty.TAGS[:3]))],
        ]
        if rng.random() < 0.5:
            blocks.append(pair(rng.uniform(38, 80), 5.5 - t, 2.2))
        rng.shuffle(blocks)
        sector = [run]
        for i, block in enumerate(blocks):
            if i:
                sector.append(rng.uniform(2, 20 - 10 * t))
            sector.extend(block)
        return n, sector
    raise ValueError(tag)


def circuit(tag, rng, t, width, *, design=None):
    n, elements = design if design is not None else motif(tag, rng, t)
    spacing = 0.085 if design or tag in ("sweeper", "composite") else 0.1
    edges, heading = integrate(elements, spacing)
    if not np.isclose(abs(heading * n), 2 * np.pi):
        raise ValueError("Expected one signed revolution")
    deltas = np.concatenate(
        [edges * np.exp(1j * i * heading) for i in range(n)]
    )
    if abs(deltas.sum()) >= 1e-7:
        raise ValueError("Open circuit")
    z = np.roll(np.cumsum(deltas), -round(elements[0] / (2 * spacing)))
    z -= z[0]
    return walls(z, width)


def integrate(elements, spacing):
    edges = []
    heading = 0.0
    for part in elements:
        if isinstance(part, tuple):
            degrees, radius, shape = part
            angle = np.radians(degrees)
            # Integrate midpoint tangents with uniform heading steps and varying radius.
            count = int(np.ceil(abs(angle) * radius / 0.065))
            u = (np.arange(count) + 0.5) / count
            if shape == "triple_apex":
                radius = radius * (1 + 1.45 * np.cos(3 * np.pi * u) ** 2)
            elif shape == "double_apex":
                radius = radius * (1 + 0.95 * np.cos(2 * np.pi * u) ** 2)
            elif shape != "arc":
                radius = radius * (
                    1 + 1.45 * (u if shape == "increasing_radius" else 1 - u)
                )
            edges.extend(
                radius * abs(angle) / count * np.exp(1j * (heading + angle * u))
            )
            heading += angle
        else:
            count = int(np.ceil(part / spacing))
            edges.extend([part / count * np.exp(1j * heading)] * count)
    return np.array(edges), heading


def inner_offset(z, offset):
    # The left normal points out of a clockwise ring.
    return offset if np.imag(np.vdot(z, np.roll(z, -1))) > 0 else -offset


def walls(z, width):
    tangent = np.roll(z, -1) - np.roll(z, 1)
    offset = 1j * tangent / abs(tangent) * width / 2
    offset = inner_offset(z, offset)
    center, inner, outer = xy(z), xy(z + offset), xy(z - offset)
    road = Polygon(outer, [inner])
    line = LinearRing(center)
    if (
        road.is_valid
        and line.is_simple
        and road.contains(line)
        and road.boundary.distance(line) > width / 2 - 0.035
    ):
        return center, inner, outer


def screen(tag, paths, width):
    points = paths[0]
    src = characteristics.Source(
        Path("trial.yaml"), points, Path("/dev/null"), "trial", True
    )
    geom = characterize(points, "trial", "trial")
    data, _cols = difficulty.analyze(src, geom)
    events = [a for a in data["annotations"] if a["type"] == tag]
    if tag in difficulty.TAGS and len(events) < 2:
        return
    if tag in geom["features"] and geom["features"][tag]["count"] < 2:
        return
    if tag == "composite" and len({a["type"] for a in data["annotations"]}) < 9:
        return
    if tag == "f110" and not 58 < geom["features"]["straight"]["percentage"] < 76:
        return
    # Estimate width contribution analytically during screening. Export remeasures both walls.
    return 0.85 * data["difficulty"]["overall"] + 15 * (12 - width / 0.27) / 10


def choose(tag):
    seed = 41000 + SERIES.index(tag)
    rng = np.random.default_rng(seed)
    target = 10 if tag in ("f110", "composite") else 5
    pool = []
    for i in range(15000 if tag == "f110" else 120):
        t = (i % 31) / 30
        width = 2.84 - 0.94 * t
        style = tag
        if tag == "f110":
            shanghai = len(pool) % 2 == 0
            style = "Shanghai" if shanghai else "Melbourne_Montreal"
            base = candidate(rng, shanghai)
            if base is None:
                continue
            width = rng.uniform(1.99, 2.86)
            paths = walls(base[0] @ np.array([1, 1j]), width)
        else:
            paths = circuit(tag, rng, t, width)
        if paths is None:
            continue
        score = screen(tag, paths, width)
        if score is None:
            continue
        pool.append((score, i, paths, style))
        if len(pool) >= (25 if tag == "f110" else 31):
            break
    if len(pool) < target:
        raise ValueError((tag, len(pool)))
    pool.sort(key=lambda item: item[0])
    chosen = []
    for ideal in np.linspace(pool[0][0], pool[-1][0], target):
        best = min(range(len(pool)), key=lambda j: abs(pool[j][0] - ideal))
        chosen.append(pool.pop(best))
    chosen.sort(key=lambda item: item[0])
    return seed, chosen


def build(task):
    root, tag = task
    seed, chosen = choose(tag)
    print(tag, [round(item[0], 2) for item in chosen], flush=True)
    folder = root if tag in ("f110", "composite") else root / "specialists"
    rows = []
    for level, (estimate, attempt, paths, style) in enumerate(chosen, 1):
        name = f"{tag}_{level:02}"
        base = folder / tag / name
        lap = LinearRing(paths[0]).length
        export(
            base.parent,
            name,
            paths,
            [
                {
                    "source": "procedural",
                    "profile": style,
                    "start_m": 0.0,
                    "end_m": lap,
                    "seed": seed,
                    "attempt": attempt,
                }
            ],
        )
        clean_raster(base / name)
        report = json.loads((base / f"{name}_difficulty.json").read_text())
        geom = json.loads((base / f"{name}_characteristics.json").read_text())
        counts = {
            key: sum(a["type"] == key for a in report["annotations"])
            for key in difficulty.TAGS
        }
        counts.update({key: geom["features"][key]["count"] for key in SERIES[12:17]})
        score = report["difficulty"]["overall"]
        assert abs(score - estimate) < 0.15, (tag, level, score, estimate)
        assert not rows or score > rows[-1]["difficulty"], (tag, level, score)
        rows.append(
            dict(
                series=tag,
                level=level,
                profile=style,
                difficulty=round(score, 3),
                p95=round(report["difficulty"]["peak_p95"], 3),
                length_m=round(lap, 2),
                width_m=round(geom["global_metrics"]["width_m"]["mean"], 2),
                map=str((base / f"{name}.yaml").relative_to(root)),
                **counts,
            )
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=Path("generated_maps/curriculum")
    )
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as executor:
        rows = [
            r
            for batch in executor.map(build, [(args.output, tag) for tag in SERIES])
            for r in batch
        ]
    with (args.output / "curriculum.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
