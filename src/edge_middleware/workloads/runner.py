"""Linux-only measured serial replay inside an externally limited container."""

from __future__ import annotations

import importlib.metadata
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import psutil

from edge_middleware.workloads.cgroup import snapshot, verify_limits
from edge_middleware.workloads.plan import MIB, fingerprint, ready_tasks, validate
from edge_middleware.workloads.trace import distribution


def _cleanup(process: subprocess.Popen[bytes], observed: dict[int, psutil.Process]) -> None:
    """WfBench starts stress-ng in separate sessions; kill observed descendants too."""
    import psutil

    try:
        descendants = psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        descendants = []
    descendants.extend(observed.values())
    for child in reversed(descendants):
        try:
            child.kill()  # psutil checks PID reuse using creation time.
        except psutil.NoSuchProcess:
            pass
    if process.poll() is None:
        process.kill()
    process.wait()
    psutil.wait_procs(descendants, timeout=2)


def worker_evidence(
    events: list[dict[str, Any]], output: str, vm_peak_bytes: int, configured_memory_mib: int
) -> dict[str, Any]:
    """Verify child status and actual work; WfBench's own exit is insufficient."""
    cpu_events = [event for event in events if event["kind"] == "cpu"]
    memory_events = [event for event in events if event["kind"] == "memory"]
    metrics = re.search(
        r"stress-ng: metrc:\s+\[\d+\]\s+monte-carlo\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        output,
    )
    bogo_ops = int(metrics[1]) if metrics else 0
    cpu_seconds = float(metrics[3]) + float(metrics[4]) if metrics else 0
    errors = [
        line
        for line in output.splitlines()
        if re.search(
            r"stress-ng:\s+(?:error|fail):|\[ERROR\]|unrecogni[sz]ed|out of memory", line, re.I
        )
    ]
    return {
        "cpu_worker_verified": len(cpu_events) == 1
        and cpu_events[0].get("returncode") == 0
        and bogo_ops > 0
        and cpu_seconds > 0,
        "memory_worker_verified": len(memory_events) == 1
        and "returncode" not in memory_events[0]
        and vm_peak_bytes >= configured_memory_mib * MIB * 0.9,
        "cpu_bogo_ops": bogo_ops,
        "cpu_worker_reported_seconds": cpu_seconds,
        "worker_errors": errors,
    }


def run_task(record: dict[str, Any], *, timeout_seconds: float = 30) -> dict[str, Any]:
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be finite and positive")
    if not shutil.which("wfbench"):
        raise FileNotFoundError("wfbench binary missing")
    import psutil

    bench = record["benchmark"]
    task_id = record["definition"]["task_id"]
    before = snapshot()
    started = time.monotonic()
    peak_rss = peak_current = vm_peak = 0
    cpu_worker_seconds = 0.0
    observed: dict[int, psutil.Process] = {}
    timed_out = False
    with tempfile.TemporaryDirectory(prefix="g13-task-") as temporary:
        directory = Path(temporary)
        audit = directory / "audit"
        audit.mkdir()
        environment = dict(os.environ, G13_AUDIT_DIR=str(audit))
        command = [
            "wfbench",
            "--name",
            task_id,
            "--cpu-work",
            str(bench["configured_cpu_work"]),
            "--percent-cpu",
            str(bench["percent_cpu"]),
            "--num-chunks",
            "1",
            "--mem",
            str(bench["configured_memory_mib"] * MIB / 1e6),
            "--debug",
        ]
        with (directory / "worker.log").open("w+") as log:
            process = subprocess.Popen(
                command,
                stdout=log,
                stderr=log,
                env=environment,
                cwd=temporary,
                start_new_session=True,
            )
            root = psutil.Process(process.pid)
            try:
                while process.poll() is None:
                    rss = 0
                    try:
                        children = [root, *root.children(recursive=True)]
                    except psutil.NoSuchProcess:
                        children = []
                    for child in children:
                        try:
                            observed[child.pid] = child
                            usage = child.memory_info().rss
                            rss += usage
                            name = child.name()
                            if name.startswith("stress-ng-vm"):
                                vm_peak = max(vm_peak, usage)
                            if name.startswith("stress-ng-monte"):
                                times = child.cpu_times()
                                cpu_worker_seconds = max(
                                    cpu_worker_seconds, times.user + times.system
                                )
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            continue
                    peak_rss = max(peak_rss, rss)
                    if vm_peak >= bench["configured_memory_mib"] * MIB * 0.9:
                        (audit / "memory-ready").touch(exist_ok=True)
                    measured = snapshot()
                    current = measured["memory_current_bytes"]
                    peak_current = max(peak_current, current or 0)
                    if measured["oom_kill"] > before["oom_kill"]:
                        break  # stress-ng may respawn OOM-killed workers; stop at the first event.
                    if time.monotonic() - started > timeout_seconds:
                        timed_out = True
                        break
                    time.sleep(0.01)
            finally:
                _cleanup(process, observed)
            elapsed = time.monotonic() - started
            log.seek(0)
            output = log.read()
        events = [json.loads(path.read_text()) for path in sorted(audit.glob("*.json"))]
    after = snapshot()
    oom_count = after["oom_kill"] - before["oom_kill"]
    evidence = worker_evidence(events, output, vm_peak, bench["configured_memory_mib"])
    success = (
        process.returncode == 0
        and not timed_out
        and not oom_count
        and evidence["cpu_worker_verified"]
        and evidence["memory_worker_verified"]
        and not evidence["worker_errors"]
    )
    return {
        "task_id": task_id,
        **bench,
        "original_duration_seconds": record["trace"]["original_duration_seconds"],
        "measured_duration_seconds": elapsed,
        "duration_error_seconds": elapsed - bench["target_duration_seconds"],
        "relative_duration_error": (elapsed - bench["target_duration_seconds"])
        / bench["target_duration_seconds"],
        "measured_peak_memory_mib": peak_current / MIB,
        "memory_measurement": "sampled-cgroup-current-10ms",
        "cumulative_container_peak_mib": after["memory_peak_bytes"] / MIB,
        "secondary_rss_sum_peak_mib": peak_rss / MIB,
        "vm_worker_peak_rss_mib": vm_peak / MIB,
        "cpu_worker_observed_seconds": cpu_worker_seconds,
        "cpu_usage_seconds": after["cpu_usage_seconds"] - before["cpu_usage_seconds"],
        "cpu_usage_percent_one_core": 100
        * (after["cpu_usage_seconds"] - before["cpu_usage_seconds"])
        / elapsed,
        "throttled_seconds": after["throttled_seconds"] - before["throttled_seconds"],
        "exit_code": process.returncode,
        "timeout": timed_out,
        "oom_count": oom_count,
        "success": success,
        **evidence,
        "worker_audit": events,
        "worker_log": output,
    }


