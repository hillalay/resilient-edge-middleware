from dataclasses import FrozenInstanceError, replace
from hashlib import sha256

import pytest

from edge_middleware.models.content_manifest import (
    DEFAULT_CHUNK_SIZE_BYTES,
    ChunkDescriptor,
    ContentManifest,
    verify_chunk,
    verify_content,
)


ABC_HASH = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
EMPTY_HASH = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def describe(data):
    return ChunkDescriptor(sha256(data).hexdigest(), len(data))


@pytest.fixture
def manifest():
    return ContentManifest(ABC_HASH, 3, [describe(b"ab"), describe(b"c")], chunk_size_bytes=2)


def test_digests_are_normalized_and_phase_6_1_can_verify_known_sha256(manifest):
    uppercase_manifest = replace(manifest, content_hash=ABC_HASH.upper())
    uppercase_chunk = replace(manifest.chunks[0], chunk_hash=manifest.chunks[0].chunk_hash.upper())

    assert uppercase_manifest == manifest
    assert uppercase_chunk == manifest.chunks[0]
    assert verify_chunk(uppercase_chunk, b"ab")
    assert verify_content(uppercase_manifest, (b"ab", b"c"))


@pytest.mark.parametrize("field", ["content_hash", "chunk_hash"])
@pytest.mark.parametrize(
    ("value", "error"),
    [
        ("", ValueError),
        ("a" * 63, ValueError),
        ("a" * 65, ValueError),
        ("g" * 64, ValueError),
        ("ａ" * 64, ValueError),
        ("a" * 64 + "\n", ValueError),
        ("sha256:" + "a" * 64, ValueError),
        (b"a" * 64, TypeError),
        (None, TypeError),
    ],
)
def test_rejects_invalid_sha256(manifest, field, value, error):
    record = manifest if field == "content_hash" else manifest.chunks[0]
    with pytest.raises(error, match=field):
        replace(record, **{field: value})


@pytest.mark.parametrize("value", [True, 2.0, "2", None])
def test_sizes_require_exact_integers(manifest, value):
    for record, field in (
        (manifest, "size_bytes"),
        (manifest, "chunk_size_bytes"),
        (manifest.chunks[0], "size_bytes"),
    ):
        with pytest.raises(TypeError, match=field):
            replace(record, **{field: value})


def test_negative_sizes_and_zero_chunk_sizes_are_invalid(manifest):
    for record, field, value in (
        (manifest, "size_bytes", -1),
        (manifest, "chunk_size_bytes", -1),
        (manifest, "chunk_size_bytes", 0),
        (manifest.chunks[0], "size_bytes", -1),
        (manifest.chunks[0], "size_bytes", 0),
    ):
        with pytest.raises(ValueError, match=field):
            replace(record, **{field: value})


@pytest.mark.parametrize("size_bytes", [0, 2, 4])
def test_size_must_match_chunk_sum(manifest, size_bytes):
    with pytest.raises(ValueError, match="sum of chunk sizes"):
        replace(manifest, size_bytes=size_bytes)


def test_nonempty_content_requires_chunks(manifest):
    with pytest.raises(ValueError, match="sum of chunk sizes"):
        replace(manifest, chunks=())


def test_short_nonfinal_and_oversized_final_chunks_are_invalid(manifest):
    with pytest.raises(ValueError, match="non-final chunk"):
        replace(manifest, chunks=(describe(b"a"), describe(b"bc")))
    with pytest.raises(ValueError, match="final chunk"):
        replace(manifest, chunks=(describe(b"abc"),))


def test_pilot_default_allows_full_chunks_and_a_short_tail():
    first = b"x" * (64 * 1024)
    tail = b"y"
    data = (first, tail)
    manifest = ContentManifest(
        sha256(first + tail).hexdigest(),
        len(first) + len(tail),
        [describe(chunk) for chunk in data],
    )

    assert manifest.chunk_size_bytes == DEFAULT_CHUNK_SIZE_BYTES == 64 * 1024
    assert verify_content(manifest, data)


def test_empty_content_uses_the_empty_sha256_and_no_chunks():
    empty = ContentManifest(EMPTY_HASH, 0, [])

    assert empty.chunks == ()
    assert verify_content(empty, ())
    assert not verify_content(empty, (b"",))
    with pytest.raises(ValueError, match="digest of empty bytes"):
        replace(empty, content_hash=ABC_HASH)
    with pytest.raises(ValueError, match="sum of chunk sizes"):
        replace(empty, chunks=(describe(b"a"),))


