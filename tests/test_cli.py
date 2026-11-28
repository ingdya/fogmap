"""Tests for CLI subcommands (encode, decode, verify) and non-zero error exit codes."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from fogmap.cli import main

DOC_BYTES = (
    "1. 프로젝트 요약\r\n"
    "2026-11-25 기준 서버 가용성은 99.95%이며, 월 비용은 $2,400입니다. "
    "따라서 백업 노드는 2개로 유지해야 합니다.\r\n\r\n"
    "2. 장애 대응\r\n"
    "하지만 피크 시간대 트래픽이 150% 증가하면 자동 확장이 필요합니다.\r\n"
).encode("utf-8")


def test_cli_encode_decode_verify_roundtrip_crlf_exact(tmp_path: Path) -> None:
    inp = tmp_path / "source.txt"
    scrambled = tmp_path / "scrambled.txt"
    rmap = tmp_path / "restore.map.json"
    restored = tmp_path / "restored.txt"
    inp.write_bytes(DOC_BYTES)

    rc_enc = main(
        [
            "encode",
            str(inp),
            "--out",
            str(scrambled),
            "--map-out",
            str(rmap),
            "--level",
            "3",
            "--seed",
            "2026",
        ]
    )
    assert rc_enc == 0
    assert scrambled.exists()
    assert rmap.exists()
    assert scrambled.read_bytes() != DOC_BYTES

    rc_dec = main(
        [
            "decode",
            str(scrambled),
            "--map",
            str(rmap),
            "--out",
            str(restored),
        ]
    )
    assert rc_dec == 0
    assert restored.read_bytes() == DOC_BYTES

    rc_ver = main(["verify", str(restored), "--map", str(rmap)])
    assert rc_ver == 0


def test_cli_encrypted_workflow_with_key_file_and_inline_key(tmp_path: Path) -> None:
    inp = tmp_path / "source.txt"
    scrambled = tmp_path / "scrambled.txt"
    rmap = tmp_path / "restore.enc.json"
    restored = tmp_path / "restored.txt"
    key_file = tmp_path / "map.key"
    wrong_key_file = tmp_path / "wrong.key"

    inp.write_bytes(DOC_BYTES)
    key_file.write_bytes(b"super-secret-passphrase\n")
    wrong_key_file.write_bytes(b"incorrect-passphrase\n")

    assert (
        main(
            [
                "encode",
                str(inp),
                "--out",
                str(scrambled),
                "--map-out",
                str(rmap),
                "--level",
                "2",
                "--seed",
                "99",
                "--encrypt-key-file",
                str(key_file),
            ]
        )
        == 0
    )

    assert "프로젝트 요약" not in rmap.read_text(encoding="utf-8")

    # Missing key fails
    assert main(["decode", str(scrambled), "--map", str(rmap), "--out", str(restored)]) != 0
    # Wrong key fails
    assert (
        main(
            [
                "decode",
                str(scrambled),
                "--map",
                str(rmap),
                "--out",
                str(restored),
                "--key-file",
                str(wrong_key_file),
            ]
        )
        != 0
    )

    # Correct key succeeds
    assert (
        main(
            [
                "decode",
                str(scrambled),
                "--map",
                str(rmap),
                "--out",
                str(restored),
                "--key-file",
                str(key_file),
            ]
        )
        == 0
    )
    assert restored.read_bytes() == DOC_BYTES

    # Verify with key-file and inline --key
    assert main(["verify", str(restored), "--map", str(rmap), "--key-file", str(key_file)]) == 0
    assert (
        main(["verify", str(restored), "--map", str(rmap), "--key", "super-secret-passphrase"])
        == 0
    )
    assert (
        main(["verify", str(restored), "--map", str(rmap), "--key-file", str(wrong_key_file)])
        != 0
    )


def test_cli_error_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "missing.txt"
    out = tmp_path / "out.txt"
    rmap = tmp_path / "bad.map.json"
    scrambled = tmp_path / "scrambled.txt"
    inp = tmp_path / "in.txt"
    inp.write_bytes(DOC_BYTES)

    # 1. Missing input file
    assert main(["encode", str(missing), "--out", str(out), "--map-out", str(rmap)]) != 0
    err = capsys.readouterr().err
    assert "does not exist" in err

    # 2. Corrupted map JSON on decode and verify
    scrambled.write_text("dummy", encoding="utf-8")
    rmap.write_text("{corrupt", encoding="utf-8")
    assert main(["decode", str(scrambled), "--map", str(rmap), "--out", str(out)]) != 0
    assert main(["verify", str(inp), "--map", str(rmap)]) != 0

    # 3. Verify mismatch returns non-zero
    valid_map = tmp_path / "valid.map.json"
    assert (
        main(
            [
                "encode",
                str(inp),
                "--out",
                str(scrambled),
                "--map-out",
                str(valid_map),
                "--level",
                "1",
                "--seed",
                "1",
            ]
        )
        == 0
    )
    tampered = tmp_path / "tampered.txt"
    tampered.write_bytes(DOC_BYTES.replace(b"\r\n", b"\n"))
    assert main(["verify", str(tampered), "--map", str(valid_map)]) != 0

    # 4. Tampered scrambled file fails decode
    scrambled.write_text("corrupted scrambled content", encoding="utf-8")
    assert main(["decode", str(scrambled), "--map", str(valid_map), "--out", str(out)]) != 0

    # 5. Invalid level rejected by argparse
    with pytest.raises(SystemExit) as exc_info:
        main(["encode", str(inp), "--out", str(out), "--map-out", str(valid_map), "--level", "4"])
    assert exc_info.value.code != 0


def test_cli_subprocess_entrypoint(tmp_path: Path) -> None:
    inp = tmp_path / "doc.txt"
    scrambled = tmp_path / "scrambled.txt"
    rmap = tmp_path / "map.json"
    restored = tmp_path / "restored.txt"
    inp.write_bytes(DOC_BYTES)

    enc = subprocess.run(
        [
            sys.executable,
            "-m",
            "fogmap",
            "encode",
            str(inp),
            "--out",
            str(scrambled),
            "--map-out",
            str(rmap),
            "--level",
            "2",
            "--seed",
            "7",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert enc.returncode == 0, enc.stderr

    dec = subprocess.run(
        [
            sys.executable,
            "-m",
            "fogmap",
            "decode",
            str(scrambled),
            "--map",
            str(rmap),
            "--out",
            str(restored),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dec.returncode == 0, dec.stderr
    assert restored.read_bytes() == DOC_BYTES

    ver = subprocess.run(
        [
            sys.executable,
            "-m",
            "fogmap",
            "verify",
            str(restored),
            "--map",
            str(rmap),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ver.returncode == 0, ver.stderr
