"""Input bindings, output bundles, and structural checks across task I/O records."""

from collections.abc import Sequence
from dataclasses import dataclass

from edge_middleware.models._hash_validation import normalize_sha256
from edge_middleware.models._observation_validation import (
    validate_identifier,
    validate_nonnegative_int,
)
from edge_middleware.models.authority_event import AuthorityEvent, ResultAcceptance
from edge_middleware.models.content_manifest import ContentManifest
from edge_middleware.models.execution_state import ExecutionState
from edge_middleware.models.ownership import (
    CriticalAuthorizationRef,
    CriticalOwnershipEvidence,
    OwnershipReference,
    RoutineClaimRef,
    RoutineOwnershipClaim,
    validate_ownership_reference,
)
from edge_middleware.models.task_definition import TaskDefinition


@dataclass(frozen=True, slots=True)
class InputBinding:
    """Pin a logical task input to content across all its execution attempts."""

    task_id: str
    input_id: str
    content_hash: str
    producer_output_manifest_id: str | None = None

    def __post_init__(self) -> None:
        validate_identifier(self.task_id, "task_id")
        validate_identifier(self.input_id, "input_id")
        object.__setattr__(
            self, "content_hash", normalize_sha256(self.content_hash, "content_hash")
        )
        if self.producer_output_manifest_id is not None:
            validate_identifier(self.producer_output_manifest_id, "producer_output_manifest_id")

    @property
    def binding_key(self) -> tuple[str, str]:
        return self.task_id, self.input_id


@dataclass(frozen=True, slots=True)
class OutputEntry:
    """Name one logical output and identify its raw content."""

    output_id: str
    content_hash: str

    def __post_init__(self) -> None:
        validate_identifier(self.output_id, "output_id")
        object.__setattr__(
            self, "content_hash", normalize_sha256(self.content_hash, "content_hash")
        )


@dataclass(frozen=True, slots=True)
class OutputManifest:
    """Report the named outputs of an attempt under a claimed ownership reference."""

    output_manifest_id: str
    task_id: str
    execution_id: str
    worker_node_id: str
    ownership_ref: OwnershipReference
    outputs: Sequence[OutputEntry]

    def __post_init__(self) -> None:
        validate_identifier(self.output_manifest_id, "output_manifest_id")
        validate_identifier(self.task_id, "task_id")
        validate_identifier(self.execution_id, "execution_id")
        validate_identifier(self.worker_node_id, "worker_node_id")
        validate_ownership_reference(self.ownership_ref)
        if self.ownership_ref.task_id != self.task_id:
            raise ValueError("ownership_ref must refer to the output manifest's task_id")
        if isinstance(self.ownership_ref, RoutineClaimRef):
            if self.ownership_ref.owner_node_id != self.worker_node_id:
                raise ValueError("worker_node_id must match the routine claim's owner_node_id")

        if not isinstance(self.outputs, Sequence) or isinstance(
            self.outputs, (str, bytes, bytearray, memoryview)
        ):
            raise TypeError("outputs must be a sequence of OutputEntry instances")
        outputs = tuple(self.outputs)
        for entry in outputs:
            if type(entry) is not OutputEntry:
                raise TypeError("outputs must contain OutputEntry instances")
        if len({entry.output_id for entry in outputs}) != len(outputs):
            raise ValueError("outputs must not contain duplicate output_id values")
        object.__setattr__(
            self, "outputs", tuple(sorted(outputs, key=lambda entry: entry.output_id))
        )

    @property
    def manifest_key(self) -> tuple[str, str]:
        return self.task_id, self.output_manifest_id


def validate_output_execution(manifest: OutputManifest, execution: ExecutionState) -> None:
    """Match an output report to an attempt without interpreting its status."""
    if type(manifest) is not OutputManifest:
        raise TypeError("manifest must be an OutputManifest")
    if type(execution) is not ExecutionState:
        raise TypeError("execution must be an ExecutionState")
    for field in ("task_id", "execution_id", "worker_node_id"):
        if getattr(manifest, field) != getattr(execution, field):
            raise ValueError(f"output manifest and execution {field} must match")


def validate_output_acceptance(manifest: OutputManifest, event: AuthorityEvent) -> None:
    """Check a reported acceptance's references without validating the decision."""
    if type(manifest) is not OutputManifest:
        raise TypeError("manifest must be an OutputManifest")
    if type(event) is not AuthorityEvent:
        raise TypeError("event must be an AuthorityEvent")
    acceptance = event.payload
    if type(acceptance) is not ResultAcceptance:
        raise ValueError("event must report result_accepted")
    if manifest.manifest_key != (event.task_id, acceptance.output_manifest_id):
        raise ValueError("output manifest and acceptance task_id and output_manifest_id must match")
    if manifest.execution_id != acceptance.execution_id:
        raise ValueError("output manifest and acceptance execution_id must match")
    if manifest.ownership_ref != acceptance.ownership_ref:
        raise ValueError("output manifest and acceptance ownership_ref must match")


