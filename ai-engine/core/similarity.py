"""
Similarity & Diff Engine
Calculates Jaccard & Containment metrics, merges contiguous matching spans,
and outputs character-level highlight segments for split-screen comparison.
"""

import bisect
import hashlib
import time
from typing import Dict, FrozenSet, List, Tuple

import diff_match_patch as dmp_module

from core.evasion import OffsetMap, sanitize_with_offsets
from core.winnowing import Fingerprint, TokenSpan, strip_exclusions, tokenize_with_spans, winnow_tokens

# A fingerprint that occurs more often than this in document B is paired only
# with its best-aligned occurrence. This keeps matching linear on repeated text.
MAX_PAIRS_PER_FINGERPRINT = 5

# The diff is a display aid. It stops searching after this many seconds.
DIFF_TIMEOUT_SECONDS = 1.0

# Below MIN_TOKENS a comparison has no meaning. Below ADEQUATE_TOKENS it is weak.
MIN_TOKENS = 3
ADEQUATE_TOKENS = 50


def get_color_tier(similarity_percentage: float) -> Dict[str, str]:
    """
    Returns the standard 5-level integrity color tier based on similarity percentage.
    """
    if similarity_percentage <= 0.0:
        return {"code": "BLUE", "hex": "#3B82F6", "label": "No Similarity Detected (0%)"}
    elif similarity_percentage < 25.0:
        return {"code": "GREEN", "hex": "#10B981", "label": "Low / Natural Similarity (1-24%)"}
    elif similarity_percentage < 50.0:
        return {"code": "YELLOW", "hex": "#F59E0B", "label": "Moderate Similarity (25-49%)"}
    elif similarity_percentage < 75.0:
        return {"code": "ORANGE", "hex": "#F97316", "label": "Significant Similarity (50-74%)"}
    else:
        return {"code": "RED", "hex": "#EF4444", "label": "High / Critical Similarity (75-100%)"}


def pair_fingerprints(fps_a: List[Fingerprint], fps_b: List[Fingerprint]) -> List[Dict]:
    """
    Pairs each fingerprint of A with its occurrences in B. The number of pairs
    is at most MAX_PAIRS_PER_FINGERPRINT for each fingerprint of A.
    """
    occurrences: Dict[int, List[Fingerprint]] = {}
    for fp in fps_b:
        occurrences.setdefault(fp.hash_val, []).append(fp)
    starts = {h: [fp.start_char for fp in fps] for h, fps in occurrences.items()}

    pairs = []
    shift = 0  # Position in B minus position in A for the last pair
    for fp_a in fps_a:
        candidates = occurrences.get(fp_a.hash_val)
        if not candidates:
            continue
        expected = fp_a.start_char + shift
        at = bisect.bisect_left(starts[fp_a.hash_val], expected)
        nearest = min(
            candidates[max(0, at - 1) : at + 1] or candidates[-1:],
            key=lambda fp: abs(fp.start_char - expected),
        )
        shift = nearest.start_char - fp_a.start_char
        if len(candidates) > MAX_PAIRS_PER_FINGERPRINT:
            candidates = [nearest]
        for fp_b in candidates:
            pairs.append(
                {
                    "start_a": fp_a.start_char,
                    "end_a": fp_a.end_char,
                    "start_b": fp_b.start_char,
                    "end_b": fp_b.end_char,
                    "hash": fp_a.hash_val,
                    "match_count": 1,
                }
            )
    return pairs


def merge_contiguous_spans(matches: List[Dict], max_gap: int = 40) -> List[Dict]:
    """
    Merges matching segments into one highlight only when they follow each other
    in both documents, with a gap of at most max_gap characters in each document.
    A passage that moved to another place in B stays a separate segment.
    """
    if not matches:
        return []

    finished: List[Dict] = []
    active: List[Dict] = []  # Segments that a later match can still extend

    for nxt in sorted(matches, key=lambda x: (x["start_a"], x["start_b"])):
        still_active = []
        best = None
        best_drift = None
        for seg in active:
            if nxt["start_a"] > seg["end_a"] + max_gap:
                finished.append(seg)
                continue
            still_active.append(seg)
            step_a = nxt["start_a"] - seg["_last_a"]
            step_b = nxt["start_b"] - seg["_last_b"]
            follows = step_a > 0 and step_b > 0 and nxt["start_b"] <= seg["end_b"] + max_gap
            same_place = step_a == 0 and step_b == 0
            if follows or same_place:
                drift = abs(step_a - step_b)
                if best is None or drift < best_drift:
                    best, best_drift = seg, drift
        active = still_active

        if best is None:
            active.append({**nxt, "_last_a": nxt["start_a"], "_last_b": nxt["start_b"]})
        else:
            best["end_a"] = max(best["end_a"], nxt["end_a"])
            best["end_b"] = max(best["end_b"], nxt["end_b"])
            best["_last_a"] = nxt["start_a"]
            best["_last_b"] = nxt["start_b"]
            best["match_count"] = best.get("match_count", 1) + nxt.get("match_count", 1)

    finished.extend(active)
    for seg in finished:
        del seg["_last_a"], seg["_last_b"]
    return _drop_contained_spans(finished)


