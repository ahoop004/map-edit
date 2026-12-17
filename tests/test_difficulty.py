"""Driving demand profiles use the same longitudinal frame as the turn reports."""

import json

import numpy as np
import pytest
from PIL import Image

from map_editor.services import characteristics, difficulty
from map_editor.services.track_characterization import characterize


def test_speed_bounds_and_braking_across_finish():
    k = np.zeros(300)
    k[10] = 0.8
    vehicle = difficulty.Vehicle()
    speed = difficulty.speed_profile(k, 0.1, vehicle, True)
    accel = (np.roll(speed, -1) ** 2 - speed**2) / 0.2
    assert speed[10] == pytest.approx(np.sqrt(10))
    assert accel[-1] == pytest.approx(-vehicle.braking_mps2)
    assert accel.max() <= vehicle.acceleration_mps2 + 1e-10
    assert accel.min() >= -vehicle.braking_mps2 - 1e-10
    assert speed.max() <= vehicle.max_speed_mps
    np.testing.assert_allclose(
        np.roll(speed, 35), difficulty.speed_profile(np.roll(k, 35), 0.1, vehicle, True)
    )


def test_bend_tags_and_overlapping_sequences():
    k = np.zeros(400)
    k[10:90] = np.linspace(0.1, 0.4, 80)
    k[110:190] = -k[10:90][::-1]
    k[210:290] = 0.1 + 0.3 * np.sin(np.linspace(0, 2 * np.pi, 80)) ** 2
    masks = difficulty.demand_masks(
        k, k * 0, k * 0, k * 0, 0.1, True, difficulty.Vehicle()
    )
    for tag, i in [
        ("decreasing_radius", 50),
        ("increasing_radius", 150),
        ("double_apex", 250),
        ("rapid_reversal", 150),
        ("technical_sequence", 150),
    ]:
        assert masks[tag][i]


@pytest.mark.parametrize("closed", [True, False])
def test_bundle_exports(tmp_path, closed):
    path = tmp_path / "demo.yaml"
    t = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    xy = (
        np.column_stack([15 * np.cos(t), 5 * np.sin(t)])
        if closed
        else np.array([[0.0, 0.0], [20.0, 0.0]])
    )
    source = characteristics.Source(path, xy, tmp_path / "absent.csv", "sha", closed)
    geometry = characterize(xy, "demo", "sha", closed=closed)
    occupancy = tmp_path / "demo.png"
    occupancy.write_bytes(b"preserve")
    difficulty.generate(source, geometry)
    data = json.loads((tmp_path / "demo_difficulty.json").read_text())
    profile = np.genfromtxt(tmp_path / "demo_difficulty.csv", delimiter=",", names=True)
    assert occupancy.read_bytes() == b"preserve"
    with Image.open(tmp_path / "demo_annotations.png") as im:
        im.verify()
    assert data["difficulty"]["overall"] == pytest.approx(profile["difficulty"].mean())
    assert data["difficulty"]["width_difficulty"] is None
    assert sum(data["weights"].values()) == pytest.approx(1)
    s = profile["s_m"]
    assert np.allclose(np.diff(s), data["step_m"])
    assert (s[-1] < data["length_m"]) == closed
    assert any(a["crosses_seam"] for a in data["annotations"]) == closed
    for tag in difficulty.TAGS:
        mask = np.zeros(len(s), bool)
        for interval in data["annotations"]:
            if interval["type"] != tag:
                continue
            start = s >= interval["start_m"] - 1e-8
            end = s < interval["end_m"] - 1e-8
            if not closed and interval["end_m"] == data["length_m"]:
                end[-1] = True
            mask |= start | end if interval["crosses_seam"] else start & end
            assert set(interval["related_segments"]) <= {
                seg["id"] for seg in geometry["segments"]
            }
        np.testing.assert_array_equal(mask, profile[tag])
