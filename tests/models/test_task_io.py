from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from hashlib import sha256

import pytest

from edge_middleware.models.authority_event import (
    AuthorityEvent,
    AuthorityEventType,
    ResultAcceptance,
)
from edge_middleware.models.content_manifest import ChunkDescriptor, ContentManifest, verify_content
from edge_middleware.models.execution_state import ExecutionState, ExecutionStatus
from edge_middleware.models.ownership import (
    CriticalAuthorizationRef,
    CriticalOwnershipEvidence,
    CriticalOwnershipScope,
    QuorumDecisionRef,
    RoutineClaimRef,
    RoutineOwnershipClaim,
)
from edge_middleware.models.resource_requirements import ResourceRequirements
from edge_middleware.models.task_definition import (
    InputRequirementRef,
    ProducerOutputRef,
    TaskDefinition,
)
from edge_middleware.models.task_dependencies import TaskDependencyError, validate_task_dependencies
from edge_middleware.models.task_io import (
    InputBinding,
    OutputEntry,
    OutputManifest,
    resolve_input_binding,
    validate_input_binding,
    validate_output_acceptance,
    validate_output_execution,
    validate_output_ownership,
)
from edge_middleware.models.task_policy import TaskSecurityClass, TaskTransferability

OBSERVED_AT = datetime(2026, 11, 26, 9, tzinfo=UTC)
INPUT_ID = "dataset"
PRODUCER_ID = "collect"
OUTPUT_ID = "events"
CHUNK_SIZE = 2


def make_task(task_id, *, input_refs=(), dependencies=()):
    return TaskDefinition(
        task_id,
        "test-task",
        TaskSecurityClass.ROUTINE,
        TaskTransferability.RESTART,
        ResourceRequirements(1, 1, 1),
        0,
        OBSERVED_AT,
        input_refs,
        dependencies,
    )


def make_content(data, chunk_size_bytes=CHUNK_SIZE):
    chunks = [
        data[offset : offset + chunk_size_bytes] for offset in range(0, len(data), chunk_size_bytes)
    ]
    return ContentManifest(
        sha256(data).hexdigest(),
        len(data),
        [ChunkDescriptor(sha256(chunk).hexdigest(), len(chunk)) for chunk in chunks],
        chunk_size_bytes=chunk_size_bytes,
    )


def make_acceptance(manifest):
    security_class = (
        TaskSecurityClass.ROUTINE
        if isinstance(manifest.ownership_ref, RoutineClaimRef)
        else TaskSecurityClass.CRITICAL
    )
    return AuthorityEvent(
        "acceptance-1",
        manifest.task_id,
        security_class,
        AuthorityEventType.RESULT_ACCEPTED,
        "authority-node",
        OBSERVED_AT,
        ResultAcceptance(
            manifest.execution_id, manifest.output_manifest_id, manifest.ownership_ref
        ),
    )


@pytest.fixture
def content():
    return make_content(b"abc")


@pytest.fixture
def dependent_task():
    requirement = InputRequirementRef(
        INPUT_ID, producer_output=ProducerOutputRef(PRODUCER_ID, OUTPUT_ID)
    )
    return make_task(
        "consumer",
        input_refs=[requirement],
        dependencies=[PRODUCER_ID],
    )


@pytest.fixture
def direct_task(content):
    return make_task(
        "consumer",
        input_refs=[InputRequirementRef(INPUT_ID, content.content_hash, content.size_bytes)],
    )


@pytest.fixture(params=["routine", "critical"])
def output_manifest(request, content):
    ref = (
        RoutineClaimRef(PRODUCER_ID, "worker-a", "claim-1")
        if request.param == "routine"
        else CriticalAuthorizationRef(PRODUCER_ID, "authorization-1")
    )
    return OutputManifest(
        "output-package:1",
        PRODUCER_ID,
        "attempt-1",
        "worker-a",
        ref,
        [OutputEntry(OUTPUT_ID, content.content_hash)],
    )


