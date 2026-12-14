"""Directed finite gates, arc coordinates and export integrity."""
import json
import math

import numpy as np
import pytest
import yaml

from map_editor.models.annotations import LineSegment, Point2D, StartFinishLine
from map_editor.services import characteristics
from map_editor.services.alignment import (
    align_bundle, align_centerline, arc_lengths, contains, rebase_maneuvers, validate_partition,
)
from map_editor.services.technical_analysis import read_centerline
from map_editor.services.track_characterization import characterize

LOOP = [(0, 0), (4, 0), (4, 4), (0, 4)]


def gate(start, end, direction):
    return StartFinishLine(LineSegment(Point2D(*start), Point2D(*end)), Point2D(*direction))


@pytest.mark.parametrize("line,first,offset", [
    (gate((-1, -1), (1, 1), (1, -1)), (0, 0), 0),
    (gate((3, 1), (5, -1), (1, 1)), (4, 0), 4),
    (gate((1.25, -1), (1.25, 1), (1, 0)), (1.25, 0), 1.25),
    (gate((-1, 1), (1, 1), (0, -1)), (0, 1), 15),
])
def test_gate_and_idempotence(line, first, offset):
    result = align_centerline([*LOOP, LOOP[0]], line)
    assert tuple(result.points[0]) == first and result.finish_s == offset
    assert arc_lengths(result.points)[-1] == 16
    assert set(LOOP) <= set(map(tuple, result.points))
    again = align_centerline(result.points, line)
    assert again.offset == 0 and np.array_equal(result.points, again.points)


def test_direction_and_ambiguity():
    line = gate((2, -1), (2, 1), (1, 0))
    with pytest.raises(ValueError, match="direction"):
        align_centerline(LOOP[::-1], line)
    with pytest.raises(ValueError, match="Missing"):
        align_centerline(LOOP, gate((2, 1), (2, 3), (1, 0)))
    with pytest.raises(ValueError, match="Ambiguous"):
        align_centerline([(0, 0), (4, 0), (4, 1), (1, 1), (1, 2), (4, 2),
                          (4, 3), (0, 3)], gate((2, -1), (2, 4), (1, 0)))
    assert align_centerline(LOOP, gate((2, -1), (2, 5), (-1, 0))).finish_s == 10


def test_open_terminal():
    xy = np.array([[0., 0.], [2., 0.], [5., 0.]])
    result = align_centerline(xy, gate((4, -1), (4, 1), (1, 0)), closed=False)
    assert result.finish_s == 4 and result.offset == 0
    data = characterize(result.points, "line", "hash", closed=False)
    assert data["global_metrics"]["length_m"] == 5
    assert contains(data["segments"][0], 5, length=5, closed=False)
    assert not contains(data["segments"][0], 6, length=5, closed=False)


def test_wrap_rebase_and_coverage():
    meta = dict(measured=dict(length_m=16), maneuvers=[
        dict(s_start_m=0, s_end_m=4, length_m=4), dict(s_start_m=4, s_end_m=0, length_m=12)])
    rebase_maneuvers(meta, np.array([0., 2., 6., 10., 14., 16.]), 2.)
    assert meta["maneuvers"][0] == dict(s_start_m=14, s_end_m=2, length_m=4, wraps_seam=True)
    data = characterize(np.array(LOOP)*2, "loop", "hash")
    validate_partition(data)
    assert data["segments"][0]["crosses_seam"]
    for point in [0., 32., *(s["start_m"] for s in data["segments"])]:
        assert sum(contains(s, point, length=32.) for s in data["segments"]) == 1
    data["segments"][1]["start_m"] += .1
    with pytest.raises(ValueError):
        validate_partition(data)


def test_bundle_reindex_roundtrip_and_digests(tmp_path):
    path = tmp_path/"test.yaml"
    x = math.sqrt(2.)
    path.write_text(yaml.safe_dump(dict(image="test.png", origin=[0,0,0], resolution=.1,
        annotations=dict(centerline=[list(p) for p in LOOP],
                         finish_line=dict(start=[x,-1], end=[x,1], direction=[1,0])))))
    align_bundle(path)
    machine, human = characteristics.report_paths(path)
    source = characteristics.source_geometry(path)
    characteristics.generate(source)
    assert read_centerline(tmp_path/"test_centerline.csv")[0,0] == x
    assert yaml.safe_load(path.read_text())["annotations"]["centerline"][0][0] == x
    snapshot = {p:p.read_bytes() for p in tmp_path.iterdir()}
    align_bundle(path)
    characteristics.generate(characteristics.source_geometry(path))
    assert all(p.read_bytes() == content for p, content in snapshot.items())
    human.write_text("tampered")
    assert characteristics.inspect_reports(source)[0] == "Invalid"
    assert json.loads(machine.read_text())["source_geometry_sha256"] == source.checksum


def test_runtime_checksums(tmp_path):
    from map_editor.services.composite_statistics import coordinate_fingerprint
    from map_editor.services.runtime_inventory import inventory

    path = tmp_path / "loop.yaml"
    path.write_text(yaml.safe_dump(dict(image="loop.png", origin=[0, 0, 0], resolution=.1,
        annotations=dict(centerline=[list(p) for p in LOOP],
                         finish_line=dict(start=[-1, -1], end=[1, 1], direction=[1, -1])))))
    align_bundle(path)
    source = characteristics.source_geometry(path)
    report = characteristics.generate(source)
    fingerprint = coordinate_fingerprint([Point2D(*p) for p in LOOP], 0.)
    meta = dict(measured=dict(length_m=16), maneuvers=[],
                provenance=dict(identity=dict(coordinate_fingerprint=fingerprint)))
    (tmp_path / "meta.json").write_text(json.dumps(meta))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(dict(accepted=[dict(map=path.name, metadata="meta.json")])))
    inventory(tmp_path, update=True)
    inventory(tmp_path)
    entry = json.loads(manifest.read_text())["accepted"][0]
    assert entry["source_geometry_sha256"] == source.checksum
    assert entry["result_sha256"] == report["result_sha256"]
    (tmp_path / "loop.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        inventory(tmp_path)
