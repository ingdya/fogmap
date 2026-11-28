"""Lossless document restoration and SHA-256 integrity verification."""

from __future__ import annotations

import hashlib

from .models import (
    InvalidRestoreMapError,
    MapNode,
    RestoreIntegrityError,
    RestoreMap,
    VerifyReport,
)


def _sha256_hex(text: str) -> str:
    """Return the lowercase SHA-256 hex digest of UTF-8 encoded `text`."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validate_scrambled_spans(restore_map: RestoreMap) -> None:
    """Verify node ID uniqueness and contiguous scrambled-document offsets."""
    seen_ids: set[str] = set()
    for node in restore_map.nodes:
        if node.id in seen_ids:
            raise RestoreIntegrityError(f"Duplicate node id {node.id!r} in RestoreMap.")
        seen_ids.add(node.id)

    ordered_scrambled = sorted(restore_map.nodes, key=lambda n: n.scrambled_order)
    expected_s_pos = 0
    for idx, node in enumerate(ordered_scrambled):
        if node.scrambled_order != idx:
            raise RestoreIntegrityError(
                f"Scrambled order discontinuity at index {idx}: found {node.scrambled_order}."
            )
        if node.scrambled_start != expected_s_pos:
            raise RestoreIntegrityError(
                f"Scrambled offset gap at node {node.id!r}: "
                f"expected start {expected_s_pos}, got {node.scrambled_start}."
            )
        if node.scrambled_end - node.scrambled_start != len(node.display_text):
            raise RestoreIntegrityError(
                f"Display text length mismatch on node {node.id!r}."
            )
        expected_s_pos = node.scrambled_end

    if expected_s_pos != restore_map.scrambled_length:
        raise RestoreIntegrityError(
            f"Scrambled length mismatch: expected {restore_map.scrambled_length}, "
            f"got {expected_s_pos} from nodes."
        )


def _validate_original_spans(restore_map: RestoreMap) -> list[MapNode]:
    """Verify contiguous original-document offsets and return sorted content nodes."""
    content_nodes = [n for n in restore_map.nodes if n.node_type == "content"]
    content_nodes.sort(key=lambda n: n.order if n.order is not None else -1)

    expected_orig_pos = 0
    for expected_order, node in enumerate(content_nodes):
        if node.order is None or node.start is None or node.end is None:
            raise RestoreIntegrityError(
                f"Content chunk {node.id!r} is missing order or offset fields."
            )
        if node.order != expected_order:
            raise RestoreIntegrityError(
                f"Missing or out-of-sequence content chunk: expected order {expected_order}, "
                f"got {node.order}."
            )
        if node.start != expected_orig_pos:
            raise RestoreIntegrityError(
                f"Original offset discontinuity at chunk {node.id!r}: "
                f"expected start {expected_orig_pos}, got {node.start}."
            )
        if node.end - node.start != len(node.text):
            raise RestoreIntegrityError(
                f"Content chunk {node.id!r} text length ({len(node.text)}) does not match "
                f"offset span ({node.end - node.start})."
            )
        expected_orig_pos = node.end

    if expected_orig_pos != restore_map.original_length:
        raise RestoreIntegrityError(
            f"Content chunks cover {expected_orig_pos} chars, expected original_length "
            f"{restore_map.original_length}."
        )

    return content_nodes


def _validate_map_nodes_integrity(restore_map: RestoreMap) -> list[MapNode]:
    """Validate structural completeness of RestoreMap nodes and return sorted content nodes."""
    if not isinstance(restore_map, RestoreMap):
        raise InvalidRestoreMapError("Expected a RestoreMap instance.")
    _validate_scrambled_spans(restore_map)
    return _validate_original_spans(restore_map)


def decode_document(scrambled_text: str, restore_map: RestoreMap) -> str:
    """Restore the exact original document from scrambled text and RestoreMap.

    Args:
        scrambled_text: Text from the scrambled document file.
        restore_map: Validated RestoreMap containing original chunks and noise tracking.

    Returns:
        The 100% lossless restored original document string.

    Raises:
        InvalidRestoreMapError: If the RestoreMap object is invalid.
        RestoreIntegrityError: If scrambled_text, chunks, offsets, or SHA-256 fail verification.
    """
    content_nodes = _validate_map_nodes_integrity(restore_map)

    if len(scrambled_text) != restore_map.scrambled_length:
        raise RestoreIntegrityError(
            f"Scrambled document length mismatch: expected {restore_map.scrambled_length}, "
            f"got {len(scrambled_text)}."
        )

    actual_scrambled_sha256 = _sha256_hex(scrambled_text)
    if actual_scrambled_sha256 != restore_map.scrambled_sha256:
        raise RestoreIntegrityError(
            "Scrambled document SHA-256 mismatch; the scrambled file may be corrupted or modified."
        )

    for node in restore_map.nodes:
        observed_slice = scrambled_text[node.scrambled_start : node.scrambled_end]
        if observed_slice != node.display_text:
            raise RestoreIntegrityError(f"Scrambled slice mismatch on node {node.id!r}.")

    restored = "".join(node.text for node in content_nodes)
    if len(restored) != restore_map.original_length:
        raise RestoreIntegrityError(
            f"Restored length mismatch: expected {restore_map.original_length}, got {len(restored)}."
        )

    actual_original_sha256 = _sha256_hex(restored)
    if actual_original_sha256 != restore_map.original_sha256:
        raise RestoreIntegrityError(
            f"Original SHA-256 verification failed: expected {restore_map.original_sha256}, "
            f"got {actual_original_sha256}."
        )

    return restored


def verify_document(restored_text: str, restore_map: RestoreMap) -> VerifyReport:
    """Compare a restored document's SHA-256 and length against RestoreMap metadata."""
    content_nodes = _validate_map_nodes_integrity(restore_map)
    noise_count = sum(1 for n in restore_map.nodes if n.node_type == "noise")

    actual_sha256 = _sha256_hex(restored_text)
    actual_length = len(restored_text)
    valid = (
        actual_sha256 == restore_map.original_sha256
        and actual_length == restore_map.original_length
    )
    return VerifyReport(
        valid=valid,
        expected_sha256=restore_map.original_sha256,
        actual_sha256=actual_sha256,
        expected_length=restore_map.original_length,
        actual_length=actual_length,
        chunk_count=len(content_nodes),
        noise_count=noise_count,
    )


def assert_verified(restored_text: str, restore_map: RestoreMap) -> VerifyReport:
    """Verify `restored_text` against `restore_map` and raise RestoreIntegrityError on mismatch."""
    report = verify_document(restored_text, restore_map)
    if not report.valid:
        raise RestoreIntegrityError(
            f"Integrity verification failed: expected sha256={report.expected_sha256} "
            f"(len={report.expected_length}), got sha256={report.actual_sha256} "
            f"(len={report.actual_length})."
        )
    return report
