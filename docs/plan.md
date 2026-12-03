# Plan

Work through the stages in order. Each stage ends with a working result, a short note in
`docs/learning/stage-N.md` (what was built, what each tool did, key takeaways) and a commit when Guillermo asks.

## Stage 0. Setup and discovery
- [x] Create the conda env from `environment.yml`, then pin the versions that installed. (2026-12-01, see Decisions log)
- [x] Earth Engine auth with ADC (see CLAUDE.md). Smoke test that reads the projection and scale of one asset.
- [x] Inspect all six assets. Record bands, scale, CRS, footprint area, nodata, and how many separate site footprints there are (the survey covered 75 sites). Script `ee/inspect_assets.py`, results in the "Asset inspection" section below.
- [x] Databricks. Auth checked with the CLI (`geo-embeddings` profile, OAuth). Created catalog `srer`, schemas `bronze`, `silver`, `gold`, and the managed Volume `srer.bronze.raw`. Volume upload, list and delete tested with `databricks fs`.
- [x] Verify on Free Edition, and record the result for each: Asset Bundle deploy, a Job with a Python task, a Job with a dbt task, serverless SQL warehouse, H3 SQL functions (`h3_longlatash3`), AI/BI dashboards. See the feature table below. The test bundle, job, dashboard and `srer.smoke` schema were removed afterwards.
- [x] Install dbt (`dbt-core`, `dbt-databricks`) and run `dbt debug` against the SQL warehouse. `make dbt-debug` passes (connection OK, target `srer.gold`).
- Key takeaways: what Unity Catalog, a Volume and a serverless SQL warehouse are.

## Stage 1. Earth Engine to tables (raster work stays in Earth Engine)
- [x] Choose the grid cell size from the discovery numbers (start with 1 m cells, so each cell holds 400 classified pixels at 5 cm). Write the choice and the row-count estimate in ADR-0001. Done in `docs/adr/0001-grid-and-sites.md` (1 m UTM cells, sites are the 43 May patches).
- [x] For each month and each cell compute (`ee/cells.py`, 20 columns)
  - class pixel counts from the 5 cm classification (a frequency histogram)
  - CHM mean, p90 and max, and the fraction of pixels above 0.5 m
  - mean RGB and an Excess Green index from the 1 cm orthomosaic (if the bands allow it)
  - cell id, grid row and column, site id, centroid lon and lat
- [x] Export one table per site and month to Earth Engine table assets, download as CSV, copy to the Volume with `databricks fs cp` (ADR-0002, no billing account so no Cloud Storage).
  - 86 export tasks (43 sites, 2 months), all completed, none failed. Earth Engine ran 2 at a time. Each task took 2.2 to 15.3 min, 380 task-minutes in total and about 3.1 hours from first start to last finish.
  - 2,101,834 cells per month, 4,203,668 rows in total, which matches the estimate of about 2.1 million cells per month. Rows per site and month range from 18,870 to 117,824 (median 39,123). The CSVs take 910 MB on disk.
  - `make cells-check` passes every hard check on all 86 files. Columns are as expected, no duplicate `cell_id`, the four class counts add up to `total_px` in every row, every `cell_id` matches its column and row, and each site has the same cells in both months.
  - `make cells-upload` copied the 86 files to `srer.bronze.raw` in 44 min over a home connection. A `read_files` count on the SQL warehouse gives 2,101,834 rows per month and 43 sites, the same as the local files.
  - Soft counts for Stage 2 to flag. 155,667 rows (3.7 percent) have no CHM, 20,531 have no Excess Green value, and 21,781 are edge cells with fewer than 100 valid 5 cm pixels (a full cell has about 525, see ADR-0001).
- [x] Unit-test the grid helper. Commit a tiny fixture (a few hundred rows) to `tests/fixtures/`. `tests/test_grid.py` (8 tests) and `tests/fixtures/cells_p01_20m.csv` (a 20 by 20 m box in P01, 400 cells per month, 800 rows).
- Key takeaways in `docs/learning/stage-1.md`: why rasters are reduced in Earth Engine and not moved to Spark.

