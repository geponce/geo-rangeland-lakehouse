"""Per-cell statistics on a 1 m UTM grid, computed in Earth Engine.

For each month the fine rasters are aggregated into 1 m cells (EPSG:32612) with
reduceResolution, so the pixel work stays in Earth Engine:
- class counts from the 5 cm classification (5 cm pixels touching each cell)
- canopy height mean, p90, max and the share above 0.5 m from the 1 cm CHM
- mean red, green, blue and mean Excess Green from the 1 cm orthomosaic
Cells are kept only where the classification has data in both months.

Usage:
    python ee/cells.py sample [--site P01] [--size 20]   # small box, pulled with getInfo
    python ee/cells.py export [--sites P01 P02] [--dry-run]   # table assets
    python ee/cells.py status
    python ee/cells.py download [--sites P01]   # CSVs to data/raw/cells/
"""

from __future__ import annotations

import argparse
import csv
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

import ee
from inspect_assets import ASSETS, init_ee, valid_patches
from patches import assign_ids

GRID_CRS = "EPSG:32612"
CELL_M = 1
MONTHS = {"2019-05": "may", "2019-09": "sep"}
CLASS_BANDS = ["herb_px", "woody_px", "bare_px", "shadow_px"]  # values 1, 2, 3, 4
CHM_TALL_M = 0.5
COLUMNS = [
    "cell_id", "site_id", "month", "col", "row", "lon", "lat",
    *CLASS_BANDS, "total_px",
    "chm_mean", "chm_p90", "chm_max", "chm_frac_gt_50cm",
    "red_mean", "green_mean", "blue_mean", "exg_mean",
]  # fmt: skip


def utm() -> ee.Projection:
    """The 1 m grid projection. Its origin is 0, 0 in UTM, so cells align to whole metres."""
    return ee.Projection(GRID_CRS).atScale(CELL_M)


def class_counts(month: str) -> ee.Image:
    """Count of 5 cm pixels per class touching each 1 m cell (about 500 when the cell is full).

    reduceResolution with a weighted sum returns 1 here, so the sum is unweighted. Every
    5 cm pixel that touches the cell counts once, which means pixels on a cell border count
    in both neighbours (about 7 percent extra). Class shares stay within about 1 percentage
    point of area-weighted shares, and counts are whole numbers that add up to total_px.
    """
    cls = ee.Image(ASSETS[f"class_{MONTHS[month]}"])
    # Comparing with a constant image drops the 5 cm projection, so pin it back.
    onehot = cls.eq([1, 2, 3, 4]).rename(CLASS_BANDS).setDefaultProjection(cls.projection())
    counts = onehot.reduceResolution(ee.Reducer.sum().unweighted(), maxPixels=1024)
    # Count valid pixels directly. Summing the four bands with reduce(sum) after
    # reduceResolution gave wrong totals in partly empty edge cells (145 instead of 275).
    total = cls.reduceResolution(ee.Reducer.count(), maxPixels=1024).rename("total_px")
    return counts.addBands(total)


def chm_stats(month: str) -> ee.Image:
    """Canopy height statistics per cell from the 1 cm CHM."""
    chm = ee.Image(ASSETS[f"chm_{MONTHS[month]}"]).select([0]).rename("chm")
    stats = chm.reduceResolution(
        ee.Reducer.mean()
        .combine(ee.Reducer.percentile([90]), sharedInputs=True)
        .combine(ee.Reducer.max(), sharedInputs=True),
        maxPixels=16384,
    )
    tall = (
        chm.gt(CHM_TALL_M)
        .rename("chm_frac_gt_50cm")
        .setDefaultProjection(chm.projection())
        .reduceResolution(ee.Reducer.mean(), maxPixels=16384)
    )
    return stats.rename(["chm_mean", "chm_p90", "chm_max"]).addBands(tall)


def ortho_stats(month: str) -> ee.Image:
    """Mean RGB and mean Excess Green (2g - r - b on chromatic coordinates) per cell."""
    src = ee.Image(ASSETS[f"ortho_{MONTHS[month]}"])
    rgb = src.rename(["red", "green", "blue"]).toFloat()
    total = rgb.reduce(ee.Reducer.sum())
    exg = (
        rgb.select("green").multiply(2).subtract(rgb.select("red")).subtract(rgb.select("blue"))
        .divide(total)
        .updateMask(total.gt(0))
        .rename("exg")
    )  # fmt: skip
    return (
        rgb.addBands(exg)
        .setDefaultProjection(src.projection())
        .reduceResolution(ee.Reducer.mean(), maxPixels=16384)
        .rename(["red_mean", "green_mean", "blue_mean", "exg_mean"])
    )


