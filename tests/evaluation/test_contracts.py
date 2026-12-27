"""Contract falsification tests using explicitly synthetic manifests."""

import copy
import hashlib
import json
from pathlib import Path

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
from edge_middleware.workloads.plan import fingerprint, task_definitions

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
    traces = load(EXPERIMENTS / "configs/network_traces.json")["traces"]
    trace = next(t for t in traces if t["trace_id"] == run["network_trace_id"])
    with pytest.raises(ValueError, match="network trace fingerprint"):
        validate_manifest(run | {"network_trace_fingerprint": "f" * 64}, network_trace=trace)


@pytest.fixture
def custom_dag():
    workload = load(ROOT / "examples/workloads/dag_alibaba_sample.json")
    workload["tasks"][0]["definition"]["priority"] -= 1
    assert fingerprint(workload) != example()["workload_fingerprint"]
    return workload


def test_custom_dag_validates_for_both_algorithms(custom_dag):
    first = example() | {"workload_fingerprint": fingerprint(custom_dag)}
    second = first | {"experiment_id": "second", "algorithm_id": "greedy"}
    validate_manifest(first, workload=custom_dag)
    validate_manifest(second, workload=custom_dag)
    validate_pair(first, second, workload=custom_dag)


def test_custom_dag_validates_for_metric_record(custom_dag):
    run = example() | {"workload_fingerprint": fingerprint(custom_dag)}
    record = load(EXPERIMENTS / "examples/example_h1_metrics.json")
    validate_metric_record(record, manifest=run, workload=custom_dag)


def test_custom_dag_rejects_template_fingerprint_even_when_both_runs_agree(custom_dag):
    first = example()
    second = first | {"experiment_id": "second", "algorithm_id": "greedy"}
    record = load(EXPERIMENTS / "examples/example_h1_metrics.json")
    with pytest.raises(ValueError, match="workload fingerprint mismatch"):
        validate_manifest(first, workload=custom_dag)
    with pytest.raises(ValueError, match="workload fingerprint mismatch"):
        validate_pair(first, second, workload=custom_dag)
    with pytest.raises(ValueError, match="workload fingerprint mismatch"):
        validate_metric_record(record, manifest=first, workload=custom_dag)


def test_metric_workload_requires_manifest(custom_dag):
    record = load(EXPERIMENTS / "examples/example_h1_metrics.json")
    with pytest.raises(ValueError, match="manifest"):
        validate_metric_record(record, workload=custom_dag)


@pytest.mark.parametrize("invalid_template", [None, []])
def test_h1_workload_template_must_be_an_object(monkeypatch, invalid_template):
    template = ROOT / "examples/workloads/dag_alibaba_sample.json"

    def load_with_invalid_template(path):
        return invalid_template if path == template else load(path)

    monkeypatch.setattr("edge_middleware.evaluation.contracts.load", load_with_invalid_template)
    with pytest.raises(ValueError, match="H1 workload template"):
        validate_manifest(example())


def test_dag_example_cannot_claim_independent_scenario():
    workload = load(ROOT / "examples/workloads/dag_alibaba_sample.json")
    with pytest.raises(ValueError, match="mode"):
        validate_manifest(example() | {"scenario_id": "h1-1"}, workload=workload)


def test_dag_example_cannot_use_the_independent_network_trace():
    with pytest.raises(ValueError, match="network trace mismatch"):
        validate_manifest(example() | {"network_trace_id": "stable-4"})


def test_h3_manifest_requires_the_same_peer():
    full = example("h3")
    resumed = full | {"experiment_id": "resumed", "handshake_mode": "resumption"}
    with pytest.raises(ValueError, match="frozen controls"):
        validate_pair(full, resumed | {"peer_id": "other"})
    del full["peer_id"]
    with pytest.raises(ValueError, match="peer_id"):
        validate_manifest(full)


