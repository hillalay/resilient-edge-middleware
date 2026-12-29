import json
from pathlib import Path

import pytest

from edge_middleware.models.authority_event import AuthorityEventType
from edge_middleware.models.authority_event_wire import authority_event_from_json
from edge_middleware.models.record_digest import canonical_json

EXAMPLES = json.loads(
    (Path(__file__).parents[2] / "schemas/v1/examples/authority.json").read_text(encoding="utf-8")
)
ROUTINE_REF = {
    "kind": "routine_claim",
    "task_id": "task-1",
    "owner_node_id": "node-a",
    "claim_id": "claim-1",
}
CRITICAL_REF = {
    "kind": "critical_authorization",
    "task_id": "task-1",
    "authorization_id": "authorization-1",
}


def make_payload(security_class, event_type):
    reference = ROUTINE_REF if security_class == "routine" else CRITICAL_REF
    transfer = event_type == "ownership_transferred"
    if event_type in ("ownership_released", "ownership_revoked"):
        return reference
    if event_type == "lease_renewed":
        return {
            "lease_id": "lease-2",
            "ownership_ref": reference,
            "issuer_node_id": "node-a",
            "issued_at": "2026-11-26T09:00:00.500000Z",
            "duration_ms": 1000,
            "predecessor_lease_id": "lease-1",
        }
    if event_type == "result_accepted":
        return {
            "execution_id": "attempt-1",
            "output_manifest_id": "manifest-1",
            "ownership_ref": reference,
        }
    if event_type == "cancellation_confirmed":
        return {"request_id": "request-1", "ownership_ref": reference}
    if security_class == "routine":
        return {
            "claim_id": "claim-2",
            "task_id": "task-1",
            "owner_node_id": "node-ğ",
            "execution_id": None,
            "predecessor_claim": reference if transfer else None,
        }
    return {
        "authorization_id": "authorization-2",
        "task_id": "task-1",
        "owner_node_id": "node-b",
        "membership_configuration_id": "cfg-1",
        "fencing_token": 2**53 - 1,
        "scope": "transfer_ownership" if transfer else "grant_ownership",
        "quorum_decision_ref": {"decision_id": "decision-1"},
        "predecessor_authorization": reference if transfer else None,
    }


def make_data(security_class="routine", event_type="ownership_released"):
    return {
        "event_id": "event-1",
        "task_id": "task-1",
        "security_class": security_class,
        "event_type": event_type,
        "issuer_node_id": "node-a",
        "issued_at": "2026-11-26T09:00:00Z",
        "payload": make_payload(security_class, event_type),
    }


@pytest.mark.parametrize("security_class", ["routine", "critical"])
@pytest.mark.parametrize("event_type", [member.value for member in AuthorityEventType])
def test_every_event_kind_survives_a_round_trip(security_class, event_type):
    data = make_data(security_class, event_type)
    text = canonical_json(authority_event_from_json(json.dumps(data)))

    assert json.loads(text) == data
    assert canonical_json(authority_event_from_json(text)) == text


@pytest.mark.parametrize("name", [n for n, value in EXAMPLES.items() if "event_type" in value])
def test_schema_examples_can_be_read(name):
    event = authority_event_from_json(json.dumps(EXAMPLES[name]))

    assert event.event_id == EXAMPLES[name]["event_id"]


def test_absent_optional_reference_is_accepted():
    data = make_data(event_type="cancellation_confirmed")
    del data["payload"]["ownership_ref"]

    assert authority_event_from_json(json.dumps(data)).payload.ownership_ref is None


@pytest.mark.parametrize(
    "changes",
    [
        {"event_type": "unknown"},
        {"security_class": "critical"},
        {"issued_at": "2026-11-26T09:00:00"},
        {"issued_at": 0},
        {"extra": 1},
        {"payload": None},
        {"payload": []},
        {"payload": {**ROUTINE_REF, "kind": "unknown"}},
        {"payload": {**ROUTINE_REF, "extra": 1}},
        {"payload": {key: ROUTINE_REF[key] for key in ("task_id", "owner_node_id", "claim_id")}},
    ],
)
def test_malformed_events_are_rejected(changes):
    with pytest.raises(ValueError, match="not a valid authority event"):
        authority_event_from_json(json.dumps({**make_data(), **changes}))


@pytest.mark.parametrize("text", ["", "[]", "null", '"event"', "{}", '{"event_id": "a"'])
def test_text_that_is_not_an_event_object_is_rejected(text):
    with pytest.raises(ValueError, match="not a valid authority event"):
        authority_event_from_json(text)


def test_repeated_json_fields_are_rejected():
    text = json.dumps(make_data()).replace('"event_id"', '"event_id": "hidden", "event_id"', 1)

    with pytest.raises(ValueError, match="duplicate JSON field"):
        authority_event_from_json(text)
