"""Shared structural checks for Phase 4 observation records."""

from datetime import UTC, datetime
import re


# Match Python's original str.strip() whitespace set in both v1 regex engines.
_IDENTIFIER_CHARACTER = re.compile(
    r"[^\u0009-\u000D\u001C-\u0020\u0085\u00A0\u1680\u2000-\u200A"
    r"\u2028-\u2029\u202F\u205F\u3000]"
)


def validate_identifier(value: str, name: str) -> None:
    if type(value) is not str:
        raise TypeError(f"{name} must be a string")
    if _IDENTIFIER_CHARACTER.search(value) is None:
        raise ValueError(f"{name} must not be blank")


def validate_nonnegative_int(value: int, name: str) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an int")
    if value < 0:
        raise ValueError(f"{name} must be non-negative")


def as_utc(value: datetime, name: str) -> datetime:
    if type(value) is not datetime:
        raise TypeError(f"{name} must be a datetime")
    if value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    try:
        return value.astimezone(UTC)
    except OverflowError as error:
        raise ValueError(f"{name} is outside the supported UTC range") from error