def test_input_requirement_preserves_existing_positional_arguments(content):
    requirement = InputRequirementRef(INPUT_ID, content.content_hash.upper(), 3)
    assert requirement == InputRequirementRef(INPUT_ID, content.content_hash, 3, None)
    assert InputRequirementRef(INPUT_ID).producer_output is None


@pytest.mark.parametrize("field", ["producer_task_id", "output_id"])
@pytest.mark.parametrize(("value", "error"), [(" \t", ValueError), (42, TypeError)])
def test_producer_output_ref_requires_valid_ids(field, value, error):
    ref = ProducerOutputRef(PRODUCER_ID, OUTPUT_ID)
    with pytest.raises(error, match=field):
        replace(ref, **{field: value})


def test_only_a_typed_producer_reference_is_accepted():
    with pytest.raises(TypeError, match="producer_output"):
        InputRequirementRef(INPUT_ID, producer_output={"producer_task_id": PRODUCER_ID})


def test_producer_must_be_direct_and_present_in_complete_dag(dependent_task):
    producer = make_task(PRODUCER_ID)
    intermediary = make_task("relay", dependencies=[PRODUCER_ID])

    assert validate_task_dependencies([dependent_task, producer, intermediary]) is None
    with pytest.raises(TaskDependencyError, match="missing task") as error:
        validate_task_dependencies([dependent_task])
    assert error.value.reason == "missing_dependency"
    for dependencies in ((), (intermediary.task_id,)):
        with pytest.raises(ValueError, match="must be a direct dependency"):
            replace(dependent_task, dependency_task_ids=dependencies)


def test_direct_input_is_pending_until_content_manifest_is_selected(direct_task, content):
    assert resolve_input_binding(direct_task, INPUT_ID, None, chunk_size_bytes=CHUNK_SIZE) is None
    binding = resolve_input_binding(direct_task, INPUT_ID, content, chunk_size_bytes=CHUNK_SIZE)

    assert binding == InputBinding(direct_task.task_id, INPUT_ID, content.content_hash)
    assert binding.binding_key == (direct_task.task_id, INPUT_ID)
    assert (
        validate_input_binding(direct_task, binding, content, chunk_size_bytes=CHUNK_SIZE) is None
    )


def test_direct_and_dependent_inputs_have_distinct_provenance(
    direct_task, content, output_manifest
):
    with pytest.raises(ValueError, match="direct input"):
        resolve_input_binding(
            direct_task,
            INPUT_ID,
            content,
            chunk_size_bytes=CHUNK_SIZE,
            producer_manifest=output_manifest,
        )
    incorrect = InputBinding(
        direct_task.task_id, INPUT_ID, content.content_hash, "unexpected-package"
    )
    with pytest.raises(ValueError, match="conflicting input binding"):
        validate_input_binding(direct_task, incorrect, content, chunk_size_bytes=CHUNK_SIZE)


@pytest.mark.parametrize(("field", "value"), [("content_hash", "0" * 64), ("size_bytes", 4)])
def test_input_content_constraints_apply_to_both_sources(
    direct_task, dependent_task, content, output_manifest, field, value
):
    context = {
        "producer_manifest": output_manifest,
        "accepted_result": make_acceptance(output_manifest),
    }
    for task, producer_context in ((direct_task, {}), (dependent_task, context)):
        changed = replace(task, input_refs=(replace(task.input_refs[0], **{field: value}),))
        with pytest.raises(ValueError, match=field):
            resolve_input_binding(
                changed,
                INPUT_ID,
                content,
                chunk_size_bytes=CHUNK_SIZE,
                **producer_context,
            )


def test_content_layout_is_selected_separately_from_binding_identity(direct_task, content):
    binding = InputBinding(direct_task.task_id, INPUT_ID, content.content_hash.upper())
    alternate = make_content(b"abc", chunk_size_bytes=3)

    assert alternate.layout_key != content.layout_key
    with pytest.raises(ValueError, match="chunk_size_bytes"):
        validate_input_binding(direct_task, binding, alternate, chunk_size_bytes=CHUNK_SIZE)
    assert validate_input_binding(direct_task, binding, alternate, chunk_size_bytes=3) is None
    assert (
        validate_input_binding(direct_task, binding, content, chunk_size_bytes=CHUNK_SIZE) is None
    )


