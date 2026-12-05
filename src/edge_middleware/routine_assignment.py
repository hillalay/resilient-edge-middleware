"""Local first assignment for routine tasks."""

from collections.abc import Sequence
from dataclasses import dataclass
from threading import Lock
from uuid import uuid4

from edge_middleware.models._observation_validation import validate_identifier
from edge_middleware.models.ownership import RoutineOwnershipClaim
from edge_middleware.models.task_definition import TaskDefinition
from edge_middleware.models.task_lifecycle import TaskStatus, is_valid_transition
from edge_middleware.models.task_policy import TaskSecurityClass


@dataclass(frozen=True, slots=True)
class LocalBid:
    """An offer from a worker already checked for eligibility and reachability."""

    task_id: str
    worker_node_id: str

    def __post_init__(self) -> None:
        validate_identifier(self.task_id, "task_id")
        validate_identifier(self.worker_node_id, "worker_node_id")


class RoutineAssignmentEngine:
    """Keep one initial assignment per task in this local engine instance."""

    def __init__(self) -> None:
        self._claims: dict[str, RoutineOwnershipClaim] = {}
        self._lock = Lock()

    def assign_initial(
        self,
        task: TaskDefinition,
        current_status: TaskStatus,
        local_bids: Sequence[LocalBid],
        *,
        coordinator_suggestion: str | None = None,
    ) -> tuple[TaskStatus, RoutineOwnershipClaim | None]:
        """Return the resulting status and local initial claim, if applicable."""
        if task.security_class is not TaskSecurityClass.ROUTINE:
            return current_status, None

        with self._lock:
            claim = self._claims.get(task.task_id)
            if not is_valid_transition(current_status, TaskStatus.ASSIGNED):
                return current_status, claim if current_status is TaskStatus.ASSIGNED else None
            if claim is not None:
                return TaskStatus.ASSIGNED, claim

            worker_ids = {
                bid.worker_node_id for bid in local_bids if bid.task_id == task.task_id
            }
            if not worker_ids:
                return current_status, None

            if coordinator_suggestion is not None and coordinator_suggestion in worker_ids:
                worker_id = coordinator_suggestion
            else:
                worker_id = min(worker_ids)

            claim = RoutineOwnershipClaim(
                claim_id=str(uuid4()), task_id=task.task_id, owner_node_id=worker_id
            )
            self._claims[task.task_id] = claim
            return TaskStatus.ASSIGNED, claim