def _drop_contained_spans(segments: List[Dict]) -> List[Dict]:
    """Removes a segment when a longer one covers it in both documents."""
    ordered = sorted(segments, key=lambda s: (s["start_a"], -s["end_a"], s["start_b"], -s["end_b"]))
    kept: List[Dict] = []
    open_segments: List[Dict] = []
    for seg in ordered:
        open_segments = [o for o in open_segments if o["end_a"] > seg["start_a"]]
        covered = any(
            o["end_a"] >= seg["end_a"] and o["start_b"] <= seg["start_b"] and o["end_b"] >= seg["end_b"]
            for o in open_segments
        )
        if not covered:
            kept.append(seg)
            open_segments.append(seg)
    return kept


def extend_span(seg: Dict, tokens_a: List[TokenSpan], tokens_b: List[TokenSpan]) -> None:
    """
    Grows a segment word by word while both documents still agree. Winnowing
    samples the fingerprints, so a raw segment can miss words at its edges.
    """
    def first_at(tokens, char):
        return bisect.bisect_left(tokens, char, key=lambda t: t.start)

    i, j = first_at(tokens_a, seg["start_a"]), first_at(tokens_b, seg["start_b"])
    while i > 0 and j > 0 and tokens_a[i - 1].token == tokens_b[j - 1].token:
        i, j = i - 1, j - 1
    seg["start_a"], seg["start_b"] = tokens_a[i].start, tokens_b[j].start

    i, j = first_at(tokens_a, seg["end_a"]), first_at(tokens_b, seg["end_b"])
    while i < len(tokens_a) and j < len(tokens_b) and tokens_a[i].token == tokens_b[j].token:
        i, j = i + 1, j + 1
    seg["end_a"], seg["end_b"] = tokens_a[i - 1].end, tokens_b[j - 1].end


def generate_aligned_diff(
    text_a: str, text_b: str, timeout_seconds: float = DIFF_TIMEOUT_SECONDS
) -> List[Dict]:
    """
    Generates word- and phrase-level aligned diff blocks between text A and text B
    for split-screen visual diff rendering. The search stops after timeout_seconds,
    and the blocks are then correct but less detailed.
    """
    try:
        dmp = dmp_module.diff_match_patch()
        dmp.Diff_Timeout = timeout_seconds
        diffs = dmp.diff_main(text_a, text_b)
        dmp.diff_cleanupSemantic(diffs)
    except Exception:
        if text_a == text_b:
            return [{"type": "match", "text": text_a}]
        return [{"type": "modified", "text_a": text_a, "text_b": text_b}]

    aligned = []
    for op, chunk in diffs:
        if op == 0:
            aligned.append({"type": "match", "text": chunk})
        elif op == -1:
            aligned.append({"type": "modified", "text_a": chunk, "text_b": ""})
        elif aligned and aligned[-1]["type"] == "modified" and not aligned[-1]["text_b"]:
            aligned[-1]["text_b"] = chunk
        else:
            aligned.append({"type": "modified", "text_a": "", "text_b": chunk})
    return aligned


class PreparedDocument:
    """A sanitized document that keeps its fingerprints between comparisons."""

    def __init__(
        self,
        text: str,
        title: str = "Document",
        exclude_quotes: bool = True,
        exclude_bibliography: bool = True,
        sanitize_homoglyphs: bool = True,
    ):
        self.raw = text
        self.title = title
        if sanitize_homoglyphs:
            self.clean, self.audit, self.offsets = sanitize_with_offsets(text)
        else:
            self.clean = text
            self.audit = {"integrity_score": 100, "is_suspicious": False, "flags": []}
            self.offsets = OffsetMap()
        masked, self.exclusions = strip_exclusions(self.clean, exclude_quotes, exclude_bibliography)
        self.tokens = tokenize_with_spans(masked)
        self._fingerprints: Dict[Tuple[int, int], Tuple[List[Fingerprint], FrozenSet[int]]] = {}

    def fingerprints(self, k: int, w: int) -> Tuple[List[Fingerprint], FrozenSet[int]]:
        """Returns the fingerprints and the set of their hashes."""
        if (k, w) not in self._fingerprints:
            fps = winnow_tokens(self.tokens, k, w) if k else []
            self._fingerprints[(k, w)] = (fps, frozenset(fp.hash_val for fp in fps))
        return self._fingerprints[(k, w)]

    @property
    def excluded_percent(self) -> float:
        excluded = sum(e["end"] - e["start"] for e in self.exclusions)
        return round(min(1.0, excluded / max(1, len(self.clean))) * 100, 1)