def validate_output_ownership(
    manifest: OutputManifest, record: RoutineOwnershipClaim | CriticalOwnershipEvidence
) -> None:
    """Compare an externally resolved ownership record with the output report."""
    if type(manifest) is not OutputManifest:
        raise TypeError("manifest must be an OutputManifest")
    reference: RoutineClaimRef | CriticalAuthorizationRef
    if type(record) is RoutineOwnershipClaim:
        reference = RoutineClaimRef(record.task_id, record.owner_node_id, record.claim_id)
        if record.execution_id is not None and record.execution_id != manifest.execution_id:
            raise ValueError("routine claim and output manifest execution_id must match")
    elif type(record) is CriticalOwnershipEvidence:
        reference = CriticalAuthorizationRef(record.task_id, record.authorization_id)
    else:
        raise TypeError("record must be a RoutineOwnershipClaim or CriticalOwnershipEvidence")
    if manifest.ownership_ref != reference:
        raise ValueError("output manifest ownership_ref must match the supplied record")
    if manifest.worker_node_id != record.owner_node_id:
        raise ValueError("worker_node_id must match the ownership record's owner_node_id")


def resolve_input_binding(
    task: TaskDefinition,
    input_id: str,
    content_manifest: ContentManifest | None,
    *,
    chunk_size_bytes: int,
    producer_manifest: OutputManifest | None = None,
    accepted_result: AuthorityEvent | None = None,
) -> InputBinding | None:
    """Build a candidate binding from supplied records, or return None while pending.

    For a producer input, the caller must supply accepted_result from the
    authority layer's effective result for the producer, never an unverified
    event from the network. This function only checks record consistency.
    """
    if type(task) is not TaskDefinition:
        raise TypeError("task must be a TaskDefinition")
    validate_identifier(input_id, "input_id")
    validate_nonnegative_int(chunk_size_bytes, "chunk_size_bytes")
    if chunk_size_bytes == 0:
        raise ValueError("chunk_size_bytes must be positive")
    if content_manifest is not None and type(content_manifest) is not ContentManifest:
        raise TypeError("content_manifest must be a ContentManifest or None")

    requirement = next((ref for ref in task.input_refs if ref.input_id == input_id), None)
    if requirement is None:
        raise ValueError("input_id must refer to an input declared by the task")

    producer = requirement.producer_output
    producer_manifest_id = None
    if producer is None:
        if producer_manifest is not None or accepted_result is not None:
            raise ValueError("a direct input must not have a producer manifest or acceptance")
        if content_manifest is None:
            return None
        content_hash = content_manifest.content_hash
    else:
        if producer_manifest is not None and type(producer_manifest) is not OutputManifest:
            raise TypeError("producer_manifest must be an OutputManifest or None")
        if accepted_result is not None and type(accepted_result) is not AuthorityEvent:
            raise TypeError("accepted_result must be an AuthorityEvent or None")
        if producer_manifest is None or accepted_result is None:
            return None
        if producer.producer_task_id != producer_manifest.task_id:
            raise ValueError("producer_task_id must match the producer manifest's task_id")
        validate_output_acceptance(producer_manifest, accepted_result)
        entry = next(
            (item for item in producer_manifest.outputs if item.output_id == producer.output_id),
            None,
        )
        if entry is None:
            raise ValueError("output_id is missing from the accepted producer manifest")
        content_hash = entry.content_hash
        producer_manifest_id = producer_manifest.output_manifest_id

    if requirement.content_hash is not None and requirement.content_hash != content_hash:
        raise ValueError("content_hash must match the input requirement")
    if content_manifest is None:
        return None
    if content_manifest.layout_key != (content_hash, chunk_size_bytes):
        raise ValueError(
            "content manifest must match the selected content_hash and chunk_size_bytes"
        )
    if requirement.size_bytes is not None and requirement.size_bytes != content_manifest.size_bytes:
        raise ValueError("content manifest size_bytes must match the input requirement")
    return InputBinding(task.task_id, input_id, content_hash, producer_manifest_id)


def validate_input_binding(
    task: TaskDefinition,
    binding: InputBinding,
    content_manifest: ContentManifest,
    *,
    chunk_size_bytes: int,
    producer_manifest: OutputManifest | None = None,
    accepted_result: AuthorityEvent | None = None,
) -> None:
    """Check a supplied binding against the candidate from the selected records.

    Pass the already recorded binding, if any, to reject conflicts before an
    update. A caller must still apply that check atomically with persistence.
    The accepted_result argument has the same trust precondition as resolution.
    """
    if type(binding) is not InputBinding:
        raise TypeError("binding must be an InputBinding")
    if type(task) is not TaskDefinition:
        raise TypeError("task must be a TaskDefinition")
    if binding.task_id != task.task_id:
        raise ValueError("binding task_id must match the task definition")

    candidate = resolve_input_binding(
        task,
        binding.input_id,
        content_manifest,
        chunk_size_bytes=chunk_size_bytes,
        producer_manifest=producer_manifest,
        accepted_result=accepted_result,
    )
    if candidate is None:
        raise ValueError("binding cannot be validated until its input is resolved")
    if candidate != binding:
        raise ValueError(
            "conflicting input binding: content_hash or producer_output_manifest_id differs"
        )
