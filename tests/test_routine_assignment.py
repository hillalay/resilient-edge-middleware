from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from itertools import permutations
from threading import Barrier, Event

import pytest

from edge_middleware import routine_assignment
from edge_middleware.models.authority_event import AuthorityEventType, ResultAcceptance
from edge_middleware.models.content_manifest import ChunkDescriptor, ContentManifest
from edge_middleware.models.execution_state import ExecutionState, ExecutionStatus
from edge_middleware.models.ownership import (
    CriticalAuthorizationRef,
    RoutineClaimRef,
    RoutineOwnershipClaim,
)
from edge_middleware.models.resource_requirements import ResourceRequirements
from edge_middleware.models.task_definition import (
    InputRequirementRef,
    ProducerOutputRef,
    TaskDefinition,
)
from edge_middleware.models.task_io import InputBinding, OutputEntry, OutputManifest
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
        return engine.assign_initial(task, TaskStatus.CREATED, [LocalBid(task.task_id, worker_id)])

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.map(assign, ("worker-a", "worker-z"))

    assert first[0] is second[0] is TaskStatus.ASSIGNED
    assert first[1] is second[1]


@pytest.mark.parametrize(
    "status", [TaskStatus.ASSIGNED, TaskStatus.RUNNING, TaskStatus.COMPLETED, TaskStatus.CANCELLED]
)
def test_initial_assignment_cannot_grant_ownership_after_created(task, status):
    engine = RoutineAssignmentEngine()
    assert engine.assign_initial(task, status, [LocalBid(task.task_id, "worker-a")]) == (
        status,
        None,
    )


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
    status, claim = engine.assign_initial(
        task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker-a")]
    )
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
    assert engine.assign_initial(task, TaskStatus.CREATED, bids) == (
        TaskStatus.ASSIGNED,
        assigned_b,
    )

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
    assert engine.assign_initial(task, TaskStatus.CREATED, bids) == (
        TaskStatus.ASSIGNED,
        initial_claim,
    )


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


def make_content(data):
    digest = sha256(data).hexdigest()
    return ContentManifest(digest, len(data), (ChunkDescriptor(digest, len(data)),))


def result_submission(claim, *, manifest_id=None, data=b"result", bindings=()):
    execution_id = claim.execution_id or "never-started"
    content = make_content(data)
    manifest = OutputManifest(
        manifest_id or f"output-{claim.owner_node_id}",
        claim.task_id,
        execution_id,
        claim.owner_node_id,
        claim_ref(claim),
        (OutputEntry("result", content.content_hash),),
    )
    return {
        "manifest": manifest,
        "execution": ExecutionState(
            claim.task_id,
            execution_id,
            claim.owner_node_id,
            ExecutionStatus.SUCCEEDED,
            source_revision=1,
            observed_at=datetime(2026, 11, 26, 9, 1, tzinfo=UTC),
        ),
        "sender_node_id": claim.owner_node_id,
        "input_bindings": bindings,
        "output_content": {content.content_hash: (content, (data,))},
    }


@pytest.fixture
def started_claim(engine, initial_claim):
    claim = engine.start_execution(claim_ref(initial_claim))
    assert claim is not None
    return claim


def reassign_to_worker_b(engine, task):
    status, claim = engine.reassign_expired(task, [LocalBid(task.task_id, "worker-b")])
    assert status is TaskStatus.ASSIGNED and claim is not None
    return claim


def test_acceptance_stores_one_event_and_reuses_it_on_retry(engine, task, started_claim):
    submission = result_submission(started_claim)
    accepted = engine.accept_result(**submission)
    assert accepted.outcome == "accepted"
    assert accepted.accepted_status == "accepted"
    assert accepted.candidate_verification == "verified"
    assert accepted.manifest is submission["manifest"]
    assert accepted.event.event_type is AuthorityEventType.RESULT_ACCEPTED
    assert accepted.event.issuer_node_id == "local"
    assert accepted.event.task_id == task.task_id
    assert accepted.event.payload == ResultAcceptance(
        started_claim.execution_id,
        submission["manifest"].output_manifest_id,
        claim_ref(started_claim),
    )
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED
    replay = engine.accept_result(**(submission | {"output_content": None}))
    assert replay.outcome == "duplicate"
    assert replay.accepted_status == "accepted"
    assert replay.candidate_verification == "missing"
    assert replay.event is accepted.event
    assert replay.manifest is accepted.manifest
    assert engine.cancel_task(task) is TaskStatus.COMPLETED


