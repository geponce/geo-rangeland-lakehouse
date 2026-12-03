# Stage 1. Earth Engine to tables

## What was built
- A 1 m grid in UTM 12N (EPSG:32612) with a tested helper (`src/srer_lakehouse/grid.py`). A cell is its integer column and row, packed into one bigint `cell_id = col * 10^7 + row` (ADR-0001).
- Sites `P01` to `P43`, the 43 survey patches of the May classification, numbered north to south, then west to east.
- `ee/cells.py`. For each site, month and 1 m cell it computes class pixel counts from the 5 cm classification, CHM mean, p90, max and the share above 0.5 m, and mean RGB plus Excess Green from the 1 cm orthomosaic. It exports one Earth Engine table asset per site and month, then downloads them as CSV (ADR-0002).
- `make cells-check` (`src/srer_lakehouse/raw_checks.py`), which checks every CSV before it leaves the laptop.
- The 86 CSVs copied to the Volume `srer.bronze.raw` under `cells/month=YYYY-MM/site=Pnn/`.
- A README figure of bare ground in P01 (`make figure-p01`).

## Numbers
- 86 export tasks, none failed. 2.2 to 15.3 min each, about 3.1 hours in total with 2 running at a time.
- 2,101,834 cells per month, 4,203,668 rows, 910 MB of CSV.
- Every hard check passes. 3.7 percent of rows have no canopy height and about 1 percent are thin edge cells, which Stage 2 will flag.

## Concepts in one or two lines each
- **Reducing a raster to a grid.** Each 1 m cell summarizes the fine pixels inside it (about 525 classification pixels, since border pixels count in both neighbours, and 10,000 ortho pixels). The table keeps the signal and drops the volume.
- **`reduceResolution`.** Earth Engine's way to aggregate fine pixels into a coarser grid. Its default weighted mean gives fractions, so counts need an unweighted sum, and a count reducer gives the true number of valid pixels.
- **`tileScale`.** Splits each Earth Engine tile into smaller pieces so 1 cm data fits in memory. At 16 the exports work, at 8 they fail.
- **Table asset export.** A batch job that writes a table into the Earth Engine project. It needs no Cloud Storage and so no billing account.
- **Partitioned folders.** Paths like `month=2019-05/site=P01/` carry the partition values in the folder name. Spark reads them back as columns.
- **Raw checks before ingestion.** Cheap checks on the files (duplicates, sums, ids) catch export bugs before anything lands in a table.

## Key takeaways
- The rasters stay in Earth Engine and only per-cell statistics move. About 233 GB of imagery becomes about 4.2 million rows and under 1 GB of CSV, which is what Spark and dbt work with.
- A packed integer `cell_id` from the grid column and row gives one join key and makes neighbors easy to find (column or row plus or minus 1), which is what the Stage 2 self-join needs.
- Earth Engine quirks were found by checking outputs, not by trusting them. A weighted sum returned 1 per cell, and class sums did not match totals at patch edges. A check that class counts add up to `total_px` found the second bug, and P01 was exported again.
- Without a billing account, Cloud Storage was not an option, so exports go through Earth Engine table assets and a local download. The route is slower but costs nothing, and it is written down in ADR-0002.
- The real numbers match the Stage 0 estimate (2.1 million cells per month), so the discovery step paid off.
