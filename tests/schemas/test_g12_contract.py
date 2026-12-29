import json
import re
from copy import deepcopy
from dataclasses import MISSING, fields
from datetime import datetime
from pathlib import Path
from typing import get_args, get_type_hints

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from edge_middleware.models import authority_event as authority
from edge_middleware.models import ownership
from edge_middleware.models.content_manifest import ChunkDescriptor, ContentManifest, verify_content
from edge_middleware.models.execution_state import ExecutionState, ExecutionStatus
from edge_middleware.models.input_availability import InputAvailabilityObservation
from edge_middleware.models.lease import Lease
from edge_middleware.models.node_content_availability import (
    InputReadiness,
    InputReadinessStatus,
    NodeContentAvailability,
    assess_input_readiness,
    derive_input_availability_observation,
)
from edge_middleware.models.record_digest import to_wire
from edge_middleware.models.resource_requirements import ResourceRequirements
from edge_middleware.models.task_definition import (
    InputRequirementRef,
    ProducerOutputRef,
    TaskDefinition,
)
from edge_middleware.models.task_dependencies import validate_task_dependencies
from edge_middleware.models.task_io import (
    InputBinding,
    OutputEntry,
    OutputManifest,
    validate_input_binding,
    validate_output_acceptance,
    validate_output_execution,
    validate_output_ownership,
)
from edge_middleware.models.task_lifecycle import TaskStatus, TransitionIntent
from edge_middleware.models.task_policy import (
    TaskPolicyRequirements,
    TaskSecurityClass,
    TaskTransferability,
    resolve_task_policy,
)
from edge_middleware.models.task_state import TaskStateObservation

SCHEMA_DIRECTORY = Path(__file__).resolve().parents[2] / "schemas" / "v1"
SCHEMAS = {
    path.name.removesuffix(".schema.json"): json.loads(path.read_text(encoding="utf-8"))
    for path in SCHEMA_DIRECTORY.glob("*.schema.json")
}
EXAMPLES = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in (SCHEMA_DIRECTORY / "examples").glob("*.json")
}
REGISTRY = Registry().with_resources(
    (schema["$id"], Resource.from_contents(schema)) for schema in SCHEMAS.values()
)
FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def parse_calendar_date_time(value):
    # The wire pattern separately restricts date-time spelling to the UTC profile.
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


def validator(family, name=None):
    uri = SCHEMAS[family]["$id"]
    if name is not None:
        uri += f"#/$defs/{name}"
    return Draft202012Validator({"$ref": uri}, registry=REGISTRY, format_checker=FORMATS)


def example(file, name):
    return deepcopy(EXAMPLES[file][name])


OWNERSHIP_KINDS = {
    "routine_claim": ownership.RoutineClaimRef,
    "critical_authorization": ownership.CriticalAuthorizationRef,
}
KINDS_BY_TYPE = {cls: kind for kind, cls in OWNERSHIP_KINDS.items()}


def record_of(cls):
    return lambda value: decode(cls, value)


def records_of(cls):
    return lambda values: [decode(cls, value) for value in values]


def ownership_ref(data):
    return decode(OWNERSHIP_KINDS[data["kind"]], data)


