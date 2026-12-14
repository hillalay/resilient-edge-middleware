#!/usr/bin/env python3
"""Summarize measured JSON only; keep warmups/calibration/failures separate."""

import argparse
import csv
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path


def write_csv(path, rows):
    fields = sorted(
        {
            key
            for row in rows
            for key, value in row.items()
            if key != "worker_log" and (value is None or isinstance(value, (str, int, float, bool)))
        }
    )
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {key: value for key, value in row.items() if key in fields} for row in rows
        )


def report(root, output, analysis_path, figures=True):
    paths = sorted(root.rglob("result.json"))
    runs, task_rows = [], []
    for path in paths:
        run = json.loads(path.read_text())
        run.setdefault("stage", "diagnostic")
        run.setdefault("repeat", 0)
        run.setdefault(
            "profile_name",
            {500: "low", 1000: "medium", 2000: "high"}.get(
                run["profile"]["cpu_millicores"], "custom"
            ),
        )
        run["cpu_millicores"] = run["profile"]["cpu_millicores"]
        run["memory_limit_mib"] = run["profile"]["memory_mib"]
        run["cpu_usage_percent_one_core"] = (
            100 * run.get("cpu_usage_seconds", 0) / run["workflow_makespan_seconds"]
            if run.get("workflow_makespan_seconds")
            else None
        )
        run["task_cpu_work_total"] = sum(t["configured_cpu_work"] for t in run["tasks"])
        run["task_memory_configured_mib_max"] = max(
            (t["configured_memory_mib"] for t in run["tasks"]), default=0
        )
        run["p50_latency_seconds"] = run.get("latency", {}).get("p50")
        run["p95_latency_seconds"] = run.get("latency", {}).get("p95")
        run["dataset_sha256"] = run.get("source", {}).get("sha256")
        run["quota_cpus"] = run.get("cgroup_final", {}).get("quota_cpus")
        run["effective_cpu_limit"] = run.get("cgroup_final", {}).get("effective_cpus")
        for task in run["tasks"]:
            task_rows.append(
                {
                    **task,
                    **{
                        key: run[key]
                        for key in (
                            "run_id",
                            "workload_id",
                            "workload_hash",
                            "seed",
                            "stage",
                            "repeat",
                            "profile_name",
                            "mode",
                            "fallback",
                            "cpu_millicores",
                            "memory_limit_mib",
                        )
                    },
                }
            )
        runs.append(run)
    if not runs:
        raise ValueError("no real measured result.json files found")
    for subdir in ("processed", "summaries", "environment", "manifests", "figures"):
        (output / subdir).mkdir(parents=True, exist_ok=True)
    write_csv(output / "processed/task_metrics.csv", task_rows)
    write_csv(output / "processed/run_metrics.csv", runs)
    groups = defaultdict(list)
    for run in runs:
        if run["stage"] in {"pilot", "fallback-comparison", "smoke"}:
            groups[
                (
                    run["stage"],
                    run["profile_name"],
                    run["total_task_count"],
                    run["mode"],
                    run["fallback"],
                    run["image_id"],
                    run["workload_hash"],
                )
            ].append(run)
    summaries = []
    for (stage, profile, count, mode, reduced, image_id, workload_hash), group in sorted(
        groups.items()
    ):
        summaries.append(
            {
                "stage": stage,
                "profile": profile,
                "task_count": count,
                "mode": mode,
                "fallback": reduced,
                "image_id": image_id,
                "workload_hash": workload_hash,
                "runs": len(group),
                "successful_runs": sum(r["success"] for r in group),
                "completed_tasks": sum(r["completed_unique_task_count"] for r in group),
                "completion_ratio": sum(r["completed_unique_task_count"] for r in group)
                / sum(r["total_task_count"] for r in group),
                "makespan_median_seconds": statistics.median(
                    r["workflow_makespan_seconds"] for r in group
                ),
                "memory_peak_median_mib": statistics.median(
                    r["measured_peak_memory_mib"] for r in group
                ),
                "memory_peak_max_mib": max(r["measured_peak_memory_mib"] for r in group),
                "cpu_usage_median_percent_one_core": statistics.median(
                    r["cpu_usage_percent_one_core"] for r in group
                ),
                "timeout_count": sum(r["timeout_count"] for r in group),
                "oom_count": sum(r["oom_count"] for r in group),
                "dependency_violation_count": sum(r["dependency_violation_count"] for r in group),
            }
        )
    pilot = [r for r in runs if r["stage"] == "pilot"]
    calibration_errors = {}
    for name in ("low", "medium", "high"):
        measured = [
            task for task in task_rows if task["stage"] == "pilot" and task["profile_name"] == name
        ]
        if measured:
            calibration_errors[name] = {
                "tasks": len(measured),
                "mean_absolute_error_seconds": statistics.mean(
                    abs(t["duration_error_seconds"]) for t in measured
                ),
                "mean_absolute_relative_error": statistics.mean(
                    abs(t["relative_duration_error"]) for t in measured
                ),
                "measured_task_duration_median_seconds": statistics.median(
                    t["measured_duration_seconds"] for t in measured
                ),
            }
    summary = {
        "pilot_runs": len(pilot),
        "pilot_successful_runs": sum(r["success"] for r in pilot),
        "pilot_completed_tasks": sum(r["completed_unique_task_count"] for r in pilot),
        "all_stage_runs": len(runs),
        "all_stage_failed_runs": sum(not r["success"] for r in runs),
        "calibration_prediction_errors": calibration_errors,
        "groups": summaries,
    }
    (output / "summaries/pilot_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    write_csv(output / "summaries/pilot_summary.csv", summaries)
    environments = {r["image_id"]: r["environment"] for r in runs if "environment" in r}
    (output / "environment/environment.json").write_text(json.dumps(environments, indent=2) + "\n")
    manifests = [
        json.loads(path.read_text()) for path in sorted(root.glob("*/experiment_manifest.json"))
    ]
    measurements = {}
    for path in paths:
        measurements[path.relative_to(root).as_posix()] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    (output / "manifests/experiment_manifest.json").write_text(
        json.dumps({"experiments": manifests, "raw_result_sha256": measurements}, indent=2) + "\n"
    )
    if figures:
        plot(runs, analysis_path, output / "figures")
    print(json.dumps({key: value for key, value in summary.items() if key != "groups"}, indent=2))
    return summary


def plot(runs, analysis_path, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    analysis = json.loads(analysis_path.read_text())
    plt.rcParams.update({"font.size": 10, "svg.fonttype": "none"})

    def save(fig, name):
        fig.tight_layout()
        fig.savefig(output / f"{name}.svg")
        plt.close(fig)

    durations = [
        task["original_duration_seconds"] for job in analysis["jobs"] for task in job["tasks"]
    ]
    fig, axis = plt.subplots(figsize=(7, 4))
    axis.hist(durations, bins=np.geomspace(min(durations), max(durations), 45))
    axis.set(xscale="log", xlabel="Task window (s, log scale)", ylabel="Valid sampled tasks")
    save(fig, "alibaba_duration_distribution")
    fig, axis = plt.subplots(figsize=(7, 4))
    sizes = [len(job["tasks"]) for job in analysis["jobs"]]
    axis.hist(sizes, bins=np.geomspace(1, max(sizes) + 1, 30))
    axis.set(xscale="log", xlabel="Tasks per complete sampled job", ylabel="Jobs")
    save(fig, "dag_size_distribution")
    pilot = [run for run in runs if run["stage"] == "pilot" and run["success"]]
    if not pilot:
        return
    names = ["low", "medium", "high"]
    for metric, label, name in [
        ("cpu_usage_percent_one_core", "CPU (% of one core)", "cpu_usage"),
        ("measured_peak_memory_mib", "Container cgroup peak (MiB)", "peak_memory"),
    ]:
        fig, axis = plt.subplots(figsize=(7, 4))
        values = [[r[metric] for r in pilot if r["profile_name"] == profile] for profile in names]
        axis.boxplot(values, tick_labels=names)
        axis.set(ylabel=label, xlabel="Emulated resource profile")
        save(fig, name)
    fig, axis = plt.subplots(figsize=(8, 4))
    for mode, offset in (("independent", -0.18), ("dag", 0.18)):
        values = [
            statistics.median(
                r["workflow_makespan_seconds"]
                for r in pilot
                if r["profile_name"] == name and r["mode"] == mode and r["total_task_count"] == 5
            )
            for name in names
            if any(
                r["profile_name"] == name and r["mode"] == mode and r["total_task_count"] == 5
                for r in pilot
            )
        ]
        labels = [
            name
            for name in names
            if any(
                r["profile_name"] == name and r["mode"] == mode and r["total_task_count"] == 5
                for r in pilot
            )
        ]
        axis.bar([names.index(name) + offset for name in labels], values, width=0.36, label=mode)
    axis.set(
        xticks=range(len(names)),
        xticklabels=names,
        xlabel="Profile (5 tasks, serial)",
        ylabel="Median workflow makespan (s)",
    )
    axis.legend()
    save(fig, "independent_dag_makespan")
    fig, axis = plt.subplots(figsize=(8, 4))
    for name in names:
        for mode in ("independent", "dag"):
            counts = sorted(
                {
                    r["total_task_count"]
                    for r in pilot
                    if r["profile_name"] == name and r["mode"] == mode
                }
            )
            medians = [
                statistics.median(
                    r["workflow_makespan_seconds"]
                    for r in pilot
                    if r["profile_name"] == name
                    and r["mode"] == mode
                    and r["total_task_count"] == count
                )
                for count in counts
            ]
            axis.plot(
                counts,
                medians,
                marker="o",
                linestyle="--" if mode == "dag" else "-",
                label=f"{name}/{mode}",
            )
    axis.set(xlabel="Tasks (serial replay)", ylabel="Median workflow makespan (s)")
    axis.legend(fontsize=8)
    save(fig, "duration_by_task_count")
    comparison = [r for r in runs if r["stage"] == "fallback-comparison" and r["success"]]
    if comparison:
        fig, axes = plt.subplots(1, 2, figsize=(8, 4))
        for axis, metric, label in zip(
            axes,
            ("measured_peak_memory_mib", "workflow_makespan_seconds"),
            ("Cgroup peak (MiB)", "Makespan (s)"),
            strict=True,
        ):
            values = [
                [r[metric] for r in comparison if r["fallback"] == fallback]
                for fallback in (False, True)
            ]
            axis.boxplot(values, tick_labels=["normal", "Risk 1"])
            axis.set(ylabel=label)
        save(fig, "risk1_comparison")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results/g13"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--analysis", type=Path, default=Path("results/g13/trace-analysis.json"))
    parser.add_argument("--no-figures", action="store_true")
    arguments = parser.parse_args()
    if arguments.output.exists():
        parser.error("output already exists; choose a fresh report directory")
    report(arguments.root, arguments.output, arguments.analysis, figures=not arguments.no_figures)
