"""Fill measured directional deficits remaining after the Round 3 pilot."""

import argparse
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from generate_round3 import (
    BASE,
    PAIRS,
    SPLITS,
    compare,
    coverage,
    extract,
    measure,
    near,
    publish,
    recipe,
    reference_signatures,
    replay,
    results,
    signature,
)
from skill_browser import render


def candidate(seed):
    rng = np.random.default_rng(seed)
    focus = PAIRS[seed % len(PAIRS)]
    width = rng.uniform(1.84, 3.05)
    parts = recipe(rng, focus, "cw", "left", expansion=True)
    m = {
        "seed": seed,
        "parts": parts,
        "width": width,
        "focus": focus,
        "winding": "cw",
        "origin": "round4",
        "group": "4",
    }
    paths = replay(m)
    if paths is None:
        return "geometry"
    m.update(extract(*measure(paths, [0], [width])))
    if focus not in near(m):
        return "classification"
    return m


def gaps(counts, minimum):
    # Track both sides so incidental sections cannot silently undo balance.
    return {
        (k, d): max(0, minimum * (counts[k, "left"] + counts[k, "right"]) - counts[k, d])
        for k in "STR"
        for d in ("left", "right")
    }


def valid_raster(paths):
    """Apply the same topology check before assigning a split or spending coverage."""
    from combine_originals import corridor_raster
    from generate_profile_round import clean_pixels

    _, _, pixels, width, height, _, _ = corridor_raster(paths)
    try:
        clean_pixels(pixels, width, height)
    except ValueError as exc:
        if str(exc) in ("Invalid track topology", "Disconnected driving surface"):
            return False
        raise
    return True


def select(out, baseline, bank, minimum, limit):
    rejected = Counter(x for x in out if isinstance(x, str))
    selected = []
    candidates = [(m, coverage([m])) for m in out if isinstance(m, dict)]
    counts = {s: coverage([m for m in baseline if m["split"] == s]) for s in SPLITS}
    while candidates and len(selected) < limit:
        deficits = {s: sum(gaps(c, minimum).values()) for s, c in counts.items()}
        split = max(deficits, key=deficits.get)
        if deficits[split] < 1e-8:
            break
        c = counts[split]

        def score(item, c=c, deficit=deficits[split]):
            m, extra = item
            change = deficit - sum(gaps(c + extra, minimum).values())
            if change <= 1e-8:
                return -1
            bonus = sum(
                1 / (1 + c[key]) for key in extra if isinstance(key, tuple) and len(key) == 3
            )
            short = sum(1 / (1 + c[p, "0-3"]) for p in PAIRS if extra[p, "0-3"])
            return change + 0.12 * bonus + 0.65 * short + 0.35 / (1 + c["focus", m["focus"]])

        index = max(range(len(candidates)), key=lambda i: score(candidates[i]))
        m, extra = candidates.pop(index)
        if score((m, extra)) < 0:
            break
        paths = replay(m)
        if not valid_raster(paths):
            rejected["raster"] += 1
            continue
        sig = signature(paths[0])
        stats = compare(sig, bank)
        if stats["shape_distance"] < 0.055 or stats["turn_correlation"] > 0.955:
            rejected["duplicate"] += 1
            continue
        bank.append(sig)
        m.update(
            split=split, id=f"round4_{len(selected) + 1:03}", slot=len(selected), similarity=stats
        )
        selected.append(m)
        c.update(extra)
        c["focus", m["focus"]] += 1
    rejected["not_selected"] = len(out) - len(selected) - sum(rejected.values())
    return selected, rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    data = BASE / "generated_maps"
    parser.add_argument("--root", type=Path, default=data / "round4")
    parser.add_argument("--reference", type=Path, default=BASE.parent / "marl_race")
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Rebuild the original selection without counting the installed rounds as competing layouts",
    )
    parser.add_argument("--seed", type=int, default=4200000)
    parser.add_argument("--attempts", type=int, default=1080)
    parser.add_argument("--limit", type=int, default=150)
    parser.add_argument("--minimum", type=float, default=0.45)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if not 0 < args.minimum <= 0.5 or min(args.attempts, args.limit, args.workers) <= 0:
        parser.error("Expected positive budgets and a directional minimum up to 0.5")
    start = time.monotonic()
    root = args.root
    baseline = json.loads((data / "round3_inventory.json").read_text())["maps"]
    pilot = json.loads((data / "round3/inventory.json").read_text())
    baseline += pilot
    root.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(args.workers) as pool:
        out = list(pool.map(candidate, range(args.seed, args.seed + args.attempts)))
        bank = reference_signatures(args.reference, original_only=args.replay)
        bank.extend(signature(replay(m)[0]) for m in pilot)
        selected, rejected = select(out, baseline, bank, args.minimum, args.limit)
        print(len(selected), rejected, flush=True)
        maps, checks = [], []
        for m, check in pool.map(publish, [(root, args.reference, m) for m in selected]):
            maps.append(m)
            checks.append(check)
            print(m["id"], flush=True)
    summary = results(baseline, maps, [12, 3, 3], args.minimum)
    summary["round4"] = summary.pop("pilot")
    rows = [
        dict(
            rank=i,
            **{
                k: m[k]
                for k in (
                    "id",
                    "map",
                    "split",
                    "group",
                    "focus",
                    "origin",
                    "difficulty",
                    "length_m",
                    "seed",
                    "sha256",
                    "winding",
                    "similarity",
                )
            },
        )
        for i, m in enumerate(sorted(maps, key=lambda m: m["difficulty"]), 1)
    ]
    render(root, rows, {"4": "Round 4"})
    manifest = {
        "config": vars(args),
        "attempted": len(out),
        "accepted": len(rows),
        "rejected": rejected,
        "seconds": time.monotonic() - start,
        "maps": rows,
    }
    for name, value in [
        ("inventory", maps),
        ("validation", checks),
        ("coverage", summary),
        ("manifest", manifest),
    ]:
        (root / f"{name}.json").write_text(
            json.dumps(value, indent=2, allow_nan=False, default=str) + "\n"
        )


if __name__ == "__main__":
    main()
