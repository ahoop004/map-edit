"""Measure periodic behavioral sections on the common v2 sample grid."""

import argparse
import csv
import json
import sys
from bisect import bisect_left
from collections import Counter
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "src"))
from map_editor.services.advanced_demand import qualifying_bends

TAGS = {
    "A": "acceleration_zone slow_to_fast",
    "B": "heavy_braking_zone fast_to_slow",
    "S": "sweeper sustained_cornering",
    "T": "hairpin extended_hairpin low_speed_hairpin",
    "R": "chicane s_curve rapid_reversal",
}
TIGHT_OVERLAP = 0.8
PAIRS = [a + b for a in "STR" for b in "STR"]
SPLITS = ("train", "selection", "final_test")
BINS = ("overlap", "0-3", "3-6", "6-15", ">15")


def merged(records, step, n):
    # Lift seam-crossing intervals onto the next lap. Touching is not overlap.
    runs = sorted(
        (round(a["start_m"] / step), round(a["length_m"] / step), a["type"], a["id"])
        for a in records
    )
    groups = []
    for i, size, tag, idx in runs:
        if groups and i < groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], i + size)
            groups[-1][2].append((tag, idx))
        else:
            groups.append([i, i + size, [(tag, idx)]])
    while len(groups) > 1 and groups[-1][1] > groups[0][0] + n:
        _, end, sources = groups.pop(0)
        groups[-1][1] = max(groups[-1][1], end + n)
        groups[-1][2].extend(sources)
    return [(i, np.arange(i, min(end, i + n)) % n, sources) for i, end, sources in groups]


def extract(g, d, c):
    """Links index sections for both endpoints, including direction, peak difficulty
    and modeled entry/exit speeds (m/s). Distances and minimum widths are metres.
    """
    if (
        d["algorithm"] != "driving_demand.v2"
        or not d["closed"]
        or g["source_geometry_sha256"] != d["source_geometry_sha256"]
    ):
        raise ValueError("Expected matching closed v2 reports")
    k = c["curvature_inv_m"]
    ds, n = d["step_m"], len(k)
    bends = np.zeros(n)
    for run in qualifying_bends(k, ds):
        bends[run] = np.sign(k[run[0]])
    records = g["segments"] + d["annotations"]
    groups = {
        key: merged([r for r in records if r["type"] in tags.split()], ds, n)
        for key, tags in TAGS.items()
    }
    sections = []
    for key, runs in groups.items():
        for i, run, sources in runs:
            if key == "S" and any(
                len(np.intersect1d(run, t)) >= TIGHT_OVERLAP * min(len(t), len(run))
                for _, t, _ in groups["T"]
            ):
                continue
            peak = k[run[np.argmax(abs(k[run]))]]
            direction = None
            if key in "STR":
                first = bends[run][bends[run] != 0]
                if key == "R" and not len(first):
                    raise ValueError("Reversal without a qualifying v2 bend")
                sign = first[0] if key == "R" else peak
                direction = "left" if sign > 0 else "right"
            end = (i + len(run)) % n
            sections.append(
                {
                    "skill": key,
                    "sources": sources,
                    "start_m": i * ds,
                    "end_m": end * ds,
                    "length_m": len(run) * ds,
                    "direction": direction,
                    "peak_curvature": float(peak),
                    "difficulty": float(c["difficulty"][run].max()),
                    "entry": float(c["feasible_speed_mps"][i]),
                    "exit": float(c["feasible_speed_mps"][end]),
                    "width": float(c["width_m"][run].min()),
                }
            )
    sections.sort(key=lambda a: a["start_m"])
    corners = [i for i, s in enumerate(sections) if s["direction"]]
    links = []
    if len(corners) > 1:
        for i, j in zip(corners, corners[1:] + corners[:1]):
            a, b = sections[i], sections[j]
            gap = round(
                b["start_m"] + (d["length_m"] if j < i else 0) - a["start_m"] - a["length_m"], 9
            )
            links.append(
                {
                    "pair": a["skill"] + b["skill"],
                    "first": i,
                    "second": j,
                    "gap": gap,
                    "band": BINS[0 if gap < 0 else 1 + bisect_left((3, 6, 15), gap)],
                    "relation": "same" if a["direction"] == b["direction"] else "opposing",
                }
            )
    return {
        "sections": sections,
        "links": links,
        "length_m": d["length_m"],
        "difficulty": d["difficulty"]["overall"],
        "sha256": d["source_geometry_sha256"],
    }


