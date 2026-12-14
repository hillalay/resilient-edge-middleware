"""Validate all committed examples against JSON Schema and shared Python models."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from jsonschema import Draft202012Validator, FormatChecker
from edge_middleware.workloads.plan import fingerprint, validate

schema = json.loads((ROOT / "schemas/workloads/g13.schema.json").read_text())
checker = Draft202012Validator(schema, format_checker=FormatChecker())
for path in sorted((ROOT / "examples/workloads").glob("*.json")):
    plan = json.loads(path.read_text())
    checker.validate(plan)
    validate(plan)
    print(f"{path.name}: {fingerprint(plan)}")