def test_expired_attempt_can_complete_when_no_replacement_is_available(
    engine, task, clock, started_claim
):
    clock.advance(10)
    assert engine.reassign_expired(task, []) == (TaskStatus.RUNNING, started_claim)
    assert engine.accept_result(**result_submission(started_claim)).outcome == "accepted"
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED


def test_old_attempt_can_complete_before_the_replacement_starts(engine, task, clock, started_claim):
    clock.advance(10)
    replacement = reassign_to_worker_b(engine, task)
    accepted = engine.accept_result(**result_submission(started_claim))
    assert accepted.outcome == "accepted"
    assert accepted.event.payload.execution_id == started_claim.execution_id
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED
    assert engine.start_execution(claim_ref(replacement)) is None


def test_multiple_reassignments_keep_the_first_attempt_eligible(engine, task, clock, started_claim):
    clock.advance(10)
    second = engine.start_execution(claim_ref(reassign_to_worker_b(engine, task)))
    clock.advance(10)
    status, third = engine.reassign_expired(task, [LocalBid(task.task_id, "worker-c")])
    assert status is TaskStatus.ASSIGNED
    assert third.predecessor_claim == claim_ref(second)

    accepted = engine.accept_result(**result_submission(started_claim))
    assert accepted.outcome == "accepted"
    assert accepted.event.payload.execution_id == started_claim.execution_id


@pytest.mark.parametrize("old_first", [True, False])
def test_first_valid_result_wins_after_both_attempts_start(
    engine, task, clock, started_claim, old_first
):
    clock.advance(10)
    replacement = engine.start_execution(claim_ref(reassign_to_worker_b(engine, task)))
    first, second = (started_claim, replacement) if old_first else (replacement, started_claim)
    submission = result_submission(first)
    winner = engine.accept_result(**submission)
    loser = engine.accept_result(**result_submission(second))
    assert winner.outcome == "accepted"
    assert winner.manifest.worker_node_id == first.owner_node_id
    assert loser.outcome == "duplicate"
    assert loser.event is winner.event
    assert loser.manifest is winner.manifest
    replay = engine.accept_result(**submission)
    assert replay.outcome == "duplicate"
    assert replay.event is winner.event
    assert replay.manifest is winner.manifest


@pytest.mark.parametrize(
    ("case", "outcomes"),
    [
        ("different_keys", ["accepted", "duplicate"]),
        ("same_key", ["accepted", "conflict"]),
        ("identical_retry", ["accepted", "duplicate"]),
    ],
)
def test_concurrent_submissions_commit_only_one_event(
    engine, task, clock, started_claim, monkeypatch, case, outcomes
):
    clock.advance(10)
    replacement = engine.start_execution(claim_ref(reassign_to_worker_b(engine, task)))
    manifest_id = "shared" if case == "same_key" else None
    first = result_submission(started_claim, manifest_id=manifest_id)
    second = (
        first
        if case == "identical_retry"
        else result_submission(replacement, manifest_id=manifest_id)
    )
    barrier = Barrier(2)
    verify_content = routine_assignment.verify_content

    def verify_concurrently(*args):
        barrier.wait(timeout=5)
        return verify_content(*args)

    monkeypatch.setattr(routine_assignment, "verify_content", verify_concurrently)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [
            pool.submit(engine.accept_result, **submission) for submission in (first, second)
        ]
        decisions = [submission.result(timeout=5) for submission in pending]

    assert sorted(decision.outcome for decision in decisions) == outcomes
    assert all(decision.accepted_status == "accepted" for decision in decisions)
    assert all(decision.candidate_verification == "verified" for decision in decisions)
    assert decisions[0].event is decisions[1].event
    assert decisions[0].manifest is decisions[1].manifest
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED


def test_manifest_id_conflict_cannot_replace_the_accepted_output(engine, started_claim):
    original = result_submission(started_claim, manifest_id="one", data=b"a")
    accepted = engine.accept_result(**original)
    conflicting = engine.accept_result(
        **result_submission(started_claim, manifest_id="one", data=b"b")
    )
    assert (conflicting.outcome, conflicting.reason) == ("conflict", "manifest_conflict")
    assert conflicting.event is accepted.event
    digest, (content, _) = next(iter(original["output_content"].items()))
    tampered_retry = original | {"output_content": {digest: (content, (b"b",))}}
    retry = engine.accept_result(**tampered_retry)
    assert (retry.outcome, retry.reason) == ("duplicate", "output_content_invalid")
    assert retry.candidate_verification == "invalid"
    assert retry.event is accepted.event
    verified_retry = engine.accept_result(**original)
    assert (verified_retry.outcome, verified_retry.candidate_verification) == (
        "duplicate",
        "verified",
    )
    assert verified_retry.event is accepted.event


def test_reordered_outputs_replay_the_same_acceptance_but_changed_named_content_conflicts(
    engine, started_claim
):
    original = result_submission(started_claim, data=b"a")
    extra = make_content(b"b")
    manifest = original["manifest"]
    second_output = OutputEntry("second", extra.content_hash)
    manifest = replace(manifest, outputs=(*manifest.outputs, second_output))
    original = original | {
        "manifest": manifest,
        "output_content": original["output_content"]
        | {
            extra.content_hash: (extra, (b"b",)),
        },
    }
    winner = engine.accept_result(**original)
    reordered = replace(manifest, outputs=manifest.outputs[::-1])
    replay = engine.accept_result(**(original | {"manifest": reordered}))
    assert replay.outcome == "duplicate"
    assert replay.event is winner.event
    assert replay.manifest is manifest
    first, second = manifest.outputs
    changed = replace(
        manifest,
        outputs=(
            replace(first, content_hash=second.content_hash),
            replace(second, content_hash=first.content_hash),
        ),
    )
    assert engine.accept_result(**(original | {"manifest": changed})).outcome == "conflict"


def test_manifest_id_is_scoped_to_the_logical_task(engine, task, started_claim):
    first = engine.accept_result(
        **result_submission(started_claim, manifest_id="shared", data=b"a")
    )
    other_task = replace(task, task_id="another-task")
    _, claim = engine.assign_initial(
        other_task, TaskStatus.CREATED, [LocalBid(other_task.task_id, started_claim.owner_node_id)]
    )
    other_execution = engine.start_execution(claim_ref(claim))
    second = engine.accept_result(
        **result_submission(other_execution, manifest_id="shared", data=b"b")
    )

    assert first.outcome == second.outcome == "accepted"
    assert first.event.event_id != second.event.event_id
    assert first.manifest.manifest_key == (task.task_id, "shared")
    assert second.manifest.manifest_key == (other_task.task_id, "shared")


@pytest.mark.parametrize("verification", ["missing", "invalid", "verified"])
def test_duplicate_reports_its_own_verification_and_preserves_the_winner(
    engine, task, clock, started_claim, verification
):
    clock.advance(10)
    replacement = engine.start_execution(claim_ref(reassign_to_worker_b(engine, task)))
    candidate = result_submission(replacement)
    if verification == "missing":
        candidate["output_content"] = None
    elif verification == "invalid":
        digest, (content, _) = next(iter(candidate["output_content"].items()))
        candidate["output_content"] = {digest: (content, (b"invalid",))}

    winner = engine.accept_result(**result_submission(started_claim))
    duplicate = engine.accept_result(**candidate)
    assert duplicate.outcome == "duplicate"
    assert duplicate.accepted_status == "accepted"
    assert duplicate.candidate_verification == verification
    assert duplicate.event is winner.event
    assert duplicate.manifest is winner.manifest
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED


def test_reuse_of_an_unverified_duplicate_manifest_key_with_changed_content_conflicts(
    engine, task, clock, started_claim
):
    clock.advance(10)
    replacement = engine.start_execution(claim_ref(reassign_to_worker_b(engine, task)))
    winner = engine.accept_result(**result_submission(started_claim))
    candidate = result_submission(replacement, manifest_id="loser", data=b"a")
    duplicate = engine.accept_result(**(candidate | {"output_content": None}))
    assert (duplicate.outcome, duplicate.candidate_verification) == ("duplicate", "missing")

    conflict = engine.accept_result(
        **result_submission(replacement, manifest_id="loser", data=b"b")
    )
    assert (conflict.outcome, conflict.reason) == ("conflict", "manifest_conflict")
    assert conflict.event is winner.event
    same_candidate = engine.accept_result(**candidate)
    assert (same_candidate.outcome, same_candidate.candidate_verification) == (
        "duplicate",
        "verified",
    )
    assert same_candidate.manifest is winner.manifest


@pytest.mark.parametrize(
    "field", ["task", "ownership", "worker", "execution", "report", "sender", "status"]
)
def test_result_rejects_invalid_execution_context(engine, task, started_claim, field):
    submission = result_submission(started_claim)
    manifest = submission["manifest"]
    reference = manifest.ownership_ref
    if field == "task":
        submission["manifest"] = replace(
            manifest, task_id="other", ownership_ref=replace(reference, task_id="other")
        )
    elif field == "ownership":
        submission["manifest"] = replace(
            manifest, ownership_ref=replace(reference, claim_id="unknown")
        )
    elif field == "worker":
        submission["manifest"] = replace(
            manifest,
            worker_node_id="other",
            ownership_ref=replace(reference, owner_node_id="other"),
        )
        submission["sender_node_id"] = "other"
    elif field == "execution":
        submission["manifest"] = replace(manifest, execution_id="unknown")
    elif field == "report":
        submission["execution"] = replace(submission["execution"], task_id="other")
    elif field == "sender":
        submission["sender_node_id"] = "other"
    else:
        submission["execution"] = replace(submission["execution"], status=ExecutionStatus.RUNNING)

    rejected = engine.accept_result(**submission)
    assert rejected.outcome == "rejected"
    assert rejected.candidate_verification == "not_checked"
    assert engine.get_status(task.task_id) is TaskStatus.RUNNING
    assert engine.accept_result(**result_submission(started_claim)).outcome == "accepted"


def test_unstarted_claim_cannot_submit_even_after_reassignment(engine, task, clock, initial_claim):
    submission = result_submission(initial_claim)
    decision = engine.accept_result(**submission)
    assert (decision.outcome, decision.reason) == ("rejected", "execution_not_started")
    clock.advance(10)
    reassign_to_worker_b(engine, task)
    decision = engine.accept_result(**submission)
    assert (decision.outcome, decision.reason) == ("rejected", "unknown_ownership")
    assert engine.get_status(task.task_id) is TaskStatus.ASSIGNED


def test_attempts_must_start_and_finish_with_pinned_logical_inputs(engine, task, clock):
    content = make_content(b"original")
    different = make_content(b"different")
    task = replace(task, input_refs=(InputRequirementRef("input"),))
    expected = InputBinding(task.task_id, "input", content.content_hash)
    alternate = replace(expected, content_hash=different.content_hash)
    _, initial = engine.assign_initial(
        task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker-a")]
    )
    assert engine.start_execution(claim_ref(initial), input_bindings=[expected]) is None
    engine.bind_input(task, expected, content)
    engine.bind_input(task, expected, content)
    with pytest.raises(ValueError, match="conflicting input binding"):
        engine.bind_input(task, alternate, different)

    first = engine.start_execution(claim_ref(initial), input_bindings=[expected])
    clock.advance(10)
    replacement = reassign_to_worker_b(engine, task)
    assert engine.start_execution(claim_ref(replacement), input_bindings=[alternate]) is None
    assert engine.start_execution(claim_ref(replacement), input_bindings=[expected]) is not None
    for invalid in ((), (alternate,), (expected, expected), (replace(expected, task_id="other"),)):
        decision = engine.accept_result(**result_submission(first, bindings=invalid))
        assert (decision.outcome, decision.reason) == ("rejected", "input_bindings_mismatch")
    assert (
        engine.accept_result(**result_submission(first, bindings=[expected])).outcome == "accepted"
    )


