"""Build or byte-check the installed skill_balanced manifest against its sources."""

import argparse
import hashlib
import json
import math
from bisect import bisect_left
from pathlib import Path

import numpy as np
import yaml
from skill_inventory import BASE, SPLITS, TAGS, TIGHT_OVERLAP, inventory, report

from map_editor.services.characteristics import source_geometry


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_collection(root, maps):
    config = yaml.safe_load((root.parents[1] / "configs/maps/skill_balanced.yaml").read_text())
    for split in ("available", *SPLITS):
        paths = [m["map"] for m in maps if split == "available" or m["split"] == split]
        if sorted(paths) != sorted(config[split]):
            raise ValueError(f"Membership mismatch for {split}")
    for field in ("id", "sha256"):
        if len({m[field] for m in maps}) != len(maps):
            raise ValueError(f"Duplicate map {field}")
    coverage = report(maps)
    if coverage != json.loads((root / "coverage.json").read_text()):
        raise ValueError("Section or transition statistics differ from installed coverage")
    for split in SPLITS:
        stats = coverage[split]
        print(split, stats["count"], {k: stats[k]["count"] for k in TAGS})


def section_records(m, thresholds):
    length = m["length_m"]
    sections = []
    for s in m["sections"]:
        start, end, span = s["start_m"], s["end_m"], s["length_m"]
        wraps = end <= start
        if not (
            0 <= start < length
            and 0 <= end < length
            and 0 < span <= length
            and math.isclose(end - start + wraps * length, span, abs_tol=1e-8)
        ):
            raise ValueError(f"Invalid interval for {m['id']}: {s}")
        skill = s["skill"]
        # A source belongs to exactly one merged interval within its skill.
        sections.append(
            {
                "section_id": f"{m['id']}:{skill}:{s['sources'][0][1]}",
                "skill": skill,
                "start_m": start,
                "end_m": end,
                "length_m": span,
                "crosses_seam": wraps,
                "direction": s["direction"],
                "difficulty": s["difficulty"],
                "severity_bin": ("low", "medium", "high")[
                    bisect_left(thresholds[skill], s["difficulty"])
                ],
                "entry_speed_mps": s["entry"],
                "exit_speed_mps": s["exit"],
                "min_width_m": s["width"],
                "sources": [{"type": tag, "id": idx} for tag, idx in s["sources"]],
            }
        )

    return sections


def map_record(root, m, thresholds):
    path = root / m["map"]
    if not path.resolve().is_relative_to(root.resolve()) or Path(m["map"]).is_absolute():
        raise ValueError(f"Invalid map path {path}")
    if source_geometry(path).checksum != m["sha256"]:
        raise ValueError(f"Stale geometry for {path}")

    sections = section_records(m, thresholds)

    transitions = []
    for link in m["links"]:
        a, b = sections[link["first"]], sections[link["second"]]
        if a["skill"] + b["skill"] != link["pair"]:
            raise ValueError(f"Invalid transition for {path}")
        transitions.append(
            {
                "from_section_id": a["section_id"],
                "to_section_id": b["section_id"],
                "from_skill": a["skill"],
                "to_skill": b["skill"],
                "gap_m": link["gap"],
                "connector_category": link["band"],
                "direction_relation": link["relation"],
            }
        )

    profile = path.with_name(path.stem + "_difficulty.csv")
    return {
        "map_id": m["id"],
        "map_path": m["map"],
        "split": m["split"],
        "group": m["group"],
        "origin": m["origin"],
        "winding": m["winding"],
        "length_m": m["length_m"],
        "geometry_sha256": m["sha256"],
        "characteristics_sha256": digest(path.with_name(path.stem + "_characteristics.json")),
        "difficulty_json_sha256": digest(path.with_name(path.stem + "_difficulty.json")),
        "difficulty_csv_path": profile.relative_to(root).as_posix(),
        "difficulty_csv_sha256": digest(profile),
        "sections": sections,
        "transitions": transitions,
    }


def build(root):
    curriculum = digest(root / "curriculum.csv")
    maps = inventory(root)
    verify_collection(root, maps)
    thresholds = {
        k: np.quantile(
            [
                s["difficulty"]
                for m in maps
                if m["split"] == "train"
                for s in m["sections"]
                if s["skill"] == k
            ],
            [1 / 3, 2 / 3],
            method="linear",
        ).tolist()
        for k in TAGS
    }
    records = [map_record(root, m, thresholds) for m in maps]
    ids = [s["section_id"] for m in records for s in m["sections"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate section ID")
    if curriculum != digest(root / "curriculum.csv"):
        raise ValueError("Curriculum changed during extraction")
    print(len(records), "maps,", len(ids), "sections", thresholds)
    return {
        "schema_version": 1,
        "dataset_id": "skill_balanced",
        "extraction_version": "skill_inventory.v1",
        "curriculum_sha256": curriculum,
        "extraction_parameters": {
            "demand": "driving_demand.v2",
            "tags": {k: v.split() for k, v in TAGS.items()},
            "tight_overlap_fraction": TIGHT_OVERLAP,
            "merge_touching": False,
            "intervals": "[start_m,end_m) modulo length_m",
            "difficulty": "peak",
            "severity": "train linear terciles; ties in lower bin",
        },
        "difficulty_thresholds": thresholds,
        "maps": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=BASE.parent / "marl_race/maps/skills")
    parser.add_argument(
        "--check", action="store_true", help="Regenerate in memory and compare bytes"
    )
    args = parser.parse_args()
    root = args.root.resolve()
    path = root / "behavioral_sections.json"
    data = json.dumps(build(root), separators=(",", ":"), allow_nan=False).encode()
    if args.check:
        if path.read_bytes() != data:
            parser.error(f"{path} differs from regenerated manifest")
    else:
        path.write_bytes(data)
    print(path, len(data), hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