def choose_parameters(doc_a: PreparedDocument, doc_b: PreparedDocument, k: int, w: int) -> Tuple[int, int]:
    """
    Both documents must use the same k, or their hashes can never match. A short
    text also needs every k-gram, because winnowing can drop a match of fewer
    than k + w - 1 tokens. Returns (0, 0) when there is nothing to compare.
    """
    n_a, n_b = len(doc_a.tokens), len(doc_b.tokens)
    shortest = min(n_a, n_b)
    if shortest == 0:
        return 0, 0
    if shortest < min(k, MIN_TOKENS):
        same = [t.token for t in doc_a.tokens] == [t.token for t in doc_b.tokens]
        return (shortest, 1) if same else (0, 0)
    if shortest < k + w - 1:
        return min(k, shortest), 1
    return k, w


def describe_evidence(doc_a: PreparedDocument, doc_b: PreparedDocument, k: int, k_used: int) -> Dict:
    """States how much text supports the score, in plain words."""
    shortest = min(len(doc_a.tokens), len(doc_b.tokens))
    notes = []
    if k_used == 0:
        level = "insufficient"
        notes.append(
            f"The shorter text has {shortest} comparable word(s). This is too little to compare. "
            "A score of 0 here is not evidence of original work."
        )
    elif shortest < ADEQUATE_TOKENS:
        level = "low"
        notes.append(f"The shorter text has only {shortest} comparable words. Common phrases can change the score a lot.")
        if k_used < k:
            notes.append(f"The match length was reduced from {k} to {k_used} words to fit the shorter text.")
    else:
        level = "adequate"
    for doc in (doc_a, doc_b):
        if doc.excluded_percent >= 50.0:
            notes.append(
                f"Quotation or bibliography exclusions removed {doc.excluded_percent}% of '{doc.title}' from the comparison."
            )
            if level == "adequate":
                level = "low"
    return {
        "level": level,
        "note": " ".join(notes) or None,
        "tokens_a": len(doc_a.tokens),
        "tokens_b": len(doc_b.tokens),
        "k_requested": k,
        "k_used": k_used,
    }


def score_documents(doc_a: PreparedDocument, doc_b: PreparedDocument, k: int, w: int) -> Dict:
    """Computes the overlap scores without highlights. All percentages are unrounded."""
    k_used, w_used = choose_parameters(doc_a, doc_b, k, w)
    fps_a, hashes_a = doc_a.fingerprints(k_used, w_used)
    fps_b, hashes_b = doc_b.fingerprints(k_used, w_used)
    common = hashes_a & hashes_b
    union_size = len(hashes_a) + len(hashes_b) - len(common)
    return {
        "fps_a": fps_a,
        "fps_b": fps_b,
        "common": common,
        "union_size": union_size,
        "jaccard": len(common) / union_size if union_size else 0.0,
        "a_in_b": len(common) / len(hashes_a) if hashes_a else 0.0,
        "b_in_a": len(common) / len(hashes_b) if hashes_b else 0.0,
        "k_used": k_used,
        "w_used": w_used,
        "evidence": describe_evidence(doc_a, doc_b, k, k_used),
    }


