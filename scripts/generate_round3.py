"""Select asymmetric skill circuits against a measured behavioral inventory."""

import argparse
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from generate_curriculum import circuit, clean_raster, export, integrate
from generate_rounds import measure
from skill_inventory import BASE, PAIRS, SPLITS, extract, near, read, report

SPECIAL = {
    "constant_radius": "S",
    "variable_radius": "S",
    "sustained_cornering": "S",
    "high_speed_sweeper": "S",
    "hairpin": "T",
    "extended_hairpin": "T",
    "decreasing_radius": "T",
    "chicane": "R",
    "s_curve": "R",
    "rapid_reversal": "R",
}
LONG = {
    "long_straight_T": "T",
    "short_straight_T": "RT",
    "S_heavy_braking": "ST",
    "short_TT": "TT",
    "R_braking": "RT",
    "T_sustained": "TS",
    "interrupted_acceleration": "R",
    "braking_R": "R",
}
TASKS = (
    [
        ("3A", tag)
        for tag in list(SPECIAL)
        + ["sustained_cornering", "hairpin", "extended_hairpin", "chicane", "s_curve"]
    ]
    + [("3B", pair) for pair in PAIRS * 2]
    + [("3C", tag) for tag in LONG]
    + [("3D", "mixed")] * 10
)


def recipe(rng, focus, winding, first, *, expansion=False):
    """Unequal sectors. Close position by adjusting only their leading straights."""
    sign = 1 if winding == "ccw" else -1
    u = rng.uniform
    target = SPECIAL.get(focus, LONG.get(focus, focus))
    if target == "mixed":
        target = rng.choice(["TR", "RT", "ST", "TS", "SR", "RS"])
    choices = [
        target,
        rng.choice(["S", "RS", "SR", "SS", "ST"]),
        rng.choice(["T", "TR", "RT", "R", "TS", "TT"]),
    ]
    if focus == "mixed":
        choices[1:] = [rng.choice(["RS", "SR"]), rng.choice(["T", "TR", "RT"])]
    for _ in range(rng.choice([0, 0, 1, 1, 2])):
        choices.append(rng.choice(["T", "TR", "RT", "R", "S", "RS", "ST", "TT"]))
    if expansion:
        # Include opposing bends while varying the secondary sector mix.
        choices[1:] = rng.choice(
            ["TR", "RT", "SR", "RS", "RR", "T", "S"], len(choices) - 1
        ).tolist()
    turns = u(0.8, 1.2, len(choices))
    turns *= 360 / turns.sum()
    sectors = []
    for index, (pattern, turn) in enumerate(zip(choices, turns)):
        tag = focus if index == 0 else ""
        parts = []

        def arc(angle, r, shape="arc", parts=parts):
            parts.append((float(angle * sign), float(r), shape))

        for j, key in enumerate(pattern):
            if j and expansion and pattern in ("SS", "TT"):
                parts.append(u(2.1, 3.6) if pattern == "SS" else u(3.7, 4.15))
            elif j:
                parts.append(
                    u(4.3, 7)
                    if tag in ("short_TT", "short_straight_T")
                    else u(3.6, 7)
                    if rng.random() < 0.55
                    else u(7, 15.5)
                )
            if key == "R":
                if tag == "braking_R":
                    arc(28, u(2.1, 2.7))
                    parts.append(u(5, 9))
                angle = u(40, 69)
                r = u(4.8, 5.6) if tag == "s_curve" else u(1.95, 3.1)
                direction = (
                    (1 if first == "left" else -1) * sign
                    if first != "random"
                    else rng.choice([-1, 1])
                )
                arc(direction * angle, r)
                parts.append(u(0.65, 1.85))
                arc(-direction * angle, r * u(0.91, 1.11))
            if key == "T":
                angle = u(192, 205) if tag == "extended_hairpin" else u(151, 182)
                if pattern == "TT" and j:
                    angle = -angle
                if tag == "decreasing_radius":
                    arc(angle, u(1.95, 3.05), tag)
                else:
                    arc(angle, u(1.95, 4.75))
            if key == "S":
                angle = (
                    -u(58, 76)
                    if tag == "T_sustained"
                    else -u(40, 67)
                    if "T" in pattern
                    else u(47, 78)
                    if pattern == "SS"
                    else turn
                )
                if tag == "variable_radius":
                    arc(angle, u(5.9, 7.1), "increasing_radius")
                else:
                    arc(angle, u(9.1, 11.5) if tag == "high_speed_sweeper" else u(6.4, 10.9))
        remainder = turn - sum(p[0] * sign for p in parts if isinstance(p, tuple))
        if abs(remainder) > 1:
            parts.append(u(5, 12))
            arc(remainder, u(2.3, 5.1))
        elif remainder:
            deg, r, shape = parts[-1]
            parts[-1] = (deg + sign * remainder, r, shape)
        sectors.append(parts)
    # Unit straight directions span R². The positive null vector controls lap size.
    angles = np.radians(np.r_[0, np.cumsum(turns[:-1])]) * sign
    basis = np.stack((np.cos(angles), np.sin(angles)))
    delta = integrate([p for sector in sectors for p in sector], 0.085)[0].sum()
    runs = np.linalg.lstsq(basis, [-delta.real, -delta.imag], rcond=None)[0]
    # Side lengths of the polygon circumscribing a unit circle.
    half = np.tan(np.radians(turns) / 2)
    free = half + np.roll(half, 1)
    grid = u(19, 54) if expansion else u(20, 38)
    runs += free * np.max((grid - runs) / free)
    parts = []
    for run, sector in zip(runs, sectors):
        parts.extend([float(run), *sector])
    return parts


