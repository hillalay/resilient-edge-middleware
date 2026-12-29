"""Append-only authority event log: the shared interface and an in-memory version."""

from collections.abc import Iterable, Mapping
from enum import StrEnum
from threading import Lock
from typing import Protocol
from uuid import uuid4

from edge_middleware.models._observation_validation import validate_identifier
from edge_middleware.models.authority_event import AuthorityEvent
from edge_middleware.models.log_entry import LogCoverage, LogEntry
from edge_middleware.models.record_digest import record_digest

# (issuer_node_id, log_id)
type LogKey = tuple[str, str]


class ReceiveOutcome(StrEnum):
    """What the log did with an entry that arrived from another device."""

    STORED = "stored"
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"


class EventLog(Protocol):
    """One device's own log together with the entries it holds from other logs.

    Each device numbers only its own events. There is no shared order across devices,
    and wall time is never used for ordering.
    """

    @property
    def node_id(self) -> str:
        """The device that writes to this log."""
        ...

    @property
    def log_id(self) -> str:
        """The random identity of the device's current log."""
        ...

    def append(self, event: AuthorityEvent) -> LogEntry:
        """Record this device's own event at the next position.

        An event already in the current log keeps its position and returns that entry.
        Raise ValueError for another device's event, or for a known event_id with
        different content.
        """
        ...

    def receive(self, entry: LogEntry) -> ReceiveOutcome:
        """Store an entry from another device, or quarantine it if it conflicts.

        A conflicting entry never replaces a held one and does not count as held. An
        unknown entry in this device's current log is a conflict, since only this device
        writes there.
        """
        ...

    def summary(self) -> dict[LogKey, LogCoverage]:
        """Return the held positions of every log with at least one held entry."""
        ...

    def missing_for(self, peer_summary: Mapping[LogKey, LogCoverage]) -> tuple[LogEntry, ...]:
        """Return held entries the peer lacks, in sequence order within each log.

        This includes entries that were received from other devices.
        """
        ...

    def applicable_entries(self) -> tuple[LogEntry, ...]:
        """Return the entries before the first gap of each log.

        Order is guaranteed only within one log. The relative order of entries from
        different logs has no meaning. An event held under two log_ids appears twice, so
        consumers deduplicate by (issuer_node_id, event_id). Being applicable does not
        make an event authorized.
        """
        ...

    def quarantined_entries(self) -> tuple[LogEntry, ...]:
        """Return each distinct conflicting entry once, in order of arrival."""
        ...


class InMemoryEventLog(EventLog):
    """Event log kept only in process memory. NOT DURABLE: a restart loses every entry.

    Each instance therefore starts a new log_id. Reusing the old one would hand out
    positions that other devices may already hold with different events.
    """

    def __init__(self, node_id: str) -> None:
        validate_identifier(node_id, "node_id")
        self._node_id = node_id
        self._log_id = str(uuid4())
        self._entries: dict[LogKey, dict[int, LogEntry]] = {}
        # Held content of each (issuer_node_id, event_id), whichever log it came from.
        self._event_digests: dict[tuple[str, str], str] = {}
        self._event_sequences: dict[tuple[LogKey, str], int] = {}
        # A dict keeps arrival order and drops repeats of the same entry.
        self._quarantine: dict[LogEntry, None] = {}
        self._lock = Lock()

    @property
    def node_id(self) -> str:
        return self._node_id

    @property
    def log_id(self) -> str:
        return self._log_id

    def append(self, event: AuthorityEvent) -> LogEntry:
        if type(event) is not AuthorityEvent:
            raise TypeError("event must be an AuthorityEvent")
        if event.issuer_node_id != self._node_id:
            raise ValueError("only this device's own events can be appended")
        digest = record_digest(event)
        own_key = (self._node_id, self._log_id)
        with self._lock:
            if self._event_digests.get((self._node_id, event.event_id), digest) != digest:
                raise ValueError("event_id is already recorded with different content")
            own_entries = self._entries.get(own_key, {})
            sequence = self._event_sequences.get((own_key, event.event_id))
            if sequence is not None:
                return own_entries[sequence]
            # receive() never stores into this log, so it has no gaps.
            entry = LogEntry(*own_key, len(own_entries) + 1, digest, event)
            self._store_locked(entry)
            return entry

    def receive(self, entry: LogEntry) -> ReceiveOutcome:
        if type(entry) is not LogEntry:
            raise TypeError("entry must be a LogEntry")
        key = (entry.issuer_node_id, entry.log_id)
        event_id = entry.event.event_id
        with self._lock:
            held = self._entries.get(key, {}).get(entry.sequence)
            if held is not None and held.record_digest == entry.record_digest:
                return ReceiveOutcome.DUPLICATE
            known_digest = self._event_digests.get((entry.issuer_node_id, event_id))
            if (
                held is not None
                or known_digest not in (None, entry.record_digest)
                or (key, event_id) in self._event_sequences
                or key == (self._node_id, self._log_id)
            ):
                self._quarantine[entry] = None
                return ReceiveOutcome.CONFLICT
            self._store_locked(entry)
            return ReceiveOutcome.STORED

    def summary(self) -> dict[LogKey, LogCoverage]:
        with self._lock:
            return {key: _coverage(entries) for key, entries in self._entries.items()}

    def missing_for(self, peer_summary: Mapping[LogKey, LogCoverage]) -> tuple[LogEntry, ...]:
        nothing = LogCoverage(0)
        with self._lock:
            return tuple(
                entries[sequence]
                for key, entries in sorted(self._entries.items())
                for sequence in sorted(entries)
                if not peer_summary.get(key, nothing).covers(sequence)
            )

    def applicable_entries(self) -> tuple[LogEntry, ...]:
        with self._lock:
            return tuple(
                entries[sequence]
                for _, entries in sorted(self._entries.items())
                for sequence in range(1, _coverage(entries).contiguous_through + 1)
            )

    def quarantined_entries(self) -> tuple[LogEntry, ...]:
        with self._lock:
            return tuple(self._quarantine)

    def _store_locked(self, entry: LogEntry) -> None:
        key = (entry.issuer_node_id, entry.log_id)
        event_id = entry.event.event_id
        self._entries.setdefault(key, {})[entry.sequence] = entry
        self._event_digests[entry.issuer_node_id, event_id] = entry.record_digest
        self._event_sequences[key, event_id] = entry.sequence


def _coverage(sequences: Iterable[int]) -> LogCoverage:
    contiguous_through = 0
    ranges: list[tuple[int, int]] = []
    for sequence in sorted(sequences):
        if sequence == contiguous_through + 1:
            contiguous_through = sequence
        elif ranges and sequence == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], sequence)
        else:
            ranges.append((sequence, sequence))
    return LogCoverage(contiguous_through, ranges)
