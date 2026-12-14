"""Host-side Docker orchestration; every workflow gets a fresh isolated cgroup."""

import json
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from edge_middleware.workloads.plan import canonical, fingerprint, validate


def container_run(
    plan: dict[str, Any],
    output_root: str | Path,
    *,
    repository: str | Path,
    image: str = "g13-wfbench:1.6",
    task_timeout: float = 30,
) -> dict[str, Any]:
    validate(plan)
    repository = Path(repository).resolve()
    output = Path(output_root) / (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:12]
    )
    output.mkdir(parents=True, exist_ok=False)
    plan_path = output / "workload.json"
    plan_path.write_bytes(canonical(plan) + b"\n")
    name = "g13-" + uuid.uuid4().hex
    profile = plan["config"]["profile"]

    def docker(*arguments: str, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        kwargs.setdefault("timeout", 30)
        return subprocess.run(["docker", *arguments], text=True, capture_output=True, **kwargs)

    command = [
        "create",
        "--name",
        name,
        "--init",
        "--network",
        "none",
        "--cgroupns",
        "private",
        "--cpus",
        str(profile["cpu_millicores"] / 1000),
        "--memory",
        f"{profile['memory_mib']}m",
        "--memory-swap",
        f"{profile['memory_mib']}m",
        "--pids-limit",
        "128",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,size=64m",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "--mount",
        f"type=bind,src={repository / 'src'},dst=/app/src,readonly",
        "--mount",
        f"type=bind,src={plan_path.resolve()},dst=/plan.json,readonly",
        image,
        "python",
        "-m",
        "edge_middleware.workloads.runner",
        "/plan.json",
        str(task_timeout),
    ]
    created = docker(*command)
    if created.returncode:
        (output / "docker-error.txt").write_text(created.stderr)
        raise RuntimeError(f"Docker create failed: {created.stderr}")
    timed_out = False
    started = time.monotonic()
    try:
        try:
            run = docker("start", "--attach", name, timeout=task_timeout * len(plan["tasks"]) + 60)
            stdout, stderr, code = run.stdout, run.stderr, run.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            docker("kill", name, timeout=15)
            log = docker("logs", name)
            stdout, stderr, code = log.stdout, log.stderr, 124
        # Preserve complete worker output even if the daemon subsequently stops
        # answering inspect/cleanup requests.
        (output / "stdout.json").write_text(stdout)
        (output / "stderr.log").write_text(stderr)
        inspected = docker("inspect", name)
        if inspected.returncode:
            raise RuntimeError(inspected.stderr)
        inspection = json.loads(inspected.stdout)[0]
        (output / "container.json").write_text(json.dumps(inspection, indent=2))
        (output / "stdout.json").write_text(stdout)
        (output / "stderr.log").write_text(stderr)
        try:
            result = json.loads(stdout)
        except json.JSONDecodeError:
            result = {
                "workload_id": plan["workload_id"],
                "workload_hash": fingerprint(plan),
                "seed": plan["seed"],
                "profile": profile,
                "mode": plan["config"]["mode"],
                "fallback": plan["config"]["fallback"],
                "total_task_count": len(plan["tasks"]),
                "completed_unique_task_count": 0,
                "completion_ratio": 0,
                "tasks": [],
                "failure": "runner_did_not_emit_complete_metrics",
            }
        result.update(
            run_id=output.name,
            docker_exit_code=inspection["State"]["ExitCode"],
            docker_oom_killed=inspection["State"]["OOMKilled"],
            docker_attach_exit_code=code,
            host_timeout=timed_out,
            image_id=inspection["Image"],
            image_reference=image,
            host_wall_seconds=time.monotonic() - started,
            started_at=inspection["State"]["StartedAt"],
        )
        result["success"] = (
            not timed_out
            and code == 0
            and result["docker_exit_code"] == 0
            and not result["docker_oom_killed"]
            and result["completion_ratio"] == 1
        )
        result["configuration_hash"] = fingerprint(plan["config"])
        result["source"] = plan["source"]
        (output / "result.json").write_text(json.dumps(result, indent=2, allow_nan=False))
        return result
    finally:
        # Removing this exact, freshly created container destroys its entire
        # process tree, including detached sessions left by a failed WfBench.
        original_error = sys.exc_info()[1]
        try:
            removed = docker("rm", "--force", name, timeout=20)
            cleanup = {
                "container": name,
                "removed": removed.returncode == 0,
                "error": removed.stderr,
            }
        except subprocess.TimeoutExpired as error:
            cleanup = {"container": name, "removed": False, "error": str(error)}
        (output / "cleanup.json").write_text(json.dumps(cleanup))
        if not cleanup["removed"]:
            if original_error is not None:
                original_error.add_note(f"Container cleanup also failed: {cleanup['error']}")
            else:
                raise RuntimeError(f"Container cleanup failed: {cleanup['error']}")
