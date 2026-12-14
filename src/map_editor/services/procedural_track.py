"""Procedural track generation utilities."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from pathlib import Path
from typing import Iterable, Sequence

import yaml
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from map_editor.services import characteristics
from map_editor.services.alignment import align_centerline, align_profile
from map_editor.services.yaml_serializer import _parse_start_finish
from map_editor.exporters.centerline import CenterlineSample, export_centerline_csv, resample_centerline
from map_editor.models.annotations import LineSegment, MapAnnotations, Point2D, StartFinishLine
from map_editor.services.geometry_metadata import build_geometry_metadata, write_geometry_metadata
from map_editor.services.wall_extraction import export_walls_csv
from map_editor.services.yaml_serializer import MapYamlDocument, dump_map_yaml
from map_editor.services.track_profile import (
    build_track_profile, closed_length, export_track_profile, profile_metrics,
)

EPSILON = 1e-9  # floating-point near-zero threshold used throughout this module


@dataclass(frozen=True)
class TrackSpec:
    stem: str
    control_points: list[Point2D]
    track_width: float = 2.2
    centerline_spacing: float = 0.2
    resolution: float = 0.06
    padding: float = 5.0
    wall_thickness_px: int = 2
    wall_smoothing_passes: int = 0
    min_curvature_radius: float = 3.0
    min_wall_separation: float = 1.5
    occupied_thresh: float = 0.45
    free_thresh: float = 0.196
    negate: int = 0
    target_length: float | None = None
    provenance: dict = field(default_factory=dict)
    occupancy_mode: str = "walls"
    track_metadata: dict = field(default_factory=dict)
    finish_line: dict | None = None


class TrackSpecError(ValueError):
    """Raised when the track spec is invalid."""

    def __init__(self, message: str, *, metrics: dict | None = None):
        super().__init__(message)
        self.metrics = metrics


@dataclass
class TrackGeometry:
    samples: list[CenterlineSample]
    walls: list[list[Point2D]]
    profile: list[dict[str, float]]
    metrics: dict

    @property
    def centerline(self) -> list[Point2D]:
        return [Point2D(sample.x, sample.y) for sample in self.samples]


def load_track_spec(path: Path) -> TrackSpec:
    """Load a procedural track spec from YAML."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise TrackSpecError(f"Cannot read track spec: {exc}") from exc
    if not isinstance(data, dict):
        raise TrackSpecError("Track spec must be a YAML mapping.")

    stem = data.get("stem")
    if not isinstance(stem, str) or not stem.strip():
        raise TrackSpecError("Track spec requires a non-empty 'stem' string.")

    raw_points = data.get("control_points")
    if not isinstance(raw_points, list) or len(raw_points) < 4:
        raise TrackSpecError("Track spec requires at least 4 control_points.")

    points: list[Point2D] = []
    for index, entry in enumerate(raw_points):
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            raise TrackSpecError(f"control_points[{index}] must be [x, y].")
        try:
            x = float(entry[0])
            y = float(entry[1])
        except (TypeError, ValueError) as exc:
            raise TrackSpecError(f"control_points[{index}] must be numeric.") from exc
        points.append(Point2D(x, y))

    if not isinstance(data.get("provenance", {}), dict):
        raise TrackSpecError("provenance must be a mapping.")
    if not isinstance(data.get("track_metadata", {}), dict):
        raise TrackSpecError("track_metadata must be a mapping.")
    if data.get("schema_version", 1) != 1 or data.get("generator", "map_editor.closed_bspline.v1") != "map_editor.closed_bspline.v1":
        raise TrackSpecError("Unsupported generation recipe version or generator.")
    return TrackSpec(
        stem=stem.strip(),
        control_points=points,
        track_width=_read_float(data, "track_width", default=2.2, min_value=0.1),
        centerline_spacing=_read_float(data, "centerline_spacing", default=0.2, min_value=0.01),
        resolution=_read_float(data, "resolution", default=0.06, min_value=1e-4),
        padding=_read_float(data, "padding", default=5.0, min_value=0.0),
        wall_thickness_px=_read_int(data, "wall_thickness_px", default=2, min_value=1),
        wall_smoothing_passes=_read_int(data, "wall_smoothing_passes", default=0, min_value=0),
        min_curvature_radius=_read_float(data, "min_curvature_radius", default=3.0, min_value=0.1),
        min_wall_separation=_read_float(data, "min_wall_separation", default=1.5, min_value=0.1),
        occupied_thresh=_read_float(data, "occupied_thresh", default=0.45, min_value=0.0, max_value=1.0),
        free_thresh=_read_float(data, "free_thresh", default=0.196, min_value=0.0, max_value=1.0),
        negate=_read_int(data, "negate", default=0, min_value=0),
        target_length=(_read_float(data, "target_length", default=17.0, min_value=0.1)
                       if data.get("target_length") is not None else None),
        provenance=data.get("provenance", {}),
        occupancy_mode=data.get("occupancy_mode", "walls"),
        track_metadata=data.get("track_metadata", {}),
        finish_line=data.get("finish_line"),
    )