## Stage 2. PySpark ingestion and features (bronze, silver)
- [x] `spark/ingest.py` reads the raw CSVs from the Volume **with an explicit schema** (no inference), adds `ingest_file` and `ingest_ts`, and writes `bronze.cells_raw` (Delta, partitioned by month).
  - Done in `src/srer_lakehouse/ingest.py` (schema in `schemas.py`) and run as task `ingest` of the bundle job `srer_pipeline` (`make deploy`, `make run`). The header of each file is checked against the schema and a value of the wrong type stops the job (FAILFAST). Required columns are checked for nulls after the write, because Spark does not enforce `nullable=False` on CSV reads.
  - First run 2026-12-02. 2,101,834 rows per month from 86 files, the same as the raw checks. Job run 4 min 13 s, of which the read and Delta write took 36 s and the rest was waiting for serverless compute (STANDARD mode). The table is 182 MB in 2 Parquet files (one per month), against 910 MB of CSV.
- [x] `src/srer_lakehouse/transforms.py`, run as task `clean` (`spark/clean.py`), writes `silver.cells` partitioned by month
  - Result 2026-12-02. 4,203,668 rows in, 4,203,668 out (no duplicates). Task run 4 min 3 s, write 44 s. Every cell has an H3 index, 7,163 hexagons in May with about 293 cells each. `h3_longlatash3` gives the same cell as the `h3` Python library on a fixture point.
  - Flags, May then September. `flag_partial` (under half of a full cell of 525 pixels) 25,116 and 19,808. `flag_shadow` (over 40 percent shadow) 5,102 and 47,863. `flag_no_chm` 104,709 and 50,958. `flag_no_exg` 658 and 19,873. `cover_ok` 2,072,054 (98.6 percent) and 2,042,324 (97.2 percent).
  - ~~parse the histogram column~~ not needed. Earth Engine already exports `herb_px`, `woody_px`, `bare_px`, `shadow_px` and `total_px` as columns (Stage 1). Compute the class fractions instead.
  - add `h3_r12` with `h3_longlatash3` (or the Python `h3` library inside a pandas UDF if the SQL function is not available, and record why)
  - flag quality issues (cell less than half full at survey edges, shadow above 40 percent, no CHM, no Excess Green). Rows are flagged, not dropped.
  - drop duplicate cells, keep the latest ingest
- [x] `spark/features.py` (logic in `src/srer_lakehouse/features.py`) computes neighborhood features with a **self-join**: `bare_neighbors_frac` (share of the usable neighbours that are more than 50 percent bare) and `bare_rank_pct`, a window function ranking cells by bare fraction within each site and month. Writes `silver.cell_neighbors` (one row per cell and month).
  - Each cell lists the ids of its 8 neighbours (`explode`), then joins on `(month, nb_cell_id)`. That is an equi-join, which Spark plans as a sort-merge join (checked in the local plan), instead of a range join on col ± 1 and row ± 1.
  - Result 2026-12-03. 2,101,834 rows per month. 2,042,400 cells per month (97 percent) have all 8 neighbours. Mostly bare cells 367,969 in May and 302,447 in September. Bare cells whose neighbours are at least 75 percent bare (connected bare ground) 157,745 in May and 122,108 in September, 23 percent fewer after the monsoon.
- [x] pytest tests for each transform with a local SparkSession and the fixture. 25 tests in total (`test_ingest.py`, `test_transforms.py`, `test_features.py`, plus Stage 1).
- [x] Record row counts and run times in this file.
  - Full job `srer_pipeline` (ingest, clean, features) on 2026-12-03 took 4 min 47 s from start to finish. Writes took 35 s (ingest), 12 s (clean) and 13 s (features). Most of the rest is serverless start-up, which the three tasks share. Running a single task alone also takes about 4 min, so start-up dominates at this data size.
  - Honest size note. 4.2 million rows and 182 MB in Delta would fit in pandas on a laptop. Spark is used so the same code runs at finer cells (0.5 m is about 17 million rows) or more surveys.
- Key takeaways in `docs/learning/stage-2.md`: lazy evaluation, explicit schemas, partitions, why the self-join is the interesting Spark step.

