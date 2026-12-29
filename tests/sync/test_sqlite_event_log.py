"""Tests for what only a file can do: restarts, crashes, damage and restored backups."""

import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from test_event_log import CONFLICT, STORED, make_entry, make_event, send_missing, state

from edge_middleware.models.log_entry import LogCoverage
from edge_middleware.sync.sqlite_event_log import CorruptEventLogError, SqliteEventLog, main

ROOT = Path(__file__).parents[2]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "a.db"


def full_state(log):
    return log.log_id, state(log), log.quarantined_entries()


def run_sql(path, *statements):
    """Change the file behind the log's back."""
    connection = sqlite3.connect(path)
    with connection:
        for statement in statements:
            connection.execute(statement)
    connection.close()


def test_reopened_log_keeps_identity_entries_numbering_and_quarantine(path):
    with SqliteEventLog(path, "node-a") as log:
        log.append(make_event(1))
        log.append(make_event(2))
        log.receive(make_entry(1, make_event(1, "node-b")))
        log.receive(make_entry(3, make_event(3, "node-b")))
        conflicts = [make_entry(1, make_event(1, "node-b", claim=c)) for c in ("z", "a")]
        assert [log.receive(entry) for entry in conflicts] == [CONFLICT, CONFLICT]
        before = full_state(log)

    with SqliteEventLog(path, "node-a") as log:
        assert full_state(log) == before
        assert log.quarantined_entries() == tuple(conflicts)
        assert log.append(make_event(3)).sequence == 3


def test_unconfirmed_entries_survive_a_restart(path):
    with SqliteEventLog(path, "node-a") as log:
        wrong = log.append(make_event("wrong"))
        peer = {("node-a", log.log_id): LogCoverage(2)}
        assert log.recover_if_rolled_back(peer) is True
        before = full_state(log)

    with SqliteEventLog(path, "node-a") as log:
        assert full_state(log) == before
        assert log.recover_if_rolled_back(peer) is False
        original = make_entry(1, make_event("original"), log_id=wrong.log_id)
        assert log.receive(original) is STORED
        assert log.quarantined_entries() == (wrong,)
        assert log._connection.execute("SELECT * FROM unconfirmed").fetchall() == []


def test_file_of_another_node_is_refused_and_left_unchanged(path):
    SqliteEventLog(path, "node-a").close()
    before = path.read_bytes()

    with pytest.raises(ValueError, match="belongs to node 'node-a'"):
        SqliteEventLog(path, "node-b")
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "statement",
    ["CREATE TABLE other (id INTEGER)", "PRAGMA user_version = 2", "PRAGMA journal_mode = WAL"],
)
def test_files_with_another_format_are_refused(path, statement):
    run_sql(path, statement)

    with pytest.raises(ValueError, match="event log"):
        SqliteEventLog(path, "node-a")


def test_memory_database_is_refused_because_it_is_not_durable():
    with pytest.raises(ValueError, match="journal_mode"):
        SqliteEventLog(":memory:", "node-a")


def test_database_refuses_a_second_entry_at_the_same_position(path):
    with SqliteEventLog(path, "node-a") as log:
        log.receive(make_entry(1, make_event(1, "node-b")))

    for changed in ("sequence, 'other-event'", "2, event_id"):
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            run_sql(
                path,
                f"INSERT INTO entries SELECT issuer_node_id, log_id, {changed}, record_digest,"
                " event_json FROM entries",
            )


def fill_every_table(path):
    with SqliteEventLog(path, "node-a") as log:
        log.append(make_event(1))
        log.start_new_log()
        log.append(make_event(2))
        log.receive(make_entry(1, make_event(1, "node-b")))
        log.receive(make_entry(1, make_event(1, "node-b", claim="x")))


@pytest.mark.parametrize("table", ["entries", "unconfirmed", "quarantine"])
@pytest.mark.parametrize(
    "change",
    [
        "event_json = replace(event_json, 'task-1', 'task-2')",
        "event_json = 'not json'",
        "event_id = 'other'",
        "record_digest = replace(record_digest, substr(record_digest, 1, 1), 'x')",
        "issuer_node_id = 'node-z'",
    ],
)
def test_altered_content_is_reported_when_opening(path, table, change):
    fill_every_table(path)
    run_sql(path, f"UPDATE {table} SET {change} WHERE rowid = 1")

    with pytest.raises(CorruptEventLogError, match="corrupt"):
        SqliteEventLog(path, "node-a")


def test_altered_content_is_reported_when_reading_an_open_log(path):
    with SqliteEventLog(path, "node-a") as log:
        log.append(make_event(1))
        run_sql(path, "UPDATE entries SET event_json = '{}'")
        for read in (log.applicable_entries, lambda: log.missing_for({})):
            with pytest.raises(CorruptEventLogError, match="corrupt"):
                read()