def test_same_hash_can_occupy_multiple_positions_with_the_same_size():
    chunk = describe(b"ab")
    manifest = ContentManifest(sha256(b"abab").hexdigest(), 4, (chunk, chunk), chunk_size_bytes=2)

    assert manifest.chunks == (chunk, chunk)
    assert verify_content(manifest, (b"ab", b"ab"))


def test_rejects_inconsistent_sizes_for_the_same_normalized_chunk_hash(manifest):
    first = manifest.chunks[0]
    inconsistent = ChunkDescriptor(first.chunk_hash.upper(), 1)

    with pytest.raises(ValueError, match="same chunk_hash must have the same size_bytes"):
        replace(manifest, chunks=(first, inconsistent))


def test_layout_key_preserves_content_identity_across_chunk_sizes(manifest):
    other_layout = replace(manifest, chunk_size_bytes=3, chunks=(describe(b"abc"),))

    assert manifest.content_hash == other_layout.content_hash
    assert manifest.layout_key == (ABC_HASH, 2)
    assert other_layout.layout_key == (ABC_HASH, 3)
    assert verify_content(manifest, (b"ab", b"c"))
    assert verify_content(other_layout, (b"abc",))
    assert not verify_content(other_layout, (b"ab", b"c"))


def test_manifest_preserves_a_snapshot_of_the_ordered_chunk_collection(manifest):
    original = list(manifest.chunks)
    snapshot = replace(manifest, chunks=original)
    original.reverse()
    original.clear()

    assert type(snapshot.chunks) is tuple
    assert snapshot.chunks == manifest.chunks
    with pytest.raises(FrozenInstanceError):
        snapshot.chunk_size_bytes = 3
    with pytest.raises(FrozenInstanceError):
        snapshot.chunks[0].size_bytes = 1


@pytest.mark.parametrize("chunks", [None, {}, set(), "", b"", memoryview(b""), ("chunk",)])
def test_manifest_requires_an_ordered_sequence_of_descriptors(manifest, chunks):
    with pytest.raises(TypeError, match="ChunkDescriptor"):
        replace(manifest, chunks=chunks)


def test_chunk_verification_rejects_wrong_length_and_corruption(manifest):
    assert not verify_chunk(manifest.chunks[0], b"a")
    assert not verify_chunk(manifest.chunks[0], b"ax")


@pytest.mark.parametrize(
    "chunks", [(b"ax", b"c"), (b"c", b"ab"), (b"ab",), (b"ab", b"c", b"d")]
)
def test_content_verification_rejects_corrupt_reordered_missing_and_extra_chunks(manifest, chunks):
    assert not verify_content(manifest, chunks)


def test_valid_chunk_digests_can_still_conflict_with_the_expected_content_digest():
    ordered_data = (b"a", b"b", b"c")
    correct = ContentManifest(
        ABC_HASH, 3, tuple(describe(data) for data in ordered_data), chunk_size_bytes=1
    )
    conflicting = replace(correct, chunks=tuple(reversed(correct.chunks)))
    wrong_order = tuple(reversed(ordered_data))

    assert correct != conflicting
    assert correct.layout_key == conflicting.layout_key
    assert verify_content(correct, ordered_data)
    assert all(
        verify_chunk(descriptor, data)
        for descriptor, data in zip(conflicting.chunks, wrong_order, strict=True)
    )
    assert not verify_content(conflicting, wrong_order)


def test_byte_verification_requires_models_and_ordered_immutable_byte_values(manifest):
    with pytest.raises(TypeError, match="descriptor"):
        verify_chunk(manifest, b"ab")
    with pytest.raises(TypeError, match="chunk data"):
        verify_chunk(manifest.chunks[0], bytearray(b"ab"))
    with pytest.raises(TypeError, match="manifest"):
        verify_content(manifest.chunks[0], (b"ab",))
    with pytest.raises(TypeError, match="sequence of bytes"):
        verify_content(ContentManifest(EMPTY_HASH, 0, ()), b"")
    with pytest.raises(TypeError, match="chunk data"):
        verify_content(manifest, (b"ab", "c"))