def read(path):
    def file(suffix):
        return path.with_name(path.stem + "_" + suffix)

    g, d = [json.loads(file(t + ".json").read_text()) for t in ("characteristics", "difficulty")]
    values = np.loadtxt(
        file("difficulty.csv"), delimiter=",", skiprows=1, usecols=(3, 4, 5, 10), unpack=True
    )
    x, y = np.loadtxt(
        file("centerline.csv"), delimiter=",", skiprows=1, usecols=(0, 1), unpack=True
    )
    return dict(
        id=path.stem,
        winding="ccw" if (x * np.roll(y, -1) - y * np.roll(x, -1)).sum() > 0 else "cw",
        **extract(
            g,
            d,
            dict(zip(("curvature_inv_m", "width_m", "feasible_speed_mps", "difficulty"), values)),
        ),
    )


def inventory(root):
    with (root / "curriculum.csv").open() as f:
        return [
            dict(
                **read(root / r["map"]),
                **{k: r[k] for k in ("group", "split", "source", "origin", "map", "focus")},
            )
            for r in csv.DictReader(f)
            if r["group"] not in ("f110_single", "f110_blend")
        ]


def near(m):
    return {t["pair"] for t in m["links"] if 0 <= t["gap"] <= 15}


def summary(maps):
    """Quantiles are p10/p50/p90. Bands give [occurrences, distinct maps]."""

    def quant(v):
        return np.round(np.percentile(v, [10, 50, 90]), 2).tolist() if v else []

    out = {
        "count": len(maps),
        "winding": Counter(m["winding"] for m in maps),
        "difficulty": quant([m["difficulty"] for m in maps]),
    }
    for key in TAGS:
        rows = [s for m in maps for s in m["sections"] if s["skill"] == key]
        left = sum(s["direction"] == "left" for s in rows)
        out[key] = dict(
            count=len(rows),
            maps=sum(any(s["skill"] == key for s in m["sections"]) for m in maps),
            **{k: quant([s[k] for s in rows]) for k in ("difficulty", "entry", "exit", "width")},
        )
        if key in "STR":
            out[key].update(
                left=left,
                right=len(rows) - left,
                left_pct=round(100 * left / len(rows), 2) if rows else None,
                right_pct=round(100 * (1 - left / len(rows)), 2) if rows else None,
                net_right_needed=2 * left - len(rows),
            )
    for pair in PAIRS:
        links = [[t for t in m["links"] if t["pair"] == pair] for m in maps]
        out[pair] = {
            "maps": sum(pair in near(m) for m in maps),
            "occurrences": sum(0 <= t["gap"] <= 15 for ts in links for t in ts),
            "bands": {
                b: [
                    sum(t["band"] == b for ts in links for t in ts),
                    sum(any(t["band"] == b for t in ts) for ts in links),
                ]
                for b in BINS
            },
        }
    return out


def report(maps):
    return {
        s: summary([m for m in maps if s == "all" or m["split"] == s]) for s in (*SPLITS, "all")
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=BASE.parent / "marl_race/maps_skills")
    p.add_argument("--baseline", action="store_true", help="Exclude Round 3 and 4 additions")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    maps = inventory(args.root)
    expanded = any(m["origin"] in ("round3", "round4") for m in maps)
    if args.baseline:
        maps = [m for m in maps if m["origin"] not in ("round3", "round4")]
    if args.out is None:
        name = (
            "skills_inventory.json" if expanded and not args.baseline else "round3_inventory.json"
        )
        args.out = BASE / "generated_maps" / name
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"maps": maps, "summary": report(maps)}, allow_nan=False))
