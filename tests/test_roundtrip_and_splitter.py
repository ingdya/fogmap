"""Tests for lossless chunking and 100% character/newline roundtrip restoration."""

from __future__ import annotations

import pytest

from fogmap import decode_document, scramble_document, split_document
from fogmap.models import ScrambleLevel

SAMPLE_KO = (
    "1. 개요 및 배경\r\n"
    "2026년 11월 25일 기준으로 신규 결제 시스템의 월간 처리량은 1,250,000건에 도달했다. "
    "따라서 서버 응답 지연 시간은 평균 42.5ms 이하로 유지되어야 한다.\r\n\r\n"
    "2. 장애 원인 분석\r\n"
    "하지만 2026-11-20 오후 14:30경 데이터베이스 커넥션 풀이 고갈되었으며, "
    "이로 인해 API Gateway에서 503 오류가 312회 발생했다. "
    "결론적으로 재시도 백오프 정책을 즉시 적용해야 한다.\r\n\r\n"
    "3. 향후 조치 계획\r\n"
    "먼저 읽기 전용 복제본을 2대 증설하고, 다음으로 비용 상한을 ₩4,500,000으로 제한한다. "
    "단, 트래픽이 200% 이상 급증할 경우 자동 스케일링이 실행된다.\r\n"
)

SAMPLE_EN = (
    "Dr. Alice Kim reported on Nov 25, 2026 that total revenue reached $1,250,000.75 (up 18.4%).\n"
    "Therefore, the Q4 budget cap of $320,000 must remain strictly enforced, "
    "unless emergency infrastructure scaling is approved by the CTO.\n\n"
    "However, latency spikes occurred at https://api.example.com/v2/orders?region=us-east "
    "between 09:15 and 09:42 UTC; e.g., p99 climbed from 35.2ms to 410.8ms.\n"
    "In conclusion, contact ops@example.com before v2.4.1 rolls out."
)

SAMPLE_MIXED_NEWLINES = (
    "  Leading spaces and CRLF.\r\n"
    "\r\n"
    "Second line with LF only.\n"
    "Third line with CR.\r"
    "Emoji 🚀 & symbols ©±≠∞ and quotes \"3.14, not split!\" end.   \r\n\n"
)


@pytest.mark.parametrize("level", [1, 2, 3])
@pytest.mark.parametrize(
    "doc",
    [
        "",
        "   ",
        "\r\n\r\n",
        "\n  \t \r\n",
        "Single short fact: 42.",
        "단일 문장 테스트입니다. 날짜는 2026-11-25입니다.",
        SAMPLE_KO,
        SAMPLE_EN,
        SAMPLE_MIXED_NEWLINES,
        "A" * 1500 + ". " + "B" * 1500 + "!",
    ],
)
def test_roundtrip_100_percent_lossless(doc: str, level: ScrambleLevel) -> None:
    result = scramble_document(doc, level=level, seed=12345)
    restored = decode_document(result.scrambled_text, result.restore_map)
    assert restored == doc
    assert len(restored) == len(doc)


@pytest.mark.parametrize("level", [1, 2, 3])
def test_splitter_lossless_invariant_and_fact_protection(level: ScrambleLevel) -> None:
    for doc in (SAMPLE_KO, SAMPLE_EN, SAMPLE_MIXED_NEWLINES):
        chunks = split_document(doc, level=level)
        assert "".join(c.text for c in chunks) == doc
        if doc:
            assert chunks[0].start == 0
            assert chunks[-1].end == len(doc)
            for idx in range(len(chunks) - 1):
                assert chunks[idx].end == chunks[idx + 1].start
                assert chunks[idx].order == idx

    # Verify critical numeric/date/URL facts are never sliced mid-token even at level 3
    en_chunks = split_document(SAMPLE_EN, level=3)
    joined_displays = " || ".join(c.text for c in en_chunks)
    for token in (
        "$1,250,000.75",
        "18.4%",
        "https://api.example.com/v2/orders?region=us-east",
        "ops@example.com",
        "v2.4.1",
        "35.2ms",
        "410.8ms",
        "Dr.",
        "e.g.,",
    ):
        assert token in joined_displays
        assert any(token in c.text for c in en_chunks), f"Fact token {token!r} was split!"

    ko_chunks = split_document(SAMPLE_KO, level=3)
    for token in ("2026년 11월 25일", "1,250,000건", "42.5ms", "2026-11-20", "₩4,500,000", "200%"):
        assert any(token in c.text for c in ko_chunks), f"Fact token {token!r} was split!"
