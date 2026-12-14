#!/usr/bin/env python3
"""Measured G-1.3 experiments. Each invocation creates a new experiment directory."""

import argparse
import copy
import hashlib
import json
import platform
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from edge_middleware.workloads.docker import container_run
from edge_middleware.workloads.plan import (
    PROFILES,
    canonical,
    fallback,
    fingerprint,
    fit_calibration,
    generate,
    synthetic_nodes,
)
from edge_middleware.workloads.trace import TRACE_SHA256

ROOT = Path(__file__).resolve().parents[2]


def write(path, value):
    Path(path).write_bytes(canonical(value) + b"\n")


def run(plan, directory, image, *, stage, repeat=0, profile_name="low", timeout=30):
    # Resume preserves successful raw measurements and reruns only missing or
    # failed combinations with exactly the same frozen workload fingerprint.
    for path in sorted((directory / "raw").glob("*/result.json")):
        previous = json.loads(path.read_text())
        if (
            previous.get("success")
            and previous.get("stage") == stage
            and previous.get("repeat") == repeat
            and previous.get("profile_name") == profile_name
            and previous.get("workload_hash") == fingerprint(plan)
        ):
            print(
                f"Retained {stage} {profile_name} n={len(plan['tasks'])} r={repeat}: {previous['run_id']}",
                flush=True,
            )
            return previous
    result = container_run(
        plan, directory / "raw", repository=ROOT, image=image, task_timeout=timeout
    )
    result.update(stage=stage, repeat=repeat, profile_name=profile_name)
    write(directory / "raw" / result["run_id"] / "result.json", result)
    print(
        f"{stage} {profile_name} {plan['config']['mode']} n={len(plan['tasks'])} "
        f"r={repeat} success={result['success']} peak={result.get('measured_peak_memory_mib', 0):.1f}MiB",
        flush=True,
    )
    return result


def calibrate(directory, image):
    models = {}
    for name, profile in PROFILES.items():
        warmup = generate(
            synthetic_nodes(1), source={"kind": "synthetic", "purpose": "warmup"}, profile=profile
        )
        warmup["tasks"][0]["benchmark"]["configured_cpu_work"] = 24
        if not run(warmup, directory, image, stage="warmup", profile_name=name)["success"]:
            raise RuntimeError("warmup failed; see raw metrics, no calibration is accepted")
        nodes = synthetic_nodes(9, "independent")
        plan = generate(
            nodes,
            source={"kind": "synthetic", "purpose": "calibration"},
            profile=profile,
            mode="independent",
        )
        # Interleave points to reduce drift bias; three measured samples per point.
        for record, work in zip(plan["tasks"], (12, 24, 48, 48, 24, 12, 24, 12, 48), strict=True):
            record["benchmark"]["configured_cpu_work"] = work
        result = run(plan, directory, image, stage="calibration", profile_name=name)
        if not result["success"]:
            raise RuntimeError("calibration failed; no pilot result is fabricated")
        samples = [
            {
                "configured_cpu_work": task["configured_cpu_work"],
                "measured_duration_seconds": task["measured_duration_seconds"],
                "measured_peak_memory_mib": task["measured_peak_memory_mib"],
                "success": task["success"],
                "run_id": result["run_id"],
            }
            for task in result["tasks"]
        ]
        models[name] = fit_calibration(samples)
        models[name].update(
            profile=profile, percent_cpu=0.9, configured_memory_mib=96, image_id=result["image_id"]
        )
        write(directory / f"calibration-{name}.json", models[name])
    write(directory / "calibration.json", models)
    return models