# Test-only adapter. Each conversion is explicit, with the domain constructors
# enforcing invariants after schema validation.
CONVERSIONS = {
    TaskDefinition: {
        "security_class": TaskSecurityClass,
        "transferability": TaskTransferability,
        "resource_requirements": record_of(ResourceRequirements),
        "created_at": datetime.fromisoformat,
        "deadline_at": datetime.fromisoformat,
        "input_refs": records_of(InputRequirementRef),
    },
    InputRequirementRef: {"producer_output": record_of(ProducerOutputRef)},
    TaskStateObservation: {"observed_status": TaskStatus, "observed_at": datetime.fromisoformat},
    ExecutionState: {
        "status": ExecutionStatus,
        "observed_at": datetime.fromisoformat,
        "started_at": datetime.fromisoformat,
        "finished_at": datetime.fromisoformat,
    },
    InputAvailabilityObservation: {"observed_at": datetime.fromisoformat},
    ContentManifest: {"chunks": records_of(ChunkDescriptor)},
    NodeContentAvailability: {
        "manifest": record_of(ContentManifest),
        "observed_at": datetime.fromisoformat,
    },
    InputReadiness: {
        "status": InputReadinessStatus,
        "manifest": record_of(ContentManifest),
        "observation": record_of(NodeContentAvailability),
        "verified_chunk_positions": tuple,
        "missing_chunk_positions": tuple,
    },
    OutputManifest: {"ownership_ref": ownership_ref, "outputs": records_of(OutputEntry)},
    ownership.RoutineOwnershipClaim: {"predecessor_claim": ownership_ref},
    ownership.CriticalOwnershipEvidence: {
        "scope": ownership.CriticalOwnershipScope,
        "quorum_decision_ref": record_of(ownership.QuorumDecisionRef),
        "predecessor_authorization": ownership_ref,
    },
    Lease: {"issued_at": datetime.fromisoformat, "ownership_ref": ownership_ref},
    authority.ResultAcceptance: {"ownership_ref": ownership_ref},
    authority.CancellationRequest: {"requested_at": datetime.fromisoformat},
    authority.CancellationConfirmation: {"ownership_ref": ownership_ref},
    authority.AuthorityEvent: {
        "security_class": TaskSecurityClass,
        "event_type": authority.AuthorityEventType,
        "issued_at": datetime.fromisoformat,
    },
}
EVENT_PAYLOADS = {
    "lease_renewed": record_of(Lease),
    "ownership_released": ownership_ref,
    "ownership_revoked": ownership_ref,
    "result_accepted": record_of(authority.ResultAcceptance),
    "cancellation_confirmed": record_of(authority.CancellationConfirmation),
}


def decode(cls, data):
    values = dict(data)
    if cls in KINDS_BY_TYPE:
        del values["kind"]
    if cls is authority.AuthorityEvent:
        if values["event_type"] in {"ownership_granted", "ownership_transferred"}:
            payload_type = (
                ownership.RoutineOwnershipClaim
                if values["security_class"] == "routine"
                else ownership.CriticalOwnershipEvidence
            )
            values["payload"] = decode(payload_type, values["payload"])
        else:
            values["payload"] = EVENT_PAYLOADS[values["event_type"]](values["payload"])
    for name, convert in CONVERSIONS.get(cls, {}).items():
        if name in values and values[name] is not None:
            values[name] = convert(values[name])
    return cls(**values)


EXAMPLE_TYPES = {
    "tasks": {"routine_task": TaskDefinition, "critical_task": TaskDefinition},
    "task-state": {
        "task_observation": TaskStateObservation,
        "routine_execution": ExecutionState,
        "critical_execution": ExecutionState,
        "partial_input_summary": InputAvailabilityObservation,
    },
    "authority": {
        "routine_grant": authority.AuthorityEvent,
        "routine_acceptance": authority.AuthorityEvent,
        "critical_grant": authority.AuthorityEvent,
        "first_lease": Lease,
        "lease_renewal": authority.AuthorityEvent,
        "critical_acceptance": authority.AuthorityEvent,
    },
    "content": {"events_content": ContentManifest, "summary_content": ContentManifest},
    "task-input": {
        "dependent_input": InputRequirementRef,
        "direct_binding": InputBinding,
        "dependent_binding": InputBinding,
        "partial_availability": NodeContentAvailability,
        "full_availability": NodeContentAvailability,
        "partial_readiness": InputReadiness,
        "unknown_readiness": InputReadiness,
        "full_readiness": InputReadiness,
    },
    "task-output": {"routine_output": OutputManifest, "critical_output": OutputManifest},
}
HELPERS_ONLY = {Lease, InputRequirementRef, InputReadiness}
NESTED_MODELS = {
    ResourceRequirements,
    TaskPolicyRequirements,
    ProducerOutputRef,
    ChunkDescriptor,
    OutputEntry,
    ownership.RoutineClaimRef,
    ownership.CriticalAuthorizationRef,
    ownership.RoutineOwnershipClaim,
    ownership.CriticalOwnershipEvidence,
    ownership.QuorumDecisionRef,
    authority.ResultAcceptance,
    authority.CancellationRequest,
    authority.CancellationConfirmation,
}