def test_structural_binding_check_is_independent_of_raw_byte_integrity(direct_task, content):
    unverified = replace(content, chunks=make_content(b"xyz").chunks)
    binding = InputBinding(direct_task.task_id, INPUT_ID, content.content_hash)

    assert (
        validate_input_binding(direct_task, binding, unverified, chunk_size_bytes=CHUNK_SIZE)
        is None
    )
    assert not verify_content(unverified, (b"xy", b"z"))


def test_existing_binding_conflict_is_detected_even_when_requirements_allow_either_hash(content):
    task = make_task("consumer", input_refs=[InputRequirementRef(INPUT_ID)])
    binding = resolve_input_binding(task, INPUT_ID, content, chunk_size_bytes=CHUNK_SIZE)
    alternate = make_content(b"xyz")

    assert resolve_input_binding(task, INPUT_ID, alternate, chunk_size_bytes=CHUNK_SIZE) != binding
    with pytest.raises(ValueError, match="conflicting input binding"):
        validate_input_binding(task, binding, alternate, chunk_size_bytes=CHUNK_SIZE)
    assert binding.content_hash == content.content_hash
    with pytest.raises(FrozenInstanceError):
        binding.content_hash = alternate.content_hash


@pytest.mark.parametrize("field", ["task_id", "input_id"])
def test_binding_must_belong_to_task_and_its_declared_input(direct_task, content, field):
    binding = InputBinding(direct_task.task_id, INPUT_ID, content.content_hash)
    with pytest.raises(ValueError, match=field):
        validate_input_binding(
            direct_task,
            replace(binding, **{field: "other"}),
            content,
            chunk_size_bytes=CHUNK_SIZE,
        )


def test_producer_input_waits_for_manifest_and_effective_acceptance_in_either_order(
    dependent_task, content, output_manifest
):
    # Simulate the authority layer supplying its selected event once available.
    accepted_result = make_acceptance(output_manifest)
    partial_contexts = ((None, None), (output_manifest, None), (None, accepted_result))
    for producer_manifest, effective_result in partial_contexts:
        assert (
            resolve_input_binding(
                dependent_task,
                INPUT_ID,
                content,
                chunk_size_bytes=CHUNK_SIZE,
                producer_manifest=producer_manifest,
                accepted_result=effective_result,
            )
            is None
        )
    context = {"producer_manifest": output_manifest, "accepted_result": accepted_result}
    assert (
        resolve_input_binding(
            dependent_task,
            INPUT_ID,
            None,
            chunk_size_bytes=CHUNK_SIZE,
            **context,
        )
        is None
    )

    binding = resolve_input_binding(
        dependent_task,
        INPUT_ID,
        content,
        chunk_size_bytes=CHUNK_SIZE,
        **context,
    )
    assert binding == InputBinding(
        dependent_task.task_id,
        INPUT_ID,
        content.content_hash,
        output_manifest.output_manifest_id,
    )
    assert (
        validate_input_binding(
            dependent_task,
            binding,
            content,
            chunk_size_bytes=CHUNK_SIZE,
            **context,
        )
        is None
    )
    with pytest.raises(ValueError, match="until its input is resolved"):
        validate_input_binding(
            dependent_task,
            binding,
            content,
            chunk_size_bytes=CHUNK_SIZE,
            producer_manifest=output_manifest,
        )
    with pytest.raises(TypeError, match="accepted_result"):
        resolve_input_binding(
            dependent_task,
            INPUT_ID,
            content,
            chunk_size_bytes=CHUNK_SIZE,
            producer_manifest=output_manifest,
            accepted_result=accepted_result.payload,
        )


