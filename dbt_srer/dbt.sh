#!/usr/bin/env bash
# Run dbt locally against the Databricks SQL warehouse without storing a token.
# Reads DATABRICKS_CONFIG_PROFILE, DATABRICKS_WAREHOUSE_ID and SRER_CATALOG from ../.env,
# asks the Databricks CLI for a short-lived OAuth access token (about 1 hour), then runs dbt.
# Usage: ./dbt_srer/dbt.sh debug | build | docs generate ...
set -euo pipefail
cd "$(dirname "$0")"

set -a
# shellcheck disable=SC1091
source ../.env
set +a

: "${DATABRICKS_CONFIG_PROFILE:?set DATABRICKS_CONFIG_PROFILE in .env}"
: "${DATABRICKS_WAREHOUSE_ID:?set DATABRICKS_WAREHOUSE_ID in .env}"

DBT_DATABRICKS_HOST="$(python -c "from databricks.sdk.core import Config; print(Config(profile='${DATABRICKS_CONFIG_PROFILE}').hostname)")"
DBT_DATABRICKS_TOKEN="$(databricks auth token --profile "${DATABRICKS_CONFIG_PROFILE}" -o json \
  | python -c 'import json, sys; print(json.load(sys.stdin)["access_token"])')"
DBT_DATABRICKS_HTTP_PATH="/sql/1.0/warehouses/${DATABRICKS_WAREHOUSE_ID}"
export DBT_DATABRICKS_HOST DBT_DATABRICKS_TOKEN DBT_DATABRICKS_HTTP_PATH

exec dbt "$@" --profiles-dir .
