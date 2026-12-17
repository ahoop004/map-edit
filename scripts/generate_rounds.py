"""Generate advanced specialist, composite and F110 practice series."""

import argparse
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from generate_curriculum import candidate, circuit, clean_raster, export, inner_offset, motif, walls
from scipy.ndimage import gaussian_filter1d

from map_editor.services import characteristics, difficulty
from map_editor.services.advanced_demand import (
    CORNERS,
    PAIRS,
    TRANSITIONS,
    WIDTHS,
    augment,
)
from map_editor.services.track_characterization import characterize

ROUNDS = {
    "2A": TRANSITIONS,
    "2B": CORNERS,
    "2C": WIDTHS,
    "2D": PAIRS,
    "2E": ("advanced_composite",),
    "2F": ("advanced_f110",),
}
SERIES = sum(ROUNDS.values(), ())
ROOT = Path("generated_maps/rounds_2")


def design(tag, rng, t):
    n = int(rng.choice([2, 3, 4]))
    turn = 360 / n
    run = rng.uniform(23, 28) + 18 * (1 - t)
    r = 4.5 - 2.5 * t
    gap = rng.uniform(2.2, 3.5)

    def arc(a, radius=r, shape="arc"):
        return a, radius, shape

    def chicane():
        a = rng.uniform(45, 62)
        return [arc(-a, 2.95 - t), 1.8, arc(a, 2.95 - t)]

    if tag == "advanced_composite":
        return motif("composite", rng, t)
    if tag == "straight_to_hairpin" or tag == "hairpin_to_straight":
        return 2, [
            run + 10,
            arc(169),
            10.0,
            arc(11, 6),
        ] if tag == "straight_to_hairpin" else [run + 9, arc(13, 7), 8.0, arc(167)]
    if tag in ("straight_to_chicane", "chicane_to_hairpin"):
        return 2, [run, *chicane(), rng.uniform(5, 10), arc(180)]
    if tag == "sweeper_to_hairpin":
        return 2, [run, arc(-40, 8), 7.0, arc(170), 10.0, arc(50, 7)]
    if tag == "hairpin_to_sweeper":
        return 2, [run, arc(165), 7.0, arc(-43, 8), 9.0, arc(58, 5)]
    if tag == "hairpin_to_hairpin":
        return 2, [run, arc(180, r), 10.0, arc(-180, r + 0.2), 11.0, arc(180, r + 0.3)]
    if tag == "chicane_to_chicane":
        return n, [run, *chicane(), 6.0, *chicane(), 8.0, arc(turn)]
    if tag == "sweeper_to_chicane":
        return n, [run, arc(48, 8), 6.0, *chicane(), 7.0, arc(turn - 48)]
    if tag == "sweeper_to_opposing_sweeper":
        return n, [run, arc(-52, 9 - t), 5.0, arc(62, 8 - t), 7.0, arc(turn - 10)]
    if tag in ("linked_corners", "compound_turn"):
        return n, [run, arc(turn * 0.43), gap, arc(turn * 0.57, r + 0.6)]
    if tag in ("tightening_sequence", "opening_sequence"):
        radii = [r + 4, r + 1.5, r]
        if tag.startswith("opening"):
            radii.reverse()
        return n, [
            run,
            arc(48, radii[0]),
            4.0,
            arc(-50, radii[1]),
            4.0,
            arc(turn + 2, radii[2]),
        ]
    if tag in ("fast_to_slow", "slow_to_fast", "low_speed_hairpin"):
        return 2, [run, arc(180, 3.5 - 1.55 * t)]
    if tag in ("combined_braking_cornering", "late_apex"):
        return n, [run, arc(turn, r, "decreasing_radius")]
    if tag in ("combined_acceleration_cornering", "early_apex"):
        return n, [run, arc(turn, r, "increasing_radius")]
    if tag in ("steering_reversal", "limited_recovery", "high_steering_rate"):
        return n, [run, arc(-48, r), 1.8, arc(48, r), 6.0, arc(turn)]
    if tag == "interrupted_acceleration":
        return n, [run, arc(-55, 2.8 - t), 5.5, arc(55, 2.8 - t), 7.0, arc(turn)]
    if tag == "rhythm_change":
        return n, [run, arc(-50), 2.0, arc(50), 15.0, arc(turn)]
    if tag == "sustained_cornering":
        return 2, [run, arc(180, 9 - 4 * t)]
    if tag == "constant_radius":
        return n, [run, arc(turn, r + 1)]
    if tag == "triple_apex":
        return 2, [run, arc(180, 4.5 - 1.5 * t, "triple_apex")]
    if tag == "extended_hairpin":
        return 2, [run, arc(198), 12.0, arc(-18, 6)]
    if tag == "shallow_bend":
        return n, [run, arc(-21, 8), 7.0, arc(21, 8), 8.0, arc(turn)]
    if tag == "high_speed_sweeper":
        return n, [run, arc(50, 10 - t), 7.0, arc(turn - 50)]
    if tag == "variable_radius":
        return n, [run, arc(turn, r, "double_apex")]
    if tag in ("abrupt_entry", "abrupt_exit"):
        return n, [run, arc(turn, 3.4 - 1.5 * t)]
    if tag in WIDTHS:
        return n, [
            run + 6,
            arc(
                turn,
                6.3 - 2.2 * t if tag == "mid_corner_constriction" else 4.1 - 2.15 * t,
            ),
        ]
    raise ValueError(tag)


