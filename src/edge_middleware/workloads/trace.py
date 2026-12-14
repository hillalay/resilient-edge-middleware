"""Checksum-verified Alibaba v2018 ingestion with disk-backed job grouping."""

import csv
import hashlib
import io
import json
import math
import re
import sqlite3
import statistics
import tarfile
import tempfile
import urllib.request
from collections import Counter
from contextlib import contextmanager
from graphlib import CycleError, TopologicalSorter
from pathlib import Path, PurePosixPath
from urllib.parse import quote

TRACE_URL = "https://aliopentrace.oss-cn-beijing.aliyuncs.com/v2018Traces/batch_task.tar.gz"
TRACE_SHA256 = "7c4b32361bd1ec2083647a8f52a6854a03bc125ca5c202652316c499fbf978c6"


class TraceError(ValueError):
    """A rejected record/job, classified by its reason string."""


def checksum(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(path, expected):
    if checksum(path) != expected:
        raise TraceError("checksum_mismatch")


def download(destination):
    """Use a verified cache; publish only a complete, verified download."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        verify(destination, TRACE_SHA256)
        return destination
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            with urllib.request.urlopen(TRACE_URL, timeout=60) as response:
                while chunk := response.read(1024 * 1024):
                    stream.write(chunk)
            stream.close()
            verify(temporary, TRACE_SHA256)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
    return destination


@contextmanager
def csv_rows(path, expected_sha256=None):
    """Read one safe regular CSV member without extracting anything to disk."""
    path = Path(path)
    if expected_sha256 is not None:
        verify(path, expected_sha256)
    if path.name.endswith(".tar.gz"):
        # r:gz still reads the CSV incrementally. Unlike r|gz its ExFileObject
        # supports TextIOWrapper.seekable() on Python 3.12.
        with tarfile.open(path, "r:gz") as archive:
            found = False
            for member in archive:
                name = PurePosixPath(member.name)
                if name.is_absolute() or ".." in name.parts or member.issym() or member.islnk():
                    raise TraceError("unsafe_archive")
                if member.isdir():
                    continue
                if not member.isfile() or name.name != "batch_task.csv" or found:
                    raise TraceError("unexpected_archive_member")
                found = True
                with archive.extractfile(member) as binary:
                    with io.TextIOWrapper(binary, encoding="utf-8", newline="") as text:
                        yield csv.reader(text)
            if not found:
                raise TraceError("missing_csv_member")
    else:
        with path.open(encoding="utf-8", newline="") as stream:
            yield csv.reader(stream)


def global_id(job, number):
    return f"{quote(job, safe='')}/{quote(str(number), safe='')}"


def parse_row(row):
    if len(row) != 9:
        raise TraceError("malformed_row")
    name, instances, job, kind, status, start, end, cpu, mem = row
    if not job.strip() or not name.strip():
        raise TraceError("missing_id")
    if status != "Terminated":
        raise TraceError("invalid_status")
    if not start or not end:
        raise TraceError("missing_timestamp")
    try:
        start, end = int(start), int(end)
        instances, cpu, mem = int(instances), float(cpu), float(mem)
    except ValueError as error:
        raise TraceError("invalid_number") from error
    if start <= 0 or end <= 0:
        raise TraceError("trace_boundary_timestamp")
    if end <= start:
        raise TraceError("zero_duration" if end == start else "negative_duration")
    if instances <= 0 or not math.isfinite(cpu) or cpu <= 0:
        raise TraceError("invalid_cpu_or_instances")
    if not math.isfinite(mem) or not 0 <= mem <= 100:
        raise TraceError("invalid_normalized_memory")
    match = re.fullmatch(r"[A-Za-z](\d+)((?:_\d+)*)", name)
    if match:
        number = str(int(match[1]))
        parents = [str(int(p)) for p in match[2].split("_")[1:]]
        if len(parents) != len(set(parents)):
            raise TraceError("duplicate_dependency")
        parents = sorted(parents)
    elif name.startswith("task_") and len(name) > 5:
        number, parents = name, []  # Official non-DAG task naming convention.
    else:
        raise TraceError("invalid_task_name")
    task_id = global_id(job, number)
    dependencies = [global_id(job, p) for p in parents]
    if task_id in dependencies:
        raise TraceError("self_dependency")
    return {
        "task_id": task_id, "job_id": job, "task_name": name,
        "dependencies": dependencies, "original_duration_seconds": end - start,
        "start_time": start, "instance_num": instances, "task_type": kind,
        "plan_cpu": cpu, "plan_mem_normalized": mem,
    }


def graph_statistics(nodes):
    by_id = {n["task_id"]: n for n in nodes}
    if len(by_id) != len(nodes):
        raise TraceError("duplicate_task_id")
    graph = {key: n["dependencies"] for key, n in by_id.items()}
    if any(key in parents for key, parents in graph.items()):
        raise TraceError("self_dependency")
    if any(p not in graph for parents in graph.values() for p in parents):
        raise TraceError("missing_dependency")
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise TraceError("cycle") from error
    children = {key: [] for key in graph}
    levels, critical = {}, {}
    for key in order:
        for parent in graph[key]:
            children[parent].append(key)
        levels[key] = 1 + max((levels[p] for p in graph[key]), default=0)
        critical[key] = by_id[key]["original_duration_seconds"] + max(
            (critical[p] for p in graph[key]), default=0
        )
    return {
        "order": order, "children": children, "in_degree": {k: len(v) for k, v in graph.items()},
        "out_degree": {k: len(v) for k, v in children.items()},
        "roots": sorted(k for k, v in graph.items() if not v),
        "leaves": sorted(k for k, v in children.items() if not v),
        "edges": sum(map(len, graph.values())), "depth": max(levels.values(), default=0),
        "level_width": max(Counter(levels.values()).values(), default=0),
        "critical_path_seconds": max(critical.values(), default=0),
    }


def distribution(values):
    values = sorted(values)
    if not values:
        return {"count": 0}
    def percentile(p):
        index = (len(values) - 1) * p
        lo, hi = math.floor(index), math.ceil(index)
        return values[lo] + (values[hi] - values[lo]) * (index - lo)
    return {
        "count": len(values), "min": values[0], "max": values[-1],
        "mean": statistics.mean(values), "median": statistics.median(values),
        "stddev_population": statistics.pstdev(values),
        **{f"p{p}": percentile(p / 100) for p in (50, 90, 95, 99)},
    }


def analyze(path, *, seed=42, sample_modulus=1000, expected_sha256=None, max_job_tasks=10000):
    """Select whole jobs by SHA-256(seed, job) modulo N, independent of row order.

    All selected records are spooled to SQLite, not grouped by adjacency. RAM is
    bounded by one job plus selected sample statistics; disk by selected rows.
    No first-N truncation is used. Rejected jobs are excluded in their entirety.
    """
    if type(sample_modulus) is not int or sample_modulus < 1 or max_job_tasks < 1:
        raise ValueError("positive sampling modulus and job cap required")
    counters, reasons, job_reasons = Counter(), Counter(), Counter()
    jobs, valid_nodes, graphs = [], [], []
    with tempfile.TemporaryDirectory(prefix="g13-grouping-") as temporary:
        with sqlite3.connect(str(Path(temporary) / "jobs.sqlite")) as db:
            db.execute("CREATE TABLE rows (job TEXT, payload TEXT)")
            with csv_rows(path, expected_sha256) as rows:
                for row in rows:
                    counters["scanned_rows"] += 1
                    if len(row) < 3 or not row[2].strip():
                        counters["unassignable_rows"] += 1
                        continue
                    job = row[2]
                    digest = hashlib.sha256(f"{seed}:{job}".encode()).digest()
                    if int.from_bytes(digest[:8], "big") % sample_modulus:
                        continue
                    counters["selected_rows"] += 1
                    db.execute("INSERT INTO rows VALUES (?, ?)", (job, json.dumps(row)))
            db.execute("CREATE INDEX job_idx ON rows(job)")
            db.commit()
            for (job, size) in db.execute("SELECT job, count(*) FROM rows GROUP BY job ORDER BY job"):
                counters["selected_jobs"] += 1
                if size > max_job_tasks:
                    job_reasons["job_size_limit"] += 1
                    counters["excluded_rows"] += size
                    continue
                nodes, errors = [], []
                for (payload,) in db.execute("SELECT payload FROM rows WHERE job=?", (job,)):
                    try:
                        nodes.append(parse_row(json.loads(payload)))
                    except TraceError as error:
                        reasons[str(error)] += 1
                        errors.append(str(error))
                if errors:
                    job_reasons["invalid_record_in_job"] += 1
                    counters["excluded_rows"] += size
                    counters["valid_rows_in_rejected_jobs"] += len(nodes)
                    continue
                nodes.sort(key=lambda node: node["task_id"])
                try:
                    graph = graph_statistics(nodes)
                except TraceError as error:
                    job_reasons[str(error)] += 1
                    counters["excluded_rows"] += size
                    continue
                counters["valid_jobs"] += 1
                counters["valid_tasks"] += len(nodes)
                graphs.append(graph)
                jobs.append({"job_id": job, "tasks": nodes, "graph": graph})
                valid_nodes.extend(nodes)
    return {
        "source": {"kind": "alibaba-v2018" if expected_sha256 == TRACE_SHA256 else "offline-fixture",
                   "sha256": checksum(path), "url": TRACE_URL if expected_sha256 == TRACE_SHA256 else None},
        "sampling": {"seed": seed, "modulus": sample_modulus, "method": "whole-job-sha256-modulo",
                     "max_job_tasks": max_job_tasks},
        "counts": dict(counters), "row_exclusion_reasons": dict(reasons),
        "job_exclusion_reasons": dict(job_reasons),
        "distributions": {
            "duration_seconds": distribution([n["original_duration_seconds"] for n in valid_nodes]),
            "tasks_per_job": distribution([len(j["tasks"]) for j in jobs]),
            "instances": distribution([n["instance_num"] for n in valid_nodes]),
            "cpu_trace_units": distribution([n["plan_cpu"] for n in valid_nodes]),
            "memory_normalized": distribution([n["plan_mem_normalized"] for n in valid_nodes]),
            "dependencies": distribution([len(n["dependencies"]) for n in valid_nodes]),
            "dag_depth": distribution([g["depth"] for g in graphs]),
        }, "jobs": jobs,
    }
