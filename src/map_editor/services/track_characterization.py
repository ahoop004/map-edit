"""Periodic, position-only maneuver measurements. Positive curvature turns left."""
from dataclasses import asdict, dataclass
import math

import numpy as np

from .alignment import arc_lengths, validate_partition
from .technical_analysis import periodic_geometry, periodic_runs

FEATURES = ("straight", "sweeper", "hairpin", "chicane", "s_curve",
            "slight_left", "slight_right", "left", "right", "hard_left", "hard_right", "other")
SCHEMA = "1.0.0"
ALGORITHM = "directed_turns.v3"


@dataclass(frozen=True)
class Thresholds:
    spacing_m: float = .1
    sigma_m: float = .32
    width_spacing_m: float = .5
    straight_max_inv_m: float = .025
    bend_min_angle_rad: float = math.radians(4)
    normal_min_angle_rad: float = math.radians(30)
    hard_min_angle_rad: float = math.radians(75)
    noise_m: float = .5
    valley_fraction: float = .6
    valley_window_m: float = 1.5
    hairpin_min_angle_rad: float = math.radians(145)
    hairpin_max_angle_rad: float = math.radians(215)
    hairpin_max_radius_m: float = 6.5
    sweeper_min_angle_rad: float = math.radians(35)
    sweeper_min_length_m: float = 5.
    sweeper_min_radius_m: float = 5.8
    pair_min_angle_rad: float = math.radians(32)
    pair_max_angle_rad: float = math.radians(105)
    pair_max_gap_m: float = 2.5
    pair_min_peak_inv_m: float = .12
    pair_max_separation_m: float = 12.
    pair_min_rate_inv_m2: float = .035
    peak_fraction: float = .9
    reversal_half_window_m: float = .2
    chicane_max_midpoint_rate_inv_m: float = .62
    chicane_min_peak_inv_m: float = .23
    chicane_max_separation_m: float = 5.8
    chicane_min_rate_inv_m2: float = .08


def _select_pairs(candidates):
    """Maximize disjoint pairs, then minimize total angle mismatch and separation.

    Candidate i uses bends i and i+1. Either the first or the last edge of
    the cycle must be omitted, reducing the problem to two linear scans.
    """
    def best(edges):
        previous = current = (0, 0., 0., ())
        for edge in edges:
            choice = current
            if edge is not None:
                mismatch, separation, start, size, kind = edge
                count, error, distance, selected = previous
                choice = max(current, (count+1, error-mismatch, distance-separation,
                                       selected+((start, size, kind),)))
            previous, current = current, choice
        return current

    return max(best(candidates[:-1]), best(candidates[1:]))[-1]


def _is_hairpin(angle, length, p):
    return (p.hairpin_min_angle_rad <= angle <= p.hairpin_max_angle_rad
            and length <= p.hairpin_max_radius_m * angle)


