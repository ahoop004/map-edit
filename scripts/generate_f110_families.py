"""New geometries from every single reference and every unordered pair in marl_race/maps."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import combinations, pairwise
from pathlib import Path

import numpy as np
from generate_curriculum import circuit, clean_raster, export, walls
from shapely.geometry import LinearRing

from map_editor.services import characteristics, difficulty
from map_editor.services.track_characterization import characterize

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "generated_maps" / "f110_families"
SPECIAL = {"circle", "L", "line2"}


def inventory(root):
    profiles = {}
    for p in sorted(root.glob("*/*.yaml")):
        if p.stem.endswith("_generation"):
            continue
        src = characteristics.source_geometry(p)
        status, d = characteristics.inspect_reports(src)
        if status != "Current":
            raise ValueError(f"{p}: {status} reference measurements")
        g, f = d["global_metrics"], d["features"]
        name = p.stem.removesuffix("_map")
        profiles[name] = dict(
            path=str(p.relative_to(root)),
            sha256=src.checksum,
            closed=src.closed,
            length=g["length_m"],
            width=g["width_m"]["mean"],
            straight=f["straight"]["percentage"],
            longest=f["straight"]["max_length_m"] or 0,
            heading=g["absolute_heading_change_rad"],
            rms=g["rms_curvature_inv_m"],
            **{k: f[k]["count"] for k in ("hairpin", "sweeper", "chicane", "s_curve")},
            hard=f["hard_left"]["count"] + f["hard_right"]["count"],
            normal=f["left"]["count"] + f["right"]["count"],
            slight=f["slight_left"]["count"] + f["slight_right"]["count"],
        )
    if not SPECIAL.issubset(profiles):
        raise ValueError("Missing primitive reference")
    return profiles


def families(profiles):
    return [*combinations(profiles, 1), *combinations(profiles, 2)]


def target(names, profiles):
    tracks = [profiles[k] for k in names if k not in SPECIAL]
    if not tracks:
        return None
    fields = [
        "length",
        "longest",
        "straight",
        "heading",
        "rms",
        "width",
        "hairpin",
        "sweeper",
        "chicane",
        "s_curve",
        "hard",
        "normal",
        "slight",
    ]
    d = {k: float(np.mean([p[k] for p in tracks])) for k in fields}
    if "line2" in names:
        line = profiles["line2"]["length"]
        d.update(
            length=d["length"] + line * 0.6,
            longest=line,
            straight=min(78, d["straight"] + 6),
        )
    if "circle" in names or "L" in names:
        key = "circle" if "circle" in names else "L"
        p = profiles[key]
        scale = 0.64 if key == "circle" else 0.72
        for k in fields[6:]:
            d[k] *= scale
        d.update(
            length=scale * d["length"] + (1 - scale) * p["length"],
            heading=scale * d["heading"] + p["heading"] * 0.65,
            width=(d["width"] + p["width"]) / 2,
            longest=d["longest"] * scale,
        )
        if key == "circle":
            d["straight"] *= 0.71
            d["sweeper"] += 2
        else:
            d["hard"] += 3
            d["straight"] -= 8
    return d


def arc_loop(rng, names, d, t):
    # Shuffle turn blocks, preserving the two lobes of each chicane or S.
    blocks = []
    groups = [
        ("hairpin", 153, 185, 2, 4.8),
        ("hard", 88, 137, 1.9, 4.9),
        ("normal", 39, 71, 2.8, 5.6),
        ("slight", 10, 27, 5, 11),
        ("sweeper", 50, 103, 6.3, 10),
    ]
    for key, lo, hi, r0, r1 in groups:
        count = int(d[key] + rng.random())
        for j in range(count):
            radius = rng.uniform(r0, r1) * (1.12 - 0.24 * t)
            if key == "sweeper" and "circle" in names and j < 2:
                radius = rng.uniform(30, 37)
                blocks.append([(rng.uniform(96, 133), radius, 0)])
                continue
            if key == "hard" and "L" in names and j < 3:
                radius = rng.uniform(1.45, 2.25)
            if "L" in names and key in ("normal", "slight", "hairpin"):
                radius *= 1.3
            blocks.append([(rng.uniform(lo, hi), radius, 0)])
    size = len(blocks)
    if size < 4:
        return
    angles = np.array([b[0][0] for b in blocks])
    signs = rng.choice([-1, 1], size=(48, size))
    err = signs @ angles - 360
    best = np.argmin(abs(err))
    if abs(err[best]) > 35:
        return
    for i, x in enumerate(angles * signs[best] - err[best] / size):
        blocks[i][0] = (x, blocks[i][0][1], 0)
    for kind in ("chicane", "s_curve"):
        for _ in range(int(d[kind] + rng.random())):
            a = rng.uniform(43, 63) * rng.choice([-1, 1])
            r = 2.8 - 0.6 * t if kind == "chicane" else 4.95
            blocks.append([(a, r, 0), (-a, r, 1.75)])
    rng.shuffle(blocks)
    a, r, leg = np.array([turn for block in blocks for turn in block]).T
    a = np.radians(a)
    direc = np.exp(1j * (np.cumsum(a) - a))
    offset = 1j * np.sign(a) * r * direc
    arcs = offset * (1 - np.exp(1j * a))
    lap = d["length"] * rng.uniform(0.976, 1.025)
    budget = lap - abs(a * r).sum()
    longest = rng.choice(np.flatnonzero(leg == 0))
    limit = max(21, d["longest"] * rng.uniform(0.96, 1.08))
    leg[longest] = limit
    free = leg == 0
    if budget - leg.sum() < free.sum() * 2.35:
        return
    weights = rng.exponential(size=free.sum())
    leg[free] = (
        2.35 + weights * (budget - leg.sum() - free.sum() * 2.35) / weights.sum()
    )
    matrix = np.array([direc.real, direc.imag, np.ones(len(a))])
    goal = np.array([-arcs.real.sum(), -arcs.imag.sum(), budget])
    while free.sum() >= 3:
        leg[free] += np.linalg.lstsq(matrix[:, free], goal - matrix @ leg, rcond=None)[
            0
        ]
        clipped = free & ((leg < 2.35) | (leg > limit))
        if not clipped.any():
            break
        leg[clipped] = np.clip(leg[clipped], 2.35, limit)
        free[clipped] = False
    else:
        return
    starts = np.cumsum(direc * leg + arcs)
    if abs(starts[-1]) > 1e-6:
        return
    starts = np.roll(starts, 1)
    q = (
        starts[:, None]
        + (direc * leg + offset)[:, None]
        - offset[:, None] * np.exp(1j * a[:, None] * np.linspace(0, 1, 8))
    )
    if not LinearRing(np.column_stack((q.real.ravel(), q.imag.ravel()))).is_simple:
        return
    parts = []
    for p, u, l, o, b in zip(starts, direc, leg, offset, a):
        parts.append(p + u * np.linspace(0, l, int(np.ceil(l / 0.155)), endpoint=False))
        parts.append(
            p
            + u * l
            + o
            * (
                1
                - np.exp(
                    1j
                    * np.linspace(0, b, int(np.ceil(abs(o * b) / 0.12)), endpoint=False)
                )
            )
        )
    z = np.concatenate(parts)
    z = np.roll(
        z, -np.argmin(abs(z - (starts[longest] + direc[longest] * leg[longest] / 2)))
    )
    z = (z - z[0]) / direc[longest]
    return z


def primitive(names, profiles, rng, t):
    length = profiles["line2"]["length"]
    radius = profiles["circle"]["length"] / (2 * np.pi)
    if names == ("circle",):
        theta = np.linspace(0, 2 * np.pi, 2440, endpoint=False)
        ratio = 1.04 + 0.29 * t
        z = radius * (ratio * np.cos(theta) + 1j * np.sin(theta) / ratio)
        return (z - z[0]) * (-1j)
    if names == ("L",):
        # Compact single indentation on a smooth closed loop.
        theta = np.linspace(0, 2 * np.pi, 260, endpoint=False)
        z = np.exp(1j * theta) * (
            1
            + 0.20 * np.cos(3 * theta) * (0.55 + 0.45 * np.cos(theta))
            + 0.055 * t * np.sin(2 * theta)
        )
        z *= profiles["L"]["length"] * (1.24 - 0.15 * t) / abs(np.roll(z, -1) - z).sum()
        z = np.roll(z, -115)
        return (z - z[0]) * np.exp(-1j * np.angle(z[1] - z[0]))
    if "circle" in names and "L" in names:
        a = rng.uniform(52, 67)
        recipe = (
            3,
            [
                23.0,
                (a, radius * (0.39 - 0.14 * t), "arc"),
                4.0,
                (120 - a, 3.8 - 2 * t, "arc"),
            ],
        )
    elif "circle" in names:
        recipe = (
            2,
            [length * rng.uniform(0.95, 1.05), (180, radius * (0.62 - 0.3 * t), "arc")],
        )
    elif "L" in names:
        recipe = (
            2,
            [
                length * rng.uniform(0.9, 1.02),
                (90, 3.4 - 1.65 * t, "arc"),
                5.0,
                (-80, 3.1 - t, "arc"),
                7.0,
                (170, 3.7 - 1.6 * t, "arc"),
            ],
        )
    else:
        recipe = 2, [length * rng.uniform(0.98, 1.035), (180, 5.8 - 3.9 * t, "arc")]
    paths = circuit("primitive", rng, t, 1.75, design=recipe)
    if paths is not None:
        return paths[0] @ np.array([1, 1j])


def choose(names, profiles, seed):
    rng = np.random.default_rng(seed)
    d = target(names, profiles)
    pool = []
    for i in range(9500 if d else 20):
        t = rng.random() if d else i / 19
        z = arc_loop(rng, names, d, t) if d else primitive(names, profiles, rng, t)
        if z is None:
            continue
        avg = d["width"] if d else np.mean([profiles[k]["width"] or 2.4 for k in names])
        if names == ("L",):
            avg = 1.39
        span = 0.45 if avg > 2 else 0.22
        width = np.clip(avg + span * (0.5 - t), 1.28, 2.84)
        paths = walls(z, width)
        if paths is None:
            continue
        points = paths[0]
        src = characteristics.Source(
            Path("trial.yaml"), points, Path("/dev/null"), "trial", True
        )
        g = characterize(points, "trial", "trial")
        stats, _ = difficulty.analyze(src, g)
        score = 0.85 * stats["difficulty"]["overall"] + 15 * (12 - width / 0.27) / 10
        f = g["features"]
        error = 0.0
        if d:
            error = (
                abs(f["straight"]["percentage"] - d["straight"]) / 4
                + abs(
                    g["global_metrics"]["absolute_heading_change_rad"] / d["heading"]
                    - 1
                )
                * 10
            )
            error += sum(
                abs(f[k]["count"] - d[k]) * 0.65
                for k in ("hairpin", "sweeper", "chicane", "s_curve")
            )
            error += abs(g["global_metrics"]["rms_curvature_inv_m"] / d["rms"] - 1) * 3
        pool.append((score, error, i, paths))
        if d and len(pool) >= (16 if {"L", "circle"}.intersection(names) else 11):
            break
    if len(pool) < 3:
        raise ValueError((names, len(pool)))
    pool.sort(key=lambda x: x[0])
    if d:
        best = min(
            combinations(pool, 3),
            key=lambda trio: (
                sum(x[1] for x in trio)
                + sum(1.6 * max(0, 2.5 - (b[0] - a[0])) for a, b in pairwise(trio))
            ),
        )
    else:
        best = [pool[0], pool[len(pool) // 2], pool[-1]]
    return best, d


def build(task):
    # A valid polygon can still pinch down to a single pixel in the occupancy grid.
    for retry in range(4):
        try:
            return export_family(task, retry)
        except ValueError as exc:
            if retry == 3 or str(exc) not in (
                "Invalid track topology",
                "Disconnected driving surface",
            ):
                raise


def export_family(task, retry):
    root, names, profiles = task
    family = "_".join(names)
    seed = int(hashlib.sha256(family.encode()).hexdigest()[:8], 16) + retry
    choices, d = choose(names, profiles, seed)
    print("selected", family, [round(float(x[0]), 2) for x in choices], flush=True)
    for level, (_, error, attempt, paths) in enumerate(choices, 1):
        name = f"{family}_{level:02}"
        folder = root / ("singles" if len(names) == 1 else "pairs") / family
        lap = LinearRing(paths[0]).length
        info = {
            "source": "procedural",
            "references": names,
            "seed": seed,
            "attempt": attempt,
            "start_m": 0.0,
            "end_m": lap,
            "target": d,
        }
        width = np.linalg.norm(paths[1][0] - paths[2][0])
        export(
            folder,
            name,
            paths,
            [info],
            advanced=True,
            grid_offset=min(0.48, width / 2 - 0.395),
        )
        clean_raster(folder / name / name)
    print("done", family, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps", type=Path, default=BASE.parent / "marl_race/maps")
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--workers", type=int, default=9)
    parser.add_argument("families", nargs="*")
    args = parser.parse_args()
    profiles = inventory(args.maps)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "references.json").write_text(json.dumps(profiles, indent=2) + "\n")
    failed = []
    with ProcessPoolExecutor(args.workers) as ex:
        jobs = {
            ex.submit(build, (args.output, names, profiles)): names
            for names in families(profiles)
            if not args.families or "_".join(names) in args.families
        }
        for job in as_completed(jobs):
            if job.exception():
                failed.append(jobs[job])
                print("FAILED", jobs[job], job.exception(), flush=True)
    if failed:
        raise RuntimeError(failed)


if __name__ == "__main__":
    main()