def both_months_mask() -> ee.Image:
    """1 where the classification has data in both May and September."""
    may = class_counts("2019-05").select("total_px").gt(0)
    sep = class_counts("2019-09").select("total_px").gt(0)
    return may.And(sep)


def cell_image(month: str) -> ee.Image:
    """All per-cell bands for one month, masked to cells with data in both months.

    There is no explicit reproject. sample() requests the 1 m UTM grid, and
    reduceResolution aggregates to whatever grid the output asks for. An explicit
    reproject made batch exports evaluate the whole survey extent and fail with
    "Reprojection output too large".
    """
    xy = ee.Image.pixelCoordinates(utm()).floor().toLong().rename(["col", "row"])
    lonlat = ee.Image.pixelLonLat().rename(["lon", "lat"])
    img = (
        xy.addBands(lonlat)
        .addBands(class_counts(month))
        .addBands(chm_stats(month))
        .addBands(ortho_stats(month))
    )
    return img.updateMask(both_months_mask())


def cells_in(region: ee.Geometry, month: str, site_id: str) -> ee.FeatureCollection:
    """Sample every 1 m cell in a region into a table with the output columns."""
    samples = cell_image(month).sample(
        region=region,
        projection=utm(),
        scale=CELL_M,
        dropNulls=False,
        # The 1 cm ortho and CHM need the smallest tiles. At tileScale 8 they fail with
        # "Reprojection output too large".
        tileScale=16,
        # Table assets need a geometry on every feature. The cell centre point is kept in
        # the asset but not in the CSV download (only COLUMNS are selected).
        geometries=True,
    )
    samples = samples.filter(ee.Filter.notNull(["total_px"]))

    def tidy(f: ee.Feature) -> ee.Feature:
        col = ee.Number(f.get("col"))
        row = ee.Number(f.get("row"))
        return f.set(
            {
                "cell_id": col.multiply(10_000_000).add(row),
                "site_id": site_id,
                "month": month,
            }
        )

    return samples.map(tidy)


def site_geometries() -> dict[str, ee.Geometry]:
    """The 43 May classification patches as sites P01..P43, same order as patches.py."""
    feats = valid_patches(ASSETS["class_may"], 5.0).map(
        lambda f: f.set(
            {
                "src_index": f.get("system:index"),
                "centroid_lon": f.geometry().centroid(1).coordinates().get(0),
                "centroid_lat": f.geometry().centroid(1).coordinates().get(1),
            }
        )
    ).getInfo()["features"]
    ids = assign_ids(feats, "x")
    out = {}
    for f in feats:
        n = ids[f["properties"]["src_index"]].split("_")[1]
        out[f"P{n}"] = ee.Geometry(f["geometry"])
    return dict(sorted(out.items()))


def run_sample(site: str, size_m: int, out: Path) -> None:
    """Pull a size_m by size_m box at the site's interior point for both months."""
    sites = site_geometries()
    point = sites[site].centroid(1)
    # Snap the box to whole metres in UTM so it covers whole cells.
    e, n = point.transform(GRID_CRS, 1).coordinates().getInfo()
    e0, n0 = int(e) - size_m // 2, int(n) - size_m // 2
    box = ee.Geometry.Rectangle([e0, n0, e0 + size_m, n0 + size_m], GRID_CRS, False)
    rows: list[dict[str, Any]] = []
    for month in MONTHS:
        t0 = time.time()
        feats = cells_in(box, month, site).getInfo()["features"]
        print(f"{site} {month}: {len(feats)} cells in {time.time() - t0:.1f} s")
        rows += [{c: f["properties"].get(c) for c in COLUMNS} for f in feats]
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {out}")


ASSET_FOLDER = "srer_lakehouse"
TASK_PREFIX = "srer_cells_"


def asset_root() -> str:
    """Dedicated asset folder for this repo, built from EE_PROJECT in .env."""
    return f"projects/{os.environ['EE_PROJECT']}/assets/{ASSET_FOLDER}"


def table_name(site: str, month: str) -> str:
    """Asset and task name for one site and month, such as srer_cells_P01_2019_05."""
    return f"{TASK_PREFIX}{site}_{month.replace('-', '_')}"


def ensure_folder(path: str) -> None:
    """Create the repo's asset folder if it does not exist. Only this exact path is read."""
    try:
        ee.data.getAsset(path)
    except ee.EEException:
        ee.data.createAsset({"type": "FOLDER"}, path)
        print("created the asset folder for this repo")


def asset_exists(asset_id: str) -> bool:
    """True if this exact asset exists. Nothing else is listed."""
    try:
        ee.data.getAsset(asset_id)
        return True
    except ee.EEException:
        return False


