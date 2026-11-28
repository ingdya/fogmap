"""Tests for RestoreMap encryption, decryption, schema validation, and integrity errors."""

from __future__ import annotations

import base64
import json
from dataclasses import replace
from pathlib import Path

import pytest

from fogmap import (
    DecryptionError,
    InvalidRestoreMapError,
    RestoreIntegrityError,
    RestoreMap,
    assert_verified,
    decode_document,
    decrypt_restore_map,
    deserialize_restore_map,
    encrypt_restore_map,
    load_key_from_file,
    scramble_document,
    serialize_restore_map,
    verify_document,
)

DOC = (
    "핵심 보고: 2026-11-25 기준 잔여 예산은 ₩12,400,000입니다.\r\n"
    "따라서 모든 지출은 사전 승인을 받아야 합니다.\r\n"
)


def test_plaintext_map_json_roundtrip() -> None:
    res = scramble_document(DOC, level=2, seed=101)
    payload = serialize_restore_map(res.restore_map)
    loaded = deserialize_restore_map(payload)
    assert loaded == res.restore_map
    assert decode_document(res.scrambled_text, loaded) == DOC


def test_encrypted_map_roundtrip_and_key_file(tmp_path: Path) -> None:
    res = scramble_document(DOC, level=3, seed=202)
    key_file = tmp_path / "secret.key"
    key_file.write_bytes(b"correct-horse-battery-staple\r\n")

    key = load_key_from_file(key_file)
    assert key == "correct-horse-battery-staple"

    encrypted = encrypt_restore_map(res.restore_map, key)
    parsed = json.loads(encrypted)
    assert parsed["format"] == "fogmap-encrypted-map"
    assert parsed["cipher"] == "aes-256-gcm"
    assert "잔여 예산" not in encrypted

    decrypted = decrypt_restore_map(encrypted, key)
    assert decrypted == res.restore_map
    assert decode_document(res.scrambled_text, decrypted) == DOC


def test_decryption_errors_on_wrong_key_or_tampering(tmp_path: Path) -> None:
    res = scramble_document(DOC, level=2, seed=303)
    encrypted = encrypt_restore_map(res.restore_map, "right-key")

    with pytest.raises(DecryptionError):
        decrypt_restore_map(encrypted, "wrong-key")

    with pytest.raises(DecryptionError):
        deserialize_restore_map(encrypted, key=None)

    with pytest.raises(DecryptionError):
        deserialize_restore_map(serialize_restore_map(res.restore_map), key="unexpected-key")

    with pytest.raises(DecryptionError):
        encrypt_restore_map(res.restore_map, "")

    empty_key = tmp_path / "empty.key"
    empty_key.write_bytes(b"\r\n")
    with pytest.raises(DecryptionError):
        load_key_from_file(empty_key)

    # Tamper ciphertext byte
    env = json.loads(encrypted)
    raw_ct = bytearray(base64.b64decode(env["ciphertext"]))
    raw_ct[0] ^= 0xFF
    env["ciphertext"] = base64.b64encode(bytes(raw_ct)).decode("ascii")
    with pytest.raises(DecryptionError):
        decrypt_restore_map(json.dumps(env), "right-key")

    # Tamper Scrypt n out of bounds
    env_dos = json.loads(encrypted)
    env_dos["kdf_params"]["n"] = 2**25
    with pytest.raises(DecryptionError):
        decrypt_restore_map(json.dumps(env_dos), "right-key")


def test_invalid_restore_map_schema_errors() -> None:
    res = scramble_document(DOC, level=1, seed=11)
    base = res.restore_map.to_dict()

    with pytest.raises(InvalidRestoreMapError):
        RestoreMap.from_json("{not json")

    with pytest.raises(InvalidRestoreMapError):
        RestoreMap.from_dict([])

    bad_ver = dict(base, version="99.0")
    with pytest.raises(InvalidRestoreMapError):
        RestoreMap.from_dict(bad_ver)

    bad_level = dict(base, level=5)
    with pytest.raises(InvalidRestoreMapError):
        RestoreMap.from_dict(bad_level)

    bad_node = dict(base)
    bad_node["nodes"] = [dict(base["nodes"][0], node_type="bogus")]
    with pytest.raises(InvalidRestoreMapError):
        RestoreMap.from_dict(bad_node)


def test_restore_integrity_errors_on_tampered_map_or_scrambled_text() -> None:
    res = scramble_document(DOC, level=2, seed=55)
    rmap = res.restore_map

    # 1. Tampered scrambled text
    with pytest.raises(RestoreIntegrityError):
        decode_document(res.scrambled_text + "!", rmap)

    # 2. Missing content node
    content_indices = [i for i, n in enumerate(rmap.nodes) if n.node_type == "content"]
    drop_idx = content_indices[0]
    missing_nodes = tuple(n for i, n in enumerate(rmap.nodes) if i != drop_idx)
    with pytest.raises(RestoreIntegrityError):
        decode_document(res.scrambled_text, replace(rmap, nodes=missing_nodes))

    # 3. Altered original SHA-256
    bad_hash_map = replace(rmap, original_sha256="0" * 64)
    with pytest.raises(RestoreIntegrityError):
        decode_document(res.scrambled_text, bad_hash_map)

    # 4. Altered chunk text with same length (caught by SHA-256)
    first_c = rmap.nodes[content_indices[0]]
    flipped = ("X" if first_c.text[0] != "X" else "Y") + first_c.text[1:]
    tampered_nodes = tuple(
        replace(n, text=flipped) if i == content_indices[0] else n
        for i, n in enumerate(rmap.nodes)
    )
    with pytest.raises(RestoreIntegrityError):
        decode_document(res.scrambled_text, replace(rmap, nodes=tampered_nodes))


def test_verify_document_and_assert_verified() -> None:
    res = scramble_document(DOC, level=2, seed=88)
    ok = verify_document(DOC, res.restore_map)
    assert ok.valid is True
    assert ok.expected_sha256 == ok.actual_sha256
    assert assert_verified(DOC, res.restore_map).valid is True

    bad = verify_document(DOC.replace("\r\n", "\n"), res.restore_map)
    assert bad.valid is False
    with pytest.raises(RestoreIntegrityError):
        assert_verified(DOC.replace("\r\n", "\n"), res.restore_map)
