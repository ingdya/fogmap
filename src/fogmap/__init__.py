"""Reversible non-linear document scrambler and 100% lossless restorer."""

from .crypto import (
    decrypt_restore_map,
    deserialize_restore_map,
    encrypt_restore_map,
    load_key_from_file,
    serialize_restore_map,
)
from .decoder import assert_verified, decode_document, verify_document
from .models import (
    ALGORITHM_ID,
    MAP_VERSION,
    Chunk,
    ChunkKind,
    CodecError,
    DecryptionError,
    EncodeResult,
    InvalidOptionsError,
    InvalidRestoreMapError,
    MapNode,
    NodeType,
    RestoreIntegrityError,
    RestoreMap,
    ScrambleLevel,
    VerifyReport,
)
from .scrambler import scramble_document
from .splitter import split_document

__all__ = [
    "ALGORITHM_ID",
    "MAP_VERSION",
    "Chunk",
    "ChunkKind",
    "CodecError",
    "DecryptionError",
    "EncodeResult",
    "InvalidOptionsError",
    "InvalidRestoreMapError",
    "MapNode",
    "NodeType",
    "RestoreIntegrityError",
    "RestoreMap",
    "ScrambleLevel",
    "VerifyReport",
    "assert_verified",
    "decode_document",
    "decrypt_restore_map",
    "deserialize_restore_map",
    "encrypt_restore_map",
    "load_key_from_file",
    "scramble_document",
    "serialize_restore_map",
    "split_document",
    "verify_document",
]
