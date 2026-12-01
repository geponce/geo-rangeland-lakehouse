"""Tests for the UTM grid helper."""

import pytest

from srer_lakehouse.grid import (
    Cell,
    cell_center,
    cell_id,
    cell_of,
    neighbors,
    split_cell_id,
)

# A point inside SRER in UTM 12N (from st_transform on the SQL warehouse in Stage 0).
SRER_E, SRER_N = 513249.52, 3520492.87


def test_cell_of_floors_to_whole_metres() -> None:
    assert cell_of(SRER_E, SRER_N) == Cell(513249, 3520492)


def test_cell_of_edge_goes_up_and_right() -> None:
    assert cell_of(10.0, 20.0) == Cell(10, 20)
    assert cell_of(9.999, 19.999) == Cell(9, 19)


def test_cell_of_other_sizes() -> None:
    assert cell_of(SRER_E, SRER_N, size=2.0) == Cell(256624, 1760246)
    with pytest.raises(ValueError):
        cell_of(1.0, 1.0, size=0)


def test_cell_id_round_trip() -> None:
    c = cell_of(SRER_E, SRER_N)
    cid = cell_id(*c)
    assert cid == 5132493520492
    assert split_cell_id(cid) == c


def test_cell_id_is_unique_for_adjacent_cells() -> None:
    c = cell_of(SRER_E, SRER_N)
    ids = {cell_id(*n) for n in neighbors(*c)} | {cell_id(*c)}
    assert len(ids) == 9


def test_cell_id_rejects_out_of_range() -> None:
    with pytest.raises(ValueError):
        cell_id(1, 10_000_000)
    with pytest.raises(ValueError):
        cell_id(-1, 5)
    with pytest.raises(ValueError):
        split_cell_id(-3)


def test_cell_center() -> None:
    assert cell_center(513249, 3520492) == (513249.5, 3520492.5)


def test_neighbors_are_the_eight_surrounding_cells() -> None:
    n = neighbors(10, 20)
    assert len(n) == 8
    assert Cell(10, 20) not in n
    assert set(n) == {Cell(c, r) for c in (9, 10, 11) for r in (19, 20, 21)} - {Cell(10, 20)}