def build_oval_control_points(
    length: float,
    width: float,
    *,
    curve_amplitude: float = 0.0,
    curve_frequency: int = 2,
    point_count: int = 32,
) -> list[Point2D]:
    """Generate control points for an oval-like track centerline.

    Args:
        length: Bounding-box length of the oval in meters (end-to-end, positive).
        width: Bounding-box width of the oval in meters (side-to-side, positive).
        curve_amplitude: Sinusoidal offset applied normal to the oval (meters).
            0 = plain ellipse; typical range 0–10 m. Larger values create chicane-like shapes.
        curve_frequency: Number of full sine cycles around the oval (integer >= 1).
            2 = two bumps per lap (typical S-shape); higher values add more chicanes.
        point_count: Minimum number of sample points to generate (>= 8).
    """
    if length <= 0 or width <= 0:
        raise TrackSpecError("Oval length and width must be positive.")
    if point_count < 8:
        raise TrackSpecError("Oval point_count must be >= 8.")
    if curve_frequency < 1:
        raise TrackSpecError("curve_frequency must be >= 1.")

    a = length * 0.5
    b = width * 0.5
    points: list[Point2D] = []
    sample_count = max(point_count, curve_frequency * 16)
    for idx in range(sample_count):
        t = 2.0 * math.pi * idx / sample_count
        base_x = a * math.cos(t)
        base_y = b * math.sin(t)
        dx = -a * math.sin(t)
        dy = b * math.cos(t)
        normal_len = math.hypot(dx, dy)
        if normal_len <= EPSILON:
            nx, ny = 0.0, 0.0
        else:
            nx, ny = -dy / normal_len, dx / normal_len
        offset = curve_amplitude * math.sin(curve_frequency * t)
        points.append(Point2D(base_x + nx * offset, base_y + ny * offset))
    return points


def adjust_control_points_for_min_radius(
    control_points: Sequence[Point2D],
    min_curvature_radius: float,
    *,
    centerline_spacing: float = 0.2,
    max_iterations: int = 8,
) -> tuple[list[Point2D], float]:
    """Scale control points about their centroid to satisfy minimum curvature radius."""
    if not control_points:
        return [], 1.0
    points = [Point2D(pt.x, pt.y) for pt in control_points]
    centroid = Point2D(
        sum(pt.x for pt in points) / len(points),
        sum(pt.y for pt in points) / len(points),
    )
    total_scale = 1.0
    for _ in range(max_iterations):
        polyline = _sample_closed_bspline(points)
        samples = _resample_closed_polyline(polyline, centerline_spacing)
        if not samples:
            break
        centerline = [Point2D(sample.x, sample.y) for sample in samples]
        min_radius = _min_curvature_radius(centerline)
        if min_radius is None or min_radius >= min_curvature_radius:
            return points, total_scale
        scale = (min_curvature_radius / min_radius) * 1.05  # 5 % overshoot so next iteration satisfies the check
        points = [_scale_point(pt, centroid, scale) for pt in points]
        total_scale *= scale
    return points, total_scale


def adjust_oval_parameters_for_min_radius(
    length: float,
    width: float,
    *,
    curve_amplitude: float,
    curve_frequency: int,
    min_curvature_radius: float,
    centerline_spacing: float = 0.2,
    point_count: int = 32,
    max_iterations: int = 8,
) -> tuple[float, float, float, float]:
    """Scale oval parameters to satisfy minimum curvature radius."""
    total_scale = 1.0
    for _ in range(max_iterations):
        control_points = build_oval_control_points(
            length,
            width,
            curve_amplitude=curve_amplitude,
            curve_frequency=curve_frequency,
            point_count=point_count,
        )
        polyline = _sample_closed_bspline(control_points)
        samples = _resample_closed_polyline(polyline, centerline_spacing)
        if not samples:
            break
        centerline = [Point2D(sample.x, sample.y) for sample in samples]
        min_radius = _min_curvature_radius(centerline)
        if min_radius is None or min_radius >= min_curvature_radius:
            return length, width, curve_amplitude, total_scale
        scale = (min_curvature_radius / min_radius) * 1.02  # 2 % overshoot; smaller than control-point version because oval scaling is more predictable
        length *= scale
        width *= scale
        curve_amplitude *= scale
        total_scale *= scale
    return length, width, curve_amplitude, total_scale