def execute(plan: dict[str, Any], timeout_seconds: float = 30) -> dict[str, Any]:
    validate(plan)
    initial = snapshot()
    verify_limits(initial, plan["config"]["profile"])
    start = time.monotonic()
    tasks: list[dict[str, Any]] = []
    completed: set[str] = set()
    by_id = {record["definition"]["task_id"]: record for record in plan["tasks"]}
    while len(completed) < len(by_id):
        ready = ready_tasks(plan, completed)
        if not ready:
            raise ValueError("no ready tasks")
        key = ready[0]
        result = run_task(by_id[key], timeout_seconds=timeout_seconds)
        result["started_offset_seconds"] = (
            time.monotonic() - start - result["measured_duration_seconds"]
        )
        result["finished_offset_seconds"] = time.monotonic() - start
        tasks.append(result)
        print(
            f"{key}: success={result['success']} wall={result['measured_duration_seconds']:.3f}s",
            file=sys.stderr,
            flush=True,
        )
        if not result["success"]:
            break  # Never release children of a failed dependency.
        completed.add(key)
    elapsed = time.monotonic() - start
    final = snapshot()
    verify_limits(final, plan["config"]["profile"])
    durations = [task["measured_duration_seconds"] for task in tasks]
    dependency_violations = sum(
        any(
            parent not in {t["task_id"] for t in tasks[:index] if t["success"]}
            for parent in by_id[task["task_id"]]["definition"]["dependency_task_ids"]
        )
        for index, task in enumerate(tasks)
    )
    return {
        "workload_id": plan["workload_id"],
        "workload_hash": fingerprint(plan),
        "seed": plan["seed"],
        "mode": plan["config"]["mode"],
        "fallback": plan["config"]["fallback"],
        "profile": plan["config"]["profile"],
        "total_task_count": len(by_id),
        "completed_unique_task_count": len(completed),
        "failed_task_count": sum(not t["success"] for t in tasks),
        "blocked_task_count": len(by_id) - len(tasks),
        "completion_ratio": len(completed) / len(by_id),
        "workflow_makespan_seconds": elapsed,
        "throughput_tasks_per_second": len(completed) / elapsed,
        "latency": distribution(durations),
        "timeout_count": sum(t["timeout"] for t in tasks),
        "oom_count": final["oom_kill"] - initial["oom_kill"],
        "dependency_violation_count": dependency_violations,
        "measured_peak_memory_mib": final["memory_peak_bytes"] / MIB,
        "memory_measurement": "cgroup-container-lifetime-peak",
        "cpu_usage_seconds": final["cpu_usage_seconds"] - initial["cpu_usage_seconds"],
        "throttled_seconds": final["throttled_seconds"] - initial["throttled_seconds"],
        "cgroup_initial": initial,
        "cgroup_final": final,
        "tasks": tasks,
        "environment": {
            "python": sys.version,
            "os": platform.platform(),
            "architecture": platform.machine(),
            "wfcommons": importlib.metadata.version("wfcommons"),
            "psutil": importlib.metadata.version("psutil"),
            "stress_ng": subprocess.check_output(
                ["/usr/local/bin/stress-ng-real", "--version"], text=True
            ).strip(),
        },
    }


def main() -> int:
    if platform.system() != "Linux":
        raise SystemExit("Run this benchmark in the supplied Linux Docker image")
    plan = json.loads(Path(sys.argv[1]).read_text())
    timeout = float(sys.argv[2]) if len(sys.argv) > 2 else 30
    result = execute(plan, timeout)
    print(json.dumps(result, allow_nan=False), flush=True)
    return 0 if result["completion_ratio"] == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
