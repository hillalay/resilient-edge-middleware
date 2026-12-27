"""Deterministic estimands over explicitly normalized, trusted collector evidence."""

import math
from collections.abc import Mapping, Sequence
from typing import Any


def timestamp(value: Any) -> int:
    """Relative monotonic milliseconds in one collector clock domain."""
    if type(value) is not int or value < 0:
        raise ValueError("timestamp must be a nonnegative integer in ms")
    return value


def ratio(numerator: int, denominator: int) -> float | None:
    if type(numerator) is not int or type(denominator) is not int:
        raise ValueError("counts must be integers")
    if not 0 <= numerator <= denominator:
        raise ValueError("invalid numerator/denominator")
    return numerator / denominator if denominator else None


def completion_metrics(
    offered: Mapping[str, int],
    attempts: Sequence[Mapping[str, Any]],
    acceptances: Sequence[Mapping[str, Any]],
    *,
    start_ms: int,
    end_ms: int,
) -> dict[str, Any]:
    """Count unique accepted logical tasks; failed/cancelled/unassigned stay offered.

    Acceptances must come from the authoritative acceptance collector, not a
    worker's COMPLETED observation. This helper checks evidence consistency;
    it does not issue ownership or verify quorum/signatures.
    """
    start, end = timestamp(start_ms), timestamp(end_ms)
    if end <= start:
        raise ValueError("invalid measurement window")
    if any(not isinstance(key, str) or not key.strip() for key in offered):
        raise ValueError("logical task identifiers required")
    for arrival in offered.values():
        timestamp(arrival)
    cohort = {key for key, arrival in offered.items() if start <= arrival < end}
    by_attempt: dict[tuple[str, str], Mapping[str, Any]] = {}
    starts: dict[str, int] = {}
    for attempt in attempts:
        identifier = attempt["execution_id"]
        task = attempt["task_id"]
        key = (task, identifier)
        if not isinstance(identifier, str) or not identifier.strip() or key in by_attempt:
            raise ValueError("duplicate or invalid execution_id")
        if task not in offered:
            raise ValueError("unknown attempt task")
        began = timestamp(attempt["started_ms"])
        if began < offered[task]:
            raise ValueError("execution precedes task arrival")
        if attempt["status"] not in {"running", "succeeded", "failed", "cancelled"}:
            raise ValueError("unknown attempt status")
        finished = attempt.get("finished_ms")
        if finished is not None and timestamp(finished) < began:
            raise ValueError("execution finishes before it starts")
        if attempt["status"] != "running" and finished is None:
            raise ValueError("terminal execution requires finish time")
        by_attempt[key] = attempt
        if task in cohort and start <= began < end:
            starts[task] = starts.get(task, 0) + 1
    events: dict[str, Mapping[str, Any]] = {}
    winners: dict[str, Mapping[str, Any]] = {}
    for acceptance in acceptances:
        identifier = acceptance["event_id"]
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError("acceptance event_id required")
        if identifier in events:
            if events[identifier] != acceptance:
                raise ValueError("conflicting acceptance event replay")
            continue
        events[identifier] = acceptance
        accepted_attempt = by_attempt.get((acceptance["task_id"], acceptance["execution_id"]))
        accepted = timestamp(acceptance["accepted_ms"])
        if (
            accepted_attempt is None
            or accepted_attempt["task_id"] != acceptance["task_id"]
            or accepted_attempt["status"] != "succeeded"
            or accepted < accepted_attempt["finished_ms"]
        ):
            raise ValueError("acceptance requires matching succeeded execution")
        task = acceptance["task_id"]
        if task in winners:
            raise ValueError("multiple authoritative acceptances for one logical task")
        winners[task] = acceptance
    completed = sorted(
        key for key in cohort if key in winners and winners[key]["accepted_ms"] <= end
    )
    duplicate_count = sum(max(0, count - 1) for count in starts.values())
    return {
        "offered_count": len(cohort),
        "completed_count": len(completed),
        "completed_task_ids": completed,
        "completion_ratio": ratio(len(completed), len(cohort)),
        "accepted_result_count": len(completed),
        "duplicate_execution_count": duplicate_count,
        "duplicate_execution_rate": ratio(duplicate_count, sum(starts.values())),
        "completion_latencies_ms": [
            winners[key]["accepted_ms"] - offered[key] for key in completed
        ],
        "throughput_tasks_per_second": len(completed) * 1000 / (end - start),
    }


def _identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"nonempty {name} required")
    return value


