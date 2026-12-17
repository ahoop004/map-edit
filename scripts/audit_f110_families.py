"""Verify complete singles/pairs coverage, ascending difficulty and simulator loading."""

import argparse
import csv
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from audit_rounds import verify
from generate_f110_families import BASE, OUT, families, inventory


def write_table(path, rows):
    with path.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def collect(root, profiles):
    rows = []
    matrix = []
    hashes = set()
    for names in families(profiles):
        key = "_".join(names)
        group = "singles" if len(names) == 1 else "pairs"
        row = {
            "family": key,
            "source_a": names[0],
            "source_b": names[1] if len(names) == 2 else "",
        }
        last = -1
        for level in (1, 2, 3):
            name = f"{key}_{level:02}"
            base = root / group / key / name
            path = base / (name + ".yaml")
            meta = json.loads((base / (name + "_sectors.json")).read_text())[0]
            assert tuple(meta["references"]) == names
            geom = json.loads((base / (name + "_characteristics.json")).read_text())
            d = json.loads((base / (name + "_difficulty.json")).read_text())
            digest = hashlib.sha256(
                (base / (name + "_centerline.csv")).read_bytes()
            ).hexdigest()
            assert digest not in hashes, path
            hashes.add(digest)
            score = round(d["difficulty"]["overall"], 3)
            assert score > last, (key, last, score)
            last = score
            row[f"level_{level}"] = score
            f = geom["features"]
            g = geom["global_metrics"]
            target = meta["target"] or {}
            rows.append(
                dict(
                    series=key,
                    level=level,
                    group=group,
                    profile=" × ".join(names),
                    difficulty=score,
                    p95=round(d["difficulty"]["peak_p95"], 3),
                    length_m=round(d["length_m"], 2),
                    width_m=round(g["width_m"]["mean"], 3),
                    straight_pct=round(f["straight"]["percentage"], 2),
                    longest_m=round(f["straight"]["max_length_m"] or 0, 2),
                    rms_curvature=round(g["rms_curvature_inv_m"], 4),
                    heading_rad=round(g["absolute_heading_change_rad"], 2),
                    **{
                        k: f[k]["count"]
                        for k in ("hairpin", "sweeper", "chicane", "s_curve")
                    },
                    **{
                        "target_" + k: round(target[k], 3) if k in target else ""
                        for k in (
                            "length",
                            "width",
                            "straight",
                            "longest",
                            "rms",
                            "heading",
                            "hairpin",
                            "sweeper",
                            "chicane",
                            "s_curve",
                        )
                    },
                    map=str(path.relative_to(root)),
                )
            )
        matrix.append(row)
    assert set(root.rglob("*.yaml")) == {root / r["map"] for r in rows}
    write_table(root / "coverage.csv", matrix)
    write_table(root / "curriculum.csv", rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=OUT)
    parser.add_argument("--reference", type=Path, default=BASE.parent / "marl_race")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    profiles = inventory(args.reference / "maps")
    assert profiles == json.loads((args.root / "references.json").read_text())
    rows = collect(args.root, profiles)
    with ProcessPoolExecutor(args.workers) as ex:
        tasks = [(args.root / r["map"], args.reference, args.root) for r in rows]
        results = list(ex.map(verify, tasks))
    assert all(results)
    (args.root / "validation.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
