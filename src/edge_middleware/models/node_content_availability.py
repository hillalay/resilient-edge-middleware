"""Scoped node reports, input readiness, and estimates of missing payload bytes."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from edge_middleware.models._hash_validation import normalize_sha256
from edge_middleware.models._observation_validation import (
    as_utc,
    validate_identifier,
    validate_nonnegative_int,
)
from edge_middleware.models.content_manifest import ChunkDescriptor, ContentManifest
from edge_middleware.models.input_availability import InputAvailabilityObservation
from edge_middleware.models.task_io import InputBinding


@dataclass(frozen=True, slots=True)
class NodeContentAvailability:
    """A node's reported verification against one exact manifest at observation time."""

    node_id: str
    manifest: ContentManifest
    verified_chunk_hashes: Sequence[str]
    content_verified: bool
    observed_at: datetime
    source_incarnation_id: str
    source_revision: int

    def __post_init__(self) -> None:
        validate_identifier(self.node_id, "node_id")
        if type(self.manifest) is not ContentManifest:
            raise TypeError("manifest must be a ContentManifest")
        if type(self.content_verified) is not bool:
            raise TypeError("content_verified must be a bool")
        validate_identifier(self.source_incarnation_id, "source_incarnation_id")
        validate_nonnegative_int(self.source_revision, "source_revision")
        object.__setattr__(self, "observed_at", as_utc(self.observed_at, "observed_at"))

        hashes = self.verified_chunk_hashes
        if not isinstance(hashes, Sequence) or isinstance(
            hashes, (str, bytes, bytearray, memoryview)
        ):
            raise TypeError("verified_chunk_hashes must be a sequence of SHA-256 digests")
        verified = tuple(normalize_sha256(value, "verified_chunk_hashes") for value in hashes)
        verified_set = set(verified)
        if len(verified_set) != len(verified):
            raise ValueError("verified_chunk_hashes must not contain duplicates")
        expected = {chunk.chunk_hash for chunk in self.manifest.chunks}
        if not verified_set <= expected:
            raise ValueError("verified_chunk_hashes must belong to the observed manifest")
        if self.content_verified and verified_set != expected:
            raise ValueError("content_verified requires every manifest chunk to be present")
        object.__setattr__(self, "verified_chunk_hashes", tuple(sorted(verified)))

    @property
    def content_hash(self) -> str:
        return self.manifest.content_hash

    @property
    def source_stream_key(self) -> tuple[str, str, int, str]:
        content_hash, chunk_size_bytes = self.manifest.layout_key
        return self.node_id, content_hash, chunk_size_bytes, self.source_incarnation_id


class InputReadinessStatus(StrEnum):
    UNRESOLVED_INPUT = "unresolved_input"
    MANIFEST_UNKNOWN = "manifest_unknown"
    OBSERVATION_UNKNOWN = "observation_unknown"
    NO_VERIFIED_CHUNKS = "no_verified_chunks"
    PARTIAL = "partial"
    AWAITING_CONTENT_VERIFICATION = "awaiting_content_verification"
    VERIFIED = "verified"


_MEASUREMENT_FIELDS = (
    "verified_chunk_positions",
    "missing_chunk_positions",
    "available_verified_bytes",
    "missing_logical_bytes",
)


def _validate_readiness_context(
    node_id: str,
    task_id: str,
    input_id: str,
    chunk_size_bytes: int,
    manifest: ContentManifest | None,
    observation: NodeContentAvailability | None,
) -> ContentManifest | None:
    validate_identifier(node_id, "node_id")
    validate_identifier(task_id, "task_id")
    validate_identifier(input_id, "input_id")
    validate_nonnegative_int(chunk_size_bytes, "chunk_size_bytes")
    if chunk_size_bytes == 0:
        raise ValueError("chunk_size_bytes must be positive")
    if manifest is not None and type(manifest) is not ContentManifest:
        raise TypeError("manifest must be a ContentManifest or None")
    if observation is not None:
        if type(observation) is not NodeContentAvailability:
            raise TypeError("observation must be a NodeContentAvailability or None")
        if observation.node_id != node_id:
            raise ValueError("observation must match the target node_id")
        if manifest is not None and observation.manifest != manifest:
            raise ValueError("observation must match the exact selected manifest and layout")

    reported_manifest = observation.manifest if observation is not None else manifest
    if reported_manifest is not None and reported_manifest.chunk_size_bytes != chunk_size_bytes:
        raise ValueError("manifest layout must match the configured chunk_size_bytes")
    return reported_manifest


