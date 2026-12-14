"""Bundle input, freshness checks and derived artifacts for track characterization."""
import csv
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np

from .alignment import document_alignment, validate_partition
from .technical_analysis import read_centerline, resample, wall_measurements
from .track_characterization import ALGORITHM, SCHEMA, Thresholds, characterize
from .yaml_serializer import load_map_yaml


def report_paths(path):
    return tuple(path.with_name(f"{path.stem}_characteristics.{ext}") for ext in ("json", "txt"))


def published(path):
    return any((parent/"dataset_recipe.json").is_file() for parent in path.resolve().parents)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _encode(data):
    return json.dumps(data, indent=2, allow_nan=False, sort_keys=True) + "\n"


@dataclass
class Source:
    path: Path
    points: np.ndarray
    walls: Path
    checksum: str
    closed: bool


def source_geometry(path, document=None):
    """Use editable YAML nodes first, falling back to the F110 CSV."""
    path = Path(path)
    document = document or load_map_yaml(path)
    nodes = document.annotations.centerline
    center = path.with_name(path.stem+"_centerline.csv")
    walls = path.with_name(path.stem+"_walls.csv")
    if nodes:
        points = np.array([(p.x, p.y) for p in nodes], dtype=float)
    elif center.is_file():
        points = read_centerline(center)
    else:
        raise ValueError("No centerline")
    if document.annotations.start_finish_line is not None or document.extra_fields.get("closed") is False:
        alignment = document_alignment(document, points)
        if not np.array_equal(points, alignment.points):
            raise ValueError("Align the saved centerline to the finish line before characterization")
        closed = alignment.closed
    else:
        # Geometry-only drafts have no gate until the editor places one.
        closed = True
    if closed and (len(points) < 4 or not np.isfinite(points).all()
                   or np.linalg.matrix_rank(points-points[0]) < 2):
        raise ValueError("Invalid closed centerline")
    if nodes and center.is_file() and not np.array_equal(points, read_centerline(center)):
        raise ValueError("CSV and YAML centerlines differ. Re-export the bundle.")
    m = document.metadata
    frame = np.array([m.resolution, m.origin_x, m.origin_y, m.origin_theta], dtype="<f8")
    digest = hashlib.sha256(frame.tobytes()+points.astype("<f8").tobytes())
    if walls.is_file():
        digest.update(walls.read_bytes())
    return Source(path, points, walls, digest.hexdigest(), closed)


def summary(data):
    g = data["global_metrics"]
    w = g["width_m"]
    width = ("unavailable" if w["mean"] is None else
             "{mean:.2f} ± {std:.2f} m (range {min:.2f}–{max:.2f} m)".format(**w))
    radius = g["minimum_radius_m"]
    label = "Lap" if data["closed"] else "Open track length"
    return (f"{label} {g['length_m']:.2f} m\nWidth {width}\n"
            f"Mean |κ| {g['mean_abs_curvature_inv_m']:.3f}, peak {g['peak_abs_curvature_inv_m']:.3f}, "
            f"RMS {g['rms_curvature_inv_m']:.3f} m⁻¹\n"
            f"Minimum radius {f'{radius:.2f} m' if radius else 'unavailable'}\n"
            f"Absolute heading change {g['absolute_heading_change_rad']:.2f} rad\n"
            f"Curvature variation {g['curvature_variation_inv_m2']:.3f} m⁻²\n"
            f"Transitions per 100 m {g['transitions_per_100_m']:.2f}")


def render(data):
    lines = [data["map_id"], f"Schema {data['schema_version']}   Algorithm {data['algorithm_version']}",
             "Geometry SHA-256 " + data["source_geometry_sha256"], "", summary(data), "",
             "Feature      Count   Meters    Share   Mean m    Max m   Mean |κ|   Peak |κ|   Mean sev   Max sev   L/R"]
    for kind, f in sorted(data["features"].items()):
        values = [f[k] for k in ("mean_length_m","max_length_m","mean_abs_curvature_inv_m",
                                  "peak_abs_curvature_inv_m","mean_severity","max_severity")]
        stats = "".join(f"{v:9.3f}" if v is not None else f"{'–':>9}" for v in values)
        lines.append(f"{kind:12} {f['count']:5} {f['length_m']:8.2f} {f['percentage']:7.2f}%"
                     f"{stats}   {f['left']}/{f['right']}")
    lines.extend(["", "Severity = " + data["severity_definition"], "",
                  "Segment       Feature       Start m   End m   Length m   Severity   Directions (* wraps)"])
    for s in data["segments"]:
        lines.append(f"{s['id']:13} {s['type']:12} {s['start_m']:8.2f} {s['end_m']:8.2f}"
                     f"{s['length_m']:10.2f} {s['severity']:10.3f}   {'/'.join(s['directions'])}"
                     + (" *" if s["crosses_seam"] else ""))
    return "\n".join(line.rstrip() for line in lines)+"\n"


def inspect_reports(source, parameters=Thresholds()):
    machine, human = report_paths(source.path)
    if not machine.exists() and not human.exists():
        return "Missing", None
    if not machine.is_file() or not human.is_file():
        return "Incomplete", None
    try:
        data = json.loads(machine.read_text(encoding="utf-8"))
        if (data["schema_version"] != SCHEMA or data["algorithm_version"] != ALGORITHM
                or data["parameters"] != asdict(parameters) or data["map_id"] != source.path.stem
                or data["source_geometry_sha256"] != source.checksum):
            return "Outdated", None
        # Cover every field, including measurements omitted from the concise text.
        digest = data.pop("result_sha256")
        if digest != _digest(_encode(data).encode()) or human.read_text(encoding="utf-8") != render(data):
            return "Invalid", None
        validate_partition(data)
        data["result_sha256"] = digest
        return "Current", data
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return "Invalid", None


def generate(source, parameters=Thresholds()):
    widths = []
    if source.closed and source.walls.is_file():
        try:
            measured = wall_measurements(source.points, source.walls, parameters.width_spacing_m)
            widths = measured.get("normal_ray_corridor_width_m", {}).get("values", [])
        except (ValueError, TypeError, KeyError, csv.Error, FloatingPointError):
            pass  # malformed optional contours cannot supply a width
    data = characterize(source.points, source.path.stem, source.checksum, widths, parameters, closed=source.closed)
    data["result_sha256"] = _digest(_encode(data).encode())
    machine, human = report_paths(source.path)
    with tempfile.TemporaryDirectory(dir=machine.parent) as tmp:
        for dest, content in ((human, render(data)), (machine, _encode(data))):
            staging = Path(tmp)/dest.name
            staging.write_text(content, encoding="utf-8")
            staging.replace(dest)
    return data


def replay_inventory(path, replay_dir):
    """Keep derived artifacts separate from the frozen native recipe inventory."""
    hashes = {}
    for file in report_paths(path):
        content = file.read_bytes()
        if replay_dir and (replay_dir/file.name).read_bytes() != content:
            raise ValueError(f"Characterization replay changed {file.name}")
        hashes[file.name] = _digest(content)
    return hashes


def overlay_paths(source, data):
    """Use the same arc grid on the original, unsmoothed map coordinates."""
    if not source.closed:
        return [(data["segments"][0]["type"], source.points)]
    xy, step, _ = resample(source.points, data["parameters"]["spacing_m"])
    paths = []
    for segment in data["segments"]:
        start = round(segment["start_m"]/step)
        count = round(segment["length_m"]/step)
        paths.append((segment["type"], xy[np.arange(start, start+count+1) % len(xy)]))
    return paths