def _partition(k, turns, step, p):
    # Reject isolated excursions, then bridge sub-noise gaps of the same sign.
    signs = np.where(abs(k) <= p.straight_max_inv_m, 0, np.sign(k))
    for run in periodic_runs(signs):
        if len(run)*step < p.noise_m:
            signs[run] = 0
    for run in periodic_runs(signs):
        before, after = signs[run[0]-1], signs[(run[-1]+1) % len(k)]
        if not signs[run[0]] and len(run)*step < p.noise_m and before == after:
            signs[run] = before

    # A connector can touch a lobe without a sign reversal. Split only at
    # pronounced local minima between two sustained curvature peaks.
    continuous = signs.copy()
    window = max(1, round(p.valley_window_m/step))
    magnitude = abs(k)
    valleys = np.flatnonzero((magnitude < np.roll(magnitude, 1))
                             & (magnitude <= np.roll(magnitude, -1)) & (signs != 0))
    offsets = np.arange(1, window+1)
    for i in valleys:
        sides = [(i+side*offsets) % len(k) for side in (-1, 1)]
        if all(np.all(signs[j] == signs[i]) and magnitude[i] < p.valley_fraction*magnitude[j].max()
               for j in sides):
            signs[i] = 0

    # A wide arc can stay below the local curvature cutoff while still
    # accumulating a substantial turn. Require consistent direction.
    for run in periodic_runs(continuous):
        if continuous[run[0]] or len(run)*step < p.sweeper_min_length_m:
            continue
        angle = turns[run].sum()
        if (abs(angle) >= p.sweeper_min_angle_rad and abs(k[run]).max() <= 1/p.sweeper_min_radius_m
                and np.all(turns[run] * angle >= 0)):
            signs[run] = np.sign(angle)

    labels = np.full(len(k), "straight", dtype=object)
    bends = []
    for run in periodic_runs(signs):
        length = len(run)*step
        if not signs[run[0]]:
            continue
        values = abs(k[run])
        angle = abs(float(turns[run].sum()))
        peak = float(values.max())
        if _is_hairpin(angle, length, p):
            labels[run] = "hairpin"
        elif (length >= p.sweeper_min_length_m and angle >= p.sweeper_min_angle_rad
              and peak <= 1/p.sweeper_min_radius_m):
            labels[run] = "sweeper"
        # Center of the peak plateau is more stable than argmax on circular arcs.
        center = float(np.flatnonzero(values >= p.peak_fraction*peak).mean())
        bends.append((run, angle, peak, center))

    candidates = [None]*len(bends)
    for i, (a, alpha, ka, ca) in enumerate(bends):
        b, beta, kb, cb = bends[(i+1) % len(bends)]
        gap = int((b[0]-a[-1]-1) % len(k))
        if (signs[a[0]] == signs[b[0]] or gap*step > p.pair_max_gap_m
                or min(alpha, beta) < p.pair_min_angle_rad
                or max(alpha, beta) > p.pair_max_angle_rad):
            continue
        # Two independently sustained sweepers separated by a clear coast
        # retain their own labels even if their directions alternate.
        if gap*step >= p.noise_m and labels[a[0]] == labels[b[0]] == "sweeper":
            continue
        separation = (len(a)-ca+gap+cb)*step
        rate = (ka+kb)/separation  # mean signed curvature reversal magnitude per meter
        if (min(ka, kb) < p.pair_min_peak_inv_m or separation > p.pair_max_separation_m
                or rate < p.pair_min_rate_inv_m2):
            continue
        # A short low-curvature link softens the midpoint slope even when
        # the opposing peaks are close. Normalize by the total curvature swing.
        middle = a[-1] + (gap+1)//2
        half = max(1, round(p.reversal_half_window_m/step))
        swing = abs(k[(middle+half) % len(k)] - k[(middle-half) % len(k)])
        midpoint_rate = swing / (2*half*step*(ka+kb))
        compact = (midpoint_rate <= p.chicane_max_midpoint_rate_inv_m
                   and min(ka, kb) >= p.chicane_min_peak_inv_m
                   and separation <= p.chicane_max_separation_m and rate >= p.chicane_min_rate_inv_m2)
        candidates[i] = (abs(alpha-beta), separation, int(a[0]), len(a)+gap+len(b),
                         "chicane" if compact else "s_curve")
    for start, size, kind in _select_pairs(candidates):
        labels[np.arange(start, start+size) % len(k)] = f"{kind}:{start}"

    # Rejoin same-direction lobes across local minima only where no
    # specialist claimed them. Measure each remaining bend as a whole.
    remaining = np.where(labels == "straight", continuous, 0)
    for run in periodic_runs(remaining):
        sign = remaining[run[0]]
        if not sign:
            continue
        angle = abs(float(turns[run].sum()))
        if _is_hairpin(angle, len(run)*step, p):
            labels[run] = "hairpin"
        elif angle >= p.bend_min_angle_rad:
            direction = "left" if sign > 0 else "right"
            prefix = ("hard_" if angle >= p.hard_min_angle_rad else
                      "slight_" if angle < p.normal_min_angle_rad else "")
            labels[run] = prefix + direction

    for run in periodic_runs(labels):
        kind = labels[run[0]].split(":")[0]
        directions = []
        for sign in signs[run]:
            if sign and kind != "straight":
                direction = "left" if sign > 0 else "right"
                if not directions or directions[-1] != direction:
                    directions.append(direction)
        yield kind, run, directions


