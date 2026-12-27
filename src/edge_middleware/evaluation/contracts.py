"""Small offline contract checks; planned eligibility is not execution support."""

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from edge_middleware.evaluation.metrics import finite_number, timestamp
from edge_middleware.workloads.plan import fingerprint, task_definitions, validate

ROOT = Path(__file__).resolve().parents[3]
EXPERIMENTS = ROOT / "experiments/g1.4"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_schema(value: dict[str, Any], name: str) -> None:
    schema = load(EXPERIMENTS / "schemas" / name)
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(value), key=lambda e: str(e.path))
    if errors:
        raise ValueError(f"{name}: {errors[0].json_path}: {errors[0].message}")


def validate_manifest(
    manifest: dict[str, Any],
    *,
    workload: dict[str, Any] | None = None,
    network_trace: dict[str, Any] | None = None,
    measured_only: bool = False,
) -> None:
    validate_schema(manifest, "experiment.schema.json")
    if measured_only and manifest["provenance"] != "MEASURED":
        raise ValueError("planned/synthetic records cannot enter measured reports")
    window = manifest["measurement_window"]
    if window["end_ms"] <= window["start_ms"]:
        raise ValueError("invalid measurement window")
    if manifest["hypothesis"] == "H1" and manifest["provenance"] == "SYNTHETIC_EXAMPLE":
        scenarios = load(EXPERIMENTS / "configs/h1_minimum.json")["scenarios"]
        scenario = next((s for s in scenarios if s["scenario_id"] == manifest["scenario_id"]), None)
        if scenario is None:
            raise ValueError("unknown H1 example scenario")
        if workload is None:
            workload = load(ROOT / scenario["workload_template_path"])
            if not isinstance(workload, dict):
                raise ValueError("H1 workload template must be a JSON object")
        if workload["config"]["mode"] != scenario["mode"]:
            raise ValueError("H1 example workload mode mismatch")
        if manifest["network_trace_id"] != scenario["trace_id"]:
            raise ValueError("H1 example network trace mismatch")
    if workload is not None:
        validate(workload)
        task_definitions(workload)  # Existing TaskDefinition/ResourceRequirements, no copies.
        if manifest.get("workload_fingerprint") != fingerprint(workload):
            raise ValueError("workload fingerprint mismatch")
        if manifest.get("workload_id") != workload["workload_id"]:
            raise ValueError("workload ID mismatch")
    if network_trace is not None:
        if manifest["network_trace_fingerprint"] != fingerprint(network_trace):
            raise ValueError("network trace fingerprint mismatch")
        if manifest["network_trace_id"] != network_trace["trace_id"]:
            raise ValueError("network trace ID mismatch")
    security = manifest["security_configuration"]
    if security["early_data"] or not security["certificate_validation"]:
        raise ValueError("shared safety controls cannot be disabled")
    if manifest["provenance"] == "MEASURED":
        if manifest["execution_status"] != "EXECUTED" or not manifest.get("evidence_sha256"):
            raise ValueError("measured run requires execution and evidence hash")
        if not manifest["environment"]:
            raise ValueError("measured run requires environment provenance")
    algorithms = load(EXPERIMENTS / "configs/algorithms.json")["algorithms"]
    by_id = {item["algorithm_id"]: item for item in algorithms}
    algorithm = by_id.get(manifest["algorithm_id"])
    if algorithm is None or manifest["hypothesis"] not in algorithm["hypotheses"]:
        raise ValueError("unknown or hypothesis-incompatible algorithm")
    if manifest["provenance"] == "MEASURED" and algorithm["implementation_status"] != "IMPLEMENTED":
        raise ValueError("an unimplemented planned algorithm cannot supply measured results")


def validate_pair(
    first: dict[str, Any],
    second: dict[str, Any],
    *,
    workload: dict[str, Any] | None = None,
) -> None:
    validate_manifest(first, workload=workload)
    validate_manifest(second, workload=workload)
    if first["experiment_id"] == second["experiment_id"]:
        raise ValueError("pair requires distinct run IDs")
    variable = "handshake_mode" if first["hypothesis"] == "H3" else "algorithm_id"
    if first.get(variable) == second.get(variable):
        raise ValueError("paired treatments must differ")
    exclude = {"experiment_id", variable, "evidence_sha256"}
    left = {k: v for k, v in first.items() if k not in exclude}
    right = {k: v for k, v in second.items() if k not in exclude}
    if left != right:
        raise ValueError("paired runs differ in frozen controls or provenance")
    if variable == "handshake_mode" and {first[variable], second[variable]} != {
        "full",
        "resumption",
    }:
        raise ValueError("H3 requires full versus resumption")


def validate_metric_record(
    record: dict[str, Any],
    *,
    measured_only: bool = False,
    manifest: dict[str, Any] | None = None,
    workload: dict[str, Any] | None = None,
) -> None:
    validate_schema(record, "metrics.schema.json")
    if measured_only and record["provenance"] != "MEASURED":
        raise ValueError("synthetic metrics cannot enter measured reports")
    measured = record["provenance"] == "MEASURED"
    if measured and manifest is None:
        raise ValueError("measured metrics require an executed evidence manifest")
    if workload is not None and manifest is None:
        raise ValueError("workload validation requires a metric's experiment manifest")
    if manifest is not None:
        validate_manifest(manifest, workload=workload, measured_only=measured)
        if any(
            record[key] != manifest[key] for key in ("experiment_id", "hypothesis", "provenance")
        ):
            raise ValueError("metric/manifest identity mismatch")
    from edge_middleware.evaluation.metrics import ratio

    values = record["metrics"]
    if record["hypothesis"] == "H1":
        expected = ratio(values["completed_count"], values["offered_count"])
        if values["completion_ratio"] != expected:
            raise ValueError("completion ratio/count mismatch")
    elif record["hypothesis"] == "H2":
        expected = ratio(values["newly_ready_task_count"], values["initial_missing_task_count"])
        if values["input_readiness_ratio"] != expected:
            raise ValueError("input readiness ratio/count mismatch")
    elif (values["latency_ms"] is None) != (values["status"] in {"failed", "timeout"}):
        raise ValueError("failed/successful reconnection latency mismatch")
    elif values["status"] == "fallback_full" and (
        manifest is None or manifest["handshake_mode"] != "resumption"
    ):
        raise ValueError("fallback requires a resumption manifest")


