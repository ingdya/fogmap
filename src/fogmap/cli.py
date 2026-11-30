"""Command-line interface for fogmap (encode, decode, verify)."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

from .crypto import deserialize_restore_map, load_key_from_file, serialize_restore_map
from .decoder import assert_verified, decode_document
from .models import CodecError, ScrambleLevel
from .scrambler import scramble_document


def _read_utf8_exact(path: Path, label: str) -> str:
    """Read a UTF-8 file in binary mode so exact line endings (LF/CRLF/CR) are preserved."""
    if not path.exists():
        raise FileNotFoundError(f"{label} does not exist: {path}")
    if path.is_dir():
        raise IsADirectoryError(f"{label} is a directory, expected a file: {path}")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CodecError(f"{label} is not valid UTF-8: {path}") from exc


def _write_utf8_exact(path: Path, content: str) -> None:
    """Write UTF-8 bytes directly without platform newline translation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8"))


def _resolve_key(key: str | None, key_file: Path | None) -> str | None:
    """Resolve an encryption/decryption key, preferring `key_file` over inline `key`."""
    if key_file is not None:
        if not key_file.exists():
            raise FileNotFoundError(f"Key file does not exist: {key_file}")
        if key_file.is_dir():
            raise IsADirectoryError(f"Key file path is a directory: {key_file}")
        return load_key_from_file(key_file)
    if key is not None:
        if not key:
            raise CodecError("Provided --key must not be empty.")
        return key
    return None


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for fogmap."""
    parser = argparse.ArgumentParser(
        prog="fogmap",
        description=(
            "Create fragmented, associative prose with abrupt context shifts, "
            "then restore the exact original from its RestoreMap."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # encode
    encode_p = subparsers.add_parser(
        "encode",
        help="Scramble an input document and emit a RestoreMap.",
    )
    encode_p.add_argument("input_path", type=Path, help="Path to source UTF-8 document.")
    encode_p.add_argument("--out", required=True, type=Path, help="Output path for scrambled text.")
    encode_p.add_argument("--map-out", required=True, type=Path, help="Output path for RestoreMap.")
    encode_p.add_argument(
        "--level",
        type=int,
        choices=(1, 2, 3),
        default=2,
        help="Scrambling intensity: 1=context, 2=clause interleaving, 3=dense breakup (default: 2).",
    )
    encode_p.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Deterministic integer RNG seed (auto-generated securely if omitted).",
    )
    enc_key_group = encode_p.add_mutually_exclusive_group()
    enc_key_group.add_argument(
        "--encrypt-key-file",
        type=Path,
        default=None,
        help="Path to UTF-8 passphrase/key file to encrypt the RestoreMap.",
    )
    enc_key_group.add_argument(
        "--key",
        type=str,
        default=None,
        help="Inline passphrase/key to encrypt the RestoreMap.",
    )

    # decode
    decode_p = subparsers.add_parser(
        "decode",
        help="Restore the exact original document from scrambled text and RestoreMap.",
    )
    decode_p.add_argument("scrambled_path", type=Path, help="Path to scrambled document.")
    decode_p.add_argument("--map", required=True, type=Path, help="Path to RestoreMap JSON.")
    decode_p.add_argument("--out", required=True, type=Path, help="Output path for restored document.")
    dec_key_group = decode_p.add_mutually_exclusive_group()
    dec_key_group.add_argument(
        "--key-file",
        type=Path,
        default=None,
        help="Path to UTF-8 passphrase/key file for encrypted RestoreMap.",
    )
    dec_key_group.add_argument(
        "--key",
        type=str,
        default=None,
        help="Inline passphrase/key for encrypted RestoreMap.",
    )

    # verify
    verify_p = subparsers.add_parser(
        "verify",
        help="Verify that a restored document matches the original SHA-256 in RestoreMap.",
    )
    verify_p.add_argument("restored_path", type=Path, help="Path to restored document.")
    verify_p.add_argument("--map", required=True, type=Path, help="Path to RestoreMap JSON.")
    ver_key_group = verify_p.add_mutually_exclusive_group()
    ver_key_group.add_argument(
        "--key-file",
        type=Path,
        default=None,
        help="Path to UTF-8 passphrase/key file for encrypted RestoreMap.",
    )
    ver_key_group.add_argument(
        "--key",
        type=str,
        default=None,
        help="Inline passphrase/key for encrypted RestoreMap.",
    )

    return parser


def _cmd_encode(args: argparse.Namespace) -> int:
    """Handle the `encode` subcommand."""
    source_text = _read_utf8_exact(cast(Path, args.input_path), "Input file")
    key = _resolve_key(cast(str | None, args.key), cast(Path | None, args.encrypt_key_file))
    level = cast(ScrambleLevel, args.level)
    seed = cast(int | None, args.seed)

    result = scramble_document(source_text, level=level, seed=seed)
    map_payload = serialize_restore_map(result.restore_map, key=key)

    _write_utf8_exact(cast(Path, args.out), result.scrambled_text)
    _write_utf8_exact(cast(Path, args.map_out), map_payload)

    encrypted_note = " (encrypted)" if key is not None else ""
    print(
        f"Encoded successfully: level={result.restore_map.level}, "
        f"seed={result.restore_map.seed}, "
        f"chunks={sum(1 for n in result.restore_map.nodes if n.node_type == 'content')}, "
        f"noise={sum(1 for n in result.restore_map.nodes if n.node_type == 'noise')}, "
        f"map={args.map_out}{encrypted_note}"
    )
    return 0


def _cmd_decode(args: argparse.Namespace) -> int:
    """Handle the `decode` subcommand."""
    scrambled_text = _read_utf8_exact(cast(Path, args.scrambled_path), "Scrambled file")
    map_payload = _read_utf8_exact(cast(Path, args.map), "RestoreMap file")
    key = _resolve_key(cast(str | None, args.key), cast(Path | None, args.key_file))

    restore_map = deserialize_restore_map(map_payload, key=key)
    restored_text = decode_document(scrambled_text, restore_map)
    _write_utf8_exact(cast(Path, args.out), restored_text)

    print(
        f"Decoded successfully: {args.out} "
        f"(sha256={restore_map.original_sha256}, length={restore_map.original_length})"
    )
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    """Handle the `verify` subcommand."""
    restored_text = _read_utf8_exact(cast(Path, args.restored_path), "Restored file")
    map_payload = _read_utf8_exact(cast(Path, args.map), "RestoreMap file")
    key = _resolve_key(cast(str | None, args.key), cast(Path | None, args.key_file))

    restore_map = deserialize_restore_map(map_payload, key=key)
    report = assert_verified(restored_text, restore_map)

    print(
        f"Verified OK: sha256={report.actual_sha256}, "
        f"length={report.actual_length}, chunks={report.chunk_count}, noise={report.noise_count}"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the fogmap CLI."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        if args.command == "encode":
            return _cmd_encode(args)
        if args.command == "decode":
            return _cmd_decode(args)
        if args.command == "verify":
            return _cmd_verify(args)
        parser.error(f"Unknown command: {args.command}")
    except (CodecError, FileNotFoundError, IsADirectoryError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
