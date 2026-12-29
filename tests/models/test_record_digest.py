from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256

import pytest

from edge_middleware.models.authority_event import AuthorityEvent, AuthorityEventType
from edge_middleware.models.execution_state import ExecutionState, ExecutionStatus
from edge_middleware.models.input_availability import InputAvailabilityObservation
from edge_middleware.models.ownership import RoutineClaimRef
from edge_middleware.models.record_digest import record_digest
from edge_middleware.models.task_io import OutputEntry, OutputManifest
from edge_middleware.models.task_lifecycle import TaskStatus
from edge_middleware.models.task_policy import TaskSecurityClass
from edge_middleware.models.task_state import TaskStateObservation

AT = datetime(2026, 11, 26, 9, tzinfo=UTC)
MAX_EXACT_INTEGER = 2**53 - 1


def make_event():
    return AuthorityEvent(
        event_id="event-1",
        task_id="task-1",
        security_class=TaskSecurityClass.ROUTINE,
        event_type=AuthorityEventType.OWNERSHIP_RELEASED,
        issuer_node_id="node-a",
        issued_at=AT,
        payload=RoutineClaimRef("task-1", "node-a", "claim-1"),
    )


def make_task_state():
    return TaskStateObservation(
        "task-1", "node-a", TaskStatus.COMPLETED, "boot-1", 57, AT, ["attempt-1"]
    )


def make_execution():
    return ExecutionState(
        "task-1", "attempt-1", "node-a", ExecutionStatus.RUNNING, "boot-1", 0, AT, 8500, AT
    )


def make_input_availability():
    return InputAvailabilityObservation("node-a", "task-1", "events", 25, "boot-1", 0, AT)


# Canonical text is written by hand, and digests are fixed: a change to either changes
# the identity of every stored record.
CASES = {
    "authority_event": (
        make_event,
        "issued_at",
        '{"event_id":"event-1","event_type":"ownership_released",'
        '"issued_at":"2026-11-26T09:00:00Z","issuer_node_id":"node-a",'
        '"payload":{"claim_id":"claim-1","kind":"routine_claim","owner_node_id":"node-a",'
        '"task_id":"task-1"},"security_class":"routine","task_id":"task-1"}',
        "f519e7802f4c4f4043e02c950c57c588ce482d7fb557068524260d65040fc6ec",
    ),
    "task_state": (
        make_task_state,
        "observed_at",
        '{"known_execution_ids":["attempt-1"],"observed_at":"2026-11-26T09:00:00Z",'
        '"observed_status":"completed","observer_node_id":"node-a",'
        '"source_incarnation_id":"boot-1","source_revision":57,"task_id":"task-1"}',
        "f68fd912314d6fb62f3f73f4eb26a47090b73d54aedf9d620d6105b1fca9b367",
    ),
    "execution": (
        make_execution,
        "observed_at",
        '{"execution_id":"attempt-1","failure_code":null,"finished_at":null,'
        '"observed_at":"2026-11-26T09:00:00Z","progress_bps":8500,'
        '"source_incarnation_id":"boot-1","source_revision":0,'
        '"started_at":"2026-11-26T09:00:00Z","status":"running","task_id":"task-1",'
        '"worker_node_id":"node-a"}',
        "130118857978dd84c20835f6b35a3aed0c2e2a98229f7e31dbcfde0050bc70e6",
    ),
    "input_availability": (
        make_input_availability,
        "observed_at",
        '{"available_verified_bytes":25,"expected_content_hash":null,'
        '"expected_size_bytes":null,"input_id":"events","node_id":"node-a",'
        '"observed_at":"2026-11-26T09:00:00Z","source_incarnation_id":"boot-1",'
        '"source_revision":0,"task_id":"task-1"}',
        "ab636eb72175cd817e5e60983961b68fce039f1c5186ba5a7da4f05de08dbfed",
    ),
}


@pytest.fixture(params=CASES.values(), ids=CASES.keys())
def case(request):
    return request.param


def test_digest_is_fixed_and_equals_sha256_of_the_canonical_text(case):
    make, _, canonical, expected = case

    assert sha256(canonical.encode("utf-8")).hexdigest() == expected
    assert record_digest(make()) == expected
    assert record_digest(make()) == expected


def test_same_instant_in_another_time_zone_has_the_same_digest(case):
    make, time_field, _, expected = case
    local = AT.astimezone(timezone(timedelta(hours=3)))

    assert record_digest(replace(make(), **{time_field: local})) == expected
    later = replace(make(), **{time_field: AT + timedelta(microseconds=1)})
    assert record_digest(later) != expected


