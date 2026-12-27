"""Validate G-1.4 assets offline, without executing a research experiment."""

import json
import re
from urllib.parse import unquote

from edge_middleware.evaluation.budget import verify_budget
from edge_middleware.evaluation.contracts import (
    EXPERIMENTS,
    ROOT,
    load,
    matrix_summary,
    validate_manifest,
    validate_metric_record,
)
from edge_middleware.workloads.plan import PROFILES, fingerprint, validate


def documentation_links() -> int:
    checked = 0
    paths = list((ROOT / "docs/ip1").rglob("*.md")) + [EXPERIMENTS / "README.md"]
    for path in paths:
        for target in re.findall(r"\[[^\]]*\]\(([^\s)]+)\)", path.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("#"):
                continue
            local = unquote(target.split("#", 1)[0])
            if not (path.parent / local).is_file():
                raise ValueError(f"broken documentation link: {path.relative_to(ROOT)} -> {target}")
            checked += 1
    return checked


def main() -> int:
    configs = EXPERIMENTS / "configs"
    profiles = load(configs / "resource_profiles.json")
    if profiles["profiles"] != PROFILES:
        raise ValueError("G-1.3 resource profiles diverged")
    traces = load(configs / "network_traces.json")["traces"]
    by_trace = {t["trace_id"]: t for t in traces}
    if len(by_trace) != len(traces):
        raise ValueError("duplicate network trace IDs")
    layout = load(configs / "input_layouts.json")
    matrices = {}
    for path in sorted(configs.glob("h[123]_*.json")):
        matrix = load(path)
        matrices[path.stem] = matrix_summary(matrix)
        for scenario in matrix["scenarios"]:
            template = scenario.get("workload_template_path")
            if template is not None:
                validate(load(ROOT / template))
            trace = by_trace.get(scenario["trace_id"])
            if trace is None or trace["nodes"] != scenario["nodes"]:
                raise ValueError("matrix network trace/node mismatch")
    for path in sorted((EXPERIMENTS / "examples").glob("*_run.json")):
        manifest = load(path)
        workload = (
            load(ROOT / "examples/workloads/dag_alibaba_sample.json")
            if manifest["hypothesis"] == "H2"
            else None
        )
        if manifest["hypothesis"] != "H3":
            if manifest["input_layout_fingerprint"] != fingerprint(layout):
                raise ValueError("input layout fingerprint mismatch")
            if manifest["initial_state_fingerprint"] != fingerprint(layout["initial_state"]):
                raise ValueError("initial state fingerprint mismatch")
        validate_manifest(
            manifest, workload=workload, network_trace=by_trace[manifest["network_trace_id"]]
        )
    for path in sorted((EXPERIMENTS / "examples").glob("*_metrics.json")):
        run_path = path.with_name(path.name.removesuffix("_metrics.json") + "_run.json")
        validate_metric_record(load(path), manifest=load(run_path))
    # Parse every committed asset, including source records and reviewer statuses.
    json_files = list(EXPERIMENTS.rglob("*.json")) + list((ROOT / "docs/ip1").rglob("*.json"))
    for path in json_files:
        load(path)
    print(
        json.dumps(
            {
                "status": "PASS",
                "meaning": "offline contract validation only; no H1/H2/H3 experiment executed",
                "json_files": len(json_files),
                "documentation_links": documentation_links(),
                "matrices": matrices,
                "budget": verify_budget(load(configs / "budget_baseline.json")),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
