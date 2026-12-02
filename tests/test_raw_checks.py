"""Tests for the raw export checks, using the committed P01 fixture."""

from pathlib import Path

import pandas as pd

from srer_lakehouse.raw_checks import check_dir, check_frame

FIXTURE = Path(__file__).parent / "fixtures" / "cells_p01_20m.csv"


def fixture_month(month: str) -> pd.DataFrame:
    df = pd.read_csv(FIXTURE)
    return df[df["month"] == month].reset_index(drop=True)


def test_fixture_passes_all_hard_checks() -> None:
    r = check_frame(fixture_month("2019-05"))
    assert r["rows"] == 400
    assert r["columns_ok"]
    assert r["dup_cell_id"] == r["class_sum_mismatch"] == r["cell_id_mismatch"] == 0


def test_detects_broken_rows() -> None:
    df = fixture_month("2019-05")
    df.loc[0, "total_px"] += 7  # class counts no longer add up
    # id no longer matches col and row. Shift by 1,000 columns so it does not land on
    # another cell of the fixture (+1 would be the next cell north, a second duplicate).
    df.loc[1, "cell_id"] += 1_000 * 10_000_000
    df = pd.concat([df, df.iloc[[2]]], ignore_index=True)  # duplicate
    r = check_frame(df)
    assert r["class_sum_mismatch"] == 1
    assert r["cell_id_mismatch"] == 1
    assert r["dup_cell_id"] == 1


def test_check_dir_compares_months(tmp_path: Path) -> None:
    for month in ("2019-05", "2019-09"):
        d = tmp_path / f"month={month}" / "site=P01"
        d.mkdir(parents=True)
        df = fixture_month(month)
        if month == "2019-09":
            df = df.iloc[:-1]  # one cell missing in September
        df.to_csv(d / "cells.csv", index=False)
    report = check_dir(tmp_path)
    assert len(report) == 2
    assert not report["same_cells_both_months"].any()
