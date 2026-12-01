"""Export the contiguous data patches of the six SRER assets and match them.

For each asset the valid-data mask is vectorized at SCALE_M (8-connected). Every
patch gets a stable id (north to south, then west to east), its area and its
centroid. Each patch is then matched to the patches of the May classification
(the reference) that it overlaps, with the overlap area.

Outputs (small, pulled with getInfo, written under data/processed/patches/):
    patches.geojson   one polygon per patch and asset
    patches.csv       the same without geometry
    matches.csv       one row per (patch, overlapping reference patch)

Usage:
    python ee/patches.py
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import ee
from inspect_assets import ASSETS, init_ee, valid_patches

SCALE_M = 5.0
REFERENCE = "class_may"
OUT_DIR = Path("data/processed/patches")


def patches_with_overlaps(name: str, reference: ee.FeatureCollection) -> ee.FeatureCollection:
    """Patches of one asset, each carrying its overlaps with the reference patches."""
    patches = valid_patches(ASSETS[name], SCALE_M)

    def add_overlaps(f: ee.Feature) -> ee.Feature:
        geom = f.geometry()
        hits = reference.filterBounds(geom).map(
            lambda r: ee.Feature(
                None,
                {
                    "ref_index": r.get("system:index"),
                    "overlap_ha": r.geometry().intersection(geom, 1).area(1).divide(1e4),
                },
            )
        )
        hits = hits.filter(ee.Filter.gt("overlap_ha", 0))
        centroid = geom.centroid(1).coordinates()
        return f.set(
            {
                "asset": name,
                "src_index": f.get("system:index"),
                "centroid_lon": centroid.get(0),
                "centroid_lat": centroid.get(1),
                "ref_indexes": hits.aggregate_array("ref_index"),
                "ref_overlaps_ha": hits.aggregate_array("overlap_ha"),
            }
        )

    return patches.map(add_overlaps)


def assign_ids(features: list[dict[str, Any]], prefix: str) -> dict[str, str]:
    """Map system:index to a stable id ordered north to south, then west to east."""
    ordered = sorted(
        features,
        key=lambda f: (-round(f["properties"]["centroid_lat"], 4), f["properties"]["centroid_lon"]),
    )
    return {f["properties"]["src_index"]: f"{prefix}_{i + 1:02d}" for i, f in enumerate(ordered)}


def main() -> None:
    init_ee()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    reference = valid_patches(ASSETS[REFERENCE], SCALE_M)

    fetched: dict[str, list[dict[str, Any]]] = {}
    for name in ASSETS:
        print(f"vectorizing {name} ...", flush=True)
        fetched[name] = patches_with_overlaps(name, reference).getInfo()["features"]
        print(f"  {len(fetched[name])} patches")

    ids = {name: assign_ids(feats, name) for name, feats in fetched.items()}
    ref_ids = ids[REFERENCE]

    geo_features, rows, matches = [], [], []
    for name, feats in fetched.items():
        for f in feats:
            p = f["properties"]
            pid = ids[name][p["src_index"]]
            ref_list = [ref_ids[i] for i in p["ref_indexes"]]
            row = {
                "asset": name,
                "patch_id": pid,
                "area_ha": round(p["area_ha"], 3),
                "centroid_lon": round(p["centroid_lon"], 6),
                "centroid_lat": round(p["centroid_lat"], 6),
                "n_ref_overlaps": len(ref_list),
                "ref_patch_ids": ";".join(ref_list),
            }
            rows.append(row)
            geo_features.append({"type": "Feature", "geometry": f["geometry"], "properties": row})
            for rid, ha in zip(ref_list, p["ref_overlaps_ha"]):
                matches.append(
                    {"asset": name, "patch_id": pid, "ref_patch_id": rid, "overlap_ha": round(ha, 3)}
                )

    rows.sort(key=lambda r: (r["asset"], r["patch_id"]))
    (OUT_DIR / "patches.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": geo_features})
    )
    for fname, data in (("patches.csv", rows), ("matches.csv", matches)):
        with open(OUT_DIR / fname, "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(data[0].keys()))
            writer.writeheader()
            writer.writerows(data)
    print(f"wrote {OUT_DIR}/patches.geojson, patches.csv, matches.csv")


if __name__ == "__main__":
    main()
