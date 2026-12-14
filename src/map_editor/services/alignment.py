"""Canonical metre coordinates for directed map polylines."""
from dataclasses import dataclass
import math
import csv
import json
import yaml

import numpy as np

from map_editor.exporters.centerline import CenterlineSample, export_centerline_csv
from .yaml_serializer import load_map_yaml

EPS = 1e-10


def arc_lengths(points, closed=True):
    xy = np.asarray(points, dtype=np.float64)
    edges = np.roll(xy, -1, axis=0)-xy if closed else np.diff(xy, axis=0)
    return np.r_[0., np.cumsum(np.linalg.norm(edges, axis=1), dtype=np.float64)]


def _cross(a, b):
    return a[..., 0]*b[..., 1] - a[..., 1]*b[..., 0]


@dataclass(frozen=True)
class Alignment:
    points: np.ndarray
    closed: bool
    finish_s: float | None
    # Source vertex indices, with a possible fractional index for a new crossing.
    indices: np.ndarray

    @property
    def offset(self):
        return self.finish_s if self.closed else 0.

    def samples(self, velocities=None):
        xy = self.points
        tangent = np.roll(xy, -1, axis=0)-np.roll(xy, 1, axis=0)
        if not self.closed:
            tangent[0], tangent[-1] = xy[1]-xy[0], xy[-1]-xy[-2]
        for (x, y), (dx, dy), index in zip(xy, tangent, self.indices):
            velocity = None
            if velocities is not None:
                i = int(index)
                velocity = velocities[i]
                if index != i:
                    other = velocities[(i+1) % len(velocities)]
                    velocity = None if velocity is None or other is None else velocity+(index-i)*(other-velocity)
            yield CenterlineSample(float(x), float(y), math.atan2(dy, dx), velocity)


def align_centerline(points, finish, *, closed=True):
    """Intersect finite segments in float64. Never reverse, refit or resample.

    A vertex belongs to the outgoing edge. A directed crossing must travel
    through the gate in the annotated direction. Reject tangencies and ties.
    """
    xy = np.asarray(points, dtype=np.float64)
    if xy.ndim != 2 or xy.shape[1] != 2 or not len(xy) or not np.isfinite(xy).all():
        raise ValueError("Expected finite centerline coordinates")
    indices = np.flatnonzero(np.r_[True, np.linalg.norm(np.diff(xy, axis=0), axis=1) > EPS])
    if closed and np.linalg.norm(xy[indices[-1]]-xy[0]) <= EPS:
        indices = indices[:-1]
    xy = xy[indices]
    if len(xy) < (3 if closed else 2):
        raise ValueError("Too few distinct centerline vertices")
    if finish is None:
        if closed:
            raise ValueError("Missing finish line")
        return Alignment(xy, False, None, indices)
    a, b = finish.segment.start, finish.segment.end
    origin = np.array([a.x, a.y], dtype=float)
    gate = np.array([b.x, b.y])-origin
    width = np.linalg.norm(gate)
    if not np.isfinite(width) or width <= EPS:
        raise ValueError("Invalid finite finish line")
    gate /= width
    direction = finish.direction
    forward = np.array([direction.x, direction.y]) if direction else None
    side = _cross(xy-origin, gate)
    side[abs(side) <= EPS] = 0
    along = (xy-origin) @ gate
    s = arc_lengths(xy, closed)
    hits = []
    conflict = False
    for i in range(len(s)-1):
        j = (i+1) % len(xy)
        if side[i] == side[j] == 0:
            if min(along[i], along[j]) <= width and max(along[i], along[j]) >= 0:
                raise ValueError("Ambiguous collinear finish overlap")
            continue
        if side[i]*side[j] > 0 or (side[j] == 0 and (closed or j != len(xy)-1)):
            continue
        t = float(side[i]/(side[i]-side[j]))
        u = along[i]+t*(along[j]-along[i])
        if not -EPS <= u <= width+EPS:
            continue
        if t == 0 and (i or closed) and side[i-1]*side[j] >= 0:
            continue
        edge = xy[j]-xy[i]
        if forward is not None and (edge @ forward <= 0 or _cross(edge, gate)*_cross(forward, gate) <= 0):
            conflict = True
            continue
        hits.append((i, j, t, float(s[i]+t*(s[i+1]-s[i]))))
    if not hits:
        raise ValueError("Finish direction conflicts with travel" if conflict else "Missing finite finish crossing")
    if len(hits) != 1:
        raise ValueError("Ambiguous forward finish crossings")
    i, j, t, offset = hits[0]
    if closed:
        start = i if t == 0 else j
        first = xy[i]+t*(xy[j]-xy[i])
        index = indices[i]+t
        xy, indices = np.roll(xy, -start, axis=0), np.roll(indices, -start)
        if t:
            xy, indices = np.vstack([first, xy]), np.r_[index, indices]
    return Alignment(xy, closed, offset, indices)


