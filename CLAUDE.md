# srer-lakehouse — Project Guide for Claude

## What this project is
A public project by Guillermo Ponce, PhD (remote sensing data scientist, Tucson AZ). It turns his own public 2019 drone survey of the Santa Rita Experimental Range (SRER) in Google Earth Engine into an analytics lakehouse on Databricks, built with **PySpark**, **dbt** and **Databricks** (Unity Catalog, Delta, Jobs, Asset Bundles, SQL warehouse, dashboard).

Science question that drives every table:
**How did herbaceous cover, bare ground and canopy height change between May 2019 (dry, before the monsoon) and September 2019 (after the monsoon) across SRER, and where is bare ground connected enough to signal erosion risk?**
This ties to his published work on ecological states and bare-ground patchiness (Largest Patch Index).

Purpose: part of agentic AI training in the geospatial field. Claude Code works as the coding agent across Earth Engine, PySpark, dbt and Databricks. The repo must read as professional, honest and reproducible, the same standard as `geo-embeddings-agents` and `geo-k8s`.

Status: folder set up 2026-12-01. Nothing built yet. Work through `docs/plan.md` in order.

## Owner
- Guillermo Ponce. 10+ years remote sensing, Google Earth Engine (JS and Python), ML and validation, Python and R, HPC. Built `geo-embeddings-agents` (Databricks Free Edition, Delta, MLflow, Vector Search) and `geo-k8s` (Kubernetes, GitHub Actions).
- Explain each PySpark and dbt concept briefly the first time it comes up (DataFrame vs SQL, lazy evaluation, partitions, schema enforcement, dbt sources, refs, materializations, tests, seeds, incremental models, lineage), so every piece can be explained in plain words.
- Uses Claude Code daily. Prefers plain language. Keep sessions focused and end each stage with a short "key takeaways" note in `docs/learning/`.
- More context about the owner lives in `CLAUDE.local.md` (gitignored).

## The three tools and exactly what each one does here
Keep these roles clean. Do not let one tool quietly do another tool's job.

| Tool | Its job in this project | Why this tool |
|---|---|---|
| **Earth Engine (Python API)** | Reduce the rasters to a table. Build a regular grid over the survey footprints and compute per-cell statistics for each month: class fractions from the 5 cm classification, canopy height stats from the CHM, a greenness index from the 1 cm orthomosaic. Export tables to Earth Engine table assets (ADR-0002). | The pixels live in Earth Engine and are far too large to move. Earth Engine does the raster work; everything after is tabular. |
| **PySpark (on Databricks)** | Ingest and engineer. Read the raw CSV exports from a Unity Catalog Volume with an explicit schema, parse the class histogram into columns, add H3 indexes, flag data quality issues, and compute **neighborhood features with a self-join on grid row and column** (fraction of the 8 neighbors that are mostly bare, a connectivity proxy). Write Delta tables in the `bronze` and `silver` schemas. | Schema enforcement, nested parsing, joins and window functions across millions of rows are what Spark is for. Python logic is testable with a local SparkSession. |
| **dbt (dbt-databricks)** | Model, test and document. SQL models turn `silver` into analysis-ready `gold` tables: shadow-adjusted cover, May to September change per cell, per-site summaries, H3 rollups. Seeds hold the class map. Tests enforce keys, accepted values and that fractions sum to 1. `dbt docs` gives the lineage graph. | Business logic as versioned, tested SQL with lineage is what dbt is for. It runs against the Databricks SQL warehouse. |
| **Databricks** | The platform. Unity Catalog (catalog, schemas, a Volume for raw files), Delta tables, serverless compute, a **Job defined in a Databricks Asset Bundle** (`databricks.yml`) that runs the PySpark task then the dbt task, and an AI/BI dashboard on the `gold` tables. | Governance, orchestration and deployment as code in one place. |