def assert_preserved(supplied, encoded):
    if isinstance(supplied, dict):
        for key, value in supplied.items():
            assert_preserved(value, encoded[key])
    elif isinstance(supplied, list):
        for item, result in zip(supplied, encoded, strict=True):
            assert_preserved(item, result)
    else:
        assert supplied == encoded


@pytest.mark.parametrize("family", sorted(SCHEMAS))
def test_schemas_are_draft_2020_12_and_all_references_resolve(family):
    schema = SCHEMAS[family]
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"].endswith(f"/g-1.2/v1/{family}.schema.json")
    Draft202012Validator.check_schema(schema)

    def check_refs(node, resolver):
        if isinstance(node, dict):
            if "$ref" in node:
                resolver.lookup(node["$ref"])
            for value in node.values():
                check_refs(value, resolver)
        elif isinstance(node, list):
            for item in node:
                check_refs(item, resolver)

    check_refs(schema, REGISTRY.resolver(schema["$id"]))


@pytest.mark.parametrize(
    ("file", "name", "cls"),
    [(file, name, cls) for file, cases in EXAMPLE_TYPES.items() for name, cls in cases.items()],
)
def test_examples_validate_and_round_trip(file, name, cls):
    family = "task-state" if file == "tasks" else file
    value = example(file, name)
    check = validator(family, cls.__name__)
    check.validate(value)
    if cls not in HELPERS_ONLY:
        validator(family).validate(value)

    model = decode(cls, value)
    wire = json.loads(json.dumps(to_wire(model), allow_nan=False))
    check.validate(wire)
    assert_preserved(value, wire)
    assert decode(cls, wire) == model


def test_every_example_has_an_explicit_model():
    assert {name: set(records) for name, records in EXAMPLES.items()} == {
        name: set(models) for name, models in EXAMPLE_TYPES.items()
    }


def test_wire_fields_match_python_dataclasses_and_data_dictionary():
    models = {cls.__name__: cls for cls in NESTED_MODELS}
    models.update(
        {cls.__name__: cls for examples in EXAMPLE_TYPES.values() for cls in examples.values()}
    )
    dictionary = (SCHEMA_DIRECTORY.parents[1] / "docs/architecture/data_dictionary.md").read_text(
        encoding="utf-8"
    )
    blocks = dict(
        re.findall(r"^### `([^`]+)`\n(.*?)(?=^##|\Z)", dictionary, re.MULTILINE | re.DOTALL)
    )
    records = {
        name: (family, definition)
        for family, schema in SCHEMAS.items()
        for name, definition in schema["$defs"].items()
        if definition.get("type") == "object"
    }
    assert set(records) == set(models) == set(blocks)
    for name, cls in models.items():
        family, record = records[name]
        properties = record["properties"]
        type_hints = get_type_hints(cls)
        expected = {}
        for field in fields(cls):
            default = field.default
            if field.default_factory is not MISSING:
                default = field.default_factory()
            nullable = type(None) in get_args(type_hints[field.name])
            expected[field.name] = nullable, MISSING if default is MISSING else to_wire(default)

        # These two fields are required on the wire independently of their Python representation.
        if cls in KINDS_BY_TYPE:
            expected["kind"] = False, MISSING
            assert properties["kind"]["const"] == KINDS_BY_TYPE[cls], name
        if cls is ContentManifest:
            expected["chunk_size_bytes"] = False, MISSING

        documented = dict(
            re.findall(r"^\| `([^`]+)` \| [^|]+\| ([^|]+?) \|", blocks[name], re.MULTILINE)
        )
        assert set(properties) == set(expected) == set(documented), name
        assert set(record["required"]) <= set(expected), name
        for field_name, (nullable, default) in expected.items():
            label = f"{name}.{field_name}"
            required = default is MISSING
            assert (field_name in record["required"]) == required, f"{label}: required"
            assert properties[field_name].get("default", MISSING) == default, f"{label}: default"
            check = validator(family, f"{name}/properties/{field_name}")
            assert check.is_valid(None) == nullable, f"{label}: nullable"
            if not required:
                assert check.is_valid(default), f"{label}: default must validate"

            requirement = "Z" if required else "İ"
            if nullable:
                requirement += ", N"
            rendered_default = "—" if required else f"`{json.dumps(default)}`"
            assert documented[field_name] == f"{requirement} / {rendered_default}", label


