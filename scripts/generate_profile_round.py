"""Generate original closed circuits from signed turn and radius distributions."""

import argparse
from pathlib import Path
import numpy as np
from shapely.geometry import LinearRing, Polygon
from scipy.ndimage import label
from combine_originals import export
from map_editor.services.procedural_track import _write_png, _write_pgm
from map_editor.services.track_characterization import characterize


def clean_raster(base):
    """Remove isolated pixels left by the wall stroke, rejecting larger breaks."""
    pgm = base.with_suffix(".pgm")
    magic, size, depth, raw = pgm.read_bytes().split(b"\n", 3)
    if magic != b"P5" or depth != b"255":
        raise ValueError("Unexpected raster format")
    w, h = map(int, size.split())
    pixels = clean_pixels(raw, w, h)
    _write_pgm(pixels, w, h, pgm)
    _write_png(pixels, w, h, base.with_suffix(".png"))


def clean_pixels(raw, w, h):
    """Validate the corridor and remove only single-pixel islands."""
    components, _ = label(np.frombuffer(raw, np.uint8).reshape(h, w))
    sizes = np.bincount(components.ravel())[1:]
    if (sizes > 1).sum() != 1:
        raise ValueError("Disconnected driving surface")
    free = components == (sizes.argmax() + 1)
    if label(~free)[1] != 2:
        raise ValueError("Invalid track topology")
    return (free.astype(np.uint8) * 255).tobytes()


def candidate(rng, shanghai):
    # Each row describes counts, turn angle range (degrees), radius range (m).
    groups = (
        [
            (4, 164, 198, 2, 5.5),
            (3, 67, 108, 7, 11),
            (5, 100, 142, 1.85, 5.4),
            (3, 49, 73, 3, 5.6),
            (7, 14, 28, 6, 13),
        ]
        if shanghai
        else [
            (1, 156, 185, 2, 3.7),
            (6, 95, 141, 1.8, 4.4),
            (5, 44, 73, 2.2, 5.7),
            (12, 13, 28, 5, 11),
        ]
    )
    angles, radii = np.concatenate(
        [
            np.column_stack((rng.uniform(lo, hi, n), rng.uniform(a, b, n)))
            for n, lo, hi, a, b in groups
        ]
    ).T
    # Select a mix of left and right turns with one full winding.
    signs = rng.choice([-1, 1], size=(32, len(angles)))
    if shanghai:
        signs[:, :4] = [1, 1, 1, -1]
    errors = signs @ angles - 360
    j = np.argmin(abs(errors))
    if abs(errors[j]) > 40:
        return
    angles = angles * signs[j] - errors[j] / len(angles)
    order = rng.permutation(len(angles))
    angles, radii = angles[order], radii[order]
    if not shanghai:
        index = rng.integers(len(angles))
        angle = rng.uniform(48, 76)
        angles = np.insert(angles, index, [angle, -angle])
        radii = np.insert(radii, index, [2.4, 2.6])
    angles = np.radians(angles)
    direction = np.exp(1j * (np.cumsum(angles) - angles))
    offsets = 1j * np.sign(angles) * radii * direction
    arcs = offsets * (1 - np.exp(1j * angles))
    lap = rng.uniform(484, 506) if shanghai else rng.uniform(406, 439)
    budget = lap - abs(angles * radii).sum()
    # Solve for straight lengths subject to closure and fixed lap length.
    n = len(angles)
    lengths = np.zeros(n)
    fixed = np.zeros(n, bool)
    if not shanghai:
        lengths[index + 1] = 1.75
        fixed[index + 1] = True
    longest = rng.choice(np.flatnonzero(~fixed))
    lengths[longest] = rng.uniform(102, 113) if shanghai else rng.uniform(57, 68)
    fixed[longest] = True
    free = ~fixed
    weights = rng.exponential(size=free.sum())
    lengths[free] = 3 + weights * (
        (budget - lengths.sum() - 3 * free.sum()) / weights.sum()
    )
    matrix = np.array([direction.real, direction.imag, np.ones(n)])
    target = np.array([-arcs.real.sum(), -arcs.imag.sum(), budget])
    while free.sum() >= 3:
        lengths[free] += np.linalg.lstsq(
            matrix[:, free], target - matrix @ lengths, rcond=None
        )[0]
        short = free & (lengths < 2.2)
        if not short.any():
            break
        lengths[short] = 2.2
        free[short] = False
    else:
        return
    if lengths.max() > lengths[longest] + 1e-6:
        return
    starts = np.cumsum(direction * lengths + arcs)
    if abs(starts[-1]) > 1e-6:
        return
    starts = np.roll(starts, 1)
    # Screen intersections before sampling at export resolution.
    rough = (
        starts[:, None]
        + (direction * lengths + offsets)[:, None]
        - offsets[:, None] * np.exp(1j * angles[:, None] * np.linspace(0, 1, 8))
    )
    if not LinearRing(xy(rough.ravel())).is_simple:
        return
    parts = []
    for p, d, l, o, a in zip(starts, direction, lengths, offsets, angles):
        parts.append(p + d * np.linspace(0, l, int(np.ceil(l / 0.1)), endpoint=False))
        t = np.arange(int(np.ceil(abs(o * a) / 0.09)))
        parts.append(p + d * l + o * (1 - np.exp(1j * a * t / len(t))))
    z = np.concatenate(parts)
    z = np.roll(
        z,
        -np.argmin(
            abs(z - (starts[longest] + direction[longest] * lengths[longest] / 2))
        ),
    )
    z = (z - z[0]) / direction[longest]
    center = xy(z)
    tangent = np.roll(z, -1) - np.roll(z, 1)
    normal = 1j * tangent / abs(tangent)
    half = 1.36 if shanghai else 1.19
    inner, outer = xy(z + half * normal), xy(z - half * normal)
    road = Polygon(outer, [inner])
    line = LinearRing(center)
    if not road.is_valid or not line.is_simple or not road.contains(line):
        return
    if road.boundary.distance(line) < half - 0.03:
        return
    return center, inner, outer


