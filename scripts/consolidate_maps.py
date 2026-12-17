"""Install validated additions and move existing collections under maps with relative aliases."""

import argparse
import csv
import hashlib
import json
import shutil
import tempfile
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import yaml
from skill_browser import render
from skill_inventory import BASE, SPLITS, inventory, report


def rows(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def table(path, items):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=items[0])
        writer.writeheader()
        writer.writerows(items)


def load(path):
    return json.loads(path.read_text())


def center_hash(path):
    return hashlib.sha256(path.with_name(path.stem + "_centerline.csv").read_bytes()).hexdigest()


def configure(folder, group, items):
    paths = [r["map"] for r in items]
    base = "${paths.project_root}/maps/skills"
    if group != "balanced":
        paths = [p.split("/", 1)[1] for p in paths]
        base += "/" + group
    conf = {"available": paths}
    for split in SPLITS:
        conf[split] = [p for p, r in zip(paths, items) if r["split"] == split]
    conf.update(cycle="per_episode", pick="round_robin", root=base)
    (folder / f"skill_{group}.yaml").write_text(
        "# @package maps\n" + yaml.safe_dump(conf, sort_keys=False)
    )


def stage(repo, work, data):
    old = repo / "maps_skills"
    all_rows = rows(old / "curriculum.csv")
    groups = rows(old / "groups.csv")
    checks = load(old / "validation.json")
    original = load(data / "round3_inventory.json")["maps"]
    expected = {m["map"]: (m["split"], m["sha256"]) for m in original}
    for r in all_rows:
        if center_hash(old / r["map"]) != r["centerline_sha256"]:
            raise ValueError(r["map"])
    for group in ("round3", "round4"):
        dest = work / group
        shutil.copytree(data / group, dest)
        items = []
        for r in load(dest / "manifest.json")["maps"]:
            path = dest / r["map"]
            d = load(path.with_name(path.stem + "_difficulty.json"))
            name = group + "/" + r["map"]
            expected[name] = (r["split"], r["sha256"])
            items.append(
                {
                    "group": group,
                    "rank": r["rank"],
                    "focus": r["focus"],
                    "split": r["split"],
                    "difficulty": round(r["difficulty"], 5),
                    "p95": round(d["difficulty"]["peak_p95"], 3),
                    "length_m": round(r["length_m"], 2),
                    "origin": group,
                    "map": name,
                    "source": f"{group}/{r['seed']}",
                    "centerline_sha256": center_hash(path),
                }
            )
        checks.extend(
            dict(c, bundle=group + "/" + c["bundle"]) for c in load(dest / "validation.json")
        )
        table(dest / "curriculum.csv", items)
        render(dest, [dict(r, map=r["map"].split("/", 1)[1]) for r in items])
        configure(work, group, items)
        groups.append(
            dict(
                selector="skill_" + group,
                group=group,
                maps=len(items),
                new=len(items),
                **Counter(r["split"] for r in items),
                easiest=items[0]["difficulty"],
                hardest=items[-1]["difficulty"],
            )
        )
        all_rows.extend(items)
    if len({r["centerline_sha256"] for r in all_rows}) != len(all_rows):
        raise ValueError("Duplicate centerline")
    if {c["bundle"] for c in checks if c["closed"] and len(c["named_spawns"]) == 10} != {
        r["map"] for r in all_rows
    }:
        raise ValueError("Incomplete validation")
    table(work / "curriculum.csv", all_rows)
    table(work / "groups.csv", groups)
    (work / "validation.json").write_text(json.dumps(checks, indent=2) + "\n")
    render(work, all_rows)
    previous = (old / "README.md").read_text()
    (work / "README.md").write_text(
        f"""# Installed skills

There are {len(all_rows)} circuits. Use `maps=skill_balanced` for the non-F110 collection, or
`maps=skill_round3` and `maps=skill_round4` for the two additions. The existing groups retain their splits.
The gallery and curriculum cover all groups. Coverage statistics exclude F110-derived circuits.
The former `maps_skills` path points to `maps/skills`.

## Original release notes

"""
        + previous
    )
    configure(
        work,
        "balanced",
        sorted(
            [r for r in all_rows if not r["group"].startswith("f110_")],
            key=lambda r: float(r["difficulty"]),
        ),
    )
    return expected


