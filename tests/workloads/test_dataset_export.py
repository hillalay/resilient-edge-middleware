import json
from pathlib import Path

import pytest
from experiments.g13.export_dataset import export_dataset
from jsonschema import Draft202012Validator

from edge_middleware.workloads.trace import analyze, checksum

ROOT = Path(__file__).resolve().parents[2]


def test_versioned_candidate_export_replay_and_no_quality_gate_claim(tmp_path):
    source = tmp_path / "fixture.csv"
    source.write_text("M1,1,j1,1,Terminated,10,20,100,0.2\nR2_1,2,j1,1,Terminated,20,35,200,0.4\n")
    analysis = analyze(source, sample_modulus=1)
    first = export_dataset(analysis, tmp_path / "first")
    second = export_dataset(analysis, tmp_path / "second")
    assert first == second
    assert first["dataset_version"] == "g13.trace.v1"
    assert first["quality_gate_approved"] is False
    assert first["release_status"] == "candidate-awaiting-G1.5"
    assert first["task_count"] == 2 and first["job_count"] == 1
    schema = json.loads((ROOT / "schemas/workloads/trace-task.g13.schema.json").read_text())
    records = [
        json.loads(line) for line in (tmp_path / "first/tasks.jsonl").read_text().splitlines()
    ]
    for record in records:
        Draft202012Validator(schema).validate(record)
        assert record["end_time"] - record["start_time"] == record["original_duration_seconds"]
    for name, metadata in first["files"].items():
        assert checksum(tmp_path / "first" / name) == metadata["sha256"]
    with pytest.raises(FileExistsError):
        export_dataset(analysis, tmp_path / "first")