@pytest.mark.parametrize("statement", ["DELETE FROM own_log", "DELETE FROM entries WHERE rowid=1"])
def test_lost_identity_or_own_entry_is_reported(path, statement):
    with SqliteEventLog(path, "node-a") as log:
        log.append(make_event(1))
        log.append(make_event(2))
    run_sql(path, statement)

    with pytest.raises(CorruptEventLogError, match="identity|gap"):
        SqliteEventLog(path, "node-a")


def test_index_that_hides_a_stored_entry_is_reported(path):
    fill_every_table(path)
    run_sql(
        path,
        "PRAGMA writable_schema = ON",
        "UPDATE sqlite_schema SET sql = replace(sql, 'event_id', 'record_digest')"
        " WHERE name = 'entries_by_event'",
    )

    with pytest.raises(CorruptEventLogError, match="integrity check"):
        SqliteEventLog(path, "node-a")


def test_damaged_file_structure_is_reported(path):
    with SqliteEventLog(path, "node-a") as log:
        for n in range(50):
            log.append(make_event(n))
    data = bytearray(path.read_bytes())
    data[4096 * 2 : 4096 * 4] = bytes(4096 * 2)
    path.write_bytes(data)

    with pytest.raises((CorruptEventLogError, sqlite3.DatabaseError)):
        SqliteEventLog(path, "node-a")


CHILD = """
import os, sys
from test_event_log import make_entry, make_event
from edge_middleware.sync.sqlite_event_log import SqliteEventLog
log = SqliteEventLog(sys.argv[1], "node-a")
"""


def start_child(path, code):
    paths = os.pathsep.join([str(ROOT / "src"), str(ROOT / "tests/sync")])
    return subprocess.Popen(
        [sys.executable, "-c", CHILD + code, str(path)],
        env={**os.environ, "PYTHONPATH": paths},
        stdout=subprocess.PIPE,
        text=True,
    )


@pytest.mark.parametrize(
    ("operation", "last_statement"),
    [
        ("log.append(make_event('new'))", "COMMIT"),
        ("log.receive(make_entry(2, make_event(2, 'node-b')))", "COMMIT"),
        ("log.receive(make_entry(1, make_event(9, 'node-b')))", "COMMIT"),
        ("log.start_new_log()", "UPDATE entries"),
        ("log.start_new_log()", "UPDATE own_log"),
        ("log.start_new_log()", "COMMIT"),
    ],
)
def test_process_death_before_commit_leaves_the_old_state(path, operation, last_statement):
    with SqliteEventLog(path, "node-a") as log:
        for n in range(60):
            log.append(make_event(n))
        log.receive(make_entry(1, make_event(1, "node-b")))
        before = full_state(log)
    size = path.stat().st_size
    # A tiny page cache forces unfinished changes into the database file before COMMIT.
    child = start_child(
        path,
        "log._connection.execute('PRAGMA cache_size = 1')\n"
        "log._connection.set_trace_callback("
        f"lambda sql: os._exit(9) if sql.startswith({last_statement!r}) else None)\n{operation}",
    )
    child.communicate(timeout=30)

    assert child.returncode == 9
    assert Path(f"{path}-journal").exists()
    if operation == "log.start_new_log()" and last_statement != "UPDATE entries":
        assert path.stat().st_size > size  # half-finished pages really reached the file
    with SqliteEventLog(path, "node-a") as log:
        assert full_state(log) == before
        assert log.append(make_event("next")).sequence == 61


def test_process_death_after_start_new_log_leaves_the_new_state(path):
    with SqliteEventLog(path, "node-a") as log:
        entry = log.append(make_event(1))
    child = start_child(path, "print(log.start_new_log(), flush=True)\nos._exit(9)")
    new_log_id = child.communicate(timeout=30)[0].strip()

    with SqliteEventLog(path, "node-a") as log:
        assert log.log_id == new_log_id != entry.log_id
        assert log.summary() == {("node-a", new_log_id): LogCoverage(1)}
        assert log.receive(entry) is STORED


@pytest.mark.parametrize("acknowledged_before_kill", [1, 7, 40])
def test_every_acknowledged_entry_survives_a_kill_at_an_arbitrary_moment(
    path, acknowledged_before_kill
):
    child = start_child(
        path, "for n in range(10**6): print(log.append(make_event(n)).sequence, flush=True)"
    )
    lines = [child.stdout.readline() for _ in range(acknowledged_before_kill)]
    child.kill()
    lines += child.communicate(timeout=30)[0].splitlines()
    acknowledged = [int(line) for line in lines]

    with SqliteEventLog(path, "node-a") as log:
        held = [entry.sequence for entry in log.applicable_entries()]
    assert held[: len(acknowledged)] == acknowledged
    # At most the one append that was committed but not yet acknowledged.
    assert len(held) - len(acknowledged) in (0, 1)


