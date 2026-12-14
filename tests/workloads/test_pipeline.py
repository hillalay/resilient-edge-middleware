import copy
import csv
import io
import json
import sqlite3
import tarfile

import pytest

from edge_middleware.models.task_definition import TaskDefinition
from edge_middleware.models.task_dependencies import TaskDependencyError
from edge_middleware.workloads.plan import (
    calibrated_work,
    canonical,
    fallback,
    fingerprint,
    fit_calibration,
    generate,
    ready_tasks,
    select_plan,
    synthetic_nodes,
    task_definitions,
    validate,
)
from edge_middleware.workloads.trace import (
    TraceError,
    analyze,
    checksum,
    csv_rows,
    distribution,
    graph_statistics,
    parse_row,
    verify,
)


def row(name="M1", job="j1", **fields):
    values = dict(
        name=name,
        instances="1",
        job=job,
        kind="1",
        status="Terminated",
        start="10",
        end="30",
        cpu="100",
        memory="0.2",
    )
    values.update(fields)
    return list(values.values())


def plan(shape="fork_join", count=5, seed=42):
    return generate(synthetic_nodes(count, shape, seed), source={"kind": "synthetic"}, seed=seed)


@pytest.mark.parametrize("abort_sampling", [False, True])
def test_analysis_closes_database_on_success_and_sampling_failure(
    tmp_path, monkeypatch, abort_sampling
):
    source = tmp_path / "tasks.csv"
    with source.open("w", newline="") as stream:
        csv.writer(stream).writerows([row("M1"), row("R2_1")])
    connections = []
    original_connect = sqlite3.connect

    def capture_connection(database: str) -> sqlite3.Connection:
        connection = original_connect(database)
        connections.append(connection)
        return connection

    monkeypatch.setattr(sqlite3, "connect", capture_connection)
    if abort_sampling:
        with pytest.raises(TraceError, match="sample_size_limit"):
            analyze(source, sample_modulus=1, max_selected_rows=1)
    else:
        assert analyze(source, sample_modulus=1)["counts"]["valid_tasks"] == 2
    assert len(connections) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        connections[0].execute("SELECT 1")


def test_parse_units_and_instance_window():
    task = parse_row(row(instances="12", cpu="150", memory="0.25"))
    assert task["original_duration_seconds"] == 20
    assert task["instance_num"] == 12
    assert task["plan_cpu"] == 150
    assert task["plan_mem_normalized"] == 0.25


@pytest.mark.parametrize(
    "fields,reason",
    [
        ({"start": ""}, "missing_timestamp"),
        ({"end": ""}, "missing_timestamp"),
        ({"start": "0"}, "trace_boundary_timestamp"),
        ({"end": "0"}, "trace_boundary_timestamp"),
        ({"end": "9"}, "negative_duration"),
        ({"end": "10"}, "zero_duration"),
        ({"status": "Failed"}, "invalid_status"),
        ({"name": ""}, "missing_id"),
        ({"job": ""}, "missing_id"),
        ({"cpu": "nan"}, "invalid_cpu_or_instances"),
        ({"cpu": "inf"}, "invalid_cpu_or_instances"),
        ({"memory": "101"}, "invalid_normalized_memory"),
        ({"memory": "-1"}, "invalid_normalized_memory"),
        ({"memory": "NaN"}, "invalid_normalized_memory"),
        ({"instances": "0"}, "invalid_cpu_or_instances"),
        ({"start": "a"}, "invalid_number"),
        ({"name": "garbage"}, "invalid_task_name"),
        ({"name": "M1_1"}, "self_dependency"),
        ({"name": "R2_1_1"}, "duplicate_dependency"),
    ],
)
def test_invalid_rows(fields, reason):
    with pytest.raises(TraceError, match=reason):
        parse_row(row(**fields))


def test_malformed_and_nondag():
    with pytest.raises(TraceError, match="malformed_row"):
        parse_row(["too", "short"])
    assert parse_row(row(name="task_YWJjZA=="))["dependencies"] == []