def test_producer_binding_requires_the_effectively_accepted_manifest(engine, task, started_claim):
    producer = result_submission(started_claim)
    content, _ = next(iter(producer["output_content"].values()))
    consumer = replace(
        task,
        task_id="consumer",
        input_refs=(
            InputRequirementRef("input", producer_output=ProducerOutputRef(task.task_id, "result")),
        ),
        dependency_task_ids=(task.task_id,),
    )
    binding = InputBinding(
        consumer.task_id, "input", content.content_hash, producer["manifest"].output_manifest_id
    )
    with pytest.raises(ValueError, match="no accepted result"):
        engine.bind_input(consumer, binding, content)
    assert engine.accept_result(**producer).outcome == "accepted"
    with pytest.raises(ValueError, match="conflicting input binding"):
        engine.bind_input(consumer, replace(binding, producer_output_manifest_id="other"), content)
    engine.bind_input(consumer, binding, content)
    assert engine.get_status(consumer.task_id) is TaskStatus.CREATED


def test_result_requires_verified_output_bytes_and_accepts_explicit_empty_output(
    engine, task, started_claim
):
    submission = result_submission(started_claim)
    digest, (content, _) = next(iter(submission["output_content"].items()))
    for evidence, reason in (
        (None, "output_content_missing"),
        ({digest: (make_content(b"other"), (b"other",))}, "output_content_manifest_mismatch"),
        ({digest: (content, (b"broken",))}, "output_content_invalid"),
    ):
        decision = engine.accept_result(**(submission | {"output_content": evidence}))
        assert (decision.outcome, decision.reason) == ("rejected", reason)
        assert engine.get_status(task.task_id) is TaskStatus.RUNNING

    empty = replace(submission["manifest"], outputs=())
    accepted = engine.accept_result(**(submission | {"manifest": empty, "output_content": None}))
    assert accepted.outcome == "accepted"
    assert accepted.candidate_verification == "not_required"


@pytest.mark.parametrize("during_verification", ["cancel", "observe_cancellation", "reassign"])
def test_state_change_during_result_verification_is_resolved_at_commit(
    engine, task, clock, started_claim, monkeypatch, during_verification
):
    started = Event()
    proceed = Event()
    verify_content = routine_assignment.verify_content

    def delayed_verification(*args):
        started.set()
        assert proceed.wait(timeout=5)
        return verify_content(*args)

    monkeypatch.setattr(routine_assignment, "verify_content", delayed_verification)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(engine.accept_result, **result_submission(started_claim))
        try:
            assert started.wait(timeout=5)
            if during_verification == "cancel":
                assert engine.cancel_task(task) is TaskStatus.CANCELLED
            elif during_verification == "observe_cancellation":
                assert engine.assign_initial(task, TaskStatus.CANCELLED, []) == (
                    TaskStatus.RUNNING,
                    None,
                )
            else:
                clock.advance(10)
                reassign_to_worker_b(engine, task)
        finally:
            proceed.set()
        result = pending.result(timeout=5)

    if during_verification == "cancel":
        assert (result.outcome, result.reason) == ("rejected", "task_cancelled")
        assert engine.get_status(task.task_id) is TaskStatus.CANCELLED
    else:
        assert result.outcome == "accepted"
        assert result.event.payload.execution_id == started_claim.execution_id
        assert engine.get_status(task.task_id) is TaskStatus.COMPLETED


@pytest.mark.parametrize("terminal", [TaskStatus.CANCELLED, TaskStatus.COMPLETED])
def test_terminal_runtime_record_blocks_start_heartbeat_and_reassignment(
    engine, task, clock, started_claim, terminal
):
    if terminal is TaskStatus.CANCELLED:
        assert engine.cancel_task(task) is terminal
    else:
        assert engine.accept_result(**result_submission(started_claim)).outcome == "accepted"
    clock.advance(10)
    bids = [LocalBid(task.task_id, "worker-b")]
    assert engine.reassign_expired(task, bids) == (terminal, None)
    assert engine.assign_initial(task, TaskStatus.CREATED, bids) == (terminal, None)
    assert engine.start_execution(claim_ref(started_claim)) is None
    assert not engine.heartbeat(claim_ref(started_claim), started_claim.execution_id)