def document_alignment(document, points=None):
    """Editable nodes take precedence. An explicit closed flag overrides inference."""
    if points is None:
        points = [(p.x, p.y) for p in document.annotations.centerline]
    xy = np.asarray(points, dtype=float)
    closed = document.extra_fields.get("closed")
    if closed is None:
        closed = bool(len(xy) >= 3 and np.linalg.matrix_rank(xy-xy[0]) >= 2)
    return align_centerline(xy, document.annotations.start_finish_line, closed=closed)


def contains(segment, s, *, closed=True, length):
    """Half-open intervals, with the last open interval owning its endpoint."""
    if closed:
        s %= length
    elif s == length:
        return segment["end_m"] == length
    if segment["crosses_seam"]:
        return s >= segment["start_m"] or s < segment["end_m"]
    return segment["start_m"] <= s < segment["end_m"]


def validate_partition(data):
    length = data["global_metrics"]["length_m"]
    segments, closed = data["segments"], data["closed"]
    if not segments or not contains(segments[0], 0., closed=closed, length=length):
        raise ValueError("First segment must own the origin")
    cursor = segments[0]["start_m"]
    for i, seg in enumerate(segments):
        start, end = seg["start_m"], seg["end_m"]
        wrap = seg["crosses_seam"]
        if not (0 <= start < length and 0 <= end <= length and start == cursor):
            raise ValueError("Gap or overlap in segment partition")
        if wrap and (i or not closed or end >= start):
            raise ValueError("Invalid seam crossing")
        expected = (length-start)+end if wrap else end-start
        if expected <= 0 or not math.isclose(expected, seg["length_m"], abs_tol=1e-10, rel_tol=0):
            raise ValueError("Invalid segment length")
        cursor = end
    if cursor != (segments[0]["start_m"] or length):
        raise ValueError("Incomplete segment partition")


def align_bundle(path, *, csv_authority=False):
    """Synchronize an existing map in place, preserving all nongeometry YAML data."""
    document = load_map_yaml(path)
    center = path.with_name(path.stem+"_centerline.csv")
    rows = []
    if center.exists():
        with center.open() as handle:
            rows = list(csv.DictReader(handle))
    csv_xy = np.array([(float(r["x"]), float(r["y"])) for r in rows])
    nodes = np.array([(p.x, p.y) for p in document.annotations.centerline])
    if len(nodes) and len(rows) and not np.array_equal(nodes, csv_xy):
        if nodes.shape != csv_xy.shape or np.max(abs(nodes-csv_xy)) > 1e-6:
            raise ValueError("Conflicting YAML and CSV centerlines")
    points = csv_xy if not len(nodes) or (csv_authority and len(rows)) else nodes
    if not len(points):
        raise ValueError("No centerline")
    result = document_alignment(document, points)
    update_csv = not np.array_equal(result.points, csv_xy)
    update_yaml = len(nodes) and not np.array_equal(result.points, nodes)
    if update_csv or update_yaml:
        velocities = [float(r["velocity"]) if r.get("velocity") else None for r in rows]
        samples = list(result.samples(velocities or None))
        if update_csv and result.closed and result.offset:
            update_distance_files(path, result)
        if update_yaml:
            raw = yaml.safe_load(path.read_text())
            raw["annotations"]["centerline"] = result.points.tolist()
            path.write_text(yaml.safe_dump(raw, sort_keys=False))
        if update_csv:
            export_centerline_csv(samples, center)
    return result


