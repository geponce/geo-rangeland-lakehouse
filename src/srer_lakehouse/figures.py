"""Figures for the README, drawn from the per-cell tables.

Stage 1 figure: bare-ground share for one site, May and September side by side, plus the
change between them. Values are raw shares of classified 5 cm pixels (no shadow
adjustment, that is done in dbt in Stage 3).

Usage:
    python -m srer_lakehouse.figures p01   # writes docs/figures/p01_bare_*.png
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

MIN_TOTAL_PX = 100  # leave out thin edge cells
SEQ_MAX_PCT = 40  # colour scale cap, between the May and September p99 for P01

# Palette (dataviz reference instance). Sequential blue ramp, blue/red diverging pair.
SEQ_BLUE = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
THEMES = {
    "light": {
        "surface": "#fcfcfb", "text": "#0b0b0b", "muted": "#52514e",
        "neg": "#2a78d6", "mid": "#f0efec", "pos": "#e34948", "nodata": "#e4e3df",
        "seq": SEQ_BLUE,  # near zero is light, close to the surface
    },
    "dark": {
        "surface": "#1a1a19", "text": "#f0efec", "muted": "#c3c2b7",
        "neg": "#3987e5", "mid": "#383835", "pos": "#e66767", "nodata": "#2a2a28",
        "seq": SEQ_BLUE[::-1],  # near zero is dark, close to the dark surface
    },
}  # fmt: skip


def to_grid(df: pd.DataFrame, value: str) -> tuple[np.ndarray, tuple[float, float, float, float]]:
    """Turn one value column of a per-cell table into a 2D array (north up).

    Returns the array and its extent (west, east, south, north) in metres relative to the
    lower-left cell, ready for imshow. Cells absent from the table are NaN.
    """
    c0, r0 = int(df["col"].min()), int(df["row"].min())
    width = int(df["col"].max()) - c0 + 1
    height = int(df["row"].max()) - r0 + 1
    grid = np.full((height, width), np.nan)
    rows = (df["row"].to_numpy() - r0).astype(int)
    cols = (df["col"].to_numpy() - c0).astype(int)
    grid[height - 1 - rows, cols] = df[value].to_numpy(dtype=float)
    return grid, (0.0, float(width), 0.0, float(height))


def load_site(raw_dir: Path, site: str) -> pd.DataFrame:
    """Both months of one site with a bare share column, edge cells removed."""
    parts = [
        pd.read_csv(raw_dir / f"month={m}" / f"site={site}" / "cells.csv")
        for m in ("2019-05", "2019-09")
    ]
    df = pd.concat(parts, ignore_index=True)
    df = df[df["total_px"] >= MIN_TOTAL_PX].copy()
    df["bare_share"] = df["bare_px"] / df["total_px"]
    return df


def plot_site_bare(df: pd.DataFrame, site: str, theme: str, out: Path) -> None:
    """Three panels: bare share in May, in September, and the change in percentage points."""
    t = THEMES[theme]
    may = df[df["month"] == "2019-05"].set_index("cell_id")
    sep = df[df["month"] == "2019-09"].set_index("cell_id")
    both = may.join(sep[["bare_share"]], rsuffix="_sep", how="inner")
    both["change_pp"] = (both["bare_share_sep"] - both["bare_share"]) * 100
    both = both.reset_index()

    g_may, ext = to_grid(may.reset_index(), "bare_share")
    g_sep, _ = to_grid(sep.reset_index(), "bare_share")
    g_chg, _ = to_grid(both, "change_pp")

    seq = LinearSegmentedColormap.from_list("seq", t["seq"])
    seq.set_bad(t["nodata"])
    div = LinearSegmentedColormap.from_list("div", [t["neg"], t["mid"], t["pos"]])
    div.set_bad(t["nodata"])
    lim = float(np.nanpercentile(np.abs(both["change_pp"]), 98)) or 1.0

    plt.rcParams.update({"font.size": 10, "text.color": t["text"], "axes.labelcolor": t["text"],
                         "xtick.color": t["muted"], "ytick.color": t["muted"]})  # fmt: skip
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.6), facecolor=t["surface"])
    panels = [
        (g_may, "May 2019, before the monsoon", seq, None, "Bare-ground share (%)"),
        (g_sep, "September 2019, after the monsoon", seq, None, "Bare-ground share (%)"),
        (g_chg, "Change, September minus May", div, TwoSlopeNorm(0, -lim, lim),
         "Change (percentage points)"),
    ]  # fmt: skip
    for ax, (grid, title, cmap, norm, label) in zip(axes, panels):
        ax.set_facecolor(t["surface"])
        if norm is None:
            im = ax.imshow(grid * 100, cmap=cmap, vmin=0, vmax=SEQ_MAX_PCT, extent=ext,
                           interpolation="nearest")  # fmt: skip
        else:
            im = ax.imshow(grid, cmap=cmap, norm=norm, extent=ext, interpolation="nearest")
        ax.set_title(title, color=t["text"], fontsize=11, loc="left")
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        extend = "max" if norm is None else "neither"
        cb = fig.colorbar(im, ax=ax, orientation="horizontal", fraction=0.05, pad=0.04,
                          extend=extend)  # fmt: skip
        cb.set_label(label, color=t["muted"])
        cb.outline.set_visible(False)
        cb.ax.tick_params(colors=t["muted"], length=0)
        # 50 m scale bar below the map, so it never covers data
        y = -ext[3] * 0.05
        ax.set_ylim(-ext[3] * 0.09, ext[3])
        ax.plot([0, 50], [y, y], color=t["text"], lw=2, solid_capstyle="butt")
        ax.text(56, y, "50 m", ha="left", va="center", color=t["muted"], fontsize=9)

    n = len(both)
    fig.suptitle(
        f"Bare ground in site {site}, 1 m cells ({n:,} cells with data in both months)",
        color=t["text"], fontsize=13, x=0.01, ha="left",
    )  # fmt: skip
    fig.text(
        0.01, 0.01,
        "Share of classified 5 cm pixels that are bare ground, before shadow adjustment. "
        f"Colour scale capped at {SEQ_MAX_PCT}% (about 1% of cells are higher). "
        f"Edge cells with fewer than {MIN_TOTAL_PX} pixels are left out. Grey means no data.",
        color=t["muted"], fontsize=8.5, ha="left",
    )  # fmt: skip
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, facecolor=t["surface"])
    plt.close(fig)
    print(f"wrote {out}")


def main() -> None:
    site = sys.argv[1].upper() if len(sys.argv) > 1 else "P01"
    df = load_site(Path("data/raw/cells"), site)
    for theme in THEMES:
        plot_site_bare(df, site, theme, Path(f"docs/figures/{site.lower()}_bare_{theme}.png"))


if __name__ == "__main__":
    main()
