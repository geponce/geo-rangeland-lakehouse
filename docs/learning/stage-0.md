# Stage 0. Setup and discovery

## What was built
- A pinned conda env (`environment.yml`). Python 3.11, PySpark 4.2.0 with Java 17, dbt-core 1.12.7 with dbt-databricks 1.13.1, earthengine-api 1.7.53.
- `ee/inspect_assets.py` (`make inspect`). It reads metadata and a coarse 2 m sample from the six SRER assets and counts the real survey patches.
- Unity Catalog objects. Catalog `srer`, schemas `bronze`, `silver`, `gold`, and the Volume `srer.bronze.raw`.
- dbt connection (`make dbt-debug`) with a short-lived token and no stored secret.
- A tested list of which Free Edition features work (see `docs/plan.md`).

## What we learned about the data
- The six rasters are stored in lat and lon degrees (EPSG:4326). The orthos and CHMs are 1 cm and the classifications 5 cm. Each 1 cm ortho is about 1.3 trillion pixels and 70 to 80 GB.
- Earth Engine reports a footprint of about 12,000 ha, but that is only the bounding box. Real data covers about 215 ha per month, in 43 (May) and 44 (September) separate patches. These do not match the 75 survey sites one to one.
- May and September overlap on 97 percent of the area. A 1 m grid gives about 4.2 million rows.

## Concepts in one or two lines each
- **Conda env and pinning.** An isolated Python install. Pinning exact versions means anyone can rebuild the same environment later.
- **Application Default Credentials (ADC).** A login stored by gcloud that Google client libraries pick up automatically, so no key file is needed.
- **Unity Catalog.** Databricks' governance layer. Every table, view and file area sits in a three-level name `catalog.schema.object`, with permissions and lineage tracked centrally.
- **Catalog and schema.** A catalog is the top-level container (here `srer`). Schemas group tables inside it. Here they are the medallion layers `bronze` (raw), `silver` (cleaned and engineered) and `gold` (analysis-ready).
- **Volume.** A governed folder for files that are not tables, such as raw CSVs. It has a path like `/Volumes/srer/bronze/raw/` and the same permissions model as tables.
- **Managed vs external.** Managed means Databricks owns the storage location. External means you point at your own cloud bucket. Free Edition only offers managed (Default Storage).
- **Serverless SQL warehouse.** A SQL engine Databricks starts and stops for you. dbt and dashboards send SQL to it. It auto-stops after 10 idle minutes, so it costs nothing while unused.
- **Serverless job compute.** Python and Spark tasks run on compute Databricks provides on demand. An "environment" lists the pip packages a task needs.
- **Delta table.** Parquet files plus a transaction log. That gives atomic writes, schema enforcement and time travel.
- **Asset Bundle.** A `databricks.yml` plus resource YAML that defines jobs and dashboards as code. `bundle deploy` creates them and `bundle destroy` removes them.
- **dbt profile.** Tells dbt how to connect (host, warehouse path, token, catalog, schema). Ours reads everything from environment variables.
- **H3.** A global grid of hexagons at fixed resolutions. Databricks SQL has built-in H3 functions, so we can index cells without extra libraries.

## Key takeaways
- Before designing anything I profiled the source rasters in Earth Engine. That showed the 12,000 ha footprint was really about 215 ha in 43 patches, which set the row count at about 4 million and changed how I define a site.
- The six rasters total about 233 GB, mostly the 1 cm orthos and canopy height models, so they stay in Earth Engine, and only per-cell tables move to Databricks.
- In Unity Catalog I set up a `srer` catalog with bronze, silver and gold schemas and a Volume for raw files, so tables and files sit under one permission model.
- I verified each platform feature before relying on it. I found that the catalog has to be created in SQL on Free Edition, that dbt tasks on serverless need a job environment with dbt-databricks, and that reading GCS directly is not possible from an AWS workspace.
- Credentials never touch git. dbt gets a one-hour OAuth token from the Databricks CLI at run time, and all IDs live in a gitignored `.env`.
