# ADR-0002: Export through Earth Engine table assets, not Cloud Storage

**Status:** accepted
**Date:** 2026-12-01

## Context
The plan exported per-cell tables with `Export.table.toCloudStorage`. Creating the bucket
failed because the Earth Engine Cloud project has no billing account, and Cloud Storage needs
one even within its free tier. Earth Engine itself runs without billing for noncommercial use.
The Databricks Free Edition workspace runs on AWS and cannot read Cloud Storage directly
anyway (see the feature check in `docs/plan.md`), so files go through a local copy in either
case.

## Decision
- Export each site and month with `Export.table.toAsset` into a dedicated folder for this
  repo, `projects/<EE_PROJECT>/assets/srer_lakehouse/`, as tables named
  `srer_cells_<site>_<YYYY_MM>` (86 tables).
- Download each table as CSV with `getDownloadURL` into
  `data/raw/cells/month=<YYYY-MM>/site=<Pnn>/cells.csv`.
- Copy that folder to the Volume `srer.bronze.raw` with `databricks fs cp`.
- `ee/cells.py` has `export`, `status` and `download` commands. Export skips tables that
  already exist, so it can be rerun after a failure.

## Consequences
- No billing account or card is needed. Cost is zero.
- One extra step (download) compared with a Cloud Storage export.
- The asset folder holds a copy of the exported tables. It can be deleted after the CSVs are
  in the Volume, or kept as the Earth Engine side of the lineage.
- If billing is added later, switching back to `toCloudStorage` is a small change in
  `run_export`. The `month=` and `site=` folder layout stays the same.