## Stage 3. dbt models, tests and docs (silver to gold)
- [ ] `dbt_srer/models/sources.yml` declares the `silver` tables as sources.
- [ ] Seed `class_map.csv` (1 Herb, 2 Woody, 3 Bareground, 4 Shadow).
- [ ] Staging `stg_cells` (rename, cast, one row per cell and month).
- [ ] Intermediate `int_cell_cover`, shadow-adjusted fractions (divide by `total_px - shadow_px`), and a cover class per cell.
- [ ] Marts
  - `fct_cell_seasonal_change` (one row per cell, May and September side by side, herb gain, bare loss, canopy height change)
  - `dim_site` and `fct_site_summary` (per site, mean cover by month, share of connected bare ground)
  - `fct_h3_cover` (rollup to a coarser H3 resolution for the map)
  - make one mart **incremental** and explain the choice in an ADR
- [ ] Tests: `unique` and `not_null` keys, `accepted_values` for month and cover class, `relationships` to `dim_site`, a custom generic test that fractions sum to 1 within 0.001, and a singular test that canopy height is never negative.
- [ ] `dbt docs generate` and a screenshot of the lineage graph in `docs/figures/`.
- Key takeaways: sources, refs, materializations, tests, seeds, incremental, lineage.

## Stage 4. Databricks Job and Asset Bundle (orchestration as code)
- [ ] `databricks/databricks.yml` and `databricks/resources/srer_job.yml`. One job with three tasks
  1. `ingest` (Python task, `spark/ingest.py`)
  2. `features` (Python task, `spark/features.py`, depends on 1)
  3. `dbt_build` (dbt task, `dbt build`, depends on 2). If Free Edition has no dbt task, run dbt from a Python or notebook task, or from a GitHub Actions workflow, and record the decision in an ADR.
- [ ] `databricks bundle validate`, `deploy`, `run`. Record the run time.
- [ ] Makefile targets `make deploy`, `make run`.
- Key takeaways: what an Asset Bundle is and why jobs as code matter.

## Stage 5. Results and dashboard
- [ ] AI/BI dashboard on the `gold` tables. Map of herb gain by H3 cell, per-site bars May vs September, table of sites with the most connected bare ground. Check whether Free Edition can share a published dashboard outside the workspace. If not, add a screenshot to the README.
- [ ] Static figures from the `gold` tables in `docs/figures/` (`make figures`). Herb gain by H3 cell, May vs September cover per site, sites with the most connected bare ground, and one patch before and after. Show 2 or 3 of them in an "Outputs" section of the README, below the diagram.
- [ ] A short results section in the README with real numbers and limitations (single year, one classification model, shadow handling, grid size choice).
- [ ] Compare the connectivity proxy with the Largest Patch Index logic from the published ecological states work and say honestly how they differ.

## Stage 6. Polish
- [ ] README with an architecture diagram, the "what each tool does" table, results, limitations and how to reproduce.
- [ ] Public interactive outputs dashboard on GitHub Pages (a static page served from the repo, no login). Map of cells or H3 rollups with charts filtered by site, built from a small export of the `gold` tables. Link it from the README under the diagram ("Explore the outputs dashboard").
- [ ] GitHub Actions CI: `ruff`, `pytest` (local Spark), `dbt parse` and `sqlfluff` lint (no warehouse needed).
- [ ] Pin versions. Final pass on docs.

## Asset inspection (2026-12-01)
Run with `python ee/inspect_assets.py --json data/processed/asset_inspection.json`. Value summaries are a 2 m nearest-neighbour sample, not exact statistics.

| Asset | Bands | Type | CRS | Pixel | Grid (W x H) | Stored size |
|---|---|---|---|---|---|---|
| ortho May | b1, b2, b3 | int 0 to 255 | EPSG:4326 | 1 cm | 1,171,673 x 1,042,375 | 70.1 GB |
| ortho Sep | b1, b2, b3 | int 0 to 255 | EPSG:4326 | 1 cm | 1,266,495 x 1,120,341 | 78.7 GB |
| CHM May | chm_may | float | EPSG:4326 | 1 cm | 1,174,478 x 1,044,092 | 29.7 GB |
| CHM Sep | b1 | float | EPSG:4326 | 1 cm | 1,266,495 x 1,120,341 | 53.8 GB |
| class May | classification | int 0 to 255 | EPSG:4326 | 5 cm | 253,300 x 224,069 | 150 MB |
| class Sep | classification | int 0 to 255 | EPSG:4326 | 5 cm | 253,300 x 224,069 | 166 MB |

