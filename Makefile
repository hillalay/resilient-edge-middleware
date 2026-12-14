PYTHON ?= .venv/bin/python
IMAGE ?= g13-wfbench:1.6
ANALYSIS ?= results/g13/trace-analysis.json
TRACE ?= data/workloads/batch_task.tar.gz
export PYTHONPATH := src

.PHONY: setup download-trace analyze-trace generate-workloads validate-workloads workload-image pilot-smoke pilot pilot-fallback workload-pipeline test report

setup:
	python3 -m venv .venv
	$(PYTHON) -m pip install -r requirements-dev.txt

download-trace:
	$(PYTHON) -m edge_middleware.workloads download $(TRACE)

analyze-trace:
	$(PYTHON) -m edge_middleware.workloads analyze $(TRACE) --output $(ANALYSIS)

generate-workloads:
	$(PYTHON) -m edge_middleware.workloads generate --output results/g13/generated/workload.json

validate-workloads:
	$(PYTHON) experiments/g13/validate_examples.py

workload-image:
	docker build -f experiments/g13/Dockerfile -t $(IMAGE) .

pilot-smoke:
	$(PYTHON) experiments/g13/pilot.py smoke --analysis $(ANALYSIS) --image $(IMAGE)

pilot:
	$(PYTHON) experiments/g13/pilot.py matrix --analysis $(ANALYSIS) --image $(IMAGE)

pilot-fallback:
	$(PYTHON) experiments/g13/pilot.py fallback --analysis $(ANALYSIS) --image $(IMAGE)

workload-pipeline: workload-image download-trace
	@test -f $(ANALYSIS) || $(PYTHON) -m edge_middleware.workloads analyze $(TRACE) --output $(ANALYSIS)
	$(PYTHON) experiments/g13/pilot.py pipeline --analysis $(ANALYSIS) --image $(IMAGE)

test:
	$(PYTHON) -m pytest -q

# REPORT_DIR must be new. Plotting needs matplotlib; use the supplied image or
# install experiments/g13/requirements.lock in a separate benchmark environment.
report:
	@test -n "$(REPORT_DIR)" || (echo 'Set REPORT_DIR to a new output directory'; exit 1)
	$(PYTHON) experiments/g13/report.py --analysis $(ANALYSIS) --output $(REPORT_DIR)