def xy(z):
    return np.column_stack((z.real, z.imag))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=Path("generated_maps/profile_round")
    )
    args = parser.parse_args()
    for shanghai, prefix in [(True, "Shanghai_style"), (False, "Melbourne_Montreal")]:
        rng = np.random.default_rng(1976 + int(shanghai))
        count = 0
        for attempt in range(50000):
            paths = candidate(rng, shanghai)
            if paths is None:
                continue
            name = f"{prefix}_{count + 1:02}"
            result = characterize(paths[0], name, "")
            f = result["features"]
            m = result["global_metrics"]
            if shanghai:
                matches = (
                    f["hairpin"]["count"] == 4
                    and f["sweeper"]["count"] == 3
                    and 60 <= f["straight"]["percentage"] <= 66
                    and 0.068 <= m["mean_abs_curvature_inv_m"] <= 0.074
                    and 0.13 <= m["rms_curvature_inv_m"] <= 0.16
                )
            else:
                matches = (
                    f["hairpin"]["count"] == 1
                    and f["chicane"]["count"] == 1
                    and 67 <= f["straight"]["percentage"] <= 71
                    and 0.063 <= m["mean_abs_curvature_inv_m"] <= 0.068
                    and 0.134 <= m["rms_curvature_inv_m"] <= 0.145
                    and 414 <= m["length_m"] <= 432
                )
            if not matches:
                continue
            export(
                args.output,
                name,
                paths,
                [
                    dict(
                        source="procedural",
                        start_m=0.0,
                        end_m=m["length_m"],
                        seed=1976 + int(shanghai),
                        attempt=attempt,
                    )
                ],
            )
            clean_raster(args.output / name / name)
            print(name, attempt, flush=True)
            count += 1
            if count == 3:
                break
        else:
            raise RuntimeError(f"Insufficient matching tracks for {prefix}")


if __name__ == "__main__":
    main()
