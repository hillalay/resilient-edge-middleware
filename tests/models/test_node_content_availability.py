from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from hashlib import sha256

import pytest

from edge_middleware.models.content_manifest import ChunkDescriptor, ContentManifest
from edge_middleware.models.input_availability import InputAvailabilityObservation
from edge_middleware.models.node_content_availability import (
    InputReadiness,
    InputReadinessStatus,
    NodeContentAvailability,
    assess_input_readiness,
    derive_input_availability_observation,
    estimate_transfer_bytes,
)
from edge_middleware.models.task_io import InputBinding

OBSERVED_AT = datetime(2026, 11, 26, 9, tzinfo=UTC)
TARGET = "node-a"
TASK_ID = "task-1"
INPUT_ID = "dataset"
CHUNK_SIZE = 2


def make_manifest(data, chunk_size_bytes=CHUNK_SIZE):
    chunks = []
    for offset in range(0, len(data), chunk_size_bytes):
        chunk = data[offset : offset + chunk_size_bytes]
        chunks.append(ChunkDescriptor(sha256(chunk).hexdigest(), len(chunk)))
    return ContentManifest(sha256(data).hexdigest(), len(data), chunks, chunk_size_bytes)


def make_observation(manifest, hashes=(), *, content_verified=False):
    return NodeContentAvailability(
        TARGET,
        manifest,
        hashes,
        content_verified,
        OBSERVED_AT,
        "process-a",
        9,
    )


def assess(manifest, observation, *, task_id=TASK_ID, input_id=INPUT_ID, node_id=TARGET):
    return assess_input_readiness(
        node_id,
        task_id,
        input_id,
        chunk_size_bytes=manifest.chunk_size_bytes,
        binding=InputBinding(task_id, input_id, manifest.content_hash),
        manifest=manifest,
        observation=observation,
    )


@pytest.fixture
def manifest():
    return make_manifest(b"ababc")


@pytest.fixture
def observation(manifest):
    return make_observation(manifest, [manifest.chunks[0].chunk_hash])


@pytest.mark.parametrize(
    ("hash_positions", "full_verified", "status", "present", "missing", "logical_missing"),
    [
        ((), False, InputReadinessStatus.NO_VERIFIED_CHUNKS, (), (0, 1, 2), 5),
        ((0,), False, InputReadinessStatus.PARTIAL, (0, 1), (2,), 1),
        ((2,), False, InputReadinessStatus.PARTIAL, (2,), (0, 1), 4),
        ((0, 2), False, InputReadinessStatus.AWAITING_CONTENT_VERIFICATION, (0, 1, 2), (), 0),
        ((0, 2), True, InputReadinessStatus.VERIFIED, (0, 1, 2), (), 0),
    ],
)
def test_accessibility_counts_each_logical_chunk_position(
    manifest,
    hash_positions,
    full_verified,
    status,
    present,
    missing,
    logical_missing,
):
    hashes = [manifest.chunks[position].chunk_hash for position in hash_positions]
    report = make_observation(manifest, hashes, content_verified=full_verified)
    result = assess(manifest, report)

    assert result.status is status
    assert result.verified_chunk_positions == present
    assert result.missing_chunk_positions == missing
    assert result.available_verified_bytes == 5 - logical_missing
    assert result.missing_logical_bytes == logical_missing
    assert result.data_ready is full_verified


def test_direct_readiness_construction_requires_the_source_node(manifest, observation):
    record = dict(
        task_id=TASK_ID,
        input_id=INPUT_ID,
        chunk_size_bytes=CHUNK_SIZE,
        status=InputReadinessStatus.PARTIAL,
        manifest=manifest,
        observation=observation,
        verified_chunk_positions=(0, 1),
        missing_chunk_positions=(2,),
        available_verified_bytes=4,
        missing_logical_bytes=1,
    )
    result = InputReadiness(node_id=TARGET, **record)
    assert result == assess(manifest, observation)
    assert estimate_transfer_bytes(TARGET, [result]) == 1
    assert (
        derive_input_availability_observation(
            result, source_incarnation_id="process-a", source_revision=0
        ).node_id
        == TARGET
    )
    with pytest.raises(ValueError, match="node_id"):
        InputReadiness(node_id="other-node", **record)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("node_id", "other-node", ValueError),
        ("manifest", None, ValueError),
        ("chunk_size_bytes", 3, ValueError),
        ("missing_chunk_positions", (3,), ValueError),
        ("missing_chunk_positions", (-1,), ValueError),
        ("missing_chunk_positions", (1, 2), ValueError),
        ("verified_chunk_positions", (0,), ValueError),
        ("verified_chunk_positions", (0, 0, 1), ValueError),
        ("verified_chunk_positions", (0, True), TypeError),
        ("verified_chunk_positions", [0, 1], TypeError),
        ("available_verified_bytes", 3, ValueError),
        ("available_verified_bytes", 4.0, TypeError),
        ("missing_logical_bytes", 0, ValueError),
        ("missing_logical_bytes", True, TypeError),
        ("status", InputReadinessStatus.VERIFIED, ValueError),
        ("status", InputReadinessStatus.AWAITING_CONTENT_VERIFICATION, ValueError),
        ("status", InputReadinessStatus.PARTIAL.value, TypeError),
    ],
)
def test_replacing_readiness_cannot_override_calculated_values(
    manifest, observation, field, value, error
):
    with pytest.raises(error, match=field):
        replace(assess(manifest, observation), **{field: value})


