"""Tests for reading the raw CSVs, with a local SparkSession and the P01 fixture."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pyspark.sql import SparkSession

from srer_lakehouse.ingest import (
    add_ingest_columns,
    count_missing_required,
    read_cells_raw,
)
from srer_lakehouse.schemas import CELLS_RAW

FIXTURE = Path(__file__).parent / "fixtures" / "cells_p01_20m.csv"


def write_layout(root: Path, df: pd.DataFrame | None = None) -> Path:
    """Write the fixture into the month=/site= layout used in the Volume."""
    df = pd.read_csv(FIXTURE) if df is None else df
    for month, part in df.groupby("month"):
        d = root / f"month={month}" / "site=P01"
        d.mkdir(parents=True)
        part.to_csv(d / "cells.csv", index=False)
    return root


def test_reads_all_rows_with_the_schema(spark: SparkSession, tmp_path: Path) -> None:
    df = read_cells_raw(spark, str(write_layout(tmp_path)))
    assert df.columns == CELLS_RAW.names  # no extra month/site partition columns
    assert df.count() == 800
    assert {r["month"]: r["count"] for r in df.groupBy("month").count().collect()} == {
        "2019-05": 400,
        "2019-09": 400,
    }
    assert dict(df.dtypes)["cell_id"] == "bigint"
    assert count_missing_required(df) == {}


def test_ingest_columns_record_the_file(spark: SparkSession, tmp_path: Path) -> None:
    df = add_ingest_columns(read_cells_raw(spark, str(write_layout(tmp_path))))
    files = [r["ingest_file"] for r in df.select("ingest_file").distinct().collect()]
    assert len(files) == 2 and all(f.endswith("/site=P01/cells.csv") for f in files)
    assert df.filter("ingest_ts is null").count() == 0


def test_bad_value_fails_the_read(spark: SparkSession, tmp_path: Path) -> None:
    df = pd.read_csv(FIXTURE).astype({"herb_px": "object"})
    df.loc[0, "herb_px"] = "lots"  # not an integer
    path = write_layout(tmp_path, df)
    with pytest.raises(Exception, match="(?i)malformed|FAILFAST"):
        read_cells_raw(spark, str(path)).collect()  # count() would skip parsing


def test_renamed_column_fails_the_read(spark: SparkSession, tmp_path: Path) -> None:
    df = pd.read_csv(FIXTURE).rename(columns={"bare_px": "bare_pixels"})
    path = write_layout(tmp_path, df)
    with pytest.raises(Exception, match="(?i)header|schema|bare"):
        read_cells_raw(spark, str(path)).collect()  # count() would skip parsing


def test_missing_required_value_is_counted(spark: SparkSession, tmp_path: Path) -> None:
    df = pd.read_csv(FIXTURE)
    df.loc[0, "total_px"] = None
    df["total_px"] = df["total_px"].astype("Int64")
    path = write_layout(tmp_path, df)
    assert count_missing_required(read_cells_raw(spark, str(path))) == {"total_px": 1}
