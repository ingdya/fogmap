"""Serialization and authenticated symmetric encryption for RestoreMap.

Uses Scrypt key derivation followed by AES-256-GCM authenticated encryption so
that both confidentiality and tampering detection are guaranteed.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from pathlib import Path
from typing import Any, cast

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .models import DecryptionError, InvalidRestoreMapError, RestoreMap

ENCRYPTED_FORMAT = "fogmap-encrypted-map"
ENCRYPTED_VERSION = "1.0"

# Associated authenticated data binds ciphertext to this application format.
_AAD = b"fogmap-map-v1"

# Default Scrypt cost parameters (N=16384, r=8, p=1) and AES-256-GCM sizes.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_LEN = 16
_NONCE_LEN = 12
_KEY_LEN = 32
_MAX_SCRYPT_MEMORY = 16 * 1024 * 1024


def _normalize_key_bytes(key: str | bytes) -> bytes:
    """Encode string keys as UTF-8 and reject empty keys."""
    raw = key.encode("utf-8") if isinstance(key, str) else key
    if not raw:
        raise DecryptionError("Encryption/decryption key must not be empty.")
    return raw


def load_key_from_file(path: Path) -> str:
    """Read a passphrase or key string from a UTF-8 file, stripping trailing line endings."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DecryptionError(f"Key file {path} is not valid UTF-8.") from exc
    key = text.rstrip("\r\n")
    if not key:
        raise DecryptionError(f"Key file {path} is empty.")
    return key


def _derive_key(key_bytes: bytes, salt: bytes, n: int, r: int, p: int) -> bytes:
    """Derive a 256-bit AES key from `key_bytes` and `salt` via Scrypt."""
    return Scrypt(salt=salt, length=_KEY_LEN, n=n, r=r, p=p).derive(key_bytes)


