"""Check round 2 exports against the F110 simulator and build the training index."""

import argparse
import csv
import json
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from audit_curriculum import check
from generate_rounds import ROOT, ROUNDS


def verify(args):
    path, ref, root = args
    try:
        result = check(path, ref)
        result["bundle"] = str(path.relative_to(root))
        return result
    except (AssertionError, OSError, ValueError, RuntimeError, KeyError):
        print("Failed", path, traceback.format_exc(), flush=True)


def index(root, groups):
    rows = []
    hashes = set()
    for group in groups:
        for tag in ROUNDS[group]:
            last = -1
            expected = 20 if tag.startswith("advanced") else 5
            paths = sorted((root / group / tag).glob("*/*.yaml"))
            assert len(paths) == expected, (tag, len(paths))
            for i, path in enumerate(paths, 1):
                assert path.stem == f"{tag}_{i:02}"

                def load(kind, path=path):
                    return json.loads(
                        path.with_name(f"{path.stem}_{kind}.json").read_text()
                    )

                d = load("difficulty")
                g = load("characteristics")
                meta = load("sectors")[0]
                assert d["source_geometry_sha256"] not in hashes, path
                hashes.add(d["source_geometry_sha256"])
                score = round(d["difficulty"]["overall"], 3)
                hits = Counter(a["type"] for a in d["annotations"])
                assert score > last, (tag, last, score)
                last = score
                assert len(hits) >= 16 if expected == 20 else hits[tag] >= 2, (
                    path,
                    hits,
                )
                widths = g["global_metrics"]["width_m"]
                if group in ["2C", "2E", "2F"]:
                    assert widths["max"] - widths["min"] > 0.15, path
                rows.append(
                    dict(
                        round=group,
                        series=tag,
                        level=i,
                        profile=meta["profile"],
                        difficulty=score,
                        p95=round(d["difficulty"]["peak_p95"], 3),
                        length_m=round(d["length_m"], 2),
                        min_width_m=round(widths["min"], 3),
                        max_width_m=round(widths["max"], 3),
                        annotation_types=len(hits),
                        map=str(path.relative_to(root)),
                        **{key: hits[key] for key in d["annotation_types"]},
                    )
                )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--reference",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "marl_race",
    )
    parser.add_argument("groups", nargs="*")
    args = parser.parse_args()
    groups = args.groups or list(ROUNDS)
    rows = index(args.root, groups)
    with ProcessPoolExecutor(args.workers) as ex:
        tasks = [(args.root / r["map"], args.reference, args.root) for r in rows]
        results = []
        for i, result in enumerate(ex.map(verify, tasks), 1):
            results.append(result)
            if i % 10 == 0:
                print(i, flush=True)
    assert all(results)
    for group in groups:
        subset = [item for item in results if item["bundle"].startswith(group + "/")]
        (args.root / group / "validation.json").write_text(
            json.dumps(subset, indent=2) + "\n"
        )
    if not args.groups:
        write_index(args.root, rows)


def write_index(root, rows):
    with (root / "curriculum.csv").open("w") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
