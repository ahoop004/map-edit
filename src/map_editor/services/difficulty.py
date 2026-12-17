"""Overlapping demand annotations in the existing finish-relative source frame."""

import json
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import find_peaks

from .technical_analysis import (
    periodic_geometry,
    periodic_runs,
    resample,
    wall_measurements,
)

TAGS = (
    "decreasing_radius",
    "increasing_radius",
    "double_apex",
    "rapid_reversal",
    "technical_sequence",
    "recovery_zone",
    "heavy_braking_zone",
    "acceleration_zone",
    "high_speed_section",
    "high_speed_entry",
    "low_speed_section",
    "high_steering_demand",
)
WEIGHTS = {
    "corner_severity": 0.25,
    "direction_changes": 0.15,
    "braking_demand": 0.20,
    "width_difficulty": 0.15,
    "technical_complexity": 0.15,
    "recovery_difficulty": 0.10,
}


@dataclass(frozen=True)
class Vehicle:
    # Nominal combined_slip chassis and wheel limits, conservative acceleration assumptions.
    width_m: float = 0.27
    wheelbase_m: float = 0.3302
    steering_limit_rad: float = 0.523599
    max_speed_mps: float = 9.28
    lateral_mps2: float = 8.0
    acceleration_mps2: float = 4.0
    braking_mps2: float = 6.0


def speed_profile(k, step, vehicle, closed):
    """Propagate squared speed bounds forward and backward, starting at the slowest point."""
    v = vehicle
    if not all(np.isfinite(a) and a > 0 for a in asdict(v).values()):
        raise ValueError("Expected positive finite vehicle parameters")
    limit = np.minimum(v.max_speed_mps**2, v.lateral_mps2 / np.maximum(abs(k), 1e-12))
    offset = int(limit.argmin()) if closed else 0
    speed2 = np.roll(limit, -offset)
    if closed:
        speed2 = np.append(speed2, speed2[0])
    for seq, acc in ((speed2, v.acceleration_mps2), (speed2[::-1], v.braking_mps2)):
        for i in range(1, len(seq)):
            seq[i] = min(seq[i], seq[i - 1] + 2 * acc * step)
    return np.sqrt(np.roll(speed2[: len(k)], offset))


def widths_at(source, s, lap, spacing):
    if not source.closed or not source.walls.is_file():
        return np.full(len(s), np.nan)
    measured = wall_measurements(
        source.points, source.walls, spacing, include_profile=True
    )
    values = measured.get("width_profile_m", [])
    if not values:
        return np.full(len(s), np.nan)
    return np.interp(s, np.arange(len(values)) * lap / len(values), values, period=lap)


def demand_masks(k, speed, accel, steering, step, closed, v):
    n = len(k)
    masks = {tag: np.zeros(n, bool) for tag in TAGS}

    def sustained(tag, condition, minimum):
        for run in periodic_runs(condition) if closed else [np.arange(n)]:
            if condition[run].all() and len(run) * step >= minimum:
                masks[tag][run] = True

    # Open sources are straight by the geometry contract.
    bends = []
    for run in periodic_runs(np.where(abs(k) >= 0.04, np.sign(k), 0)):
        a = abs(k[run])
        if len(run) * step < 1 or a.max() < 0.08 or a.sum() * step < 0.25:
            continue
        bends.append(run)
        # Compare interior thirds, excluding entry/exit ramps on circular arcs.
        core = run[a >= 0.3 * a.max()]
        if len(core) * step >= 2:
            third = len(core) // 3
            delta = abs(k[core[-third:]]).mean() - abs(k[core[:third]]).mean()
            if abs(delta) > max(0.04, 0.2 * a.max()):
                masks["decreasing_radius" if delta > 0 else "increasing_radius"][
                    run
                ] = True
        peaks, _ = find_peaks(
            np.r_[0, a, 0],
            distance=max(1, 2 / step),
            prominence=max(0.05, 0.25 * a.max()),
        )
        if len(peaks) == 2:
            masks["double_apex"][run] = True
        lookback = min(n - 1, round(5 / step))
        if (
            speed[(run[0] - lookback) % n] >= 0.85 * v.max_speed_mps
            and speed[run].min() < 0.8 * v.max_speed_mps
        ):
            masks["high_speed_entry"][run[: max(1, round(2 / step))]] = True

    for i, first in enumerate(bends):
        if len(bends) < 2:
            break
        second = bends[(i + 1) % len(bends)]
        gap = ((second[0] - first[-1] - 1) % n) * step
        if gap <= 3 and k[first[0]] * k[second[0]] < 0:
            masks["rapid_reversal"][
                (first[0] + np.arange((second[-1] - first[0]) % n + 1)) % n
            ] = True
        if len(bends) >= 3:
            third = bends[(i + 2) % len(bends)]
            if gap <= 6 and ((third[0] - second[-1] - 1) % n) * step <= 6:
                masks["technical_sequence"][
                    (first[0] + np.arange((third[-1] - first[0]) % n + 1)) % n
                ] = True

    sustained("heavy_braking_zone", accel <= -0.75 * v.braking_mps2, 1)
    sustained("acceleration_zone", accel >= 0.5 * v.acceleration_mps2, 1)
    sustained("high_speed_section", speed >= 0.85 * v.max_speed_mps, 3)
    sustained("low_speed_section", speed <= 0.5 * v.max_speed_mps, 1)
    sustained("high_steering_demand", abs(steering) >= 0.25 * v.steering_limit_rad, 0.5)
    sustained("recovery_zone", (abs(k) < 0.025) & (abs(accel) < 1), 5)
    return masks


