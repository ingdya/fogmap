"""Core data models, type aliases, and custom exceptions for fogmap.

The central data flow is:
  original text
    -> split_document()     -> list[Chunk]
    -> scramble_document()  -> EncodeResult(scrambled_text, RestoreMap)
    -> decode_document()    -> restored original text   (100% lossless)

RestoreMap is the key artifact: it records every original Chunk and every
inserted noise fragment so that the original text can be reconstructed byte-
for-byte regardless of what appears in the scrambled document.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal, cast

# ── Schema version constants ──────────────────────────────────────────────────

MAP_VERSION = "1.0"
ALGORITHM_ID = "non-linear-disorg-v1"

# ── Type aliases ──────────────────────────────────────────────────────────────

ScrambleLevel = Literal[1, 2, 3]
"""Scrambling intensity: 1=sentence-level context disruption,
2=clause-level interleaving, 3=phrase-level dense breakup."""

ChunkKind = Literal["sentence", "clause", "phrase", "boundary"]
"""Structural category of a Chunk.

- ``sentence`` – a full sentence or the only occupant of its line.
- ``clause``   – a sub-sentence piece split at a clause boundary (;, —, comma + conjunction).
- ``phrase``   – a further sub-clause fragment produced at level 3.
- ``boundary`` – pure whitespace/newline text between semantic chunks.
  Boundary chunks are stored in RestoreMap but never shown in scrambled output.
