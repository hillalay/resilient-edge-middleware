"""Rebuild an authority event from its v1 JSON form."""

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

from edge_middleware.models.authority_event import (
    AuthorityEvent,
    AuthorityEventType,
    AuthorityPayload,
    CancellationConfirmation,
    ResultAcceptance,
)
from edge_middleware.models.lease import Lease
from edge_middleware.models.ownership import (
    CriticalOwnershipEvidence,
    CriticalOwnershipScope,
    OwnershipReference,
    QuorumDecisionRef,
    RoutineOwnershipClaim,
)
from edge_middleware.models.record_digest import REFERENCE_KINDS
from edge_middleware.models.task_policy import TaskSecurityClass

type _Json = dict[str, Any]

_REFERENCE_TYPES = {kind: cls for cls, kind in REFERENCE_KINDS.items()}


def authority_event_from_json(text: str) -> AuthorityEvent:
    """Parse an event and validate it with the model constructors.

    Raise ValueError for anything that is not exactly one well-formed event.
    """
    try:
        data = json.loads(text, object_pairs_hook=_unique_fields)
        event_type = AuthorityEventType(data["event_type"])
        security_class = TaskSecurityClass(data["security_class"])
        return AuthorityEvent(
            **{
                **data,
                "event_type": event_type,
                "security_class": security_class,
                "issued_at": datetime.fromisoformat(data["issued_at"]),
                "payload": _payload(event_type, security_class, data["payload"]),
            }
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"not a valid authority event: {error!r}") from error


def _unique_fields(pairs: list[tuple[str, Any]]) -> _Json:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON field")
    return fields


def _payload(
    event_type: AuthorityEventType, security_class: TaskSecurityClass, data: _Json
) -> AuthorityPayload:
    match event_type:
        case AuthorityEventType.OWNERSHIP_RELEASED | AuthorityEventType.OWNERSHIP_REVOKED:
            return _reference(data)
        case AuthorityEventType.LEASE_RENEWED:
            converted = _convert(data, issued_at=datetime.fromisoformat, ownership_ref=_reference)
            return Lease(**converted)
        case AuthorityEventType.RESULT_ACCEPTED:
            return ResultAcceptance(**_convert(data, ownership_ref=_reference))
        case AuthorityEventType.CANCELLATION_CONFIRMED:
            return CancellationConfirmation(**_convert(data, ownership_ref=_reference))
        case AuthorityEventType.OWNERSHIP_GRANTED | AuthorityEventType.OWNERSHIP_TRANSFERRED:
            if security_class is TaskSecurityClass.ROUTINE:
                return RoutineOwnershipClaim(**_convert(data, predecessor_claim=_reference))
            return CriticalOwnershipEvidence(
                **_convert(
                    data,
                    scope=CriticalOwnershipScope,
                    quorum_decision_ref=lambda value: QuorumDecisionRef(**value),
                    predecessor_authorization=_reference,
                )
            )


def _reference(data: _Json) -> OwnershipReference:
    values = dict(data)
    return _REFERENCE_TYPES[values.pop("kind")](**values)


def _convert(data: _Json, **converters: Callable[[Any], object]) -> _Json:
    """Convert the named fields, leaving absent and null ones to the constructor."""
    return {
        name: converters[name](value) if name in converters and value is not None else value
        for name, value in data.items()
    }
