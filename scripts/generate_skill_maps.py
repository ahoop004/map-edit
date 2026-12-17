"""Expand each specialist curriculum, the composites and all F110 reference families."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from generate_curriculum import circuit, clean_raster, export, motif, walls
from generate_f110_families import BASE, choose, families, inventory, primitive
from generate_rounds import layout, screen
from shapely.geometry import LinearRing

from map_editor.services.track_characterization import characterize

NEW = BASE / "generated_maps" / "skills_new"
FOCUS = {
    "speed": (
        "straight",
        "high_speed_section",
        "acceleration_zone",
        "shallow_bend",
        "slow_to_fast",
    ),
    "braking": (
        "heavy_braking_zone",
        "high_speed_entry",
        "fast_to_slow",
        "straight_to_hairpin",
        "combined_braking_cornering",
    ),
    "sweeper": (
        "sweeper",
        "high_speed_sweeper",
        "sustained_cornering",
        "constant_radius",
        "sweeper_to_opposing_sweeper",
    ),
    "hairpin": (
        "hairpin",
        "low_speed_hairpin",
        "extended_hairpin",
        "hairpin_to_hairpin",
        "low_speed_section",
    ),
    "chicane": (
        "chicane",
        "s_curve",
        "rapid_reversal",
        "steering_reversal",
        "chicane_to_chicane",
    ),
    "precision": (
        "narrow_entry",
        "narrow_exit",
        "mid_corner_constriction",
        "bottleneck",
        "constriction",
    ),
    "sequence": (
        "technical_sequence",
        "linked_corners",
        "tightening_sequence",
        "opening_sequence",
        "rhythm_change",
    ),
    "composite": ("advanced_composite",),
}
FIRST = {
    "straight",
    "high_speed_section",
    "acceleration_zone",
    "heavy_braking_zone",
    "high_speed_entry",
    "sweeper",
    "hairpin",
    "low_speed_section",
    "chicane",
    "s_curve",
    "rapid_reversal",
    "technical_sequence",
}


def tasks(profiles):
    for group, tags in FOCUS.items():
        count = 20 if group == "composite" else 10
        for i in range(count):
            yield (
                group,
                f"practice_{group}_{i + 1:02}",
                tags[i % len(tags)],
                (i + 0.5) / count,
            )
    for names in families(profiles):
        yield (
            "f110_single" if len(names) == 1 else "f110_blend",
            "practice_" + "_".join(names),
            names,
            0.74,
        )


def practice(tag, rng, t):
    for attempt in range(120):
        scale = (
            np.clip(t + rng.uniform(-0.12, 0.12), 0.02, 0.99)
            if attempt < 12
            else rng.random()
        )
        if tag in FIRST:
            width = 2.88 - 0.95 * scale
            n, parts = motif(tag, rng, scale)
            parts[0] *= rng.uniform(0.96, 1.17)
            paths = circuit(tag, rng, scale, width, design=(n, parts))
            if paths is None:
                continue
            points = paths[0]
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
            widths = np.full(len(points), width)
        else:
            trial = layout(tag, rng, scale, tag)
            if trial is None:
                continue
            paths, s, widths = trial
        if tag in ("straight", "sweeper", "hairpin", "chicane", "s_curve"):
            g = characterize(paths[0], "trial", "trial")
            if g["features"][tag]["count"] >= 2:
                return paths
        elif screen(tag, paths, s, widths) is not None:
            return paths
    raise ValueError(f"Insufficient target repetitions for {tag}")


def make(args):
    root, profiles, task = args
    group, name, focus, t = task
    base = root / group / name
    for retry in range(8):
        seed = int(hashlib.sha256(name.encode()).hexdigest()[:8], 16) + retry
        rng = np.random.default_rng(seed)
        info = {"source": "procedural", "group": group, "seed": seed, "start_m": 0.0}
        if isinstance(focus, tuple):
            info["references"] = focus
            if focus in [("circle",), ("L",)]:
                z = primitive(focus, profiles, rng, t)
                paths = walls(z, 1.34 if focus == ("L",) else 2.55)
            else:
                choices, target = choose(focus, profiles, seed)
                _, _, attempt, paths = choices[1]
                info.update(attempt=attempt, target=target)
        else:
            paths = practice(focus, rng, t)
            info["focus"] = focus
        if paths is None:
            continue
        info["end_m"] = LinearRing(paths[0]).length
        width = np.linalg.norm(paths[1][0] - paths[2][0])
        try:
            export(
                base.parent,
                name,
                paths,
                [info],
                advanced=True,
                grid_offset=min(0.48, width / 2 - 0.395),
            )
            clean_raster(base / name)
        except ValueError as exc:
            if str(exc) in ("Invalid track topology", "Disconnected driving surface"):
                continue
            raise
        if group in FOCUS:
            d = json.loads((base / f"{name}_difficulty.json").read_text())
            g = json.loads((base / f"{name}_characteristics.json").read_text())
            labels = [r["type"] for r in d["annotations"]]
            count = (
                g["features"][focus]["count"]
                if focus in g["features"]
                else labels.count(focus)
            )
            if group == "composite":
                if len(set(labels)) < 16:
                    continue
            elif count < 2:
                continue
        return name
    raise ValueError(f"No valid geometry for {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=NEW)
    parser.add_argument("--reference", type=Path, default=BASE.parent / "marl_race")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    profiles = inventory(args.reference / "maps")
    jobs = list(tasks(profiles))
    if set(args.names) - {t[1] for t in jobs}:
        parser.error("Unknown bundle")
    with ProcessPoolExecutor(args.workers) as pool:
        futures = {
            pool.submit(make, (args.root, profiles, t)): t[1]
            for t in jobs
            if not args.names or t[1] in args.names
        }
        failed = []
        for job in as_completed(futures):
            if job.exception():
                failed.append(futures[job])
                print("FAILED", futures[job], job.exception(), flush=True)
            else:
                print("done", job.result(), flush=True)
        if failed:
            raise RuntimeError(failed)


if __name__ == "__main__":
    main()
