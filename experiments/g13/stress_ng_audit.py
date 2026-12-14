#!/usr/local/bin/python
"""Transparent audit launcher for the real stress-ng, used by WfBench 1.6.

WfBench ignores CPU child return codes and kills its VM process group after CPU
completion. Record the CPU status independently. VM allocation is verified by
the runner while alive; its expected SIGKILL cannot write a completion record.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

directory = Path(os.environ["G13_AUDIT_DIR"])
directory.mkdir(parents=True, exist_ok=True)
arguments = [arg for arg in sys.argv[1:] if arg != "--quiet"]
kind = "cpu" if "--monte-carlo" in arguments else "memory"
path = directory / f"{kind}-{os.getpid()}.json"
record = {"kind": kind, "arguments": arguments, "started_monotonic": time.monotonic()}
path.write_text(json.dumps(record))
if kind == "cpu":
    # WfBench otherwise starts and finishes short CPU jobs before the VM worker
    # has faulted in its pages. The runner releases this gate only after seeing
    # >=90% of the requested VM allocation resident in a real stress-ng worker.
    deadline = time.monotonic() + 15
    while not (directory / "memory-ready").exists():
        if time.monotonic() > deadline:
            record.update(returncode=125, error="memory_allocation_gate_timeout")
            path.write_text(json.dumps(record))
            sys.exit(125)
        time.sleep(0.005)
    record["cpu_released_monotonic"] = time.monotonic()
result = subprocess.run(
    ["/usr/local/bin/stress-ng-real", *arguments, "--metrics-brief", "--verbose"]
)
record.update(returncode=result.returncode, ended_monotonic=time.monotonic())
temporary = path.with_suffix(".tmp")
temporary.write_text(json.dumps(record))
temporary.replace(path)
sys.exit(result.returncode)
