"""Validate curriculum ranks, demand intervals and F110 simulator compatibility."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from generate_curriculum import SERIES
from PIL import Image
from scipy.ndimage import label
from smoke_marl_race import smoke

from map_editor.services import characteristics, difficulty


def check(path, reference):
    source = characteristics.source_geometry(path)
    status, _geom = characteristics.inspect_reports(source)
    assert status == "Current", path
    base = path.parent
    data = json.loads((base / f"{path.stem}_difficulty.json").read_text())
    assert data["source_geometry_sha256"] == source.checksum
    with Image.open(base / f"{path.stem}_annotations.png") as png:
        png.verify()
    profile = np.genfromtxt(
        base / f"{path.stem}_difficulty.csv", delimiter=",", names=True
    )
    assert abs(data["difficulty"]["overall"] - profile["difficulty"].mean()) < 1e-6
    assert np.isfinite(profile["width_m"]).all()
    s = profile["s_m"]
    for tag in data["annotation_types"]:
        mask = np.zeros(len(s), bool)
        for a in data["annotations"]:
            if a["type"] != tag:
                continue
            start = s >= a["start_m"] - 1e-7
            end = s < a["end_m"] - 1e-7
            mask |= start | end if a["crosses_seam"] else start & end
        assert np.array_equal(mask, profile[tag]), (path, tag)
    with Image.open(path.with_suffix(".png")) as png:
        road = np.asarray(png.convert("L")) > 127
    assert label(road)[1] == 1 and label(~road)[1] == 2
    result = smoke(path, reference)
    assert len(result["named_spawns"]) == 10
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--reference",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "marl_race",
    )
    args = parser.parse_args()
    with (args.root / "curriculum.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 105
    assert {args.root / r["map"] for r in rows} == set(args.root.rglob("*.yaml"))
    checks = []
    hashes = set()
    for tag in SERIES:
        batch = [r for r in rows if r["series"] == tag]
        assert len(batch) == (10 if tag in ("composite", "f110") else 5)
        last = -1
        for i, row in enumerate(batch, 1):
            path = args.root / row["map"]
            assert int(row["level"]) == i
            assert float(row["difficulty"]) > last
            last = float(row["difficulty"])
            if tag == "composite":
                assert sum(int(row[k]) > 0 for k in difficulty.TAGS) >= 9
            elif tag != "f110":
                assert int(row[tag]) >= 2
            result = check(path, args.reference)
            data = json.loads(
                (path.parent / f"{path.stem}_difficulty.json").read_text()
            )
            assert round(data["difficulty"]["overall"], 3) == last
            hashes.add(data["source_geometry_sha256"])
            result["bundle"] = row["map"]
            checks.append(result)
        print(tag, len(checks), flush=True)
    assert len(hashes) == len(rows)
    (args.root / "validation.json").write_text(json.dumps(checks, indent=2) + "\n")


if __name__ == "__main__":
    main()
