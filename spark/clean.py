"""Job task: bronze.cells_raw -> silver.cells (dedupe, class fractions, quality flags, H3).

Runs as a serverless spark_python_task after the ingest task.

Usage:
    python spark/clean.py --catalog srer
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# The job runs this file from the synced repo copy, so make src/ importable.
sys.path.insert(0, str(Path(sys.argv[0]).resolve().parents[1] / "src"))

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from srer_lakehouse.transforms import clean_cells


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="srer")
    args = parser.parse_args()
    source, table = f"{args.catalog}.bronze.cells_raw", f"{args.catalog}.silver.cells"

    spark = SparkSession.builder.getOrCreate()
    t0 = time.perf_counter()
    bronze = spark.table(source)
    (
        clean_cells(bronze)
        .write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", True)
        .partitionBy("month")
        .saveAsTable(table)
    )
    t_write = time.perf_counter() - t0

    flags = ["flag_partial", "flag_shadow", "flag_no_chm", "flag_no_exg", "cover_ok"]
    summary = (
        spark.table(table)
        .groupBy("month")
        .agg(F.count("*").alias("rows"), *[F.sum(F.col(f).cast("int")).alias(f) for f in flags])
        .orderBy("month")
        .collect()
    )
    n_bronze = bronze.count()
    n_silver = sum(r["rows"] for r in summary)
    for r in summary:
        print(table, r.asDict())
    print(f"bronze rows {n_bronze}, silver rows {n_silver}, write {t_write:.1f} s")
    if n_silver != n_bronze:
        print(f"dropped {n_bronze - n_silver} duplicate rows")


if __name__ == "__main__":
    main()
