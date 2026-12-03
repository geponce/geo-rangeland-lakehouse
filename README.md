# geo-rangeland-lakehouse

**From drone pixels to a tested lakehouse.** A 2019 drone survey of the Santa Rita
Experimental Range (SRER) in Google Earth Engine, turned into analysis-ready tables on
Databricks with PySpark and dbt.

```mermaid
flowchart LR
    subgraph EE["Google Earth Engine"]
        RAW["Six public SRER rasters<br/>1 cm RGB ortho, 1 cm canopy height, 5 cm classes<br/>May and Sep 2019, about 233 GB"]
        GRID["Regular grid over 43 survey patches<br/>per cell class counts, height stats, greenness"]
        RAW --> GRID
    end

    GRID -- "table export" --> ASSETS[("Earth Engine<br/>table assets")]
    ASSETS -- "CSV download,<br/>databricks fs cp" --> VOL

    subgraph DBX["Databricks, Unity Catalog catalog srer"]
        VOL[("Volume<br/>bronze.raw")]
        BRONZE["bronze.cells_raw<br/>Delta"]
        SILVER["silver.cells<br/>silver.cell_neighbors"]
        GOLD["gold marts<br/>seasonal change, site summary, H3 rollup"]
        DASH["AI/BI dashboard"]
        VOL -- "PySpark ingest<br/>explicit schema" --> BRONZE
        BRONZE -- "PySpark features<br/>H3, 8 neighbor self join" --> SILVER
        SILVER -- "dbt models and tests" --> GOLD
        GOLD --> DASH
    end

    JOB{{"Databricks Job<br/>defined as an Asset Bundle"}}
    JOB -.-> BRONZE
    JOB -.-> SILVER
    JOB -.-> GOLD

    classDef ee fill:#d9f2d9,stroke:#2e7d32,color:#1b1b1b
    classDef spark fill:#ffe3c2,stroke:#e8710a,color:#1b1b1b
    classDef dbt fill:#ffd6cc,stroke:#ff694b,color:#1b1b1b
    classDef dbx fill:#d6e4ff,stroke:#1b3a8f,color:#1b1b1b
    class RAW,GRID ee
    class BRONZE,SILVER spark
    class GOLD dbt
    class ASSETS ee
    class VOL,DASH,JOB dbx
```

Green is Earth Engine, orange is PySpark, red is dbt and blue is the Databricks platform.
The raster work stays in Earth Engine. Everything after the export is tabular.

## Outputs
First look at the Stage 1 export for one site. Each pixel in these maps is one 1 m grid
cell computed in Earth Engine from the 5 cm classification.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/p01_bare_dark.png">
  <img alt="Bare-ground share in site P01 for May and September 2019 on a 1 m grid, and the change between them" src="docs/figures/p01_bare_light.png">
</picture>

These are raw shares before shadow adjustment and quality flags, so they are not results
yet. Edges in particular need the Stage 2 quality checks. Maps and charts built from the
tested `gold` tables, plus a link to an interactive outputs dashboard, will replace this
figure in Stages 5 and 6.

## Status
Work in progress. Stage 0 (setup and discovery), Stage 1 (Earth Engine to tables) and
Stage 2 (PySpark bronze and silver) are done. The diagram shows the target design, and later stages fill it in. See `docs/plan.md`
for the checklist, the asset inspection and the Free Edition feature check.

What Stage 2 produced
- A Databricks job of three serverless PySpark tasks, defined in an Asset Bundle, that
  builds `bronze.cells_raw`, `silver.cells` and `silver.cell_neighbors` in 4 min 47 s.
- Silver flags partial edge cells and shadow instead of dropping them. 98.6 percent of
  May cells and 97.2 percent of September cells have usable cover.
- A neighbourhood self-join counts how many of each cell's 8 neighbours are mostly bare.
  Connected bare ground fell by 23 percent from May to September.
- Honest size note. 4.2 million rows would fit in pandas, and most of the job time is
  compute start-up. Spark is used so the same code runs at finer cells or more surveys.

What Stage 1 produced
- 86 Earth Engine exports (43 sites, 2 months) with 2,101,834 cells of 1 m per month,
  4.2 million rows in total, about 0.9 GB of CSV now in a Unity Catalog Volume.
- Every file passes the raw checks (no duplicate cells, class counts add up, same cells in
  both months). About 4 percent of rows lack canopy height at survey edges and are flagged
  in Stage 2.

What discovery found
- The six rasters hold real data on about 215 ha per month, in 43 separate patches in May
  and 44 in September, inside a bounding box of about 12,000 ha.
- May and September overlap on 97 percent of that area.
- A 1 m grid gives about 4.2 million rows for both months. That is modest for Spark.
  The pipeline is built so the same code scales to finer cells or more surveys.

## Question
How did herbaceous cover, bare ground and canopy height change between May 2019 (before
the monsoon) and September 2019 (after it) across SRER, and where is bare ground connected
enough to signal erosion risk?

## What each tool does
| Tool | Role |
|---|---|
| Earth Engine | Reduces 1 cm and 5 cm rasters to per-cell statistics and exports tables |
| PySpark | Ingests exports with an explicit schema, parses class counts, adds H3, computes neighborhood features with a self-join |
| dbt | Turns silver tables into tested, documented gold models with lineage |
| Databricks | Unity Catalog, Delta, a Job defined as an Asset Bundle, SQL warehouse and dashboard |

## Data
SRER drone survey 2019 (May and September), 1 cm orthomosaics, canopy height models and
5 cm land-cover classifications, published in the
[awesome-gee-community-catalog](https://gee-community-catalog.org/projects/srer_drone/).

## License
MIT
