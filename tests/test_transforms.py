"""Tests for bronze to silver transforms, with a local SparkSession and the P01 fixture."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from srer_lakehouse.schemas import CELLS_RAW
from srer_lakehouse.transforms import (
    FULL_CELL_PX,
    SILVER_COLUMNS,
    add_fractions,
    add_quality_flags,
    clean_cells,
    dedupe_latest,
)

FIXTURE = Path(__file__).parent / "fixtures" / "cells_p01_20m.csv"


def bronze(spark: SparkSession, pdf: pd.DataFrame | None = None, ts: str = "2026-12-02") -> DataFrame:
    """The fixture as a bronze DataFrame (schema plus ingest columns)."""
    pdf = pd.read_csv(FIXTURE) if pdf is None else pdf
    df = spark.createDataFrame(pdf[CELLS_RAW.names].astype(object).where(pdf.notna(), None), CELLS_RAW)
    return df.withColumn("ingest_file", F.lit(f"/fixture/{ts}.csv")).withColumn(
        "ingest_ts", F.lit(datetime.fromisoformat(ts))
    )


def test_dedupe_keeps_the_newest_ingest(spark: SparkSession) -> None:
    old = bronze(spark, ts="2026-12-01")
    new = bronze(spark, ts="2026-12-02").withColumn("herb_px", F.lit(-1))  # marker
    out = dedupe_latest(old.unionByName(new))
    assert out.count() == 800
    assert out.filter("herb_px = -1").count() == 800


def test_fractions_add_up_to_one(spark: SparkSession) -> None:
    out = add_fractions(bronze(spark))
    total = F.col("frac_herb") + F.col("frac_woody") + F.col("frac_bare") + F.col("frac_shadow")
    assert out.filter(F.abs(total - 1) > 1e-9).count() == 0
    row = out.filter("cell_id = 5181003525840 and month = '2019-05'").first()
    assert row["frac_herb"] == pytest.approx(524 / 528)
    assert row["coverage"] == pytest.approx(528 / FULL_CELL_PX)


def test_quality_flags(spark: SparkSession) -> None:
    pdf = pd.read_csv(FIXTURE)
    first = pdf.index[0]
    pdf.loc[first, ["herb_px", "woody_px", "bare_px", "shadow_px", "total_px"]] = [0, 0, 0, 50, 50]
    pdf.loc[first, "chm_mean"] = None
    out = add_quality_flags(add_fractions(bronze(spark, pdf)))
    cell = out.filter(F.col("cell_id") == int(pdf.loc[first, "cell_id"])).filter(
        F.col("month") == pdf.loc[first, "month"]
    ).first()
    assert cell["flag_partial"] and cell["flag_shadow"] and cell["flag_no_chm"]
    assert not cell["cover_ok"]
    # The fixture has one real shadowy cell (September, 215 of 504 pixels shadow).
    # Every other cell is full and mostly sunlit.
    real = out.filter("cell_id = 5181053525848 and month = '2019-09'").first()
    assert real["flag_shadow"] and not real["flag_partial"]
    assert out.filter("cover_ok").count() == 798


def test_clean_cells_columns_without_h3(spark: SparkSession) -> None:
    out = clean_cells(bronze(spark), with_h3=False)
    assert out.columns == [c for c in SILVER_COLUMNS if not c.startswith("h3_")]
    assert out.count() == 800