def compare_prepared(
    doc_a: PreparedDocument, doc_b: PreparedDocument, k: int = 5, w: int = 4, include_diff: bool = True
) -> Dict:
    """Compares two prepared documents. See compare_documents_1to1 for the result."""
    start_time = time.perf_counter()
    text_a, text_b = doc_a.raw, doc_b.raw
    audit_a, audit_b = doc_a.audit, doc_b.audit

    scores = score_documents(doc_a, doc_b, k, w)
    fps_a, fps_b, common_hashes = scores["fps_a"], scores["fps_b"], scores["common"]

    # Primary similarity score: max directional containment captures asymmetric overlap
    primary_similarity = round(max(scores["a_in_b"], scores["b_in_a"]) * 100, 2)

    # Merge on sanitized offsets, then map each span back to the original text
    highlight_segments = merge_contiguous_spans(pair_fingerprints(fps_a, fps_b), max_gap=50)
    for seg in highlight_segments:
        extend_span(seg, doc_a.tokens, doc_b.tokens)
    highlight_segments = _drop_contained_spans(highlight_segments)
    for seg in highlight_segments:
        seg["start_a"], seg["end_a"] = doc_a.offsets.span(seg["start_a"], seg["end_a"])
        seg["start_b"], seg["end_b"] = doc_b.offsets.span(seg["start_b"], seg["end_b"])
        seg["snippet_a"] = text_a[seg["start_a"]:seg["end_a"]]
        seg["snippet_b"] = text_b[seg["start_b"]:seg["end_b"]]

    aligned_diff = generate_aligned_diff(text_a, text_b) if include_diff else []

    homoglyphs_detected = audit_a.get("homoglyphs_detected_count", 0) + audit_b.get("homoglyphs_detected_count", 0)
    zero_width_detected = audit_a.get("zero_width_spaces_stripped_count", 0) + audit_b.get("zero_width_spaces_stripped_count", 0)

    # Digest that binds the result to both inputs and to the parameters
    digest = hashlib.sha256()
    for part in (text_a, text_b, f"{scores['k_used']}:{scores['w_used']}:{len(common_hashes)}:{scores['union_size']}"):
        digest.update(hashlib.sha256(part.encode("utf-8", "surrogatepass")).digest())
    crypto_hash = "0x" + digest.hexdigest()[:32]

    return {
        "status": "success",
        "title_a": doc_a.title,
        "title_b": doc_b.title,
        "similarity_score": primary_similarity,
        "similarity_percentage": primary_similarity,
        "evidence": scores["evidence"],
        "shared_fingerprints_count": len(common_hashes),
        "total_unique_fingerprints": scores["union_size"],
        "jaccard_coefficient": round(scores["jaccard"], 3),
        "jaccard_score": round(scores["jaccard"] * 100, 2),
        "containment_a_in_b": round(scores["a_in_b"] * 100, 2),
        "containment_b_in_a": round(scores["b_in_a"] * 100, 2),
        "homoglyphs_detected": homoglyphs_detected,
        "zero_width_spaces_detected": zero_width_detected,
        "evasion_sanitized_count": homoglyphs_detected + zero_width_detected,
        "execution_time_ms": round((time.perf_counter() - start_time) * 1000, 2),
        "cryptographic_hash": crypto_hash,
        "color_tier": get_color_tier(primary_similarity),
        "total_matches_found": len(highlight_segments),
        "matched_segments": highlight_segments,
        "aligned_diff": aligned_diff,
        "document_stats": {
            "doc_a": {
                "char_count": len(text_a),
                "word_count": len(doc_a.tokens),
                "fingerprint_count": len(fps_a),
                "integrity": audit_a,
            },
            "doc_b": {
                "char_count": len(text_b),
                "word_count": len(doc_b.tokens),
                "fingerprint_count": len(fps_b),
                "integrity": audit_b,
            },
        },
        "exclusions": {"doc_a": doc_a.exclusions, "doc_b": doc_b.exclusions},
    }


def compare_documents_1to1(
    text_a: str,
    text_b: str,
    title_a: str = "Document A",
    title_b: str = "Document B",
    k: int = 5,
    w: int = 4,
    exclude_quotes: bool = True,
    exclude_bibliography: bool = True,
    sanitize_homoglyphs: bool = True,
) -> Dict:
    """
    Executes a high-precision 1-to-1 comparison between two documents.
    Returns:
    - Overall similarity percentage (Jaccard and Containment)
    - Evidence level, which tells how much text supports the score
    - Matched segment coordinates (offsets into the original text of both documents)
    - Integrity audit reports for both documents (homoglyphs, invisible chars)
    - Aligned semantic diff blocks
    - Digest of both inputs and the result
    """
    start_time = time.perf_counter()
    options = {
        "exclude_quotes": exclude_quotes,
        "exclude_bibliography": exclude_bibliography,
        "sanitize_homoglyphs": sanitize_homoglyphs,
    }
    result = compare_prepared(
        PreparedDocument(text_a, title_a, **options),
        PreparedDocument(text_b, title_b, **options),
        k=k,
        w=w,
    )
    result["execution_time_ms"] = round((time.perf_counter() - start_time) * 1000, 2)
    return result