def _b64_decode(data: object, field_name: str) -> bytes:
    """Strictly decode an ASCII base64 string field, raising DecryptionError on failure."""
    if not isinstance(data, str):
        raise DecryptionError(f"Encrypted RestoreMap field '{field_name}' must be a base64 string.")
    try:
        return base64.b64decode(data.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise DecryptionError(f"Corrupted base64 in encrypted field '{field_name}'.") from exc


def _validate_scrypt_params(params: object) -> tuple[int, int, int, bytes]:
    """Validate Scrypt parameters against safe memory bounds and decode the salt.

    Bound the combined parameters, since limiting each value independently can
    still allow a hostile map to request an excessive amount of memory.
    """
    if not isinstance(params, dict):
        raise DecryptionError("Encrypted RestoreMap 'kdf_params' must be an object.")
    p_map = cast(dict[str, Any], params)

    def _require_param_int(name: str) -> int:
        val = p_map.get(name)
        if isinstance(val, bool) or not isinstance(val, int):
            raise DecryptionError(f"Invalid Scrypt parameter '{name}'.")
        return val

    n = _require_param_int("n")
    r = _require_param_int("r")
    p = _require_param_int("p")

    if n < 1024 or n > 2**17 or (n & (n - 1)) != 0:
        raise DecryptionError("Scrypt parameter 'n' is out of safe bounds.")
    if not (1 <= r <= 8) or not (1 <= p <= 4):
        raise DecryptionError("Scrypt parameters 'r' or 'p' are out of safe bounds.")
    if 128 * n * r > _MAX_SCRYPT_MEMORY:
        raise DecryptionError("Scrypt parameters exceed the maximum memory allowance.")

    salt = _b64_decode(p_map.get("salt"), "kdf_params.salt")
    if len(salt) != _SALT_LEN:
        raise DecryptionError(f"Encrypted RestoreMap salt must be {_SALT_LEN} bytes.")
    return n, r, p, salt


def encrypt_restore_map(restore_map: RestoreMap, key: str | bytes) -> str:
    """Encrypt a RestoreMap JSON payload with Scrypt + AES-256-GCM."""
    key_bytes = _normalize_key_bytes(key)
    plaintext = restore_map.to_json(indent=None).encode("utf-8")

    salt = os.urandom(_SALT_LEN)
    nonce = os.urandom(_NONCE_LEN)
    derived = _derive_key(key_bytes, salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    ciphertext = AESGCM(derived).encrypt(nonce, plaintext, _AAD)

    envelope = {
        "format": ENCRYPTED_FORMAT,
        "version": ENCRYPTED_VERSION,
        "kdf": "scrypt",
        "kdf_params": {
            "n": _SCRYPT_N,
            "r": _SCRYPT_R,
            "p": _SCRYPT_P,
            "salt": base64.b64encode(salt).decode("ascii"),
        },
        "cipher": "aes-256-gcm",
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
    }
    return json.dumps(envelope, ensure_ascii=False, indent=2)


def decrypt_restore_map_dict(envelope: dict[str, Any], key: str | bytes) -> RestoreMap:
    """Decrypt a parsed encrypted RestoreMap envelope dictionary."""
    key_bytes = _normalize_key_bytes(key)

    if envelope.get("format") != ENCRYPTED_FORMAT:
        raise DecryptionError("Payload is not a recognized encrypted RestoreMap.")
    if envelope.get("version") != ENCRYPTED_VERSION:
        raise DecryptionError(f"Unsupported encrypted map version: {envelope.get('version')!r}.")
    if envelope.get("kdf") != "scrypt":
        raise DecryptionError(f"Unsupported KDF: {envelope.get('kdf')!r}.")
    if envelope.get("cipher") != "aes-256-gcm":
        raise DecryptionError(f"Unsupported cipher: {envelope.get('cipher')!r}.")

    n, r, p, salt = _validate_scrypt_params(envelope.get("kdf_params"))
    nonce = _b64_decode(envelope.get("nonce"), "nonce")
    if len(nonce) != _NONCE_LEN:
        raise DecryptionError("Invalid AES-GCM nonce length.")
    ciphertext = _b64_decode(envelope.get("ciphertext"), "ciphertext")

    derived = _derive_key(key_bytes, salt, n, r, p)
    try:
        plaintext_bytes = AESGCM(derived).decrypt(nonce, ciphertext, _AAD)
    except InvalidTag as exc:
        raise DecryptionError(
            "Failed to decrypt RestoreMap: wrong key or corrupted ciphertext."
        ) from exc

    try:
        plaintext = plaintext_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DecryptionError("Decrypted RestoreMap payload is not valid UTF-8.") from exc

    return RestoreMap.from_json(plaintext)


def decrypt_restore_map(payload: str, key: str | bytes) -> RestoreMap:
    """Decrypt a serialized encrypted RestoreMap JSON string."""
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise InvalidRestoreMapError(f"Invalid RestoreMap JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise InvalidRestoreMapError("RestoreMap root must be a JSON object.")
    return decrypt_restore_map_dict(cast(dict[str, Any], parsed), key)


def serialize_restore_map(restore_map: RestoreMap, key: str | bytes | None = None) -> str:
    """Serialize RestoreMap as plaintext JSON or an AES-256-GCM encrypted envelope."""
    if key is None:
        return restore_map.to_json(indent=2)
    return encrypt_restore_map(restore_map, key)


def deserialize_restore_map(payload: str, key: str | bytes | None = None) -> RestoreMap:
    """Deserialize plaintext or encrypted RestoreMap JSON, enforcing key consistency."""
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise InvalidRestoreMapError(f"Invalid RestoreMap JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise InvalidRestoreMapError("RestoreMap root must be a JSON object.")

    mapping = cast(dict[str, Any], parsed)
    if mapping.get("format") == ENCRYPTED_FORMAT:
        if key is None:
            raise DecryptionError(
                "RestoreMap is encrypted; provide a key via --key-file or --key."
            )
        return decrypt_restore_map_dict(mapping, key)

    if key is not None:
        raise DecryptionError(
            "A decryption key was provided, but the RestoreMap is not encrypted."
        )
    return RestoreMap.from_dict(mapping)