@pytest.mark.parametrize(
    ("family", "name", "enum_type"),
    [
        ("common", "TaskSecurityClass", TaskSecurityClass),
        ("task-state", "TaskStatus", TaskStatus),
        ("task-state", "TaskTransferability", TaskTransferability),
        ("task-state", "TransitionIntent", TransitionIntent),
        ("task-state", "ExecutionStatus", ExecutionStatus),
        ("task-input", "InputReadinessStatus", InputReadinessStatus),
        ("authority", "CriticalOwnershipScope", ownership.CriticalOwnershipScope),
        ("authority", "AuthorityEventType", authority.AuthorityEventType),
    ],
)
def test_schema_enum_values_match_python(family, name, enum_type):
    assert SCHEMAS[family]["$defs"][name]["enum"] == [member.value for member in enum_type]
    assert not validator(family, name).is_valid("UNKNOWN")


@pytest.mark.parametrize(
    ("family", "file", "record", "field", "invalid"),
    [
        ("task-state", "tasks", "routine_task", "priority", True),
        ("task-state", "tasks", "routine_task", "priority", 101),
        ("task-state", "tasks", "routine_task", "security_class", "ROUTINE"),
        ("task-state", "tasks", "routine_task", "task_id", " \t"),
        ("task-state", "tasks", "routine_task", "created_at", "2026-02-30T09:00:00Z"),
        ("task-state", "tasks", "routine_task", "created_at", "2026-11-26T09:00:00+00:00"),
        ("task-state", "tasks", "routine_task", "created_at", "2026-11-26T09:00:00Z\n"),
        ("task-state", "tasks", "routine_task", "dependency_task_ids", None),
        ("task-state", "task-state", "routine_execution", "progress_bps", 10001),
        ("task-state", "task-state", "routine_execution", "started_at", 0),
        ("task-state", "task-state", "task_observation", "source_incarnation_id", " \t"),
        ("task-state", "task-state", "routine_execution", "source_incarnation_id", None),
        ("task-state", "task-state", "partial_input_summary", "source_incarnation_id", 1),
        ("task-input", "task-input", "partial_availability", "source_revision", -1),
        ("task-input", "task-input", "partial_availability", "content_verified", 1),
        ("task-output", "task-output", "routine_output", "outputs", None),
    ],
)
def test_invalid_wire_fields_are_rejected(family, file, record, field, invalid):
    value = example(file, record)
    value[field] = invalid
    assert not validator(family).is_valid(value)


@pytest.mark.parametrize(
    ("record", "cls"),
    [
        ("task_observation", TaskStateObservation),
        ("routine_execution", ExecutionState),
        ("partial_input_summary", InputAvailabilityObservation),
    ],
)
def test_records_without_source_incarnation_id_are_rejected(record, cls):
    value = example("task-state", record)
    validator("task-state").validate(value)
    del value["source_incarnation_id"]

    assert not validator("task-state").is_valid(value)
    assert not validator("task-state", cls.__name__).is_valid(value)
    with pytest.raises(TypeError, match="source_incarnation_id"):
        decode(cls, value)


