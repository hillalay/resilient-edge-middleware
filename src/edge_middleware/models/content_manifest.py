"""Content-addressed byte sequences and fixed-size chunk layouts."""

from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256

from edge_middleware.models._hash_validation import normalize_sha256
from edge_middleware.models._observation_validation import validate_nonnegative_int


DEFAULT_CHUNK_SIZE_BYTES = 64 * 1024
_EMPTY_CONTENT_HASH = sha256(b"").hexdigest()


@dataclass(frozen=True, slots=True)
class ChunkDescriptor:
    """Expected SHA-256 digest and length in bytes of one non-empty chunk."""

    chunk_hash: str
    size_bytes: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "chunk_hash", normalize_sha256(self.chunk_hash, "chunk_hash"))
        validate_nonnegative_int(self.size_bytes, "size_bytes")
        if self.size_bytes == 0:
            raise ValueError("size_bytes must be positive for a chunk")


@dataclass(frozen=True, slots=True)
class ContentManifest:
    """Describe an expected byte sequence and its layout from offset zero."""

    content_hash: str
    size_bytes: int
    chunks: Sequence[ChunkDescriptor]
    chunk_size_bytes: int = DEFAULT_CHUNK_SIZE_BYTES

    def __post_init__(self) -> None:
        object.__setattr__(self, "content_hash", normalize_sha256(self.content_hash, "content_hash"))
        validate_nonnegative_int(self.size_bytes, "size_bytes")
        validate_nonnegative_int(self.chunk_size_bytes, "chunk_size_bytes")
        if self.chunk_size_bytes == 0:
            raise ValueError("chunk_size_bytes must be positive")
        if not isinstance(self.chunks, Sequence) or isinstance(
            self.chunks, (str, bytes, bytearray, memoryview)
        ):
            raise TypeError("chunks must be a sequence of ChunkDescriptor instances")

        chunks = tuple(self.chunks)
        sizes_by_hash: dict[str, int] = {}
        total_size = 0
        for index, chunk in enumerate(chunks):
            if type(chunk) is not ChunkDescriptor:
                raise TypeError("chunks must contain ChunkDescriptor instances")
            if sizes_by_hash.setdefault(chunk.chunk_hash, chunk.size_bytes) != chunk.size_bytes:
                raise ValueError("the same chunk_hash must have the same size_bytes")
            if chunk.size_bytes > self.chunk_size_bytes or (
                index < len(chunks) - 1 and chunk.size_bytes != self.chunk_size_bytes
            ):
                raise ValueError(
                    "every non-final chunk must match chunk_size_bytes and "
                    "the final chunk must not exceed it"
                )
            total_size += chunk.size_bytes

        if total_size != self.size_bytes:
            raise ValueError("the sum of chunk sizes must match size_bytes")
        if self.size_bytes == 0 and self.content_hash != _EMPTY_CONTENT_HASH:
            raise ValueError("empty content must use the SHA-256 digest of empty bytes")
        object.__setattr__(self, "chunks", chunks)

    @property
    def layout_key(self) -> tuple[str, int]:
        """Identify the expected fixed-size layout in this contract."""
        return self.content_hash, self.chunk_size_bytes


def verify_chunk(descriptor: ChunkDescriptor, data: bytes) -> bool:
    """Check supplied bytes against a chunk's expected size and SHA-256 digest."""
    if type(descriptor) is not ChunkDescriptor:
        raise TypeError("descriptor must be a ChunkDescriptor")
    if type(data) is not bytes:
        raise TypeError("chunk data must be bytes")
    return len(data) == descriptor.size_bytes and sha256(data).hexdigest() == descriptor.chunk_hash


def verify_content(manifest: ContentManifest, chunks: Sequence[bytes]) -> bool:
    """Check the ordered chunks and the digest of their combined raw bytes."""
    if type(manifest) is not ContentManifest:
        raise TypeError("manifest must be a ContentManifest")
    if not isinstance(chunks, Sequence) or isinstance(chunks, (str, bytes, bytearray, memoryview)):
        raise TypeError("chunks must be a sequence of bytes")
    if len(chunks) != len(manifest.chunks):
        return False

    content_digest = sha256()
    for descriptor, data in zip(manifest.chunks, chunks, strict=True):
        if not verify_chunk(descriptor, data):
            return False
        content_digest.update(data)
    return content_digest.hexdigest() == manifest.content_hash
