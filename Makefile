.PHONY: help env test lint inspect patches dbt-debug cells-sample cells-export cells-status cells-download cells-upload figure-p01 cells-check deploy run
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
cells-sample:    ## Stage 1: per-cell stats for a 20 m box in P01 (getInfo, no bucket needed)
	python ee/cells.py sample --site P01 --size 20
cells-export:    ## Stage 1: start the 86 table-asset exports in Earth Engine
	python ee/cells.py export
cells-status:    ## Stage 1: state of this repo's export tasks
	python ee/cells.py status
cells-download:  ## Stage 1: download exported tables as CSV to data/raw/cells/
	python ee/cells.py download
cells-check:     ## Stage 1: check the downloaded CSVs (duplicates, class sums, ids, months)
	python -m srer_lakehouse.raw_checks data/raw/cells
figure-p01:      ## Stage 1: README figure of bare ground in P01 (needs the P01 download)
	python -m srer_lakehouse.figures p01
cells-upload:    ## Stage 1: copy data/raw/cells/ to the Volume srer.bronze.raw
	./databricks/upload_cells.sh
deploy:          ## Stage 2: deploy the Asset Bundle (job srer_pipeline) to the workspace
	./databricks/bundle.sh deploy
run:             ## Stage 2: run the job (ingest, clean, features: Volume CSVs to bronze and silver)
	./databricks/bundle.sh run srer_pipeline
# Stage targets (export, ingest, features, dbt, deploy, run) are added as stages are built.