Findings
- All six are stored in geographic coordinates (EPSG:4326). The pixel size in degrees is 4.49e-7 for the 5 cm classification. A grid in metres needs a projected CRS, so Stage 1 will build the grid in UTM 12N (EPSG:32612).
- `image.geometry()` returns only the bounding box (10,350 to 12,030 ha). The real data covers about 215 ha per month.
- Vectorizing the valid-data mask gives **43 separate patches in May and 44 in September**. The count is the same at 5 m, 2 m and 1 m, so these patches are real. Patch area ranges from 1.9 to 13 ha (median 4 ha). The 75 survey sites therefore do not map one to one onto patches, because adjacent sites were flown as one block. How to define `site_id` is a Stage 1 decision (patch id, or published plot locations if available).
- May and September overlap on 211.8 ha out of 218.5 ha with data in either month (97 percent).
- Patch polygons for all six assets (`make patches`, outputs in `data/processed/patches/`). All three May assets have 43 patches and all three September assets have 44. The May classification is the reference, and patch ids run north to south, then west to east.
  - Classification Sep vs May. 43 of the 44 September patches match one May patch each, with 94 to 100 percent of their area overlapping. The one extra patch exists because the largest May patch, `class_may_22` (13.2 ha), splits into two September patches, `class_sep_20` (5.8 ha) and `class_sep_23` (6.2 ha). No May patch is missing in September.
  - The September CHM covers about 290 ha, against about 220 ha for the other five assets. On several patches it reaches 4 to 6 ha beyond the September orthomosaic. One of its patches, `chm_sep_04` (25.9 ha), joins May patches `class_may_04` and `class_may_06`. Its values outside the ortho look like real heights (median 0.28 m, p95 2.4 m), not edge noise. So the September CHM was produced over a larger area than the September orthomosaic.
  - Consequence for Stage 1. Grid cells are kept only where the classification has data in both months, so the extra September CHM area is dropped.
- Nodata is masked. No class 0 appears. Classes 1 to 4 are all present. The 2 m sample has shadow at 0.2 percent of pixels in May and 1.0 percent in September.
- CHM values range from 0 to 7.1 m in May and 0 to 8.6 m in September (p99 about 3.4 and 3.7 m). There are no negative values in the sample.
- The September CHM band is named `b1` and the May band `chm_may`. Rename both to `chm` in Stage 1.
- The ortho bands are unnamed (`b1`, `b2`, `b3`). They are R, G, B (confirmed by the data owner, 2026-12-01). Stage 1 renames them to `red`, `green`, `blue` and computes Excess Green as 2G − R − B on chromatic coordinates.
- Rough row count for 1 m cells is about 2.1 million cells per month over the overlap, about 4.2 million rows for both months.

## Decisions log
- 2026-12-01: Reuse the Databricks Free Edition workspace from geo-embeddings-agents (same CLI profile). srer gets its own catalog `srer` with schemas `bronze`, `silver`, `gold`. If Free Edition does not allow a new catalog, fall back to schemas `srer_bronze`, `srer_silver`, `srer_gold` in the default `workspace` catalog and record it here. Never read or write the geo-embeddings tables.
- 2026-12-01: Pinned the env versions after the first install. Pinned pandas to 2.3.3 because PySpark 4.2.0 warns that pandas 3 is not fully supported, and Stage 2 may use pandas UDFs for H3.

- 2026-12-01: Catalog `srer` created with SQL (`CREATE CATALOG`) because the CLI and API need a storage root that Free Edition does not have. The fallback to `srer_*` schemas in `workspace` is not needed.
- 2026-12-01: Local dbt authenticates with a short-lived OAuth token from `databricks auth token` (about 1 hour), passed in by `dbt_srer/dbt.sh`. No personal access token is stored anywhere. `dbt_srer/profiles.yml` holds only `env_var` lookups and is committed.
- 2026-12-01: Earth Engine exports reach the Volume through a local copy (`gcloud storage cp`, then `databricks fs cp`), since Free Edition on AWS cannot read GCS directly. Expected size is about 4.2 million rows, which is small enough for this route.
- 2026-12-01: Jobs use serverless with `performance_target: STANDARD`. It is cheaper, and a 3 to 4 minute start is fine for a batch pipeline.