def test_producer_task_and_output_name_must_match_the_requirement(
    dependent_task, content, output_manifest
):
    other_task_manifest = replace(
        output_manifest,
        task_id="other",
        ownership_ref=replace(output_manifest.ownership_ref, task_id="other"),
    )
    with pytest.raises(ValueError, match="producer_task_id"):
        resolve_input_binding(
            dependent_task,
            INPUT_ID,
            content,
            chunk_size_bytes=CHUNK_SIZE,
            producer_manifest=other_task_manifest,
            accepted_result=make_acceptance(other_task_manifest),
        )
    for outputs in ((), (OutputEntry("different-name", content.content_hash),)):
        missing_output = replace(output_manifest, outputs=outputs)
        with pytest.raises(ValueError, match="output_id is missing"):
            resolve_input_binding(
                dependent_task,
                INPUT_ID,
                content,
                chunk_size_bytes=CHUNK_SIZE,
                producer_manifest=missing_output,
                accepted_result=make_acceptance(missing_output),
            )


def test_producer_entry_rejects_content_manifest_with_different_hash(
    dependent_task, output_manifest
):
    with pytest.raises(ValueError, match="selected content_hash"):
        resolve_input_binding(
            dependent_task,
            INPUT_ID,
            make_content(b"xyz"),
            chunk_size_bytes=CHUNK_SIZE,
            producer_manifest=output_manifest,
            accepted_result=make_acceptance(output_manifest),
        )


def test_distinct_attempts_can_produce_same_content_but_cannot_replace_a_binding(
    dependent_task, content, output_manifest
):
    retry = replace(
        output_manifest, execution_id="attempt-2", output_manifest_id="output-package:2"
    )
    accepted_result = make_acceptance(output_manifest)
    original = resolve_input_binding(
        dependent_task,
        INPUT_ID,
        content,
        chunk_size_bytes=CHUNK_SIZE,
        producer_manifest=output_manifest,
        accepted_result=accepted_result,
    )

    assert retry.outputs == output_manifest.outputs
    assert retry.manifest_key != output_manifest.manifest_key
    with pytest.raises(ValueError, match="output_manifest_id"):
        resolve_input_binding(
            dependent_task,
            INPUT_ID,
            content,
            chunk_size_bytes=CHUNK_SIZE,
            producer_manifest=retry,
            accepted_result=accepted_result,
        )
    with pytest.raises(ValueError, match="conflicting input binding"):
        validate_input_binding(
            dependent_task,
            original,
            content,
            chunk_size_bytes=CHUNK_SIZE,
            producer_manifest=retry,
            accepted_result=make_acceptance(retry),
        )


def test_output_package_accepts_empty_and_snapshots_entries(output_manifest):
    package = replace(output_manifest, outputs=[])
    entries = list(output_manifest.outputs)
    copied = replace(output_manifest, outputs=entries)
    entries.clear()

    assert package.outputs == ()
    assert validate_output_acceptance(package, make_acceptance(package)) is None
    assert copied.outputs == output_manifest.outputs
    assert copied.manifest_key == (PRODUCER_ID, "output-package:1")
    with pytest.raises(FrozenInstanceError):
        copied.outputs = ()
    with pytest.raises(FrozenInstanceError):
        copied.outputs[0].output_id = "other"


def test_output_ids_are_unique_even_when_content_is_reusable(output_manifest, content):
    first = output_manifest.outputs[0]
    second = OutputEntry("other-output", content.content_hash.upper())

    assert replace(output_manifest, outputs=[first, second]).outputs == (first, second)
    assert second.content_hash == first.content_hash
    with pytest.raises(ValueError, match="duplicate output_id"):
        replace(output_manifest, outputs=[first, OutputEntry(OUTPUT_ID, "f" * 64)])


@pytest.mark.parametrize("outputs", [{}, "", ("entry",)])
def test_output_package_requires_sequence_of_output_entries(output_manifest, outputs):
    with pytest.raises(TypeError, match="OutputEntry"):
        replace(output_manifest, outputs=outputs)


