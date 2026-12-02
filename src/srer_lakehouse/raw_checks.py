"""Checks on the downloaded per-cell CSVs, before they go to the Volume.

For every site and month file it checks the columns, duplicate cell ids, that the four
class counts add up to total_px, that cell_id matches col and row, and that May and
September hold the same cells. It also reports row counts and missing values.

Usage:
    python -m srer_lakehouse.raw_checks [data/raw/cells]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from srer_lakehouse.grid import cell_id

COLUMNS = [
    "cell_id", "site_id", "month", "col", "row", "lon", "lat",
    "herb_px", "woody_px", "bare_px", "shadow_px", "total_px",
    "chm_mean", "chm_p90", "chm_max", "chm_frac_gt_50cm",
    "red_mean", "green_mean", "blue_mean", "exg_mean",
]  # fmt: skip
CLASS_COLS = ["herb_px", "woody_px", "bare_px", "shadow_px"]
MONTHS = ("2019-05", "2019-09")


def check_frame(df: pd.DataFrame) -> dict[str, int | bool]:
    """Checks for one site and month. Every failure count should be 0."""
    ids_ok = [cell_id(int(c), int(r)) for c, r in zip(df["col"], df["row"])]
    return {
        "rows": len(df),
        "columns_ok": list(df.columns) == COLUMNS,
        "dup_cell_id": int(df["cell_id"].duplicated().sum()),
        "class_sum_mismatch": int((df[CLASS_COLS].sum(axis=1) != df["total_px"]).sum()),
        "cell_id_mismatch": int((df["cell_id"] != pd.Series(ids_ok, index=df.index)).sum()),
        "null_class": int(df[CLASS_COLS + ["total_px"]].isna().any(axis=1).sum()),
        "null_chm": int(df["chm_mean"].isna().sum()),
        "null_exg": int(df["exg_mean"].isna().sum()),
        "low_total_lt100": int((df["total_px"] < 100).sum()),
    }


def check_dir(raw_dir: Path) -> pd.DataFrame:
    """One row of checks per site and month file found under raw_dir."""
    rows = []
    sites = sorted({p.parent.name.split("=")[1] for p in raw_dir.glob("month=*/site=*/cells.csv")})
    for site in sites:
        frames = {}
        for month in MONTHS:
            path = raw_dir / f"month={month}" / f"site={site}" / "cells.csv"
            if path.exists():
                frames[month] = pd.read_csv(path)
                rows.append({"site": site, "month": month, **check_frame(frames[month])})
        if len(frames) == 2:
            same = set(frames[MONTHS[0]]["cell_id"]) == set(frames[MONTHS[1]]["cell_id"])
            for r in rows[-2:]:
                r["same_cells_both_months"] = same
    return pd.DataFrame(rows)


FAIL_COLS = ["dup_cell_id", "class_sum_mismatch", "cell_id_mismatch", "null_class"]


def summarize(report: pd.DataFrame) -> bool:
    """Print a summary and return True if every hard check passes."""
    complete = report.groupby("site")["month"].nunique().eq(2)
    print(f"files {len(report)}, sites {report['site'].nunique()} "
          f"({int(complete.sum())} with both months)")  # fmt: skip
    print("rows by month:", report.groupby("month")["rows"].sum().to_dict())
    print("rows per site and month: min", report["rows"].min(), "median",
          int(report["rows"].median()), "max", report["rows"].max())  # fmt: skip
    print("soft counts:", report[["null_chm", "null_exg", "low_total_lt100"]].sum().to_dict())
    bad = report[(report[FAIL_COLS] > 0).any(axis=1) | ~report["columns_ok"]]
    if "same_cells_both_months" in report:
        bad = pd.concat([bad, report[report["same_cells_both_months"].eq(False)]])
    if bad.empty:
        print("hard checks: all passed")
        return True
    print("hard checks FAILED in:")
    print(bad.drop_duplicates().to_string(index=False))
    return False


def main() -> None:
    raw_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/raw/cells")
    report = check_dir(raw_dir)
    if report.empty:
        raise SystemExit(f"no cells.csv files under {raw_dir}")
    ok = summarize(report)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
