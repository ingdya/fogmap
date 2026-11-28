"""Semantic and structural document chunking with a strict lossless invariant.

Every document is partitioned into contiguous, non-overlapping :class:`Chunk`
objects such that ``"".join(c.text for c in chunks) == original_text``.
Pure whitespace/newline lines become ``"boundary"`` chunks so they can be
excluded from scrambled display while still being restored byte-for-byte.
"""

from __future__ import annotations

import re

from .models import Chunk, ChunkKind, CodecError, ScrambleLevel

# Tokens that must never be split internally, even at maximum scramble level.
_PROTECTED_SPAN_RE = re.compile(
    r"""
    https?://[^\s<>()\[\]]+                                                 # HTTP/HTTPS URL
    | [A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}                        # Email address
    | \d{4}[-./]\d{1,2}[-./]\d{1,2}\.?                                      # ISO/numeric date
    | \d{4}년\s*\d{1,2}월\s*\d{1,2}일                                        # Korean full date
    | [$₩€£¥]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?                                # Comma-grouped number/currency
    | [$₩€£¥]?\d+(?:\.\d+)+%?                                               # Decimal or dotted number
    | \bv?\d+\.\d+(?:\.\d+)*\b                                              # Version string (v2.4.1)
    | \b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|vs|etc|Fig|No|Vol|Inc|Ltd|Corp|St)\.(?=\s|$)  # Common abbreviations
    | \b(?:e\.g|i\.e|U\.S|U\.K)\.(?=\s|$)                                   # Multi-dot abbreviations
    | "[^"\r\n]*"                                                            # Double-quoted span
    | 「[^」\r\n]*」                                                          # Corner-bracket quote
    | 『[^』\r\n]*』                                                          # Double corner-bracket quote
    | \([^()\r\n]*\)                                                        # Parenthesized span
    | \[[^\[\]\r\n]*\]                                                      # Square-bracketed span
    """,
    re.VERBOSE,
)

# Heuristics to flag chunks that carry numbers, acronyms, or key logical claims.
_FACT_INDICATORS_RE = re.compile(
    r"""
    \d                                                                      # Any digit
    | [%$₩€£¥]                                                              # Currency or percent sign
    | \b[A-Z]{2,}\b                                                         # Uppercase acronym (API, CTO)
    | (?:결론|따라서|그러므로|요약|최종|반드시|조건|경우|원인|결과|기준|단,)          # Korean key-claim markers
    | \b(?:therefore|thus|hence|conclusion|consequently|must|shall|required|unless|provided|total|result)\b
    """,
    re.VERBOSE | re.IGNORECASE,
)

_LIST_PREFIX_RE = re.compile(r"^(?:[-*•]\s+|\d+[.)]\s+|[가-힣][.)]\s+|#+\s+)")
_LINE_END_RE = re.compile(r"[ \t]*(?:\r\n|\n|\r)+$")
_LINE_RE = re.compile(r"[^\r\n]*(?:[ \t]*(?:\r\n|\n|\r)+)?")

# Clause delimiters: semicolon, em-dash, double-dash, colon, or comma (+ optional conjunction).
_CLAUSE_BREAK_RE = re.compile(
    r"(?:;\s+|—\s*|--\s+|:\s+(?=\S)|,\s+(?:그리고\s+|하지만\s+|그러나\s+|따라서\s+|반면\s+|and\s+|but\s+|while\s+|although\s+|because\s+|so\s+|however\s+)?)"
)

# Standalone connective intros must stay attached to the following clause so they
# don't become tiny isolated chunks or appear detached in scrambled output.
_INTRO_CONNECTIVE_RE = re.compile(
    r"^(?:"
    r"따라서|그러므로|그래서|결론적으로|결과적으로|요약하자면|요약하면|왜냐하면|하지만|그러나|반면에|반면|게다가|또한|더불어|우선|먼저|다음으로|마지막으로|즉|한편|단|"
    r"Therefore|Thus|Hence|Consequently|Accordingly|However|Nevertheless|Nonetheless|On the other hand|"
    r"Moreover|Furthermore|Additionally|In addition|First|Firstly|Second|Secondly|Finally|In conclusion|"
    r"As a result|Because of this|For this reason|Meanwhile"
    r")[,:\s]*$",
    re.IGNORECASE,
)

_MIN_PHRASE_SPLIT_LEN = 26
_PHRASE_SPLIT_MAX_DEPTH = 2


