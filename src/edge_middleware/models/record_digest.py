"""Wire form of model records and the SHA-256 digest of its RFC 8785 bytes."""

import json
from dataclasses import fields, is_dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256

from edge_middleware.models._observation_validation import as_utc
from edge_middleware.models.ownership import CriticalAuthorizationRef, RoutineClaimRef

# RFC 8785 numbers are IEEE 754 doubles; larger integers may be rounded by other readers.
MAX_EXACT_INTEGER = 2**53 - 1

# The wire carries the reference type as a tag that the Python classes do not store.
REFERENCE_KINDS = {
    RoutineClaimRef: "routine_claim",
    CriticalAuthorizationRef: "critical_authorization",
}


def to_wire(value: object) -> object:
    """Convert a record or field value to the JSON values defined by the v1 schemas."""
    if isinstance(value, StrEnum):
        return value.value
    if value is None or type(value) in (str, bool):
        return value
    if type(value) is int:
        if abs(value) > MAX_EXACT_INTEGER:
            raise ValueError("integers must be within ±(2^53 - 1) to have an exact JSON form")
        return value
    if type(value) is datetime:
        return as_utc(value, "datetime").isoformat().removesuffix("+00:00") + "Z"
    if isinstance(value, frozenset):
        return [to_wire(item) for item in sorted(value)]
    if isinstance(value, tuple):
        return [to_wire(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        wire = {field.name: to_wire(getattr(value, field.name)) for field in fields(value)}
        if isinstance(value, (RoutineClaimRef, CriticalAuthorizationRef)):
            wire["kind"] = REFERENCE_KINDS[type(value)]
        return wire
    raise TypeError(f"{type(value).__name__} has no canonical wire form")


def canonical_json(record: object) -> str:
    """Return a record's RFC 8785 canonical JSON text."""
    if not is_dataclass(record) or isinstance(record, type):
        raise TypeError("record must be a model record")
    # Standard json matches RFC 8785 here only because wire values contain no floats and
    # field names are ASCII, so code point order equals the required UTF-16 key order.
    return json.dumps(
        to_wire(record), ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )


def record_digest(record: object) -> str:
    """Return the lowercase SHA-256 hex digest of a record's RFC 8785 canonical JSON.

    The digest identifies content. It does not order records or prove who sent them.
    """
    return sha256(canonical_json(record).encode("utf-8")).hexdigest()
