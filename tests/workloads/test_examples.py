import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from edge_middleware.workloads.plan import canonical, fingerprint, validate

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = sorted((ROOT / "examples/workloads").glob("*.json"))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_committed_example_schema_common_model_and_roundtrip(path):
    schema = json.loads((ROOT / "schemas/workloads/g1.3.schema.json").read_text())
    workload = json.loads(path.read_text())
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(workload)
    definitions = validate(workload)
    restored = json.loads(canonical(workload))
    assert definitions == validate(restored)
    assert fingerprint(workload) == fingerprint(restored)


def test_all_seven_deliverables_present():
    assert {path.stem for path in EXAMPLES} == {
        "independent_small",
        "independent_medium",
        "dag_chain",
        "dag_fork_join",
        "dag_alibaba_sample",
        "edge_low_resource",
        "risk1_fallback",
    }