def layout(tag, rng, t, style):
    if tag == "advanced_f110":
        paths = candidate(rng, style == "Shanghai")
        if paths is None:
            return
    else:
        recipe = design(tag, rng, t)
        paths = circuit(tag, rng, t, 1.88, design=recipe)
        if paths is None:
            return
    z = paths[0] @ np.array([1, 1j])
    length = abs(np.roll(z, -1) - z)
    s = np.r_[0.0, np.cumsum(length)[:-1]]
    lap = length.sum()
    if tag in WIDTHS:
        n, elements = recipe
        period = lap / n
        # Locate the turn in each repeated sector relative to the middle of the grid straight.
        pos = (s % period) - period / 2
        half = (period - elements[0]) / 2
        shift = {
            "narrow_entry": -half,
            "narrow_exit": half,
            "mid_corner_constriction": 2.5,
        }.get(tag, 0.0)
        radius = 4 if tag != "mid_corner_constriction" else 2.6
        trough = np.clip((radius + 2.8 - abs(pos - shift)) / 3.8, 0, 1)
        wide = 2.99 - 0.21 * t
        width = wide - (wide - (1.54 - 0.45 * t)) * trough
        if tag in (
            "passing_zone",
            "wide_section",
            "side_by_side_clearance",
            "expansion",
        ):
            width = (
                1.55
                - 0.32 * t
                + (wide - 1.55 + 0.32 * t) * np.clip((abs(pos) - half + 1) / 5, 0, 1)
            )
        width = gaussian_filter1d(width, 0.48 * len(s) / lap, mode="wrap")
    elif tag.startswith("advanced"):
        phase = 2 * np.pi * int(rng.integers(4, 9)) * s / lap
        width = 2.72 - 0.69 * t + 0.22 * np.sin(phase) + 0.12 * np.sin(2 * phase)
        width = np.maximum(width, 1.93)
    else:
        width = np.full(len(z), 2.85 - 0.93 * t)
    actual = walls(z, float(width.min())) if np.ptp(width) == 0 else variable(z, width)
    if actual is not None:
        return actual, s, width


def variable(z, width):
    from generate_profile_round import xy
    from shapely.geometry import LinearRing, Polygon

    dz = np.roll(z, -1) - np.roll(z, 1)
    offset = 1j * width * dz / abs(dz) / 2
    offset = inner_offset(z, offset)
    center, inner, outer = xy(z), xy(z + offset), xy(z - offset)
    road = Polygon(outer, [inner])
    line = LinearRing(center)
    if (
        road.is_valid
        and line.is_simple
        and road.contains(line)
        and road.boundary.distance(line) > 0.51
    ):
        return center, inner, outer


def screen(tag, paths, s, width):
    g, d, c = measure(paths, s, width)
    counts = [a["type"] for a in d["annotations"]]
    if tag.startswith("advanced"):
        if len(set(counts)) < 16:
            return
    elif counts.count(tag) < 2:
        return
    return (
        0.85 * d["difficulty"]["overall"]
        + 15 * np.clip((12 - c["width_m"] / 0.27) / 10, 0, 1).mean()
    )


def measure(paths, s, width):
    src = characteristics.Source(
        Path("trial.yaml"), paths[0], Path("/dev/null"), "trial", True
    )
    g = characterize(paths[0], "trial", "trial")
    d, c = difficulty.analyze(src, g)
    c["width_m"] = np.interp(c["s_m"], s, width, period=d["length_m"])
    augment(d, c, g)
    return g, d, c


def choose(tag):
    seed = 82010 + SERIES.index(tag)
    rng = np.random.default_rng(seed)
    pool = []
    target = 20 if tag.startswith("advanced") else 5
    for i in range(30000 if tag == "advanced_f110" else 90):
        style = tag
        t = ((i * 7) % 19) / 18
        if tag == "advanced_f110":
            style = "Shanghai" if len(pool) % 2 == 0 else "Melbourne_Montreal"
            t = rng.random()
        trial = layout(tag, rng, t, style)
        if trial is None:
            continue
        score = screen(tag, *trial)
        if score is None:
            continue
        pool.append((score, i, trial[0], style))
        if len(pool) >= (48 if target == 20 else 15):
            break
    if len(pool) < target:
        raise ValueError((tag, len(pool)))
    pool.sort(key=lambda x: x[0])
    selected = []
    for goal in np.linspace(pool[0][0], pool[-1][0], target):
        best = min(range(len(pool)), key=lambda j: abs(pool[j][0] - goal))
        selected.append(pool.pop(best))
    selected.sort(key=lambda x: x[0])
    return seed, selected


def build(task):
    root, tag = task
    group = next(key for key, tags in ROUNDS.items() if tag in tags)
    seed, selected = choose(tag)
    print("selected", tag, [round(float(x[0]), 1) for x in selected], flush=True)
    for i, (_, attempt, paths, style) in enumerate(selected, 1):
        name = f"{tag}_{i:02}"
        base = root / group / tag / name
        lap = np.linalg.norm(
            np.diff(np.vstack((paths[0], paths[0][0])), axis=0), axis=1
        ).sum()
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
            advanced=True,
        )
        clean_raster(base / name)
    print("done", tag, flush=True)


def run(task):
    try:
        build(task)
    except (AssertionError, OSError, ValueError, RuntimeError, KeyError):
        print("FAILED", task[1], traceback.format_exc(), flush=True)
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT)
    parser.add_argument("--workers", type=int, default=7)
    parser.add_argument("series", nargs="*")
    args = parser.parse_args()
    tags = args.series or SERIES
    with ProcessPoolExecutor(args.workers) as executor:
        ok = list(executor.map(run, [(args.output, t) for t in tags]))
    if not all(ok):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