def validate_information(
    algorithm_id: str, decision_ms: int, observations: list[dict[str, Any]]
) -> None:
    now = timestamp(decision_ms)
    matrix = load(EXPERIMENTS / "configs/information_assumptions.json")
    contract = matrix["algorithms"].get(algorithm_id)
    if contract is None:
        raise ValueError("algorithm has no decision-time information contract")
    names: set[str] = set()
    for observation in observations:
        name = observation["name"]
        if name in names or name not in contract:
            raise ValueError("duplicate or unrecognized information field")
        names.add(name)
        rule = contract[name]
        if rule["access"] in {"UNAVAILABLE", "PROHIBITED"}:
            raise ValueError("prohibited/unavailable decision information")
        observed = timestamp(observation["observed_ms"])
        received = timestamp(observation["received_ms"])
        cutoff = timestamp(observation["data_cutoff_ms"])
        expires = timestamp(observation["expires_ms"])
        if not cutoff <= observed <= received <= now <= expires:
            raise ValueError("future information or stale observation")
        if rule["ttl_ms"] is not None and now - observed > rule["ttl_ms"]:
            raise ValueError("observation exceeds normalized observation TTL")
        if observation.get("is_future_ground_truth") is not False:
            raise ValueError("future ground truth must be explicitly excluded")
        if name in {"estimated_duration", "connection_risk", "estimated_communication_cost"}:
            if observation.get("estimation_basis") not in {"training_only", "observed_history"}:
                raise ValueError("estimate requires training-only or past-observation lineage")
            if timestamp(observation.get("fit_cutoff_ms")) > observed:
                raise ValueError("estimator fit includes future data")
        cost = observation.get("acquisition_cost_bytes")
        if type(cost) is not int or cost < 0:
            raise ValueError("invalid information acquisition cost")
        scope = observation.get("scope")
        if scope not in ("local", "connected_component", "collected_global"):
            raise ValueError("current state behind a partition is unavailable")
        required_scope = matrix["snapshot_scopes"].get(name)
        if required_scope is not None and scope != required_scope:
            raise ValueError(f"{name} requires {required_scope} acquisition")
        if scope != "local" and cost == 0:
            raise ValueError("remote information cannot be free")
    if any(rule["required"] and name not in names for name, rule in contract.items()):
        raise ValueError("missing required decision information")


def matrix_summary(matrix: dict[str, Any]) -> dict[str, int | float]:
    if matrix.get("schema_version") != "g1.4.matrix.v1" or matrix.get("provenance") != "PLANNED":
        raise ValueError("invalid planned matrix version/provenance")
    scenarios = matrix["scenarios"]
    if not scenarios or len({s["scenario_id"] for s in scenarios}) != len(scenarios):
        raise ValueError("empty or duplicate scenarios")
    registry = {
        a["algorithm_id"]: a for a in load(EXPERIMENTS / "configs/algorithms.json")["algorithms"]
    }
    treatments = matrix["treatments"]
    if not treatments or len({fingerprint(t) for t in treatments}) != len(treatments):
        raise ValueError("empty or duplicate treatments")
    for treatment in treatments:
        entry = registry.get(treatment["algorithm_id"])
        if entry is None or matrix["hypothesis"] not in entry["hypotheses"]:
            raise ValueError("invalid matrix treatment")
        if matrix["hypothesis"] == "H3" and treatment.get("handshake_mode") not in {
            "full",
            "resumption",
        }:
            raise ValueError("invalid H3 treatment")
    repeats = matrix["independent_replications"]
    if type(repeats) is not int or repeats < 1:
        raise ValueError("positive independent replication count required")
    seeds = matrix["replication_seeds"]
    if (
        len(seeds) != repeats
        or len(set(seeds)) != repeats
        or any(type(s) is not int or s < 0 for s in seeds)
    ):
        raise ValueError("replication seeds must be distinct nonnegative integers")
    if any(s["nodes"] not in (4, 6, 8) for s in scenarios):
        raise ValueError("unsupported planned node count")
    seconds = finite_number(matrix["estimated_seconds_per_run_with_reset"])
    mib = finite_number(matrix["estimated_mib_per_run"])
    if seconds <= 0 or mib <= 0:
        raise ValueError("positive estimated resource budgets required")
    pairs = len(scenarios) * len(treatments)
    runs = pairs * repeats
    return {
        "scenarios": len(scenarios),
        "treatments": len(treatments),
        "measured_runs_planned": runs,
        "warmup_runs_planned": pairs,
        "total_runs_including_warmup": runs + pairs,
        "estimated_seconds_excluding_warmup": runs * seconds,
        "estimated_seconds_including_warmup": (runs + pairs) * seconds,
        "estimated_mib_including_warmup": (runs + pairs) * mib,
    }