def _find_protected_ranges(segment: str) -> list[tuple[int, int]]:
    """Return sorted, merged [start, end) ranges that must never be split internally."""
    raw = [(m.start(), m.end()) for m in _PROTECTED_SPAN_RE.finditer(segment)]
    # Also protect leading list/heading prefix like "1. " or "가. " or "## "
    list_match = _LIST_PREFIX_RE.match(segment)
    if list_match:
        raw.append((list_match.start(), list_match.end()))
    if not raw:
        return []

    raw.sort()
    merged: list[tuple[int, int]] = [raw[0]]
    for start, end in raw[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _inside_ranges(pos: int, ranges: list[tuple[int, int]]) -> bool:
    """Return True if character index `pos` falls inside any sorted [start, end) range."""
    for start, end in ranges:
        if start <= pos < end:
            return True
        if start > pos:
            break
    return False


def _contains_fact(text: str) -> bool:
    """Return True if `text` contains numbers, symbols, acronyms, or key-claim markers."""
    return bool(_FACT_INDICATORS_RE.search(text))


def _split_sentences_in_core(core: str) -> list[tuple[int, int]]:
    """Split a line's non-newline core into relative [start, end) sentence spans."""
    if not core:
        return []
    protected = _find_protected_ranges(core)
    spans: list[tuple[int, int]] = []
    n = len(core)
    chunk_start = 0
    i = 0

    while i < n:
        if core[i] in ".!?。！？…" and not _inside_ranges(i, protected):
            # Advance `j` past consecutive terminal punctuation (e.g. "..." or "?!").
            j = i + 1
            while j < n and core[j] in ".!?。！？…":
                j += 1
            # Advance `k` past horizontal whitespace separating this sentence from the next.
            k = j
            while k < n and core[k] in " \t":
                k += 1
            if j < k < n:
                spans.append((chunk_start, k))
                chunk_start = k
                i = k
                continue
            i = j
            continue
        i += 1

    if chunk_start < n:
        spans.append((chunk_start, n))
    return spans


def _split_clauses_in_span(
    segment: str,
    min_piece_len: int = 10,
) -> list[tuple[int, int, ChunkKind]]:
    """Split a sentence into clause spans while keeping protected tokens intact."""
    trail_match = _LINE_END_RE.search(segment)
    core_end = trail_match.start() if trail_match else len(segment)
    core = segment[:core_end]
    if len(core) < min_piece_len * 2:
        return [(0, len(segment), "sentence")]

    protected = _find_protected_ranges(core)
    cut_points: list[int] = []
    for m in _CLAUSE_BREAK_RE.finditer(core):
        cut = m.end()
        # Keep the delimiter attached to the left piece; skip cuts inside protected spans.
        if _inside_ranges(m.start(), protected) or _inside_ranges(cut - 1, protected):
            continue
        prev_cut = cut_points[-1] if cut_points else 0
        left_piece = core[prev_cut:cut]
        if _INTRO_CONNECTIVE_RE.match(left_piece.strip()):
            continue
        if len(left_piece.strip().split()) < 2 and len(left_piece.strip()) < 16:
            continue
        if cut >= min_piece_len and (core_end - cut) >= min_piece_len:
            if not cut_points or (cut - cut_points[-1]) >= min_piece_len:
                cut_points.append(cut)

    if not cut_points:
        return [(0, len(segment), "sentence")]

    result: list[tuple[int, int, ChunkKind]] = []
    prev = 0
    for cut in cut_points:
        result.append((prev, cut, "clause"))
        prev = cut
    result.append((prev, len(segment), "clause"))
    return result


def _split_phrases_in_span(
    segment: str,
    base_kind: ChunkKind,
    min_piece_len: int = 10,
    depth: int = 0,
    max_depth: int = _PHRASE_SPLIT_MAX_DEPTH,
) -> list[tuple[int, int, ChunkKind]]:
    """Recursively split long clauses near their midpoint into sub-phrases (level 3).

    Using ``max_depth=2`` yields up to 4 phrase fragments per long clause, creating
    dense fragmentation without shredding short words or protected tokens.
    """
    trail_match = _LINE_END_RE.search(segment)
    core_end = trail_match.start() if trail_match else len(segment)
    core = segment[:core_end]
    if len(core) < _MIN_PHRASE_SPLIT_LEN or depth >= max_depth:
        return [(0, len(segment), base_kind)]

    protected = _find_protected_ranges(core)
    mid = core_end // 2
    best_cut: int | None = None
    best_dist = core_end

    for m in re.finditer(r"[ \t]+", core):
        cut = m.end()
        if cut < min_piece_len or (core_end - cut) < min_piece_len:
            continue
        if _inside_ranges(m.start(), protected) or _inside_ranges(cut, protected):
            continue
        if _INTRO_CONNECTIVE_RE.match(core[:cut].strip()):
            continue
        dist = abs(cut - mid)
        if dist < best_dist:
            best_dist = dist
            best_cut = cut

    if best_cut is None:
        return [(0, len(segment), base_kind)]

    left_sub = _split_phrases_in_span(
        segment[:best_cut],
        "phrase",
        min_piece_len=min_piece_len,
        depth=depth + 1,
        max_depth=max_depth,
    )
    right_sub = _split_phrases_in_span(
        segment[best_cut:],
        "phrase",
        min_piece_len=min_piece_len,
        depth=depth + 1,
        max_depth=max_depth,
    )
    combined: list[tuple[int, int, ChunkKind]] = list(left_sub)
    for r_start, r_end, r_kind in right_sub:
        combined.append((best_cut + r_start, best_cut + r_end, r_kind))
    return combined


def split_document(text: str, level: ScrambleLevel = 1) -> list[Chunk]:
    """Split a document into structural/semantic chunks with a 100% lossless invariant.

    Args:
        text: Source document text.
        level: Target scrambling granularity (1=sentence, 2=clause, 3=phrase).

    Returns:
        Ordered list of Chunk objects whose concatenated ``.text`` equals ``text``.
    """
    if not text:
        return []

    raw_units: list[tuple[int, int, int, int, ChunkKind]] = []
    n = len(text)
    first_non_ws = 0
    while first_non_ws < n and text[first_non_ws] in " \t\r\n":
        first_non_ws += 1

    # Whitespace-only input collapses to a single boundary chunk.
    if first_non_ws == n:
        return [
            Chunk(
                id="c0000",
                text=text,
                order=0,
                start=0,
                end=n,
                paragraph_index=0,
                sentence_index=0,
                kind="boundary",
                has_fact=False,
            )
        ]

    if first_non_ws > 0:
        raw_units.append((0, first_non_ws, 0, 0, "boundary"))

    pos = first_non_ws
    paragraph_index = 0
    sentence_index = 0

    while pos < n:
        m = _LINE_RE.match(text, pos)
        if m is None:
            break
        line_start, line_end = m.span()
        if line_start == line_end:
            break

        line_str = text[line_start:line_end]
        end_ws_match = _LINE_END_RE.search(line_str)
        core_len = end_ws_match.start() if end_ws_match else len(line_str)
        trailing_newlines = line_str[core_len:]
        core = line_str[:core_len]

        if not core.strip():
            # Pure whitespace/newline line -> boundary chunk; advances paragraph.
            raw_units.append((line_start, line_end, paragraph_index, sentence_index, "boundary"))
            paragraph_index += 1
            pos = line_end
            continue

        sent_spans = _split_sentences_in_core(core)
        for idx, (s_rel_start, s_rel_end) in enumerate(sent_spans):
            abs_start = line_start + s_rel_start
            abs_end = line_end if idx == len(sent_spans) - 1 else line_start + s_rel_end
            segment = text[abs_start:abs_end]

            if level == 1:
                raw_units.append((abs_start, abs_end, paragraph_index, sentence_index, "sentence"))
            elif level == 2:
                for c_s, c_e, c_kind in _split_clauses_in_span(segment):
                    raw_units.append(
                        (abs_start + c_s, abs_start + c_e, paragraph_index, sentence_index, c_kind)
                    )
            else:
                for c_s, c_e, c_kind in _split_clauses_in_span(segment):
                    sub_seg = segment[c_s:c_e]
                    for p_s, p_e, p_kind in _split_phrases_in_span(sub_seg, c_kind):
                        raw_units.append(
                            (
                                abs_start + c_s + p_s,
                                abs_start + c_s + p_e,
                                paragraph_index,
                                sentence_index,
                                p_kind,
                            )
                        )
            sentence_index += 1

        # Blank line (2+ line breaks) or a list/heading prefix marks a topic boundary.
        normalized_nl = trailing_newlines.replace("\r\n", "\n")
        newline_count = normalized_nl.count("\n") + normalized_nl.count("\r")
        if newline_count >= 2 or _LIST_PREFIX_RE.match(core.lstrip()):
            paragraph_index += 1

        pos = line_end

    chunks = [
        Chunk(
            id=f"c{order:04d}",
            text=text[start:end],
            order=order,
            start=start,
            end=end,
            paragraph_index=para_idx,
            sentence_index=sent_idx,
            kind=kind,
            has_fact=False if kind == "boundary" else _contains_fact(text[start:end]),
        )
        for order, (start, end, para_idx, sent_idx, kind) in enumerate(raw_units)
    ]

    if chunks[0].start != 0 or chunks[-1].end != len(text) or "".join(c.text for c in chunks) != text:
        raise CodecError("Internal error: split_document violated lossless invariant.")
    return chunks
