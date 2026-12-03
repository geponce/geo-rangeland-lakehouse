# Stage 2. PySpark ingestion and features

## What was built
- `bronze.cells_raw`. The 86 CSVs from the Volume, read with an explicit schema, plus the source file and load time of each row. Delta, partitioned by month.
- `silver.cells`. One row per cell and month with class fractions, `coverage`, quality flags and an H3 index at resolution 12.
- `silver.cell_neighbors`. For each cell, how many of its 8 neighbours are mostly bare, and its bare-ground rank within its site.
- An Asset Bundle in `databricks/` with one job, `srer_pipeline`, of three serverless tasks (ingest, clean, features). `make deploy` and `make run`.
- 13 new local Spark tests (25 in total).

## Numbers
- 4,203,668 rows at every step. 910 MB of CSV became 182 MB of Delta.
- The full job took 4 min 47 s. The three writes took 35, 12 and 13 s. The rest was serverless start-up.
- 98.6 percent (May) and 97.2 percent (September) of cells have usable cover. September has 9 times more shadowy cells.
- Connected bare ground (bare cells with at least 75 percent bare neighbours) fell from 157,745 cells in May to 122,108 in September.

## Concepts in one or two lines each
- **DataFrame.** A table that Spark spreads over many machines. You describe what you want with methods like `select`, `filter`, `join` and `groupBy`, and Spark works out how to compute it.
- **Lazy evaluation.** Methods like `filter` or `join` only add steps to a plan. Nothing runs until an action such as `count`, `collect` or a write. Spark then runs only what the action needs, which is why a test that only counted rows never parsed the bad value.
- **Explicit schema.** Every column's name and type is declared, so Spark does not guess. With a header check and FAILFAST mode, a file that does not match stops the job instead of loading wrong values. On CSV, Spark does not enforce "not null", so a separate check does.
- **Delta table and partitions.** Delta stores Parquet files plus a log of every change. Partitioning by month puts each month in its own folder, so a query for one month skips the other.
- **Window function.** Computes a value for each row from a group of related rows, without collapsing the group. Used to keep the newest copy of each cell (`row_number`) and to rank cells by bare fraction within a site (`percent_rank`).
- **Self-join.** A table joined to itself, here to pair every cell with its neighbours. Joining on an exact computed key (an equi-join) lets Spark use a sort-merge or hash join. A range condition such as "col within 1" would force it to compare far more pairs.
- **explode.** Turns an array in one row into one row per element. Each cell becomes 8 rows, one per neighbour id.
- **Asset Bundle task.** A Python file that a serverless job runs. Tasks run in order through `depends_on` and share the compute once it has started.

## Key takeaways
- Bronze keeps the data as it arrived plus lineage columns. Silver adds meaning (fractions, flags, H3) without dropping rows, so every decision stays visible and reversible.
- The checks are layered. Raw file checks run before upload, the schema and header checks run at read, and a null check runs after the write. Each layer catches a different kind of error.
- Profiling the bronze table before writing the flags paid off. It set thresholds from the data and found an error in my own notes (a full cell holds about 525 pixels, not 400).
- The neighbour step is the real Spark work. Turning "the 8 cells around me" into exact keys makes it a standard join that scales. The local plan confirms Spark uses a sort-merge join.
- At 4.2 million rows Spark is not strictly needed. Most of the job time is compute start-up, not work. The same code runs unchanged at 0.5 m cells or with more surveys, which is the reason to build it this way.