def test_readiness_requires_observation_to_match_content_and_layout(manifest, observation):
    result = assess(manifest, observation)
    for alternate in (make_manifest(b"ababy"), make_manifest(b"ababc", chunk_size_bytes=3)):
        with pytest.raises(ValueError, match="exact selected manifest"):
            replace(result, manifest=alternate)

    other = make_manifest(b"abcdef")
    report = make_observation(other)
    same_key_with_reordered_chunks = replace(other, chunks=tuple(reversed(other.chunks)))
    with pytest.raises(ValueError, match="exact selected manifest"):
        replace(assess(other, report), manifest=same_key_with_reordered_chunks)


def test_unknown_states_do_not_infer_empty_inventory_or_create_legacy_observations(
    manifest,
    observation,
):
    binding = InputBinding(TASK_ID, INPUT_ID, manifest.content_hash)
    for selected_binding, selected_manifest, selected_report, status in (
        (None, manifest, observation, InputReadinessStatus.UNRESOLVED_INPUT),
        (binding, None, observation, InputReadinessStatus.MANIFEST_UNKNOWN),
        (binding, manifest, None, InputReadinessStatus.OBSERVATION_UNKNOWN),
    ):
        result = assess_input_readiness(
            TARGET,
            TASK_ID,
            INPUT_ID,
            chunk_size_bytes=CHUNK_SIZE,
            binding=selected_binding,
            manifest=selected_manifest,
            observation=selected_report,
        )
        assert result.status is status
        assert result.verified_chunk_positions is None
        assert result.missing_chunk_positions is None
        assert result.available_verified_bytes is None
        assert result.missing_logical_bytes is None
        assert result.data_ready is None
        assert estimate_transfer_bytes(TARGET, (result,)) is None
        assert (
            derive_input_availability_observation(
                result, source_incarnation_id="process-a", source_revision=0
            )
            is None
        )
        with pytest.raises(ValueError, match="must be None"):
            replace(result, missing_logical_bytes=0)
        with pytest.raises(ValueError, match="must be None"):
            replace(result, missing_chunk_positions=())
        with pytest.raises(ValueError, match="status"):
            replace(result, status=InputReadinessStatus.VERIFIED)


@pytest.mark.parametrize(
    ("task_id", "input_id", "node_id", "error_field"),
    [
        ("other-task", INPUT_ID, TARGET, "task_id"),
        (TASK_ID, "other-input", TARGET, "input_id"),
        (TASK_ID, INPUT_ID, "other-node", "node_id"),
    ],
)
def test_assessment_checks_requested_identities(
    manifest,
    observation,
    task_id,
    input_id,
    node_id,
    error_field,
):
    with pytest.raises(ValueError, match=error_field):
        assess_input_readiness(
            node_id,
            task_id,
            input_id,
            chunk_size_bytes=CHUNK_SIZE,
            binding=InputBinding(TASK_ID, INPUT_ID, manifest.content_hash),
            manifest=manifest,
            observation=observation,
        )


def test_assessment_rejects_a_different_content_version(manifest, observation):
    newer = make_manifest(b"ababy")
    with pytest.raises(ValueError, match="content_hash"):
        assess_input_readiness(
            TARGET,
            TASK_ID,
            INPUT_ID,
            chunk_size_bytes=CHUNK_SIZE,
            binding=InputBinding(TASK_ID, INPUT_ID, newer.content_hash),
            manifest=manifest,
        )
    with pytest.raises(ValueError, match="exact selected manifest"):
        assess(newer, observation)


