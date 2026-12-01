.PHONY: help env test lint inspect patches dbt-debug
help:            ## list targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "%-12s %s\n", $$1, $$2}'
env:             ## create the conda env
	conda env create -f environment.yml
test:            ## run pytest (local Spark)
	pytest -q
lint:            ## ruff
	ruff check .
inspect:         ## Stage 0: inspect the six SRER assets in Earth Engine
	python ee/inspect_assets.py --json data/processed/asset_inspection.json
patches:         ## Stage 0: export data patch polygons for the six assets and match them
	python ee/patches.py
dbt-debug:       ## Stage 0: check the dbt connection to the SQL warehouse
	./dbt_srer/dbt.sh debug
# Stage targets (export, ingest, features, dbt, deploy, run) are added as stages are built.
