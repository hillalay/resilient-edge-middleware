"""Durable event log in one SQLite file, and the command that follows a restored backup.

After restoring an older copy of the file, run:

    python -m edge_middleware.sync.sqlite_event_log new-log FILE --node-id NODE
"""

import argparse
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from itertools import groupby
from os import PathLike
from pathlib import Path
from threading import Lock
from types import TracebackType
from typing import Any, Self
from uuid import uuid4

from edge_middleware.models._observation_validation import validate_identifier
from edge_middleware.models.authority_event import AuthorityEvent
from edge_middleware.models.authority_event_wire import authority_event_from_json
from edge_middleware.models.log_entry import LogCoverage, LogEntry
from edge_middleware.models.record_digest import canonical_json, record_digest
from edge_middleware.sync.event_log import (
    NOTHING_HELD,
    ROLLED_BACK_MESSAGE,
    EventLog,
    LogKey,
    ReceiveOutcome,
    coverage_of,
)

type _Row = tuple[Any, ...]

_SCHEMA_VERSION = 1
_SYNCHRONOUS_EXTRA = 3

_COLUMNS = "issuer_node_id, log_id, sequence, event_id, record_digest, event_json"
_COLUMN_TYPES = """
    issuer_node_id TEXT NOT NULL,
    log_id TEXT NOT NULL,
    sequence INTEGER NOT NULL CHECK (sequence >= 1),
    event_id TEXT NOT NULL,
    record_digest TEXT NOT NULL,
    event_json TEXT NOT NULL"""
_SCHEMA = (
    """CREATE TABLE own_log (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    node_id TEXT NOT NULL,
    log_id TEXT NOT NULL
) STRICT""",
    f"""CREATE TABLE entries ({_COLUMN_TYPES},
    PRIMARY KEY (issuer_node_id, log_id, sequence),
    UNIQUE (issuer_node_id, log_id, event_id)
) STRICT""",
    "CREATE INDEX entries_by_event ON entries (issuer_node_id, event_id)",
    f"""CREATE TABLE unconfirmed ({_COLUMN_TYPES},
    PRIMARY KEY (issuer_node_id, log_id, sequence)
) STRICT""",
    f"""CREATE TABLE quarantine (
    arrival INTEGER PRIMARY KEY,{_COLUMN_TYPES},
    UNIQUE (issuer_node_id, log_id, sequence, record_digest)
) STRICT""",
    f"PRAGMA user_version = {_SCHEMA_VERSION}",
)
_AT_POSITION = "issuer_node_id = ? AND log_id = ? AND sequence = ?"


class CorruptEventLogError(RuntimeError):
    """The file holds content that this log could not have written."""


