#!/usr/bin/env bash
# Copy the downloaded per-cell CSVs (data/raw/cells/) to the Volume srer.bronze.raw/cells/.
# Keeps the month=YYYY-MM/site=Pnn/ folder layout. Uses the profile from .env.
set -euo pipefail
cd "$(dirname "$0")/.."

set -a
# shellcheck disable=SC1091
source .env
set +a
: "${DATABRICKS_CONFIG_PROFILE:?set DATABRICKS_CONFIG_PROFILE in .env}"
catalog="${SRER_CATALOG:-srer}"
src="data/raw/cells"
dest="dbfs:/Volumes/${catalog}/bronze/raw/cells"

[ -d "$src" ] || { echo "no $src, run make cells-download first" >&2; exit 1; }

databricks fs mkdirs "$dest" --profile "$DATABRICKS_CONFIG_PROFILE"
databricks fs cp -r --overwrite "$src" "$dest" --profile "$DATABRICKS_CONFIG_PROFILE"
for month_dir in $(databricks fs ls "$dest" --profile "$DATABRICKS_CONFIG_PROFILE"); do
  n=$(databricks fs ls "$dest/$month_dir" --profile "$DATABRICKS_CONFIG_PROFILE" | wc -l | tr -d ' ')
  echo "$month_dir: $n site folders"
done