def test_cancel_before_any_assignment_is_recorded(engine, task):
    assert engine.cancel_task(task) is TaskStatus.CANCELLED
    assert engine.cancel_task(task) is TaskStatus.CANCELLED
    assert engine.get_status(task.task_id) is TaskStatus.CANCELLED
    assert engine.assign_initial(
        task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker-a")]
    ) == (
        TaskStatus.CANCELLED,
        None,
    )


def test_terminal_status_observations_do_not_change_a_running_task(engine, task, started_claim):
    assert engine.assign_initial(task, TaskStatus.COMPLETED, []) == (TaskStatus.RUNNING, None)
    assert engine.assign_initial(task, TaskStatus.CANCELLED, []) == (TaskStatus.RUNNING, None)
    assert engine.get_status(task.task_id) is TaskStatus.RUNNING
    assert engine.accept_result(**result_submission(started_claim)).outcome == "accepted"


def test_cancelled_status_observation_does_not_create_a_terminal_task(engine, task):
    bids = [LocalBid(task.task_id, "worker-a")]
    assert engine.assign_initial(task, TaskStatus.CANCELLED, bids) == (TaskStatus.CANCELLED, None)
    assert engine.get_status(task.task_id) is None
    assert engine.assign_initial(task, TaskStatus.CREATED, bids)[0] is TaskStatus.ASSIGNED


def test_many_unstarted_reassignments_preserve_only_the_started_history(
    engine, task, clock, started_claim
):
    bids = [LocalBid(task.task_id, worker) for worker in ("worker-a", "worker-b")]
    previous = started_claim
    for _ in range(30):
        clock.advance(10)
        status, claim = engine.reassign_expired(task, bids)
        assert status is TaskStatus.ASSIGNED
        assert claim.predecessor_claim == claim_ref(previous)
        previous = claim

    assert engine._tasks[task.task_id].previous_claims == {started_claim.claim_id: started_claim}
    assert engine.accept_result(**result_submission(started_claim)).outcome == "accepted"


def test_stop_snapshot_contains_only_started_nonwinners_and_is_stable_on_retry(
    engine, task, clock, started_claim
):
    clock.advance(10)
    unstarted = reassign_to_worker_b(engine, task)
    clock.advance(10)
    _, claim_c = engine.reassign_expired(task, [LocalBid(task.task_id, "worker-c")])
    winner = engine.start_execution(claim_ref(claim_c))
    assert claim_c.predecessor_claim == claim_ref(unstarted)
    clock.advance(10)
    _, claim_d = engine.reassign_expired(task, [LocalBid(task.task_id, "worker-d")])
    runner = engine.start_execution(claim_ref(claim_d))

    assert engine.get_stop_execution_ids(task.task_id) == ()
    submission = result_submission(winner)
    accepted = engine.accept_result(**submission)
    assert accepted.outcome == "accepted"
    expected = (started_claim.execution_id, runner.execution_id)
    assert engine.get_stop_execution_ids(task.task_id) == expected
    assert engine.accept_result(**submission).event is accepted.event
    assert engine.get_stop_execution_ids(task.task_id) == expected


def test_critical_cancel_binding_and_result_are_outside_the_routine_engine(
    engine, task, started_claim
):
    critical = replace(task, security_class=TaskSecurityClass.CRITICAL)
    assert engine.cancel_task(critical) is None
    content = make_content(b"input")
    with pytest.raises(ValueError, match="routine task"):
        engine.bind_input(
            critical, InputBinding(task.task_id, "input", content.content_hash), content
        )
    submission = result_submission(started_claim)
    manifest = replace(
        submission["manifest"],
        ownership_ref=CriticalAuthorizationRef(task.task_id, "critical-grant"),
    )
    decision = engine.accept_result(**(submission | {"manifest": manifest}))
    assert (decision.outcome, decision.reason) == ("rejected", "unsupported_task_class")
    assert engine.get_status(task.task_id) is TaskStatus.RUNNING


@pytest.mark.parametrize("field", ["task_id", "worker_node_id"])
def test_bid_requires_both_identifiers(field):
    fields = {"task_id": "task", "worker_node_id": "worker"}
    del fields[field]
    with pytest.raises(TypeError, match=field):
        LocalBid(**fields)


