import pytest

from edge_middleware.workloads.plan import MIB
from edge_middleware.workloads.runner import run_task, worker_evidence

METRICS = "stress-ng: metrc: [18] monte-carlo 9 0.10 0.07 0.01 91.12 115.35\n"


def events(cpu_code=0, memory_code=None):
    values = [{"kind": "cpu", "returncode": cpu_code}, {"kind": "memory"}]
    if memory_code is not None:
        values[1]["returncode"] = memory_code
    return values


def test_actual_worker_evidence_and_benign_zero_failure_summary():
    result = worker_evidence(events(), METRICS + "stress-ng: info: [18] failed: 0", 96 * MIB, 96)
    assert result["cpu_worker_verified"] and result["memory_worker_verified"]
    assert not result["worker_errors"]
    assert result["cpu_bogo_ops"] == 9


def test_parent_success_does_not_override_child_failure_or_missing_work():
    assert not worker_evidence(events(cpu_code=7), METRICS, 96 * MIB, 96)["cpu_worker_verified"]
    assert not worker_evidence(events(), "benchmark completed", 96 * MIB, 96)["cpu_worker_verified"]


def test_memory_requires_allocation_and_expected_lifetime():
    assert not worker_evidence(events(), METRICS, 8 * MIB, 96)["memory_worker_verified"]
    assert not worker_evidence(events(memory_code=0), METRICS, 96 * MIB, 96)[
        "memory_worker_verified"
    ]
    assert worker_evidence(events(), METRICS + "stress-ng: fail: [1] worker failed", 96 * MIB, 96)[
        "worker_errors"
    ]


def test_missing_binary_is_explicit(monkeypatch):
    monkeypatch.setattr("edge_middleware.workloads.runner.shutil.which", lambda name: None)
    with pytest.raises(FileNotFoundError, match="wfbench"):
        run_task({})


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_invalid_timeout_rejected_before_execution(timeout):
    with pytest.raises(ValueError, match="timeout_seconds"):
        run_task({}, timeout_seconds=timeout)
