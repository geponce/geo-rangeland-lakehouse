"""Explicit Spark schemas for the tables in this project.

Spark can guess column types by scanning the files (schema inference), but a guess can
change when the data changes, and a wrong file then loads quietly. Here every column is
declared, so a file that does not match fails the job instead.
"""

from __future__ import annotations

from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

# One row per 1 m cell, site and month, exactly as exported from Earth Engine (ee/cells.py).
CELLS_RAW = StructType(
    [
        StructField("cell_id", LongType(), nullable=False),
        StructField("site_id", StringType(), nullable=False),
        StructField("month", StringType(), nullable=False),
        StructField("col", IntegerType(), nullable=False),
        StructField("row", IntegerType(), nullable=False),
        StructField("lon", DoubleType(), nullable=False),
        StructField("lat", DoubleType(), nullable=False),
        StructField("herb_px", IntegerType(), nullable=False),
        StructField("woody_px", IntegerType(), nullable=False),
        StructField("bare_px", IntegerType(), nullable=False),
        StructField("shadow_px", IntegerType(), nullable=False),
        StructField("total_px", IntegerType(), nullable=False),
        StructField("chm_mean", DoubleType()),
        StructField("chm_p90", DoubleType()),
        StructField("chm_max", DoubleType()),
        StructField("chm_frac_gt_50cm", DoubleType()),
        StructField("red_mean", DoubleType()),
        StructField("green_mean", DoubleType()),
        StructField("blue_mean", DoubleType()),
        StructField("exg_mean", DoubleType()),
    ]
)
