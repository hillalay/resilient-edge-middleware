"""Contract falsification tests using explicitly synthetic manifests."""

import copy
import hashlib
import json
import os
import subprocess
import sys

import pytest

from edge_middleware.evaluation.contracts import (
    EXPERIMENTS,
    ROOT,
    load,
    matrix_summary,
    validate_information,
    validate_manifest,
    validate_metric_record,
    validate_pair,
)
from edge_middleware.workloads.plan import task_definitions

pytestmark = pytest.mark.unit


def example(h="h1"):
    return load(EXPERIMENTS / f"examples/example_{h}_run.json")


def observations(algorithm="greedy"):
    matrix = load(EXPERIMENTS / "configs/information_assumptions.json")["algorithms"][algorithm]
    return [
        {
            "name": name,
            "observed_ms": 5,
            "received_ms": 6,
            "data_cutoff_ms": 4,
            "expires_ms": 1000,
            "is_future_ground_truth": False,
            "scope": "local",
            "acquisition_cost_bytes": 0,
            "estimation_basis": "training_only",
            "fit_cutoff_ms": 0,
        }
        for name, rule in matrix.items()
        if rule["required"]
    ]


def test_all_examples_validate_with_g13_models_and_actual_workload_fingerprint():
    workload = load(ROOT / "examples/workloads/dag_alibaba_sample.json")
    traces = load(EXPERIMENTS / "configs/network_traces.json")["traces"]
    for hypothesis in ("h1", "h2", "h3"):
        run = example(hypothesis)
        trace = next(t for t in traces if t["trace_id"] == run["network_trace_id"])
        validate_manifest(
            run, workload=workload if hypothesis != "h3" else None, network_trace=trace
        )
        validate_metric_record(load(EXPERIMENTS / f"examples/example_{hypothesis}_metrics.json"))
    definitions = task_definitions(workload)
    assert definitions[0].__class__.__module__ == "edge_middleware.models.task_definition"
    assert (
        definitions[0].resource_requirements.__class__.__module__
        == "edge_middleware.models.resource_requirements"
    )


def test_synthetic_and_planned_cannot_enter_measured_reports():
    for state in ("SYNTHETIC_EXAMPLE", "PLANNED"):
        with pytest.raises(ValueError):
            validate_manifest(example() | {"provenance": state}, measured_only=True)
    record = load(EXPERIMENTS / "examples/example_h1_metrics.json")
    with pytest.raises(ValueError):
        validate_metric_record(record, measured_only=True)
    with pytest.raises(ValueError):
        validate_manifest(
            example()
            | {
                "provenance": "MEASURED",
                "execution_status": "EXECUTED",
                "evidence_sha256": "e" * 64,
            }
        )


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "v999"},
        {"random_seed": True},
        {"algorithm_id": "unknown"},
        {"random_seed": -1},
        {"measurement_window": {"start_ms": 1, "end_ms": 0, "clock_domain": "x"}},
        {"unexpected": 1},
        {"hypothesis": "H9"},
    ],
)
def test_invalid_or_incompatible_experiment_configuration(change):
    with pytest.raises(ValueError):
        validate_manifest(example() | change)


@pytest.mark.parametrize(
    "field",
    [
        "pair_id",
        "workload_fingerprint",
        "network_trace_fingerprint",
        "resource_profile",
        "random_seed",
        "initial_state_fingerprint",
        "input_layout_fingerprint",
        "offered_task_sequence_fingerprint",
        "git_commit",
        "security_configuration",
    ],
)
def test_invalid_pair_cannot_change_any_frozen_control(field):
    a = example()
    b = copy.deepcopy(a) | {"experiment_id": "second", "algorithm_id": "greedy"}
    if field.endswith("fingerprint"):
        b[field] = "f" * 64
    elif field == "resource_profile":
        b[field] = "high"
    elif field == "random_seed":
        b[field] += 1
    elif field == "git_commit":
        b[field] = "f" * 40
    elif field == "security_configuration":
        b[field]["kind"] = "hybrid"
    else:
        b[field] = "mismatched"
    with pytest.raises(ValueError):
        validate_pair(a, b)


def test_valid_h1_h2_and_h3_pairs():
    for h, other in (("h1", "greedy"), ("h2", "adaptive-priority")):
        first = example(h)
        validate_pair(first, first | {"experiment_id": "second", "algorithm_id": other})
    first = example("h3")
    assert "workload_id" not in first
    validate_pair(first, first | {"experiment_id": "second", "handshake_mode": "resumption"})


