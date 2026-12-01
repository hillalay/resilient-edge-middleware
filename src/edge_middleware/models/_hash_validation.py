"""Shared structural validation for SHA-256 hex digests."""

import re


def normalize_sha256(value: str | None, name: str, *, allow_none: bool = False) -> str | None:
    if allow_none and value is None:
        return None
    if type(value) is not str:
        expected_type = "a string or None" if allow_none else "a string"
        raise TypeError(f"{name} must be {expected_type}")
    if re.fullmatch(r"[0-9a-fA-F]{64}", value) is None:
        raise ValueError(f"{name} must contain 64 SHA-256 hex digits")
    return value.lower()
