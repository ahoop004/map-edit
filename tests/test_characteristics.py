"""Focused characterization and editor lifecycle checks."""
import json

import numpy as np
import pytest
from PySide6.QtGui import QImage

from map_editor.commands import AddSpawnPointCommand, SetCenterlineCommand
from map_editor.models.annotations import MapAnnotations, Point2D, Pose2D, SpawnPoint
from map_editor.models.map_bundle import MapBundle, MapMetadata
from map_editor.services import characteristics as reports
from map_editor.services.map_loader import MapBundleLoader
from map_editor.ui.main_window import MainWindow


def test_periodic_partition_csv_fallback_and_status(tmp_path):
    path = tmp_path/"oval.yaml"
    path.write_text("image: oval.png\nresolution: 0.05\norigin: [0,0,0]\n")
    t = np.linspace(-np.pi/2, np.pi/2, 100)
    arc = np.column_stack((10+4*np.cos(t), 4*np.sin(t)))
    xy = np.roll(np.vstack((arc, -arc)), 50, axis=0)
    center = tmp_path/"oval_centerline.csv"
    np.savetxt(center, xy, header="x,y", comments="", delimiter=",")
    source = reports.source_geometry(path)
    result = reports.generate(source)
    assert result["features"]["hairpin"]["count"] == 2
    assert result["global_metrics"]["width_m"]["mean"] is None
    assert sum(f["percentage"] for f in result["features"].values()) == pytest.approx(100)
    segments = result["segments"]
    assert sum(s["crosses_seam"] for s in segments) == 1
    for i, segment in enumerate(segments):
        assert segments[i-1]["end_m"] == pytest.approx(segment["start_m"])
    machine, human = reports.report_paths(path)
    original = machine.read_bytes(), human.read_bytes()
    reports.generate(source)
    assert original == (machine.read_bytes(), human.read_bytes())
    assert reports.inspect_reports(source) == ("Current", result)
    np.savetxt(center, xy*2, header="x,y", comments="", delimiter=",")
    assert reports.inspect_reports(reports.source_geometry(path))[0] == "Outdated"
    machine.write_text("{}")
    assert reports.inspect_reports(source)[0] == "Invalid"
    human.unlink()
    assert reports.inspect_reports(source)[0] == "Incomplete"


def test_editor_reports_follow_geometry_only(tmp_path, qapp, monkeypatch):
    image = tmp_path/"map.png"
    assert QImage(100, 100, QImage.Format_RGB32).save(str(image))
    path = tmp_path/"map.yaml"
    nodes = [Point2D(0,0), Point2D(4,0), Point2D(4,4), Point2D(0,4)]
    loader = MapBundleLoader()
    loader.save_bundle(MapBundle(image, path, MapMetadata.default(), MapAnnotations(centerline=nodes)))
    window = MainWindow()
    panel = window._track_metrics_panel
    machine, _ = reports.report_paths(path)
    window._apply_loaded_bundle(loader.load_from_yaml(path))
    assert panel.generate.isEnabled() and not machine.exists()
    panel.generate.click()
    old = json.loads(machine.read_text())
    window._apply_loaded_bundle(loader.load_from_yaml(path))
    assert panel.status.text() == "Current"
    panel.overlay.setChecked(True)
    assert window._map_viewer._feature_paths
    context = window._annotation_context
    window._undo_stack.push(SetCenterlineCommand(context, nodes[::-1]))
    assert "Stale" in panel.status.text() and not window._map_viewer._feature_paths
    window._undo_stack.undo()
    assert panel.status.text() == "Current"
    window._undo_stack.redo()
    assert window._save_map_bundle()
    assert json.loads(machine.read_text())["source_geometry_sha256"] != old["source_geometry_sha256"]
    monkeypatch.setattr(reports, "generate", lambda *_: pytest.fail("Unexpected regeneration"))
    spawn = SpawnPoint("start", Pose2D(1, 1, 0))
    window._undo_stack.push(AddSpawnPointCommand(window._annotation_context, spawn))
    assert window._save_map_bundle()
    assert panel.status.text() == "Current"
    window.close()


def test_repeated_opposing_bends_are_paired_across_seam():
    from map_editor.services.track_characterization import _partition, Thresholds

    # Three pairs with no intervening coast, plus a straight. The central
    # lobes match more closely than the outer ones, but must not strand them.
    k = np.repeat([.25, -.25, .25, -.25, .25, -.25, 0.], [34, 35, 35, 36, 36, 37, 60])
    k = np.roll(k, -15)
    runs = list(_partition(k, k*.1, .1, Thresholds()))
    assert sorted(kind for kind, *_ in runs) == ["s_curve"]*3 + ["straight"]
    assert sum(len(run) for _, run, _ in runs) == len(k)


@pytest.mark.parametrize("degrees, expected", [(12, "slight_"), (45, ""), (90, "hard_")])
@pytest.mark.parametrize("sign, direction", [(1, "left"), (-1, "right")])
def test_directional_bend_across_seam_and_short_coast(degrees, expected, sign, direction):
    from map_editor.services.track_characterization import _partition, Thresholds

    k = np.roll(np.repeat([sign*np.radians(degrees)/2, 0.], [20, 10]), -10)
    runs = list(_partition(k, k*.1, .1, Thresholds()))
    assert [(kind, directions) for kind, _, directions in runs] == [
        ("straight", []), (expected+direction, [direction])]


def test_double_apex_hairpin_and_straight_jitter():
    from map_editor.services.track_characterization import _partition, Thresholds

    k = np.repeat([.31, .05, .31, 0., -.04, 0.], [50, 1, 50, 10, 8, 10])
    runs = list(_partition(k, k*.1, .1, Thresholds()))
    assert [(kind, len(run)) for kind, run, _ in runs] == [("hairpin", 101), ("straight", 28)]


def test_broad_circle_and_short_open_straight():
    from map_editor.services.track_characterization import characterize

    theta = np.linspace(0, 2*np.pi, 1000, endpoint=False)
    circle = 55*np.column_stack((np.cos(theta), np.sin(theta)))
    assert [r["type"] for r in characterize(circle, "", "")["segments"]] == ["sweeper"]
    line = np.array([[0., 0.], [1., 0.]])
    assert characterize(line, "", "", closed=False)["segments"][0]["type"] == "straight"