@pytest.fixture
def rolled_back(path, tmp_path):
    """A backup taken at 7 entries and restored after peer B received 10."""
    backup = tmp_path / "backup.db"
    with SqliteEventLog(path, "node-a") as a:
        for n in range(1, 8):
            a.append(make_event(n))
    shutil.copy(path, backup)
    with SqliteEventLog(tmp_path / "b.db", "node-b") as b:
        with SqliteEventLog(path, "node-a") as a:
            old_log_id = a.log_id
            for n in range(8, 11):
                a.append(make_event(n))
            send_missing(a, b)
        shutil.copy(backup, path)
        yield path, old_log_id, b


def test_restored_backup_with_an_explicit_new_log(rolled_back, capsys):
    path, old_log_id, b = rolled_back
    main(["new-log", str(path), "--node-id", "node-a"])

    with SqliteEventLog(path, "node-a") as a:
        assert capsys.readouterr().out == f"old log_id: {old_log_id}\nnew log_id: {a.log_id}\n"
        decision = a.append(make_event("decision"))
        assert (decision.log_id, decision.sequence) == (a.log_id, 8)
        assert a.recover_if_rolled_back(b.summary()) is False

        assert send_missing(b, a) == [STORED] * 10
        assert send_missing(a, b) == [STORED] * 8
        assert decision in b.applicable_entries()
        old_events = [e.event for e in a.applicable_entries() if e.log_id == old_log_id]
        assert old_events == [make_event(n) for n in range(1, 11)]
        assert state(a) == state(b)
        assert a.quarantined_entries() == b.quarantined_entries() == ()


def test_rollback_recognized_from_a_peer_after_a_wrong_eighth_entry(rolled_back):
    path, old_log_id, b = rolled_back
    old_key = ("node-a", old_log_id)
    original = next(e for e in b.applicable_entries() if e.sequence == 8)

    with SqliteEventLog(path, "node-a") as a:
        wrong = a.append(make_event("decision"))
        assert (wrong.log_id, wrong.sequence) == (old_log_id, 8)
        # B already holds position 8, so nothing would ever tell B about the new decision.
        assert b.missing_for(a.summary()) == tuple(b.applicable_entries()[8:])

        assert a.recover_if_rolled_back(b.summary()) is True
        assert a.summary() == {("node-a", a.log_id): LogCoverage(8)}

        assert send_missing(b, a) == [STORED] * 10
        assert a.summary()[old_key] == LogCoverage(10)
        assert original in a.applicable_entries()
        assert a.quarantined_entries() == (wrong,)

        assert send_missing(a, b) == [STORED] * 8
        assert wrong.event in [e.event for e in b.applicable_entries()]
        assert state(a) == state(b)
        assert b.quarantined_entries() == ()


def test_rollback_is_not_recognized_once_the_lost_positions_are_reused(rolled_back):
    path, old_log_id, b = rolled_back
    with SqliteEventLog(path, "node-a") as a:
        for n in range(3):
            a.append(make_event(f"decision-{n}"))

        assert a.recover_if_rolled_back(b.summary()) is False
        assert a.summary() == b.summary()
        assert send_missing(a, b) == send_missing(b, a) == []
        assert a.applicable_entries() != b.applicable_entries()


def test_position_known_only_as_unconfirmed_leaves_a_permanent_gap_at_other_devices(path, tmp_path):
    backup = tmp_path / "backup.db"
    with SqliteEventLog(path, "node-a") as a:
        for n in range(1, 8):
            a.append(make_event(n))
    shutil.copy(path, backup)
    with (
        SqliteEventLog(tmp_path / "b.db", "node-b") as b,
        SqliteEventLog(tmp_path / "c.db", "node-c") as c,
    ):
        with SqliteEventLog(path, "node-a") as a:
            old_key = ("node-a", a.log_id)
            a.append(make_event(8))
            # The contact ends early: B receives only 1, 2, 3 and 8.
            for entry in a.missing_for({}):
                if entry.sequence in (1, 2, 3, 8):
                    b.receive(entry)
        shutil.copy(backup, path)

        with SqliteEventLog(path, "node-a") as a:
            assert a.recover_if_rolled_back(b.summary()) is True
            for _ in range(2):
                for sender, receiver in ((b, a), (a, b), (a, c), (b, c), (c, a)):
                    send_missing(sender, receiver)

            # A still has 4 to 7 on disk, but does not vouch for them, so nobody gets them.
            for log in (a, b, c):
                assert log.summary()[old_key] == LogCoverage(3, ((8, 8),))
                applicable = [entry.event for entry in log.applicable_entries()]
                assert make_event(8) not in applicable
                # Their events are not lost: the new log carries 1 to 7.
                assert all(make_event(n) in applicable for n in range(1, 8))


def test_command_does_not_create_a_missing_file(path, capsys):
    with pytest.raises(SystemExit):
        main(["new-log", str(path), "--node-id", "node-a"])

    assert "no event log" in capsys.readouterr().err
    assert not path.exists()
