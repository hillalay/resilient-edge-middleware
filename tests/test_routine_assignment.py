from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from itertools import permutations
from threading import Barrier

import pytest

from edge_middleware.models.ownership import RoutineClaimRef, RoutineOwnershipClaim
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


class ManualClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return ManualClock()


@pytest.fixture
def engine(clock):
    return RoutineAssignmentEngine(timeout_seconds=10, clock=clock)


@pytest.fixture
def initial_claim(engine, task):
    status, claim = engine.assign_initial(task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker-a")])
    assert status is TaskStatus.ASSIGNED
    return claim


def claim_ref(claim):
    return RoutineClaimRef(claim.task_id, claim.owner_node_id, claim.claim_id)


def test_start_requires_the_current_claim_and_reuses_the_execution(engine, task, initial_claim):
    ref = claim_ref(initial_claim)
    assert engine.start_execution(replace(ref, task_id="another-task")) is None
    assert engine.start_execution(replace(ref, owner_node_id="worker-b")) is None
    assert engine.start_execution(replace(ref, claim_id="unknown-claim")) is None
    assert not engine.heartbeat(ref, "missing-execution")

    start = Barrier(2)

    def start_execution(_):
        start.wait(timeout=5)
        return engine.start_execution(ref)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, retry = executor.map(start_execution, range(2))

    assert first.execution_id is not None
    assert claim_ref(first) == ref
    assert retry is first
    assert initial_claim.execution_id is None
    assert engine.assign_initial(task, TaskStatus.CREATED, []) == (TaskStatus.RUNNING, first)


def test_timely_heartbeat_extends_the_window(engine, clock, task, initial_claim):
    ref = claim_ref(initial_claim)
    claim = engine.start_execution(ref)
    clock.advance(8)
    assert engine.heartbeat(ref, claim.execution_id)

    clock.advance(9)
    bids = [LocalBid(task.task_id, "worker-b")]
    assert engine.reassign_expired(task, bids) == (TaskStatus.RUNNING, claim)

    clock.advance(1)
    assert not engine.heartbeat(ref, claim.execution_id)
    assert engine.reassign_expired(task, bids)[0] is TaskStatus.ASSIGNED


@pytest.mark.parametrize("suggestion", [None, "worker-unavailable", "worker-a"])
def test_timeout_transfers_to_another_local_worker_and_rejects_stale_messages(
    engine, clock, task, initial_claim, suggestion
):
    ref_a = claim_ref(initial_claim)
    clock.advance(7)
    claim_a = engine.start_execution(ref_a)
    bids = [
        LocalBid(task.task_id, "worker-c"),
        LocalBid(task.task_id, "worker-a"),
        LocalBid(task.task_id, "worker-b"),
        LocalBid("another-task", "worker-0"),
    ]
    clock.advance(2)
    assert engine.reassign_expired(task, bids) == (TaskStatus.RUNNING, claim_a)

    clock.advance(1)
    status, assigned_b = engine.reassign_expired(task, bids, coordinator_suggestion=suggestion)
    assert status is TaskStatus.ASSIGNED
    assert assigned_b.owner_node_id == "worker-b"
    assert assigned_b.claim_id != claim_a.claim_id
    assert assigned_b.predecessor_claim == ref_a
    assert assigned_b.execution_id is None

    assert engine.start_execution(ref_a) is None
    assert not engine.heartbeat(ref_a, claim_a.execution_id)
    assert engine.assign_initial(task, TaskStatus.CREATED, bids) == (TaskStatus.ASSIGNED, assigned_b)

    ref_b = claim_ref(assigned_b)
    claim_b = engine.start_execution(ref_b)
    assert claim_b.execution_id is not None and claim_b.execution_id != claim_a.execution_id
    assert claim_b.predecessor_claim == ref_a
    clock.advance(9)
    assert not engine.heartbeat(ref_a, claim_a.execution_id)
    assert not engine.heartbeat(ref_b, claim_a.execution_id)
    assert engine.assign_initial(task, TaskStatus.ASSIGNED, bids) == (TaskStatus.RUNNING, claim_b)
    assert engine.reassign_expired(task, bids) == (TaskStatus.RUNNING, claim_b)

    clock.advance(1)
    status, claim_c = engine.reassign_expired(task, bids, coordinator_suggestion="worker-c")
    assert status is TaskStatus.ASSIGNED
    assert claim_c.owner_node_id == "worker-c"
    assert claim_c.predecessor_claim == ref_b


@pytest.mark.parametrize("started", [False, True])
def test_expired_claim_without_another_eligible_bid_preserves_state(
    engine, clock, task, initial_claim, started
):
    ref = claim_ref(initial_claim)
    claim = engine.start_execution(ref) if started else initial_claim
    expected_status = TaskStatus.RUNNING if started else TaskStatus.ASSIGNED
    clock.advance(10)
    bids = [LocalBid(task.task_id, "worker-a"), LocalBid("another-task", "worker-b")]

    status, current_claim = engine.reassign_expired(task, bids)
    assert status is expected_status
    assert current_claim is claim
    assert engine.start_execution(ref) is None
    if started:
        assert not engine.heartbeat(ref, claim.execution_id)

    status, replacement = engine.reassign_expired(task, [LocalBid(task.task_id, "worker-b")])
    assert status is TaskStatus.ASSIGNED
    assert replacement.predecessor_claim == ref


@pytest.mark.parametrize(
    "transferability", [TaskTransferability.CHECKPOINT, TaskTransferability.NON_TRANSFERABLE]
)
def test_restart_does_not_transfer_tasks_with_other_policies(engine, clock, task, transferability):
    protected_task = replace(task, transferability=transferability)
    _, claim = engine.assign_initial(
        protected_task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker-a")]
    )
    running_claim = engine.start_execution(claim_ref(claim))
    clock.advance(10)

    bids = [LocalBid(task.task_id, "worker-b")]
    assert engine.reassign_expired(protected_task, bids) == (TaskStatus.RUNNING, running_claim)
    assert engine.reassign_expired(task, bids) == (TaskStatus.RUNNING, running_claim)


def test_critical_task_cannot_use_timeout_reassignment(engine, clock, task, initial_claim):
    critical_task = replace(task, security_class=TaskSecurityClass.CRITICAL)
    clock.advance(10)
    bids = [LocalBid(task.task_id, "worker-b")]
    assert engine.reassign_expired(critical_task, bids) == (TaskStatus.CREATED, None)
    assert engine.assign_initial(task, TaskStatus.CREATED, bids) == (TaskStatus.ASSIGNED, initial_claim)


@pytest.mark.parametrize("elapsed", [9, 10])
def test_concurrent_heartbeat_and_reassignment_obey_the_deadline(
    engine, clock, task, initial_claim, elapsed
):
    ref = claim_ref(initial_claim)
    claim = engine.start_execution(ref)
    clock.advance(elapsed)
    ready = Barrier(2)

    def send_heartbeat():
        ready.wait(timeout=5)
        return engine.heartbeat(ref, claim.execution_id)

    def reassign():
        ready.wait(timeout=5)
        return engine.reassign_expired(task, [LocalBid(task.task_id, "worker-b")])

    with ThreadPoolExecutor(max_workers=2) as executor:
        renewed = executor.submit(send_heartbeat)
        outcome = executor.submit(reassign)
        status, current_claim = outcome.result()

    assert renewed.result() is (elapsed == 9)
    if elapsed == 9:
        assert (status, current_claim) == (TaskStatus.RUNNING, claim)
    else:
        assert status is TaskStatus.ASSIGNED
        assert current_claim.owner_node_id == "worker-b"


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_timeout_must_be_finite_and_positive(timeout):
    with pytest.raises(ValueError, match="timeout_seconds must be finite and positive"):
        RoutineAssignmentEngine(timeout_seconds=timeout)
