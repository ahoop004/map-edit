"""Assemble validated map bundles into opt-in marl_race map configurations."""

import argparse
import csv
import hashlib
import json
import shutil
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import yaml
from audit_rounds import verify
from generate_skill_maps import BASE, FOCUS, NEW, inventory, tasks
from skill_browser import render

DATA = BASE / "generated_maps"
RELEASE = DATA / "skill_release"
# Assign by the generator's training objective. Overlapping annotations remain available.
OBJECTIVES = {
    "speed": "straight high_speed_section acceleration_zone shallow_bend slow_to_fast recovery_zone hairpin_to_straight combined_acceleration_cornering",
    "braking": "heavy_braking_zone high_speed_entry fast_to_slow combined_braking_cornering interrupted_acceleration straight_to_hairpin straight_to_chicane sweeper_to_hairpin",
    "sweeper": "sweeper high_speed_sweeper sustained_cornering constant_radius increasing_radius variable_radius sweeper_to_opposing_sweeper",
    "hairpin": "hairpin low_speed_hairpin extended_hairpin low_speed_section high_steering_demand decreasing_radius hairpin_to_hairpin",
    "chicane": "chicane s_curve rapid_reversal steering_reversal high_steering_rate abrupt_entry abrupt_exit chicane_to_chicane sweeper_to_chicane",
    "precision": "narrow_section wide_section constriction expansion bottleneck narrow_entry narrow_exit mid_corner_constriction passing_zone limited_passing passing_into_braking side_by_side_clearance early_apex late_apex",
    "sequence": "technical_sequence linked_corners compound_turn tightening_sequence opening_sequence rhythm_change double_apex triple_apex limited_recovery chicane_to_hairpin hairpin_to_sweeper",
    "composite": "composite advanced_composite",
}
GROUPS = (*OBJECTIVES, "f110_single", "f110_blend")


def sources(profiles):
    owners = {
        tag: key for key, objective in OBJECTIVES.items() for tag in objective.split()
    }
    assert len(owners) == sum(len(v.split()) for v in OBJECTIVES.values())
    for origin in ("curriculum", "rounds_2", "f110_families"):
        with (DATA / origin / "curriculum.csv").open() as handle:
            for row in csv.DictReader(handle):
                focus = row["series"]
                if origin == "f110_families":
                    group = "f110_single" if row["group"] == "singles" else "f110_blend"
                elif focus in ("f110", "advanced_f110"):
                    focus = row["profile"]
                    group = "f110_single" if focus == "Shanghai" else "f110_blend"
                else:
                    group = owners[focus]
                yield DATA / origin / row["map"], group, focus, origin
    for group, name, tag, _ in tasks(profiles):
        focus = "_".join(tag) if isinstance(tag, tuple) else tag
        if group in FOCUS and owners[focus] != group:
            raise ValueError(f"Conflicting group for {focus}")
        yield NEW / group / name / (name + ".yaml"), group, focus, "skills_new"


def indexed(profiles):
    by_group = defaultdict(list)
    seen = set()
    for path, group, focus, origin in sources(profiles):
        data = json.loads(path.with_name(path.stem + "_difficulty.json").read_text())
        checksum = hashlib.sha256(
            path.with_name(path.stem + "_centerline.csv").read_bytes()
        ).hexdigest()
        if checksum in seen:
            raise ValueError(f"Duplicate centerline {path}")
        seen.add(checksum)
        if origin == "skills_new":
            geo = json.loads(
                path.with_name(path.stem + "_characteristics.json").read_text()
            )
            labels = [a["type"] for a in data["annotations"]]
            if group == "composite":
                assert len(set(labels)) >= 16
            elif group in OBJECTIVES:
                assert (
                    geo["features"].get(focus, {}).get("count", labels.count(focus))
                    >= 2
                ), path
        by_group[group].append(
            {
                "group": group,
                "rank": 0,
                "focus": focus,
                "split": "",
                "difficulty": round(data["difficulty"]["overall"], 5),
                "p95": round(data["difficulty"]["peak_p95"], 3),
                "length_m": round(data["length_m"], 2),
                "origin": origin,
                "map": f"{group}/{path.stem}/{path.name}",
                "source": str(path.relative_to(DATA)),
                "centerline_sha256": checksum,
            }
        )
    assert set(by_group) == set(GROUPS)
    rows = []
    for group in GROUPS:
        ordered = sorted(by_group[group], key=lambda x: (x["difficulty"], x["map"]))
        sub = defaultdict(list)
        for rank, r in enumerate(ordered, 1):
            r["rank"] = rank
            sub[r["focus"]].append(r)
        # Evenly space holdouts across each focus, rotating their positions by focus.
        for focus, items in sub.items():
            n = len(items)
            stride = max(1, round(n * 0.15))
            rotation = int(hashlib.sha256(focus.encode()).hexdigest()[:6], 16) % n
            for i, r in enumerate(items):
                slot = ((i + rotation) % n) * 2 * stride
                r["split"] = "train"
                if slot % n < 2 * stride:
                    r["split"] = "selection" if slot // n % 2 == 0 else "final_test"
            assert {r["split"] for r in items} == {
                "train",
                "selection",
                "final_test",
            }, focus
        rows.extend(ordered)
    assert len(rows) == 734
    return rows


