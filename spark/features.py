"""Job task: silver.cells -> silver.cell_neighbors (neighbourhood self-join, bare-ground rank).

Runs as a serverless spark_python_task after the clean task.

Usage:
    python spark/features.py --catalog srer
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

from srer_lakehouse.features import cell_neighbors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="srer")
    args = parser.parse_args()
    source, table = f"{args.catalog}.silver.cells", f"{args.catalog}.silver.cell_neighbors"

    spark = SparkSession.builder.getOrCreate()
    t0 = time.perf_counter()
    (
        cell_neighbors(spark.table(source))
        .write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", True)
        .partitionBy("month")
        .saveAsTable(table)
    )
    t_write = time.perf_counter() - t0

    summary = (
        spark.table(table)
        .groupBy("month")
        .agg(
            F.count("*").alias("rows"),
            F.sum(F.col("is_bare").cast("int")).alias("bare_cells"),
            F.sum((F.col("n_neighbors") == 8).cast("int")).alias("full_neighbourhood"),
            F.round(F.avg("bare_neighbors_frac"), 4).alias("mean_bare_neighbors_frac"),
            F.sum((F.col("is_bare") & (F.col("bare_neighbors_frac") >= 0.75)).cast("int")).alias(
                "bare_with_75pct_bare_neighbours"
            ),
        )
        .orderBy("month")
        .collect()
    )
    for r in summary:
        print(table, r.asDict())
    print(f"write {t_write:.1f} s")


if __name__ == "__main__":
    main()
