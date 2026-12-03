"""Read the raw per-cell CSVs into a DataFrame for the bronze table.

Kept apart from the job entry point (spark/ingest.py) so it can be tested with a local
SparkSession and the fixture in tests/fixtures/.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from srer_lakehouse.schemas import CELLS_RAW

REQUIRED = [f.name for f in CELLS_RAW.fields if not f.nullable]


def read_cells_raw(spark: SparkSession, path: str) -> DataFrame:
    """Read every cells.csv under path with the explicit CELLS_RAW schema.

    - enforceSchema=False makes Spark compare each file's header with the schema, so a
      renamed or reordered column fails instead of loading into the wrong field.
    - mode=FAILFAST stops on the first value that does not fit its type (the default,
      PERMISSIVE, would quietly turn it into null).
    - recursiveFileLookup reads the month=/site= folders as plain folders. Their values
      are already columns in the files, so Spark should not add them a second time.
    """
    return (
        spark.read.format("csv")
        .schema(CELLS_RAW)
        .option("header", True)
        .option("enforceSchema", False)
        .option("mode", "FAILFAST")
        .option("recursiveFileLookup", True)
        .option("pathGlobFilter", "cells.csv")
        .load(path)
    )


def add_ingest_columns(df: DataFrame) -> DataFrame:
    """Add where each row came from and when it was loaded (lineage for the bronze table)."""
    return df.withColumn("ingest_file", F.col("_metadata.file_path")).withColumn(
        "ingest_ts", F.current_timestamp()
    )


def count_missing_required(df: DataFrame) -> dict[str, int]:
    """Nulls in columns that must always have a value.

    Spark treats a CSV schema as nullable whatever it says, so nullable=False is not
    enforced on read. This check enforces it.
    """
    row = df.select([F.sum(F.col(c).isNull().cast("int")).alias(c) for c in REQUIRED]).first()
    return {c: int(row[c] or 0) for c in REQUIRED if row[c]}