def test_assessment_rejects_a_different_layout_even_for_the_same_content(manifest, observation):
    alternate = make_manifest(b"ababc", chunk_size_bytes=3)
    assert alternate.content_hash == manifest.content_hash
    with pytest.raises(ValueError, match="exact selected manifest and layout"):
        assess(alternate, observation)
    with pytest.raises(ValueError, match="configured chunk_size_bytes"):
        assess_input_readiness(
            TARGET,
            TASK_ID,
            INPUT_ID,
            chunk_size_bytes=3,
            binding=InputBinding(TASK_ID, INPUT_ID, manifest.content_hash),
            manifest=manifest,
        )


def test_same_layout_key_cannot_relabel_a_report_for_conflicting_manifest_metadata():
    selected = make_manifest(b"abcdef")
    conflicted = replace(selected, chunks=tuple(reversed(selected.chunks)))
    report = make_observation(
        selected,
        [chunk.chunk_hash for chunk in selected.chunks],
        content_verified=True,
    )

    assert conflicted.layout_key == selected.layout_key
    assert assess(selected, report).data_ready is True
    with pytest.raises(ValueError, match="exact selected manifest"):
        assess(conflicted, report)
    with pytest.raises(ValueError, match="conflicting manifests"):
        estimate_transfer_bytes(
            TARGET,
            [assess(selected, report), assess(conflicted, None, input_id="other")],
        )


def test_physical_estimate_counts_a_missing_shared_chunk_once_per_target(manifest):
    other = make_manifest(b"abxy")
    first = assess(manifest, make_observation(manifest, [manifest.chunks[-1].chunk_hash]))
    second = assess(other, make_observation(other), task_id="task-2")

    assert first.missing_logical_bytes == 4
    assert second.missing_logical_bytes == 4
    assert estimate_transfer_bytes(TARGET, [first]) == 2
    assert estimate_transfer_bytes(TARGET, [first, second]) == 4
    assert estimate_transfer_bytes(TARGET, [first, assess(other, None, task_id="task-2")]) is None
    assert estimate_transfer_bytes(TARGET, []) == 0


def test_physical_equivalence_requires_hash_and_size():
    both_bytes = make_manifest(b"ab")
    one_byte = make_manifest(b"c")
    # Structurally represent conflicting sizes for a hash in separate manifests.
    one_byte = replace(one_byte, chunks=[ChunkDescriptor(both_bytes.chunks[0].chunk_hash, 1)])
    a = assess(both_bytes, make_observation(both_bytes))
    b = assess(one_byte, make_observation(one_byte), input_id="other")

    assert estimate_transfer_bytes(TARGET, [a, b]) == 3


def test_transfer_estimate_rejects_mixed_nodes_bindings_layouts_and_process_instances(
    manifest,
    observation,
):
    known = assess(manifest, observation)
    alternate = make_manifest(b"ababc", chunk_size_bytes=3)
    newer = make_manifest(b"ababy")
    rebooted = replace(observation, source_incarnation_id="process-b", source_revision=0)
    other_node = replace(observation, node_id="node-b")

    for result, error_field in (
        (assess(manifest, other_node, node_id="node-b"), "target node_id"),
        (assess(alternate, make_observation(alternate), input_id="other"), "chunk_size_bytes"),
        (assess(newer, make_observation(newer)), "one assessment per task_id and input_id"),
        (assess(manifest, rebooted, input_id="other"), "source_incarnation_id"),
    ):
        with pytest.raises(ValueError, match=error_field):
            estimate_transfer_bytes(TARGET, [known, result])


def test_transfer_estimate_uses_one_report_per_source_stream(manifest, observation):
    first = assess(manifest, observation)
    second = assess(manifest, observation, input_id="other")
    after_eviction = replace(observation, verified_chunk_hashes=(), source_revision=10)

    assert estimate_transfer_bytes(TARGET, [first, second]) == 1
    with pytest.raises(ValueError, match="one observation per source stream"):
        estimate_transfer_bytes(TARGET, [first, assess(manifest, after_eviction, input_id="other")])


@pytest.mark.parametrize("content_verified", [False, True])
def test_empty_content_still_distinguishes_full_verification_from_zero_missing_bytes(
    content_verified,
):
    empty = make_manifest(b"")
    result = assess(empty, make_observation(empty, content_verified=content_verified))

    expected_status = (
        InputReadinessStatus.VERIFIED
        if content_verified
        else InputReadinessStatus.AWAITING_CONTENT_VERIFICATION
    )
    assert result.status is expected_status
    assert result.data_ready is content_verified
    assert result.verified_chunk_positions == result.missing_chunk_positions == ()
    assert result.available_verified_bytes == result.missing_logical_bytes == 0
    assert estimate_transfer_bytes(TARGET, [result]) == 0
    assert (
        derive_input_availability_observation(
            result, source_incarnation_id="process-a", source_revision=0
        ).expected_size_bytes
        == 0
    )
    assert assess(empty, None).data_ready is None