def test_new_records_validate_hashes_and_identifiers(output_manifest):
    with pytest.raises(ValueError, match="content_hash"):
        InputBinding("task", INPUT_ID, "invalid")
    with pytest.raises(TypeError, match="content_hash"):
        OutputEntry(OUTPUT_ID, None)
    with pytest.raises(ValueError, match="output_id"):
        OutputEntry("\t", "a" * 64)
    with pytest.raises(ValueError, match="producer_output_manifest_id"):
        InputBinding("task", INPUT_ID, "a" * 64, "")
    with pytest.raises(TypeError, match="ownership_ref"):
        replace(output_manifest, ownership_ref=None)
    with pytest.raises(ValueError, match="ownership_ref"):
        replace(
            output_manifest, ownership_ref=replace(output_manifest.ownership_ref, task_id="other")
        )


def test_output_execution_matches_identity_independent_of_status(output_manifest):
    execution = ExecutionState(
        PRODUCER_ID,
        "attempt-1",
        "worker-a",
        ExecutionStatus.RUNNING,
        "boot-1",
        0,
        OBSERVED_AT,
    )

    assert validate_output_execution(output_manifest, execution) is None
    for field in ("task_id", "execution_id", "worker_node_id"):
        with pytest.raises(ValueError, match=field):
            validate_output_execution(output_manifest, replace(execution, **{field: "other"}))


def test_acceptance_matches_task_package_attempt_and_ownership(output_manifest):
    event = make_acceptance(output_manifest)
    reference = output_manifest.ownership_ref
    owner_id_field = "claim_id" if isinstance(reference, RoutineClaimRef) else "authorization_id"

    assert validate_output_acceptance(output_manifest, event) is None
    for field in ("output_manifest_id", "execution_id"):
        payload = replace(event.payload, **{field: "other"})
        with pytest.raises(ValueError, match=field):
            validate_output_acceptance(output_manifest, replace(event, payload=payload))
    with pytest.raises(ValueError, match="ownership_ref"):
        payload = replace(
            event.payload, ownership_ref=replace(reference, **{owner_id_field: "other"})
        )
        validate_output_acceptance(output_manifest, replace(event, payload=payload))
    with pytest.raises(ValueError, match="task_id"):
        payload = replace(event.payload, ownership_ref=replace(reference, task_id="other"))
        validate_output_acceptance(
            output_manifest, replace(event, task_id="other", payload=payload)
        )
    with pytest.raises(ValueError, match="result_accepted"):
        released = replace(
            event, event_type=AuthorityEventType.OWNERSHIP_RELEASED, payload=reference
        )
        validate_output_acceptance(output_manifest, released)


def test_routine_owner_and_worker_must_match():
    claim = RoutineClaimRef(PRODUCER_ID, "worker-a", "claim-1")
    output = OutputManifest("package", PRODUCER_ID, "attempt-1", "worker-a", claim, ())
    record = RoutineOwnershipClaim("claim-1", PRODUCER_ID, "worker-a", "attempt-1")

    assert validate_output_ownership(output, record) is None
    assert validate_output_ownership(output, replace(record, execution_id=None)) is None
    with pytest.raises(ValueError, match="execution_id"):
        validate_output_ownership(output, replace(record, execution_id="attempt-2"))
    with pytest.raises(ValueError, match="owner_node_id"):
        replace(output, worker_node_id="worker-b")


def test_critical_owner_can_only_be_compared_against_externally_resolved_record():
    ref = CriticalAuthorizationRef(PRODUCER_ID, "authorization-1")
    output = OutputManifest("package", PRODUCER_ID, "attempt-1", "worker-a", ref, ())
    record = CriticalOwnershipEvidence(
        "authorization-1",
        PRODUCER_ID,
        "worker-a",
        "config-1",
        1,
        CriticalOwnershipScope.GRANT,
        QuorumDecisionRef("quorum-decision-1"),
    )

    assert validate_output_acceptance(output, make_acceptance(output)) is None
    assert validate_output_ownership(output, record) is None
    with pytest.raises(ValueError, match="owner_node_id"):
        validate_output_ownership(output, replace(record, owner_node_id="worker-b"))
    with pytest.raises(ValueError, match="ownership_ref"):
        validate_output_ownership(output, replace(record, authorization_id="other"))