"""

NodeType = Literal["content", "noise"]
"""Whether a MapNode originated from the source document (content) or was
fabricated as a distractor fragment (noise)."""


# ── Exceptions ────────────────────────────────────────────────────────────────


class CodecError(Exception):
    """Base exception for all fogmap errors."""


class InvalidOptionsError(CodecError):
    """Raised when invalid encoding/decoding options are supplied."""


class InvalidRestoreMapError(CodecError):
    """Raised when a RestoreMap is malformed, incomplete, or has an invalid schema."""


class RestoreIntegrityError(CodecError):
    """Raised when document restoration or SHA-256 integrity verification fails."""


class DecryptionError(CodecError):
    """Raised when RestoreMap encryption or decryption fails."""


# ── JSON field helpers ────────────────────────────────────────────────────────
# Python's json.loads() returns bool as a subclass of int, so plain isinstance(v, int)
# would silently accept True/False as integers.  These helpers enforce the strict
# distinction required by the RestoreMap schema.


def _is_strict_int(value: object) -> bool:
    """Return True only for real integers, excluding booleans."""
    return isinstance(value, int) and not isinstance(value, bool)


def _require_str(mapping: dict[str, Any], key: str) -> str:
    """Extract a required string field, raising InvalidRestoreMapError on failure."""
    if key not in mapping:
        raise InvalidRestoreMapError(f"Missing required field '{key}' in RestoreMap.")
    value = mapping[key]
    if not isinstance(value, str):
        raise InvalidRestoreMapError(f"Field '{key}' must be a string.")
    return value


def _require_int(mapping: dict[str, Any], key: str) -> int:
    """Extract a required integer field, raising InvalidRestoreMapError on failure."""
    if key not in mapping:
        raise InvalidRestoreMapError(f"Missing required field '{key}' in RestoreMap.")
    value = mapping[key]
    if not _is_strict_int(value):
        raise InvalidRestoreMapError(f"Field '{key}' must be an integer.")
    return cast(int, value)


def _nullable_int(mapping: dict[str, Any], key: str) -> int | None:
    """Extract a required field that is either an integer or JSON null.

    The field *must* be present; absence is an error.  The value may be null
    (None) for noise nodes where original-document offsets do not apply.
    """
    if key not in mapping:
        raise InvalidRestoreMapError(f"Missing required field '{key}' in RestoreMap.")
    value = mapping[key]
    if value is None:
        return None
    if not _is_strict_int(value):
        raise InvalidRestoreMapError(f"Field '{key}' must be an integer or null.")
    return cast(int, value)


def _require_bool(mapping: dict[str, Any], key: str) -> bool:
    """Extract a required boolean field, raising InvalidRestoreMapError on failure."""
    if key not in mapping:
        raise InvalidRestoreMapError(f"Missing required field '{key}' in RestoreMap.")
    value = mapping[key]
    if not isinstance(value, bool):
        raise InvalidRestoreMapError(f"Field '{key}' must be a boolean.")
    return value


# ── Core data structures ──────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Chunk:
    """A single lossless structural unit sliced from the original document.

    Chunks are contiguous, non-overlapping, and together cover the full source
    text with no gaps: ``"".join(c.text for c in chunks) == original_text``.

    Attributes:
        id:              Unique identifier (e.g. ``"c0042"``).
        text:            Verbatim slice of the original document, including any
                         trailing whitespace and line terminators.
        order:           Zero-based position in the original chunk sequence.
        start:           Byte/character offset into the original document (inclusive).
        end:             Byte/character offset into the original document (exclusive).
        paragraph_index: Which paragraph this chunk belongs to (used for topic
                         assignment during scrambling).
        sentence_index:  Which sentence this chunk came from (used to avoid placing
                         adjacent clauses next to each other at level 2+).
        kind:            Structural category (see ``ChunkKind``).
        has_fact:        True when the chunk contains a number, currency symbol,
                         acronym, or other fact-like token that must be preserved.
    """

    id: str
    text: str
    order: int
    start: int
    end: int
    paragraph_index: int
    sentence_index: int
    kind: ChunkKind
    has_fact: bool


@dataclass(frozen=True, slots=True)
class MapNode:
    """One entry in the RestoreMap, representing either a content chunk or noise.

    Two parallel representations of the text are stored:

    - ``text`` – the **exact original** source slice (for lossless restoration).
      For noise nodes this holds the fabricated fragment text.
    - ``display_text`` – what actually appears in the scrambled document, including
      the trailing separator (space, newline, em-dash, …).  Content nodes may differ
      from ``text`` because leading logical connectives are stripped for display.
      Boundary (whitespace-only) chunks have an empty ``display_text`` and are
      never shown in scrambled output.

    Attributes:
        id:               Unique identifier matching the original Chunk id, or
                          ``"n0000"``-style id for noise nodes.
        node_type:        ``"content"`` for original chunks, ``"noise"`` for
                          fabricated distractor fragments.
        text:             Source text used for restoration (content) or the
                          fabricated fragment body (noise).
        display_text:     Text that appears in the scrambled document, including
                          the trailing separator character(s).
        order:            Original sequential position (None for noise nodes).
        start:            Character offset in the original document (None for noise).
        end:              Character offset in the original document (None for noise).
        scrambled_order:  Position of this node in the scrambled sequence.
        scrambled_start:  Character offset in the scrambled document (inclusive).
        scrambled_end:    Character offset in the scrambled document (exclusive).
        paragraph_index:  Original paragraph index (None for noise nodes).
        has_fact:         True when this chunk contains a fact-like token.
    """

    id: str
    node_type: NodeType
    text: str
    display_text: str
    order: int | None
    start: int | None
    end: int | None
    scrambled_order: int
    scrambled_start: int
    scrambled_end: int
    paragraph_index: int | None
    has_fact: bool

    def to_dict(self) -> dict[str, Any]:
        """Convert this node to a JSON-serializable dictionary."""
        return {
            "id": self.id,
            "node_type": self.node_type,
            "text": self.text,
            "display_text": self.display_text,
            "order": self.order,
            "start": self.start,
            "end": self.end,
            "scrambled_order": self.scrambled_order,
            "scrambled_start": self.scrambled_start,
            "scrambled_end": self.scrambled_end,
            "paragraph_index": self.paragraph_index,
            "has_fact": self.has_fact,
        }

    @classmethod
    def from_dict(cls, data: object) -> MapNode:
        """Deserialize and validate a MapNode from a parsed JSON dictionary."""
        if not isinstance(data, dict):
            raise InvalidRestoreMapError("Each node in RestoreMap must be a JSON object.")
        mapping = cast(dict[str, Any], data)

        node_id = _require_str(mapping, "id")
        raw_type = _require_str(mapping, "node_type")
        if raw_type not in ("content", "noise"):
            raise InvalidRestoreMapError(f"Invalid node_type: {raw_type!r}.")
        node_type = cast(NodeType, raw_type)

        text = _require_str(mapping, "text")
        display_text = _require_str(mapping, "display_text")
        order = _nullable_int(mapping, "order")
        start = _nullable_int(mapping, "start")
        end = _nullable_int(mapping, "end")
        scrambled_order = _require_int(mapping, "scrambled_order")
        scrambled_start = _require_int(mapping, "scrambled_start")
        scrambled_end = _require_int(mapping, "scrambled_end")
        paragraph_index = _nullable_int(mapping, "paragraph_index")
        has_fact = _require_bool(mapping, "has_fact")

        if scrambled_order < 0 or scrambled_start < 0 or scrambled_end < scrambled_start:
            raise InvalidRestoreMapError(
                f"Invalid scrambled span on node {node_id!r}: "
                f"({scrambled_order}, {scrambled_start}, {scrambled_end})."
            )

        if node_type == "content":
            if order is None or start is None or end is None:
                raise InvalidRestoreMapError(
                    f"Content node {node_id!r} must define order, start, and end."
                )
            if order < 0 or start < 0 or end < start:
                raise InvalidRestoreMapError(
                    f"Invalid original span on content node {node_id!r}."
                )
        else:
            if order is not None or start is not None or end is not None:
                raise InvalidRestoreMapError(
                    f"Noise node {node_id!r} must have null order, start, and end."
                )

        return cls(
            id=node_id,
            node_type=node_type,
            text=text,
            display_text=display_text,
            order=order,
            start=start,
            end=end,
            scrambled_order=scrambled_order,
            scrambled_start=scrambled_start,
            scrambled_end=scrambled_end,
            paragraph_index=paragraph_index,
            has_fact=has_fact,
        )


@dataclass(frozen=True, slots=True)
class RestoreMap:
    """Complete lossless restoration and verification metadata for a scrambled document.

    The ``nodes`` tuple is stored in **scrambled order** (ascending ``scrambled_order``).
    To reconstruct the original text, filter for content nodes and sort by ``order``.

    Attributes:
        version:          RestoreMap schema version (must equal ``MAP_VERSION``).
        algorithm:        Scramble algorithm identifier (must equal ``ALGORITHM_ID``).
        level:            Scrambling intensity used when encoding (1, 2, or 3).
        seed:             Integer RNG seed that makes the scramble deterministic.
        original_sha256:  SHA-256 hex digest of the original document (UTF-8 encoded).
        original_length:  Character length of the original document.
        scrambled_sha256: SHA-256 hex digest of the scrambled document.
        scrambled_length: Character length of the scrambled document.
        created_at:       ISO-8601 UTC timestamp of when the RestoreMap was created.
        nodes:            All content and noise nodes, in scrambled order.
    """

    version: str
    algorithm: str
    level: ScrambleLevel
    seed: int
    original_sha256: str
    original_length: int
    scrambled_sha256: str
    scrambled_length: int
    created_at: str
    nodes: tuple[MapNode, ...]

    def to_dict(self) -> dict[str, Any]:
        """Convert this RestoreMap to a JSON-serializable dictionary."""
        return {
            "version": self.version,
            "algorithm": self.algorithm,
            "level": self.level,
            "seed": self.seed,
            "original_sha256": self.original_sha256,
            "original_length": self.original_length,
            "scrambled_sha256": self.scrambled_sha256,
            "scrambled_length": self.scrambled_length,
            "created_at": self.created_at,
            "nodes": [node.to_dict() for node in self.nodes],
        }

    def to_json(self, indent: int | None = 2) -> str:
        """Serialize this RestoreMap to a UTF-8 JSON string."""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_dict(cls, data: object) -> RestoreMap:
        """Deserialize and validate a RestoreMap from a parsed JSON dictionary."""
        if not isinstance(data, dict):
            raise InvalidRestoreMapError("RestoreMap root must be a JSON object.")
        mapping = cast(dict[str, Any], data)

        version = _require_str(mapping, "version")
        if version != MAP_VERSION:
            raise InvalidRestoreMapError(f"Unsupported RestoreMap version: {version!r}.")

        algorithm = _require_str(mapping, "algorithm")
        if algorithm != ALGORITHM_ID:
            raise InvalidRestoreMapError(f"Unsupported RestoreMap algorithm: {algorithm!r}.")

        raw_level = _require_int(mapping, "level")
        if raw_level not in (1, 2, 3):
            raise InvalidRestoreMapError(f"Invalid scramble level in RestoreMap: {raw_level!r}.")
        level = cast(ScrambleLevel, raw_level)

        seed = _require_int(mapping, "seed")
        original_sha256 = _require_str(mapping, "original_sha256")
        original_length = _require_int(mapping, "original_length")
        scrambled_sha256 = _require_str(mapping, "scrambled_sha256")
        scrambled_length = _require_int(mapping, "scrambled_length")
        created_at = _require_str(mapping, "created_at")

        if original_length < 0 or scrambled_length < 0:
            raise InvalidRestoreMapError("Document lengths in RestoreMap must be non-negative.")

        raw_nodes = mapping.get("nodes")
        if not isinstance(raw_nodes, list):
            raise InvalidRestoreMapError("Field 'nodes' must be a list.")

        nodes = tuple(MapNode.from_dict(item) for item in raw_nodes)
        return cls(
            version=version,
            algorithm=algorithm,
            level=level,
            seed=seed,
            original_sha256=original_sha256,
            original_length=original_length,
            scrambled_sha256=scrambled_sha256,
            scrambled_length=scrambled_length,
            created_at=created_at,
            nodes=nodes,
        )

    @classmethod
    def from_json(cls, payload: str) -> RestoreMap:
        """Parse and validate a RestoreMap from a JSON string."""
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise InvalidRestoreMapError(f"Invalid RestoreMap JSON: {exc}") from exc
        return cls.from_dict(parsed)


# ── Result containers ─────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class EncodeResult:
    """Output produced by :func:`~fogmap.scrambler.scramble_document`.

    Attributes:
        scrambled_text: The visible, disorganized version of the document.
        restore_map:    Metadata needed to reconstruct the exact original text.
    """

    scrambled_text: str
    restore_map: RestoreMap


@dataclass(frozen=True, slots=True)
class VerifyReport:
    """Result of verifying a restored document against RestoreMap metadata.

    Attributes:
        valid:            True when both SHA-256 and length match the original.
        expected_sha256:  SHA-256 recorded in the RestoreMap.
        actual_sha256:    SHA-256 of the text being verified.
        expected_length:  Character length recorded in the RestoreMap.
        actual_length:    Character length of the text being verified.
        chunk_count:      Number of content chunks in the RestoreMap.
        noise_count:      Number of noise fragments in the RestoreMap.
    """

    valid: bool
    expected_sha256: str
    actual_sha256: str
    expected_length: int
    actual_length: int
    chunk_count: int
    noise_count: int
