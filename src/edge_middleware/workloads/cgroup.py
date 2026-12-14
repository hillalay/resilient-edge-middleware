"""Read actual Linux cgroup quotas and counters (v1 and v2)."""

import os
from pathlib import Path
from typing import Any


def _integer(path: Path) -> int | None:
    if not path.exists():
        return None
    value = path.read_text().strip()
    return None if value == "max" else int(value)


def _pairs(path: Path) -> dict[str, int]:
    if not path.exists():
        return {}
    return {
        key: int(value) for key, value in (line.split() for line in path.read_text().splitlines())
    }


def _affinity_count() -> int:
    affinity = getattr(os, "sched_getaffinity", None)
    if affinity is None:
        raise RuntimeError("Linux CPU affinity is required to verify effective limits")
    return len(affinity(0))


def snapshot(root: Path = Path("/sys/fs/cgroup")) -> dict[str, Any]:
    """Docker uses a private cgroup namespace: the mount root is this container.

    For cgroup v1 Docker mounts each controller separately. Missing counters
    remain None, never zero or a claim of successful resource verification.
    """
    root = Path(root)
    if (root / "cgroup.controllers").exists():
        cpu_max_values = (root / "cpu.max").read_text().split()
        quota = (
            None if cpu_max_values[0] == "max" else int(cpu_max_values[0]) / int(cpu_max_values[1])
        )
        stat = _pairs(root / "cpu.stat")
        events = _pairs(root / "memory.events")
        return {
            "version": 2,
            "quota_cpus": quota,
            "effective_cpus": min(quota, _affinity_count()) if quota else None,
            "memory_limit_bytes": _integer(root / "memory.max"),
            "memory_current_bytes": _integer(root / "memory.current"),
            "memory_peak_bytes": _integer(root / "memory.peak"),
            "swap_limit_bytes": _integer(root / "memory.swap.max"),
            "cpu_usage_seconds": stat["usage_usec"] / 1e6 if "usage_usec" in stat else None,
            "throttled_seconds": stat.get("throttled_usec", 0) / 1e6,
            "throttled_periods": stat.get("nr_throttled", 0),
            "oom_kill": events.get("oom_kill"),
            "oom": events.get("oom"),
        }
    cpu = root / "cpu"
    if not cpu.exists():
        cpu = root / "cpu,cpuacct"
    memory = root / "memory"
    quota_value = _integer(cpu / "cpu.cfs_quota_us")
    period = _integer(cpu / "cpu.cfs_period_us")
    quota = quota_value / period if quota_value and quota_value > 0 and period else None
    stat = _pairs(cpu / "cpu.stat")
    usage = _integer(cpu / "cpuacct.usage")
    if usage is None:
        usage = _integer(root / "cpuacct" / "cpuacct.usage")
    events = _pairs(memory / "memory.oom_control")
    return {
        "version": 1,
        "quota_cpus": quota,
        "effective_cpus": min(quota, _affinity_count()) if quota else None,
        "memory_limit_bytes": _integer(memory / "memory.limit_in_bytes"),
        "memory_current_bytes": _integer(memory / "memory.usage_in_bytes"),
        "memory_peak_bytes": _integer(memory / "memory.max_usage_in_bytes"),
        "swap_limit_bytes": _integer(memory / "memory.memsw.limit_in_bytes"),
        "cpu_usage_seconds": usage / 1e9 if usage is not None else None,
        "throttled_seconds": stat.get("throttled_time", 0) / 1e9,
        "throttled_periods": stat.get("nr_throttled", 0),
        "oom_kill": events.get("oom_kill"),
        "oom": _integer(memory / "memory.failcnt"),
    }


def verify_limits(measured: dict[str, Any], profile: dict[str, int]) -> None:
    expected_cpu = profile["cpu_millicores"] / 1000
    expected_memory = profile["memory_mib"] * 1024**2
    if measured["quota_cpus"] is None or abs(measured["quota_cpus"] - expected_cpu) > 1e-6:
        raise ValueError("CPU quota is missing or differs from requested profile")
    if measured["effective_cpus"] is None or measured["effective_cpus"] > expected_cpu + 1e-6:
        raise ValueError("unverified effective CPU limit")
    if measured["memory_limit_bytes"] != expected_memory:
        raise ValueError("RAM quota is missing or differs from requested profile")
    if (
        measured["memory_peak_bytes"] is None
        or measured["oom_kill"] is None
        or measured["cpu_usage_seconds"] is None
    ):
        raise ValueError("required memory peak/OOM counters unavailable")
    expected_swap = 0 if measured["version"] == 2 else expected_memory
    if measured["swap_limit_bytes"] != expected_swap:
        raise ValueError("swap must be disabled for comparable RAM-limited runs")
