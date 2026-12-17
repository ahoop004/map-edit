"""Exercise the installed specialty configurations through marl_race's solo PPO scenario."""

import argparse
import csv
import filecmp
import sys
from pathlib import Path

import numpy as np
from skill_collection import BASE, RELEASE, selectors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=BASE.parent / "marl_race")
    parser.add_argument("--release", type=Path, default=RELEASE)
    args = parser.parse_args()
    reference = args.reference.resolve()
    sys.path.insert(0, str(reference / "src"))
    from application.configuration import validate_experiment_scenario
    from core.map_selection import apply_map_split, discover_map_bundles
    from core.scenario import load_and_expand_scenario
    from env.map_schedule import MapScheduler

    root = reference / "maps_skills"
    with (root / "curriculum.csv").open() as f:
        rows = list(csv.DictReader(f))
    for item in args.release.rglob("*"):
        if item.is_file():
            assert filecmp.cmp(
                item, reference / item.relative_to(args.release), shallow=False
            ), item
    print("Installed files match staging", flush=True)
    loaded = set()
    for key, group, items in selectors(rows):
        scenario = load_and_expand_scenario(
            "scenarios/ppo_lap_completion_pretrain.yaml",
            overrides=["maps=" + key, "wandb.enabled=false"],
        )
        validate_experiment_scenario(scenario)
        cfg = scenario["maps"]
        env = scenario["environment"]
        assert Path(env["map_dir"]) == root / group
        expected = [r["map"].split("/", 1)[1] for r in items]
        assert cfg["available"] == env["map_bundles"] == expected
        for split in ("train", "selection", "final_test"):
            assert cfg[split] == [
                m for m, r in zip(expected, items) if r["split"] == split
            ]
        for mode, split in [("train", "train"), ("eval", "selection")]:
            active = apply_map_split(env, scenario["experiment"], mode)
            scheduler = MapScheduler(active, rng=np.random.default_rng(1))
            assert [scheduler.select_next_bundle(mode) for _ in cfg[split]] == cfg[
                split
            ]
        if key.startswith("skill_"):
            assert set(discover_map_bundles(env)) == {Path(m).stem for m in expected}
            for bundle in expected:
                data = scheduler.load_bundle(
                    bundle,
                    map_ext=".png",
                    centerline_render=True,
                    centerline_features=True,
                )
                assert data.centerline is not None and len(data.walls) == 2
                loaded.add((group, bundle))
        print(key, len(items), flush=True)
    assert len(loaded) == len(rows) == 734


if __name__ == "__main__":
    main()