def prepare_track_geometry(spec: TrackSpec) -> TrackGeometry:
    """Fit once, measure and validate the final geometry used by every export."""
    _validate_spec(spec)
    polyline = _sample_closed_bspline(spec.control_points, samples_per_segment=96)
    length = closed_length(polyline)
    if length <= EPSILON:
        raise TrackSpecError("Generated centerline is too short.")
    if spec.target_length is not None:
        scale = spec.target_length / length
        polyline = [Point2D(p.x * scale, p.y * scale) for p in polyline]
    samples = _resample_closed_polyline(polyline, spec.centerline_spacing)
    if len(samples) < 4:
        raise TrackSpecError("Generated centerline is too short.")
    centerline_points = [Point2D(sample.x, sample.y) for sample in samples]
    if spec.target_length is not None:
        # Fit the exported polyline length, including its closing segment.
        scale = spec.target_length / closed_length(centerline_points)
        centerline_points = [Point2D(p.x * scale, p.y * scale) for p in centerline_points]
    walls = _build_walls(centerline_points, spec.track_width)
    if spec.wall_smoothing_passes > 0:
        walls = [_smooth_closed_polyline(wall, spec.wall_smoothing_passes) for wall in walls]
    walls = _scale_walls_to_width(centerline_points, walls, spec.track_width)
    if spec.finish_line:
        aligned = align_centerline([(p.x, p.y) for p in centerline_points], _parse_start_finish(spec.finish_line))
        centerline_points = [Point2D(float(x), float(y)) for x, y in aligned.points]
    try:
        profile = build_track_profile(centerline_points, walls)
    except ValueError as exc:
        raise TrackSpecError(str(exc)) from exc
    metrics = profile_metrics(centerline_points, profile)
    try:
        _validate_centerline(centerline_points, spec)
        if _polyline_self_intersects(centerline_points):
            raise TrackSpecError("Centerline self-intersects.")
        _ensure_wall_constraints(walls, spec)
        if metrics["minimum_width_m"] < spec.min_wall_separation - 1e-6:
            raise TrackSpecError("Measured track width is below minimum wall separation.")
    except TrackSpecError as exc:
        raise TrackSpecError(str(exc), metrics=metrics) from exc
    samples = [CenterlineSample(p.x, p.y, row["heading_rad"])
               for p, row in zip(centerline_points, profile)]
    return TrackGeometry(samples, walls, profile, metrics)


def generate_track_bundle(spec: TrackSpec, output_dir: Path) -> Path:
    """Generate a full map bundle, plus a replayable recipe and track profile."""
    geometry = prepare_track_geometry(spec)
    return export_track_geometry(spec, geometry, output_dir)


def export_track_geometry(
    spec: TrackSpec, geometry: TrackGeometry, output_dir: Path, *,
    metadata_contract: dict | None = None, generation_recipe: dict | None = None,
) -> Path:
    """Export already prepared closed geometry without fitting or resampling it.

    Both backends use this writer. The legacy entry point and default recipe
    preserve their original ordering, values and artifact bytes.
    """
    samples, walls = geometry.samples, geometry.walls
    centerline_points = geometry.centerline

    image_bytes, width, height, origin_x, origin_y = _rasterize_walls(
        walls,
        resolution=spec.resolution,
        padding=spec.padding,
        thickness_px=spec.wall_thickness_px,
        occupancy_mode=spec.occupancy_mode,
    )
    if spec.occupancy_mode == "corridor":
        _validate_corridor_raster(centerline_points, image_bytes, width, height,
                                  origin_x, origin_y, spec.resolution)

    # Validate metadata before writing any artifacts.
    try:
        if metadata_contract is None:
            metadata_contract = build_geometry_metadata(spec, geometry.metrics)
        else:
            from map_editor.services.geometry_metadata import validate_geometry_metadata
            validate_geometry_metadata(metadata_contract)
    except ValueError as exc:
        raise TrackSpecError(f"Invalid track metadata: {exc}") from exc

    if generation_recipe is None:
        align_profile(geometry, metadata_contract)
    stem = spec.stem
    png_path = output_dir / f"{stem}.png"
    pgm_path = output_dir / f"{stem}.pgm"
    yaml_path = output_dir / f"{stem}.yaml"
    centerline_path = output_dir / f"{stem}_centerline.csv"
    walls_path = output_dir / f"{stem}_walls.csv"

    output_dir.mkdir(parents=True, exist_ok=True)
    if spec.negate:
        image_bytes = bytes(255 - value for value in image_bytes)
    _write_png(image_bytes, width, height, png_path)
    _write_pgm(image_bytes, width, height, pgm_path)
    export_centerline_csv(samples, centerline_path)
    export_walls_csv(walls, walls_path)
    export_track_profile(geometry.profile, output_dir / f"{stem}_track_profile.csv")
    _write_preview_overlay(
        centerline_points,
        walls,
        preview_path=output_dir / f"{stem}_preview.png",
        resolution=spec.resolution,
        padding=spec.padding,
        thickness_px=spec.wall_thickness_px,
        occupancy_mode=spec.occupancy_mode,
    )

    annotations = MapAnnotations(centerline=centerline_points,
                                 start_finish_line=(_parse_start_finish(spec.finish_line) if spec.finish_line
                                                    else build_finish_line(geometry)))
    document = MapYamlDocument(
        yaml_path=yaml_path,
        image=png_path.name,
        metadata=_build_metadata(spec, origin_x, origin_y),
        annotations=annotations,
        negate=spec.negate,
        extra_fields={"track_metadata": f"{stem}_metadata.json",
                      "occupancy": {"mode": spec.occupancy_mode,
                                    "outside_track": "occupied" if spec.occupancy_mode == "corridor" else "free",
                                    "marl_race_track_inverted": bool(spec.negate)}},
    )
    dump_map_yaml(document, destination=yaml_path)
    if generation_recipe is None:
        recipe = asdict(spec)
        if not spec.finish_line:
            recipe.pop("finish_line")
        recipe["control_points"] = [[float(point.x), float(point.y)] for point in spec.control_points]
        recipe.update({"schema_version": 1, "generator": "map_editor.closed_bspline.v1",
                       "coordinate_frame": "map", "closed": True})
    else:
        recipe = dict(generation_recipe)
    recipe.update({
        "achieved": geometry.metrics,
        "files": {
            "map": yaml_path.name, "image": png_path.name, "pgm": pgm_path.name,
            "centerline": centerline_path.name, "walls": walls_path.name,
            "track_profile": f"{stem}_track_profile.csv",
            "metadata": f"{stem}_metadata.json",
        },
    })
    (output_dir / f"{stem}_generation.yaml").write_text(
        yaml.safe_dump(recipe, sort_keys=False), encoding="utf-8")
    write_geometry_metadata(metadata_contract, output_dir / f"{stem}_metadata.json")
    characteristics.generate(characteristics.source_geometry(yaml_path, document))
    return yaml_path


