"""Node-local observations about task input availability."""

from dataclasses import dataclass
from datetime import datetime

from edge_middleware.models._hash_validation import normalize_sha256
from edge_middleware.models._observation_validation import (
    as_utc,
    validate_identifier,
    validate_nonnegative_int,
)


@dataclass(frozen=True, slots=True)
class InputAvailabilityObservation:
    """Reported local verified bytes for a task input and expected content hash.

    source_revision belongs to the reporting node's stream for this task,
    input, and expected hash within a single source incarnation.
    """

    node_id: str
    task_id: str
    input_id: str
    available_verified_bytes: int
    source_incarnation_id: str
    source_revision: int
    observed_at: datetime
    expected_content_hash: str | None = None
    expected_size_bytes: int | None = None

    def __post_init__(self) -> None:
        validate_identifier(self.node_id, "node_id")
        validate_identifier(self.task_id, "task_id")
        validate_identifier(self.input_id, "input_id")
        validate_nonnegative_int(self.available_verified_bytes, "available_verified_bytes")
        validate_identifier(self.source_incarnation_id, "source_incarnation_id")
        validate_nonnegative_int(self.source_revision, "source_revision")
        object.__setattr__(
            self,
            "expected_content_hash",
            normalize_sha256(self.expected_content_hash, "expected_content_hash", allow_none=True),
        )
        if self.expected_size_bytes is not None:
            validate_nonnegative_int(self.expected_size_bytes, "expected_size_bytes")
            if self.available_verified_bytes > self.expected_size_bytes:
                raise ValueError("available_verified_bytes must not exceed expected_size_bytes")
        object.__setattr__(self, "observed_at", as_utc(self.observed_at, "observed_at"))

    @property
    def source_stream_key(self) -> tuple[str, str, str, str | None, str]:
        return (
            self.node_id,
            self.task_id,
            self.input_id,
            self.expected_content_hash,
            self.source_incarnation_id,
        )