@pytest.mark.parametrize(
    "changes",
    [
        {"payload": RoutineClaimRef("task-1", "node-a", "claim-2")},
        {"issuer_node_id": "node-b"},
        {"event_type": AuthorityEventType.OWNERSHIP_REVOKED},
    ],
)
def test_same_event_id_with_different_content_has_a_different_digest(changes):
    event = make_event()
    conflicting = replace(event, **changes)

    assert conflicting.event_id == event.event_id
    assert record_digest(conflicting) != record_digest(event)


@pytest.mark.parametrize("make", [make_task_state, make_execution, make_input_availability])
def test_restart_changes_the_digest(make):
    record = make()

    assert record_digest(replace(record, source_incarnation_id="boot-2")) != record_digest(record)


def test_order_of_known_execution_ids_does_not_affect_equality_or_digest():
    first = replace(make_task_state(), known_execution_ids=["attempt-2", "attempt-1"])
    second = replace(make_task_state(), known_execution_ids=["attempt-1", "attempt-2"])

    assert first == second
    assert first.known_execution_ids == ("attempt-1", "attempt-2")
    assert record_digest(first) == record_digest(second)
    assert record_digest(first) != record_digest(make_task_state())


def test_order_of_outputs_does_not_affect_equality_or_digest():
    # Hashes sort opposite to output IDs, so this also fixes output_id as the sort key.
    events, summary = OutputEntry("events", "f" * 64), OutputEntry("summary", "a" * 64)
    first = OutputManifest(
        "manifest-1",
        "task-1",
        "attempt-1",
        "node-a",
        RoutineClaimRef("task-1", "node-a", "claim-1"),
        [summary, events],
    )
    second = replace(first, outputs=[events, summary])
    swapped = replace(
        first, outputs=[OutputEntry("events", "a" * 64), OutputEntry("summary", "f" * 64)]
    )

    assert first == second
    assert first.outputs == (events, summary)
    assert record_digest(first) == record_digest(second)
    assert record_digest(first) != record_digest(swapped)


@pytest.mark.parametrize(
    ("identifier", "canonical"),
    [
        ("görev-ığüşöç-İĞÜŞÖÇ", '"görev-ığüşöç-İĞÜŞÖÇ"'),
        ("设备-🚀", '"设备-🚀"'),
        ('a"\\/\b\t\n\f\r\x01\x1f\x7f', '"a\\"\\\\/\\b\\t\\n\\f\\r\\u0001\\u001f\x7f"'),
    ],
)
def test_text_is_utf8_with_only_the_escapes_required_by_rfc_8785(identifier, canonical):
    record = replace(make_input_availability(), task_id=identifier)
    text = CASES["input_availability"][2].replace('"task-1"', canonical)

    assert record_digest(record) == sha256(text.encode("utf-8")).hexdigest()


def test_unicode_spellings_are_not_normalized():
    composed = replace(make_event(), event_id="\u00f6")
    decomposed = replace(make_event(), event_id="o\u0308")

    assert record_digest(composed) != record_digest(decomposed)


def test_text_without_a_utf8_form_is_rejected():
    with pytest.raises(ValueError, match="surrogates"):
        record_digest(replace(make_event(), event_id="\ud800"))


@dataclass(frozen=True)
class Sample:
    value: object


@pytest.mark.parametrize("value", [MAX_EXACT_INTEGER, -MAX_EXACT_INTEGER])
def test_integers_up_to_the_exact_double_limit_are_accepted(value):
    expected = sha256(f'{{"value":{value}}}'.encode()).hexdigest()

    assert record_digest(Sample(value)) == expected


@pytest.mark.parametrize("value", [MAX_EXACT_INTEGER + 1, -MAX_EXACT_INTEGER - 1])
def test_integers_beyond_the_exact_double_limit_are_rejected(value):
    with pytest.raises(ValueError, match="2\\^53"):
        record_digest(Sample(value))


def test_observation_with_an_inexact_revision_has_no_digest():
    record = replace(make_task_state(), source_revision=MAX_EXACT_INTEGER + 1)

    with pytest.raises(ValueError, match="2\\^53"):
        record_digest(record)


@pytest.mark.parametrize("value", [1.0, float("nan"), b"bytes", {"key": 1}])
def test_values_without_a_canonical_form_are_rejected(value):
    with pytest.raises(TypeError, match="canonical wire form"):
        record_digest(Sample(value))


@pytest.mark.parametrize("record", [None, "event-1", {"event_id": "event-1"}, AuthorityEvent])
def test_only_record_instances_have_a_digest(record):
    with pytest.raises(TypeError, match="model record"):
        record_digest(record)