def install(repo, data):
    maps = repo / "maps"
    configs = repo / "configs/maps"
    skills = maps / "skills"
    if any(p.exists() or p.is_symlink() for p in (skills, maps / "generated", maps / "index.html")):
        raise FileExistsError("Destination already exists")
    with tempfile.TemporaryDirectory(dir=repo) as tmp, ExitStack() as rollback:
        work = Path(tmp)
        expected = stage(repo, work, data)

        def move(src, dst):
            if dst.exists() or dst.is_symlink():
                raise FileExistsError(dst)
            src.rename(dst)
            rollback.callback(dst.rename, src)

        for group in ("generated", "skills"):
            old = repo / ("maps_" + group)
            new = maps / group
            move(old, new)
            old.symlink_to(new.relative_to(repo), target_is_directory=True)
            rollback.callback(old.unlink)
        for file in list(work.iterdir()):
            dest = (configs if file.suffix == ".yaml" else skills) / file.name
            if file.name in (
                "index.html",
                "curriculum.csv",
                "groups.csv",
                "validation.json",
                "README.md",
            ):
                move(dest, work / ("previous_" + file.name))
            move(file, dest)
        actual = inventory(skills)
        if (
            len(actual) != len(expected)
            or {m["map"]: (m["split"], m["sha256"]) for m in actual} != expected
        ):
            raise ValueError("Installed inventory differs from staged split or geometry")
        summary = report(actual)
        for s in SPLITS:
            for k in "STR":
                stats = summary[s][k]
                if not stats["count"] or not 0.45 <= stats["left"] / stats["count"] <= 0.55:
                    raise ValueError(f"Unbalanced {s} {k}")
        (work / "coverage.json").write_text(json.dumps(summary, indent=2) + "\n")
        move(work / "coverage.json", skills / "coverage.json")
        catalog(maps, work)
        move(work / "index.html", maps / "index.html")
        rollback.pop_all()
        print("Installed", len(actual), "non-F110 skill maps")


def catalog(maps, work):
    items = [dict(r, map="skills/" + r["map"]) for r in rows(maps / "skills/curriculum.csv")]
    for group, paths in (
        (
            "originals",
            [
                (p, "")
                for p in sorted(maps.glob("*/*.yaml"))
                if not p.name.endswith("_generation.yaml")
            ],
        ),
        (
            "generated",
            [
                (maps / "generated" / r["map"], r["split"])
                for r in load(maps / "generated/manifest.json")["accepted"]
            ],
        ),
    ):
        added = []
        for path, split in paths:
            d = load(path.with_name(path.stem + "_difficulty.json"))
            added.append(
                {
                    "group": group,
                    "origin": group,
                    "map": str(path.relative_to(maps)),
                    "focus": path.parent.name,
                    "split": {"validation": "selection", "test": "final_test"}.get(split, split),
                    "difficulty": d["difficulty"]["overall"],
                    "length_m": d["length_m"],
                }
            )
        for rank, r in enumerate(sorted(added, key=lambda r: r["difficulty"]), 1):
            items.append(dict(r, rank=rank))
    if {r["map"] for r in items} != {
        str(p.relative_to(maps))
        for p in maps.rglob("*.yaml")
        if not p.name.endswith("_generation.yaml")
    }:
        raise ValueError("Unindexed map")
    render(work, items)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=BASE.parent / "marl_race")
    parser.add_argument("--data", type=Path, default=BASE / "generated_maps")
    parser.add_argument("--install", action="store_true", required=True)
    args = parser.parse_args()
    install(args.reference.resolve(), args.data)