## Stack
- **Conda env** `srer-lakehouse` (`environment.yml`). Python 3.11. Pin exact versions once things work (same as geo-embeddings-agents).
- **Earth Engine auth (learned 2026-11-12 in geo-embeddings-agents):** `earthengine authenticate` is blocked by Google. Use `gcloud auth application-default login --scopes=https://www.googleapis.com/auth/earthengine,https://www.googleapis.com/auth/cloud-platform` then `gcloud auth application-default set-quota-project <project>`. Initialize with `ee.Initialize(project=os.environ["EE_PROJECT"])`.
- **No Drive exports.** Export tables to Earth Engine table assets (`Export.table.toAsset`) in the repo's own folder `srer_lakehouse/`, then download them as CSV (ADR-0002). Pull small samples with `getInfo`. The Cloud project has no billing account, so Cloud Storage is not used.
- **Databricks Free Edition** (serverless only). CLI profile in `.env` as `DATABRICKS_CONFIG_PROFILE`. Databricks agent skills are installed in Claude Code (`/databricks:setup`, `/databricks:doctor`). Free Edition has limits. **Verify each feature before designing around it** (dbt task type in Jobs, Asset Bundle deploy, AI/BI dashboards, H3 SQL functions, Volumes). Record what works and what does not in `docs/plan.md`.
- **dbt**: `dbt-core` with the `dbt-databricks` adapter, profile pointing at the serverless SQL warehouse. `profiles.yml` lives in `~/.dbt/` or uses env vars. Never commit tokens or hosts.
- **Local PySpark** for unit tests only (`pyspark` in the env, small fixtures under `tests/fixtures/`).

## Data (his own public assets, published in the awesome-gee-community-catalog)
Only these six assets. Read them, never modify them.
```
users/gponce/usda_ars/assets/images/aes/srer/suas/2019/full_ortho_srer_may_2019_1cm
users/gponce/usda_ars/assets/images/aes/srer/suas/2019/full_ortho_srer_sept_2019_1cm
users/gponce/usda_ars/assets/images/aes/srer/suas/2019/chm_may_2019
users/gponce/usda_ars/assets/images/aes/srer/suas/2019/chm_sept_2019
users/gponce/usda_ars/assets/images/aes/srer/suas/2019/full_ortho_classified_may_2019_5cm
users/gponce/usda_ars/assets/images/aes/srer/suas/2019/full_ortho_classified_sep_2019_5cm
```
- Classification values: 1 Herb, 2 Woody, 3 Bareground, 4 Shadow.
- Catalog page: https://gee-community-catalog.org/projects/srer_drone/ (cite it and the drone paper, Gillan et al. 2021, in the README).
- First inspect each asset (bands, scale, projection, footprint, nodata) before designing the grid. Record findings in `docs/plan.md`.
- Keep raw exports out of git (`data/` is gitignored). Commit only tiny fixtures for tests.

## Rules
- **Honesty first.** Report real row counts, run times and limitations. If the data is small enough that Spark is not strictly needed, say so plainly in the README and explain that the pipeline is built to scale to the full 1 cm data or more surveys. Never claim production use.
- **No secrets in git.** No Cloud project IDs, tokens, Databricks hosts, warehouse IDs or bucket names. Use `.env` (gitignored) and environment variables. Private details go in `CLAUDE.local.md` (gitignored).
- **No employer or client content.** Nothing from any employer or client. Only the six public SRER assets above and other public catalog data.
- **Earth Engine project hygiene.** The Cloud project may hold unrelated private assets. Never list, read or export anything except the six assets above. Write any new assets under a dedicated folder for this repo.
- **Reproducible.** Every table comes from code in the repo. One command per stage (Makefile targets).
- **Small and incremental.** Small, reviewable steps. Commit only when Guillermo asks.
- **Personal details stay private.** Anything personal about the owner beyond the Owner section above, including employer or client names, goes only in `CLAUDE.local.md`, never in tracked files.
- **Code style.** Python with type hints, small functions, docstrings, pytest tests for core logic (including PySpark transforms with a local SparkSession). SQL in dbt follows one model per file, CTE style, lower-case keywords.
- **Decisions** go in `docs/adr/` as short ADRs (context, decision, consequences), like geo-k8s.
- **Writing style** in README and docs: plain, clear language. Avoid colons, semicolons and em-dashes in prose.

## Folder layout
```
srer-lakehouse/
├── CLAUDE.md              this file
├── README.md              public overview (grows as stages complete)
├── Makefile               one target per stage
├── environment.yml        conda env "srer-lakehouse"
├── .env.example           names of the env vars (no values)
├── ee/                    Earth Engine grid and export scripts
├── src/srer_lakehouse/    reusable Python (PySpark transforms, schemas, helpers)
├── spark/                 entry points for Databricks job tasks (ingest, features)
├── dbt_srer/              dbt project (models/staging, intermediate, marts, seeds, tests, macros)
├── databricks/            databricks.yml bundle and resources/ (job, dashboard)
├── docs/plan.md           stage checklist and decisions log
├── docs/adr/              architecture decision records
├── docs/learning/         per-stage notes and key takeaways
├── tests/                 pytest tests and small fixtures
└── data/                  raw/ and processed/ (gitignored)
```