def test_full_content_claim_must_cover_every_expected_chunk(observation):
    with pytest.raises(ValueError, match="content_verified"):
        replace(observation, content_verified=True)
    with pytest.raises(ValueError, match="belong to the observed manifest"):
        replace(observation, verified_chunk_hashes=["f" * 64])


def test_normalization_rejects_duplicates_and_snapshots_the_input_sequence(manifest):
    first, tail = manifest.chunks[0].chunk_hash, manifest.chunks[-1].chunk_hash
    supplied = [tail.upper(), first.upper()]
    report = make_observation(manifest, supplied)
    supplied.clear()

    assert report.verified_chunk_hashes == tuple(sorted([first, tail]))
    with pytest.raises(FrozenInstanceError):
        report.source_revision = 0
    with pytest.raises(FrozenInstanceError):
        report.verified_chunk_hashes = ()
    with pytest.raises(ValueError, match="duplicates"):
        make_observation(manifest, [first, first.upper()])
    with pytest.raises(ValueError, match="SHA-256"):
        make_observation(manifest, ["bad"])


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("node_id", "\t", ValueError),
        ("manifest", None, TypeError),
        ("verified_chunk_hashes", "", TypeError),
        ("content_verified", 1, TypeError),
        ("observed_at", OBSERVED_AT.replace(tzinfo=None), ValueError),
        ("source_incarnation_id", "", ValueError),
        ("source_revision", True, TypeError),
        ("source_revision", -1, ValueError),
    ],
)
def test_report_validates_supplied_field_types_and_values(observation, field, value, error):
    with pytest.raises(error, match=field):
        replace(observation, **{field: value})


def test_revisions_are_scoped_and_accessibility_can_decrease_after_eviction(manifest, observation):
    without_local_chunks = replace(observation, verified_chunk_hashes=(), source_revision=10)
    after_restart = replace(
        without_local_chunks, source_incarnation_id="process-b", source_revision=0
    )
    other_version = make_observation(make_manifest(b"ababy"))
    other_layout = make_observation(make_manifest(b"ababc", chunk_size_bytes=3))

    assert observation.source_stream_key == (TARGET, manifest.content_hash, CHUNK_SIZE, "process-a")
    assert without_local_chunks.source_stream_key == observation.source_stream_key
    assert after_restart.source_stream_key != observation.source_stream_key
    assert after_restart.source_revision == 0
    assert other_version.source_stream_key != observation.source_stream_key
    assert other_layout.source_stream_key != observation.source_stream_key
    assert assess(manifest, observation).available_verified_bytes == 4
    assert assess(manifest, without_local_chunks).available_verified_bytes == 0
    assert assess(manifest, after_restart).available_verified_bytes == 0


def test_projection_after_restart_carries_the_projecting_process_identity(manifest, observation):
    # process-b restarts its counter and summarizes the report left on disk by process-a.
    assessment = assess(manifest, observation)
    before = derive_input_availability_observation(
        assessment, source_incarnation_id="process-a", source_revision=57
    )
    after = derive_input_availability_observation(
        assessment, source_incarnation_id="process-b", source_revision=0
    )

    assert observation.source_incarnation_id == "process-a"
    assert after.source_incarnation_id == "process-b"
    assert after.source_stream_key != before.source_stream_key
    with pytest.raises(ValueError, match="source_incarnation_id"):
        derive_input_availability_observation(
            assessment, source_incarnation_id="", source_revision=0
        )


def test_legacy_projection_uses_task_input_revision_and_the_original_wall_time(
    manifest, observation
):
    offset = timezone(timedelta(hours=3))
    non_utc = replace(observation, observed_at=OBSERVED_AT.astimezone(offset))
    assessment = assess(manifest, non_utc, task_id="consumer", input_id="input-a")
    projected = derive_input_availability_observation(
        assessment, source_incarnation_id="process-a", source_revision=2
    )

    assert projected == InputAvailabilityObservation(
        TARGET,
        "consumer",
        "input-a",
        4,
        "process-a",
        2,
        OBSERVED_AT,
        manifest.content_hash,
        5,
    )
    assert projected.observed_at.tzinfo is UTC
    assert projected.source_revision != non_utc.source_revision
    empty_cache = assess(manifest, make_observation(manifest))
    projected_empty = derive_input_availability_observation(
        empty_cache, source_incarnation_id="process-a", source_revision=3
    )
    assert projected_empty.available_verified_bytes == 0