class SqliteEventLog(EventLog):
    """Event log that survives restarts and power loss.

    append() and receive() return only after the change is on disk. This relies on the
    disk honoring sync requests, which some USB sticks and memory cards do not. Copy the
    file only while the log is closed. All state is read from the file, never cached.
    """

    def __init__(self, path: str | PathLike[str], node_id: str) -> None:
        """Open the file, creating it if absent, and verify every stored entry.

        Raise ValueError if the file belongs to another device or is not an event log, and
        CorruptEventLogError if stored content fails verification.
        """
        validate_identifier(node_id, "node_id")
        self._node_id = node_id
        self._lock = Lock()
        self._connection = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        try:
            self._configure()
            with self._transaction():
                self._create_or_check_owner()
                self._verify_content()
        except BaseException:
            self._connection.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def node_id(self) -> str:
        return self._node_id

    @property
    def log_id(self) -> str:
        with self._transaction():
            return self._own_key()[1]

    def append(self, event: AuthorityEvent) -> LogEntry:
        if type(event) is not AuthorityEvent:
            raise TypeError("event must be an AuthorityEvent")
        if event.issuer_node_id != self._node_id:
            raise ValueError("only this device's own events can be appended")
        digest = record_digest(event)
        with self._transaction():
            if self._known_digest(self._node_id, event.event_id) not in (None, digest):
                raise ValueError("event_id is already recorded with different content")
            own_key = self._own_key()
            recorded = self._fetch(
                f"SELECT {_COLUMNS} FROM entries"
                " WHERE issuer_node_id = ? AND log_id = ? AND event_id = ?",
                (*own_key, event.event_id),
            )
            if recorded is not None:
                return _entry(recorded)
            entry = LogEntry(*own_key, self._own_length() + 1, digest, event)
            self._insert("entries", entry)
            return entry

    def receive(self, entry: LogEntry) -> ReceiveOutcome:
        if type(entry) is not LogEntry:
            raise TypeError("entry must be a LogEntry")
        key = (entry.issuer_node_id, entry.log_id)
        position = (*key, entry.sequence)
        event_id = entry.event.event_id
        with self._transaction():
            held = self._fetch(f"SELECT record_digest FROM entries WHERE {_AT_POSITION}", position)
            if held is not None and held[0] == entry.record_digest:
                return ReceiveOutcome.DUPLICATE
            if (
                held is not None
                or self._known_digest(entry.issuer_node_id, event_id)
                not in (None, entry.record_digest)
                or self._fetch(
                    "SELECT 1 FROM entries"
                    " WHERE issuer_node_id = ? AND log_id = ? AND event_id = ?",
                    (*key, event_id),
                )
                or key == self._own_key()
            ):
                self._insert("quarantine", entry)
                return ReceiveOutcome.CONFLICT
            unconfirmed = self._fetch(
                f"SELECT {_COLUMNS} FROM unconfirmed WHERE {_AT_POSITION}", position
            )
            if unconfirmed is not None:
                own_entry = _entry(unconfirmed)
                if own_entry != entry:
                    self._insert("quarantine", own_entry)
                self._connection.execute(f"DELETE FROM unconfirmed WHERE {_AT_POSITION}", position)
            self._connection.execute(
                f"DELETE FROM quarantine WHERE {_AT_POSITION} AND record_digest = ?",
                (*position, entry.record_digest),
            )
            self._insert("entries", entry)
            return ReceiveOutcome.STORED

    def start_new_log(self) -> str:
        with self._transaction():
            return self._start_new_log()

    def recover_if_rolled_back(self, peer_summary: Mapping[LogKey, LogCoverage]) -> bool:
        with self._transaction():
            if not self._is_behind(peer_summary):
                return False
            self._start_new_log()
            return True

    def summary(self) -> dict[LogKey, LogCoverage]:
        with self._transaction():
            rows = self._connection.execute(
                "SELECT issuer_node_id, log_id, sequence FROM entries"
                " ORDER BY issuer_node_id, log_id"
            )
            return {
                key: coverage_of(row[2] for row in log_rows)
                for key, log_rows in groupby(rows, key=_log_key)
            }

    def missing_for(self, peer_summary: Mapping[LogKey, LogCoverage]) -> tuple[LogEntry, ...]:
        with self._transaction():
            if self._is_behind(peer_summary):
                raise ValueError(ROLLED_BACK_MESSAGE)
            return tuple(
                _entry(row)
                for row in self._held_rows()
                if not peer_summary.get(_log_key(row), NOTHING_HELD).covers(row[2])
            )

    def applicable_entries(self) -> tuple[LogEntry, ...]:
        with self._transaction():
            entries = []
            for _, log_rows in groupby(self._held_rows(), key=_log_key):
                for expected, row in enumerate(log_rows, start=1):
                    if row[2] != expected:
                        break
                    entries.append(_entry(row))
            return tuple(entries)

    def quarantined_entries(self) -> tuple[LogEntry, ...]:
        with self._transaction():
            rows = self._connection.execute(f"SELECT {_COLUMNS} FROM quarantine ORDER BY arrival")
            return tuple(_entry(row) for row in rows)

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """Commit on success and undo everything on any error."""
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield
                self._connection.execute("COMMIT")
            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise

    def _configure(self) -> None:
        # EXTRA also syncs the directory after the journal is deleted. With FULL, the last
        # commit in this journal mode can be undone by a power loss. WAL would be durable
        # too, but it keeps recent commits in a second file that a file copy can miss.
        self._connection.execute("PRAGMA synchronous = EXTRA")
        synchronous = self._fetch("PRAGMA synchronous")
        journal_mode = self._fetch("PRAGMA journal_mode")
        if synchronous != (_SYNCHRONOUS_EXTRA,) or journal_mode != ("delete",):
            raise ValueError(
                "event log needs a file with journal_mode=DELETE and synchronous=EXTRA,"
                f" got {journal_mode} and {synchronous}"
            )

    def _create_or_check_owner(self) -> None:
        version = self._fetch("PRAGMA user_version")
        if version == (0,) and self._fetch("SELECT 1 FROM sqlite_schema") is None:
            for statement in _SCHEMA:
                self._connection.execute(statement)
            self._connection.execute(
                "INSERT INTO own_log VALUES (1, ?, ?)", (self._node_id, str(uuid4()))
            )
        elif version != (_SCHEMA_VERSION,):
            raise ValueError("file is not an event log of a supported version")
        owner = self._fetch("SELECT node_id FROM own_log")
        if owner is None:
            raise CorruptEventLogError("the log has lost its own identity")
        if owner != (self._node_id,):
            raise ValueError(f"event log belongs to node {owner[0]!r}, not {self._node_id!r}")

    def _verify_content(self) -> None:
        # A damaged index could hide a stored row, so the file structure is checked as well.
        problem = self._fetch("PRAGMA integrity_check")
        if problem != ("ok",):
            raise CorruptEventLogError(f"SQLite integrity check failed: {problem}")
        for table in ("entries", "unconfirmed", "quarantine"):
            for row in self._connection.execute(f"SELECT {_COLUMNS} FROM {table}"):
                _entry(row)
        count = self._fetch(
            "SELECT COUNT(*) FROM entries WHERE issuer_node_id = ? AND log_id = ?", self._own_key()
        )
        if count != (self._own_length(),):
            raise CorruptEventLogError("this device's current log has a gap")

    def _fetch(self, sql: str, parameters: Sequence[object] = ()) -> _Row | None:
        row: _Row | None = self._connection.execute(sql, parameters).fetchone()
        return row

    def _own_key(self) -> LogKey:
        row = self._fetch("SELECT log_id FROM own_log")
        if row is None:
            raise CorruptEventLogError("the log has lost its own identity")
        return self._node_id, row[0]

    def _own_length(self) -> int:
        """Last position of the current log, which never has gaps."""
        row = self._fetch(
            "SELECT COALESCE(MAX(sequence), 0) FROM entries WHERE issuer_node_id = ? AND log_id = ?",
            self._own_key(),
        )
        assert row is not None
        length: int = row[0]
        return length

    def _known_digest(self, issuer_node_id: str, event_id: str) -> str | None:
        """Held content of an event, whichever log it came from."""
        row = self._fetch(
            "SELECT record_digest FROM entries WHERE issuer_node_id = ? AND event_id = ?",
            (issuer_node_id, event_id),
        )
        return None if row is None else row[0]

    def _held_rows(self) -> Iterator[_Row]:
        return self._connection.execute(
            f"SELECT {_COLUMNS} FROM entries ORDER BY issuer_node_id, log_id, sequence"
        )

    def _insert(self, table: str, entry: LogEntry) -> None:
        # Only quarantine may see the same entry twice; elsewhere a repeat must fail.
        repeat = (
            " ON CONFLICT (issuer_node_id, log_id, sequence, record_digest) DO NOTHING"
            if table == "quarantine"
            else ""
        )
        self._connection.execute(
            f"INSERT INTO {table} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?){repeat}",
            (
                entry.issuer_node_id,
                entry.log_id,
                entry.sequence,
                entry.event.event_id,
                entry.record_digest,
                canonical_json(entry.event),
            ),
        )

    def _is_behind(self, peer_summary: Mapping[LogKey, LogCoverage]) -> bool:
        peer_last = peer_summary.get(self._own_key(), NOTHING_HELD).last_sequence
        return peer_last > self._own_length()

    def _start_new_log(self) -> str:
        old_key = self._own_key()
        new_log_id = str(uuid4())
        self._connection.execute(
            f"INSERT INTO unconfirmed ({_COLUMNS}) SELECT {_COLUMNS} FROM entries"
            " WHERE issuer_node_id = ? AND log_id = ?",
            old_key,
        )
        # The held rows become the new log; their positions and events stay the same.
        self._connection.execute(
            "UPDATE entries SET log_id = ? WHERE issuer_node_id = ? AND log_id = ?",
            (new_log_id, *old_key),
        )
        self._connection.execute("UPDATE own_log SET log_id = ?", (new_log_id,))
        return new_log_id


def _log_key(row: _Row) -> LogKey:
    return row[0], row[1]


def _entry(row: _Row) -> LogEntry:
    """Rebuild and verify a stored entry."""
    issuer_node_id, log_id, sequence, event_id, digest, event_json = row
    try:
        event = authority_event_from_json(event_json)
        entry = LogEntry(issuer_node_id, log_id, sequence, digest, event)
        if event.event_id != event_id:
            raise ValueError("event_id column does not match the event")
    except (TypeError, ValueError) as error:
        raise CorruptEventLogError(
            f"stored entry {issuer_node_id!r}/{log_id!r}/{sequence} is corrupt: {error}"
        ) from error
    return entry


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    new_log = commands.add_parser("new-log", help="continue safely after restoring a backup")
    new_log.add_argument("file", type=Path)
    new_log.add_argument("--node-id", required=True)
    options = parser.parse_args(arguments)
    if not options.file.is_file():
        parser.error(f"no event log at {options.file}")
    with SqliteEventLog(options.file, options.node_id) as log:
        old_log_id = log.log_id
        print(f"old log_id: {old_log_id}\nnew log_id: {log.start_new_log()}")


if __name__ == "__main__":
    main()
