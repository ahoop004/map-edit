"""Render a printable atlas with shared local difficulty colors."""

import argparse
import csv
from pathlib import Path

import numpy as np
from generate_curriculum import SERIES
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure

from map_editor.services.difficulty_plot import INK, MUTED, RAMP


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    with (args.root / "curriculum.csv").open() as f:
        rows = list(csv.DictReader(f))
    advanced = "round" in rows[0]
    if advanced:
        pages = []
        for key, title in zip(
            ["2A", "2B", "2C", "2D", "2E", "2F"],
            [
                "Transitions",
                "Corner shape",
                "Width and racing",
                "Maneuver pairs",
                "Advanced composites",
                "Advanced F110 circuits",
            ],
        ):
            tags = list(dict.fromkeys(r["series"] for r in rows if r["round"] == key))
            length = 5 if key in ("2A", "2D") else 6
            for j in range(0, len(tags), length):
                pages.append((key + "   /   " + title, tags[j : j + length]))
    else:
        pages = list(
            zip(
                [
                    "Corner shape and transitions",
                    "Speed and steering",
                    "Maneuvers",
                    "Composites and F110 circuits",
                ],
                [SERIES[:6], SERIES[6:12], SERIES[12:17], SERIES[17:]],
            )
        )
    with PdfPages(args.root / "atlas.pdf") as pdf:
        for page, (title, groups) in enumerate(pages, 1):
            fig = Figure(figsize=(13, 11), dpi=145)
            fig.text(0.04, 0.938, title, color=INK, weight="bold", size=21)
            fig.text(
                0.96,
                0.94,
                f"F110   /   PRACTICE SERIES     {page} OF {len(pages)}",
                ha="right",
                color=MUTED,
                weight="bold",
            )
            fig.text(
                0.04,
                0.903,
                "Read each series from left to right in order of overall difficulty. Each layout has its own scale.",
                color=MUTED,
                size=11,
            )
            groups_rows = []
            for tag in groups:
                group = [r for r in rows if r["series"] == tag]
                groups_rows.extend(group[i : i + 5] for i in range(0, len(group), 5))
            height = 0.792 / len(groups_rows)
            for i, group in enumerate(groups_rows):
                top = 0.875 - height * i
                tag = group[0]["series"]
                label = tag.replace("_", " ").capitalize().replace("F110", "F110 style")
                if tag == "advanced_f110":
                    label = (
                        "F110 circuits    /    levels "
                        + group[0]["level"]
                        + "–"
                        + group[-1]["level"]
                    )
                if tag == "f110":
                    label += "    /    " + group[0]["profile"].replace("_", " × ")
                fig.text(0.04, top - 0.012, label, color=INK, weight="bold", size=11)
                for j, row in enumerate(group):
                    left = 0.04 + 0.186 * j
                    path = args.root / row["map"]
                    data = np.loadtxt(
                        path.with_name(path.stem + "_difficulty.csv"),
                        skiprows=1,
                        delimiter=",",
                        usecols=(1, 2, 10),
                    )
                    xy = np.vstack([data[:, :2], data[0, :2]])
                    ax = fig.add_axes(
                        [left, top - height + 0.032, 0.17, height - 0.053]
                    )
                    lines = np.stack([xy[:-1], xy[1:]], axis=1)
                    ax.add_collection(
                        LineCollection(
                            lines,
                            colors=RAMP(data[:, 2] / 100),
                            linewidths=1.9,
                            capstyle="round",
                            rasterized=True,
                        )
                    )
                    ax.autoscale()
                    ax.set_aspect("equal", adjustable="datalim")
                    ax.axis("off")
                    fig.text(
                        left + 0.085,
                        top - height + 0.018,
                        f"L{int(row['level']):02}    ·    {float(row['difficulty']):.1f} / 100    ·    {float(row['length_m']):.0f} m",
                        ha="center",
                        size=9,
                        color=INK,
                    )
            fig.text(0.04, 0.038, "Local difficulty", weight="bold", color=INK)
            ax = fig.add_axes([0.166, 0.04, 0.39, 0.01])
            ax.imshow(
                np.linspace(0, 1, 256)[None, :],
                aspect="auto",
                cmap=RAMP,
                extent=(0, 100, 0, 1),
            )
            ax.set_yticks([])
            ax.set_xticks([0, 25, 50, 75, 100])
            ax.tick_params(length=0, labelsize=8, colors=MUTED)
            ax.spines[:].set_visible(False)
            fig.text(
                0.96,
                0.038,
                "Model estimates   /   20 m rolling window",
                ha="right",
                color=MUTED,
            )
            pdf.savefig(fig, dpi=165)
            if page == len(pages):
                fig.savefig(args.root / "circuits.png")


if __name__ == "__main__":
    main()
