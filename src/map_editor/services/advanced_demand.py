"""Additional closed-track measurements and finish-relative overlapping annotations."""

import numpy as np
from scipy.signal import find_peaks

from .technical_analysis import periodic_runs

TRANSITIONS = (
    "linked_corners",
    "compound_turn",
    "tightening_sequence",
    "opening_sequence",
    "fast_to_slow",
    "slow_to_fast",
    "combined_braking_cornering",
    "combined_acceleration_cornering",
    "steering_reversal",
    "high_steering_rate",
    "interrupted_acceleration",
    "limited_recovery",
    "sustained_cornering",
    "rhythm_change",
)
CORNERS = (
    "constant_radius",
    "early_apex",
    "late_apex",
    "triple_apex",
    "extended_hairpin",
    "shallow_bend",
    "high_speed_sweeper",
    "low_speed_hairpin",
    "variable_radius",
    "abrupt_entry",
    "abrupt_exit",
)
WIDTHS = (
    "narrow_section",
    "wide_section",
    "constriction",
    "expansion",
    "bottleneck",
    "narrow_entry",
    "narrow_exit",
    "mid_corner_constriction",
    "passing_zone",
    "limited_passing",
    "passing_into_braking",
    "side_by_side_clearance",
)
PAIRS = (
    "straight_to_hairpin",
    "straight_to_chicane",
    "sweeper_to_hairpin",
    "hairpin_to_straight",
    "hairpin_to_hairpin",
    "chicane_to_hairpin",
    "sweeper_to_chicane",
    "hairpin_to_sweeper",
    "chicane_to_chicane",
    "sweeper_to_opposing_sweeper",
)


def qualifying_bends(k, ds):
    bends = []
    for r in periodic_runs(np.where(abs(k) > 0.04, np.sign(k), 0)):
        b = abs(k[r])
        if b.max() < 0.06 or len(r) * ds < 0.8 or b.sum() * ds < 0.12:
            continue
        bends.append(r)
    return bends


