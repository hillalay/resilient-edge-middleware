#!/usr/bin/env python3
"""Real OOM/timeout probes and one shared, frozen Risk 1 preflight decision.

Expected failures remain failed measurements; a separate assertion records
whether the detector and fallback selection behaved as intended.
"""

import argparse
import copy
import hashlib
import json
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pilot import measured_plan, run, write

from edge_middleware.workloads.plan import fingerprint, select_plan, validate

ROOT = Path(__file__).resolve().parents[2]


def preflight(analysis, models, output, image, repeats=3):
    if repeats < 1:
        raise ValueError("repeats must be positive")
    directory = output / (
        "preflight-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    )
    directory.mkdir(parents=True, exist_ok=False)
    code = hashlib.sha256()
    for path in sorted(
        [
            *(ROOT / "src/edge_middleware/workloads").glob("*.py"),
            Path(__file__),
            ROOT / "experiments/g13/stress_ng_audit.py",
        ]
    ):
        code.update(path.relative_to(ROOT).as_posix().encode() + path.read_bytes())
    manifest = {
        "action": "preflight",
        "status": "running",
        "seed": 42,
        "repeats": repeats,
        "timestamp": datetime.now(UTC).isoformat(),
        "code_sha256": code.hexdigest(),
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "image": image,
    }
    write(directory / "experiment_manifest.json", manifest)
    normal = measured_plan(analysis, 5, "dag", "low", models)
    # Admitted statically, but intentionally underestimates interpreter/worker
    # overhead. The real cgroup must catch this, not a post-hoc RSS threshold.
    for record in normal["tasks"]:
        record["benchmark"]["configured_memory_mib"] = 240
        record["benchmark"]["configured_cpu_work"] = 48
        target = models["low"]["startup_seconds"] + 48 * models["low"]["seconds_per_work"]
        record["benchmark"]["target_duration_seconds"] = target
        record["definition"]["resource_requirements"]["min_ram_bytes"] = 256 * 1024**2
        record["definition"]["resource_requirements"]["estimated_compute_ms"] = round(target * 1000)
    normal["workload_id"] += "-oom-preflight"
    validate(normal)
    write(directory / "normal.json", normal)
    probe = run(normal, directory, image, stage="preflight-oom", timeout=8)
    observed_oom = bool(probe.get("oom_count", 0) or probe.get("docker_oom_killed"))
    if probe["success"] or not observed_oom:
        raise RuntimeError("expected real cgroup OOM was not observed")
    selected, triggers = select_plan(
        normal, {"oom": observed_oom, "timeout": bool(probe.get("timeout_count", 0))}
    )
    write(directory / "selected.json", selected)
    before = [
        (r["definition"]["task_id"], r["definition"]["dependency_task_ids"])
        for r in normal["tasks"]
    ]
    after = [
        (r["definition"]["task_id"], r["definition"]["dependency_task_ids"])
        for r in selected["tasks"]
    ]
    assert before == after
    decision = {
        "normal_fingerprint": fingerprint(normal),
        "selected_fingerprint": fingerprint(selected),
        "triggers": triggers,
        "preflight_run_id": probe["run_id"],
        "dag_preserved": before == after,
        "selection_before_algorithm_comparison": True,
        "source": normal["source"],
        "runs": [],
    }
    write(directory / "decision.json", decision)
    for repeat in range(1, repeats + 1):
        for mode in ("independent", "dag"):
            plan = copy.deepcopy(selected)
            if mode == "independent":
                plan["config"]["mode"] = mode
                plan["workload_id"] += "-independent"
                for record in plan["tasks"]:
                    record["definition"]["dependency_task_ids"] = []
            result = run(plan, directory, image, stage="preflight-selected", repeat=repeat)
            decision["runs"].append(
                {
                    "run_id": result["run_id"],
                    "success": result["success"],
                    "workload_hash": result["workload_hash"],
                }
            )
            write(directory / "decision.json", decision)
            if not result["success"]:
                raise RuntimeError("selected fallback failed")
    timeout_plan = measured_plan(analysis, 5, "dag", "low", models)
    for record in timeout_plan["tasks"]:
        record["benchmark"]["configured_cpu_work"] = 10000
    timeout_plan["workload_id"] += "-timeout-probe"
    timeout = run(timeout_plan, directory, image, stage="adversarial-timeout", timeout=3)
    if timeout["success"] or timeout.get("timeout_count") != 1 or timeout.get("oom_count") != 0:
        raise RuntimeError("timeout probe did not fail as expected")
    decision["timeout_probe"] = {"run_id": timeout["run_id"], "detected": True}
    decision["status"] = "passed"
    write(directory / "decision.json", decision)
    manifest["status"] = "completed"
    write(directory / "experiment_manifest.json", manifest)
    print(f"Preflight evidence: {directory}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=Path("results/g13/trace-analysis.json"))
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/g13"))
    parser.add_argument("--image", default="g13-wfbench:1.6")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    preflight(
        json.loads(args.analysis.read_text()),
        json.loads(args.calibration.read_text()),
        args.output,
        args.image,
        args.repeats,
    )
