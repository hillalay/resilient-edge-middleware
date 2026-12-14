"""Portable offline preparation CLI. Linux execution is delegated to Docker."""

import argparse
import json
from pathlib import Path
from typing import Any

from edge_middleware.workloads.plan import (
    PROFILES,
    canonical,
    fallback,
    fingerprint,
    generate,
    synthetic_nodes,
    validate,
)
from edge_middleware.workloads.trace import TRACE_SHA256, analyze, download


def write_new(path: str | Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(canonical(data) + b"\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("download")
    fetch.add_argument("path", nargs="?", default="data/workloads/batch_task.tar.gz")
    trace = sub.add_parser("analyze")
    trace.add_argument("path")
    trace.add_argument("--output", required=True)
    trace.add_argument("--seed", type=int, default=42)
    trace.add_argument("--sample-modulus", type=int, default=1000)
    trace.add_argument("--fixture", action="store_true")
    gen = sub.add_parser("generate")
    gen.add_argument("--output", required=True)
    gen.add_argument("--analysis")
    gen.add_argument("--job")
    gen.add_argument(
        "--shape",
        default="fork_join",
        choices=["independent", "chain", "fork", "join", "fork_join", "multilevel"],
    )
    gen.add_argument("--count", type=int, default=5)
    gen.add_argument("--mode", default="dag", choices=["independent", "dag"])
    gen.add_argument("--profile", default="low", choices=list(PROFILES))
    gen.add_argument("--seed", type=int, default=42)
    gen.add_argument("--calibration")
    gen.add_argument("--fallback", action="store_true")
    for command in ("validate", "fingerprint", "run"):
        action = sub.add_parser(command)
        action.add_argument("path")
        if command == "run":
            action.add_argument("--output", default="results/g13/replay")
            action.add_argument("--image", default="g13-wfbench:1.6")
    args = parser.parse_args()
    if args.command == "download":
        print(download(args.path))
    elif args.command == "analyze":
        result = analyze(
            args.path,
            seed=args.seed,
            sample_modulus=args.sample_modulus,
            expected_sha256=None if args.fixture else TRACE_SHA256,
        )
        write_new(args.output, result)
        print(json.dumps({key: value for key, value in result.items() if key != "jobs"}, indent=2))
    elif args.command == "generate":
        if args.analysis:
            analysis = json.loads(Path(args.analysis).read_text())
            candidates = [
                job for job in analysis["jobs"] if args.job is None or job["job_id"] == args.job
            ]
            if not candidates:
                raise ValueError("no matching job")
            job = min(candidates, key=lambda j: j["job_id"])
            nodes, source = job["tasks"], analysis["source"]
        else:
            nodes = synthetic_nodes(args.count, args.shape, args.seed)
            source = {"kind": "synthetic", "shape": args.shape}
        calibration = json.loads(Path(args.calibration).read_text()) if args.calibration else None
        plan = generate(
            nodes,
            source=source,
            mode=args.mode,
            profile=PROFILES[args.profile],
            calibration=calibration,
            seed=args.seed,
        )
        if args.fallback:
            plan = fallback(plan)
        write_new(args.output, plan)
        print(fingerprint(plan))
    else:
        plan = json.loads(Path(args.path).read_text())
        validate(plan)
        if args.command == "run":
            from edge_middleware.workloads.docker import container_run

            result = container_run(plan, args.output, repository=Path.cwd(), image=args.image)
            print(
                json.dumps({key: result[key] for key in ("run_id", "success", "completion_ratio")})
            )
            return 0 if result["success"] else 1
        print(fingerprint(plan))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
