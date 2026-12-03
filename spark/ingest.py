"""Job task: raw per-cell CSVs in the Volume -> Delta table bronze.cells_raw.

Runs as a serverless spark_python_task (databricks/resources/srer.job.yml).

Usage:
    python spark/ingest.py --catalog srer [--source /Volumes/srer/bronze/raw/cells]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# The job runs this file from the synced repo copy, so make src/ importable.
sys.path.insert(0, str(Path(sys.argv[0]).resolve().parents[1] / "src"))

from pyspark.sql import SparkSession

from srer_lakehouse.ingest import (
    add_ingest_columns,
    count_missing_required,
    read_cells_raw,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="srer")
    parser.add_argument("--source", default=None, help="default /Volumes/<catalog>/bronze/raw/cells")
    args = parser.parse_args()
    source = args.source or f"/Volumes/{args.catalog}/bronze/raw/cells"
    table = f"{args.catalog}.bronze.cells_raw"

    spark = SparkSession.builder.getOrCreate()
    t0 = time.perf_counter()

    df = add_ingest_columns(read_cells_raw(spark, source))
    (
        df.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", True)
        .partitionBy("month")
        .saveAsTable(table)
    )
    t_write = time.perf_counter() - t0

    out = spark.table(table)
    missing = count_missing_required(out)
    by_month = {r["month"]: r["n"] for r in out.groupBy("month").count().withColumnRenamed("count", "n").collect()}
    files = out.select("ingest_file").distinct().count()
    print(f"{table}: rows by month {by_month}, files {files}, write {t_write:.1f} s")
    if missing:
        raise SystemExit(f"nulls in required columns: {missing}")


if __name__ == "__main__":
    main()
