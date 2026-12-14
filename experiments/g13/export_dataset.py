#!/usr/bin/env python3
"""Export a versioned trace dataset CANDIDATE for the separate G-1.5 gate."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from edge_middleware.workloads.plan import canonical, fingerprint
from edge_middleware.workloads.trace import checksum

ROOT = Path(__file__).resolve().parents[2]


def export_dataset(analysis: dict[str, Any], output: Path) -> dict[str, Any]:
    """Serialize already prepared records, without claiming G-1.5 approval."""
    output.mkdir(parents=True, exist_ok=False)
    count = 0
    with (output / "tasks.jsonl").open("wb") as stream:
        for job in sorted(analysis["jobs"], key=lambda value: value["job_id"]):
            for node in sorted(job["tasks"], key=lambda value: value["task_id"]):
                record = {
                    "record_version": "g13.trace.v1",
                    "source_sha256": analysis["source"]["sha256"],
                    **node,
                    "end_time": node["start_time"] + node["original_duration_seconds"],
                    "status": "Terminated",
                }
                stream.write(canonical(record) + b"\n")
                count += 1
    with (output / "jobs.jsonl").open("wb") as stream:
        for job in sorted(analysis["jobs"], key=lambda value: value["job_id"]):
            stream.write(
                canonical(
                    {
                        "record_version": "g13.job.v1",
                        "job_id": job["job_id"],
                        "task_ids": [task["task_id"] for task in job["tasks"]],
                        "graph": job["graph"],
                    }
                )
                + b"\n"
            )
    decisions = {
        key: analysis[key] for key in ("counts", "row_exclusion_reasons", "job_exclusion_reasons")
    }
    (output / "cleaning_decisions.json").write_bytes(canonical(decisions) + b"\n")
    manifest = {
        "dataset_version": "g13.trace.v1",
        "release_status": "candidate-awaiting-G1.5",
        "quality_gate_owner": "G-1.5 / Zehra Sıla Özdizlekli",
        "quality_gate_approved": False,
        "record_schema": "schemas/workloads/trace-task.g1.3.schema.json",
        "source": analysis["source"],
        "sampling": analysis["sampling"],
        "task_count": count,
        "job_count": len(analysis["jobs"]),
        "units": {
            "start_time": "seconds_from_trace_origin",
            "end_time": "seconds_from_trace_origin",
            "original_duration_seconds": "seconds_task_window_not_instance_runtime",
            "plan_cpu": "100_equals_one_core",
            "plan_mem_normalized": "normalized_0_to_100_not_MiB",
        },
        "files": {
            name: {"sha256": checksum(output / name), "bytes": (output / name).stat().st_size}
            for name in ("tasks.jsonl", "jobs.jsonl", "cleaning_decisions.json")
        },
    }
    manifest["dataset_fingerprint"] = fingerprint(manifest)
    (output / "manifest.json").write_bytes(canonical(manifest) + b"\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("analysis", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export_dataset(json.loads(args.analysis.read_text()), args.output), indent=2))
