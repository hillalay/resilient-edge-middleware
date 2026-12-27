# resilient-edge-middleware
A secure and resilient distributed edge middleware for connectivity-aware task allocation, data synchronization, and post-quantum secure communication.

G-1.2 data contracts are documented in the [v1 JSON Schema contract](docs/architecture/json_schema_contract.md) and [data dictionary](docs/architecture/data_dictionary.md).

G-1.3 workload preparation, real WfBench pilots, and Alibaba v2018 trace
analysis are documented in [workload reproducibility](docs/workloads/reproducibility.md).
Use `make setup`, `make workload-pipeline`, and `make test`. The benchmark
runs in resource-limited Linux Docker containers. Shared task integration is
described in the [handover guide](docs/workloads/integration_guide.md).

G-1.4 algorithm comparison, H1/H2/H3 measurement contracts, experimental
planning and IP1 design validation are documented in the
[IP1 review package](docs/ip1/README.md). Validate its local assets with
`PYTHONPATH=src .venv/bin/python -m edge_middleware.evaluation`.
