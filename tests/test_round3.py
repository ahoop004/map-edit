"""Focused periodic inventory, signed geometry and leakage checks."""

import sys
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from generate_round3 import compare, recipe, replay, signature
from skill_inventory import extract, near


def test_seam_exclusion_and_transitions():
    def event(tag, start, length):
        return {"type": tag, "id": tag, "start_m": start, "length_m": length}

    # Overlap of four out of five bins across zero. The next sweeper touches.
    g = {
        "segments": [
            event("hairpin", 28, 5),
            event("sweeper", 29, 5),
            event("sweeper", 4, 5),
            event("chicane", 8, 7),
        ],
        "source_geometry_sha256": "x",
    }
    d = {
        "annotations": [event("rapid_reversal", 9, 7), event("acceleration_zone", 28, 5)],
        "step_m": 1,
        "length_m": 30,
        "closed": True,
        "algorithm": "driving_demand.v2",
        "source_geometry_sha256": "x",
        "difficulty": {"overall": 1},
    }
    k = np.zeros(30)
    k[8:11] = 0.15
    k[12:16] = -0.35
    k[4:8] = 0.1
    k[0:3] = -0.45
    c = {"curvature_inv_m": k, "difficulty": k, "width_m": k, "feasible_speed_mps": k}
    m = extract(g, d, c)
    assert [(s["skill"], s["direction"]) for s in m["sections"]] == [
        ("S", "left"),
        ("R", "left"),
        ("A", None),
        ("T", "right"),
    ]
    assert [t["gap"] for t in m["links"]] == [-1, 12, 1]
    assert near(m) == {"RT", "TS"}


def test_signed_closure_replay_and_independence():
    def layout(winding):
        return replay(
            {
                "focus": "TR",
                "width": 2,
                "parts": recipe(np.random.default_rng(33), "TR", winding, "left"),
            }
        )

    for winding in ("cw", "ccw"):
        center, inner, outer = layout(winding)
        assert Polygon(outer, [inner]).is_valid
        assert Polygon(center).exterior.is_ccw == (winding == "ccw")
        assert np.array_equal(layout(winding)[0], center)
        transformed = np.roll(center[::-1] * [1, -1] + [10, 20], 100, axis=0)
        assert compare(signature(transformed), [signature(center)])["shape_distance"] < 0.01


def test_expansion_gaps_account_for_both_directions():
    from collections import Counter

    from generate_round4 import gaps

    counts = Counter({("T", "left"): 55, ("T", "right"): 45})
    assert sum(gaps(counts, 0.45).values()) == 0
    counts["T", "left"] += 10
    assert gaps(counts, 0.45)["T", "right"] == 4.5


def test_map_move_rolls_back_on_bad_inventory(tmp_path, monkeypatch):
    import consolidate_maps as migration

    (tmp_path / "maps").mkdir()
    for group in ("skills", "generated"):
        folder = tmp_path / ("maps_" + group)
        folder.mkdir()
        (folder / "original").write_text(group)
    monkeypatch.setattr(migration, "stage", lambda *_: {})
    monkeypatch.setattr(migration, "inventory", lambda *_: [{"map": "bad"}])
    import pytest

    with pytest.raises(ValueError, match="inventory differs"):
        migration.install(tmp_path, tmp_path)
    for group in ("skills", "generated"):
        folder = tmp_path / ("maps_" + group)
        assert not folder.is_symlink()
        assert (folder / "original").read_text() == group
        assert not (tmp_path / "maps" / group).exists()
