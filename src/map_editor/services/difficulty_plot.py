"""Draw finish-aligned geometry, estimated difficulty and overlapping demand intervals."""

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

from map_editor.constants import FEATURE_COLORS

from .difficulty import TAGS

INK = "#183049"
MUTED = "#48647a"
RAMP = LinearSegmentedColormap.from_list(
    "demand", ["#27539a", "#199989", "#e5b438", "#dd5632", "#87193c"]
)
BANDS = [
    "#7460ae",
    "#9570ba",
    "#554191",
    "#bd4d8a",
    "#963764",
    "#298369",
    "#c6384b",
    "#21876e",
    "#3371ae",
    "#644d9c",
    "#cc7131",
    "#ab497d",
]


def render(path, geometry, report, c, title):
    fig = Figure(figsize=(15, 11), dpi=140, facecolor="white")
    FigureCanvasAgg(fig)
    lap = report["length_m"]
    s = c["s_m"]
    xy = np.column_stack([c["x_m"], c["y_m"]])
    if report["closed"]:
        xy = np.vstack([xy, xy[0]])
    lines = np.stack([xy[:-1], xy[1:]], axis=1)
    colors = np.empty(len(s), object)
    for segment in geometry["segments"]:
        a, b = segment["start_m"], segment["end_m"]
        mask = (s >= a) | (s < b) if segment["crosses_seam"] else (s >= a) & (s < b)
        colors[mask] = FEATURE_COLORS[segment["type"]]
    if not report["closed"]:
        colors[-1] = colors[-2]

    def label(x, y, text, size=10, bold=False, color=INK, align="left"):
        fig.text(
            x,
            y,
            text,
            fontsize=size,
            color=color,
            weight="bold" if bold else "normal",
            ha=align,
            va="center",
        )

    name = title.removesuffix("_map").replace("_", " ")
    label(0.04, 0.959, name, 20, True)
    label(
        0.04,
        0.925,
        f"{lap:.1f} m    /    {len(geometry['segments'])} segments    /    Triangle marks start and direction",
        11,
        color=MUTED,
    )
    diff = report["difficulty"]
    label(
        0.96,
        0.959,
        f"Difficulty   {diff['overall']:.1f} / 100",
        17,
        True,
        align="right",
    )
    label(
        0.96,
        0.925,
        f"95th percentile   {diff['peak_p95']:.1f}     ·     Model estimate",
        11,
        color=MUTED,
        align="right",
    )
    for left, heading, palette in [
        (0.04, "Turn classification", colors),
        (0.405, "Local difficulty", RAMP(c["difficulty"] / 100)),
    ]:
        label(left, 0.872, heading, 13, True)
        ax = fig.add_axes([left, 0.568, 0.34, 0.275])
        ax.add_collection(
            LineCollection(
                lines, colors=palette[: len(lines)], linewidths=3.3, capstyle="round"
            )
        )
        ax.autoscale()
        ax.set_aspect("equal", adjustable="datalim")
        ax.set_axis_off()
        dx, dy = xy[1] - xy[0]
        ax.scatter(
            *xy[0],
            marker=(3, 0, np.degrees(np.arctan2(dy, dx)) - 90),
            s=115,
            zorder=4,
            color=INK,
            edgecolors="white",
        )
    bar = fig.add_axes([0.415, 0.55, 0.32, 0.01])
    bar.imshow(
        np.linspace(0, 1, 256)[None, :], aspect="auto", cmap=RAMP, extent=(0, 100, 0, 1)
    )
    bar.set_yticks([])
    bar.set_xticks([0, 25, 50, 75, 100])
    bar.tick_params(length=0, labelsize=9, colors=MUTED)
    bar.spines[:].set_visible(False)
    label(0.777, 0.872, "Feature", 11, True)
    label(0.901, 0.872, "Count", 10, True, align="right")
    label(0.96, 0.872, "Share", 10, True, align="right")
    y = 0.843
    for key, color in FEATURE_COLORS.items():
        item = geometry["features"][key]
        if item["count"]:
            label(0.777, y, "■", 12, color=color)
            label(0.794, y, key.replace("_", " ").capitalize())
            label(0.901, y, str(item["count"]), align="right")
            label(0.96, y, f"{item['percentage']:.1f}%", align="right")
            y -= 0.026
    label(0.04, 0.495, "Estimated speed", 12, True)
    label(0.04, 0.471, "m/s", 10, color=MUTED)
    speed = fig.add_axes([0.198, 0.403, 0.762, 0.099])
    speed.plot(s, c["feasible_speed_mps"], color=INK, lw=1.3)
    speed.fill_between(s, c["feasible_speed_mps"], color="#dceaf3")
    speed.set_ylim(0, report["vehicle"]["max_speed_mps"] * 1.06)
    speed.set_yticks([0, 3, 6, 9])
    speed.tick_params(labelbottom=False)
    bands = fig.add_axes([0.198, 0.09, 0.762, 0.302])
    bands.set_ylim(12.6, -0.6)
    bands.set_yticks(
        range(13),
        ["Turn classification"] + [tag.replace("_", " ").capitalize() for tag in TAGS],
    )
    bands.tick_params(axis="y", pad=12)
    bands.set_xlabel("Distance from start (m)", color=MUTED, labelpad=8)
    for ax in (speed, bands):
        ax.set_xlim(0, lap)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, labelsize=10, colors=INK)
        ax.set_xticks(
            np.linspace(0, lap, 11), [f"{d:.1f}" for d in np.linspace(0, lap, 11)]
        )
        ax.grid(axis="x", color="#a6bacc", lw=0.6, alpha=0.55)
    for i, tag in enumerate(("turn", *TAGS)):
        bands.axhspan(i - 0.36, i + 0.36, color="#eff3f6", lw=0, zorder=-1)
        entries = (
            geometry["segments"]
            if i == 0
            else [a for a in report["annotations"] if a["type"] == tag]
        )
        for a in entries:
            start, end = a["start_m"], a["end_m"]
            color = FEATURE_COLORS[a["type"]] if i == 0 else BANDS[i - 1]
            for lo, hi in (
                [(start, lap), (0, end)] if a["crosses_seam"] else [(start, end)]
            ):
                bands.broken_barh(
                    [(lo, hi - lo)], (i - 0.36, 0.72), facecolor=color, zorder=3
                )
    fig.savefig(path)
