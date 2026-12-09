PYTHON ?= python3

.PHONY: install prepare-data verify-n10 run-main run-ablations validate analyze extract-insertion-vs-ls test lint typecheck check

define REQUIRE_BATCH_DIR
	@test -n "$(BATCH_DIR)" || { \
		echo "Error: BATCH_DIR is required, e.g. make $@ BATCH_DIR=results/<batch_id>" >&2; \
		exit 1; \
	}
endef

install:
	$(PYTHON) -m pip install -e ".[analysis,dev]"

prepare-data:
	vrptw-prepare-data --dataset data/dataset.yaml

verify-n10:
	vrptw-verify-exact-n10 --dataset data/dataset.yaml

run-main:
	vrptw-run-batch --config configs/main_benchmark.yaml

run-ablations:
	vrptw-run-batch --config configs/ablations/aco_pheromone.yaml
	vrptw-run-batch --config configs/ablations/lns_destroy.yaml

validate:
	$(REQUIRE_BATCH_DIR)
	vrptw-validate --batch-dir "$(BATCH_DIR)"

analyze:
	$(REQUIRE_BATCH_DIR)
	vrptw-summarize --batch-dir "$(BATCH_DIR)"
	vrptw-plot-convergence --batch-dir "$(BATCH_DIR)"

extract-insertion-vs-ls:
	$(REQUIRE_BATCH_DIR)
	vrptw-extract-insertion-vs-ls --batch-dir "$(BATCH_DIR)"

test:
	pytest

lint:
	ruff check src tests

typecheck:
	mypy src

check: lint typecheck test
