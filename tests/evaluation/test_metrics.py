"""Synthetic collector fixtures; these are not research measurements."""

import copy

import pytest

from edge_middleware.evaluation.metrics import (
    completion_metrics,
    input_readiness_metrics,
    paired_latency_difference,
    ratio,
    secure_latency,
)

pytestmark = pytest.mark.unit
HASH_A, HASH_B = "a" * 64, "b" * 64


def attempt(task="task-1", execution="attempt-1", status="succeeded", start=10, finish=20):
    return {
        "task_id": task,
        "execution_id": execution,
        "status": status,
        "started_ms": start,
        "finished_ms": finish,
    }


def accepted(task="task-1", execution="attempt-1", event="event-1", time=21):
    return {"task_id": task, "execution_id": execution, "event_id": event, "accepted_ms": time}


def completion(attempts=(), events=(), offered=None):
    return completion_metrics(
        {"task-1": 0, "task-2": 0} if offered is None else offered,
        attempts,
        events,
        start_ms=0,
        end_ms=100,
    )


def block(digest=HASH_A, received=10, full=10, valid=True, start=1, end=10, node="node-1"):
    return {
        "node_id": node,
        "block_hash": digest,
        "received_bytes": received,
        "block_size_bytes": full,
        "hash_valid": valid,
        "started_ms": start,
        "verified_ms": end,
    }


def reconnection(mode="full", latency=120, status="success"):
    return {
        "mode": mode,
        "request_ms": 0,
        "secure_data_ms": latency,
        "cutoff_ms": 1000,
        "status": status,
        "identity_verified": True,
        "revocation_checked": True,
        "early_data": False,
        "session_valid": True,
        "ticket_valid": True,
        "pair_id": "synthetic-pair-1",
        "peer_id": "peer-1",
        "security_configuration": {"kind": "classical"},
        "network_trace_fingerprint": HASH_A,
    }


def test_normal_completion_and_success_is_authoritative():
    value = completion([attempt()], [accepted()])
    assert value["completion_ratio"] == 0.5
    assert value["completed_task_ids"] == ["task-1"]
    assert value["completion_latencies_ms"] == [21]
    assert completion([attempt()])["completed_count"] == 0


def test_empty_denominators_are_undefined():
    assert completion(offered={})["completion_ratio"] is None
    assert ratio(0, 0) is None
    result = input_readiness_metrics({}, [], task_targets={}, start_ms=0, end_ms=100)
    assert result["input_readiness_ratio"] is None


@pytest.mark.parametrize("status,finish", [("failed", 20), ("cancelled", 20), ("running", None)])
def test_failed_cancelled_running_and_unassigned_remain_in_denominator(status, finish):
    result = completion([attempt(status=status, finish=finish)])
    assert result["offered_count"] == 2 and result["completed_count"] == 0
    assert result["completion_ratio"] == 0


def test_retry_success_and_duplicate_execution_count():
    first = attempt(status="failed")
    second = attempt(execution="retry", start=25, finish=40)
    value = completion([first, second], [accepted(execution="retry", time=41)])
    assert value["completed_count"] == 1
    assert value["duplicate_execution_count"] == 1
    assert value["duplicate_execution_rate"] == 0.5


def test_attempt_ids_are_scoped_to_logical_tasks():
    value = completion(
        [attempt(), attempt(task="task-2")], [accepted(), accepted(task="task-2", event="e2")]
    )
    assert value["completed_count"] == 2
    assert value["duplicate_execution_count"] == 0


def test_duplicate_acceptance_replay_is_deduplicated():
    event = accepted()
    assert completion([attempt()], [event, copy.deepcopy(event)])["accepted_result_count"] == 1
    with pytest.raises(ValueError, match="multiple authoritative"):
        completion([attempt()], [event, accepted(event="second-authority")])
    with pytest.raises(ValueError, match="conflicting acceptance"):
        completion([attempt()], [event, accepted(time=22)])


@pytest.mark.parametrize("at,expected", [(99, 1), (100, 1), (101, 0)])
def test_cutoff_is_inclusive_for_acceptance(at, expected):
    assert completion([attempt()], [accepted(time=at)])["completed_count"] == expected


