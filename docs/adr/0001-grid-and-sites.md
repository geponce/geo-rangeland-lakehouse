# ADR-0001: 1 m UTM grid over the 43 May patches

**Status:** accepted
**Date:** 2026-12-01

## Context
Stage 0 showed that the six rasters are stored in EPSG:4326 and that real data covers about
215 ha per month in 43 separate patches in May and 44 in September. The extra September patch
is May patch 22 split in two. Every table after Earth Engine needs a fixed cell grid, a stable
cell key that makes neighbours easy to find, and a site id.

## Decision
- **Grid.** Square 1 m cells in UTM 12N (EPSG:32612), aligned to whole metres. `col` is the
  easting and `row` the northing of the lower-left corner, in metres. Neighbours differ by
  exactly 1 in `col` or `row`.
- **Cell key.** `cell_id = col * 10^7 + row`, one bigint (`src/srer_lakehouse/grid.py`).
- **Sites.** The 43 patches of the May classification, vectorized at 5 m, named `P01` to `P43`
  from north to south and then west to east. September cells are assigned to the May patch
  they fall in, so the split patch stays one site.
- **Which cells.** Only cells where the classification has data in both months.
- **Class counts.** Earth Engine sums one 0/1 layer per class with `reduceResolution` and an
  unweighted sum. Every 5 cm pixel that touches a cell counts once. A full cell has about 500
  pixels, not 400, because pixels on a border count in both neighbours. Class shares match
  area-weighted shares within about 1 percentage point. A weighted sum returned 1 per cell,
  and a frequency histogram is not supported by `reduceResolution`, so the export has four
  count columns instead of a histogram string. `total_px` is a direct count of valid 5 cm
  pixels. Summing the four class bands after `reduceResolution` gave wrong totals in partly
  empty edge cells, which the first P01 export showed (1,126 cells in May).
- **Height and colour.** Mean, p90 and max canopy height and the share above 0.5 m from the
  1 cm CHM. Mean red, green, blue and mean Excess Green from the 1 cm orthomosaic.

## Consequences
- About 2.1 million cells per month, about 4.2 million rows in total. Modest for Spark, and
  the same code runs at 0.5 m (about 17 million rows) by changing one constant.
- The Stage 2 PySpark step "parse the histogram" becomes "validate class counts" (they add up
  to `total_px`, flag low totals at edges, compute fractions). Spark still does the schema
  enforcement, H3, deduplication and the neighbour self-join.
- Patch outlines are buffered by 2 m when exporting, so a cell can rarely appear in two close
  patches. Stage 2 drops duplicate `cell_id` values per month.
- Site ids are patches, not the 75 field sites. A patch can hold more than one field site.
