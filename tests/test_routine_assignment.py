from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from itertools import permutations
from threading import Barrier

import pytest

from edge_middleware.models.ownership import RoutineOwnershipClaim
from edge_middleware.models.resource_requirements import ResourceRequirements
from edge_middleware.models.task_definition import TaskDefinition
from edge_middleware.models.task_lifecycle import TaskStatus
from edge_middleware.models.task_policy import TaskSecurityClass, TaskTransferability
from edge_middleware.routine_assignment import LocalBid, RoutineAssignmentEngine


@pytest.fixture
def task():
    return TaskDefinition(
        task_id="task-1",
        task_type="aggregate",
        security_class=TaskSecurityClass.ROUTINE,
        transferability=TaskTransferability.RESTART,
        resource_requirements=ResourceRequirements(250, 128 * 1024**2, 1500),
        priority=25,
        created_at=datetime(2026, 11, 26, 9, tzinfo=UTC),
    )


def test_coordinator_suggestion_selects_a_valid_local_bid(task):
    status, claim = RoutineAssignmentEngine().assign_initial(
        task,
        TaskStatus.CREATED,
        [LocalBid(task.task_id, "worker-a"), LocalBid(task.task_id, "worker-z")],
        coordinator_suggestion="worker-z",
    )

    assert status is TaskStatus.ASSIGNED
    assert isinstance(claim, RoutineOwnershipClaim)
    assert claim.owner_node_id == "worker-z"
    assert claim.task_id == task.task_id
    assert claim.execution_id is None
    assert claim.predecessor_claim is None


@pytest.mark.parametrize("suggestion", [None, "worker-missing", "worker-0"])
def test_local_selection_is_independent_of_bid_arrival_order(task, suggestion):
    bids = (
        LocalBid(task.task_id, "worker-a"),
        LocalBid(task.task_id, "worker-z"),
        LocalBid("another-task", "worker-0"),
    )
    for ordered_bids in permutations(bids):
        status, claim = RoutineAssignmentEngine().assign_initial(
            task, TaskStatus.CREATED, ordered_bids, coordinator_suggestion=suggestion
        )

        assert status is TaskStatus.ASSIGNED
        assert claim.owner_node_id == "worker-a"


@pytest.mark.parametrize("bids", [[], [LocalBid("another-task", "worker-a")]])
def test_no_bid_for_task_leaves_it_created_and_allows_retry(task, bids):
    engine = RoutineAssignmentEngine()
    assert engine.assign_initial(
        task, TaskStatus.CREATED, bids, coordinator_suggestion="worker-a"
    ) == (TaskStatus.CREATED, None)

    status, claim = engine.assign_initial(
        task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker-a")]
    )
    assert status is TaskStatus.ASSIGNED
    assert claim.owner_node_id == "worker-a"


def test_repeated_assignment_returns_the_same_claim_with_changed_bids(task):
    engine = RoutineAssignmentEngine()
    first_status, first_claim = engine.assign_initial(
        task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker-z")]
    )
    assert first_status is TaskStatus.ASSIGNED
    assert first_claim.owner_node_id == "worker-z"

    for status in (TaskStatus.CREATED, first_status):
        new_status, claim = engine.assign_initial(
            task,
            status,
            [LocalBid(task.task_id, "worker-a")],
            coordinator_suggestion="worker-a",
        )
        assert new_status is TaskStatus.ASSIGNED
        assert claim is first_claim


def test_concurrent_retries_return_one_claim(task):
    engine = RoutineAssignmentEngine()
    start = Barrier(2)

    def assign(worker_id):
        start.wait(timeout=5)
        return engine.assign_initial(
            task, TaskStatus.CREATED, [LocalBid(task.task_id, worker_id)]
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.map(assign, ("worker-a", "worker-z"))

    assert first[0] is second[0] is TaskStatus.ASSIGNED
    assert first[1] is second[1]


@pytest.mark.parametrize(
    "status", [TaskStatus.ASSIGNED, TaskStatus.RUNNING, TaskStatus.COMPLETED, TaskStatus.CANCELLED]
)
def test_initial_assignment_cannot_grant_ownership_after_created(task, status):
    engine = RoutineAssignmentEngine()
    assert engine.assign_initial(
        task, status, [LocalBid(task.task_id, "worker-a")]
    ) == (status, None)


@pytest.mark.parametrize("suggestion", [None, "worker-a"])
def test_critical_task_does_not_get_a_routine_claim(task, suggestion):
    critical_task = replace(task, security_class=TaskSecurityClass.CRITICAL)

    assert RoutineAssignmentEngine().assign_initial(
        critical_task,
        TaskStatus.CREATED,
        [LocalBid(critical_task.task_id, "worker-a")],
        coordinator_suggestion=suggestion,
    ) == (TaskStatus.CREATED, None)
