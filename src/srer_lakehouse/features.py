"""Neighbourhood features: how connected is the bare ground around each cell.

For every cell and month it looks at the 8 surrounding cells (queen contiguity) and
counts how many are mostly bare. A bare cell surrounded by bare cells is part of a
connected bare patch, which is the erosion-risk signal in the project question.

The self-join is an equi-join on a computed neighbour id, not a range join on
col +- 1 and row +- 1. Spark plans an equi-join as a hash or sort-merge join, which
scales. A range join would compare far more pairs.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from srer_lakehouse.grid import ROW_FACTOR

BARE_THRESHOLD = 0.5  # a cell is "mostly bare" above half bare pixels
OFFSETS = [(dc, dr) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if (dc, dr) != (0, 0)]

NEIGHBOR_COLUMNS = [
    "cell_id", "site_id", "month", "col", "row", "frac_bare", "cover_ok", "is_bare",
    "n_neighbors", "n_neighbors_ok", "n_bare_neighbors", "bare_neighbors_frac",
    "bare_rank_pct",
]  # fmt: skip


def neighbor_pairs(cells: DataFrame) -> DataFrame:
    """One row per cell and each of its 8 possible neighbours (cell_id, month, nb_cell_id).

    explode turns the array of 8 offsets into 8 rows per cell.
    """
    offsets = F.array(*[F.struct(F.lit(dc).alias("dc"), F.lit(dr).alias("dr")) for dc, dr in OFFSETS])
    return (
        cells.select("cell_id", "month", "col", "row", F.explode(offsets).alias("o"))
        .withColumn(
            "nb_cell_id",
            (F.col("col") + F.col("o.dc")).cast("bigint") * F.lit(ROW_FACTOR)
            + (F.col("row") + F.col("o.dr")),
        )
        .select("cell_id", "month", "nb_cell_id")
    )


def neighbor_counts(cells: DataFrame) -> DataFrame:
    """Neighbour counts per cell and month.

    - n_neighbors: neighbours that exist in the table (fewer at survey edges)
    - n_neighbors_ok: of those, how many have usable cover (cover_ok)
    - n_bare_neighbors: usable neighbours that are mostly bare
    """
    nb = cells.select(
        F.col("cell_id").alias("nb_cell_id"),
        "month",
        F.col("cover_ok").alias("nb_ok"),
        (F.col("cover_ok") & (F.col("frac_bare") > BARE_THRESHOLD)).alias("nb_bare"),
    )
    return (
        neighbor_pairs(cells)
        .join(nb, ["month", "nb_cell_id"], "inner")
        .groupBy("cell_id", "month")
        .agg(
            F.count("*").alias("n_neighbors"),
            F.sum(F.col("nb_ok").cast("int")).alias("n_neighbors_ok"),
            F.sum(F.col("nb_bare").cast("int")).alias("n_bare_neighbors"),
        )
    )


def cell_neighbors(cells: DataFrame) -> DataFrame:
    """silver.cells -> silver.cell_neighbors, one row per cell and month.

    bare_neighbors_frac is the share of usable neighbours that are mostly bare (null when
    no neighbour is usable). bare_rank_pct ranks usable cells by bare fraction within
    their site and month, 0 for the barest, with a window function.
    """
    counts = neighbor_counts(cells)
    base = cells.select(
        "cell_id", "site_id", "month", "col", "row", "frac_bare", "cover_ok",
        (F.col("cover_ok") & (F.col("frac_bare") > BARE_THRESHOLD)).alias("is_bare"),
    )  # fmt: skip
    rank_w = Window.partitionBy("site_id", "month", "cover_ok").orderBy(F.col("frac_bare").desc())
    return (
        base.join(counts, ["cell_id", "month"], "left")
        .fillna(0, subset=["n_neighbors", "n_neighbors_ok", "n_bare_neighbors"])
        .withColumn(
            "bare_neighbors_frac",
            F.when(
                F.col("n_neighbors_ok") > 0,
                F.col("n_bare_neighbors") / F.col("n_neighbors_ok"),
            ),
        )
        .withColumn(
            "bare_rank_pct", F.when(F.col("cover_ok"), F.percent_rank().over(rank_w))
        )
        .select(NEIGHBOR_COLUMNS)
    )
