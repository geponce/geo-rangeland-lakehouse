"""Tests for the figure helpers."""

import numpy as np
import pandas as pd

from srer_lakehouse.figures import to_grid


def test_to_grid_places_cells_north_up() -> None:
    df = pd.DataFrame({"col": [10, 11, 10], "row": [20, 20, 21], "v": [1.0, 2.0, 3.0]})
    grid, extent = to_grid(df, "v")
    assert grid.shape == (2, 2)
    assert extent == (0.0, 2.0, 0.0, 2.0)
    # top row of the array is the northern row (21)
    assert grid[0, 0] == 3.0 and np.isnan(grid[0, 1])
    assert grid[1, 0] == 1.0 and grid[1, 1] == 2.0
