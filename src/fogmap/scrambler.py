"""Reversible scrambler for fragmented, associative prose.

The transformation aims for abrupt context shifts, associative echoes, and
unstable causal flow. It is a creative writing effect, not a model of any
person or mental health condition. Original content remains recoverable from
the ``RestoreMap``.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import math
import random
import re
import secrets
from datetime import datetime, timezone
from typing import Literal

from .models import (
    ALGORITHM_ID,
    MAP_VERSION,
    Chunk,
    EncodeResult,
    InvalidOptionsError,
    MapNode,
    RestoreMap,
    ScrambleLevel,
)
from .splitter import split_document

# ── Connective weakening patterns (display-only) ──────────────────────────────

_KO_CONNECTIVE_PREFIX_RE = re.compile(
    r"^(?:"
    r"따라서|그러므로|그래서|결론적으로|결과적으로|요약하자면|요약하면|"
    r"왜냐하면|하지만|그러나|반면에|반면|게다가|또한|더불어|"
    r"우선|먼저|다음으로|마지막으로|즉,?|한편|그럼에도 불구하고|그 결과|"
    r"이로 인해|이를 통해|이와 함께|결국"
    r")[\s,]+"
)

_EN_CONNECTIVE_PREFIX_RE = re.compile(
    r"^(?:"
    r"Therefore|Thus|Hence|Consequently|Accordingly|"
    r"However|Nevertheless|Nonetheless|On the other hand|"
    r"Moreover|Furthermore|Additionally|In addition|"
    r"First|Firstly|Second|Secondly|Finally|In conclusion|"
    r"As a result|Because of this|For this reason|Meanwhile|"
    r"Which led to|This caused|Due to this"
    r")[,:\s]+"
)

# ── Neutral sensory noise pools (no lead-in meta-markers) ─────────────────────

_KO_NOISE_FRAGMENTS: tuple[str, ...] = (
    "창밖 바람 소리가 잠깐 멈췄다가 다시 시작됐다.",
    "발자국 수가 홀수였는지 짝수였는지 세다가 놓쳤다.",
    "탁자 위 컵의 물결이 아직도 가라앉지 않은 채 남아 있다.",
    "엘리베이터 버튼 불빛이 유난히 흐리고 느리게 꺼졌다.",
    "복도 끝 형광등이 한 번 깜빡이더니 다시 켜졌다.",
    "메모지 모서리가 이미 세 번쯤 접혔다 펴진 것 같다.",
    "주전자 물이 끓기 시작하는 소리가 벽 너머로 들렸다.",
    "젖은 아스팔트 냄새가 열린 창문 틈으로 계속 넘어온다.",
    "손목시계 초침이 평소보다 한 박자씩 느리게 움직이는 것 같다.",
    "회색 커튼 틈으로 먼지가 한 방향으로만 떠다닌다.",
    "커피가 식어 미지근해진 걸 아까부터 알고 있었다.",
    "셔터 내려가는 소리가 두 번, 분명 두 번이었다.",
    "우산 손잡이에 물방울 하나가 아직 매달려 있었다.",
    "닫힌 줄 알았던 문이 손가락 한 마디만큼 열려 있었다.",
    "달력 귀퉁이가 조금 찢어진 채로 계속 그 자리에 있다.",
    "동전 굴러가는 소리가 복도 쪽에서 들렸다가 끊겼다.",
    "유리창에 맺힌 김이 위에서부터 천천히 지워지고 있다.",
    "라벨이 반쯤 떨어진 병이 선반 맨 뒤에 서 있었다.",
    "형광등 안정기가 낮은 주파수로 계속 울리고 있다.",
    "창문 쪽을 향한 빈 의자 하나만 위치가 조금 달라져 있다.",
    "계단 두 번째 칸이 오늘따라 유독 크게 삐걱거렸다.",
    "냉장고 압축기 소리가 멈추고 나니 방이 더 조용해졌다.",
    "서랍이 끝까지 닫히지 않고 손가락 너비만큼 튀어나와 있었다.",
    "창틀에 모인 먼지가 환기 바람에 한쪽으로 쏠렸다.",
    "전화기 화면이 꺼졌다가 아무 알림 없이 다시 켜졌다.",
    "천장 모서리 도배지 귀퉁이가 습기에 조금 들려 있었다.",
    "빈 머그잔 안쪽에 물이 한 방울 남아 있었다.",
    "파일 더미 맨 위 종이 한 장이 조금씩 미끄러지고 있었다.",
    "형광등 불빛이 흰 벽에 반사되어 테이블 위에 길게 뻗었다.",
    "의자 등받이에 걸어 둔 재킷 소매가 바람에 한 번 흔들렸다.",
    "창밖 가로등이 세 번 깜빡인 뒤 평소 밝기로 돌아왔다.",
    "냉각팬 소리가 갑자기 높아졌다가 한 박자 뒤에 잦아들었다.",
    "화이트보드 마커 뚜껑이 테이블 모서리에서 굴러 바닥에 떨어졌다.",
    "빨래 건조대 그림자가 오후 햇빛에 천천히 방향을 바꾸었다.",
    "문손잡이가 돌아가는 소리가 났지만 아무도 들어오지 않았다.",
    "빗소리가 한동안 세졌다가 갑자기 멈추었다.",
    "냉방기 바람이 커튼을 한쪽으로 밀어 올렸다가 놓았다.",
    "책상 서랍 안에서 클립 하나가 굴러다니는 소리가 났다.",
    "창유리가 버스 진동에 맞춰 한 번씩 가늘게 떨렸다.",
    "켜진 채 방치된 화면 보호기가 조용히 색을 바꾸고 있었다.",
)

# Inline pivots are incomplete mid-thought phrases that always continue inline
# into the next fragment rather than ending with a line break.
_KO_INLINE_PIVOTS: tuple[str, ...] = (
    "아니 잠깐, 방금 앞뒤가 바뀐 것 같은데",
    "그 이야기가 아니라",
    "어느 쪽이 먼저였는지 헷갈리지만",
    "아까부터 시계 바늘이",
    "지금 떠올릴 필요는 없는데",
    "거기서부터 다시 세어 보면",
    "정확히는 그 전날 밤인데",
    "아니면 그게 아니라",
)

_EN_NOISE_FRAGMENTS: tuple[str, ...] = (
    "The radiator hum stopped for half a second, then resumed.",
    "The cup on the desk left two overlapping rings on the surface.",
    "The hallway light blinked twice before settling back to steady.",
    "A folded receipt sat near the keyboard with no timestamp on it.",
    "The shadow on the wall shifted by at least an inch since morning.",
    "A distant siren faded behind the traffic noise.",
    "A faint draft moved across the floor and stayed near the door.",
    "The coffee had been lukewarm for a while and nobody touched it.",
    "The wall clock ticked slightly off-beat, gaining a half-second.",
    "Rain kept tapping against the aluminum window sill.",
    "Paper rustled somewhere in the next room; nobody else was in.",
    "The metal stair rail felt colder than it should have.",
    "The window latch was left half-open, the gap about two fingers wide.",
    "A sticker on the folder corner had come loose at one edge.",
    "Two floors down, an elevator bell chimed without stopping.",
    "Dust motes crossed a narrow beam of light and vanished.",
    "The chair caster squeaked on the tile even though nobody moved.",
    "A blank sticky note hung half-detached from the monitor frame.",
    "A kettle clicked off behind the closed door and the sound stopped.",
    "The second step from the bottom creaks harder than the third.",
    "The window condensation left a slow vertical streak on the pane.",
    "A pen rolled off the desk and stopped at the baseboard.",
    "The screen saver shifted colors silently while the room stayed dark.",
    "The ceiling fan slowed by one rotation per second without anyone adjusting it.",
    "A drawer that should have been closed had drifted open two centimeters.",
    "The overhead light buzzed at a low frequency for about ten seconds.",
    "A binder clip fell from the shelf and skittered across the floor.",
    "The refrigerator compressor kicked off and the room went quieter.",
    "Blinds swayed inward once and then returned to vertical.",
    "A phone screen lit up with no notification and went dark again.",
    "The printer made a single mechanical click but produced nothing.",
    "A thread on the seat cushion had been slowly unraveling for days.",
    "The tap dripped once every few minutes; someone had almost fixed it.",
    "The window glass vibrated faintly as the bus passed outside.",
    "A jacket left on the chair back swayed once in the air conditioning.",
    "The wall thermometer read two degrees lower than the thermostat.",
    "One ceiling tile was slightly lower than the rest.",
    "The marker cap rolled to the edge of the whiteboard tray and stopped.",
    "A film of dust on the monitor caught the light from a sharp angle.",
    "The exit sign at the far end of the corridor flickered and held.",
)

_EN_INLINE_PIVOTS: tuple[str, ...] = (
    "that wasn't the right floor—",
    "leaving that part aside,",
    "the order got swapped somewhere—",
    "or maybe it started earlier,",
    "that's a different room—",
    "counting back from the corner,",
    "or the day before, actually—",
    "which doesn't quite follow, but",
)

# ── Scrambling parameters & heuristics ────────────────────────────────────────

# Small documents score every remaining chunk; large documents sample from topic
# buckets. Both paths use bounded local search after construction.
_EXHAUSTIVE_REORDER_THRESHOLD = 64
_CANDIDATE_SAMPLE_SIZE = 24
_ASSOCIATION_TOKEN_RE = re.compile(r"[a-z]{3,}|[\uac00-\ud7a3]{2,}", re.IGNORECASE)
_ASSOCIATION_STOPWORDS = frozenset(
    {
        "about", "after", "again", "also", "been", "being", "between", "could",
        "from", "have", "into", "just", "more", "most", "over", "same", "some",
        "such", "than", "that", "their", "them", "then", "there", "these", "they",
        "this", "those", "through", "under", "very", "were", "what", "when", "where",
        "which", "while", "with", "would",
    }
)

# Probability of inserting a noise fragment after each semantic content chunk.
_NOISE_INSERTION_PROB: dict[ScrambleLevel, float] = {1: 0.25, 2: 0.48, 3: 0.78}
_LEVEL3_LEADING_NOISE_PROB = 0.65

# Matches clauses ending with a comma or hanging Korean/English conjunction.
_DANGLING_CLAUSE_RE = re.compile(
    r"(?:[,，]\s*$"
    r"|(?:이지만|하지만|하며|이며|이고|이나|거나|인데|인지라)\s*$"
    r"|\b(?:and|but|while|although|that)\s*$)"
)


def _validate_level(level: int) -> ScrambleLevel:
    """Validate that `level` is 1, 2, or 3 (rejecting booleans)."""
    if isinstance(level, bool) or level not in (1, 2, 3):
        raise InvalidOptionsError(f"Scramble level must be 1, 2, or 3; got {level!r}.")
    return level  # type: ignore[return-value]


def _resolve_seed(seed: int | None) -> int:
    """Return `seed` if valid, or generate a 63-bit cryptographic random seed."""
    if seed is None:
        return secrets.randbits(63)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise InvalidOptionsError(f"Seed must be an integer or None; got {seed!r}.")
    return seed


def _detect_language_mode(text: str) -> Literal["ko", "en", "mixed"]:
    """Classify text by Hangul vs ASCII-letter ratio to select matching noise."""
    ko_count = sum(1 for ch in text if "\uac00" <= ch <= "\ud7a3")
    en_count = sum(1 for ch in text if ("a" <= ch <= "z") or ("A" <= ch <= "Z"))
    if ko_count == 0:
        return "en"
    if en_count == 0:
        return "ko"
    ratio = ko_count / (ko_count + en_count)
    if ratio >= 0.45:
        return "ko"
    if ratio <= 0.15:
        return "en"
    return "mixed"


def _build_noise_pool(text: str, level: ScrambleLevel, rng: random.Random) -> list[str]:
    """Assemble and shuffle the noise fragment pool appropriate for language and level."""
    mode = _detect_language_mode(text)
    if mode == "ko":
        pool = list(_KO_NOISE_FRAGMENTS)
        if level >= 2:
            pool.extend(_KO_INLINE_PIVOTS)
    elif mode == "en":
        pool = list(_EN_NOISE_FRAGMENTS)
        if level >= 2:
            pool.extend(_EN_INLINE_PIVOTS)
    else:
        pool = list(_KO_NOISE_FRAGMENTS) + list(_EN_NOISE_FRAGMENTS)
        if level >= 2:
            pool.extend(_KO_INLINE_PIVOTS)
            pool.extend(_EN_INLINE_PIVOTS)
    rng.shuffle(pool)
    return pool


def _weaken_connectives(core_text: str, level: ScrambleLevel) -> str:
    """Strip leading logical connectives for display only; RestoreMap.text is unchanged."""
    stripped = core_text.strip()
    if not stripped:
        return stripped

    candidate = stripped
    for pattern in (_KO_CONNECTIVE_PREFIX_RE, _EN_CONNECTIVE_PREFIX_RE):
        match = pattern.match(candidate)
        if match:
            remainder = candidate[match.end() :].lstrip()
            if len(remainder) >= 4:
                candidate = remainder
            break

    if level == 3 and candidate == stripped:
        # At level 3, also trim short conversational conjunctions if enough text remains.
        for prefix in ("그래서 ", "그런데 ", "그리고 ", "So ", "But ", "And ", "Because "):
            if candidate.startswith(prefix) and len(candidate) - len(prefix) >= 6:
                candidate = candidate[len(prefix) :]
                break

    return candidate


def _assign_topics(chunks: list[Chunk], level: ScrambleLevel) -> dict[str, int]:
    """Assign topic buckets so even single-paragraph texts get non-linear topic jumps.

    Multi-paragraph documents use ``paragraph_index`` directly; single-paragraph
    documents are partitioned into synthetic positional strata.
    """
    distinct_paras = {c.paragraph_index for c in chunks}
    if len(distinct_paras) >= 2:
        return {c.id: c.paragraph_index for c in chunks}

    total = len(chunks)
    strata = 2 if total < 6 else (3 if level == 1 else 4)
    return {chunk.id: (idx * strata) // max(1, total) for idx, chunk in enumerate(chunks)}


def _score_candidate(
    cand: Chunk,
    cand_topic: int,
    prev: Chunk,
    prev_topic: int,
    level: ScrambleLevel,
    rng: random.Random,
) -> float:
    """Score how strongly `cand` disrupts flow when placed right after `prev`."""
    score = 0.0
    if cand_topic != prev_topic:
        score += 4.0 + (0.75 * level)       # Prefer jumping to a different topic/paragraph
    order_dist = abs(cand.order - prev.order)
    if order_dist >= 2:
        score += 2.5                        # Prefer non-adjacent chunks
    if cand.order == prev.order + 1:
        score -= 5.5                        # Strongly penalize natural forward order
    elif cand.order == prev.order - 1:
        score -= 1.0
    if level >= 2 and cand.sentence_index == prev.sentence_index:
        score -= 3.0                        # Avoid keeping clauses from the same sentence together
    if cand.order < prev.order:
        score += 1.2 * level                # Bias toward causal/temporal reversal
    if cand.has_fact and prev.has_fact and cand_topic != prev_topic:
        score += 1.0                        # Juxtapose facts from unrelated contexts
    score += rng.uniform(0.0, 2.2)
    return score


def _reorder_non_linear_exhaustive(
    chunks: list[Chunk],
    topics: dict[str, int],
    level: ScrambleLevel,
    rng: random.Random,
) -> list[Chunk]:
    """Exact O(N^2 log N) reordering for small documents (<= 64 chunks)."""
    remaining = list(chunks)
    ordered: list[Chunk] = []

    if len(remaining) >= 3:
        first = rng.choice(remaining[len(remaining) // 2 :])
        remaining.remove(first)
    elif len(remaining) == 2:
        first = remaining.pop(1)
    else:
        first = remaining.pop(0)
    ordered.append(first)

    top_k = 3 if level == 1 else 2
    while remaining:
        prev = ordered[-1]
        prev_topic = topics[prev.id]
        scored = [
            (_score_candidate(cand, topics[cand.id], prev, prev_topic, level, rng), cand)
            for cand in remaining
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        chosen = rng.choice([item[1] for item in scored[: min(top_k, len(scored))]])
        remaining.remove(chosen)
        ordered.append(chosen)

    return ordered


def _reorder_non_linear_bucketed(
    chunks: list[Chunk],
    topics: dict[str, int],
    level: ScrambleLevel,
    rng: random.Random,
) -> list[Chunk]:
    """Linear-time O(N) topic-bucket sampling reordering for large documents (> 64 chunks)."""
    first_idx = rng.randrange(len(chunks) // 2, len(chunks))
    ordered: list[Chunk] = [chunks[first_idx]]

    buckets: dict[int, list[Chunk]] = {}
    for idx, chunk in enumerate(chunks):
        if idx != first_idx:
            buckets.setdefault(topics[chunk.id], []).append(chunk)

    active_topics = list(buckets.keys())
    topic_pos = {t: i for i, t in enumerate(active_topics)}

    def pop_from_bucket(topic: int, idx_in_bucket: int) -> Chunk:
        # O(1) swap-and-pop removal from both the topic's chunk list and active_topics.
        bucket = buckets[topic]
        chosen = bucket[idx_in_bucket]
        last = bucket.pop()
        if idx_in_bucket < len(bucket):
            bucket[idx_in_bucket] = last
        if not bucket:
            del buckets[topic]
            pos = topic_pos.pop(topic)
            last_topic = active_topics.pop()
            if pos < len(active_topics):
                active_topics[pos] = last_topic
                topic_pos[last_topic] = pos
        return chosen

    top_k = 3 if level == 1 else 2
    while active_topics:
        prev = ordered[-1]
        prev_topic = topics[prev.id]
        candidates: list[tuple[int, int, Chunk]] = []
        seen: set[tuple[int, int]] = set()
        has_other_topic = len(active_topics) > 1 or active_topics[0] != prev_topic

        if has_other_topic:
            other_count = len(active_topics) - (1 if prev_topic in topic_pos else 0)
            if other_count <= _CANDIDATE_SAMPLE_SIZE:
                other_topics = [t for t in active_topics if t != prev_topic]
                rng.shuffle(other_topics)
                per_topic = max(1, _CANDIDATE_SAMPLE_SIZE // max(1, len(other_topics)))
                for t in other_topics:
                    bucket = buckets[t]
                    for _ in range(min(per_topic, len(bucket))):
                        b_idx = rng.randrange(len(bucket))
                        if (t, b_idx) not in seen:
                            seen.add((t, b_idx))
                            candidates.append((t, b_idx, bucket[b_idx]))
            else:
                attempts = 0
                max_attempts = _CANDIDATE_SAMPLE_SIZE * 3
                while len(candidates) < _CANDIDATE_SAMPLE_SIZE and attempts < max_attempts:
                    attempts += 1
                    t = active_topics[rng.randrange(len(active_topics))]
                    if t == prev_topic:
                        continue
                    bucket = buckets[t]
                    b_idx = rng.randrange(len(bucket))
                    if (t, b_idx) not in seen:
                        seen.add((t, b_idx))
                        candidates.append((t, b_idx, bucket[b_idx]))
            if not candidates:
                fallback_topic = next(t for t in active_topics if t != prev_topic)
                candidates.append((fallback_topic, 0, buckets[fallback_topic][0]))
        else:
            only_topic = active_topics[0]
            bucket = buckets[only_topic]
            if len(bucket) <= _CANDIDATE_SAMPLE_SIZE:
                candidates = [(only_topic, b_idx, cand) for b_idx, cand in enumerate(bucket)]
            else:
                while len(candidates) < _CANDIDATE_SAMPLE_SIZE:
                    b_idx = rng.randrange(len(bucket))
                    if (only_topic, b_idx) not in seen:
                        seen.add((only_topic, b_idx))
                        candidates.append((only_topic, b_idx, bucket[b_idx]))

        scored = [
            (_score_candidate(cand, t, prev, prev_topic, level, rng), t, b_idx)
            for t, b_idx, cand in candidates
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        _, chosen_topic, chosen_idx = rng.choice(scored[: min(top_k, len(scored))])
        ordered.append(pop_from_bucket(chosen_topic, chosen_idx))

    return ordered


def _reorder_non_linear(
    chunks: list[Chunk],
    level: ScrambleLevel,
    rng: random.Random,
) -> list[Chunk]:
    """Search for a high-disruption ordering using stochastic starts and annealing.

    Greedy construction alone makes every decision from the immediately previous
    chunk, which can produce repetitive local patterns. Multiple independently
    constructed paths followed by bounded simulated annealing explore a much
    larger set of permutations while keeping runtime linear in document size.
    """
    if len(chunks) <= 1:
        return list(chunks)

    topics = _assign_topics(chunks, level)
    association_tokens, association_weights = _build_association_index(chunks)
    size = len(chunks)
    restarts = 4 if size <= 10_000 else 2
    proposals = min(30_000, max(96, size * 3))
    best_order: list[Chunk] | None = None
    best_score = float("-inf")

    for _ in range(restarts):
        if size <= _EXHAUSTIVE_REORDER_THRESHOLD:
            initial = _reorder_non_linear_exhaustive(chunks, topics, level, rng)
        else:
            initial = _reorder_non_linear_bucketed(chunks, topics, level, rng)
        candidate = _anneal_order(
            initial,
            topics,
            association_tokens,
            association_weights,
            level,
            rng,
            proposals,
        )
        score = _order_quality(
            candidate, topics, association_tokens, association_weights, level
        )
        if score > best_score:
            best_order = candidate
            best_score = score

    return best_order if best_order is not None else list(chunks)


def _build_association_index(
    chunks: list[Chunk],
) -> tuple[dict[str, frozenset[str]], dict[str, float]]:
    """Index nontrivial words and weight rare words as weak associative echoes."""
    tokens_by_id: dict[str, frozenset[str]] = {}
    document_frequency: Counter[str] = Counter()
    for chunk in chunks:
        tokens = frozenset(
            token
            for token in _ASSOCIATION_TOKEN_RE.findall(chunk.text.casefold())
            if token not in _ASSOCIATION_STOPWORDS
        )
        tokens_by_id[chunk.id] = tokens
        document_frequency.update(tokens)

    normalizer = math.log1p(len(chunks))
    weights = {
        token: math.log((len(chunks) + 1) / (frequency + 1)) / normalizer
        for token, frequency in document_frequency.items()
    }
    return tokens_by_id, weights


def _transition_quality(
    left: Chunk,
    right: Chunk,
    left_topic: int,
    right_topic: int,
    association_tokens: dict[str, frozenset[str]],
    association_weights: dict[str, float],
    level: ScrambleLevel,
) -> float:
    """Score a pair for context disruption with a small lexical echo bonus."""
    score = 0.0
    if left_topic != right_topic:
        score += 2.0
        echo = sum(
            association_weights[token]
            for token in association_tokens[left.id] & association_tokens[right.id]
        )
        score += min(echo, 1.5) * 0.8
    if left.sentence_index == right.sentence_index:
        score -= 4.0 if level >= 2 else 1.5

    distance = abs(left.order - right.order)
    if distance > 1:
        score += min(distance, 16) / 8
    if right.order == left.order + 1:
        score -= 6.0
    elif right.order == left.order - 1:
        score -= 1.0
    if right.order < left.order:
        score += 0.6 * level
    if left.has_fact and right.has_fact and left_topic != right_topic:
        score += 1.0
    if left.kind != right.kind:
        score += 0.25
    return score


def _order_quality(
    order: list[Chunk],
    topics: dict[str, int],
    association_tokens: dict[str, frozenset[str]],
    association_weights: dict[str, float],
    level: ScrambleLevel,
) -> float:
    """Measure whole-path disruption rather than only each greedy next step."""
    return sum(
        _edge_quality(order, topics, association_tokens, association_weights, i, level)
        for i in range(len(order) - 1)
    )


def _edge_quality(
    order: list[Chunk],
    topics: dict[str, int],
    association_tokens: dict[str, frozenset[str]],
    association_weights: dict[str, float],
    edge: int,
    level: ScrambleLevel,
) -> float:
    """Score one edge in an ordering."""
    left = order[edge]
    right = order[edge + 1]
    return _transition_quality(
        left,
        right,
        topics[left.id],
        topics[right.id],
        association_tokens,
        association_weights,
        level,
    )


def _anneal_order(
    initial: list[Chunk],
    topics: dict[str, int],
    association_tokens: dict[str, frozenset[str]],
    association_weights: dict[str, float],
    level: ScrambleLevel,
    rng: random.Random,
    proposals: int,
) -> list[Chunk]:
    """Improve a candidate path with bounded swap and short-reversal moves."""
    current = list(initial)
    best = list(current)
    current_score = _order_quality(
        current, topics, association_tokens, association_weights, level
    )
    best_score = current_score
    size = len(current)
    if size < 3:
        return best

    start_temperature = 3.0 + level
    end_temperature = 0.15
    max_reversal = min(10, size - 1)

    for step in range(proposals):
        first = rng.randrange(size - 1)
        is_swap = rng.random() < 0.72
        if is_swap:
            second = rng.randrange(first + 1, size)
            affected = {
                edge
                for edge in (first - 1, first, second - 1, second)
                if 0 <= edge < size - 1
            }
            before = sum(
                _edge_quality(
                    current, topics, association_tokens, association_weights, i, level
                )
                for i in affected
            )
            current[first], current[second] = current[second], current[first]
            after = sum(
                _edge_quality(
                    current, topics, association_tokens, association_weights, i, level
                )
                for i in affected
            )
        else:
            span = rng.randint(2, max_reversal)
            second = min(size - 1, first + span)
            affected = set(range(max(0, first - 1), min(size - 1, second + 1)))
            before = sum(
                _edge_quality(
                    current, topics, association_tokens, association_weights, i, level
                )
                for i in affected
            )
            current[first : second + 1] = reversed(current[first : second + 1])
            after = sum(
                _edge_quality(
                    current, topics, association_tokens, association_weights, i, level
                )
                for i in affected
            )

        delta = after - before
        progress = step / max(1, proposals - 1)
        temperature = start_temperature * (end_temperature / start_temperature) ** progress
        accepted = delta >= 0 or rng.random() < math.exp(delta / temperature)
        if accepted:
            current_score += delta
            if current_score > best_score:
                best = list(current)
                best_score = current_score
        else:
            if is_swap:
                current[first], current[second] = current[second], current[first]
            else:
                current[first : second + 1] = reversed(current[first : second + 1])

    return best


def _is_dangling_clause(text: str) -> bool:
    """Return True if `text` ends with a comma or hanging conjunction."""
    stripped = text.rstrip()
    if not stripped:
        return False
    if stripped.endswith((",", "，")):
        return True
    tail = stripped[-16:] if len(stripped) > 16 else stripped
    return bool(_DANGLING_CLAUSE_RE.search(tail))


def _is_inline_pivot(fragment: str) -> bool:
    """Return True if `fragment` is an incomplete mid-thought pivot phrase."""
    return fragment in _KO_INLINE_PIVOTS or fragment in _EN_INLINE_PIVOTS


def _choose_separator(
    level: ScrambleLevel,
    rng: random.Random,
    *,
    is_noise: bool,
    force_inline: bool = False,
) -> str:
    """Select the display separator placed after a scrambled node."""
    if force_inline:
        return " "
    if level == 1:
        return rng.choices(["\n\n", "\n", " "], weights=[0.45, 0.4, 0.15], k=1)[0]
    if level == 2:
        return rng.choices([" ", "\n", "\n\n", " — "], weights=[0.35, 0.35, 0.2, 0.1], k=1)[0]
    # level == 3: alternate between dense run-on collisions and abrupt breaks
    if is_noise:
        return rng.choices([" ", "\n", " — ", "\n\n"], weights=[0.45, 0.25, 0.15, 0.15], k=1)[0]
    return rng.choices([" ", "\n", "\n\n", " — ", "\n  "], weights=[0.4, 0.25, 0.15, 0.1, 0.1], k=1)[0]


def scramble_document(
    text: str,
    *,
    level: ScrambleLevel = 2,
    seed: int | None = None,
) -> EncodeResult:
    """Transform a document into a disorganized, non-linear structure with a lossless RestoreMap.

    Args:
        text: Original source document.
        level: Scrambling intensity (1=context disruption, 2=fragment interleaving, 3=dense breakup).
        seed: Optional deterministic RNG seed. Generated securely if omitted.

    Returns:
        EncodeResult containing the visible scrambled document and full RestoreMap.
    """
    validated_level = _validate_level(level)
    resolved_seed = _resolve_seed(seed)
    rng = random.Random(resolved_seed)

    original_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    original_length = len(text)
    created_at = datetime.now(timezone.utc).isoformat()

    chunks = split_document(text, level=validated_level)
    semantic_chunks = [c for c in chunks if c.kind != "boundary"]
    boundary_chunks = [c for c in chunks if c.kind == "boundary"]

    if not semantic_chunks:
        # Empty or whitespace-only input: preserve exact original slices in RestoreMap.
        map_nodes = tuple(
            MapNode(
                id=b_chunk.id,
                node_type="content",
                text=b_chunk.text,
                display_text="",
                order=b_chunk.order,
                start=b_chunk.start,
                end=b_chunk.end,
                scrambled_order=idx,
                scrambled_start=0,
                scrambled_end=0,
                paragraph_index=b_chunk.paragraph_index,
                has_fact=False,
            )
            for idx, b_chunk in enumerate(boundary_chunks)
        )
        restore_map = RestoreMap(
            version=MAP_VERSION,
            algorithm=ALGORITHM_ID,
            level=validated_level,
            seed=resolved_seed,
            original_sha256=original_sha256,
            original_length=original_length,
            scrambled_sha256=hashlib.sha256(b"").hexdigest(),
            scrambled_length=0,
            created_at=created_at,
            nodes=map_nodes,
        )
        return EncodeResult(scrambled_text="", restore_map=restore_map)

    reordered = _reorder_non_linear(semantic_chunks, validated_level, rng)
    noise_pool = _build_noise_pool(text, validated_level, rng)
    noise_cursor = 0

    def next_noise() -> str:
        nonlocal noise_cursor
        if noise_cursor >= len(noise_pool):
            rng.shuffle(noise_pool)
            noise_cursor = 0
        item = noise_pool[noise_cursor]
        noise_cursor += 1
        return item

    noise_prob = _NOISE_INSERTION_PROB[validated_level]
    raw_sequence: list[tuple[Literal["content", "noise"], Chunk | None, str]] = []

    if validated_level == 3 and len(reordered) >= 2 and rng.random() < _LEVEL3_LEADING_NOISE_PROB:
        raw_sequence.append(("noise", None, next_noise()))

    noise_inserted = 0
    for idx, chunk in enumerate(reordered):
        core_display = _weaken_connectives(chunk.text, validated_level) or chunk.text.strip()
        raw_sequence.append(("content", chunk, core_display))

        if idx < len(reordered) - 1 and rng.random() < noise_prob:
            raw_sequence.append(("noise", None, next_noise()))
            noise_inserted += 1

    # Guarantee at least one distraction fragment on multi-chunk documents.
    if noise_inserted == 0 and len(reordered) >= 2:
        insert_pos = max(1, len(raw_sequence) // 2)
        raw_sequence.insert(insert_pos, ("noise", None, next_noise()))

    nodes: list[MapNode] = []
    scrambled_parts: list[str] = []
    scrambled_pos = 0
    noise_idx = 0
    scrambled_order = 0

    for idx, (node_type, chunk_opt, core_display) in enumerate(raw_sequence):
        is_last = idx == len(raw_sequence) - 1
        sep = ""
        if not is_last:
            # Dangling clauses and inline pivots must always continue on the same line.
            force_inline = (
                node_type == "noise" and _is_inline_pivot(core_display)
            ) or (
                node_type == "content" and _is_dangling_clause(core_display)
            )
            sep = _choose_separator(
                validated_level,
                rng,
                is_noise=(node_type == "noise"),
                force_inline=force_inline,
            )
        elif node_type == "noise" and _is_inline_pivot(core_display):
            core_display = core_display.rstrip("—,") + "..."

        rendered_core = core_display
        if (
            validated_level >= 2
            and node_type == "content"
            and rendered_core.endswith(",")
            and (sep.startswith("\n") or is_last)
        ):
            rendered_core = rendered_core[:-1] + "..."

        display_text = rendered_core + sep
        s_start = scrambled_pos
        s_end = scrambled_pos + len(display_text)
        scrambled_pos = s_end
        scrambled_parts.append(display_text)

        if chunk_opt is not None:
            nodes.append(
                MapNode(
                    id=chunk_opt.id,
                    node_type="content",
                    text=chunk_opt.text,
                    display_text=display_text,
                    order=chunk_opt.order,
                    start=chunk_opt.start,
                    end=chunk_opt.end,
                    scrambled_order=scrambled_order,
                    scrambled_start=s_start,
                    scrambled_end=s_end,
                    paragraph_index=chunk_opt.paragraph_index,
                    has_fact=chunk_opt.has_fact,
                )
            )
        else:
            nodes.append(
                MapNode(
                    id=f"n{noise_idx:04d}",
                    node_type="noise",
                    text=core_display,
                    display_text=display_text,
                    order=None,
                    start=None,
                    end=None,
                    scrambled_order=scrambled_order,
                    scrambled_start=s_start,
                    scrambled_end=s_end,
                    paragraph_index=None,
                    has_fact=False,
                )
            )
            noise_idx += 1
        scrambled_order += 1

    # Record pure-whitespace boundary chunks with empty display_text for 100% lossless restore.
    for b_chunk in boundary_chunks:
        nodes.append(
            MapNode(
                id=b_chunk.id,
                node_type="content",
                text=b_chunk.text,
                display_text="",
                order=b_chunk.order,
                start=b_chunk.start,
                end=b_chunk.end,
                scrambled_order=scrambled_order,
                scrambled_start=scrambled_pos,
                scrambled_end=scrambled_pos,
                paragraph_index=b_chunk.paragraph_index,
                has_fact=False,
            )
        )
        scrambled_order += 1

    scrambled_text = "".join(scrambled_parts)
    scrambled_sha256 = hashlib.sha256(scrambled_text.encode("utf-8")).hexdigest()

    restore_map = RestoreMap(
        version=MAP_VERSION,
        algorithm=ALGORITHM_ID,
        level=validated_level,
        seed=resolved_seed,
        original_sha256=original_sha256,
        original_length=original_length,
        scrambled_sha256=scrambled_sha256,
        scrambled_length=len(scrambled_text),
        created_at=created_at,
        nodes=tuple(nodes),
    )
    return EncodeResult(scrambled_text=scrambled_text, restore_map=restore_map)