def test_real_naming_rules_and_job_isolation():
    nodes = [parse_row(row(name)) for name in ("M1", "M2", "R3_1_2", "R4_3", "J5_3_4")]
    graph = graph_statistics(nodes)
    assert graph["edges"] == 5
    assert graph["depth"] == 4
    assert graph["level_width"] == 2
    assert graph["critical_path_seconds"] == 80
    assert graph["roots"] == ["j1/1", "j1/2"]
    assert graph["leaves"] == ["j1/5"]
    assert parse_row(row("M1", "j2"))["task_id"] != nodes[0]["task_id"]
    assert graph["order"].index("j1/3") < graph["order"].index("j1/5")


@pytest.mark.parametrize(
    "names,reason",
    [
        (["M1", "R1"], "duplicate_task_id"),
        (["M1_2"], "missing_dependency"),
        (["M1_2", "R2_1"], "cycle"),
    ],
)
def test_invalid_dags(names, reason):
    with pytest.raises(TraceError, match=reason):
        graph_statistics([parse_row(row(name)) for name in names])


def test_checksum_and_archive_safety(tmp_path):
    path = tmp_path / "batch_task.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo("../batch_task.csv")
        member.size = 1
        archive.addfile(member, io.BytesIO(b"x"))
    with pytest.raises(TraceError, match="unsafe_archive"):
        with csv_rows(path) as rows:
            list(rows)
    with pytest.raises(TraceError, match="checksum_mismatch"):
        verify(path, "0" * 64)
    verify(path, checksum(path))


def test_valid_tar_stream(tmp_path):
    path = tmp_path / "batch_task.tar.gz"
    payload = (",".join(row()) + "\n").encode()
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo("batch_task.csv")
        member.size = len(payload)
        archive.addfile(member, io.BytesIO(payload))
    result = analyze(path, sample_modulus=1, expected_sha256=checksum(path))
    assert result["counts"]["valid_tasks"] == 1


def test_grouping_interleaved_jobs_whole_job_rejection_and_replay(tmp_path):
    path = tmp_path / "fixture.csv"
    rows = [row("R2_1"), row("M1", "j2"), row("M1"), row("R2_1", "j2", status="Failed")]
    with path.open("w") as stream:
        csv.writer(stream).writerows(rows)
    result = analyze(path, sample_modulus=1)
    assert result["counts"]["valid_tasks"] == 2
    assert result["counts"]["excluded_rows"] == 2
    assert result["row_exclusion_reasons"] == {"invalid_status": 1}
    assert result["counts"]["valid_rows_in_rejected_jobs"] == 1
    workload = generate(result["jobs"][0]["tasks"], source=result["source"])
    validate(workload)
    restored = json.loads(canonical(workload))
    assert task_definitions(restored) == task_definitions(workload)
    assert fingerprint(restored) == fingerprint(workload)
    with path.open("w") as stream:
        csv.writer(stream).writerows(reversed(rows))
    reversed_result = analyze(path, sample_modulus=1)
    assert reversed_result["jobs"] == result["jobs"]


def test_job_hash_sampling_reproducible_and_not_first_rows(tmp_path):
    path = tmp_path / "fixture.csv"
    rows = [row(job=f"j{i}") for i in range(100)]
    with path.open("w") as stream:
        csv.writer(stream).writerows(rows)
    first = analyze(path, sample_modulus=4, seed=42)
    assert first == analyze(path, sample_modulus=4, seed=42)
    second = analyze(path, sample_modulus=4, seed=43)
    assert first["jobs"] != second["jobs"]
    assert 5 < len(first["jobs"]) < 50
    assert any(int(j["job_id"][1:]) > 80 for j in first["jobs"])


def test_selected_sample_memory_bound_fails_explicitly(tmp_path):
    path = tmp_path / "fixture.csv"
    with path.open("w") as stream:
        csv.writer(stream).writerows([row(job=f"j{i}") for i in range(5)])
    with pytest.raises(TraceError, match="sample_size_limit"):
        analyze(path, sample_modulus=1, max_selected_rows=3)


