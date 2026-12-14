#!/usr/bin/env python3
"""Audit the runtime distribution against its pre-alignment Git revision."""
import argparse
import csv
import io
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from map_editor.services.runtime_inventory import check, inventory, sha
from map_editor.services import characteristics as reports
from map_editor.services.alignment import (
    align_bundle, align_centerline, arc_lengths, contains, document_alignment,
    validate_partition,
)
from map_editor.services.yaml_serializer import load_map_yaml


def deviation(old, new, offset, closed):
    """Piecewise linear curves attain maximum separation at a knot of either curve."""
    a, b = arc_lengths(old, closed), arc_lengths(new, closed)
    if closed:
        old, new = np.vstack([old, old[0]]), np.vstack([new, new[0]])
    def error(points, s, ref, t):
        if closed:
            s = s % t[-1]
        interp = np.column_stack([np.interp(s, t, column) for column in ref.T])
        return float(np.linalg.norm(points-interp, axis=1).max())
    return max(error(new, b+offset, old, a), error(old, a-offset, new, b))


def classification_delta(before, after, offset):
    """Compare labels by physical overlap, including both sides of each seam."""
    length = after["global_metrics"]["length_m"]
    cuts = {0., length}
    for report, shift in ((before, offset), (after, 0)):
        cuts.update((s["start_m"]-shift) % length for s in report["segments"])
    cuts = sorted(cuts)
    def label(report, s):
        return next(seg["type"] for seg in report["segments"] if contains(
            seg, s, length=report["global_metrics"]["length_m"], closed=after["closed"]))
    changes = {}
    for a, b in zip(cuts, cuts[1:]):
        midpoint = (a+b)/2
        old, new = label(before, midpoint+offset), label(after, midpoint)
        if old != new:
            key = f"{old}→{new}"
            changes[key] = changes.get(key, 0.)+b-a
    return {k: round(v, 6) for k, v in changes.items() if v > 1e-6}


def runtime(path, source, finish, distances):
    from env.centerline_state import CenterlineRuntimeState
    from utils.map_loader import MapLoader
    from utils.centerline import prepare_centerline_geometry, project_to_centerline

    loaded = MapLoader().load(dict(map_dir=str(path.parent), map_yaml=path.name))
    state = CenterlineRuntimeState()
    state.set_centerline(loaded.centerline)
    geo = prepare_centerline_geometry(state.points)
    check(all(array.dtype == np.float64 for array in (
        loaded.centerline, state.points, geo.points, geo.segment_vectors,
        geo.segment_lengths, geo.arc_lengths)), "Runtime lost float64 precision")
    check(geo.closed == source.closed and len(geo.arc_lengths) == len(distances), "Runtime topology differs")
    check(np.array_equal(geo.points, source.points), "Runtime points differ")
    zero = project_to_centerline(geo, source.points[0], 0.).arc_length
    check(zero == 0, "Runtime origin does not project to zero")
    xy = geo.points
    hit = align_centerline(xy, finish, closed=geo.closed)
    if geo.closed:
        point = hit.points[0]
    else:
        point = np.array([np.interp(hit.finish_s, arc_lengths(xy, False), col) for col in xy.T])
    projected = project_to_centerline(geo, point, 0.).arc_length
    if geo.closed and projected > geo.total_length/2:
        projected -= geo.total_length
    expected = 0. if geo.closed else hit.finish_s
    check(abs(projected-expected) <= 1e-10, "Runtime finish projection differs")
    check(max(abs(geo.arc_lengths-distances)) <= 1e-10, "Runtime arc lengths differ")
    return dict(runtime_length_delta_m=geo.total_length-distances[-1],
                runtime_max_arc_error_m=max(abs(geo.arc_lengths-distances)),
                runtime_origin_s_m=zero, runtime_finish_s_m=projected,
                runtime_gate_error_m=min(hit.finish_s, arc_lengths(xy)[-1]-hit.finish_s)
                if geo.closed else abs(hit.finish_s-document_alignment(load_map_yaml(path), source.points).finish_s))