def selectors(rows):
    for group in GROUPS:
        yield "skill_" + group, group, [r for r in rows if r["group"] == group]
    for key in sorted({r["focus"] for r in rows if r["group"].startswith("f110_")}):
        subset = [
            r for r in rows if r["group"].startswith("f110_") and r["focus"] == key
        ]
        yield "f110/" + key, subset[0]["group"], subset


def config_files(rows):
    for selector, group, items in selectors(rows):
        paths = [r["map"].split("/", 1)[1] for r in items]
        conf = {"available": paths}
        for split in ("train", "selection", "final_test"):
            conf[split] = [p for p, r in zip(paths, items) if r["split"] == split]
        conf.update(
            cycle="per_episode",
            pick="round_robin",
            root="${paths.project_root}/maps_skills/" + group,
        )
        yield (
            Path("configs/maps") / (selector + ".yaml"),
            "# @package maps\n" + yaml.safe_dump(conf, sort_keys=False),
        )


def table(path, rows):
    with path.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def stage(release, rows, checks):
    root = release / "maps_skills"
    root.mkdir(parents=True, exist_ok=True)
    validated = []
    for row in rows:
        source = DATA / row["source"]
        dest = root / row["map"]
        result = checks[row["source"]]
        assert result["closed"] and len(result["named_spawns"]) == 10
        assert abs(result["length_m"] - row["length_m"]) < 0.02
        validated.append({**result, "bundle": row["map"]})
        shutil.copytree(source.parent, dest.parent, dirs_exist_ok=True)
    assert {str(p.relative_to(root)) for p in root.rglob("*.yaml")} == {
        r["map"] for r in rows
    }
    table(root / "curriculum.csv", rows)
    render(root, rows)
    (root / "validation.json").write_text(json.dumps(validated, indent=2) + "\n")
    summary = []
    for selector, group, items in selectors(rows):
        counts = Counter(r["split"] for r in items)
        summary.append(
            {
                "selector": selector,
                "group": group,
                "maps": len(items),
                "new": sum(r["origin"] == "skills_new" for r in items),
                "train": counts["train"],
                "selection": counts["selection"],
                "final_test": counts["final_test"],
                "easiest": items[0]["difficulty"],
                "hardest": items[-1]["difficulty"],
            }
        )
        if selector.startswith("skill_"):
            table(root / group / "curriculum.csv", items)
    table(root / "groups.csv", summary)
    for path, text in config_files(rows):
        (release / path).parent.mkdir(parents=True, exist_ok=True)
        (release / path).write_text(text)
    for doc in (
        "driving-demand.md",
        "rounds_2.md",
        "f110_families.md",
        "skill_collection.md",
    ):
        shutil.copyfile(
            BASE / "docs" / doc,
            root / ("README.md" if doc == "skill_collection.md" else doc),
        )


def install(release, reference):
    # Only create new paths. Refuse to overwrite existing map data or user configs.
    paths = [
        Path("maps_skills"),
        *(p.relative_to(release) for p in (release / "configs").rglob("*.yaml")),
    ]
    for p in paths:
        if (reference / p).exists():
            raise FileExistsError(reference / p)
    for p in paths:
        target = reference / p
        target.parent.mkdir(parents=True, exist_ok=True)
        if (release / p).is_file():
            shutil.copyfile(release / p, target)
        else:
            shutil.copytree(release / p, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=BASE.parent / "marl_race")
    parser.add_argument("--release", type=Path, default=RELEASE)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    rows = indexed(inventory(args.reference / "maps"))
    with ProcessPoolExecutor(args.workers) as pool:
        results = list(
            pool.map(verify, [(DATA / r["source"], args.reference, DATA) for r in rows])
        )
    if not all(results):
        raise ValueError("Failed simulation checks")
    stage(args.release, rows, {r["bundle"]: r for r in results})
    if args.install:
        install(args.release, args.reference)


if __name__ == "__main__":
    main()