def replicated_motif(analysis, count):
    candidates = [
        job
        for job in analysis["jobs"]
        if len(job["tasks"]) == 5
        and len(job["graph"]["roots"]) == 1
        and any(d > 1 for d in job["graph"]["in_degree"].values())
    ]
    if not candidates:
        raise ValueError("no complete five-task Alibaba fork/join job in sample")
    job = min(candidates, key=lambda j: hashlib.sha256(f"42:{j['job_id']}".encode()).hexdigest())
    nodes = []
    for block in range(count // 5):
        for task in job["tasks"]:
            node = copy.deepcopy(task)
            node["source_task_id"] = node["task_id"]
            node["task_id"] = f"replica-{block}/{node['task_id']}"
            node["dependencies"] = [f"replica-{block}/{parent}" for parent in node["dependencies"]]
            nodes.append(node)
    source = {
        **analysis["source"],
        "source_job_id": job["job_id"],
        "derivation": "whole-job-motif-replication",
        "replicas": count // 5,
        "synthetic_fields": [
            "replica_task_id",
            "resource_requirements",
            "priority",
            "created_at",
            "security_class",
            "transferability",
            "benchmark",
            "independent_dependencies",
        ],
    }
    return nodes, source


def measured_plan(analysis, count, mode, name, models):
    nodes, source = replicated_motif(analysis, count)
    model = models[name]
    # Keep at least the smallest verified calibration work point above startup.
    lower = max(0.8, model["startup_seconds"] + 12 * model["seconds_per_work"])
    return generate(
        nodes,
        source=source,
        mode=mode,
        profile=PROFILES[name],
        calibration=model,
        duration_scale=0.02,
        min_seconds=lower,
        max_seconds=max(1.2, lower + 0.2),
    )


def matrix(directory, image, analysis, models, smoke_only=False):
    results = []
    for name in PROFILES:
        for count in [5] if smoke_only else [5, 10, 25]:
            for repeat in range(1, 2 if smoke_only else 4):
                modes = ["independent", "dag"] if repeat % 2 else ["dag", "independent"]
                for mode in modes:
                    plan = measured_plan(analysis, count, mode, name, models)
                    result = run(
                        plan,
                        directory,
                        image,
                        stage="smoke" if smoke_only else "pilot",
                        repeat=repeat,
                        profile_name=name,
                    )
                    results.append(result)
                    if not result["success"]:
                        raise RuntimeError("pilot failed; raw evidence retained, stop to diagnose")
    return results


def fallback_comparison(directory, image, analysis, models):
    results = []
    for repeat in range(1, 4):
        for mode in ["independent", "dag"] if repeat % 2 else ["dag", "independent"]:
            normal = measured_plan(analysis, 5, mode, "low", models)
            variants = [normal, fallback(normal)] if repeat % 2 else [fallback(normal), normal]
            for plan in variants:
                result = run(plan, directory, image, stage="fallback-comparison", repeat=repeat)
                results.append(result)
                if not result["success"]:
                    raise RuntimeError("fallback comparison failed; see raw evidence")
    # Demonstrate CPU reduction and memory reduction separately on measured data.
    normal = [r for r in results if not r["fallback"]]
    reduced = [r for r in results if r["fallback"]]
    import statistics

    summary = {
        "normal_peak_mib_median": statistics.median(r["measured_peak_memory_mib"] for r in normal),
        "fallback_peak_mib_median": statistics.median(
            r["measured_peak_memory_mib"] for r in reduced
        ),
        "normal_makespan_median": statistics.median(r["workflow_makespan_seconds"] for r in normal),
        "fallback_makespan_median": statistics.median(
            r["workflow_makespan_seconds"] for r in reduced
        ),
        "all_completed": all(r["success"] for r in results),
        "memory_reduced": max(r["measured_peak_memory_mib"] for r in reduced)
        < min(r["measured_peak_memory_mib"] for r in normal),
    }
    write(directory / "fallback-comparison.json", summary)
    if not summary["memory_reduced"]:
        raise RuntimeError("fallback has not demonstrated a separate RAM improvement")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["calibrate", "smoke", "matrix", "fallback", "pipeline"])
    parser.add_argument("--analysis", default="results/g13/trace-analysis.json")
    parser.add_argument(
        "--calibration", help="Prior calibration.json from the same image/resources"
    )
    parser.add_argument("--image", default="g13-wfbench:1.6")
    parser.add_argument("--output", default="results/g13")
    parser.add_argument(
        "--resume", type=Path, help="Continue a prior experiment without replacing successful runs"
    )
    args = parser.parse_args()
    if args.resume:
        directory = args.resume
        previous = json.loads((directory / "experiment_manifest.json").read_text())
        if previous["action"] != args.action:
            raise ValueError("resume action differs from original experiment")
        histories = directory / "resume_history"
        histories.mkdir(exist_ok=True)
        write(histories / f"manifest-{uuid.uuid4().hex}.json", previous)
    else:
        directory = Path(args.output) / (
            args.action
            + "-"
            + datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
            + "-"
            + uuid.uuid4().hex[:8]
        )
        directory.mkdir(parents=True, exist_ok=False)
    code = hashlib.sha256()
    for path in sorted(
        [
            *(ROOT / "src/edge_middleware/workloads").glob("*.py"),
            *(ROOT / "experiments/g13").glob("*.py"),
        ]
    ):
        code.update(path.relative_to(ROOT).as_posix().encode() + path.read_bytes())
    manifest = {
        "action": args.action,
        "timestamp": datetime.now(UTC).isoformat(),
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "code_sha256": code.hexdigest(),
        "seed": 42,
        "image": args.image,
        "host_python": sys.version,
        "host_os": platform.platform(),
        "serial": True,
        "status": "running",
    }
    if args.resume:
        manifest["resumed_from_manifest_code_sha256"] = previous["code_sha256"]
    write(directory / "experiment_manifest.json", manifest)
    print(f"Experiment: {directory}", flush=True)
    try:
        if args.calibration:
            models = json.loads(Path(args.calibration).read_text())
            image_id = subprocess.check_output(
                ["docker", "image", "inspect", args.image, "--format", "{{.Id}}"], text=True
            ).strip()
            for name, model in models.items():
                if model["profile"] != PROFILES[name]:
                    raise ValueError("calibration/profile mismatch")
                if model["image_id"] != image_id:
                    raise ValueError("calibration image differs; recalibrate on this image")
            manifest["calibration_input_sha256"] = fingerprint(models)
            manifest["current_image_id"] = image_id
        else:
            models = calibrate(directory, args.image)
        if args.action != "calibrate":
            analysis = json.loads(Path(args.analysis).read_text())
            if (
                analysis["source"]["sha256"] != TRACE_SHA256
                or analysis["source"]["kind"] != "alibaba-v2018"
            ):
                raise ValueError("measured Alibaba pilot requires verified real trace analysis")
            write(
                directory / "trace-summary.json", {k: v for k, v in analysis.items() if k != "jobs"}
            )
            if args.action in {"smoke", "pipeline"}:
                matrix(directory, args.image, analysis, models, smoke_only=True)
            if args.action in {"matrix", "pipeline"}:
                matrix(directory, args.image, analysis, models)
            if args.action in {"fallback", "pipeline"}:
                fallback_comparison(directory, args.image, analysis, models)
        manifest["status"] = "completed"
    except BaseException as error:
        manifest.update(status="failed", error=repr(error))
        raise
    finally:
        write(directory / "experiment_manifest.json", manifest)
        print(f"Evidence: {directory}", flush=True)


if __name__ == "__main__":
    main()
