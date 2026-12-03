"""Regular square grid in UTM 12N (EPSG:32612) used for every per-cell table.

A cell is identified by its integer column and row, which are the easting and
northing of its lower-left corner divided by the cell size. With 1 m cells the
column is the easting in whole metres and the row is the northing in whole
metres. Neighbouring cells differ by exactly 1 in column or row, which is what
the Stage 2 neighbourhood self-join relies on.

The cell id packs column and row into one bigint so joins use a single key.
"""

from __future__ import annotations

import math
from typing import NamedTuple

GRID_CRS = "EPSG:32612"
CELL_SIZE_M = 1.0

# Row (northing) is below 10 million m in any UTM zone, so it fits in 7 digits.
_ROW_FACTOR = 10_000_000
ROW_FACTOR = _ROW_FACTOR  # public name for Spark and SQL code that builds ids


class Cell(NamedTuple):
    """Integer grid position of a cell."""

    col: int
    row: int


def cell_of(easting: float, northing: float, size: float = CELL_SIZE_M) -> Cell:
    """Return the cell containing a UTM point. Points on an edge go to the cell above and right."""
    if size <= 0:
        raise ValueError("cell size must be positive")
    return Cell(math.floor(easting / size), math.floor(northing / size))


def cell_id(col: int, row: int) -> int:
    """Pack column and row into one bigint id (col * 10^7 + row)."""
    if not 0 <= row < _ROW_FACTOR:
        raise ValueError(f"row {row} outside 0..{_ROW_FACTOR - 1}")
    if col < 0:
        raise ValueError(f"col {col} must not be negative")
    return col * _ROW_FACTOR + row


def split_cell_id(cid: int) -> Cell:
    """Inverse of cell_id."""
    if cid < 0:
        raise ValueError("cell id must not be negative")
    return Cell(cid // _ROW_FACTOR, cid % _ROW_FACTOR)


def cell_center(col: int, row: int, size: float = CELL_SIZE_M) -> tuple[float, float]:
    """UTM easting and northing of the cell centre."""
    return ((col + 0.5) * size, (row + 0.5) * size)


def neighbors(col: int, row: int) -> list[Cell]:
    """The 8 surrounding cells (queen contiguity), excluding the cell itself."""
    return [
        Cell(col + dc, row + dr)
        for dr in (-1, 0, 1)
        for dc in (-1, 0, 1)
        if (dc, dr) != (0, 0)
    ]