def audit(root, path, revision):
    def previous(file):
        return subprocess.check_output(["git", "-C", str(root), "show", f"{revision}:{file.relative_to(root)}"])

    center = path.with_name(path.stem+"_centerline.csv")
    old = np.loadtxt(io.BytesIO(previous(center)), delimiter=",", skiprows=1, usecols=(0, 1))
    machine, human = reports.report_paths(path)
    prior = json.loads(previous(machine))
    original = yaml.safe_load(previous(path))
    current = yaml.safe_load(path.read_text())
    nodes = current["annotations"].pop("centerline", None)
    original["annotations"].pop("centerline", None)
    check(original == current, "Physical map annotations changed")
    for file in path.parent.iterdir():
        if file.suffix in (".pgm", ".png") or file.name.endswith("_walls.csv"):
            check(previous(file) == file.read_bytes(), "Raster or wall geometry changed")
    doc = load_map_yaml(path)
    before = document_alignment(doc, old)
    source = reports.source_geometry(path, doc)
    closed, xy = source.closed, source.points
    after = document_alignment(doc, xy)
    check(np.array_equal(before.points, xy), "Unexpected geometry edit")
    check(after.closed == closed, "Changed topology")
    distance = arc_lengths(xy, closed)
    length = float(distance[-1])
    check(min(np.diff(distance)) > 0, "Duplicate vertices")
    check(after.offset == 0, "Wrong origin")
    error = deviation(old, xy, before.offset, closed)
    csv_error = float(abs(xy-nodes).max()) if nodes else None
    check(error <= 1e-5 and (csv_error or 0.) <= 1e-6, "Geometry deviation")
    finish = doc.annotations.start_finish_line
    a, b = finish.segment.start, finish.segment.end
    ab = np.array([b.x-a.x, b.y-a.y])
    delta = xy[0]-[a.x, a.y]
    gate = np.linalg.norm(delta-np.clip(delta@ab/(ab@ab), 0., 1.)*ab) if closed else 0.
    check(gate <= 1e-5, "Origin off gate")
    status, data = reports.inspect_reports(source)
    check(status == "Current", f"Report {status}")
    check(data["closed"] == closed, "Report topology differs")
    validate_partition(data)
    segments = data["segments"]
    coverage = abs(sum(s["length_m"] for s in segments)-length)
    check(coverage <= 1e-5 and abs(data["global_metrics"]["length_m"]-length) <= 1e-5, "Length error")
    check(abs(sum(v["percentage"] for v in data["features"].values())-100) < 1e-8, "Coverage error")
    meta = path.with_name(path.stem+"_metadata.json")
    if meta.exists():
        baseline, metadata = json.loads(previous(meta)), json.loads(meta.read_text())
        check(len(baseline["maneuvers"]) == len(metadata["maneuvers"]), "Maneuver count")
        items = metadata["maneuvers"]
        for i, (old_item, item) in enumerate(zip(baseline["maneuvers"], items)):
            check(item["id"] == old_item["id"] and item["type"] == old_item["type"], "Maneuver identity")
            check(item["s_start_m"] == items[i-1]["s_end_m"], "Maneuver continuity")
            for key in ("s_start_m", "s_end_m"):
                diff = (item[key]+before.offset-old_item[key]+length/2) % length-length/2
                check(abs(diff) < 1e-8, "Maneuver shifted")
    profile = path.with_name(path.stem+"_profile.csv")
    if profile.exists():
        rows = np.loadtxt(profile, delimiter=",", skiprows=1)
        check(np.array_equal(rows[:, 1:3], xy) and max(abs(rows[:, 0]-distance[:-1])) < 1e-9, "Profile drift")
    files = [path, center, machine, human]
    files.extend(p for p in (profile, meta) if p.exists())
    hashes = list(map(sha, files))
    align_bundle(path)
    reports.generate(reports.source_geometry(path, doc))
    check(hashes == list(map(sha, files)), "Second pass changed files")
    changes = classification_delta(prior, data, before.offset)
    return dict(map=path.stem, topology="closed" if closed else "open",
                old_start_m=old[0].tolist(), start_m=xy[0].tolist(),
                old_finish_s_m=before.finish_s, finish_s_m=after.finish_s,
                alignment_error_m=gate if closed else abs(after.finish_s-before.finish_s),
                old_length_m=arc_lengths(old, closed)[-1], length_m=length,
                max_geometry_deviation_m=error, max_yaml_csv_error_m=csv_error,
                **runtime(path, source, finish, distance),
                old_segments=len(prior["segments"]), segments=len(segments),
                features={k:[v["count"],round(v["percentage"],5)] for k,v in data["features"].items()},
                at_zero=segments[0]["id"]+" "+segments[0]["type"],
                wraps=sum(s["crosses_seam"] for s in segments), coverage_error_m=coverage,
                changed_m=sum(changes.values()), changes=changes, geometry_checksum="PASS", status="PASS")