def build_finish_line(geometry: TrackGeometry) -> StartFinishLine:
    """Span the final walls at s=0; forward follows centerline travel."""
    row = geometry.profile[0]
    point = geometry.centerline[0]
    dx, dy = math.cos(row["heading_rad"]), math.sin(row["heading_rad"])
    # Ray intersections remain correct after wall smoothing/width fitting.
    start = Point2D(point.x - dy * row["left_width_m"],
                    point.y + dx * row["left_width_m"])
    end = Point2D(point.x + dy * row["right_width_m"],
                  point.y - dx * row["right_width_m"])
    return StartFinishLine(LineSegment(start, end), Point2D(dx, dy), {"version": 1})


def generate_preview_image(spec: TrackSpec) -> QImage:
    """Build a preview overlay image without writing files."""
    geometry = prepare_track_geometry(spec)
    centerline_points, walls = geometry.centerline, geometry.walls
    if spec.occupancy_mode == "corridor":
        return _corridor_preview(centerline_points, walls, spec.resolution,
                                 spec.padding, spec.wall_thickness_px)

    width, height, origin_x, origin_y = _compute_raster_bounds(
        walls,
        resolution=spec.resolution,
        padding=spec.padding,
    )
    return _render_preview_overlay(
        centerline_points,
        walls,
        width=width,
        height=height,
        origin_x=origin_x,
        origin_y=origin_y,
        resolution=spec.resolution,
        thickness_px=spec.wall_thickness_px,
    )


def _sample_closed_bspline(points: Sequence[Point2D], samples_per_segment: int = 24) -> list[Point2D]:
    if len(points) < 4:
        return list(points)
    result: list[Point2D] = []
    count = len(points)
    step = 1.0 / samples_per_segment
    for i in range(count):
        p0 = points[(i - 1) % count]
        p1 = points[i % count]
        p2 = points[(i + 1) % count]
        p3 = points[(i + 2) % count]
        u = 0.0
        while u < 1.0:
            x, y = _bspline_point(p0, p1, p2, p3, u)
            result.append(Point2D(x, y))
            u += step
    if result:
        result.append(Point2D(result[0].x, result[0].y))
    return result


def _bspline_point(p0: Point2D, p1: Point2D, p2: Point2D, p3: Point2D, u: float) -> tuple[float, float]:
    u2 = u * u
    u3 = u2 * u
    b0 = (1 - u) ** 3 / 6.0
    b1 = (3 * u3 - 6 * u2 + 4) / 6.0
    b2 = (-3 * u3 + 3 * u2 + 3 * u + 1) / 6.0
    b3 = u3 / 6.0
    x = p0.x * b0 + p1.x * b1 + p2.x * b2 + p3.x * b3
    y = p0.y * b0 + p1.y * b1 + p2.y * b2 + p3.y * b3
    return x, y


def _resample_closed_polyline(points: Sequence[Point2D], spacing: float) -> list[CenterlineSample]:
    if len(points) < 2:
        return []
    closed = list(points)
    # _sample_closed_bspline already appends a closing duplicate; this guard handles
    # callers that supply a polyline without one.
    if closed[0].x != closed[-1].x or closed[0].y != closed[-1].y:
        closed.append(Point2D(closed[0].x, closed[0].y))
    samples = resample_centerline(closed, spacing)
    if len(samples) > 1:
        first = samples[0]
        last = samples[-1]
        if math.hypot(first.x - last.x, first.y - last.y) < spacing * 0.5:
            samples.pop()
    return samples


def _build_walls(centerline: Sequence[Point2D], track_width: float) -> list[list[Point2D]]:
    if len(centerline) < 2:
        return []
    half_width = track_width * 0.5
    normals = _compute_normals(centerline)
    left: list[Point2D] = []
    right: list[Point2D] = []
    for point, normal in zip(centerline, normals):
        nx, ny = normal
        left.append(Point2D(point.x + nx * half_width, point.y + ny * half_width))
        right.append(Point2D(point.x - nx * half_width, point.y - ny * half_width))
    return [left, right]