@pytest.mark.parametrize(
    "shape", ["independent", "chain", "fork", "join", "fork_join", "multilevel"]
)
def test_shapes_shared_model_readiness_and_determinism(shape):
    workload = plan(shape)
    definitions = validate(workload)
    assert all(type(task) is TaskDefinition for task in definitions)
    assert all(task.created_at.tzinfo is not None for task in definitions)
    assert fingerprint(workload) == fingerprint(plan(shape))
    assert fingerprint(workload) != fingerprint(plan(shape, seed=43))
    completed = set()
    while ready := ready_tasks(workload, completed):
        completed.add(ready[0])
    assert len(completed) == 5
    with pytest.raises(ValueError, match="unknown completed"):
        ready_tasks(workload, {"unknown"})


def test_independent_dag_pair_compute_and_priorities_equal():
    nodes = synthetic_nodes()
    dag = generate(nodes, source={"kind": "synthetic"})
    independent = generate(nodes, source={"kind": "synthetic"}, mode="independent")
    for left, right in zip(dag["tasks"], independent["tasks"], strict=True):
        assert left["benchmark"] == right["benchmark"]
        definition = copy.deepcopy(left["definition"])
        definition["dependency_task_ids"] = []
        assert definition == right["definition"]


def test_fallback_preserves_graph_separately_reduces_memory_and_work():
    normal = plan()
    reduced = fallback(normal)
    assert fingerprint(normal) != fingerprint(reduced)
    for left, right in zip(normal["tasks"], reduced["tasks"], strict=True):
        assert left["definition"]["task_id"] == right["definition"]["task_id"]
        assert (
            left["definition"]["dependency_task_ids"] == right["definition"]["dependency_task_ids"]
        )
        assert (
            right["benchmark"]["configured_memory_mib"] < left["benchmark"]["configured_memory_mib"]
        )
        assert right["benchmark"]["configured_cpu_work"] < left["benchmark"]["configured_cpu_work"]
    assert not normal["config"]["fallback"]
    selected, triggers = select_plan(normal, {"oom": True})
    assert selected == reduced and triggers == ["oom"]
    assert select_plan(normal, {}) == (normal, [])


def test_calibration_fit_and_unattainable_target():
    samples = [
        {
            "configured_cpu_work": work,
            "measured_duration_seconds": 0.5 + work * 0.01,
            "success": True,
        }
        for work in (10, 50, 100)
    ]
    model = fit_calibration(samples)
    assert model["seconds_per_work"] == pytest.approx(0.01)
    assert calibrated_work(1, model) == 50
    assert calibrated_work(0.1, model) == 1
    assert model["rmse_seconds"] < 1e-10
    samples[0]["success"] = False
    with pytest.raises(ValueError):
        fit_calibration(samples)


@pytest.mark.parametrize(
    "mutation",
    ["cpu", "ram", "memory", "cycle", "duplicate", "unknown_field", "nan", "negative_work"],
)
def test_validation_rejects_incompatible_replay(mutation):
    workload = plan()
    first = workload["tasks"][0]
    if mutation == "cpu":
        first["definition"]["resource_requirements"]["min_cpu_millicores"] = 99999
    elif mutation == "ram":
        first["definition"]["resource_requirements"]["min_ram_bytes"] = 99999999999
    elif mutation == "memory":
        first["benchmark"]["configured_memory_mib"] = 9999
    elif mutation == "cycle":
        first["definition"]["dependency_task_ids"] = [
            workload["tasks"][-1]["definition"]["task_id"]
        ]
    elif mutation == "duplicate":
        workload["tasks"].append(copy.deepcopy(first))
    elif mutation == "unknown_field":
        workload["runtime_state"] = "running"
    elif mutation == "nan":
        first["benchmark"]["target_duration_seconds"] = float("nan")
    else:
        first["benchmark"]["configured_cpu_work"] = -1
    with pytest.raises((ValueError, TaskDependencyError)):
        validate(workload)


def test_percentiles_small_sample_defined():
    assert distribution([1, 2, 3])["p95"] == pytest.approx(2.9)
    assert distribution([]) == {"count": 0}