def write_audit(folder, rows, revision):
    folder.mkdir(parents=True, exist_ok=True)
    keys = list(dict.fromkeys(k for row in rows for k in row))
    def fmt(v):
        if isinstance(v, (list, dict)):
            return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        return "" if v is None else v
    with (folder/"map_alignment.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows({k:fmt(v) for k,v in r.items()} for r in rows)
    lines = ["# Map alignment audit", "", f"Baseline `{revision}`. All distances are in metres.",
             f"{sum(r['status']=='PASS' for r in rows)} of {len(rows)} bundles passed.", "",
             "Closed tracks begin at the forward finite gate crossing. Open tracks begin at their first vertex. "
             "Distances increase in travel order. Intervals include their start and exclude their end, except for the final open endpoint. "
             "A wrapping interval owns zero and is listed first. Width and curvature use the canonical float64 arc grid.",
             "", "Blank YAML deviations mean the bundle uses only CSV. Runtime checks require float64 from CSV loading through environment storage and projection. "
             "Runtime finish positions on loops are signed offsets modulo lap length. Open alignment error measures physical finish displacement.",
             "", "Feature entries give count and percentage. Changes compare interval overlap at the same physical positions, after removing the old origin offset.", ""]
    passed = [r for r in rows if r["status"] == "PASS"]
    if passed:
        lines.extend([
            "## Results", "",
            f"Segments changed from {sum(r['old_segments'] for r in passed):,} to {sum(r['segments'] for r in passed):,}. "
            f"{sum(r['wraps'] for r in passed)} features wrap through zero. "
            f"Changed classifications cover {sum(r['changed_m'] for r in passed):.3f} m of {sum(r['length_m'] for r in passed):,.3f} m.",
            "",
            "| Maximum error | Metres |", "|---|---:|",
            *[f"| {label} | {max(abs(r[k] or 0) for r in passed):.9g} |" for label, k in (
                ("Float64 gate alignment", "alignment_error_m"),
                ("Geometry after accounting for reindexing", "max_geometry_deviation_m"),
                ("CSV versus YAML where both exist", "max_yaml_csv_error_m"),
                ("Segment coverage", "coverage_error_m"),
                ("Runtime gate alignment", "runtime_gate_error_m"),
                ("Runtime cumulative distance", "runtime_max_arc_error_m"))],
            "", "Runtime cumulative distance compares every vertex with the exported float64 geometry. "
            "Observation conversion happens separately from projection.",
            "", "## Verification", "",
            "The baseline CSV defines the original runtime polyline. The audit compares the old and new piecewise linear paths at the combined knots "
            "after shifting by the crossing distance. Each pair of intervening spans is linear, so the endpoint maximum bounds the entire span. "
            "It checks gate direction, unchanged physical annotations and image and wall bytes, maneuver IDs and endpoints, half-open coverage, "
            "report hashes and a second byte-identical alignment and characterization pass. Runtime columns use MapLoader, prepare_centerline_geometry "
            "and project_to_centerline. The old finish values here use float64, which explains small differences from the earlier simulator audit.",
            ""])
    for r in rows:
        lines.extend([f"## {r['map']} · {r['status']}", ""])
        if r["status"] != "PASS":
            lines.extend([r["reason"], ""])
            continue
        lines.extend([f"{r['topology'].capitalize()} · start {r['old_start_m']} → {r['start_m']} · finish s {r['old_finish_s_m']:.10g} → {r['finish_s_m']:.10g} · length {r['old_length_m']:.12g} → {r['length_m']:.12g}.",
                      "", f"- Alignment error {r['alignment_error_m']:.4g}, maximum shape deviation {r['max_geometry_deviation_m']:.4g}, YAML/CSV deviation {fmt(r['max_yaml_csv_error_m']) or 'N/A'}, geometry checksum {r['geometry_checksum']}.",
                      f"- Runtime length change {r['runtime_length_delta_m']:.6g}, maximum arc error {r['runtime_max_arc_error_m']:.6g}, finish s {r['runtime_finish_s_m']:.8g}, gate error {r['runtime_gate_error_m']:.5g}.",
                      f"- Segments {r['old_segments']} → {r['segments']}, origin in {r['at_zero']}, wraps {r['wraps']}, coverage error {r['coverage_error_m']:.4g}.",
                      "- "+", ".join(f"{k} {v[0]} ({v[1]:.3f}%)" for k,v in r["features"].items())+".",
                      "- Changed labels " + (", ".join(f"{k} {v:.4f} m" for k,v in r["changes"].items()) or "none")+".", ""])
    (folder/"map_alignment.md").write_text("\n".join(lines)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--baseline", required=True, help="Original marl_race Git revision")
    parser.add_argument("--output", type=Path, default=Path("reports"))
    parser.add_argument("--refresh-inventory", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    sys.path.insert(0, str(root/"src"))
    if args.refresh_inventory:
        inventory(root/"maps_generated", True)
    rows = []
    inventory(root/"maps_generated")
    for folder in ("maps", "maps_generated"):
        for path in sorted((root/folder).rglob("*.yaml")):
            if path.name.endswith("_generation.yaml"):
                continue
            try:
                row = audit(root, path, args.baseline)
            except Exception as exc:
                row = dict(map=path.stem, status="FAIL", reason=str(exc))
                print(row, flush=True)
            rows.append(row)
    write_audit(args.output, rows, args.baseline)
    inventory(root/"maps_generated")
    print(len(rows), "checked")
    return int(any(r["status"] != "PASS" for r in rows))


if __name__ == "__main__":
    sys.exit(main())
