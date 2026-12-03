"""Bronze to silver for the per-cell table: one clean row per cell and month.

Each step is a small function from DataFrame to DataFrame, so it can be tested alone with
a local SparkSession. clean_cells chains them in order.

Thresholds come from the bronze profile on 2026-12-02 (docs/plan.md, Stage 2).
"""

from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

# A full 1 m cell holds about 525 classified pixels, not 400, because 5 cm pixels on a
# cell border count in both neighbours (ADR-0001). 525 is the median of total_px.
FULL_CELL_PX = 525
MIN_COVERAGE = 0.5  # below half a full cell the class shares rest on too few pixels
MAX_SHADOW_FRAC = 0.4  # above this the class shares mostly describe what shadow hides
H3_RESOLUTION = 12  # hexagons of about 300 m2, a few hundred cells each

CLASSES = ("herb", "woody", "bare", "shadow")


def dedupe_latest(df: DataFrame) -> DataFrame:
    """Keep one row per cell and month, the most recently ingested.

    A window function numbers the rows inside each (cell_id, month) group, newest first,
    and keeps row 1. Unlike groupBy, it keeps every column of the winning row.
    """
    w = Window.partitionBy("cell_id", "month").orderBy(
        F.col("ingest_ts").desc(), F.col("ingest_file").desc()
    )
    return df.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn")


def add_fractions(df: DataFrame) -> DataFrame:
    """Share of each class in the cell, and how full the cell is."""
    out = df
    for c in CLASSES:
        out = out.withColumn(f"frac_{c}", F.col(f"{c}_px") / F.col("total_px"))
    return out.withColumn("coverage", F.col("total_px") / F.lit(FULL_CELL_PX))


def add_quality_flags(df: DataFrame) -> DataFrame:
    """Flags for the known data gaps (Stage 1 raw checks). Rows are flagged, never dropped."""
    return (
        df.withColumn("flag_partial", F.col("coverage") < MIN_COVERAGE)
        .withColumn("flag_shadow", F.col("frac_shadow") > MAX_SHADOW_FRAC)
        .withColumn("flag_no_chm", F.col("chm_mean").isNull())
        .withColumn("flag_no_exg", F.col("exg_mean").isNull())
        .withColumn("cover_ok", ~F.col("flag_partial") & ~F.col("flag_shadow"))
    )


def add_h3(df: DataFrame, resolution: int = H3_RESOLUTION) -> DataFrame:
    """H3 cell of the cell centre, with the built-in Databricks SQL function.

    h3_longlatash3 exists on Databricks but not in open-source Spark, so local tests skip it.
    """
    return df.withColumn(
        f"h3_r{resolution}", F.expr(f"h3_longlatash3(lon, lat, {int(resolution)})")
    )


SILVER_COLUMNS = [
    "cell_id", "site_id", "month", "col", "row", "lon", "lat", f"h3_r{H3_RESOLUTION}",
    "herb_px", "woody_px", "bare_px", "shadow_px", "total_px",
    "frac_herb", "frac_woody", "frac_bare", "frac_shadow", "coverage",
    "chm_mean", "chm_p90", "chm_max", "chm_frac_gt_50cm",
    "red_mean", "green_mean", "blue_mean", "exg_mean",
    "flag_partial", "flag_shadow", "flag_no_chm", "flag_no_exg", "cover_ok",
    "ingest_file", "ingest_ts",
]  # fmt: skip


def clean_cells(bronze: DataFrame, with_h3: bool = True) -> DataFrame:
    """bronze.cells_raw -> silver.cells."""
    df = add_quality_flags(add_fractions(dedupe_latest(bronze)))
    if with_h3:
        return add_h3(df).select(SILVER_COLUMNS)
    return df.select([c for c in SILVER_COLUMNS if not c.startswith("h3_")])