def test_workload_and_network_identity_checked_against_assets():
    run = example()
    workload = load(ROOT / "examples/workloads/dag_alibaba_sample.json")
    with pytest.raises(ValueError, match="workload fingerprint"):
        validate_manifest(run | {"workload_fingerprint": "f" * 64}, workload=workload)
    trace = load(EXPERIMENTS / "configs/network_traces.json")["traces"][0]
    with pytest.raises(ValueError, match="network trace fingerprint"):
        validate_manifest(run | {"network_trace_fingerprint": "f" * 64}, network_trace=trace)


def test_valid_information_is_past_only_and_required_fields_present():
    validate_information("greedy", 10, observations())
    with pytest.raises(ValueError, match="missing required"):
        validate_information("greedy", 10, observations()[1:])


@pytest.mark.parametrize(
    "field",
    [
        "future_disconnect_time",
        "future_network_state",
        "unmeasured_actual_duration",
        "future_arrivals",
        "partition_hidden_current_global_state",
        "future_result",
    ],
)
def test_future_ground_truth_fields_are_prohibited(field):
    obs = observations()
    obs.append(obs[0] | {"name": field})
    with pytest.raises(ValueError):
        validate_information("greedy", 10, obs)


@pytest.mark.parametrize(
    "change",
    [
        {"observed_ms": 20},
        {"received_ms": 20},
        {"data_cutoff_ms": 20},
        {"expires_ms": 9},
        {"is_future_ground_truth": True},
        {"scope": "partition_hidden_current"},
        {"scope": "connected_component", "acquisition_cost_bytes": 0},
    ],
)
def test_information_time_freshness_truth_and_remote_cost_gates(change):
    obs = observations()
    obs[0].update(change)
    with pytest.raises(ValueError):
        validate_information("greedy", 10, obs)


def test_estimates_require_training_only_lineage_and_nonfuture_fit():
    for change in ({"estimation_basis": "heldout_realized_duration"}, {"fit_cutoff_ms": 11}):
        obs = observations()
        next(o for o in obs if o["name"] == "estimated_duration").update(change)
        with pytest.raises(ValueError):
            validate_information("greedy", 10, obs)


def test_minimum_and_extended_run_counts():
    for scope, expected in (("minimum", 660), ("extended", 1800)):
        summaries = [
            matrix_summary(load(p)) for p in (EXPERIMENTS / "configs").glob(f"h[123]_{scope}.json")
        ]
        assert sum(s["measured_runs_planned"] for s in summaries) == expected
    m = load(EXPERIMENTS / "configs/h1_minimum.json")
    m["replication_seeds"][1] = m["replication_seeds"][0]
    with pytest.raises(ValueError):
        matrix_summary(m)


def test_existing_g13_measured_evidence_hashes_unchanged():
    directory = ROOT / "docs/workloads/evidence"
    for name, expected in load(directory / "files.sha256.json").items():
        assert hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected, name


@pytest.mark.integration
def test_offline_validation_cli_including_json_schemas_budget_matrix_and_document_links():
    result = subprocess.run(
        [sys.executable, "-m", "edge_middleware.evaluation"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
    )
    report = json.loads(result.stdout)
    assert report["status"] == "PASS"
    assert report["budget"]["planned_total_try"] == "11700.00"
    assert report["budget"]["current_market_price_verification"] == "PENDING"


def test_old_remote_snapshot_is_not_fresh_just_because_it_arrived_now():
    obs = observations()
    obs[0].update(
        name="available_resources",
        observed_ms=0,
        data_cutoff_ms=0,
        received_ms=2000,
        expires_ms=5000,
    )
    obs = [o for i, o in enumerate(obs) if i == 0 or o["name"] != "available_resources"]
    with pytest.raises(ValueError, match="TTL"):
        validate_information("greedy", 2000, obs)


def test_relabelled_synthetic_metric_cannot_become_measured_without_manifest():
    record = load(EXPERIMENTS / "examples/example_h1_metrics.json")
    with pytest.raises(ValueError, match="executed evidence manifest"):
        validate_metric_record(record | {"provenance": "MEASURED"}, measured_only=True)