def test_arrival_at_cutoff_is_not_offered_and_late_tasks_cannot_inflate_denominator():
    result = completion(offered={"task-1": 0, "task-2": 100})
    assert result["offered_count"] == 1


@pytest.mark.parametrize(
    "bad", [attempt(start=30, finish=20), attempt(start=-1), attempt(start=True)]
)
def test_invalid_execution_timestamps_are_rejected(bad):
    with pytest.raises(ValueError):
        completion([bad])


def test_unknown_and_duplicate_attempts_rejected():
    with pytest.raises(ValueError):
        completion([attempt(task="unknown")])
    with pytest.raises(ValueError):
        completion([attempt(), attempt()])
    with pytest.raises(ValueError):
        completion([attempt(status="failed")], [accepted()])


@pytest.mark.parametrize(
    "events,expected",
    [([], 0), ([block(received=5)], 0), ([block(valid=False)], 0), ([block()], 1)],
)
def test_missing_partial_corrupt_and_verified_input(events, expected):
    result = input_readiness_metrics(
        {"task-1": [HASH_A]}, events, task_targets={"task-1": "node-1"}, start_ms=0, end_ms=100
    )
    assert result["newly_ready_task_count"] == expected


def test_shared_block_and_repeated_block_bytes():
    result = input_readiness_metrics(
        {"task-1": [HASH_A], "task-2": [HASH_A], "already-ready": []},
        [block(), block()],
        task_targets={"task-1": "node-1", "task-2": "node-1", "already-ready": "node-1"},
        start_ms=0,
        end_ms=100,
    )
    assert result["input_readiness_ratio"] == 1
    assert result["initial_missing_task_count"] == 2
    assert result["useful_bytes"] == 10
    assert result["redundant_or_unusable_bytes"] == 10
    assert result["observed_transfer_bytes"] == 20


def test_readiness_and_useful_bytes_are_scoped_to_the_target():
    missing = {"A": [HASH_A], "B": [HASH_A]}
    targets = {"A": "node-1", "B": "node-2"}
    events = [block()]
    first = input_readiness_metrics(missing, events, task_targets=targets, start_ms=0, end_ms=100)
    assert first["ready_task_ids"] == ["A"]
    assert first["input_readiness_ratio"] == 0.5
    events.append(block(node="node-2"))
    both = input_readiness_metrics(missing, events, task_targets=targets, start_ms=0, end_ms=100)
    assert both["ready_task_ids"] == ["A", "B"]
    assert both["useful_bytes"] == 20


@pytest.mark.parametrize("targets", [{}, {"A": " "}, {"A": None}])
def test_missing_target_rejected(targets):
    with pytest.raises(ValueError):
        input_readiness_metrics(
            {"A": [HASH_A]}, [block()], task_targets=targets, start_ms=0, end_ms=100
        )


def test_all_missing_inputs_must_be_verified_before_contact_ends():
    result = input_readiness_metrics(
        {"task-1": [HASH_A, HASH_B]},
        [block(), block(HASH_B, end=101)],
        task_targets={"task-1": "node-1"},
        start_ms=0,
        end_ms=100,
    )
    assert result["input_readiness_ratio"] == 0


@pytest.mark.parametrize(
    "change",
    [
        {"block_hash": "invalid"},
        {"received_bytes": -1},
        {"verified_ms": 0},
        {"hash_valid": 1},
        {"received_bytes": 0, "block_size_bytes": 0},
        {"node_id": None},
        {"node_id": " "},
    ],
)
def test_invalid_input_hash_bytes_order_or_verification(change):
    with pytest.raises(ValueError):
        input_readiness_metrics(
            {"task-1": [HASH_A]},
            [block() | change],
            task_targets={"task-1": "node-1"},
            start_ms=0,
            end_ms=100,
        )


@pytest.mark.parametrize("resumed,expected", [(80, 40), (160, -40), (120, 0)])
def test_session_resumption_improvement_regression_and_tie(resumed, expected):
    assert (
        paired_latency_difference(reconnection(), reconnection("resumption", resumed)) == expected
    )