@pytest.mark.parametrize(
    ("identifier", "valid"),
    [("", False), (" \t\u0085\u3000", False)]
    + [
        (chr(codepoint), False)
        for codepoint in (
            *range(0x0009, 0x000E),
            *range(0x001C, 0x0021),
            0x0085,
            0x00A0,
            0x1680,
            *range(0x2000, 0x200B),
            0x2028,
            0x2029,
            0x202F,
            0x205F,
            0x3000,
        )
    ]
    + [
        (value, True)
        for value in (
            "\ufeff",
            "\u180e",
            "\u200b",
            "\u2060",
            "görev-1",
            "设备-🚀",
            "\u0085iş\u3000",
        )
    ],
)
def test_identifier_schema_and_python_models_share_the_v1_character_set(identifier, valid):
    assert validator("common", "Identifier").is_valid(identifier) is valid
    assert bool(identifier.strip()) is valid
    task = example("tasks", "routine_task")
    task["task_id"] = identifier
    if valid:
        assert decode(TaskDefinition, task).task_id == identifier
        assert ResourceRequirements(1, 1, 1, [identifier]).required_capabilities == {identifier}
    else:
        with pytest.raises(ValueError, match="task_id"):
            decode(TaskDefinition, task)
        with pytest.raises(ValueError, match="capability identifiers"):
            ResourceRequirements(1, 1, 1, [identifier])


def test_required_unknown_nullable_empty_and_zero_are_distinct():
    execution = example("task-state", "routine_execution")
    execution.pop("started_at")
    execution["finished_at"] = None
    execution["progress_bps"] = 0
    state = validator("task-state", "ExecutionState")
    state.validate(execution)
    assert not state.is_valid({**execution, "unknown_field": True})
    assert not state.is_valid(
        {key: val for key, val in execution.items() if key != "source_revision"}
    )
    bundle = example("task-output", "routine_output")
    output = validator("task-output")
    output.validate({**bundle, "outputs": []})
    assert not output.is_valid({key: val for key, val in bundle.items() if key != "outputs"})
    bundle["ownership_ref"]["unknown_field"] = 1
    assert not output.is_valid(bundle)


def test_defaults_are_annotations_and_chunk_layout_is_explicit():
    task = example("tasks", "routine_task")
    task.pop("dependency_task_ids")
    validator("task-state", "TaskDefinition").validate(task)
    assert "dependency_task_ids" not in task
    assert decode(TaskDefinition, task).dependency_task_ids == ()
    content = example("content", "events_content")
    del content["chunk_size_bytes"]
    assert not validator("content").is_valid(content)


@pytest.mark.parametrize("bad_hash", ["a" * 63, "a" * 65, "A" * 64, "g" * 64, "a" * 64 + "\n"])
def test_wire_hashes_are_canonical_lowercase_hex(bad_hash):
    assert not validator("common", "Sha256").is_valid(bad_hash)