def _compute_normals(points: Sequence[Point2D]) -> list[tuple[float, float]]:
    normals: list[tuple[float, float]] = []
    count = len(points)
    for index in range(count):
        prev_pt = points[index - 1]
        next_pt = points[(index + 1) % count]
        dx = next_pt.x - prev_pt.x
        dy = next_pt.y - prev_pt.y
        length = math.hypot(dx, dy)
        if length <= EPSILON:
            normals.append((0.0, 0.0))
        else:
            normals.append((-dy / length, dx / length))
    return normals


def _rasterize_walls(
    walls: Iterable[Sequence[Point2D]],
    *,
    resolution: float,
    padding: float,
    thickness_px: int,
    occupancy_mode: str = "walls",
) -> tuple[bytes, int, int, float, float]:
    walls = list(walls)
    if occupancy_mode not in {"walls", "corridor"}:
        raise TrackSpecError("occupancy_mode must be 'walls' or 'corridor'.")
    if occupancy_mode == "corridor":
        # Keep every occupied boundary cell inside the map even at padding=0.
        padding = max(padding, (thickness_px // 2 + 1) * resolution)
    width, height, origin_x, origin_y = _compute_raster_bounds(
        walls,
        resolution=resolution,
        padding=padding,
    )

    pixels = bytearray([255] * (width * height))
    if occupancy_mode == "corridor":
        pixels = _fill_corridor(walls, width, height, origin_x, origin_y, resolution)
    to_pixel = _world_to_cell if occupancy_mode == "corridor" else _world_to_pixel

    for wall in walls:
        if len(wall) < 2:
            continue
        for start, end in zip(wall, [*wall[1:], wall[0]]):
            x0, y0 = to_pixel(start, origin_x, origin_y, resolution, height)
            x1, y1 = to_pixel(end, origin_x, origin_y, resolution, height)
            _draw_line(pixels, width, height, x0, y0, x1, y1, thickness_px)

    return bytes(pixels), width, height, origin_x, origin_y


def _world_to_cell(point, origin_x, origin_y, resolution, height):
    """Simulator cell ownership: floor in bottom-up local meters."""
    return (math.floor((point.x - origin_x) / resolution),
            height - 1 - math.floor((point.y - origin_y) / resolution))


def _fill_corridor(walls, width, height, origin_x, origin_y, resolution):
    """Even-odd scanline fill of the annulus; sample at cell centers."""
    pixels = bytearray(width * height)
    edges = [(a, b) for wall in walls for a, b in zip(wall, [*wall[1:], wall[0]])]
    for row in range(height):
        y = origin_y + (height - row - 0.5) * resolution
        crossings = sorted(a.x + (y - a.y) * (b.x - a.x) / (b.y - a.y)
                           for a, b in edges if (a.y > y) != (b.y > y))
        for left, right in zip(crossings[::2], crossings[1::2]):
            first = max(0, math.ceil((left - origin_x) / resolution - 0.5))
            stop = min(width, math.ceil((right - origin_x) / resolution - 0.5))
            if stop > first:
                pixels[row * width + first:row * width + stop] = bytes([255]) * (stop - first)
    return pixels


def _validate_corridor_raster(points, pixels, width, height, ox, oy, resolution):
    """Reject rasterizations that erase or break the exported centerline."""
    for a, b in zip(points, [*points[1:], points[0]]):
        count = max(1, math.ceil(math.hypot(b.x - a.x, b.y - a.y) / (resolution * 0.5)))
        for i in range(count + 1):
            p = Point2D(a.x + (b.x - a.x) * i / count, a.y + (b.y - a.y) * i / count)
            x, y = _world_to_cell(p, ox, oy, resolution, height)
            if not (0 <= x < width and 0 <= y < height) or pixels[y * width + x] != 255:
                raise TrackSpecError("Rasterization blocks the centerline; increase resolution or corridor width, or reduce wall thickness.")


def _world_to_pixel(
    point: Point2D,
    origin_x: float,
    origin_y: float,
    resolution: float,
    height: int,
) -> tuple[int, int]:
    px = int(round((point.x - origin_x) / resolution))
    py = int(round((height - 1) - (point.y - origin_y) / resolution))
    return px, py


_MAX_IMAGE_PIXELS = 32_768  # cap per dimension to prevent runaway memory with tiny resolution values


def _compute_raster_bounds(
    walls: Iterable[Sequence[Point2D]],
    *,
    resolution: float,
    padding: float,
) -> tuple[int, int, float, float]:
    points = [pt for wall in walls for pt in wall]
    if not points:
        raise TrackSpecError("Walls are empty; cannot rasterize.")
    min_x = min(p.x for p in points) - padding
    max_x = max(p.x for p in points) + padding
    min_y = min(p.y for p in points) - padding
    max_y = max(p.y for p in points) + padding
    width = max(1, math.ceil((max_x - min_x) / resolution))
    height = max(1, math.ceil((max_y - min_y) / resolution))
    if width > _MAX_IMAGE_PIXELS or height > _MAX_IMAGE_PIXELS:
        raise TrackSpecError(
            f"Raster image would be {width}×{height} px, exceeding the "
            f"{_MAX_IMAGE_PIXELS} px limit. Increase resolution or reduce track size."
        )
    return width, height, min_x, min_y


def _draw_line(
    pixels: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    thickness_px: int,
) -> None:
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    radius = max(0, thickness_px // 2)

    while True:
        _draw_point(pixels, width, height, x0, y0, radius)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x0 += sx
        if e2 < dx:
            err += dx
            y0 += sy


def _draw_point(
    pixels: bytearray,
    width: int,
    height: int,
    x: int,
    y: int,
    radius: int,
) -> None:
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            px = x + dx
            py = y + dy
            if 0 <= px < width and 0 <= py < height:
                pixels[py * width + px] = 0


def _write_png(pixels: bytes, width: int, height: int, path: Path) -> None:
    image = QImage(pixels, width, height, width, QImage.Format_Grayscale8)
    if image.isNull():
        raise TrackSpecError("Failed to allocate PNG image.")
    if not image.save(str(path), "PNG"):
        raise TrackSpecError(f"Failed to save PNG: {path}")


def _write_preview_overlay(
    centerline: Sequence[Point2D],
    walls: Sequence[Sequence[Point2D]],
    *,
    preview_path: Path,
    resolution: float,
    padding: float,
    thickness_px: int,
    occupancy_mode: str = "walls",
) -> None:
    if occupancy_mode == "corridor":
        image = _corridor_preview(centerline, walls, resolution, padding, thickness_px)
        if not image.save(str(preview_path), "PNG"):
            raise TrackSpecError(f"Failed to save preview PNG: {preview_path}")
        return
    width, height, origin_x, origin_y = _compute_raster_bounds(
        walls,
        resolution=resolution,
        padding=padding,
    )
    image = _render_preview_overlay(
        centerline,
        walls,
        width=width,
        height=height,
        origin_x=origin_x,
        origin_y=origin_y,
        resolution=resolution,
        thickness_px=thickness_px,
    )
    if not image.save(str(preview_path), "PNG"):
        raise TrackSpecError(f"Failed to save preview PNG: {preview_path}")


def _corridor_preview(centerline, walls, resolution, padding, thickness_px):
    pixels, width, height, ox, oy = _rasterize_walls(
        walls, resolution=resolution, padding=padding, thickness_px=thickness_px,
        occupancy_mode="corridor")
    image = QImage(pixels, width, height, width, QImage.Format_Grayscale8).convertToFormat(QImage.Format_RGB888)
    painter = QPainter(image)
    try:
        painter.setPen(QPen(QColor(0, 200, 200), max(1, thickness_px)))
        _draw_polyline(painter, centerline, ox, oy, resolution, height,
                       close=True, cell_coordinates=True)
    finally:
        painter.end()
    return image


def _render_preview_overlay(
    centerline: Sequence[Point2D],
    walls: Sequence[Sequence[Point2D]],
    *,
    width: int,
    height: int,
    origin_x: float,
    origin_y: float,
    resolution: float,
    thickness_px: int,
) -> QImage:
    image = QImage(width, height, QImage.Format_RGB888)
    image.fill(QColor(230, 230, 230))
    painter = QPainter(image)
    try:
        wall_pen = QPen(QColor(0, 0, 0), max(1, thickness_px))
        painter.setPen(wall_pen)
        for wall in walls:
            _draw_polyline(painter, wall, origin_x, origin_y, resolution, height, close=True)
        center_pen = QPen(QColor(0, 200, 200), max(1, thickness_px))
        painter.setPen(center_pen)
        _draw_polyline(painter, centerline, origin_x, origin_y, resolution, height, close=True)
    finally:
        painter.end()
    return image


def _draw_polyline(
    painter: QPainter,
    points: Sequence[Point2D],
    origin_x: float,
    origin_y: float,
    resolution: float,
    height: int,
    *,
    close: bool = False,
    cell_coordinates: bool = False,
) -> None:
    if len(points) < 2:
        return
    to_pixel = _world_to_cell if cell_coordinates else _world_to_pixel
    coords = [
        to_pixel(point, origin_x, origin_y, resolution, height)
        for point in points
    ]
    for (x0, y0), (x1, y1) in zip(coords[:-1], coords[1:]):
        painter.drawLine(x0, y0, x1, y1)
    if close:
        x0, y0 = coords[-1]
        x1, y1 = coords[0]
        painter.drawLine(x0, y0, x1, y1)


def _write_pgm(pixels: bytes, width: int, height: int, path: Path) -> None:
    header = f"P5\n{width} {height}\n255\n".encode("ascii")
    path.write_bytes(header + pixels)


def _build_metadata(spec: TrackSpec, origin_x: float, origin_y: float):
    from map_editor.models.map_bundle import MapMetadata

    return MapMetadata(
        resolution=spec.resolution,
        origin_x=origin_x,
        origin_y=origin_y,
        origin_theta=0.0,
        occupied_thresh=spec.occupied_thresh,
        free_thresh=spec.free_thresh,
    )


def _read_float(
    data: dict,
    key: str,
    *,
    default: float,
    min_value: float | None = None,
    max_value: float | None = None,
) -> float:
    raw = data.get(key, default)
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise TrackSpecError(f"'{key}' must be a number.") from exc
    if not math.isfinite(value):
        raise TrackSpecError(f"'{key}' must be finite.")
    if min_value is not None and value < min_value:
        raise TrackSpecError(f"'{key}' must be >= {min_value}.")
    if max_value is not None and value > max_value:
        raise TrackSpecError(f"'{key}' must be <= {max_value}.")
    return value


def _read_int(
    data: dict,
    key: str,
    *,
    default: int,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int:
    raw = data.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise TrackSpecError(f"'{key}' must be an integer.") from exc
    if min_value is not None and value < min_value:
        raise TrackSpecError(f"'{key}' must be >= {min_value}.")
    if max_value is not None and value > max_value:
        raise TrackSpecError(f"'{key}' must be <= {max_value}.")
    return value


__all__ = [
    "adjust_control_points_for_min_radius",
    "adjust_oval_parameters_for_min_radius",
    "build_oval_control_points",
    "TrackSpec",
    "TrackSpecError",
    "generate_track_bundle",
    "generate_preview_image",
    "load_track_spec",
    "prepare_track_geometry",
]


def _validate_spec(spec: TrackSpec) -> None:
    if not spec.stem.strip() or spec.stem in (".", "..") or any(c in spec.stem for c in "/\\"):
        raise TrackSpecError("Stem must be a non-empty filename without directories.")
    if len(spec.control_points) < 4 or not all(
        math.isfinite(p.x) and math.isfinite(p.y) for p in spec.control_points
    ):
        raise TrackSpecError("At least four finite control points are required.")
    for name in ("track_width", "centerline_spacing", "resolution",
                 "min_curvature_radius", "min_wall_separation"):
        value = getattr(spec, name)
        if not math.isfinite(value) or value <= 0:
            raise TrackSpecError(f"{name} must be finite and positive.")
    if spec.target_length is not None and (
        not math.isfinite(spec.target_length) or spec.target_length <= 0
    ):
        raise TrackSpecError("target_length must be finite and positive.")
    if not math.isfinite(spec.padding) or spec.padding < 0:
        raise TrackSpecError("padding must be finite and nonnegative.")
    if spec.wall_thickness_px < 1 or spec.wall_smoothing_passes < 0:
        raise TrackSpecError("Invalid wall thickness or smoothing passes.")
    if spec.negate not in (0, 1):
        raise TrackSpecError("negate must be 0 or 1.")
    if spec.occupancy_mode not in {"walls", "corridor"}:
        raise TrackSpecError("occupancy_mode must be 'walls' or 'corridor'.")
    if not (0 < spec.free_thresh < spec.occupied_thresh < 1):
        raise TrackSpecError("Thresholds must satisfy 0 < free_thresh < occupied_thresh < 1 for binary occupancy.")


def _validate_centerline(points: Sequence[Point2D], spec: TrackSpec) -> None:
    if spec.track_width < spec.min_wall_separation:
        raise TrackSpecError(
            f"track_width {spec.track_width:.2f} < min_wall_separation {spec.min_wall_separation:.2f}."
        )
    if len(points) < 3:
        return
    for index in range(len(points)):
        prev_pt = points[index - 1]
        cur_pt = points[index]
        next_pt = points[(index + 1) % len(points)]
        if math.hypot(next_pt.x - cur_pt.x, next_pt.y - cur_pt.y) <= EPSILON:
            raise TrackSpecError("Centerline has a zero-length segment.")
        radius = _curvature_radius(prev_pt, cur_pt, next_pt)
        if radius is not None and radius < spec.min_curvature_radius - 1e-3:
            raise TrackSpecError(
                f"Curvature radius {radius:.2f} m below minimum {spec.min_curvature_radius:.2f} m."
            )


def _curvature_radius(a: Point2D, b: Point2D, c: Point2D) -> float | None:
    ab = math.hypot(b.x - a.x, b.y - a.y)
    bc = math.hypot(c.x - b.x, c.y - b.y)
    ca = math.hypot(a.x - c.x, a.y - c.y)
    if ab <= EPSILON or bc <= EPSILON or ca <= EPSILON:
        return None
    area = abs((b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)) * 0.5
    if area <= EPSILON:
        return None
    return (ab * bc * ca) / (4.0 * area)


def _scale_point(point: Point2D, origin: Point2D, scale: float) -> Point2D:
    return Point2D(
        origin.x + (point.x - origin.x) * scale,
        origin.y + (point.y - origin.y) * scale,
    )


def _min_curvature_radius(points: Sequence[Point2D]) -> float | None:
    if len(points) < 3:
        return None
    min_radius: float | None = None
    for index in range(len(points)):
        prev_pt = points[index - 1]
        cur_pt = points[index]
        next_pt = points[(index + 1) % len(points)]
        radius = _curvature_radius(prev_pt, cur_pt, next_pt)
        if radius is None:
            continue
        if min_radius is None or radius < min_radius:
            min_radius = radius
    return min_radius


def _ensure_wall_constraints(
    walls: Sequence[Sequence[Point2D]],
    spec: TrackSpec,
) -> None:
    if len(walls) < 2:
        raise TrackSpecError("Expected two walls for track generation.")
    for wall in walls:
        if _polyline_self_intersects(wall):
            raise TrackSpecError("Wall polyline self-intersects; adjust control points or width.")
    left, right = walls[0], walls[1]
    if len(left) == len(right):
        for i in range(len(left)):
            separation = math.hypot(left[i].x - right[i].x, left[i].y - right[i].y)
            if separation < spec.min_wall_separation - 1e-6:
                raise TrackSpecError(
                    f"Wall separation {separation:.3f} m at point {i} is below "
                    f"minimum {spec.min_wall_separation:.3f} m; increase track width or reduce curvature."
                )
    for a, b in zip(left, [*left[1:], left[0]]):
        for c, d in zip(right, [*right[1:], right[0]]):
            if _segments_intersect(a, b, c, d):
                raise TrackSpecError("Track boundaries intersect; reduce width or change the layout.")


def _polyline_self_intersects(points: Sequence[Point2D]) -> bool:
    if len(points) < 4:
        return False
    closed = list(points)
    if closed[0].x != closed[-1].x or closed[0].y != closed[-1].y:
        closed.append(Point2D(closed[0].x, closed[0].y))
    seg_count = len(closed) - 1
    for i in range(seg_count):
        a1 = closed[i]
        a2 = closed[i + 1]
        for j in range(i + 1, seg_count):
            if j == i + 1:
                continue
            if i == 0 and j == seg_count - 1:
                continue
            b1 = closed[j]
            b2 = closed[j + 1]
            if _segments_intersect(a1, a2, b1, b2):
                return True
    return False


def _segments_intersect(a1: Point2D, a2: Point2D, b1: Point2D, b2: Point2D) -> bool:
    # Nearly collinear disjoint edges can straddle the orientation tolerance.
    if (max(a1.x, a2.x) < min(b1.x, b2.x) or max(b1.x, b2.x) < min(a1.x, a2.x)
            or max(a1.y, a2.y) < min(b1.y, b2.y) or max(b1.y, b2.y) < min(a1.y, a2.y)):
        return False

    def orientation(p: Point2D, q: Point2D, r: Point2D) -> int:
        val = (q.y - p.y) * (r.x - q.x) - (q.x - p.x) * (r.y - q.y)
        if abs(val) < EPSILON:
            return 0
        return 1 if val > 0 else 2

    def on_segment(p: Point2D, q: Point2D, r: Point2D) -> bool:
        return min(p.x, r.x) <= q.x <= max(p.x, r.x) and min(p.y, r.y) <= q.y <= max(p.y, r.y)

    o1 = orientation(a1, a2, b1)
    o2 = orientation(a1, a2, b2)
    o3 = orientation(b1, b2, a1)
    o4 = orientation(b1, b2, a2)

    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and on_segment(a1, b1, a2):
        return True
    if o2 == 0 and on_segment(a1, b2, a2):
        return True
    if o3 == 0 and on_segment(b1, a1, b2):
        return True
    if o4 == 0 and on_segment(b1, a2, b2):
        return True
    return False


def _smooth_closed_polyline(points: Sequence[Point2D], passes: int) -> list[Point2D]:
    if passes <= 0 or len(points) < 3:
        return list(points)
    smoothed = list(points)
    count = len(smoothed)
    for _ in range(passes):
        new_points: list[Point2D] = []
        for i in range(count):
            prev_pt = smoothed[i - 1]
            cur_pt = smoothed[i]
            next_pt = smoothed[(i + 1) % count]
            new_points.append(
                Point2D(
                    (prev_pt.x + cur_pt.x + next_pt.x) / 3.0,
                    (prev_pt.y + cur_pt.y + next_pt.y) / 3.0,
                )
            )
        smoothed = new_points
    return smoothed


def _scale_walls_to_width(
    centerline: Sequence[Point2D],
    walls: Sequence[Sequence[Point2D]],
    target_width: float,
) -> list[list[Point2D]]:
    if len(walls) < 2:
        return [list(wall) for wall in walls]
    half_width = target_width * 0.5
    left, right = walls[0], walls[1]
    if len(left) != len(centerline) or len(right) != len(centerline):
        raise TrackSpecError(
            f"Wall arrays (len {len(left)}, {len(right)}) do not match "
            f"centerline length ({len(centerline)}); cannot scale walls."
        )
    scaled_left: list[Point2D] = []
    scaled_right: list[Point2D] = []
    for idx, point in enumerate(centerline):
        left_vec = Point2D(left[idx].x - point.x, left[idx].y - point.y)
        right_vec = Point2D(right[idx].x - point.x, right[idx].y - point.y)
        scaled_left.append(_scale_vector(point, left_vec, half_width))
        scaled_right.append(_scale_vector(point, right_vec, half_width))
    return [scaled_left, scaled_right]


def _scale_vector(origin: Point2D, vector: Point2D, target_length: float) -> Point2D:
    length = math.hypot(vector.x, vector.y)
    if length <= EPSILON:
        return Point2D(origin.x, origin.y)
    scale = target_length / length
    return Point2D(origin.x + vector.x * scale, origin.y + vector.y * scale)
