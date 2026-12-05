"""Local assignment and execution ownership for routine tasks."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from math import isfinite
from threading import Lock
from time import monotonic
from uuid import uuid4

from edge_middleware.models._observation_validation import validate_identifier
from edge_middleware.models.ownership import RoutineClaimRef, RoutineOwnershipClaim
from edge_middleware.models.task_definition import TaskDefinition
from edge_middleware.models.task_lifecycle import TaskStatus, TransitionIntent, is_valid_transition
from edge_middleware.models.task_policy import TaskSecurityClass, TaskTransferability


@dataclass(frozen=True, slots=True)
class LocalBid:
    """An offer from a worker already checked for eligibility and reachability."""

    task_id: str
    worker_node_id: str

    def __post_init__(self) -> None:
        validate_identifier(self.task_id, "task_id")
        validate_identifier(self.worker_node_id, "worker_node_id")


@dataclass(frozen=True, slots=True)
class _LocalAssignment:
    status: TaskStatus
    claim: RoutineOwnershipClaim
    expires_at: float
    transferability: TaskTransferability

    @property
    def claim_ref(self) -> RoutineClaimRef:
        claim = self.claim
        return RoutineClaimRef(claim.task_id, claim.owner_node_id, claim.claim_id)


class RoutineAssignmentEngine:
    """Track current ownership and execution within this engine instance."""

    def __init__(
        self, *, timeout_seconds: float = 30.0, clock: Callable[[], float] = monotonic
    ) -> None:
        if not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        self._timeout_seconds = timeout_seconds
        self._clock = clock
        self._assignments: dict[str, _LocalAssignment] = {}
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
            assignment = self._assignments.get(task.task_id)
            can_assign = is_valid_transition(current_status, TaskStatus.ASSIGNED)
            if assignment is not None and (can_assign or current_status is TaskStatus.ASSIGNED):
                return assignment.status, assignment.claim
            if not can_assign:
                return current_status, None

            worker_id = self._select_worker(task.task_id, local_bids, coordinator_suggestion)
            if worker_id is None:
                return current_status, None
            return self._assign_locked(task, worker_id)

    def start_execution(self, claim_ref: RoutineClaimRef) -> RoutineOwnershipClaim | None:
        """Start an unexpired current claim or return its existing execution on retry."""
        with self._lock:
            assignment = self._assignments.get(claim_ref.task_id)
            if (
                assignment is None
                or assignment.claim_ref != claim_ref
                or self._clock() >= assignment.expires_at
            ):
                return None
            if assignment.status is TaskStatus.RUNNING:
                return assignment.claim
            if not is_valid_transition(assignment.status, TaskStatus.RUNNING):
                return None

            claim = replace(assignment.claim, execution_id=str(uuid4()))
            self._assignments[claim_ref.task_id] = replace(
                assignment, status=TaskStatus.RUNNING, claim=claim
            )
            return claim

    def heartbeat(self, claim_ref: RoutineClaimRef, execution_id: str) -> bool:
        """Renew the timeout only for the current, still-live execution attempt."""
        with self._lock:
            assignment = self._assignments.get(claim_ref.task_id)
            if (
                assignment is None
                or assignment.status is not TaskStatus.RUNNING
                or assignment.claim_ref != claim_ref
                or assignment.claim.execution_id != execution_id
            ):
                return False

            now = self._clock()
            if now >= assignment.expires_at:
                return False
            self._assignments[claim_ref.task_id] = replace(
                assignment, expires_at=now + self._timeout_seconds
            )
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
            assignment = self._assignments.get(task.task_id)
            if assignment is None:
                return TaskStatus.CREATED, None
            if (
                assignment.transferability is not TaskTransferability.RESTART
                or task.transferability is not TaskTransferability.RESTART
                or not is_valid_transition(
                    assignment.status, TaskStatus.ASSIGNED, intent=TransitionIntent.REASSIGN
                )
                or self._clock() < assignment.expires_at
            ):
                return assignment.status, assignment.claim

            worker_id = self._select_worker(
                task.task_id,
                local_bids,
                coordinator_suggestion,
                excluded_worker=assignment.claim.owner_node_id,
            )
            if worker_id is None:
                return assignment.status, assignment.claim
            return self._assign_locked(task, worker_id, predecessor_claim=assignment.claim_ref)

    def _assign_locked(
        self,
        task: TaskDefinition,
        worker_id: str,
        *,
        predecessor_claim: RoutineClaimRef | None = None,
    ) -> tuple[TaskStatus, RoutineOwnershipClaim]:
        claim = RoutineOwnershipClaim(
            claim_id=str(uuid4()),
            task_id=task.task_id,
            owner_node_id=worker_id,
            predecessor_claim=predecessor_claim,
        )
        self._assignments[task.task_id] = _LocalAssignment(
            status=TaskStatus.ASSIGNED,
            claim=claim,
            expires_at=self._clock() + self._timeout_seconds,
            transferability=task.transferability,
        )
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
