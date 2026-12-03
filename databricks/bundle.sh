#!/usr/bin/env bash
# Run a bundle command with the profile from .env, for example
#   ./databricks/bundle.sh deploy
#   ./databricks/bundle.sh run srer_pipeline
set -euo pipefail
cd "$(dirname "$0")"

set -a
# shellcheck disable=SC1091
source ../.env
set +a
: "${DATABRICKS_CONFIG_PROFILE:?set DATABRICKS_CONFIG_PROFILE in .env}"

databricks bundle "$@" --profile "$DATABRICKS_CONFIG_PROFILE"
