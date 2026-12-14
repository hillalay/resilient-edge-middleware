import pytest

from edge_middleware.workloads.cgroup import snapshot, verify_limits


def write(root, values):
    for name, value in values.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(value)


def test_v2_limits_and_throttling(tmp_path, monkeypatch):
    monkeypatch.setattr("os.sched_getaffinity", lambda pid: {0, 1}, raising=False)
    write(
        tmp_path,
        {
            "cgroup.controllers": "cpu memory",
            "cpu.max": "50000 100000",
            "cpu.stat": "usage_usec 123000\nthrottled_usec 50000\nnr_throttled 3\n",
            "memory.max": "268435456",
            "memory.current": "104857600",
            "memory.peak": "125829120",
            "memory.swap.max": "0",
            "memory.events": "oom 1\noom_kill 1\n",
        },
    )
    state = snapshot(tmp_path)
    verify_limits(state, {"cpu_millicores": 500, "memory_mib": 256})
    assert state["cpu_usage_seconds"] == 0.123
    assert state["throttled_seconds"] == 0.05
    assert state["oom_kill"] == 1
    (tmp_path / "cpu.max").write_text("max 100000")
    with pytest.raises(ValueError, match="CPU quota"):
        verify_limits(snapshot(tmp_path), {"cpu_millicores": 500, "memory_mib": 256})


def test_v1_limits_and_missing_peak(tmp_path, monkeypatch):
    monkeypatch.setattr("os.sched_getaffinity", lambda pid: {0}, raising=False)
    write(
        tmp_path,
        {
            "cpu/cpu.cfs_quota_us": "50000",
            "cpu/cpu.cfs_period_us": "100000",
            "cpu/cpuacct.usage": "1000000000",
            "cpu/cpu.stat": "throttled_time 20\n",
            "memory/memory.limit_in_bytes": "268435456",
            "memory/memory.usage_in_bytes": "1000",
            "memory/memory.max_usage_in_bytes": "2000",
            "memory/memory.memsw.limit_in_bytes": "268435456",
            "memory/memory.oom_control": "oom_kill 0\n",
            "memory/memory.failcnt": "0",
        },
    )
    state = snapshot(tmp_path)
    assert state["version"] == 1
    assert state["cpu_usage_seconds"] == 1
    verify_limits(state, {"cpu_millicores": 500, "memory_mib": 256})
    (tmp_path / "memory/memory.max_usage_in_bytes").unlink()
    with pytest.raises(ValueError, match="counters unavailable"):
        verify_limits(snapshot(tmp_path), {"cpu_millicores": 500, "memory_mib": 256})
