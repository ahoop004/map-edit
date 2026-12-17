"""Regression checks for the second curriculum's measurements."""

import json

import numpy as np
import pytest

from map_editor.services import advanced_demand, characteristics, difficulty
from map_editor.services.track_characterization import characterize


def test_repeated_hairpins_and_seam(tmp_path):
    t = np.linspace(-np.pi / 2, np.pi / 2, 150)
    arc = np.column_stack((14 + 2.5 * np.cos(t), 2.5 * np.sin(t)))
    xy = np.roll(np.vstack((arc, -arc)), 70, axis=0)
    src = characteristics.Source(
        tmp_path / "trial.yaml", xy, tmp_path / "missing.csv", "stub", True
    )
    geom = characterize(xy, "trial", "stub")
    basic, _ = difficulty.analyze(src, geom)
    data = difficulty.generate(src, geom, advanced=True)
    assert data["difficulty"] == basic["difficulty"]
    assert len(data["annotation_types"]) == 59
    # An oval has two discrete entries and continuous coverage by the pair mask.
    entries = [
        r
        for r in data["maneuver_transitions"]
        if r["from"] == "straight" and r["to"] == "hairpin"
    ]
    assert len(entries) == 2
    bands = [r for r in data["annotations"] if r["type"] == "straight_to_hairpin"]
    assert len(bands) == 1
    assert bands[0]["length_m"] == pytest.approx(data["length_m"])
    assert any(r["crosses_seam"] for r in data["maneuver_transitions"])
    assert (tmp_path / "trial_annotations.png").is_file()
    assert json.loads((tmp_path / "trial_difficulty.json").read_text()) == json.loads(
        json.dumps(data)
    )
    c = np.genfromtxt(tmp_path / "trial_difficulty.csv", names=True, delimiter=",")
    for a in data["maneuver_transitions"]:
        for key, which in [("entry_speed_mps", "start_m"), ("exit_speed_mps", "end_m")]:
            idx = round(a[which] / data["step_m"]) % len(c)
            assert a[key] == pytest.approx(c["feasible_speed_mps"][idx])
    np.testing.assert_allclose(
        c["lateral_acceleration_mps2"],
        c["feasible_speed_mps"] ** 2 * c["curvature_inv_m"],
        atol=1e-8,
    )


def test_width_changes_over_finish(tmp_path):
    t = np.linspace(0, 2 * np.pi, 500, endpoint=False)
    xy = 20 * np.column_stack((np.cos(t), np.sin(t)))
    src = characteristics.Source(
        tmp_path / "circle.yaml", xy, tmp_path / "missing.csv", "stub", True
    )
    geom = characterize(xy, "circle", "stub")
    data, c = difficulty.analyze(src, geom)
    offset = np.minimum(c["s_m"], data["length_m"] - c["s_m"])
    c["width_m"] = np.clip(1.2 + offset * 0.3, 1.2, 2.9)
    advanced_demand.augment(data, c, geom)
    assert c["bottleneck"][0] and c["narrow_section"][0]
    assert any(
        a["type"] == "bottleneck" and a["crosses_seam"] for a in data["annotations"]
    )
    assert c["constriction"][-10] and c["expansion"][10]