def analyze(source, geometry, vehicle=Vehicle()):
    p = geometry["parameters"]
    lap = geometry["global_metrics"]["length_m"]
    if (
        geometry["source_geometry_sha256"] != source.checksum
        or geometry["closed"] != source.closed
    ):
        raise ValueError("Geometry report does not match source")
    if source.closed:
        xy, step, _ = resample(source.points, p["spacing_m"])
        k = periodic_geometry(source.points, p["sigma_m"], p["spacing_m"])[-1]
    else:
        count = int(np.ceil(lap / p["spacing_m"]))
        step = lap / count
        xy = np.linspace(source.points[0], source.points[-1], count, endpoint=False)
        k = np.zeros(count)
    s = np.arange(len(k)) * step
    width = widths_at(source, s, lap, p["width_spacing_m"])
    v = vehicle
    speed = speed_profile(k, step, v, source.closed)
    accel = np.diff(
        speed**2, append=speed[0] ** 2 if source.closed else speed[-1] ** 2
    ) / (2 * step)
    steering = np.arctan(v.wheelbase_m * k)
    masks = demand_masks(k, speed, accel, steering, step, source.closed, v)
    brake = np.clip(-accel / v.braking_mps2, 0, 1)
    steer = np.clip(abs(steering) / v.steering_limit_rad, 0, 1)
    window = min(len(k), round(20 / step))

    def mean(a):
        return np.clip(
            uniform_filter1d(
                np.asarray(a, float),
                window,
                mode="wrap" if source.closed else "nearest",
            ),
            0,
            1,
        )

    components = {
        "corner_severity": np.sqrt(mean((abs(k) / 0.25) ** 2)),
        "direction_changes": mean(masks["rapid_reversal"]) * 2,
        "braking_demand": mean(brake) * 4,
        "technical_complexity": mean(masks["technical_sequence"]),
        "recovery_difficulty": 1 - mean(masks["recovery_zone"]),
    }
    if np.isfinite(width).all():
        components["width_difficulty"] = mean((12 - width / v.width_m) / 10)
    weights = {
        key: WEIGHTS[key] / sum(WEIGHTS[k] for k in components) for key in components
    }
    score = sum(100 * weights[key] * np.clip(a, 0, 1) for key, a in components.items())
    scores = {
        key: float(100 * np.clip(a, 0, 1).mean()) for key, a in components.items()
    }
    scores.setdefault("width_difficulty", None)
    scores.update(overall=float(score.mean()), peak_p95=float(np.percentile(score, 95)))
    ids = np.empty(len(k), object)
    for seg in geometry["segments"]:
        start, end = round(seg["start_m"] / step), round(seg["end_m"] / step)
        if seg["crosses_seam"]:
            ids[start:] = seg["id"]
            start = 0
        ids[start:end] = seg["id"]
    annotations = []
    for tag, mask in masks.items():
        for run in periodic_runs(mask):
            if not mask[run[0]]:
                continue
            end = int(run[-1]) + 1
            annotations.append(
                {
                    "id": f"annotation_{len(annotations) + 1:04}",
                    "type": tag,
                    "start_m": float(s[run[0]]),
                    "end_m": float(end * step if end < len(k) else lap),
                    "crosses_seam": bool(run[-1] < run[0]),
                    "length_m": len(run) * step,
                    "severity": float(score[run].max() / 100),
                    "entry_speed_mps": float(speed[run[0]]),
                    "exit_speed_mps": float(
                        speed[end % len(k)] if source.closed else speed[-1]
                    ),
                    "related_segments": list(dict.fromkeys(ids[run])),
                }
            )
    report = {
        "schema_version": "1.0.0",
        "algorithm": "driving_demand.v1",
        "map_id": source.path.stem,
        "closed": source.closed,
        "length_m": lap,
        "step_m": step,
        "source_geometry_sha256": source.checksum,
        "geometry_algorithm": geometry["algorithm_version"],
        "vehicle": asdict(v),
        "weights": weights,
        "window_m": window * step,
        "difficulty": scores,
        "annotation_types": TAGS,
        "severity_definition": "Maximum local difficulty in interval divided by 100",
        "annotations": annotations,
    }
    columns = dict(
        s_m=s,
        x_m=xy[:, 0],
        y_m=xy[:, 1],
        curvature_inv_m=k,
        width_m=width,
        feasible_speed_mps=speed,
        acceleration_mps2=accel,
        steering_rad=steering,
        braking_demand=brake,
        steering_demand=steer,
        difficulty=score,
        **masks,
    )
    if not source.closed:
        # Include the terminal point without adding an extra interval to the lap.
        columns = {
            key: np.append(values, values[-1]) for key, values in columns.items()
        }
        columns["s_m"][-1] = lap
        columns["x_m"][-1], columns["y_m"][-1] = source.points[-1]
    return report, columns


def generate(source, geometry, vehicle=Vehicle(), *, advanced=False):
    from .difficulty_plot import render

    report, columns = analyze(source, geometry, vehicle)
    if advanced:
        from .advanced_demand import augment
        augment(report, columns, geometry)
    stem = source.path.stem
    with tempfile.TemporaryDirectory(dir=source.path.parent) as tmp:
        base = Path(tmp) / (stem + "_difficulty.json")
        base.with_suffix(".json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n"
        )
        np.savetxt(
            base.with_suffix(".csv"),
            np.column_stack(list(columns.values())),
            header=",".join(columns),
            comments="",
            delimiter=",",
            fmt="%.12g",
        )
        render(
            Path(tmp) / (stem + "_annotations.png"),
            geometry,
            report,
            columns,
            source.path.parent.name if stem.startswith("research_") else stem,
        )
        for path in Path(tmp).iterdir():
            path.replace(source.path.parent / path.name)
    return report