def qualifies(focus, m, g, d):
    rows = m["sections"]
    if focus in SPECIAL:
        key = SPECIAL[focus]
        direction = "left" if key == "R" else "right"
        for s in rows:
            if s["skill"] != key or s["direction"] != direction:
                continue
            if focus in ("constant_radius", "variable_radius", "high_speed_sweeper") and not any(
                t == "sweeper" for t, _ in s["sources"]
            ):
                continue
            if any(t == focus for t, _ in s["sources"]):
                return True
            if any(
                a["type"] == focus
                and (a["start_m"] - s["start_m"] + 0.2) % m["length_m"] < s["length_m"] + 0.2
                for a in d["annotations"]
            ):
                return True
        return False
    if focus in PAIRS:
        return focus in near(m)
    if focus == "mixed":
        counts = Counter(s["skill"] for s in rows)
        return (
            counts["A"] >= 2
            and counts["B"] >= 2
            and all(counts[k] for k in "STR")
            and len(near(m)) >= 2
            and {s["direction"] for s in rows if s["direction"]} == {"left", "right"}
        )
    if focus == "short_TT":
        return any(t["pair"] == "TT" and 0 <= t["gap"] <= 6 for t in m["links"])
    if focus == "T_sustained":
        return any(
            t["pair"] == "TS"
            and 0 <= t["gap"] <= 15
            and any(k == "sustained_cornering" for k, _ in rows[t["second"]]["sources"])
            for t in m["links"]
        )
    if focus == "interrupted_acceleration":
        return any(a["type"] == focus for a in d["annotations"])
    if "straight" in focus:
        return any(
            a["type"] == "straight"
            and (a["length_m"] >= 30 if focus.startswith("long") else 3 <= a["length_m"] <= 12)
            and any(s["skill"] == "T" and abs(a["end_m"] - s["start_m"]) < 0.25 for s in rows)
            for a in g["segments"]
        )
    x, y = {"S_heavy_braking": "SB", "R_braking": "RB", "braking_R": "BR"}[focus]
    for i, a in enumerate(rows):
        if a["skill"] != x:
            continue
        for b in rows[i + 1 :] + rows[:i]:
            if (
                b["skill"] == y
                and any(t == "heavy_braking_zone" for t, _ in (a if x == "B" else b)["sources"])
                and (b["start_m"] - a["end_m"]) % m["length_m"] <= 15
            ):
                return True
            if b["direction"]:
                break
    return False


def trial(args):
    slot, seed, winding, first = args
    group, focus = TASKS[slot]
    rng = np.random.default_rng(seed)
    if winding == "auto":
        winding = (
            "ccw" if group == "3B" and slot >= 24 and focus in ("TT", "ST", "TS", "RR") else "cw"
        )
    if winding == "random":
        winding = str(rng.choice(["cw", "ccw"]))
    width = rng.uniform(1.82, 2.98)
    parts = recipe(rng, focus, winding, first)

    paths = circuit(focus, None, None, width, design=(1, parts))
    if paths is None:
        return "layout"
    g, d, c = measure(paths, [0], [width])
    m = extract(g, d, c)
    if not qualifies(focus, m, g, d):
        return "classification"
    return dict(
        m, group=group, focus=focus, seed=seed, winding=winding, width=width, parts=parts, slot=slot
    )


def candidates(pool, seed, attempts, winding, first):
    jobs = [
        (i, seed + i * 10000 + j, winding, first)
        for i in range(len(TASKS))
        for j in range(attempts)
    ]
    return list(pool.map(trial, jobs))


def signature(points):
    from map_editor.services.dataset_diversity import normalized_shape

    shape = normalized_shape(points)
    z = np.fft.ifft(shape[0])
    edges = np.roll(z, -1) - z
    turns = np.angle(edges * np.roll(edges, 1).conj())
    return shape, np.fft.fft([turns, turns[::-1]]) / np.linalg.norm(turns)