def _metrics(k):
    peak = float(abs(k).max())
    return dict(mean_abs_curvature_inv_m=float(abs(k).mean()), peak_abs_curvature_inv_m=peak,
                minimum_radius_m=1/peak if peak else None)


def characterize(points, map_id, checksum, widths=(), parameters=Thresholds(), *, closed=True):
    p = parameters
    if (not all(math.isfinite(v) and v >= 0 for v in asdict(p).values())
            or not p.bend_min_angle_rad <= p.normal_min_angle_rad <= p.hard_min_angle_rad
            or not p.width_spacing_m or not p.sweeper_min_radius_m or not 0 < p.peak_fraction <= 1):
        raise ValueError("Invalid measurement parameters")
    if closed:
        with np.errstate(divide="raise", invalid="raise"):
            _, step, lap, _, turns, _, k = periodic_geometry(points, p.sigma_m, p.spacing_m)
        runs = list(_partition(k, turns, step, p))
        if runs[-1][1][-1] < runs[-1][1][0]:
            runs.insert(0, runs.pop())
    else:
        lap = float(arc_lengths(points, False)[-1])
        if not math.isclose(lap, np.linalg.norm(points[-1]-points[0]), abs_tol=1e-10, rel_tol=1e-13):
            raise ValueError("Open characterization requires a straight without backtracking")
        count = max(1, math.ceil(lap/p.spacing_m))
        step = lap/count
        turns = k = np.zeros(count)
        runs = [("straight", np.arange(count), [])]
    segments = []
    for i, (kind, run, directions) in enumerate(runs):
        start = float(run[0]*step)
        end = lap if run[-1]+1 == len(k) else float((run[-1]+1)*step)
        wraps = bool(run[-1] < run[0])
        segments.append(dict(
            id=f"segment_{i+1:04d}", type=kind, start_m=start, end_m=end,
            length_m=(lap-start)+end if wraps else end-start, crosses_seam=wraps, directions=directions,
            **_metrics(k[run]), heading_change_rad=float(turns[run].sum()),
            absolute_heading_change_rad=float(abs(turns[run]).sum()),
            severity=float(np.sqrt(np.mean(k[run]**2)))))
    features = {}
    for kind in FEATURES:
        items = [s for s in segments if s["type"] == kind]
        total = sum(s["length_m"] for s in items)
        features[kind] = dict(
            count=len(items), length_m=total, percentage=100*total/lap,
            mean_length_m=total/len(items) if items else None,
            max_length_m=max((s["length_m"] for s in items), default=None),
            mean_abs_curvature_inv_m=sum(s["length_m"]*s["mean_abs_curvature_inv_m"]
                                         for s in items)/total if total else None,
            peak_abs_curvature_inv_m=max((s["peak_abs_curvature_inv_m"] for s in items), default=None),
            mean_severity=sum(s["severity"] for s in items)/len(items) if items else None,
            max_severity=max((s["severity"] for s in items), default=None),
            **{d: sum(s["directions"].count(d) for s in items) for d in ("left", "right")})
    transitions = sum(s["type"] != segments[i-1]["type"] for i, s in enumerate(segments) if closed or i)
    metrics = dict(length_m=lap, **_metrics(k), rms_curvature_inv_m=float(np.sqrt(np.mean(k*k))),
                   absolute_heading_change_rad=float(abs(turns).sum()),
                   curvature_variation_inv_m2=float(abs(np.diff(k, prepend=k[-1] if closed else k[0])).sum()/lap),
                   transitions_per_100_m=100*transitions/lap,
                   width_m={key: float(fn(widths)) if len(widths) else None
                            for key, fn in zip(("min","max","mean","std"), (np.min,np.max,np.mean,np.std))},
                   width_samples=len(widths))
    result = dict(map_id=map_id, closed=closed, schema_version=SCHEMA, algorithm_version=ALGORITHM,
                source_geometry_sha256=checksum, parameters=asdict(p),
                severity_definition="RMS signed curvature (1/m) over uniform source arc-length samples",
                global_metrics=metrics, features=features, segments=segments)
    validate_partition(result)
    return result