def _measure_content(
    observation: NodeContentAvailability,
) -> tuple[InputReadinessStatus, tuple[int, ...], tuple[int, ...], int, int]:
    manifest = observation.manifest
    verified = set(observation.verified_chunk_hashes)
    present_positions = []
    missing_positions = []
    missing_bytes = 0
    for position, chunk in enumerate(manifest.chunks):
        if chunk.chunk_hash in verified:
            present_positions.append(position)
        else:
            missing_positions.append(position)
            missing_bytes += chunk.size_bytes

    if observation.content_verified:
        status = InputReadinessStatus.VERIFIED
    elif not missing_positions:
        status = InputReadinessStatus.AWAITING_CONTENT_VERIFICATION
    elif not present_positions:
        status = InputReadinessStatus.NO_VERIFIED_CHUNKS
    else:
        status = InputReadinessStatus.PARTIAL
    return (
        status,
        tuple(present_positions),
        tuple(missing_positions),
        manifest.size_bytes - missing_bytes,
        missing_bytes,
    )


@dataclass(frozen=True, slots=True)
class InputReadiness:
    """Derived assessment for one input at one target node."""

    node_id: str
    task_id: str
    input_id: str
    chunk_size_bytes: int
    status: InputReadinessStatus
    manifest: ContentManifest | None = None
    observation: NodeContentAvailability | None = None
    verified_chunk_positions: tuple[int, ...] | None = None
    missing_chunk_positions: tuple[int, ...] | None = None
    available_verified_bytes: int | None = None
    missing_logical_bytes: int | None = None

    def __post_init__(self) -> None:
        _validate_readiness_context(
            self.node_id,
            self.task_id,
            self.input_id,
            self.chunk_size_bytes,
            self.manifest,
            self.observation,
        )
        if type(self.status) is not InputReadinessStatus:
            raise TypeError("status must be an InputReadinessStatus member")
        if self.observation is None:
            statuses = (
                (InputReadinessStatus.UNRESOLVED_INPUT, InputReadinessStatus.MANIFEST_UNKNOWN)
                if self.manifest is None
                else (InputReadinessStatus.OBSERVATION_UNKNOWN,)
            )
            if self.status not in statuses:
                raise ValueError("status must match the missing manifest or observation")
            if any(getattr(self, field) is not None for field in _MEASUREMENT_FIELDS):
                raise ValueError(
                    "chunk positions and byte totals must be None without an observation"
                )
            return

        if self.manifest is None:
            raise ValueError("a selected manifest is required with an observation")
        expected_status, *measurements = _measure_content(self.observation)
        if self.status is not expected_status:
            raise ValueError("status must match the source observation and content verification")
        for field, expected in zip(_MEASUREMENT_FIELDS, measurements, strict=True):
            value = getattr(self, field)
            if type(value) is not type(expected):
                raise TypeError(
                    f"{field} must be a {type(expected).__name__} for a known observation"
                )
            if type(value) is tuple and any(type(position) is not int for position in value):
                raise TypeError(f"{field} must contain integer chunk positions")
            if value != expected:
                raise ValueError(
                    f"{field} must match the values derived from the source observation"
                )

    @property
    def data_ready(self) -> bool | None:
        if self.observation is None:
            return None
        return self.status is InputReadinessStatus.VERIFIED


