"""Tests for scrambling levels, non-linear structure, connective weakening, and seed determinism."""

from __future__ import annotations

import pytest

import fogmap.scrambler as scrambler_module
from fogmap import InvalidOptionsError, decode_document, scramble_document, split_document
from fogmap.scrambler import _EN_NOISE_FRAGMENTS, _build_association_index, _transition_quality

MULTI_TOPIC_DOC = (
    "첫 번째 주제: 2026년 1분기 매출은 9억 2,000만 원으로 전년 대비 14.5% 증가했다. "
    "따라서 마케팅 예산을 다음 분기에 추가로 배정하기로 결정했다.\n\n"
    "두 번째 주제: 물류 창고의 평균 출고 대기 시간은 3.2시간으로 측정되었으며, "
    "하지만 야간 교대 인력이 부족해 특정 요일에는 병목이 발생한다. "
    "결론적으로 자동 분류 컨베이어 도입이 시급하다.\n\n"
    "세 번째 주제: 고객 지원팀의 1차 응답률은 92%를 기록했으나, "
    "그러므로 주말 당직 체계를 개편해 만족도를 96% 이상으로 끌어올릴 계획이다."
)

MULTI_CLAUSE_EN = (
    "First, the primary sensor calibrated at 99.4% accuracy during morning trials; "
    "however, thermal drift appeared after four continuous hours of operation. "
    "Therefore, engineers scheduled a cooling cycle every 90 minutes.\n\n"
    "Second, the backup battery bank held 14.8 kWh across all racks, "
    "while the secondary inverter logged zero faults on Nov 25, 2026. "
    "In conclusion, deployment remains on track for Friday."
)


def test_level_progression_structure_and_noise_density() -> None:
    r1 = scramble_document(MULTI_TOPIC_DOC, level=1, seed=77)
    r2 = scramble_document(MULTI_TOPIC_DOC, level=2, seed=77)
    r3 = scramble_document(MULTI_TOPIC_DOC, level=3, seed=77)

    c1 = [n for n in r1.restore_map.nodes if n.node_type == "content"]
    c2 = [n for n in r2.restore_map.nodes if n.node_type == "content"]
    c3 = [n for n in r3.restore_map.nodes if n.node_type == "content"]

    n1 = [n for n in r1.restore_map.nodes if n.node_type == "noise"]
    n2 = [n for n in r2.restore_map.nodes if n.node_type == "noise"]
    n3 = [n for n in r3.restore_map.nodes if n.node_type == "noise"]

    assert len(c1) <= len(c2) <= len(c3)
    assert len(c3) > len(c1)
    assert len(n1) >= 1
    assert len(n3) >= len(n1)
    assert r1.scrambled_text != r2.scrambled_text
    assert r2.scrambled_text != r3.scrambled_text

    # Ensure non-linear reordering actually broke sequential original order
    orders_l2 = [n.order for n in c2 if n.display_text and n.order is not None]
    assert orders_l2 != sorted(orders_l2)

    # Ensure facts are still visibly present in scrambled output
    for fact in ("9억 2,000만 원", "14.5%", "3.2시간", "92%", "96%"):
        assert fact in r2.scrambled_text
        assert fact in r3.scrambled_text


def test_connective_weakening_display_vs_exact_restore() -> None:
    res = scramble_document(MULTI_CLAUSE_EN, level=2, seed=42)
    # Leading logical connectives like "Therefore, " and "In conclusion, " are stripped on display
    assert "Therefore," not in res.scrambled_text
    assert "In conclusion," not in res.scrambled_text
    # Yet decoding restores every connective 100% identically
    assert decode_document(res.scrambled_text, res.restore_map) == MULTI_CLAUSE_EN


def test_seed_reproducibility_and_auto_seed() -> None:
    a = scramble_document(MULTI_TOPIC_DOC, level=2, seed=20261125)
    b = scramble_document(MULTI_TOPIC_DOC, level=2, seed=20261125)
    c = scramble_document(MULTI_TOPIC_DOC, level=2, seed=999999)

    assert a.scrambled_text == b.scrambled_text
    assert [n.id for n in a.restore_map.nodes] == [n.id for n in b.restore_map.nodes]
    assert [n.display_text for n in a.restore_map.nodes] == [
        n.display_text for n in b.restore_map.nodes
    ]
    assert a.restore_map.seed == 20261125
    assert a.scrambled_text != c.scrambled_text

    auto = scramble_document(MULTI_TOPIC_DOC, level=2, seed=None)
    assert isinstance(auto.restore_map.seed, int)
    assert auto.restore_map.seed >= 0
    assert decode_document(auto.scrambled_text, auto.restore_map) == MULTI_TOPIC_DOC


