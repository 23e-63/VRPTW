PYTHON ?= python3
LATEXMK ?= latexmk
TEX_PATH := /Library/TeX/texbin:$(PATH)

.PHONY: install prepare-data verify-data verify-sealed study-run study-audit tune run-exact verify-exact exact-performance exact-figures verify-n10 run-main run-ablations validate analyze extract-insertion-vs-ls test lint typecheck check report report-module report-clean

define REQUIRE_BATCH_DIR
	@test -n "$(BATCH_DIR)" || { \
		echo "Error: BATCH_DIR is required, e.g. make $@ BATCH_DIR=results/<batch_id>" >&2; \
		exit 1; \
	}
endef

install:
	$(PYTHON) -m pip install -e ".[analysis,dev,freeze]"

prepare-data:
	vrptw-prepare-data --dataset data/dataset.yaml --split tune
	vrptw-prepare-data --dataset data/dataset.yaml --split standard
	@if test -f data/seeds/test.json; then \
		vrptw-prepare-data --dataset data/dataset.yaml --split test; \
	else echo "80 test inputs remain sealed."; fi

verify-data:
	$(PYTHON) -m vrptw.datasets verify

verify-sealed:
	$(PYTHON) -m vrptw.datasets verify-sealed

STUDY_ENV := OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONHASHSEED=0
STUDY_ROOT ?= results/r1g3-exact
PUBLISHED ?= results/published/exact

study-run:
	$(STUDY_ENV) $(PYTHON) -m vrptw.experiment.study run "$(SPLIT)" --root "$(STUDY_ROOT)" \
		--cpu "$(CPU)" --ram-gib "$(RAM_GIB)" --physical-cores "$(CORES)"

study-audit:
	$(STUDY_ENV) $(PYTHON) -m vrptw.experiment.study audit --root "$(PUBLISHED)"

.PHONY: study-tables study-review study-figures report-study

study-tables:
	$(STUDY_ENV) $(PYTHON) -m vrptw.analysis.study_summary --root "$(PUBLISHED)"
	$(STUDY_ENV) $(PYTHON) -m vrptw.analysis.reverse_proof --root "$(PUBLISHED)"

study-review:
	$(STUDY_ENV) $(PYTHON) -m vrptw.analysis.study_summary --root "$(PUBLISHED)" --check
	$(STUDY_ENV) $(PYTHON) -m vrptw.analysis.reverse_proof --root "$(PUBLISHED)" --check

study-figures:
	$(STUDY_ENV) $(PYTHON) -m vrptw.analysis.study_figures --root "$(PUBLISHED)"

report-study:
	@mkdir -p report/build/study output/pdf
	cd report/src && PATH="$(TEX_PATH)" $(LATEXMK) -lualatex -interaction=nonstopmode -halt-on-error -outdir=../build/study study.tex
	cp report/build/study/study.pdf output/pdf/R1G3-exact.pdf

run-exact: prepare-data
	vrptw-run-batch --config configs/main_benchmark.yaml --exact-only

verify-exact: prepare-data
	vrptw-verify-exact --config configs/main_benchmark.yaml

exact-performance: prepare-data
	OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 \
		PYTHONHASHSEED=0 vrptw-verify-exact --performance

exact-figures:
	$(REQUIRE_BATCH_DIR)
	vrptw-plot-exact --batch-dir "$(BATCH_DIR)" --publish

verify-n10: prepare-data
	vrptw-verify-exact-n10 --dataset data/dataset.yaml

tune:
	@case "$(ALGORITHM)" in \
		heuristic|aco|lns) ;; \
		*) echo "Usage: make tune ALGORITHM=heuristic|aco|lns" >&2; exit 1 ;; \
	esac
	vrptw-run-batch --config "configs/tuning/$(ALGORITHM).yaml"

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

report:
	@mkdir -p report/build
	cd report/src && PATH="$(TEX_PATH)" $(LATEXMK) -xelatex -interaction=nonstopmode -halt-on-error -outdir=../build main.tex

report-module:
	@case "$(MODULE)" in \
		abstract_intro) FILE="00_abstract_intro.tex" ;; \
		problem_model)  FILE="01_problem_model.tex" ;; \
		exact)          FILE="02_exact.tex" ;; \
		heuristic)      FILE="03_heuristic.tex" ;; \
		aco)            FILE="04_aco.tex" ;; \
		lns)            FILE="05_lns.tex" ;; \
		benchmark)      FILE="06_benchmark.tex" ;; \
		conclusion)     FILE="07_conclusion.tex" ;; \
		*) echo "Error: MODULE must be one of: exact, heuristic, aco, lns, abstract_intro, problem_model, benchmark, conclusion" >&2; exit 1 ;; \
	esac; \
	mkdir -p "report/build/$(MODULE)"; \
	cd report/src/sections && PATH="$(TEX_PATH)" $(LATEXMK) -xelatex -interaction=nonstopmode -halt-on-error -outdir="../../build/$(MODULE)" "$$FILE"

report-clean:
	rm -rf report/build