def augment(report, c, geom):
    if not report["closed"]:
        raise ValueError("Advanced demand requires a closed circuit")
    ds = report["step_m"]
    s = c["s_m"]
    n = len(s)
    v = c["feasible_speed_mps"]
    a = c["acceleration_mps2"]
    k = c["curvature_inv_m"]
    w = c["width_m"]
    model = report["vehicle"]
    lat = v * v * k

    def derivative(x):
        return (np.roll(x, -1) - np.roll(x, 1)) / (2 * ds)

    def interval(i, j):
        return (i + np.arange((j - i) % n + 1)) % n

    def distance_to(mask):
        idx = np.flatnonzero(mask)
        if not len(idx):
            return np.full(n, np.nan)
        idx = np.r_[idx, n + idx[0]]
        return (idx[np.searchsorted(idx, np.arange(n))] - np.arange(n)) * ds

    dk = derivative(k)
    dw = derivative(w)
    rate = v * derivative(c["steering_rad"])
    c.update(
        curvature_rate_inv_m2=dk,
        steering_rate_rad_s=rate,
        lateral_acceleration_mps2=lat,
        lateral_jerk_mps3=v * derivative(lat),
        longitudinal_jerk_mps3=v * derivative(a),
        friction_utilization=np.hypot(
            lat / model["lateral_mps2"],
            a / np.where(a < 0, model["braking_mps2"], model["acceleration_mps2"]),
        ),
        width_change_m_per_m=dw,
        vehicle_widths=w / model["width_m"],
    )
    tags = TRANSITIONS + CORNERS + WIDTHS + PAIRS
    masks = {tag: np.zeros(n, bool) for tag in tags}

    def runs(mask, minimum):
        return [r for r in periodic_runs(mask) if mask[r[0]] and len(r) * ds >= minimum]

    def mark(tag, mask, minimum):
        for r in runs(mask, minimum):
            masks[tag][r] = True

    bends = qualifying_bends(k, ds)
    for r in bends:
        b = abs(k[r])
        angle = b.sum() * ds
        peak = b.max()
        core = b[b > 0.6 * peak]
        peaks, _ = find_peaks(
            np.r_[0, b, 0], distance=max(1, 1.6 / ds), prominence=max(0.035, 0.2 * peak)
        )
        apex = (np.flatnonzero(b >= 0.96 * peak).mean() + 0.5) / len(r)

        def flag(tag, ok, run=r):
            if ok:
                masks[tag][run] = True

        flag(
            "constant_radius",
            len(r) * ds > 3
            and core.std() / core.mean() < 0.095
            and (b > 0.93 * peak).mean() > 0.52,
        )
        flag("variable_radius", len(r) * ds > 3 and core.std() / core.mean() > 0.12)
        flag("early_apex", apex < 0.37 and len(peaks) == 1)
        flag("late_apex", apex > 0.63 and len(peaks) == 1)
        flag("triple_apex", len(peaks) == 3)
        flag("extended_hairpin", angle >= np.radians(188) and len(r) * ds / angle < 6.5)
        flag("low_speed_hairpin", angle >= np.radians(145) and v[r].min() < 4.65)
        flag("shallow_bend", angle < np.radians(30))
        flag(
            "high_speed_sweeper", angle > 0.61 and peak < 0.17 and np.mean(v[r]) >= 7.35
        )
        flag("sustained_cornering", len(r) * ds >= 10 and np.mean(abs(lat[r])) >= 5)
        m = max(1, min(len(r) // 3, round(2 / ds)))
        for key, part in [("entry", r[:m]), ("exit", r[-m:])]:
            if abs(dk[part]).max() > 0.27:
                masks["abrupt_" + key][part] = True
            masks["narrow_" + key][part] = w[part] < 1.65
        mid = r[m:-m]
        if len(mid) and np.any(dw[mid] < -0.09):
            masks["mid_corner_constriction"][mid] = dw[mid] < -0.09
    corner = np.zeros(n, bool)
    for r in bends:
        corner[r] = True
    c["distance_to_next_corner_m"] = distance_to(corner & ~np.roll(corner, 1))
    c["available_recovery_m"] = np.where(
        c["recovery_zone"],
        np.minimum(distance_to(~c["recovery_zone"]), report["length_m"]),
        0.0,
    )
    c["required_speed_reduction_pct"] = np.zeros(n)
    for i, r in enumerate(bends):
        nxt = bends[(i + 1) % len(bends)]
        gap = ((nxt[0] - r[-1] - 1) % n) * ds
        link = interval(r[0], nxt[-1])
        sign = k[r[0]] * k[nxt[0]]
        if len(bends) > 1:
            if gap < 5:
                masks["linked_corners"][link] = True
            if gap < 4 and sign > 0:
                masks["compound_turn"][link] = True
            if gap < 6 and sign < 0:
                masks["steering_reversal"][link] = True
            if gap < 3 and min(abs(k[r]).max(), abs(k[nxt]).max()) > 0.15:
                masks["limited_recovery"][link] = True
        if len(bends) >= 3:
            last = bends[(i + 2) % len(bends)]
            gap2 = ((last[0] - nxt[-1] - 1) % n) * ds
            seq = interval(r[0], last[-1])
            if max(gap, gap2) < 10:
                p, q, h = [abs(k[x]).max() for x in (r, nxt, last)]
                if p * 1.14 < q and q * 1.14 < h:
                    masks["tightening_sequence"][seq] = True
                if h * 1.14 < q and q * 1.14 < p:
                    masks["opening_sequence"][seq] = True
            if gap < 5 and gap2 > 11:
                masks["rhythm_change"][link] = True
    mark("combined_braking_cornering", (a < -2) & (abs(lat) > 3), 0.25)
    mark("combined_acceleration_cornering", (a > 1.5) & (abs(lat) > 3), 0.25)
    mark("high_steering_rate", abs(rate) > 0.85, 0.2)
    for braking, tag in [(True, "fast_to_slow"), (False, "slow_to_fast")]:
        for r in runs(a < -0.5 if braking else a > 0.5, 0.6):
            end = (r[-1] + 1) % n
            if braking:
                c["required_speed_reduction_pct"][r] = 100 * (1 - v[end] / v[r])
            elif len(r) * ds < 7 and np.any(
                a[(end + np.arange(round(3 / ds))) % n] < -2
            ):
                masks["interrupted_acceleration"][r] = True
            if max(v[r[0]], v[end]) > 7.6 and min(v[r[0]], v[end]) < 5.5:
                masks[tag][r] = True
    mark("narrow_section", w < 1.65, 1)
    mark("wide_section", w >= 2.65, 2)
    mark("constriction", dw < -0.09, 1)
    mark("expansion", dw > 0.09, 1)
    for r in runs(w < 1.65, 1):
        if (
            len(r) * ds < 16
            and w[(r[0] - round(5 / ds)) % n] > 2
            and w[(r[-1] + round(5 / ds)) % n] > 2
        ):
            masks["bottleneck"][r] = True
    mark("passing_zone", (w >= 2.4) & (abs(k) < 0.04), 7)
    mark("limited_passing", (w < 1.65) | (abs(k) > 0.32), 2)
    mark(
        "side_by_side_clearance", (w >= 2 * model["width_m"] + 0.9) & (abs(k) < 0.16), 4
    )
    for r in runs(masks["passing_zone"], 7):
        ahead = (r[-1] + np.arange(1, round(4 / ds) + 1)) % n
        if c["heavy_braking_zone"][ahead].any() or c["heavy_braking_zone"][r].any():
            masks["passing_into_braking"][r] = True

    segs = geom["segments"]
    ids = np.empty(n, object)

    def indices(seg):
        return (round(seg["start_m"] / ds) + np.arange(round(seg["length_m"] / ds))) % n

    for seg in segs:
        ids[indices(seg)] = seg["id"]
    pairs = []
    for i, left in enumerate(segs):
        if len(segs) < 2:
            break
        right = segs[(i + 1) % len(segs)]
        links = [(right, 0.0)]
        if right["type"] == "straight" and right["length_m"] <= 15 and len(segs) > 2:
            links.append((segs[(i + 2) % len(segs)], right["length_m"]))
        for right, gap in links:
            x, y = indices(left), indices(right)
            flip = bool(
                left["directions"]
                and right["directions"]
                and left["directions"][-1] != right["directions"][0]
            )
            key = left["type"] + "_to_" + right["type"]
            if key == "sweeper_to_sweeper" and flip:
                key = "sweeper_to_opposing_sweeper"
            part = interval(x[0], y[-1])
            if key in PAIRS:
                masks[key][part] = True
            pairs.append(
                {
                    "type": "maneuver_transition",
                    "from": left["type"],
                    "to": right["type"],
                    "from_id": left["id"],
                    "to_id": right["id"],
                    "direction_change": flip,
                    "connector_length_m": gap,
                    **pair_metrics(left, right, v, ds),
                    "severity": float(c["difficulty"][part].max() / 100),
                    "characteristics": [
                        key for key in TRANSITIONS if masks[key][part].any()
                    ],
                }
            )
    report.update(
        schema_version="2.0.0",
        algorithm="driving_demand.v2",
        score_model="driving_demand.v1",
        maneuver_transitions=pairs,
        annotation_types=tuple(report["annotation_types"]) + tags,
    )
    for tag, mask in masks.items():
        for r in runs(mask, 0):
            report["annotations"].append(
                {
                    "id": f"annotation_{len(report['annotations']) + 1:04}",
                    "type": tag,
                    "start_m": float(s[r[0]]),
                    "end_m": float((r[-1] + 1) * ds),
                    "length_m": len(r) * ds,
                    "crosses_seam": bool(r[0] > r[-1]),
                    "severity": float(c["difficulty"][r].max() / 100),
                    "entry_speed_mps": float(v[r[0]]),
                    "exit_speed_mps": float(v[(r[-1] + 1) % n]),
                    "related_segments": list(dict.fromkeys(ids[r])),
                }
            )
    c.update(masks)


def pair_metrics(left, right, speed, step):
    start = round(left["start_m"] / step) % len(speed)
    end = round(right["end_m"] / step) % len(speed)
    return {
        "start_m": left["start_m"],
        "end_m": right["end_m"],
        "crosses_seam": left["start_m"] > right["end_m"],
        "entry_speed_mps": float(speed[start]),
        "exit_speed_mps": float(speed[end]),
        "speed_reduction_pct": float(max(0, 100 * (1 - speed[end] / speed[start]))),
    }
