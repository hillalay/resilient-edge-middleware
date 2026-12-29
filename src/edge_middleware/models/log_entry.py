"""Numbered authority events and the ranges of them that a device holds."""

from collections.abc import Sequence
from dataclasses import dataclass

from edge_middleware.models._hash_validation import normalize_sha256
from edge_middleware.models._observation_validation import (
    validate_identifier,
    validate_nonnegative_int,
)
from edge_middleware.models.authority_event import AuthorityEvent
from edge_middleware.models.record_digest import MAX_EXACT_INTEGER, record_digest


def _validate_sequence(value: int, name: str) -> None:
    validate_nonnegative_int(value, name)
    if not 1 <= value <= MAX_EXACT_INTEGER:
        raise ValueError(f"{name} must be between 1 and 2^53 - 1")


@dataclass(frozen=True, slots=True)
class LogEntry:
    """An authority event at a position in one log of the device that issued it.

    log_id names the log itself. It survives a normal restart and changes only when the
    log is lost or rolled back, unlike source_incarnation_id, which changes on every restart.
    A matching record_digest shows intact content. It does not prove who sent the entry.
    """

    issuer_node_id: str
    log_id: str
    sequence: int
    record_digest: str
    event: AuthorityEvent

    def __post_init__(self) -> None:
        validate_identifier(self.issuer_node_id, "issuer_node_id")
        validate_identifier(self.log_id, "log_id")
        _validate_sequence(self.sequence, "sequence")
        object.__setattr__(
            self, "record_digest", normalize_sha256(self.record_digest, "record_digest")
        )
        if type(self.event) is not AuthorityEvent:
            raise TypeError("event must be an AuthorityEvent")
        if self.issuer_node_id != self.event.issuer_node_id:
            raise ValueError("issuer_node_id must match the event's issuer_node_id")
        if self.record_digest != record_digest(self.event):
            raise ValueError("record_digest must match the event's content")


@dataclass(frozen=True, slots=True)
class LogCoverage:
    """Positions held in one log: 1 to contiguous_through, plus separate later ranges.

    Ranges are inclusive (first, last) pairs in ascending order. Each starts at least one
    missing position after the previous part, so equal holdings always compare equal.
    """

    contiguous_through: int
    extra_ranges: Sequence[tuple[int, int]] = ()

    def __post_init__(self) -> None:
        validate_nonnegative_int(self.contiguous_through, "contiguous_through")
        if self.contiguous_through > MAX_EXACT_INTEGER:
            raise ValueError("contiguous_through must be at most 2^53 - 1")
        if not isinstance(self.extra_ranges, Sequence) or isinstance(
            self.extra_ranges, (str, bytes, bytearray, memoryview)
        ):
            raise TypeError("extra_ranges must be a sequence of (first, last) pairs")
        ranges = tuple(self.extra_ranges)
        previous_last = self.contiguous_through
        for pair in ranges:
            if type(pair) is not tuple or len(pair) != 2:
                raise TypeError("extra_ranges must contain (first, last) tuples")
            first, last = pair
            _validate_sequence(first, "extra_ranges first")
            _validate_sequence(last, "extra_ranges last")
            if first > last:
                raise ValueError("extra_ranges first must not exceed last")
            if first < previous_last + 2:
                raise ValueError("extra_ranges must be ascending and separated by a gap")
            previous_last = last
        object.__setattr__(self, "extra_ranges", ranges)

    @property
    def last_sequence(self) -> int:
        """The highest held position, or 0 when nothing is held."""
        return self.extra_ranges[-1][1] if self.extra_ranges else self.contiguous_through

    def covers(self, sequence: int) -> bool:
        return 1 <= sequence <= self.contiguous_through or any(
            first <= sequence <= last for first, last in self.extra_ranges
        )