def test_content_schema_checks_empty_shape_and_exact_chunk_items():
    content = example("content", "events_content")
    empty = {
        **content,
        "size_bytes": 0,
        "chunks": [],
        "content_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    }
    check = validator("content")
    check.validate(empty)
    assert not check.is_valid({**empty, "content_hash": content["content_hash"]})
    assert not check.is_valid({**content, "chunks": []})
    assert not check.is_valid({**empty, "chunks": content["chunks"]})
    assert not check.is_valid({**content, "chunks": [{**content["chunks"][0], "size_bytes": 0}]})


def test_node_observation_requires_unique_reported_hashes():
    report = example("task-input", "partial_availability")
    check = validator("task-input", "NodeContentAvailability")
    check.validate(report)
    report["verified_chunk_hashes"] *= 2
    assert not check.is_valid(report)


def test_ownership_union_requires_explicit_compatible_kind():
    check = validator("authority", "OwnershipReference")
    routine = example("task-output", "routine_output")["ownership_ref"]
    critical = example("task-output", "critical_output")["ownership_ref"]
    for record in (routine, critical):
        check.validate(record)
        assert not check.is_valid({key: val for key, val in record.items() if key != "kind"})
    assert not check.is_valid({**routine, "kind": critical["kind"]})
    assert not check.is_valid({**critical, "kind": routine["kind"]})


def authority_variant(security, event_type):
    event = example("authority", f"{security}_grant")
    bundle = example("task-output", f"{security}_output")
    ref = bundle["ownership_ref"]
    if event_type == "ownership_transferred":
        if security == "routine":
            event["payload"]["predecessor_claim"] = {**ref, "claim_id": "older-claim"}
        else:
            event["payload"]["scope"] = "transfer_ownership"
            event["payload"]["predecessor_authorization"] = {
                **ref,
                "authorization_id": "older-auth",
            }
    elif event_type in {"ownership_released", "ownership_revoked"}:
        event["payload"] = ref
    elif event_type == "lease_renewed":
        event["payload"] = {
            **example("authority", "lease_renewal")["payload"],
            "ownership_ref": ref,
        }
    elif event_type == "result_accepted":
        event["payload"] = example("authority", f"{security}_acceptance")["payload"]
    elif event_type == "cancellation_confirmed":
        event["payload"] = {"request_id": "request-1", "ownership_ref": ref}
    event["event_type"] = event_type
    return event


@pytest.mark.parametrize("security", ["routine", "critical"])
@pytest.mark.parametrize("event_type", [member.value for member in authority.AuthorityEventType])
def test_all_authority_event_payload_combinations(security, event_type):
    event = authority_variant(security, event_type)
    check = validator("authority", "AuthorityEvent")
    check.validate(event)
    model = decode(authority.AuthorityEvent, event)
    wire = to_wire(model)
    check.validate(wire)
    assert decode(authority.AuthorityEvent, wire) == model
    opposite = "critical" if security == "routine" else "routine"
    assert not check.is_valid({**event, "security_class": opposite})
    other_payload = (
        example("authority", f"{security}_acceptance")["payload"]
        if event_type == "cancellation_confirmed"
        else {"request_id": "request-2"}
    )
    assert not check.is_valid({**event, "payload": other_payload})


def test_authority_lineage_and_optional_cancellation_reference():
    check = validator("authority", "AuthorityEvent")
    routine = authority_variant("routine", "ownership_transferred")
    critical = authority_variant("critical", "ownership_transferred")
    assert not check.is_valid({**routine, "event_type": "ownership_granted"})
    assert not check.is_valid({**critical, "event_type": "ownership_granted"})
    assert not check.is_valid(
        {**routine, "payload": {**routine["payload"], "predecessor_claim": None}}
    )
    assert not check.is_valid(
        {**critical, "payload": {**critical["payload"], "predecessor_authorization": None}}
    )
    renewal = example("authority", "lease_renewal")
    assert not check.is_valid({**renewal, "payload": example("authority", "first_lease")})
    cancel = authority_variant("critical", "cancellation_confirmed")
    check.validate({**cancel, "payload": {"request_id": "request-1"}})
    check.validate({**cancel, "payload": {"request_id": "request-1", "ownership_ref": None}})
    request = {
        "request_id": "request-1",
        "task_id": cancel["task_id"],
        "requester_node_id": "worker-b",
        "requested_at": cancel["issued_at"],
    }
    validator("authority").validate(request)
    assert to_wire(decode(authority.CancellationRequest, request)) == request


def test_readiness_states_keep_unknown_values_distinct_from_zero():
    check = validator("task-input", "InputReadiness")
    unknown = example("task-input", "unknown_readiness")
    assert not check.is_valid({**unknown, "missing_logical_bytes": 0})
    assert not validator("task-input").is_valid(unknown)
    for status in ("unresolved_input", "manifest_unknown"):
        check.validate({**unknown, "status": status, "manifest": None})
    full = example("task-input", "full_readiness")
    assert not check.is_valid({**full, "missing_chunk_positions": [0]})
    assert not check.is_valid({**full, "status": "awaiting_content_verification"})
    pending = {
        **full,
        "status": "awaiting_content_verification",
        "observation": {**full["observation"], "content_verified": False},
    }
    check.validate(pending)
    no_chunks = {
        **pending,
        "status": "no_verified_chunks",
        "verified_chunk_positions": [],
        "missing_chunk_positions": [0, 1],
        "available_verified_bytes": 0,
        "missing_logical_bytes": 3,
        "observation": {**pending["observation"], "verified_chunk_hashes": []},
    }
    check.validate(no_chunks)


@pytest.mark.parametrize(
    ("label", "field", "value", "error_field"),
    [
        ("full_readiness", "node_id", "worker-c", "node_id"),
        ("partial_readiness", "missing_chunk_positions", [2], "missing_chunk_positions"),
        ("partial_readiness", "missing_chunk_positions", [0], "missing_chunk_positions"),
        ("partial_readiness", "available_verified_bytes", 1, "available_verified_bytes"),
        ("full_readiness", "chunk_size_bytes", 3, "chunk_size_bytes"),
    ],
)
def test_readiness_decode_rejects_conflicts_that_pass_structural_schema(
    label, field, value, error_field
):
    wire = {**example("task-input", label), field: value}
    validator("task-input", "InputReadiness").validate(wire)
    with pytest.raises(ValueError, match=error_field):
        decode(InputReadiness, wire)


def test_local_derived_policy_schema_matches_model_output():
    policy = resolve_task_policy(TaskSecurityClass.CRITICAL, TaskTransferability.CHECKPOINT)
    wire = to_wire(policy)
    validator("task-state", "TaskPolicyRequirements").validate(wire)
    assert decode(TaskPolicyRequirements, wire) == policy
    assert not validator("task-state").is_valid(wire)


def test_schema_validity_does_not_replace_python_invariants():
    data = example("tasks", "routine_task")
    data["priority"] = 30.0  # A mathematical integer for JSON Schema.
    validator("task-state", "TaskDefinition").validate(data)
    with pytest.raises(TypeError, match="priority"):
        decode(TaskDefinition, data)

    content = example("content", "events_content")
    content["size_bytes"] += 1
    validator("content").validate(content)
    with pytest.raises(ValueError, match="sum of chunk sizes"):
        decode(ContentManifest, content)

    event = example("authority", "routine_grant")
    event["payload"]["task_id"] = "different-task"
    validator("authority").validate(event)
    with pytest.raises(ValueError, match="task_id"):
        decode(authority.AuthorityEvent, event)


def test_example_dag_outputs_and_local_readiness_have_consistent_references():
    routine = decode(TaskDefinition, example("tasks", "routine_task"))
    critical = decode(TaskDefinition, example("tasks", "critical_task"))
    validate_task_dependencies([routine, critical])

    for security in ("routine", "critical"):
        bundle = decode(OutputManifest, example("task-output", f"{security}_output"))
        grant = decode(authority.AuthorityEvent, example("authority", f"{security}_grant"))
        accepted = decode(authority.AuthorityEvent, example("authority", f"{security}_acceptance"))
        attempt = decode(ExecutionState, example("task-state", f"{security}_execution"))
        validate_output_execution(bundle, attempt)
        validate_output_acceptance(bundle, accepted)
        validate_output_ownership(bundle, grant.payload)

    initial_lease = decode(Lease, example("authority", "first_lease"))
    renewal = decode(authority.AuthorityEvent, example("authority", "lease_renewal")).payload
    assert renewal.predecessor_lease_id == initial_lease.lease_id
    assert renewal.ownership_ref == initial_lease.ownership_ref
    content = decode(ContentManifest, example("content", "events_content"))
    summary = decode(ContentManifest, example("content", "summary_content"))
    assert verify_content(content, (b"ab", b"c"))
    assert verify_content(summary, (b"xy", b"z"))
    validate_input_binding(
        routine,
        decode(InputBinding, example("task-input", "direct_binding")),
        summary,
        chunk_size_bytes=2,
    )
    binding = decode(InputBinding, example("task-input", "dependent_binding"))
    validate_input_binding(
        critical,
        binding,
        content,
        chunk_size_bytes=2,
        producer_manifest=decode(OutputManifest, example("task-output", "routine_output")),
        accepted_result=decode(
            authority.AuthorityEvent, example("authority", "routine_acceptance")
        ),
    )
    for label in ("partial_readiness", "unknown_readiness", "full_readiness"):
        expected = decode(InputReadiness, example("task-input", label))
        actual = assess_input_readiness(
            expected.node_id,
            critical.task_id,
            binding.input_id,
            chunk_size_bytes=2,
            binding=binding,
            manifest=content,
            observation=expected.observation,
        )
        assert actual == expected
    partial = decode(InputReadiness, example("task-input", "partial_readiness"))
    assert derive_input_availability_observation(
        partial, source_incarnation_id="worker-b-boot1", source_revision=8
    ) == decode(
        InputAvailabilityObservation,
        example("task-state", "partial_input_summary"),
    )