def reference_signatures(root, *, original_only=False):
    # Compatibility aliases can refer to folders already nested inside maps/.
    paths = sorted(
        {
            p.resolve()
            for folder in ("maps_skills", "maps_generated", "maps")
            for p in (root / folder).rglob("*_centerline.csv")
        }
    )
    if original_only:
        installed = {(root / "maps_skills" / group).resolve() for group in ("round3", "round4")}
        paths = [p for p in paths if p.parent.parent not in installed]
    return [signature(np.loadtxt(p, delimiter=",", skiprows=1, usecols=(0, 1))) for p in paths]


def compare(sig, bank):
    # The research cyclic shape metric plus normalized signed turn profiles.
    from map_editor.services.dataset_diversity import shape_distance

    shapes, turns = map(np.stack, zip(*bank))

    def correlation(x, stack):
        return np.abs(np.fft.ifft(x[0] * stack.conj())).max(axis=(1, 2))

    nearest = correlation(sig[0], shapes).argmax()
    return {
        "shape_distance": shape_distance(sig[0], shapes[nearest]),
        "turn_correlation": float(correlation(sig[1], turns).max()),
    }


def coverage(maps):
    counts = Counter()
    for m in maps:
        counts.update(near(m))
        counts.update(sorted({(t["pair"], t["band"]) for t in m["links"] if 0 <= t["gap"] <= 15}))
        for s in m["sections"]:
            if s["direction"]:
                k = (s["skill"], s["direction"])
                counts[k] += 1
                counts[k + (int(s["difficulty"] // 10),)] += 1
    return counts


def gain(m, c, target, minimum):
    extra = coverage([m])
    score = 0
    for k in "STR":

        def deficit(counts, k=k):
            left, right = [counts[k, d] for d in ("left", "right")]
            return max(0, minimum * (left + right) - min(left, right))

        score += 2 * (deficit(c) - deficit(c + extra))
    for p in sorted(near(m)):
        score += 4 * (c[p] < target) + max(0, 1 - c[p] / target)
    score += sum(
        0.6 / (1 + c[k]) for k in extra if isinstance(k, tuple) and (len(k) == 3 or k[0] in PAIRS)
    )
    return score


def replay(m):
    parts = [tuple(p) if isinstance(p, list) else p for p in m["parts"]]
    return circuit(m["focus"], None, None, m["width"], design=(1, parts))


def select(out, baseline, bank, args):
    rejected = Counter(t for t in out if isinstance(t, str))
    rejected["duplicate"] = 0
    selected = []
    counts = {s: coverage([m for m in baseline if m["split"] == s]) for s in SPLITS}
    remaining = dict(zip(SPLITS, args.sizes))
    for slot, task in enumerate(TASKS):
        options = []
        for m in out:
            if isinstance(m, str) or m["slot"] != slot:
                continue
            for split, target in zip(SPLITS, args.targets):
                if not remaining[split] or any(
                    p in args.reserve and split != "final_test" for p in near(m)
                ):
                    continue
                score = gain(m, counts[split], target, args.minimum)
                score += 2 * remaining[split] / sum(remaining.values())
                options.append((score, m, split))
        seen = set()
        for _, m, split in sorted(options, key=lambda x: -x[0]):
            if m["seed"] in seen:
                continue
            seen.add(m["seed"])
            sig = signature(replay(m)[0])
            stats = compare(sig, bank)
            if stats["shape_distance"] < 0.055 or stats["turn_correlation"] > 0.955:
                rejected["duplicate"] += 1
                continue
            bank.append(sig)
            m.update(split=split, id=f"pilot_{m['group']}_{slot + 1:02}", similarity=stats)
            selected.append(m)
            counts[split].update(coverage([m]))
            remaining[split] -= 1
            break
        else:
            print("Unfilled", slot, task, flush=True)
    rejected["not_selected"] = len(out) - len(selected) - sum(rejected.values())
    return selected, rejected


def publish(job):
    root, reference, m = job
    from audit_curriculum import check

    name = m["id"]
    path = root / name / (name + ".yaml")
    info = {k: m[k] for k in ("seed", "slot", "group", "focus", "width", "winding", "parts")}
    origin = m.get("origin", "round3")
    info.update(source=origin, start_m=0.0, end_m=m["length_m"])
    paths = replay(m)
    export(root, name, paths, [info], advanced=True)
    clean_raster(path.with_suffix(""))
    measured = read(path)
    g, d = [
        json.loads(path.with_name(name + "_" + k + ".json").read_text())
        for k in ("characteristics", "difficulty")
    ]
    assert qualifies(m["focus"], measured, g, d), name
    assert measured["winding"] == m["winding"] and measured["links"] == m["links"]
    assert [(s["skill"], s["direction"]) for s in measured["sections"]] == [
        (s["skill"], s["direction"]) for s in m["sections"]
    ]
    checks = check(path, reference)
    checks["bundle"] = str(path.relative_to(root))
    measured.update(map=checks["bundle"], origin=origin, source=f"{origin}/{m['seed']}")
    return dict(m, **measured), checks


def results(baseline, maps, targets, minimum):
    data = {
        "existing": report(baseline),
        "pilot": report(maps),
        "combined": report(baseline + maps),
    }
    for split, target in zip(SPLITS, targets):
        current = data["combined"][split]
        added = data["pilot"][split]
        current["pair_shortfalls"] = {
            p: target - current[p]["maps"] for p in PAIRS if current[p]["maps"] < target
        }
        for key in "STR":
            row = current[key]
            side = min(("left", "right"), key=row.get)
            gap = max(0, minimum * row["count"] - row[side])
            gain = added[key][side] - minimum * added[key]["count"]
            row["minority"] = side
            row["minimum_pure_additions"] = int(np.ceil(gap / (1 - minimum)))
            row["estimated_maps_at_pilot_yield"] = (
                0 if not gap else int(np.ceil(gap * added["count"] / gain)) if gain > 0 else None
            )
    return data


def main():
    from skill_browser import render

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=BASE / "generated_maps/round3")
    parser.add_argument(
        "--inventory", type=Path, default=BASE / "generated_maps/round3_inventory.json"
    )
    parser.add_argument("--reference", type=Path, default=BASE.parent / "marl_race")
    parser.add_argument(
        "--replay", action="store_true", help="Rebuild the pilot using only pre-Round 3 references"
    )
    parser.add_argument("--seed", type=int, default=3100000)
    parser.add_argument("--attempts", type=int, default=20)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--winding", choices=["cw", "ccw", "random", "auto"], default="auto")
    parser.add_argument(
        "--first",
        choices=["left", "right", "random"],
        default="random",
        help="First bend of reversal motifs",
    )
    parser.add_argument("--sizes", nargs=3, type=int, default=[35, 8, 8])
    parser.add_argument("--targets", nargs=3, type=int, default=[12, 3, 3])
    parser.add_argument(
        "--minimum", type=float, default=0.45, help="Minimum fraction for either direction"
    )
    parser.add_argument(
        "--reserve",
        nargs="*",
        choices=PAIRS,
        default=[],
        help="Restrict new maps with these close pairs to final_test",
    )
    args = parser.parse_args()
    if (
        not 0 < args.minimum <= 0.5
        or min(args.targets) <= 0
        or min(args.sizes) < 0
        or not 1 <= args.attempts <= 10000
    ):
        parser.error("Invalid coverage objectives or attempt budget")
    start = time.monotonic()
    baseline = json.loads(args.inventory.read_text())["maps"]
    if len({m["source"] for m in baseline}) != len(baseline) or any(
        m["split"] not in SPLITS for m in baseline
    ):
        parser.error("Expected distinct lineages with known split assignments")
    root = args.root
    root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        out = candidates(pool, args.seed, args.attempts, args.winding, args.first)
        bank = reference_signatures(args.reference, original_only=args.replay)
        references = len(bank)
        selected, rejected = select(out, baseline, bank, args)
        print(len(selected), rejected, flush=True)
        maps, validation = [], []
        for m, check in pool.map(publish, [(root, args.reference, m) for m in selected]):
            maps.append(m)
            validation.append(check)
            print(m["id"], flush=True)

    def save(name, data):
        (root / (name + ".json")).write_text(
            json.dumps(data, indent=2, allow_nan=False, default=str) + "\n"
        )

    assert len({m["source"] for m in baseline + maps}) == len(baseline) + len(maps)
    save("validation", validation)
    save("inventory", maps)
    save("coverage", results(baseline, maps, args.targets, args.minimum))
    rows = []
    for i, m in enumerate(sorted(maps, key=lambda m: m["difficulty"]), 1):
        rows.append(
            dict(
                rank=i,
                **{
                    k: m[k]
                    for k in (
                        "id",
                        "group",
                        "origin",
                        "focus",
                        "split",
                        "map",
                        "seed",
                        "winding",
                        "length_m",
                        "difficulty",
                        "sha256",
                        "similarity",
                    )
                },
            )
        )
    render(
        root,
        rows,
        {"3A": "Directional", "3B": "Ordered pairs", "3C": "Longitudinal", "3D": "Composites"},
    )
    save(
        "manifest",
        {
            "config": vars(args),
            "references": references,
            "attempted": len(out),
            "rejected": rejected,
            "accepted": len(maps),
            "unfilled": [
                (i, t) for i, t in enumerate(TASKS) if not any(m["slot"] == i for m in maps)
            ],
            "bytes_before_manifest": sum(p.stat().st_size for p in root.rglob("*") if p.is_file()),
            "seconds": time.monotonic() - start,
            "maps": rows,
        },
    )


if __name__ == "__main__":
    main()