def test_reordering_explores_many_seeded_permutations() -> None:
    document = "\n\n".join(
        f"Section {section}. "
        + " ".join(
            f"Record {section}-{item} changed after review, while the team noted "
            f"{section * item + 17} separate observations."
            for item in range(4)
        )
        for section in range(4)
    )

    orders = {
        tuple(
            node.id
            for node in scramble_document(document, level=2, seed=seed).restore_map.nodes
            if node.node_type == "content" and node.display_text
        )
        for seed in range(32)
    }
    repeated = scramble_document(document, level=2, seed=7)
    repeated_again = scramble_document(document, level=2, seed=7)

    assert len(orders) >= 20
    assert repeated.scrambled_text == repeated_again.scrambled_text
    assert decode_document(repeated.scrambled_text, repeated.restore_map) == document


def test_rare_lexical_echo_rewards_distant_context_bridge() -> None:
    chunks = [
        chunk
        for chunk in split_document(
            "The cobalt lamp flickered.\n\n"
            "The meeting ended.\n\n"
            "A cobalt stain spread.",
            level=1,
        )
        if chunk.kind != "boundary"
    ]
    tokens, weights = _build_association_index(chunks)
    source = next(chunk for chunk in chunks if "lamp" in chunk.text)
    echo = next(chunk for chunk in chunks if "stain" in chunk.text)

    without_echo = _transition_quality(
        source, echo, 0, 2, tokens, {token: 0.0 for token in weights}, 2
    )
    with_echo = _transition_quality(source, echo, 0, 2, tokens, weights, 2)

    assert "cobalt" in tokens[source.id] & tokens[echo.id]
    assert with_echo > without_echo


def test_identical_source_and_noise_text_restore_without_ambiguity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repeated_fragment = _EN_NOISE_FRAGMENTS[0]
    monkeypatch.setattr(
        scrambler_module,
        "_EN_NOISE_FRAGMENTS",
        (repeated_fragment,),
    )
    document = "Opening note. " + (repeated_fragment + " ") * 8 + "Closing note."

    result = scramble_document(document, level=1, seed=19)
    matching_content = [
        node
        for node in result.restore_map.nodes
        if node.node_type == "content" and node.text.strip() == repeated_fragment
    ]
    matching_noise = [
        node
        for node in result.restore_map.nodes
        if node.node_type == "noise" and node.text == repeated_fragment
    ]

    assert matching_content
    assert matching_noise
    assert result.scrambled_text.count(repeated_fragment) == len(matching_content) + len(
        matching_noise
    )
    assert len({node.id for node in result.restore_map.nodes}) == len(result.restore_map.nodes)
    assert decode_document(result.scrambled_text, result.restore_map) == document


def test_scrambled_text_has_no_inline_map_markers() -> None:
    res = scramble_document(MULTI_TOPIC_DOC, level=3, seed=5)
    assert "node_type" not in res.scrambled_text
    assert "original_sha256" not in res.scrambled_text
    assert "c0000" not in res.scrambled_text
    noise_nodes = [n for n in res.restore_map.nodes if n.node_type == "noise"]
    assert noise_nodes
    assert all(not n.text.startswith(("[", "(")) for n in noise_nodes)


def test_invalid_options_raise() -> None:
    with pytest.raises(InvalidOptionsError):
        scramble_document("Hello.", level=4)  # type: ignore[arg-type]
    with pytest.raises(InvalidOptionsError):
        scramble_document("Hello.", level=True)  # type: ignore[arg-type]
    with pytest.raises(InvalidOptionsError):
        scramble_document("Hello.", level=1, seed="abc")  # type: ignore[arg-type]
    with pytest.raises(InvalidOptionsError):
        scramble_document("Hello.", level=1, seed=False)


def test_large_document_bucketed_scrambler_quality_and_determinism() -> None:
    large_doc = (MULTI_TOPIC_DOC + "\n\n") * 25
    r1 = scramble_document(large_doc, level=3, seed=777)
    r2 = scramble_document(large_doc, level=3, seed=777)

    assert r1.scrambled_text == r2.scrambled_text
    assert decode_document(r1.scrambled_text, r1.restore_map) == large_doc

    content_nodes = [
        n for n in r1.restore_map.nodes if n.node_type == "content" and n.display_text
    ]
    assert len(content_nodes) > 64

    adjacent_pairs = sum(
        1
        for a, b in zip(content_nodes, content_nodes[1:])
        if a.order is not None and b.order is not None and b.order == a.order + 1
    )
    same_para_pairs = sum(
        1
        for a, b in zip(content_nodes, content_nodes[1:])
        if a.paragraph_index == b.paragraph_index
    )
    # Almost all consecutive chunks should jump topics and avoid sequential order
    assert adjacent_pairs / len(content_nodes) < 0.05
    assert same_para_pairs / len(content_nodes) < 0.05