def rebase_maneuvers(metadata, distances, offset=0.):
    """Move distance labels with the seam. Keep generator IDs and inventory order."""
    lap = float(distances[-1])
    if abs(lap-metadata["measured"]["length_m"]) > 1e-5:
        raise ValueError("Reindexing cannot change the physical lap length")

    def position(s):
        value = (s-offset) % lap
        i = int(np.argmin(abs(distances-value)))
        if abs(distances[i]-value) <= EPS*10:
            return float(distances[i]) if i != len(distances)-1 else 0.
        return value

    metadata["measured"].update(length_m=lap, sample_count=len(distances)-1)
    def shift(item):
        if isinstance(item, list):
            for value in item:
                shift(value)
            return
        if not isinstance(item, dict):
            return
        if "s_m" in item:
            item["s_m"] = position(item["s_m"])
        if not {"s_start_m", "s_end_m", "length_m"} <= item.keys():
            for value in item.values():
                shift(value)
            return
        start, end = position(item["s_start_m"]), position(item["s_end_m"])
        length = end-start if end > start else (lap-start)+end
        if abs(length-item["length_m"]) > 1e-5:
            raise ValueError("Reindexing changed maneuver extent")
        item.update(s_start_m=start, s_end_m=end, wraps_seam=end <= start, length_m=length)
        if "length_m" in item.get("measured", {}):
            item["measured"]["length_m"] = length

    shift(metadata["maneuvers"])
    shift(metadata.get("provenance", {}))


def update_distance_files(path, alignment):
    """Rebase existing sidecars when an edited gate changes a saved loop's origin."""
    from .track_profile import build_track_profile, export_track_profile, profile_metrics
    from map_editor.models.annotations import Point2D

    def asset(suffix):
        return path.with_name(path.stem+suffix)

    distances = arc_lengths(alignment.points)
    meta_path = asset("_metadata.json")
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else None
    if meta:
        rebase_maneuvers(meta, distances, alignment.offset)
    profile = next((asset(s) for s in ("_profile.csv", "_track_profile.csv") if asset(s).exists()), None)
    if profile:
        walls = {}
        with asset("_walls.csv").open() as stream:
            for row in csv.DictReader(stream):
                if row["vertex_id"].isdigit():
                    walls.setdefault(row["wall_id"], []).append(Point2D(float(row["x"]), float(row["y"])))
        points = [Point2D(float(x), float(y)) for x, y in alignment.points]
        rows = build_track_profile(points, list(walls.values()))
        export_track_profile(rows, profile)
        metrics = profile_metrics(points, rows)
        recipe = asset("_generation.yaml")
        if recipe.exists():
            spec = yaml.safe_load(recipe.read_text())
            spec["achieved"] = metrics
            if spec.get("generator") == "map_editor.closed_bspline.v1":
                spec["finish_line"] = yaml.safe_load(path.read_text())["annotations"]["finish_line"]
                if asset("_reference.pgm").exists():
                    spec["files"]["pgm"] = asset("_reference.pgm").name
            recipe.write_text(yaml.safe_dump(spec, sort_keys=False))
        if meta:
            meta["measured"].update(metrics)
    if meta:
        meta_path.write_text(json.dumps(meta, indent=2, allow_nan=False)+"\n")
        evaluation = asset("_evaluation.csv")
        if evaluation.exists():
            from .composite_statistics import contains, evaluation_rows
            if "composite_statistics" in meta["provenance"]:
                evaluate = evaluation_rows(meta)
            else:
                def evaluate(s):
                    item = next(a for a in meta["maneuvers"] if contains(a, s))
                    return dict(s_m=s, maneuver_id=item["id"], family=item["type"],
                                composition_role=item["requested"]["composition_role"],
                                distance_to_boundary_m=(item["s_end_m"]-s) % distances[-1],
                                evaluation_only=True)
            with evaluation.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(evaluate(0.)))
                writer.writeheader()
                writer.writerows(evaluate(float(s)) for s in distances[:-1])


def align_profile(geometry, metadata):
    """Use one cumulative sum for CSV profile rows and all interval boundaries."""
    distances = arc_lengths([(p.x, p.y) for p in geometry.centerline])
    for row, s in zip(geometry.profile, distances[:-1], strict=True):
        row["s_m"] = float(s)
    geometry.metrics["length_m"] = float(distances[-1])
    rebase_maneuvers(metadata, distances)