@pytest.mark.parametrize("field", ["task_id", "worker_node_id"])
@pytest.mark.parametrize(
    ("value", "error"),
    [("", ValueError), (" \t", ValueError), (None, TypeError), (1, TypeError), (True, TypeError)],
)
def test_bid_rejects_invalid_identifiers(field, value, error):
    fields = {"task_id": "task", "worker_node_id": "worker"}
    fields[field] = value
    with pytest.raises(error, match=field):
        LocalBid(**fields)


@pytest.mark.parametrize(("suggestion", "expected"), [(None, "Z"), ("a", "a"), ("0", "Z")])
def test_duplicate_bids_do_not_weight_selection(engine, task, suggestion, expected):
    bids = [LocalBid(task.task_id, worker) for worker in ("a", "Z", "a", "a")]
    bids.extend([LocalBid("other", "0")] * 2)
    status, claim = engine.assign_initial(
        task, TaskStatus.CREATED, bids, coordinator_suggestion=suggestion
    )
    assert status is TaskStatus.ASSIGNED
    assert claim.owner_node_id == expected
    assert engine.get_status("other") is None


def test_conflicting_definition_cannot_replace_or_cancel_execution(engine, task, started_claim):
    changed = replace(task, priority=task.priority + 1)
    assert engine.assign_initial(changed, TaskStatus.CREATED, []) == (TaskStatus.RUNNING, None)
    with pytest.raises(ValueError):
        engine.cancel_task(changed)
    assert engine.get_status(task.task_id) is TaskStatus.RUNNING
    assert engine.start_execution(claim_ref(started_claim)) == started_claim


@pytest.mark.parametrize("started", [False, True])
def test_retries_cannot_renew_or_revive_claim(engine, task, clock, initial_claim, started):
    ref = claim_ref(initial_claim)
    current = engine.start_execution(ref) if started else initial_claim
    status = TaskStatus.RUNNING if started else TaskStatus.ASSIGNED
    bids = [LocalBid(task.task_id, "worker-b")]
    for elapsed, expired in [(4, False), (5, False), (1, True), (1, True)]:
        clock.advance(elapsed)
        assert engine.assign_initial(task, TaskStatus.CREATED, bids) == (status, current)
        assert engine.get_status(task.task_id) is status
        if expired:
            assert engine.start_execution(ref) is None
    _, replacement = engine.reassign_expired(task, bids)
    assert replacement.predecessor_claim == ref
    assert replacement.owner_node_id == "worker-b"


def test_unknown_reassignment_does_not_create_task(engine, task):
    bids = [LocalBid(task.task_id, "worker-b")]
    assert engine.reassign_expired(task, bids) == (TaskStatus.CREATED, None)
    assert engine.get_status(task.task_id) is None


@pytest.mark.parametrize("bad_evidence", ["non_mapping", "short_tuple", "bad_chunk"])
def test_invalid_evidence_does_not_reserve_manifest_key(engine, task, started_claim, bad_evidence):
    first = result_submission(started_claim, manifest_id="shared", data=b"first")
    digest, (content, _) = next(iter(first["output_content"].items()))
    first["output_content"] = {
        "non_mapping": [],
        "short_tuple": {digest: (content,)},
        "bad_chunk": {digest: (content, ("first",))},
    }[bad_evidence]
    rejected = engine.accept_result(**first)
    assert (rejected.outcome, rejected.reason) == ("rejected", "output_content_invalid")
    assert rejected.candidate_verification == "invalid"
    assert rejected.accepted_status is None
    assert engine.get_status(task.task_id) is TaskStatus.RUNNING

    valid = result_submission(started_claim, manifest_id="shared", data=b"second")
    accepted = engine.accept_result(**valid)
    assert accepted.outcome == "accepted"
    assert accepted.manifest == valid["manifest"]
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED


