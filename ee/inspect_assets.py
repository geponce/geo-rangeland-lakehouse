"""Inspect the six public SRER 2019 drone assets in Earth Engine.

Prints bands, data types, projection, pixel size, footprint, asset size and a
coarse sample of values for each asset. Only the six assets listed in ASSETS are
read. Nothing is written or exported.

Usage:
    python ee/inspect_assets.py [--json data/processed/asset_inspection.json]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import ee
from dotenv import load_dotenv

ROOT = "users/gponce/usda_ars/assets/images/aes/srer/suas/2019"
ASSETS: dict[str, str] = {
    "ortho_may": f"{ROOT}/full_ortho_srer_may_2019_1cm",
    "ortho_sep": f"{ROOT}/full_ortho_srer_sept_2019_1cm",
    "chm_may": f"{ROOT}/chm_may_2019",
    "chm_sep": f"{ROOT}/chm_sept_2019",
    "class_may": f"{ROOT}/full_ortho_classified_may_2019_5cm",
    "class_sep": f"{ROOT}/full_ortho_classified_sep_2019_5cm",
}

# Coarse sampling scale (m) for value summaries. Exact stats come in Stage 1.
SAMPLE_SCALE_M = 2.0


def init_ee() -> None:
    """Initialize Earth Engine with the project from the environment."""
    load_dotenv()
    ee.Initialize(project=os.environ["EE_PROJECT"])


def describe_metadata(asset_id: str) -> dict[str, Any]:
    """Return metadata that needs no pixel computation."""
    meta = ee.data.getAsset(asset_id)
    img = ee.Image(asset_id)
    proj = img.projection()
    footprint = img.geometry()
    info = ee.Dictionary(
        {
            "bands": img.bandNames(),
            "band_types": img.bandTypes(),
            "proj": proj,
            "nominal_scale_m": proj.nominalScale(),
            "footprint_area_ha": footprint.area(maxError=1).divide(1e4),
            "footprint_bounds": footprint.bounds(maxError=1).coordinates(),
            "footprint_type": footprint.type(),
            "footprint_parts": footprint.geometries().size(),
        }
    ).getInfo()
    info["size_bytes"] = int(meta.get("sizeBytes", 0))
    info["start_time"] = meta.get("startTime")
    info["properties"] = meta.get("properties", {})
    info["band_meta"] = [
        {k: b.get(k) for k in ("id", "dataType", "grid")} for b in meta.get("bands", [])
    ]
    return info


def summarize_values(asset_id: str, is_class: bool) -> dict[str, Any]:
    """Coarse value summary at SAMPLE_SCALE_M (nearest-neighbour sampling)."""
    img = ee.Image(asset_id)
    region = img.geometry()
    if is_class:
        reducer = ee.Reducer.frequencyHistogram()
    else:
        reducer = (
            ee.Reducer.minMax()
            .combine(ee.Reducer.mean(), sharedInputs=True)
            .combine(ee.Reducer.percentile([1, 50, 99]), sharedInputs=True)
        )
    stats = img.reduceRegion(
        reducer=reducer,
        geometry=region,
        scale=SAMPLE_SCALE_M,
        maxPixels=1e10,
        tileScale=4,
    )
    return stats.getInfo()


def valid_patches(asset_id: str, scale_m: float = 5.0) -> ee.FeatureCollection:
    """Vectorize the valid-data mask of an asset into contiguous patches.

    image.geometry() only returns the bounding box of these mosaics, so the
    real footprints come from the mask. Pixels touching at the given scale,
    including at corners (8-connected), belong to the same patch. For the 1 cm
    assets the mask is read from Earth Engine's pyramid at scale_m.
    """
    img = ee.Image(asset_id)
    valid = img.mask().reduce(ee.Reducer.max()).gt(0).selfMask().rename("valid")
    patches = valid.reduceToVectors(
        geometry=img.geometry(),
        scale=scale_m,
        geometryType="polygon",
        eightConnected=True,
        maxPixels=1e10,
        tileScale=4,
    )
    return patches.map(lambda f: f.set("area_ha", f.geometry().area(1).divide(1e4)))


def find_sites(asset_id: str, scale_m: float = 5.0) -> dict[str, Any]:
    """Count separate survey patches and summarize their areas."""
    patches = valid_patches(asset_id, scale_m)
    areas = patches.aggregate_array("area_ha")
    return ee.Dictionary(
        {
            "scale_m": scale_m,
            "n_patches": patches.size(),
            "total_area_ha": areas.reduce(ee.Reducer.sum()),
            "area_ha_stats": areas.reduce(
                ee.Reducer.minMax()
                .combine(ee.Reducer.median(), sharedInputs=True)
                .combine(ee.Reducer.count(), sharedInputs=True)
            ),
            "n_patches_ge_1ha": areas.filter(ee.Filter.gte("item", 1)).size(),
        }
    ).getInfo()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=None, help="write results to this file")
    args = parser.parse_args()

    init_ee()
    results: dict[str, Any] = {}
    for name, asset_id in ASSETS.items():
        print(f"== {name}  {asset_id}")
        meta = describe_metadata(asset_id)
        values = summarize_values(asset_id, is_class=name.startswith("class"))
        sites = find_sites(asset_id)
        results[name] = {"asset_id": asset_id, **meta, "values_at_2m": values, "sites": sites}
        print(json.dumps(results[name], indent=2, default=str))

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(results, indent=2, default=str))
        print(f"wrote {args.json}")


if __name__ == "__main__":
    main()
