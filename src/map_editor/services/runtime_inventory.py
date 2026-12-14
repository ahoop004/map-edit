"""Verify or refresh a marl_race runtime distribution after characterization."""
import hashlib
import json

from map_editor.models.annotations import Point2D
from . import characteristics as reports
from .alignment import arc_lengths, rebase_maneuvers
from .composite_statistics import coordinate_fingerprint


def check(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")


def inventory(root, update=False):
    manifest = root/"manifest.json"
    data = json.loads(manifest.read_text())
    check(len(data["accepted"]) == data.get("requested_tracks", len(data["accepted"])), "Missing manifest entries")
    for entry in data["accepted"]:
        path = root/entry["map"]
        metadata = root/entry["metadata"]
        machine, human = reports.report_paths(path)
        source = reports.source_geometry(path)
        status, report = reports.inspect_reports(source)
        check(status == "Current", f"{status} characterization {path}")
        meta = json.loads(metadata.read_text())
        xy = source.points
        check(coordinate_fingerprint([Point2D(x, y) for x, y in xy], 0.) ==
              meta["provenance"]["identity"]["coordinate_fingerprint"], f"Fingerprint mismatch {path}")
        rebase_maneuvers(meta, arc_lengths(xy))
        meta["provenance"]["source_geometry_sha256"] = report["source_geometry_sha256"]
        if update:
            write_json(metadata, meta)
        check(json.loads(metadata.read_text()) == meta, f"Stale metadata {path}")
        values = dict(characteristics=str(machine.relative_to(root)),
                      characteristics_text=str(human.relative_to(root)),
                      source_geometry_sha256=report["source_geometry_sha256"],
                      result_sha256=report["result_sha256"])
        if update:
            entry.update(values)
        check(all(entry.get(k) == v for k, v in values.items()), f"Stale manifest {path}")
    if update:
        write_json(manifest, data)
    sums = root/"SHA256SUMS"
    files = sorted(p for p in root.rglob("*") if p.is_file() and p != sums)
    contents = "".join(f"{sha(p)}  {p.relative_to(root)}\n" for p in files)
    if update:
        sums.write_text(contents)
    check(sums.read_text() == contents, "Runtime checksum inventory differs")