def test_invalid_manifest_and_late_sender_cannot_change_winner(engine, task, started_claim):
    submission = result_submission(started_claim)
    invalid = engine.accept_result(**(submission | {"manifest": {}}))
    assert (invalid.outcome, invalid.reason) == ("rejected", "invalid_manifest")
    assert engine.get_status(task.task_id) is TaskStatus.RUNNING
    winner = engine.accept_result(**submission)
    assert winner.outcome == "accepted"
    late = engine.accept_result(**(submission | {"sender_node_id": "other"}))
    assert (late.outcome, late.reason) == ("rejected", "sender_mismatch")
    assert late.accepted_status is None
    assert late.manifest is None
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED
    assert engine.accept_result(**submission).event is winner.event


def test_replays_preserve_winner_and_stop_list_after_conflict(engine, task, clock, started_claim):
    clock.advance(10)
    replacement = engine.start_execution(claim_ref(reassign_to_worker_b(engine, task)))
    submission = result_submission(replacement, manifest_id="shared")
    winner = engine.accept_result(**submission)
    assert winner.outcome == "accepted"
    stops = (started_claim.execution_id,)
    assert engine.get_stop_execution_ids(task.task_id) == stops
    old = result_submission(started_claim, manifest_id="shared")
    for candidate, expected in [
        (old, "conflict"),
        (submission, "duplicate"),
        (submission, "duplicate"),
    ]:
        decision = engine.accept_result(**candidate)
        assert decision.outcome == expected
        assert decision.accepted_status == "accepted"
        assert decision.event is winner.event
        assert decision.manifest is winner.manifest
        assert engine.get_status(task.task_id) is TaskStatus.COMPLETED
        assert engine.get_stop_execution_ids(task.task_id) == stops


def test_binding_guards_preserve_original_input(engine, task):
    task = replace(task, input_refs=(InputRequirementRef("input"),))
    content = make_content(b"input")
    binding = InputBinding(task.task_id, "input", content.content_hash)
    with pytest.raises(TypeError):
        engine.bind_input(task, binding, None)
    engine.bind_input(task, binding, content)
    with pytest.raises(ValueError):
        engine.bind_input(replace(task, task_type="other"), binding, content)
    _, claim = engine.assign_initial(task, TaskStatus.CREATED, [LocalBid(task.task_id, "worker")])
    ref = claim_ref(claim)
    assert engine.start_execution(ref, input_bindings=None) is None
    started = engine.start_execution(ref, input_bindings=[binding])
    invalid = engine.accept_result(**result_submission(started, bindings="input"))
    assert (invalid.outcome, invalid.reason) == ("rejected", "input_bindings_mismatch")
    assert (
        engine.accept_result(**result_submission(started, bindings=[binding])).outcome == "accepted"
    )
    with pytest.raises(ValueError):
        engine.bind_input(task, binding, content)
    assert engine.get_status(task.task_id) is TaskStatus.COMPLETED


def test_reassignment_and_cancellation_are_task_local(engine, task, clock, started_claim):
    other = replace(task, task_id="other")
    clock.advance(5)
    _, claim = engine.assign_initial(
        other, TaskStatus.CREATED, [LocalBid(other.task_id, started_claim.owner_node_id)]
    )
    other_run = engine.start_execution(claim_ref(claim))
    clock.advance(5)
    replacement = reassign_to_worker_b(engine, task)
    assert replacement.predecessor_claim == claim_ref(started_claim)
    assert engine.get_status(other.task_id) is TaskStatus.RUNNING
    assert engine.start_execution(claim_ref(claim)) == other_run

    assert engine.cancel_task(task) is TaskStatus.CANCELLED
    late = engine.accept_result(**result_submission(started_claim, manifest_id="shared"))
    assert (late.outcome, late.reason) == ("rejected", "task_cancelled")
    assert late.accepted_status is None
    assert engine.heartbeat(claim_ref(claim), other_run.execution_id)
    winner = engine.accept_result(**result_submission(other_run, manifest_id="shared"))
    assert winner.outcome == "accepted"
    assert winner.event.task_id == other.task_id
    assert winner.event.payload.execution_id == other_run.execution_id
    assert engine.get_status(other.task_id) is TaskStatus.COMPLETED
    assert engine.get_status(task.task_id) is TaskStatus.CANCELLED


def test_raw_status_cannot_grant_ownership(engine, task):
    _, claim = engine.assign_initial(task, "created", [LocalBid(task.task_id, "worker")])
    assert claim is None
    assert engine.get_status(task.task_id) is None
