"""Contract tests for EventLog. Add an implementation to make_log to run them on it."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import permutations

import pytest

from edge_middleware.models.authority_event import AuthorityEvent, AuthorityEventType
from edge_middleware.models.log_entry import LogCoverage, LogEntry
from edge_middleware.models.ownership import RoutineClaimRef
from edge_middleware.models.record_digest import record_digest
from edge_middleware.models.task_policy import TaskSecurityClass
from edge_middleware.sync.event_log import InMemoryEventLog, ReceiveOutcome
from edge_middleware.sync.sqlite_event_log import SqliteEventLog

AT = datetime(2026, 11, 26, 9, tzinfo=UTC)
STORED, DUPLICATE, CONFLICT = ReceiveOutcome


@pytest.fixture(params=["memory", "sqlite"])
def make_log(request, tmp_path):
    """Return a factory that opens a new, empty log for a node."""
    if request.param == "memory":
        yield InMemoryEventLog
        return
    opened = []

    def open_new_file(node_id):
        opened.append(SqliteEventLog(tmp_path / f"{len(opened)}.db", node_id))
        return opened[-1]

    yield open_new_file
    for log in opened:
        log.close()


def make_event(number, issuer="node-a", *, claim="claim-1", at=AT):
    return AuthorityEvent(
        event_id=f"event-{number}",
        task_id="task-1",
        security_class=TaskSecurityClass.ROUTINE,
        event_type=AuthorityEventType.OWNERSHIP_RELEASED,
        issuer_node_id=issuer,
        issued_at=at,
        payload=RoutineClaimRef("task-1", issuer, claim),
    )


def make_entry(sequence, event=None, *, log_id="log-1"):
    event = event or make_event(sequence)
    return LogEntry(event.issuer_node_id, log_id, sequence, record_digest(event), event)


def send_missing(sender, receiver):
    entries = sender.missing_for(receiver.summary())
    return [receiver.receive(entry) for entry in entries]


def state(log):
    return log.summary(), log.missing_for({}), log.applicable_entries()


def test_new_log_is_empty_and_has_its_own_identity(make_log):
    log = make_log("node-a")

    assert log.node_id == "node-a"
    assert log.log_id != make_log("node-a").log_id
    assert state(log) == ({}, (), ())
    assert log.quarantined_entries() == ()


def test_append_numbers_own_events_from_one_regardless_of_wall_time(make_log):
    log = make_log("node-a")
    events = [make_event(n, at=AT - timedelta(hours=n)) for n in (1, 2, 3)]
    entries = tuple(log.append(event) for event in events)

    assert [entry.sequence for entry in entries] == [1, 2, 3]
    assert [entry.event for entry in entries] == events
    assert {(entry.issuer_node_id, entry.log_id) for entry in entries} == {("node-a", log.log_id)}
    assert log.applicable_entries() == entries
    assert log.summary() == {("node-a", log.log_id): LogCoverage(3)}


def test_append_of_a_recorded_event_returns_the_first_entry(make_log):
    log = make_log("node-a")
    first = log.append(make_event(1))
    log.append(make_event(2))

    assert log.append(make_event(1)) == first
    assert log.append(make_event(3)).sequence == 3


def test_append_rejects_known_event_id_with_different_content(make_log):
    log = make_log("node-a")
    log.append(make_event(1))
    before = state(log)

    with pytest.raises(ValueError, match="different content"):
        log.append(make_event(1, claim="claim-2"))
    assert state(log) == before


def test_append_rejects_events_of_other_devices_and_other_types(make_log):
    log = make_log("node-a")

    with pytest.raises(ValueError, match="own events"):
        log.append(make_event(1, "node-b"))
    with pytest.raises(TypeError, match="AuthorityEvent"):
        log.append(make_entry(1))
    with pytest.raises(TypeError, match="LogEntry"):
        log.receive(make_event(1))
    assert log.summary() == {}


def test_concurrent_appends_get_distinct_consecutive_positions(make_log):
    log = make_log("node-a")
    with ThreadPoolExecutor(max_workers=8) as executor:
        entries = list(executor.map(log.append, [make_event(n) for n in range(100)]))

    assert sorted(entry.sequence for entry in entries) == list(range(1, 101))


def test_gaps_are_reported_and_close_when_the_missing_entry_arrives(make_log):
    log = make_log("node-b")
    key = ("node-a", "log-1")
    for sequence in (1, 2, 3, 5, 6, 7, 9):
        assert log.receive(make_entry(sequence)) is STORED

    assert log.summary() == {key: LogCoverage(3, ((5, 7), (9, 9)))}
    assert [entry.sequence for entry in log.applicable_entries()] == [1, 2, 3]

    assert log.receive(make_entry(4)) is STORED
    assert log.summary() == {key: LogCoverage(7, ((9, 9),))}
    assert [entry.sequence for entry in log.applicable_entries()] == [1, 2, 3, 4, 5, 6, 7]


def test_entry_after_a_gap_is_held_and_offered_but_not_applicable(make_log):
    log = make_log("node-b")
    later = make_entry(2)

    assert log.receive(later) is STORED
    assert log.applicable_entries() == ()
    assert log.summary() == {("node-a", "log-1"): LogCoverage(0, ((2, 2),))}
    assert log.missing_for({}) == (later,)


def test_missing_for_returns_only_absent_entries_in_sequence_order(make_log):
    log = make_log("node-b")
    for sequence in (7, 3, 1, 6, 2, 5, 9):
        log.receive(make_entry(sequence))
    peer = {("node-a", "log-1"): LogCoverage(2, ((6, 6),))}

    assert [entry.sequence for entry in log.missing_for(peer)] == [3, 5, 7, 9]
    assert log.missing_for(log.summary()) == ()


def test_two_devices_hold_the_same_entries_after_exchanging_missing_ones(make_log):
    a, b = make_log("node-a"), make_log("node-b")
    for n in range(3):
        a.append(make_event(n))
    for n in range(2):
        b.append(make_event(n, "node-b"))

    assert send_missing(a, b) == [STORED] * 3
    assert send_missing(b, a) == [STORED] * 2
    assert state(a) == state(b)
    assert a.summary() == {
        ("node-a", a.log_id): LogCoverage(3),
        ("node-b", b.log_id): LogCoverage(2),
    }
    assert send_missing(a, b) == send_missing(b, a) == []


def test_entries_reach_a_device_that_never_contacts_their_issuer(make_log):
    a, b, c = (make_log(node) for node in ("node-a", "node-b", "node-c"))
    entry = a.append(make_event(1))
    send_missing(a, b)

    assert send_missing(b, c) == [STORED]
    assert c.applicable_entries() == (entry,)


def test_arrival_order_does_not_change_the_result_without_conflicts(make_log):
    entries = [make_entry(n) for n in (1, 2, 4)]
    entries += [make_entry(n, make_event(n, "node-b")) for n in (1, 2)]
    states = []
    for ordered in permutations(entries):
        log = make_log("node-c")
        assert {log.receive(entry) for entry in ordered} == {STORED}
        states.append(state(log))

    assert all(result == states[0] for result in states)
    assert states[0][0] == {
        ("node-a", "log-1"): LogCoverage(2, ((4, 4),)),
        ("node-b", "log-1"): LogCoverage(2),
    }


def test_repeated_entry_is_a_duplicate(make_log):
    a, b = make_log("node-a"), make_log("node-b")
    entry = a.append(make_event(1))
    assert b.receive(entry) is STORED
    before = state(b)

    assert b.receive(entry) is DUPLICATE
    assert a.receive(entry) is DUPLICATE
    assert state(b) == before
    assert b.quarantined_entries() == ()


@pytest.mark.parametrize(
    "conflicting",
    [
        pytest.param(make_entry(1, make_event("other")), id="same position, other event"),
        pytest.param(make_entry(1, make_event(1, claim="x")), id="same position, other content"),
        pytest.param(make_entry(3, make_event(1, claim="x")), id="same event_id, other content"),
        pytest.param(
            make_entry(1, make_event(1, claim="x"), log_id="log-2"),
            id="same event_id, other content, other log",
        ),
        pytest.param(make_entry(3, make_event(1)), id="same event, other position in the log"),
        pytest.param(make_entry(2, make_event(1)), id="same event at another held position"),
    ],
)
def test_conflicting_entry_is_quarantined_and_does_not_count_as_held(make_log, conflicting):
    log = make_log("node-b")
    for sequence in (1, 2):
        log.receive(make_entry(sequence))
    before = state(log)

    assert log.receive(conflicting) is CONFLICT
    assert log.receive(conflicting) is CONFLICT
    assert state(log) == before
    assert log.quarantined_entries() == (conflicting,)


def test_quarantine_lists_distinct_entries_in_arrival_order(make_log):
    log = make_log("node-b")
    log.receive(make_entry(1))
    conflicts = tuple(make_entry(1, make_event(1, claim=claim)) for claim in ("z", "a"))
    for entry in (*conflicts, conflicts[0]):
        assert log.receive(entry) is CONFLICT

    assert log.quarantined_entries() == conflicts


def test_quarantined_position_stays_open_and_blocks_only_its_own_log(make_log):
    log = make_log("node-c")
    log.receive(make_entry(1))
    log.receive(make_entry(2, make_event(1)))
    log.receive(make_entry(3))
    other = make_entry(1, make_event(1, "node-b"))
    log.receive(other)

    assert log.applicable_entries() == (make_entry(1), other)
    assert log.receive(make_entry(2)) is STORED
    assert log.summary()["node-a", "log-1"] == LogCoverage(3)


def test_same_event_id_from_different_issuers_is_not_a_conflict(make_log):
    log = make_log("node-c")

    assert log.receive(make_entry(1, make_event(1, "node-a"))) is STORED
    assert log.receive(make_entry(1, make_event(1, "node-b"))) is STORED


def test_same_event_under_another_log_id_is_stored_and_listed_twice(make_log):
    log = make_log("node-b")
    first, second = make_entry(1), make_entry(1, log_id="log-2")

    assert log.receive(first) is STORED
    assert log.receive(second) is STORED
    assert log.summary() == {
        ("node-a", "log-1"): LogCoverage(1),
        ("node-a", "log-2"): LogCoverage(1),
    }
    assert log.applicable_entries() == (first, second)


def test_device_recovers_its_old_log_from_a_peer_after_losing_its_own(make_log):
    lost, peer = make_log("node-a"), make_log("node-b")
    lost.append(make_event(1))
    lost.append(make_event(2))
    send_missing(lost, peer)
    fresh = make_log("node-a")

    assert send_missing(peer, fresh) == [STORED, STORED]
    # The old copy could sit behind a gap that never closes, so the new log numbers it again.
    again = fresh.append(make_event(2))
    assert (again.log_id, again.sequence) == (fresh.log_id, 1)
    assert send_missing(fresh, peer) == [STORED]
    with pytest.raises(ValueError, match="different content"):
        fresh.append(make_event(1, claim="claim-2"))


def test_unknown_entry_in_the_devices_current_log_is_a_conflict(make_log):
    log = make_log("node-a")
    log.append(make_event(1))
    unknown = make_entry(2, log_id=log.log_id)

    assert log.receive(unknown) is CONFLICT
    assert log.quarantined_entries() == (unknown,)
    assert log.append(make_event(3)).sequence == 2


def test_returned_summary_is_a_snapshot(make_log):
    log = make_log("node-a")
    log.append(make_event(1))
    summary = log.summary()
    summary.clear()

    assert log.summary() == {("node-a", log.log_id): LogCoverage(1)}


@pytest.mark.parametrize(("node_id", "error"), [("", ValueError), (None, TypeError)])
def test_node_id_is_validated(make_log, node_id, error):
    with pytest.raises(error, match="node_id"):
        make_log(node_id)


def test_new_log_continues_own_events_and_stops_vouching_for_the_old_copy(make_log):
    log = make_log("node-a")
    old_log_id = log.log_id
    for n in (1, 2):
        log.append(make_event(n))
    other = make_entry(1, make_event(1, "node-b"))
    log.receive(other)

    new_log_id = log.start_new_log()

    assert log.log_id == new_log_id != old_log_id
    assert log.summary() == {
        ("node-a", new_log_id): LogCoverage(2),
        ("node-b", "log-1"): LogCoverage(1),
    }
    copies = tuple(make_entry(n, log_id=new_log_id) for n in (1, 2))
    assert log.applicable_entries() == log.missing_for({}) == (*copies, other)
    assert log.append(make_event(2)) == copies[1]
    assert log.append(make_event(3)).sequence == 3
    assert log.quarantined_entries() == ()


def test_new_log_can_be_started_from_an_empty_log(make_log):
    log = make_log("node-a")
    first = log.log_id

    assert first != log.start_new_log() != log.start_new_log()
    assert log.summary() == {}


def test_peer_confirms_or_replaces_unconfirmed_positions(make_log):
    log = make_log("node-a")
    old_log_id = log.log_id
    wrong = [log.append(make_event(n)) for n in ("same", "wrong")][1]
    log.start_new_log()
    same = make_entry(1, make_event("same"), log_id=old_log_id)
    original = make_entry(2, make_event("original"), log_id=old_log_id)

    assert [log.receive(entry) for entry in (same, original)] == [STORED, STORED]
    assert [log.receive(entry) for entry in (same, original)] == [DUPLICATE, DUPLICATE]
    assert log.summary()["node-a", old_log_id] == LogCoverage(2)
    assert log.quarantined_entries() == (wrong,)
    # The replaced decision is not lost: it stays in the new log.
    assert wrong.event in [entry.event for entry in log.applicable_entries()]


def test_unconfirmed_copy_does_not_block_the_same_event_at_its_original_position(make_log):
    log = make_log("node-a")
    old_log_id = log.log_id
    repeated = log.append(make_event("repeated"))
    log.start_new_log()

    # The device had lost this event at position 2 and recorded it again at position 1.
    assert log.receive(make_entry(2, repeated.event, log_id=old_log_id)) is STORED
    first = make_entry(1, make_event("original"), log_id=old_log_id)
    assert log.receive(first) is STORED
    assert log.summary()["node-a", old_log_id] == LogCoverage(2)
    assert log.quarantined_entries() == (repeated,)


def test_entry_leaves_quarantine_when_recovery_makes_it_storable(make_log):
    log = make_log("node-a")
    lost = make_entry(1, log_id=log.log_id)
    assert log.receive(lost) is CONFLICT
    assert log.recover_if_rolled_back({("node-a", log.log_id): LogCoverage(1)})

    assert log.receive(lost) is STORED
    assert log.quarantined_entries() == ()


@pytest.mark.parametrize(
    "coverage", [LogCoverage(3), LogCoverage(0, ((3, 3),)), LogCoverage(1, ((3, 5), (9, 9)))]
)
def test_peer_knowing_later_own_positions_reveals_a_rollback_once(make_log, coverage):
    log = make_log("node-a")
    for n in (1, 2):
        log.append(make_event(n))
    peer = {("node-a", log.log_id): coverage}

    with pytest.raises(ValueError, match="recover_if_rolled_back"):
        log.missing_for(peer)
    assert log.recover_if_rolled_back(peer) is True
    recovered = log.log_id, state(log)

    assert log.recover_if_rolled_back(peer) is False
    assert (log.log_id, state(log)) == recovered
    assert [entry.sequence for entry in log.missing_for(peer)] == [1, 2]


def test_ordinary_peer_summaries_do_not_start_a_new_log(make_log):
    log = make_log("node-a")
    for n in (1, 2):
        log.append(make_event(n))
    before = log.log_id
    for coverage in (LogCoverage(0), LogCoverage(1), LogCoverage(2), LogCoverage(0, ((2, 2),))):
        assert log.recover_if_rolled_back({("node-a", before): coverage}) is False
    others = {("node-a", "other-log"): LogCoverage(9), ("node-b", before): LogCoverage(9)}

    assert log.recover_if_rolled_back(others) is False
    assert log.recover_if_rolled_back({}) is False
    assert log.log_id == before