- 2026-12-01: Class counts use `reduceResolution` with an unweighted sum. A weighted sum returned 1 per cell, and histograms are not supported there. See ADR-0001.
- 2026-12-01: No Cloud Storage. The Earth Engine Cloud project has no billing account, which Cloud Storage needs even within the free tier. Exports go to Earth Engine table assets and are downloaded as CSV (ADR-0002).
- 2026-12-01: Removed the explicit `reproject` from the per-cell images. `sample()` sets the 1 m grid instead, and the 20 m sample was identical before and after.
- 2026-12-01: `total_px` is a direct count of valid 5 cm pixels (`reduceResolution` count). Summing the class bands after `reduceResolution` gave wrong totals in partly empty edge cells, which the first P01 export showed (1,126 mismatched cells in May). After the fix P01 has 74,457 cells per month, every class sum equals `total_px`, and each export task took 4.5 to 5.6 min. The September classification labels some edge cells entirely as shadow. Check this in Stage 2.
- 2026-12-01: `sample()` uses `tileScale=16`, the maximum. At 8 the 1 cm ortho and CHM fail with "Reprojection output too large", because each tile needs too many 1 cm pixels. The 5 cm classification works at 8.

- 2026-12-02: The Asset Bundle (`databricks/databricks.yml`) starts in Stage 2 with the `ingest` task, instead of in Stage 4, because the Spark tasks need a way to run on Databricks. Stage 4 adds the dbt task and the schedule. The bundle syncs `spark/` and `src/srer_lakehouse/`, and the entry scripts put `src/` on the Python path.
- 2026-12-02: The CSVs are read with `recursiveFileLookup`, so Spark does not add `month` and `site` from the folder names. Both are already columns in the files.

- 2026-12-02: Shadow-adjusted cover stays in dbt (Stage 3). Silver holds plain class fractions, `coverage` and flags, so the adjustment is visible and tested as SQL.

## Free Edition feature check
| Feature | Works? | Notes |
|---|---|---|
| Unity Catalog, new catalog | Yes, by SQL only | `databricks catalogs create` fails with "Metastore storage root URL does not exist". `CREATE CATALOG srer` on the SQL warehouse works and uses Default Storage. |
| Managed Volume | Yes | `srer.bronze.raw`. `databricks fs cp` needs the `dbfs:/Volumes/...` prefix and an existing folder (`fs mkdirs` first). |
| Asset Bundle deploy | Yes | `bundle validate --strict`, `deploy`, `run` and `destroy` all work. Deploy took about 4 s. |
| Job, Python task | Yes | Serverless `spark_python_task`, environment version 4, Spark 4.2.0. Wrote a Delta table to UC. Run took 238 s, of which 205 s was waiting for compute (STANDARD performance mode) and 32 s was running. |
| Job, dbt task | Yes | `dbt_task` on serverless needs an `environment_key` whose environment lists `dbt-databricks` as a dependency. Its SQL runs on the SQL warehouse. `dbt debug` and `dbt run` built a table in 69 s. |
| Serverless SQL warehouse | Yes | One "Serverless Starter Warehouse", 2X-Small, PRO, auto-stop 10 min. DBSQL 2026.46. |
| H3 SQL functions | Yes | `h3_longlatash3`, `h3_h3tostring`, `h3_toparent`, `h3_kring` on the warehouse, and `h3_longlatash3` from PySpark on serverless. No pandas UDF needed. |
| Spatial SQL (`ST_`) | Yes | `st_transform(st_point(lon, lat, 4326), 32612)` gives UTM 12N on the warehouse. |
| AI/BI dashboard | Yes | Created, published (embedded credentials) and trashed with `databricks lakeview`. |
| Read from GCS | No | The metastore runs on AWS (us-east-2). It has no storage credentials, and a UC storage credential on AWS cannot hold a Google service account. Serverless also does not accept custom Hadoop credential settings. This was reasoned from the setup, not attempted. Plan is to copy GCS to local, then `databricks fs cp` to the Volume. |
