"""Deterministic workload envelopes around the repository's existing task model."""

import copy
import hashlib
import json
import math
import random
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from edge_middleware.models.resource_requirements import ResourceRequirements
from edge_middleware.models.task_definition import TaskDefinition
from edge_middleware.models.task_dependencies import validate_task_dependencies
from edge_middleware.models.task_policy import TaskSecurityClass, TaskTransferability
from edge_middleware.workloads.trace import graph_statistics

MIB = 1024**2
CREATED_AT = "2026-11-24T00:00:00+00:00"  # Synthetic replay epoch, not trace wall time.
PROFILES = {
    "low": {"cpu_millicores": 500, "memory_mib": 256},
    "medium": {"cpu_millicores": 1000, "memory_mib": 512},
    "high": {"cpu_millicores": 2000, "memory_mib": 1024},
}


def canonical(value: Any) -> bytes:
    """Versioned Python/JSON plan encoding, not an RFC 8785 state/event codec."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


def fingerprint(plan: Any) -> str:
    return hashlib.sha256(canonical(plan)).hexdigest()


def task_definitions(plan: dict[str, Any]) -> tuple[TaskDefinition, ...]:
    """Deserialize using the shared classes; runtime state is deliberately absent."""
    definitions = []
    for record in plan["tasks"]:
        data = dict(record["definition"])
        resources = dict(data.pop("resource_requirements"))
        data["resource_requirements"] = ResourceRequirements(**resources)
        data["created_at"] = datetime.fromisoformat(data["created_at"])
        data["security_class"] = TaskSecurityClass(data["security_class"])
        data["transferability"] = TaskTransferability(data["transferability"])
        definitions.append(TaskDefinition(**data))
    validate_task_dependencies(definitions)
    return tuple(definitions)


def validate(plan: dict[str, Any]) -> tuple[TaskDefinition, ...]:
    canonical(plan)  # Reject non-JSON and NaN/Inf.
    if set(plan) != {"schema_version", "workload_id", "seed", "source", "config", "tasks"}:
        raise ValueError("unexpected or missing workload fields")
    if plan["schema_version"] != "g13.v1" or type(plan["seed"]) is not int:
        raise ValueError("unsupported version or invalid seed")
    if not isinstance(plan["workload_id"], str) or not plan["workload_id"].strip():
        raise ValueError("workload_id required")
    if not isinstance(plan["source"], dict) or plan["source"].get("kind") not in {
        "synthetic",
        "offline-fixture",
        "alibaba-v2018",
    }:
        raise ValueError("explicit source provenance required")
    config = plan["config"]
    if set(config) != {"profile", "mode", "max_parallelism", "fallback", "calibration"}:
        raise ValueError("invalid config fields")
    profile = config["profile"]
    if set(profile) != {"cpu_millicores", "memory_mib"} or any(
        type(v) is not int or v <= 0 for v in profile.values()
    ):
        raise ValueError("positive integer resource quotas required")
    if config["max_parallelism"] != 1 or type(config["max_parallelism"]) is not int:
        raise ValueError("this serial pilot requires max_parallelism=1")
    if config["mode"] not in {"independent", "dag"} or type(config["fallback"]) is not bool:
        raise ValueError("invalid mode or fallback flag")
    if not isinstance(plan["tasks"], list) or not plan["tasks"]:
        raise ValueError("nonempty tasks required")
    definitions = task_definitions(plan)
    for record, task in zip(plan["tasks"], definitions, strict=True):
        if set(record) != {"definition", "benchmark", "trace"}:
            raise ValueError("invalid task record fields")
        bench = record["benchmark"]
        if set(bench) != {
            "configured_cpu_work",
            "configured_memory_mib",
            "target_duration_seconds",
            "percent_cpu",
        }:
            raise ValueError("invalid benchmark fields")
        for name in ("configured_cpu_work", "configured_memory_mib"):
            if type(bench[name]) is not int or bench[name] <= 0:
                raise ValueError(f"positive integer {name} required")
        target = bench["target_duration_seconds"]
        if type(target) not in (int, float) or not math.isfinite(target) or target <= 0:
            raise ValueError("invalid target duration")
        # WfBench 1.6 exposes a split of TEN workers, not an arbitrary thread count.
        if bench["percent_cpu"] not in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
            raise ValueError("both CPU and VM workers required")
        if (
            task.security_class is not TaskSecurityClass.ROUTINE
            or task.transferability is not TaskTransferability.RESTART
        ):
            raise ValueError("pilot only executes routine/restart workloads")
        if task.input_refs:
            raise ValueError("I/O workloads are not implemented by this pilot")
        resources = task.resource_requirements
        if resources.min_cpu_millicores > profile["cpu_millicores"]:
            raise ValueError("CPU requirement exceeds profile")
        if resources.min_ram_bytes > profile["memory_mib"] * MIB:
            raise ValueError("RAM requirement exceeds profile")
        if bench["configured_memory_mib"] * MIB > resources.min_ram_bytes:
            raise ValueError("VM allocation exceeds task RAM requirement")
        if config["mode"] == "independent" and task.dependency_task_ids:
            raise ValueError("independent workload has dependencies")
        trace = record["trace"]
        if trace.get("task_id") != task.task_id:
            raise ValueError("trace/definition task ID mismatch")
        if (
            config["mode"] == "dag"
            and tuple(trace.get("dependencies", ())) != task.dependency_task_ids
        ):
            raise ValueError("trace/definition DAG mismatch")
        duration = trace.get("original_duration_seconds")
        if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
            raise ValueError("invalid original duration")
        model = config["calibration"]
        if model is not None:
            if "profile" in model and model["profile"] != profile:
                raise ValueError("calibration profile mismatch")
            calibrated_work(bench["target_duration_seconds"], model)
    return definitions


def ready_tasks(plan: dict[str, Any], completed: Iterable[str]) -> tuple[str, ...]:
    """Pure snapshot helper; callers supply accepted completions, not attempts."""
    definitions = validate(plan)
    ids = {task.task_id for task in definitions}
    completed = set(completed)
    if not completed <= ids:
        raise ValueError("unknown completed task")
    return tuple(
        sorted(
            task.task_id
            for task in definitions
            if task.task_id not in completed and set(task.dependency_task_ids) <= completed
        )
    )


def fit_calibration(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """Fit wall_seconds = startup + slope * CPU work; keep all measured samples."""
    if len(samples) < 3 or any(not s.get("success") for s in samples):
        raise ValueError("calibration requires at least three successful measurements")
    xs = [s["configured_cpu_work"] for s in samples]
    ys = [s["measured_duration_seconds"] for s in samples]
    if any(type(x) is not int or x <= 0 for x in xs) or any(
        type(y) not in (int, float) or not math.isfinite(y) or y <= 0 for y in ys
    ):
        raise ValueError("invalid calibration sample")
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    denominator = sum((x - mx) ** 2 for x in xs)
    if denominator <= 0:
        raise ValueError("calibration requires distinct work amounts")
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / denominator
    if slope <= 0:
        raise ValueError("nonpositive calibration slope")
    startup = max(0.0, my - slope * mx)
    errors = [y - (startup + slope * x) for x, y in zip(xs, ys, strict=True)]
    return {
        "startup_seconds": startup,
        "seconds_per_work": slope,
        "rmse_seconds": math.sqrt(sum(e * e for e in errors) / len(errors)),
        "samples": samples,
    }


def calibrated_work(target: float, calibration: dict[str, Any]) -> int:
    startup = calibration["startup_seconds"]
    slope = calibration["seconds_per_work"]
    if not math.isfinite(startup) or startup < 0 or not math.isfinite(slope) or slope <= 0:
        raise ValueError("invalid calibration coefficients")
    # Targets below startup cannot be represented; record that error in measurements.
    return max(1, round((target - startup) / slope))


def generate(
    nodes: list[dict[str, Any]],
    *,
    source: dict[str, Any],
    mode: str = "dag",
    seed: int = 42,
    profile: dict[str, int] | None = None,
    calibration: dict[str, Any] | None = None,
    memory_mib: int = 96,
    duration_scale: float = 0.02,
    min_seconds: float = 0.8,
    max_seconds: float = 1.2,
) -> dict[str, Any]:
    """Map trace durations and explicit synthetic resources into common definitions."""
    graph_statistics(nodes)
    profile = dict(PROFILES["low"] if profile is None else profile)
    if (
        not 0 < min_seconds <= max_seconds
        or not math.isfinite(duration_scale)
        or duration_scale <= 0
    ):
        raise ValueError("invalid duration scaling")
    rng = random.Random(seed)
    records = []
    for node in sorted(nodes, key=lambda n: n["task_id"]):
        original = node["original_duration_seconds"]
        target = round(min(max_seconds, max(min_seconds, original * duration_scale)), 6)
        # Conservative bootstrap only. Measured pilots must supply calibration.
        work = (
            calibrated_work(target, calibration)
            if calibration
            else min(24, max(3, round(original * 0.2)))
        )
        records.append(
            {
                "definition": {
                    "task_id": node["task_id"],
                    "task_type": "wfbench.cpu-memory",
                    "security_class": "routine",
                    "transferability": "restart",
                    "priority": rng.randrange(101),
                    "created_at": CREATED_AT,
                    "dependency_task_ids": list(node["dependencies"]) if mode == "dag" else [],
                    "resource_requirements": {
                        "min_cpu_millicores": profile["cpu_millicores"],
                        "min_ram_bytes": (memory_mib + 128) * MIB,
                        "estimated_compute_ms": max(1, round(target * 1000)),
                        "required_capabilities": ["linux", "wfbench-1.6"],
                    },
                },
                "benchmark": {
                    "configured_cpu_work": work,
                    "configured_memory_mib": memory_mib,
                    "target_duration_seconds": target,
                    "percent_cpu": 0.9,
                },
                "trace": {**copy.deepcopy(node), "original_duration_seconds": original},
            }
        )
    plan = {
        "schema_version": "g13.v1",
        "workload_id": f"g13-{mode}-{len(nodes)}-s{seed}",
        "seed": seed,
        "source": copy.deepcopy(source),
        "config": {
            "profile": profile,
            "mode": mode,
            "max_parallelism": 1,
            "fallback": False,
            "calibration": copy.deepcopy(calibration),
        },
        "tasks": records,
    }
    validate(plan)
    return plan


def fallback(
    plan: dict[str, Any], *, work_factor: float = 1 / 3, memory_factor: float = 1 / 6
) -> dict[str, Any]:
    """Freeze this plan BEFORE comparing algorithms; preserve task IDs and DAG."""
    validate(plan)
    if not 0 < work_factor < 1 or not 0 < memory_factor < 1:
        raise ValueError("fallback factors must be between zero and one")
    result = copy.deepcopy(plan)
    result["workload_id"] += "-risk1"
    result["config"]["fallback"] = True
    for record in result["tasks"]:
        bench = record["benchmark"]
        bench["configured_cpu_work"] = max(
            1, math.floor(bench["configured_cpu_work"] * work_factor)
        )
        bench["configured_memory_mib"] = max(
            1, math.floor(bench["configured_memory_mib"] * memory_factor)
        )
        model = result["config"]["calibration"]
        bench["target_duration_seconds"] = (
            model["startup_seconds"] + model["seconds_per_work"] * bench["configured_cpu_work"]
            if model
            else bench["target_duration_seconds"] * work_factor
        )
        requirements = record["definition"]["resource_requirements"]
        requirements["min_ram_bytes"] = (bench["configured_memory_mib"] + 128) * MIB
        requirements["estimated_compute_ms"] = max(
            1, round(bench["target_duration_seconds"] * 1000)
        )
    validate(result)
    return result


def select_plan(
    normal: dict[str, Any], preflight: dict[str, bool]
) -> tuple[dict[str, Any], list[str]]:
    """A shared preflight decision, never an algorithm-specific runtime retry."""
    if any(type(value) is not bool for value in preflight.values()):
        raise TypeError("preflight observations must be booleans")
    triggers = [
        name
        for name in ("oom", "timeout", "resource_violation", "calibration_failed")
        if preflight.get(name)
    ]
    return (fallback(normal) if triggers else copy.deepcopy(normal)), triggers


def synthetic_nodes(
    count: int = 5, shape: str = "fork_join", seed: int = 42
) -> list[dict[str, Any]]:
    if (
        type(count) is not int
        or count < 1
        or shape not in {"independent", "chain", "fork", "join", "fork_join", "multilevel"}
    ):
        raise ValueError("invalid synthetic workload")
    rng = random.Random(seed)
    nodes = []
    parents: list[int]
    for i in range(count):
        if shape == "independent" or i == 0:
            parents = []
        elif shape == "chain":
            parents = [i - 1]
        elif shape == "fork":
            parents = [0]
        elif shape == "join":
            parents = list(range(i)) if i == count - 1 else []
        elif shape == "multilevel":
            parents = [max(0, i - 2), i - 1] if i > 1 else [0]
        else:
            parents = list(range(1, i)) if i == count - 1 and i > 1 else [0]
        nodes.append(
            {
                "task_id": f"synthetic-{seed}-{count}/{i}",
                "job_id": f"synthetic-{seed}-{count}",
                "dependencies": [f"synthetic-{seed}-{count}/{p}" for p in parents],
                "original_duration_seconds": rng.randint(20, 60),
            }
        )
    return nodes