def test_h3_manifest_cannot_allow_stale_revocation_data():
    run = example("h3")
    run["security_configuration"]["revocation_policy"] = "allow-stale"
    with pytest.raises(ValueError, match="revocation_policy"):
        validate_manifest(run)


def test_fallback_summary_requires_a_resumption_manifest():
    record = load(EXPERIMENTS / "examples/example_h3_metrics.json")
    record["metrics"]["status"] = "fallback_full"
    full = example("h3")
    for manifest in (None, full):
        with pytest.raises(ValueError, match="resumption manifest"):
            validate_metric_record(record, manifest=manifest)
    validate_metric_record(record, manifest=full | {"handshake_mode": "resumption"})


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


@pytest.mark.parametrize(
    "algorithm,field,scope",
    [
        ("heft", "global_state", "collected_global"),
        ("cbba", "neighbor_state", "connected_component"),
        ("proposed", "neighbor_state", "connected_component"),
    ],
)
def test_snapshot_requires_matching_scope_and_positive_cost(algorithm, field, scope):
    obs = observations(algorithm)
    item = next(o for o in obs if o["name"] == field)
    wrong = "connected_component" if scope == "collected_global" else "collected_global"
    for source, cost in (("local", 0), ("local", 10), (wrong, 10), (scope, 0)):
        item.update(scope=source, acquisition_cost_bytes=cost)
        with pytest.raises(ValueError):
            validate_information(algorithm, 10, obs)
    item.update(scope=scope, acquisition_cost_bytes=10)
    validate_information(algorithm, 10, obs)


@pytest.mark.parametrize("field", ["estimated_duration", "estimated_communication_cost"])
def test_estimates_require_training_only_lineage_and_nonfuture_fit(field):
    for change in (
        {"estimation_basis": "heldout_realized_duration"},
        {"fit_cutoff_ms": 11},
        {"fit_cutoff_ms": 7},  # After observation, even if before the decision.
    ):
        obs = observations()
        next(o for o in obs if o["name"] == field).update(change)
        with pytest.raises(ValueError):
            validate_information("greedy", 10, obs)


@pytest.mark.parametrize("field", ["fit_cutoff_ms", "estimation_basis"])
def test_communication_estimate_requires_lineage(field):
    obs = observations()
    estimate = next(o for o in obs if o["name"] == "estimated_communication_cost")
    del estimate[field]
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


def evidence_digest(path: Path) -> str:
    data = path.read_bytes()
    if path.suffix in {".txt", ".json", ".csv", ".svg"}:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def test_only_text_line_endings_are_normalized(tmp_path):
    expected = hashlib.sha256(b"a,b\n1,2\n").hexdigest()
    path = tmp_path / "results.csv"
    path.write_bytes(b"a,b\r\n1,2\r\n")
    assert evidence_digest(path) == expected
    path.write_bytes(b"a,b\r\n1,3\r\n")
    assert evidence_digest(path) != expected
    binary = tmp_path / "sample.bin"
    binary.write_bytes(b"a,b\r\n1,2\r\n")
    assert evidence_digest(binary) != expected


def test_existing_g13_measured_evidence_hashes_unchanged():
    directory = ROOT / "docs/workloads/evidence"
    for name, expected in load(directory / "files.sha256.json").items():
        assert evidence_digest(directory / name) == expected, name


def test_markdown_reader_does_not_depend_on_default_encoding(monkeypatch):
    from edge_middleware.evaluation.__main__ import documentation_links

    original = Path.read_text

    def read_text(path, encoding=None, **kwargs):
        if path.suffix == ".md" and encoding is None:
            raise AssertionError("implicit Markdown encoding")
        return original(path, encoding=encoding, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    assert documentation_links() > 0


@pytest.mark.integration
def test_offline_validation_cli_including_json_schemas_budget_matrix_and_document_links(capsys):
    from edge_middleware.evaluation.__main__ import main

    assert main() == 0
    report = json.loads(capsys.readouterr().out)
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