def assess_input_readiness(
    node_id: str,
    task_id: str,
    input_id: str,
    *,
    chunk_size_bytes: int,
    binding: InputBinding | None = None,
    manifest: ContentManifest | None = None,
    observation: NodeContentAvailability | None = None,
) -> InputReadiness:
    """Assess a previously resolved binding against selected records for the target."""
    reported_manifest = _validate_readiness_context(
        node_id,
        task_id,
        input_id,
        chunk_size_bytes,
        manifest,
        observation,
    )
    if binding is not None:
        if type(binding) is not InputBinding:
            raise TypeError("binding must be an InputBinding or None")
        if binding.binding_key != (task_id, input_id):
            raise ValueError("binding must match the requested task_id and input_id")
        if reported_manifest is not None and reported_manifest.content_hash != binding.content_hash:
            raise ValueError("manifest content_hash must match the binding")

    if binding is None:
        return InputReadiness(
            node_id,
            task_id,
            input_id,
            chunk_size_bytes,
            InputReadinessStatus.UNRESOLVED_INPUT,
        )
    if manifest is None:
        return InputReadiness(
            node_id,
            task_id,
            input_id,
            chunk_size_bytes,
            InputReadinessStatus.MANIFEST_UNKNOWN,
        )
    if observation is None:
        return InputReadiness(
            node_id,
            task_id,
            input_id,
            chunk_size_bytes,
            InputReadinessStatus.OBSERVATION_UNKNOWN,
            manifest=manifest,
        )

    status, present, missing, available_bytes, missing_bytes = _measure_content(observation)
    return InputReadiness(
        node_id,
        task_id,
        input_id,
        chunk_size_bytes,
        status,
        manifest=manifest,
        observation=observation,
        verified_chunk_positions=present,
        missing_chunk_positions=missing,
        available_verified_bytes=available_bytes,
        missing_logical_bytes=missing_bytes,
    )


def estimate_transfer_bytes(node_id: str, inputs: Iterable[InputReadiness]) -> int | None:
    """Estimate missing payload once per equivalent chunk for one target node."""
    validate_identifier(node_id, "node_id")
    seen_inputs: set[tuple[str, str]] = set()
    chunk_sizes: set[int] = set()
    incarnations: set[str] = set()
    manifests: dict[tuple[str, int], ContentManifest] = {}
    reports: dict[tuple[str, str, int, str], NodeContentAvailability] = {}
    missing_chunks: set[ChunkDescriptor] = set()
    all_known = True
    for assessment in inputs:
        if type(assessment) is not InputReadiness:
            raise TypeError("inputs must contain InputReadiness assessments")
        if assessment.node_id != node_id:
            raise ValueError("all inputs must use the same target node_id")
        input_key = assessment.task_id, assessment.input_id
        if input_key in seen_inputs:
            raise ValueError("transfer estimate requires one assessment per task_id and input_id")
        seen_inputs.add(input_key)
        chunk_sizes.add(assessment.chunk_size_bytes)
        manifest = assessment.manifest
        if manifest is not None and manifests.setdefault(manifest.layout_key, manifest) != manifest:
            raise ValueError("transfer estimate received conflicting manifests for one layout_key")
        observation = assessment.observation
        positions = assessment.missing_chunk_positions
        if observation is None or positions is None:
            all_known = False
            continue
        if reports.setdefault(observation.source_stream_key, observation) != observation:
            raise ValueError("transfer estimate requires one observation per source stream")
        incarnations.add(observation.source_incarnation_id)
        missing_chunks.update(observation.manifest.chunks[position] for position in positions)

    if len(chunk_sizes) > 1:
        raise ValueError("transfer estimate requires one configured chunk_size_bytes")
    if len(incarnations) > 1:
        raise ValueError("transfer estimate requires one source_incarnation_id for the target")
    return sum(chunk.size_bytes for chunk in missing_chunks) if all_known else None


def derive_input_availability_observation(
    assessment: InputReadiness, *, source_incarnation_id: str, source_revision: int
) -> InputAvailabilityObservation | None:
    """Project known bytes into the caller's own task-input stream.

    source_incarnation_id names the process that keeps source_revision. It is not copied
    from the assessed observation, which an earlier process may have written.
    """
    if type(assessment) is not InputReadiness:
        raise TypeError("assessment must be an InputReadiness")
    validate_identifier(source_incarnation_id, "source_incarnation_id")
    validate_nonnegative_int(source_revision, "source_revision")
    observation = assessment.observation
    if observation is None or assessment.available_verified_bytes is None:
        return None
    return InputAvailabilityObservation(
        node_id=assessment.node_id,
        task_id=assessment.task_id,
        input_id=assessment.input_id,
        available_verified_bytes=assessment.available_verified_bytes,
        source_incarnation_id=source_incarnation_id,
        source_revision=source_revision,
        observed_at=observation.observed_at,
        expected_content_hash=observation.content_hash,
        expected_size_bytes=observation.manifest.size_bytes,
    )