@pytest.mark.parametrize("status", ["failed", "timeout"])
def test_failed_reconnection_is_missing_latency_not_zero(status):
    record = reconnection("resumption", None, status)
    assert secure_latency(record) is None
    assert paired_latency_difference(reconnection(), record) is None


def test_fallback_full_is_separate_from_successful_resumption():
    fallback = reconnection("resumption", 200, "fallback_full")
    assert secure_latency(fallback) == 200
    assert paired_latency_difference(reconnection(), fallback) is None


def test_full_cannot_be_a_fallback():
    invalid = reconnection(status="fallback_full")
    with pytest.raises(ValueError):
        secure_latency(invalid)
    with pytest.raises(ValueError):
        paired_latency_difference(invalid, reconnection("resumption", 80))


@pytest.mark.parametrize("field", ["mode", "pair_id", "peer_id"])
def test_missing_tls_fields_rejected(field):
    record = reconnection()
    del record[field]
    with pytest.raises(ValueError):
        secure_latency(record)


@pytest.mark.parametrize("field", ["pair_id", "peer_id"])
@pytest.mark.parametrize("invalid", [None, "", " ", 1])
def test_two_equal_invalid_identifiers_cannot_make_a_pair(field, invalid):
    with pytest.raises(ValueError):
        paired_latency_difference(
            reconnection() | {field: invalid}, reconnection("resumption", 80) | {field: invalid}
        )


@pytest.mark.parametrize(
    "change",
    [
        {"secure_data_ms": -1},
        {"secure_data_ms": 1001},
        {"identity_verified": False},
        {"revocation_checked": False},
        {"early_data": True},
        {"ticket_valid": False},
        {"session_valid": False},
        {"mode": "unknown", "ticket_valid": False},
    ],
)
def test_negative_late_or_unsafe_reconnection_cannot_be_success(change):
    with pytest.raises(ValueError):
        secure_latency(reconnection("resumption") | change)


@pytest.mark.parametrize(
    "change",
    [
        {"pair_id": "other"},
        {"peer_id": "other"},
        {"network_trace_fingerprint": HASH_B},
        {"security_configuration": {"kind": "hybrid"}},
        {"cutoff_ms": 500},
    ],
)
def test_incompatible_latency_pair_rejected(change):
    with pytest.raises(ValueError):
        paired_latency_difference(reconnection(), reconnection("resumption") | change)


def test_real_shared_content_model_verification_feeds_h2_without_new_domain_models():
    from dataclasses import replace
    from hashlib import sha256

    from edge_middleware.evaluation.contracts import EXPERIMENTS, ROOT, load
    from edge_middleware.models.content_manifest import (
        ChunkDescriptor,
        ContentManifest,
        verify_content,
    )
    from edge_middleware.models.task_definition import InputRequirementRef
    from edge_middleware.models.task_io import InputBinding, validate_input_binding
    from edge_middleware.workloads.plan import task_definitions

    fixture = load(EXPERIMENTS / "configs/input_layouts.json")
    definitions = {
        t.task_id: t
        for t in task_definitions(load(ROOT / "examples/workloads/dag_alibaba_sample.json"))
    }
    binding_data = fixture["bindings"][0]
    content = next(
        b for b in fixture["blocks"] if b["content_hash"] == binding_data["content_hash"]
    )
    payload = content["synthetic_payload_utf8"].encode()
    digest = sha256(payload).hexdigest()
    manifest = ContentManifest(
        digest, len(payload), (ChunkDescriptor(digest, len(payload)),), len(payload)
    )
    original = definitions[binding_data["task_id"]]
    task = replace(original, input_refs=(InputRequirementRef("input-1", digest, len(payload)),))
    assert task.resource_requirements is original.resource_requirements
    binding = InputBinding(task.task_id, "input-1", digest)
    validate_input_binding(task, binding, manifest, chunk_size_bytes=len(payload))
    for candidate, expected in ((payload, 1), (b"corrupt bytes", 0)):
        verified = verify_content(manifest, (candidate,))
        event = block(digest, len(payload), len(payload), verified)
        result = input_readiness_metrics(
            {task.task_id: [digest]},
            [event],
            task_targets={task.task_id: "node-1"},
            start_ms=0,
            end_ms=100,
        )
        assert result["newly_ready_task_count"] == expected
