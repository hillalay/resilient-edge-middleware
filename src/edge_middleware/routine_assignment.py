"""Local assignment and execution ownership for routine tasks."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from math import isfinite
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import uuid4

from edge_middleware.models._observation_validation import validate_identifier
from edge_middleware.models.authority_event import AuthorityEvent, AuthorityEventType, ResultAcceptance
from edge_middleware.models.content_manifest import ContentManifest, verify_content
from edge_middleware.models.execution_state import ExecutionState, ExecutionStatus
from edge_middleware.models.ownership import RoutineClaimRef, RoutineOwnershipClaim
from edge_middleware.models.task_definition import TaskDefinition
from edge_middleware.models.task_io import (
    InputBinding,
    OutputEntry,
    OutputManifest,
    validate_input_binding,
    validate_output_acceptance,
    validate_output_execution,
    validate_output_ownership,
)
from edge_middleware.models.task_lifecycle import TaskStatus, TransitionIntent, is_valid_transition
from edge_middleware.models.task_policy import TaskSecurityClass, TaskTransferability

type _ManifestIdentity = tuple[str, tuple[OutputEntry, ...]]
type ContentVerification = Literal["not_checked", "not_required", "missing", "invalid", "verified"]


@dataclass(frozen=True, slots=True)
class LocalBid:
    """An offer from a worker already checked for eligibility and reachability."""

    task_id: str
    worker_node_id: str

    def __post_init__(self) -> None:
        validate_identifier(self.task_id, "task_id")
        validate_identifier(self.worker_node_id, "worker_node_id")


@dataclass(frozen=True, slots=True)
class RoutineResultDecision:
    """Candidate outcome and evidence, plus the recorded winner when applicable."""

    outcome: Literal["accepted", "duplicate", "conflict", "rejected"]
    reason: str | None = None
    event: AuthorityEvent | None = None
    manifest: OutputManifest | None = None
    candidate_verification: ContentVerification = "not_checked"

    @property
    def accepted_status(self) -> Literal["accepted"] | None:
        return "accepted" if self.event is not None else None


@dataclass(slots=True)
class _AcceptedResult:
    decision: RoutineResultDecision
    manifest_identities: dict[str, _ManifestIdentity]


@dataclass(slots=True)
class _RoutineTask:
    task: TaskDefinition
    status: TaskStatus = TaskStatus.CREATED
    claim: RoutineOwnershipClaim | None = None
    expires_at: float = 0.0
    previous_claims: dict[str, RoutineOwnershipClaim] = field(default_factory=dict)
    bindings: dict[str, InputBinding] = field(default_factory=dict)
    accepted: _AcceptedResult | None = None

    @property
    def claim_ref(self) -> RoutineClaimRef | None:
        claim = self.claim
        if claim is None:
            return None
        return RoutineClaimRef(claim.task_id, claim.owner_node_id, claim.claim_id)

    def retire_claim(self) -> None:
        if self.claim is not None and self.claim.execution_id is not None:
            self.previous_claims[self.claim.claim_id] = self.claim
        self.claim = None

    def matches_bindings(self, bindings: Sequence[InputBinding]) -> bool:
        if not isinstance(bindings, Sequence) or isinstance(bindings, (str, bytes, bytearray, memoryview)):
            return False
        supplied = {binding.input_id: binding for binding in bindings if type(binding) is InputBinding}
        return len(bindings) == len(supplied) == len(self.task.input_refs) and supplied == self.bindings


class RoutineAssignmentEngine:
    """Manage routine tasks and accept at most one result per task in this instance."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 30.0,
        clock: Callable[[], float] = monotonic,
        issuer_node_id: str = "local",
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        validate_identifier(issuer_node_id, "issuer_node_id")
        self._timeout_seconds = timeout_seconds
        self._clock = clock
        self._issuer_node_id = issuer_node_id
        self._tasks: dict[str, _RoutineTask] = {}
        self._lock = Lock()

    def assign_initial(
        self,
        task: TaskDefinition,
        current_status: TaskStatus,
        local_bids: Sequence[LocalBid],
        *,
        coordinator_suggestion: str | None = None,
    ) -> tuple[TaskStatus, RoutineOwnershipClaim | None]:
        """Assign a created task or return its current local assignment on retry."""
        if task.security_class is not TaskSecurityClass.ROUTINE:
            return current_status, None

        with self._lock:
            record = self._tasks.get(task.task_id)
            if record is not None and record.status in (TaskStatus.CANCELLED, TaskStatus.COMPLETED):
                return record.status, None
            can_assign = is_valid_transition(current_status, TaskStatus.ASSIGNED)
            if record is not None:
                if record.task != task:
                    return record.status, None
                if current_status in (TaskStatus.CANCELLED, TaskStatus.COMPLETED):
                    return record.status, None
                if record.claim is not None and (can_assign or current_status is TaskStatus.ASSIGNED):
                    return record.status, record.claim
            if not can_assign:
                return current_status, None

            worker_id = self._select_worker(task.task_id, local_bids, coordinator_suggestion)
            if worker_id is None:
                return current_status, None
            if record is None:
                record = _RoutineTask(task)
            return self._assign_locked(record, worker_id)

    def start_execution(
        self, claim_ref: RoutineClaimRef, *, input_bindings: Sequence[InputBinding] = ()
    ) -> RoutineOwnershipClaim | None:
        """Start an unexpired current claim or return its existing execution on retry."""
        with self._lock:
            record = self._tasks.get(claim_ref.task_id)
            if (
                record is None
                or record.claim is None
                or record.claim_ref != claim_ref
                or self._clock() >= record.expires_at
                or not record.matches_bindings(input_bindings)
            ):
                return None
            if record.status is TaskStatus.RUNNING:
                return record.claim
            if not is_valid_transition(record.status, TaskStatus.RUNNING):
                return None

            record.claim = replace(record.claim, execution_id=str(uuid4()))
            record.status = TaskStatus.RUNNING
            return record.claim

    def heartbeat(self, claim_ref: RoutineClaimRef, execution_id: str) -> bool:
        """Renew the timeout only for the current, still-live execution attempt."""
        with self._lock:
            record = self._tasks.get(claim_ref.task_id)
            if (
                record is None
                or record.claim is None
                or record.status is not TaskStatus.RUNNING
                or record.claim_ref != claim_ref
                or record.claim.execution_id != execution_id
            ):
                return False

            now = self._clock()
            if now >= record.expires_at:
                return False
            record.expires_at = now + self._timeout_seconds
            return True

    def reassign_expired(
        self,
        task: TaskDefinition,
        local_bids: Sequence[LocalBid],
        *,
        coordinator_suggestion: str | None = None,
    ) -> tuple[TaskStatus, RoutineOwnershipClaim | None]:
        """Return the local snapshot, replacing an expired claim if eligible."""
        if task.security_class is not TaskSecurityClass.ROUTINE:
            return TaskStatus.CREATED, None

        with self._lock:
            record = self._tasks.get(task.task_id)
            if record is None:
                return TaskStatus.CREATED, None
            if (
                record.claim is None
                or record.task != task
                or record.task.transferability is not TaskTransferability.RESTART
                or not is_valid_transition(
                    record.status, TaskStatus.ASSIGNED, intent=TransitionIntent.REASSIGN
                )
                or self._clock() < record.expires_at
            ):
                return record.status, record.claim

            worker_id = self._select_worker(
                task.task_id,
                local_bids,
                coordinator_suggestion,
                excluded_worker=record.claim.owner_node_id,
            )
            if worker_id is None:
                return record.status, record.claim
            return self._assign_locked(record, worker_id)

    def get_status(self, task_id: str) -> TaskStatus | None:
        """Return the recorded local state, or None for an unseen task."""
        with self._lock:
            record = self._tasks.get(task_id)
            return record.status if record is not None else None

    def get_stop_execution_ids(self, task_id: str) -> tuple[str, ...]:
        """Snapshot losing attempts after acceptance for the local execution layer."""
        with self._lock:
            record = self._tasks.get(task_id)
            if record is None or record.accepted is None:
                return ()
            manifest = record.accepted.decision.manifest
            assert manifest is not None
            winner = manifest.execution_id
            return tuple(
                claim.execution_id
                for claim in record.previous_claims.values()
                if claim.execution_id is not None and claim.execution_id != winner
            )

    def cancel_task(self, task: TaskDefinition) -> TaskStatus | None:
        """Record a routine cancellation, including before the first assignment."""
        if task.security_class is not TaskSecurityClass.ROUTINE:
            return None
        with self._lock:
            return self._cancel_locked(task)

    def _cancel_locked(self, task: TaskDefinition) -> TaskStatus:
        record = self._tasks.get(task.task_id)
        if record is None:
            record = _RoutineTask(task)
        if record.task != task:
            raise ValueError("task definition conflicts with the existing runtime record")
        if is_valid_transition(record.status, TaskStatus.CANCELLED, intent=TransitionIntent.CANCEL):
            record.retire_claim()
            record.status = TaskStatus.CANCELLED
            self._tasks[task.task_id] = record
        return record.status

    def bind_input(
        self, task: TaskDefinition, binding: InputBinding, content_manifest: ContentManifest
    ) -> None:
        """Pin one validated logical binding for all attempts of a routine task."""
        if task.security_class is not TaskSecurityClass.ROUTINE:
            raise ValueError("input binding requires a routine task")
        if type(binding) is not InputBinding or type(content_manifest) is not ContentManifest:
            raise TypeError("binding and content_manifest must be G-1.2 input and content models")
        with self._lock:
            record = self._tasks.get(task.task_id)
            if record is None:
                record = _RoutineTask(task)
            if record.task != task:
                raise ValueError("task definition conflicts with the existing runtime record")
            if record.status in (TaskStatus.CANCELLED, TaskStatus.COMPLETED):
                raise ValueError("cannot bind inputs for a terminal task")

            requirement = next((ref for ref in task.input_refs if ref.input_id == binding.input_id), None)
            producer_result = None
            if requirement is not None and requirement.producer_output is not None:
                producer = self._tasks.get(requirement.producer_output.producer_task_id)
                if producer is None or producer.accepted is None:
                    raise ValueError("input producer has no accepted result in this engine")
                producer_result = producer.accepted.decision
            validate_input_binding(
                task,
                binding,
                content_manifest,
                chunk_size_bytes=content_manifest.chunk_size_bytes,
                producer_manifest=producer_result.manifest if producer_result else None,
                accepted_result=producer_result.event if producer_result else None,
            )
            if record.bindings.setdefault(binding.input_id, binding) != binding:
                raise ValueError("conflicting input binding for this task")
            self._tasks[task.task_id] = record

    def accept_result(
        self,
        manifest: OutputManifest,
        execution: ExecutionState,
        *,
        sender_node_id: str,
        input_bindings: Sequence[InputBinding] = (),
        output_content: Mapping[str, tuple[ContentManifest, Sequence[bytes]]] | None = None,
    ) -> RoutineResultDecision:
        """Accept the first valid result, including from a previous started claim.

        The caller supplies the sender identity from its transport or local context.
        Output content is keyed by content hash and is verified before a new acceptance.
        """
        if type(manifest) is not OutputManifest:
            return RoutineResultDecision("rejected", "invalid_manifest")
        if type(manifest.ownership_ref) is not RoutineClaimRef:
            return RoutineResultDecision("rejected", "unsupported_task_class")
        if type(sender_node_id) is not str or sender_node_id != manifest.worker_node_id:
            return RoutineResultDecision("rejected", "sender_mismatch")

        with self._lock:
            record = self._tasks.get(manifest.task_id)
            if record is None:
                return RoutineResultDecision("rejected", "unknown_task")
            if record.status is TaskStatus.CANCELLED:
                return RoutineResultDecision("rejected", "task_cancelled")
            reference = manifest.ownership_ref
            claim = record.claim
            if claim is None or claim.claim_id != reference.claim_id:
                claim = record.previous_claims.get(reference.claim_id)
            if claim is None:
                return RoutineResultDecision("rejected", "unknown_ownership")
            if claim.execution_id is None:
                return RoutineResultDecision("rejected", "execution_not_started")
            try:
                validate_output_ownership(manifest, claim)
                validate_output_execution(manifest, execution)
            except (TypeError, ValueError) as error:
                return RoutineResultDecision("rejected", str(error))
            if execution.status is not ExecutionStatus.SUCCEEDED:
                return RoutineResultDecision("rejected", "execution_not_succeeded")
            if not record.matches_bindings(input_bindings):
                return RoutineResultDecision("rejected", "input_bindings_mismatch")

        manifest_id = manifest.output_manifest_id
        identity = (
            manifest.execution_id,
            tuple(sorted(manifest.outputs, key=lambda entry: entry.output_id)),
        )
        verification, content_error = self._verify_output_content(manifest, output_content)
        with self._lock:
            if record.status is TaskStatus.CANCELLED:
                return RoutineResultDecision("rejected", "task_cancelled", candidate_verification=verification)
            accepted = record.accepted
            if accepted is not None:
                return self._decide_after_acceptance(
                    accepted, manifest_id, identity, verification, content_error,
                    evidence_supplied=output_content is not None,
                )
            if content_error is not None:
                return RoutineResultDecision("rejected", content_error, candidate_verification=verification)

            status = record.status
            # A prior attempt already ran even if the current replacement hasn't started.
            if status is TaskStatus.ASSIGNED and is_valid_transition(status, TaskStatus.RUNNING):
                status = TaskStatus.RUNNING
            if not is_valid_transition(status, TaskStatus.COMPLETED):
                return RoutineResultDecision(
                    "rejected", "invalid_result_transition", candidate_verification=verification
                )

            event = AuthorityEvent(
                event_id=str(uuid4()),
                task_id=manifest.task_id,
                security_class=record.task.security_class,
                event_type=AuthorityEventType.RESULT_ACCEPTED,
                issuer_node_id=self._issuer_node_id,
                issued_at=datetime.now(UTC),
                payload=ResultAcceptance(manifest.execution_id, manifest.output_manifest_id, reference),
            )
            validate_output_acceptance(manifest, event)
            accepted = RoutineResultDecision(
                "accepted", event=event, manifest=manifest, candidate_verification=verification
            )
            record.retire_claim()
            record.accepted = _AcceptedResult(accepted, {manifest_id: identity})
            record.status = TaskStatus.COMPLETED
            return accepted

    @staticmethod
    def _decide_after_acceptance(
        result: _AcceptedResult,
        manifest_id: str,
        identity: _ManifestIdentity,
        verification: ContentVerification,
        content_error: str | None,
        *,
        evidence_supplied: bool,
    ) -> RoutineResultDecision:
        accepted = result.decision
        if result.manifest_identities.setdefault(manifest_id, identity) != identity:
            return replace(
                accepted, outcome="conflict", reason="manifest_conflict", candidate_verification=verification
            )
        if accepted.manifest is not None and manifest_id == accepted.manifest.output_manifest_id:
            if content_error is not None and evidence_supplied:
                return replace(
                    accepted, outcome="rejected", reason=content_error, candidate_verification=verification
                )
            if verification == accepted.candidate_verification:
                return accepted
            return replace(accepted, candidate_verification=verification)
        return replace(
            accepted, outcome="duplicate", reason=content_error, candidate_verification=verification
        )

    @staticmethod
    def _verify_output_content(
        manifest: OutputManifest,
        output_content: Mapping[str, tuple[ContentManifest, Sequence[bytes]]] | None,
    ) -> tuple[ContentVerification, str | None]:
        if not manifest.outputs:
            return "not_required", None
        if output_content is not None and not isinstance(output_content, Mapping):
            return "invalid", "output_content_invalid"
        for content_hash in {entry.content_hash for entry in manifest.outputs}:
            content = output_content.get(content_hash) if output_content is not None else None
            if content is None:
                return "missing", "output_content_missing"
            try:
                content_manifest, chunks = content
                if type(content_manifest) is not ContentManifest or content_manifest.content_hash != content_hash:
                    return "invalid", "output_content_manifest_mismatch"
                if not verify_content(content_manifest, chunks):
                    return "invalid", "output_content_invalid"
            except (TypeError, ValueError):
                return "invalid", "output_content_invalid"
        return "verified", None

    def _assign_locked(
        self, record: _RoutineTask, worker_id: str
    ) -> tuple[TaskStatus, RoutineOwnershipClaim]:
        claim = RoutineOwnershipClaim(
            claim_id=str(uuid4()),
            task_id=record.task.task_id,
            owner_node_id=worker_id,
            predecessor_claim=record.claim_ref,
        )
        expires_at = self._clock() + self._timeout_seconds
        record.retire_claim()
        record.status = TaskStatus.ASSIGNED
        record.claim = claim
        record.expires_at = expires_at
        self._tasks[record.task.task_id] = record
        return TaskStatus.ASSIGNED, claim

    @staticmethod
    def _select_worker(
        task_id: str,
        local_bids: Sequence[LocalBid],
        coordinator_suggestion: str | None,
        *,
        excluded_worker: str | None = None,
    ) -> str | None:
        worker_ids = {
            bid.worker_node_id
            for bid in local_bids
            if bid.task_id == task_id and bid.worker_node_id != excluded_worker
        }
        if coordinator_suggestion is not None and coordinator_suggestion in worker_ids:
            return coordinator_suggestion
        return min(worker_ids, default=None)
