from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime

import pytest

from edge_middleware.models.authority_event import AuthorityEvent, AuthorityEventType
from edge_middleware.models.log_entry import LogCoverage, LogEntry
from edge_middleware.models.ownership import RoutineClaimRef
from edge_middleware.models.record_digest import record_digest
from edge_middleware.models.task_policy import TaskSecurityClass

MAX_SEQUENCE = 2**53 - 1


@pytest.fixture
def entry():
    event = AuthorityEvent(
        event_id="event-1",
        task_id="task-1",
        security_class=TaskSecurityClass.ROUTINE,
        event_type=AuthorityEventType.OWNERSHIP_RELEASED,
        issuer_node_id="node-a",
        issued_at=datetime(2026, 11, 26, 9, tzinfo=UTC),
        payload=RoutineClaimRef("task-1", "node-a", "claim-1"),
    )
    return LogEntry("node-a", "log-1", 1, record_digest(event), event)


def test_entry_is_immutable_and_normalizes_its_digest(entry):
    assert replace(entry, record_digest=entry.record_digest.upper()) == entry
    with pytest.raises(FrozenInstanceError):
        entry.sequence = 2


@pytest.mark.parametrize("sequence", [1, MAX_SEQUENCE])
def test_sequence_accepts_both_limits(entry, sequence):
    assert replace(entry, sequence=sequence).sequence == sequence


@pytest.mark.parametrize("sequence", [-1, 0, MAX_SEQUENCE + 1])
def test_sequence_outside_the_limits_is_rejected(entry, sequence):
    with pytest.raises(ValueError, match="sequence"):
        replace(entry, sequence=sequence)


def test_issuer_must_match_the_event(entry):
    with pytest.raises(ValueError, match="issuer_node_id must match"):
        replace(entry, issuer_node_id="node-b")


def test_digest_must_match_the_event(entry):
    changed = replace(entry.event, task_id="task-2", payload=RoutineClaimRef("task-2", "n", "c"))

    with pytest.raises(ValueError, match="record_digest must match"):
        replace(entry, event=changed)
    with pytest.raises(ValueError, match="record_digest must match"):
        replace(entry, record_digest="0" * 64)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("issuer_node_id", None, TypeError),
        ("log_id", 1, TypeError),
        ("log_id", " \t", ValueError),
        ("sequence", True, TypeError),
        ("sequence", 1.0, TypeError),
        ("record_digest", None, TypeError),
        ("record_digest", "abc", ValueError),
        ("event", {"event_id": "event-1"}, TypeError),
    ],
)
def test_entry_rejects_invalid_fields(entry, field, value, error):
    with pytest.raises(error, match=field):
        replace(entry, **{field: value})


def test_coverage_reports_exactly_the_held_positions():
    coverage = LogCoverage(3, [(5, 7), (9, 9)])

    assert coverage == LogCoverage(3, ((5, 7), (9, 9)))
    assert [n for n in range(-1, 12) if coverage.covers(n)] == [1, 2, 3, 5, 6, 7, 9]
    assert not any(LogCoverage(0).covers(n) for n in range(3))
    assert LogCoverage(0, [(2, MAX_SEQUENCE)]).covers(MAX_SEQUENCE)


@pytest.mark.parametrize(
    ("contiguous_through", "ranges"),
    [
        (3, [(4, 6)]),  # touches the contiguous part; the only spelling is LogCoverage(6)
        (0, [(1, 1)]),
        (3, [(2, 6)]),
        (3, [(5, 7), (8, 9)]),
        (3, [(5, 7), (6, 9)]),
        (3, [(9, 9), (5, 7)]),
    ],
)
def test_coverage_rejects_ranges_that_are_not_separated_by_a_gap(contiguous_through, ranges):
    with pytest.raises(ValueError, match="separated by a gap"):
        LogCoverage(contiguous_through, ranges)


def test_first_extra_range_may_start_two_after_the_contiguous_part():
    assert LogCoverage(3, [(5, 6)]).extra_ranges == ((5, 6),)
    assert LogCoverage(6).extra_ranges == ()


@pytest.mark.parametrize(
    ("contiguous_through", "ranges", "error"),
    [
        (-1, (), ValueError),
        (MAX_SEQUENCE + 1, (), ValueError),
        (True, (), TypeError),
        (0, None, TypeError),
        (0, "57", TypeError),
        (0, [5], TypeError),
        (0, [[5, 7]], TypeError),
        (0, [(5, 6, 7)], TypeError),
        (0, [(5, 7.0)], TypeError),
        (0, [(7, 5)], ValueError),
        (0, [(5, MAX_SEQUENCE + 1)], ValueError),
    ],
)
def test_coverage_rejects_invalid_values(contiguous_through, ranges, error):
    with pytest.raises(error):
        LogCoverage(contiguous_through, ranges)
