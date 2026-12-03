"""Tests for the neighbourhood self-join, on a hand-made grid and on the P01 fixture."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from pyspark.sql import DataFrame, SparkSession

from srer_lakehouse.features import cell_neighbors, neighbor_pairs
from srer_lakehouse.grid import cell_id

FIXTURE = Path(__file__).parent / "fixtures" / "cells_p01_20m.csv"

# A 3 by 3 block. "B" is mostly bare, "." is not, "x" has no usable cover (shadow).
#   row 12:  B B .
#   row 11:  B B x
#   row 10:  . . .
#            col 0..2 (offset by 100)
BLOCK = {(0, 12): "B", (1, 12): "B", (2, 12): ".",
         (0, 11): "B", (1, 11): "B", (2, 11): "x",
         (0, 10): ".", (1, 10): ".", (2, 10): "."}  # fmt: skip


def block_cells(spark: SparkSession) -> DataFrame:
    rows = []
    for (c, r), kind in BLOCK.items():
        col, row = 100 + c, r
        rows.append({
            "cell_id": cell_id(col, row), "site_id": "T01", "month": "2019-05",
            "col": col, "row": row,
            "frac_bare": 0.9 if kind == "B" else 0.1,
            "cover_ok": kind != "x",
        })  # fmt: skip
    return spark.createDataFrame(pd.DataFrame(rows))


def get(df: DataFrame, c: int, r: int) -> dict:
    return df.filter(df.cell_id == cell_id(100 + c, r)).first().asDict()


def test_every_cell_gets_eight_candidate_neighbours(spark: SparkSession) -> None:
    pairs = neighbor_pairs(block_cells(spark))
    assert pairs.count() == 9 * 8
    centre = {r["nb_cell_id"] for r in pairs.filter(pairs.cell_id == cell_id(101, 11)).collect()}
    assert centre == {cell_id(100 + c, r) for c in range(3) for r in (10, 11, 12)} - {cell_id(101, 11)}


def test_neighbour_counts_on_the_block(spark: SparkSession) -> None:
    out = cell_neighbors(block_cells(spark))
    assert out.count() == 9

    centre = get(out, 1, 11)  # surrounded by 3 bare, 4 not bare, 1 shadow
    assert (centre["n_neighbors"], centre["n_neighbors_ok"], centre["n_bare_neighbors"]) == (8, 7, 3)
    assert centre["bare_neighbors_frac"] == pytest.approx(3 / 7)
    assert centre["is_bare"]

    corner = get(out, 0, 12)  # top-left corner: right, below and diagonal are all bare
    assert (corner["n_neighbors"], corner["n_bare_neighbors"]) == (3, 3)

    shadow = get(out, 2, 11)
    assert not shadow["is_bare"] and shadow["bare_rank_pct"] is None


def test_bare_rank_within_site(spark: SparkSession) -> None:
    out = cell_neighbors(block_cells(spark))
    ranks = {r["frac_bare"]: r["bare_rank_pct"] for r in out.filter("cover_ok").collect()}
    assert ranks[0.9] == 0.0  # barest cells rank first
    assert ranks[0.1] == pytest.approx(4 / 7)  # 4 bare cells ahead, 8 usable cells


def test_fixture_interior_cells_have_eight_neighbours(spark: SparkSession) -> None:
    pdf = pd.read_csv(FIXTURE)
    pdf["frac_bare"] = pdf["bare_px"] / pdf["total_px"]
    pdf["cover_ok"] = True
    cells = spark.createDataFrame(pdf[["cell_id", "site_id", "month", "col", "row", "frac_bare", "cover_ok"]])
    out = cell_neighbors(cells)
    counts = {r["n_neighbors"]: r["count"] for r in out.groupBy("n_neighbors").count().collect()}
    # 20 by 20 box, per month: 18*18 interior, 4*18 edge, 4 corners
    assert counts == {8: 2 * 324, 5: 2 * 72, 3: 2 * 4}