def run_export(sites: list[str] | None, dry_run: bool, overwrite: bool = False) -> None:
    """Start one table-asset export per site and month (batch tasks, no billing needed).

    The patch polygon is buffered by 2 m so edge cells whose centre falls just outside the
    5 m vectorized outline are kept. Rare duplicates between close patches are removed in
    Stage 2. Existing assets are skipped, so the command can be rerun after a failure.
    With overwrite, this repo's existing srer_cells_* table for that site and month is
    deleted first and exported again.
    """
    root = asset_root()
    if not dry_run:
        ensure_folder(root)
    geoms = site_geometries()
    for site in sites or list(geoms):
        region = geoms[site].buffer(2, 1)
        for month in MONTHS:
            name = table_name(site, month)
            asset_id = f"{root}/{name}"
            if dry_run:
                print(f"[dry run] {name}")
                continue
            if asset_exists(asset_id):
                if not overwrite:
                    print(f"skip {name} (asset exists)")
                    continue
                assert name.startswith(TASK_PREFIX) and asset_id.startswith(root + "/")
                ee.data.deleteAsset(asset_id)
                print(f"deleted old {name}")
            task = ee.batch.Export.table.toAsset(
                collection=cells_in(region, month, site).select(COLUMNS),
                description=name,
                assetId=asset_id,
            )
            task.start()
            print(f"started {name}")


def run_status() -> None:
    """Summarize this repo's export tasks (only tasks named srer_cells_*)."""
    latest: dict[str, dict[str, Any]] = {}
    for task in ee.data.getTaskList():
        desc = task.get("description", "")
        if desc.startswith(TASK_PREFIX) and desc not in latest:
            latest[desc] = task  # newest first
    counts: dict[str, int] = {}
    for task in latest.values():
        counts[task["state"]] = counts.get(task["state"], 0) + 1
    print("tasks by state:", counts)
    done = [
        (t["update_timestamp_ms"] - t["start_timestamp_ms"]) / 60000
        for t in latest.values()
        if t["state"] == "COMPLETED" and t.get("start_timestamp_ms")
    ]
    if done:
        print(f"completed run time (min): min {min(done):.1f}, max {max(done):.1f}, "
              f"total {sum(done):.1f}")
    for name, t in sorted(latest.items()):
        if t["state"] in ("FAILED", "CANCELLED"):
            print(f"  {name}: {t['state']} {t.get('error_message', '')}")


def run_download(out_dir: Path, sites: list[str] | None, overwrite: bool) -> None:
    """Download each exported table as CSV to out_dir/month=YYYY-MM/site=Pnn/cells.csv."""
    root = asset_root()
    wanted = sites or [f"P{i:02d}" for i in range(1, 44)]
    total = 0
    for site in wanted:
        for month in MONTHS:
            dest = out_dir / f"month={month}" / f"site={site}" / "cells.csv"
            if dest.exists() and not overwrite:
                continue
            asset_id = f"{root}/{table_name(site, month)}"
            try:
                ee.data.getAsset(asset_id)
            except ee.EEException:
                print(f"missing {table_name(site, month)} (export not finished?)")
                continue
            url = ee.FeatureCollection(asset_id).getDownloadURL(
                filetype="csv", selectors=COLUMNS, filename=table_name(site, month)
            )
            dest.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(url, timeout=600) as resp, open(dest, "wb") as fh:
                fh.write(resp.read())
            with open(dest) as fh:
                n = sum(1 for _ in fh) - 1
            total += n
            print(f"{site} {month}: {n} rows")
    print(f"downloaded {total} rows into {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="pull a small box with getInfo")
    s.add_argument("--site", default="P01")
    s.add_argument("--size", type=int, default=20)
    s.add_argument("--out", type=Path, default=Path("data/processed/sample_cells.csv"))
    e = sub.add_parser("export", help="start table-asset exports, one per site and month")
    e.add_argument("--sites", nargs="*", help="site ids such as P01 P02 (default all 43)")
    e.add_argument("--dry-run", action="store_true")
    e.add_argument("--overwrite", action="store_true", help="re-export existing tables")
    sub.add_parser("status", help="summarize this repo's export tasks")
    d = sub.add_parser("download", help="download exported tables as CSV")
    d.add_argument("--sites", nargs="*")
    d.add_argument("--out", type=Path, default=Path("data/raw/cells"))
    d.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    init_ee()
    if args.cmd == "sample":
        run_sample(args.site, args.size, args.out)
    elif args.cmd == "export":
        run_export(args.sites, args.dry_run, args.overwrite)
    elif args.cmd == "status":
        run_status()
    elif args.cmd == "download":
        run_download(args.out, args.sites, args.overwrite)


if __name__ == "__main__":
    main()