def input_readiness_metrics(
    initial_missing: Mapping[str, Sequence[str]],
    verified_blocks: Sequence[Mapping[str, Any]],
    *,
    task_targets: Mapping[str, str],
    start_ms: int,
    end_ms: int,
) -> dict[str, Any]:
    """Freeze initially missing logical inputs; count only fully verified blocks.

    Hashes identify required content-addressed blocks. A collector marks a
    block verified only after the existing content-manifest integrity check.
    task_targets freezes the receiving node of each task at contact start.
    Useful bytes are counted once per (node_id, block_hash).
    """
    start, end = timestamp(start_ms), timestamp(end_ms)
    if end <= start:
        raise ValueError("invalid contact window")
    cohort: dict[str, set[tuple[str, str]]] = {}
    for task, values in initial_missing.items():
        node = _identifier(task_targets.get(task), "target node_id")
        if len(values) != len(set(values)):
            raise ValueError("duplicate required block")
        for digest in values:
            _hash(digest)
        if values:
            cohort[task] = {(node, digest) for digest in values}
    required = {key for keys in cohort.values() for key in keys}
    seen: set[tuple[str, str]] = set()
    sizes: dict[str, int] = {}
    useful = redundant = wire = 0
    for block in verified_blocks:
        digest = block["block_hash"]
        _hash(digest)
        key = (_identifier(block.get("node_id"), "receiving node_id"), digest)
        began, verified = timestamp(block["started_ms"]), timestamp(block["verified_ms"])
        if verified < began:
            raise ValueError("verification precedes transfer")
        size = block["received_bytes"]
        full_size = block["block_size_bytes"]
        if type(full_size) is not int or full_size <= 0:
            raise ValueError("block size must be positive")
        if type(size) is not int or not 0 <= size <= full_size:
            raise ValueError("invalid byte counts")
        if type(block["hash_valid"]) is not bool:
            raise ValueError("hash verification must be boolean")
        if began < start or verified > end:
            continue
        wire += size
        if sizes.setdefault(digest, full_size) != full_size:
            raise ValueError("same content hash has conflicting sizes")
        if not block["hash_valid"] or size != full_size or key not in required or key in seen:
            redundant += size
            continue
        seen.add(key)
        useful += size
    ready = sorted(task for task, keys in cohort.items() if keys <= seen)
    return {
        "initial_missing_task_count": len(cohort),
        "newly_ready_task_count": len(ready),
        "ready_task_ids": ready,
        "input_readiness_ratio": ratio(len(ready), len(cohort)),
        "useful_bytes": useful,
        "redundant_or_unusable_bytes": redundant,
        "observed_transfer_bytes": wire,
        "ready_tasks_per_transferred_mib": len(ready) * 1024**2 / wire if wire else None,
    }


def secure_latency(record: Mapping[str, Any]) -> int | None:
    """Actual secure application-data milestone, including authentication/revocation."""
    for key in ("pair_id", "peer_id"):
        _identifier(record.get(key), key)
    mode = record.get("mode")
    if mode not in ("full", "resumption"):
        raise ValueError("invalid handshake mode")
    if mode == "full" and record["status"] == "fallback_full":
        raise ValueError("only resumption can fall back to full")
    started = timestamp(record["request_ms"])
    ended = record.get("secure_data_ms")
    deadline = timestamp(record["cutoff_ms"])
    if deadline <= started:
        raise ValueError("invalid reconnection cutoff")
    if record["status"] not in {"success", "failed", "timeout", "fallback_full"}:
        raise ValueError("invalid reconnection status")
    if ended is not None and timestamp(ended) < started:
        raise ValueError("negative reconnection latency")
    if record["status"] in {"failed", "timeout"}:
        if ended is not None:
            raise ValueError("failed reconnection cannot have a secure-data milestone")
        return None
    if ended is None or ended > deadline:
        raise ValueError("success requires secure data before cutoff")
    if not all(record.get(key) is True for key in ("identity_verified", "revocation_checked")):
        raise ValueError("security controls must remain enabled")
    if record.get("early_data") is not False:
        raise ValueError("0-RTT is outside the matched resumption estimand")
    if mode == "resumption" and record["status"] == "success":
        if not all(record.get(key) is True for key in ("session_valid", "ticket_valid")):
            raise ValueError("resumption requires a valid session and ticket")
    return ended - started


def paired_latency_difference(full: Mapping[str, Any], resumed: Mapping[str, Any]) -> int | None:
    """Positive means resumption was faster; fallback is a separate outcome."""
    if full.get("mode") != "full" or resumed.get("mode") != "resumption":
        raise ValueError("full/resumption pairing required")
    a, b = secure_latency(full), secure_latency(resumed)
    for key in ("pair_id", "peer_id", "security_configuration", "network_trace_fingerprint"):
        if not full.get(key) or full[key] != resumed.get(key):
            raise ValueError(f"mismatched {key}")
    if full["cutoff_ms"] - full["request_ms"] != resumed["cutoff_ms"] - resumed["request_ms"]:
        raise ValueError("mismatched reconnection budgets")
    if a is None or b is None or resumed["status"] == "fallback_full":
        return None
    return a - b


def _hash(value: Any) -> None:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(c not in "0123456789abcdef" for c in value)
    ):
        raise ValueError("lowercase SHA-256 required")


def finite_number(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("finite number required")
    return float(value)
