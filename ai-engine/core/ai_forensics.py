"""
AI Writing Forensics (heuristic)
Counts surface patterns that occur often in machine-generated prose: even
sentence lengths, predictable character sequences, stock phrases, repeated
sentence openings, and even paragraph lengths.

This is a transparent heuristic with hand-chosen weights. It has no measured
accuracy. Each signal is returned so that a person can judge it.
"""

import bisect
import math
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple

from core.evasion import sanitize_with_offsets

DISCLAIMER = (
    "This is a heuristic based on writing patterns. Its accuracy has not been measured. "
    "It is not proof that a person or a machine wrote the text. "
    "Formal, edited, translated, and second-language writing can show the same patterns."
)
PERPLEXITY_NOTE = (
    "This value is a proxy, not language-model perplexity. It measures how varied the "
    "three-character sequences are in blocks of equal size, so text length has little effect."
)
SENTENCE_METHOD = (
    "Each sentence starts at 20 points, which means no evidence either way. "
    "The listed evidence adds or removes points."
)

MIN_SENTENCES = 3
# Share of common English words, in percent. Samples: English essays and technical
# prose 7 to 22. Spanish, French, German, Indonesian, Hindi, and Hinglish 0.
MIN_ENGLISH_SHARE = 5.0
_ENGLISH_WORDS = frozenset(
    "the of and to is that it for was with as be this are by from have not which or an were "
    "their has at they been would there what will about more when who can had its than other "
    "into these some could only also after such must through does do how our we you your his "
    "her she he".split()
)
WINDOW_CHARS = 600
SENTENCE_BASE = 20.0

# Stock connectors and phrases. Human writers also use them, so only density counts.
STOCK_PHRASES = [
    "additionally", "moreover", "furthermore", "consequently", "in conclusion", "in summary",
    "ultimately", "notably", "importantly", "in addition", "as a result",
    "it is important to note", "it is worth noting", "it is essential to", "it is crucial to",
    "plays a crucial role", "plays a vital role", "plays a significant role", "play a crucial role",
    "a wide range of", "a testament to", "in today's world", "in the realm of", "delve into",
    "delves into", "navigate the complexities", "rapidly evolving", "ever-evolving", "seamlessly",
    "cutting-edge", "game-changer", "multifaceted", "holistic approach", "by leveraging",
    "leveraging", "underscores the importance", "highlights the importance", "pave the way",
    "paving the way", "unlock the potential", "whether you're", "continues to evolve",
    "informed decisions", "foster a", "fostering", "a comprehensive", "in the ever-changing",
]
_PHRASE_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(p) for p in sorted(STOCK_PHRASES, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)
# Contractions and first-person words. They are more common in personal writing.
_PERSONAL_RE = re.compile(r"\b(?:i|i'm|i've|i'd|i'll|my|me|myself|we've|we're)\b|\b\w+n't\b", re.IGNORECASE)
_WORD_RE = re.compile(r"\w+(?:['’-]\w+)*")
_BOUNDARY_RE = re.compile(r"[.!?]+[\"'”’)\]]*(?=\s)|\n\s*\n")
_ABBREVIATION_RE = re.compile(
    r"(?:\b(?:dr|mr|mrs|ms|prof|st|vs|etc|fig|no|vol|al|cf|dept|univ|e\.g|i\.e)|\b[A-Za-z])$", re.IGNORECASE
)


def sentence_spans(text: str) -> List[Tuple[int, int]]:
    """Returns the [start, end) span of each sentence of more than 10 characters."""
    spans = []
    start = 0

    def close(end: int) -> None:
        chunk = text[start:end]
        stripped = chunk.strip()
        if len(stripped) > 10:
            left = start + len(chunk) - len(chunk.lstrip())
            spans.append((left, left + len(stripped)))

    for m in _BOUNDARY_RE.finditer(text):
        # A period after "Dr", "et al" or an initial does not end a sentence
        if m.group(0) == "." and _ABBREVIATION_RE.search(text[max(start, m.start() - 6) : m.start()]):
            continue
        close(m.end())
        start = m.end()
    close(len(text))
    return spans


def split_sentences(text: str) -> List[str]:
    """Splits text into meaningful sentences while ignoring common abbreviations."""
    return [text[a:b] for a, b in sentence_spans(text)]


def calculate_burstiness(sentence_lengths: List[int]) -> Tuple[float, float]:
    """
    Returns the standard deviation of the lengths and the coefficient of
    variation (standard deviation divided by the mean).
    """
    if not sentence_lengths:
        return 0.0, 0.0
    mean_len = sum(sentence_lengths) / len(sentence_lengths)
    variance = sum((n - mean_len) ** 2 for n in sentence_lengths) / len(sentence_lengths)
    std_dev = math.sqrt(variance)
    cv = (std_dev / mean_len) if mean_len > 0 else 0.0
    return round(std_dev, 2), round(cv, 2)


def calculate_lexical_diversity(tokens: List[str]) -> float:
    """Type-Token Ratio (TTR). It falls when the text gets longer."""
    if not tokens:
        return 0.0
    return round(len({t.lower() for t in tokens}) / len(tokens), 3)


def estimate_perplexity_proxy(text: str) -> Optional[float]:
    """
    Character trigram variety from 0 to 100. See PERPLEXITY_NOTE.

    Each block gives entropy / log2(number of trigrams). English prose falls in a
    narrow band near the top, so 0.85..1.0 is stretched to 0..100. Returns None
    when the text is shorter than one block, because the ratio is then not comparable.
    """
    clean = re.sub(r"\s+", " ", text.lower()).strip()
    if len(clean) < WINDOW_CHARS:
        return None
    ratios = []
    for at in range(0, len(clean) - WINDOW_CHARS + 1, WINDOW_CHARS):
        block = clean[at : at + WINDOW_CHARS]
        counts = Counter(block[i : i + 3] for i in range(WINDOW_CHARS - 2))
        total = WINDOW_CHARS - 2
        entropy = -sum((c / total) * math.log2(c / total) for c in counts.values())
        ratios.append(entropy / math.log2(total))
    mean_ratio = sum(ratios) / len(ratios)
    return round(min(1.0, max(0.0, (mean_ratio - 0.85) / 0.15)) * 100, 2)


def _ramp(value: float, none_at: float, full_at: float) -> float:
    """Maps value to 0..1: 0 at none_at and 1 at full_at. The limits can be in any order."""
    return min(1.0, max(0.0, (value - none_at) / (full_at - none_at)))


def _signal(
    name: str,
    value: Optional[float],
    weight: float,
    strength: Optional[float],
    explanation: str,
    reliability: float = 1.0,
    absence_is_human: bool = False,
) -> Dict:
    """
    Builds one public signal. `weight` is the largest number of points it can add,
    and `contribution` is the number it did add. A strength of None means that the
    signal was not measurable, so it is left out of the score.
    """
    if strength is None:
        direction, contribution = "not_measured", None
    else:
        contribution = round(strength * reliability * weight, 2)
        if strength >= 0.6:
            direction = "ai"
        else:
            direction = "human" if strength == 0.0 and absence_is_human else "neutral"
    return {
        "name": name,
        "value": value,
        "weight": weight,
        "direction": direction,
        "contribution": contribution,
        "explanation": explanation,
    }


def _confidence(word_count: int, sentence_count: int) -> str:
    """Confidence depends only on the amount of text. It is never a claim of accuracy."""
    if word_count >= 600 and sentence_count >= 25:
        return "high"
    if word_count >= 250 and sentence_count >= 10:
        return "medium"
    return "low"


def _paragraph_lengths(text: str) -> List[int]:
    lengths = [len(_WORD_RE.findall(p)) for p in re.split(r"\n\s*\n", text)]
    return [n for n in lengths if n >= 15]


def _score_sentence(
    words: List[str], phrases: List[str], personal: int, neighbours: List[int], opening_count: int
) -> Tuple[float, List[str]]:
    """Scores one sentence from its own evidence only."""
    score = SENTENCE_BASE
    evidence = []
    if phrases:
        score += min(45.0, 25.0 * len(phrases))
        evidence.append("Stock phrase: " + ", ".join(sorted(set(phrases))))
    if neighbours and len(words) >= 8 and all(abs(len(words) - n) <= 2 for n in neighbours):
        score += 15.0
        evidence.append("Nearly the same length as the sentences next to it")
    if opening_count >= 3:
        score += 15.0
        evidence.append(f"{opening_count} sentences start with the same two words")
    if personal:
        score -= 10.0
        evidence.append("First-person words or contractions")
    if neighbours and all(abs(len(words) - n) >= 8 for n in neighbours):
        score -= 10.0
        evidence.append("Length is very different from the sentences next to it")
    return min(95.0, max(5.0, score)), evidence


def looks_like_english_prose(words: List[str]) -> bool:
    """Checks for common English words. The phrase and readability rules are English only."""
    alphabetic = [w for w in words if not w.isdigit()]
    if not alphabetic:
        return False
    hits = sum(1 for w in alphabetic if w.lower() in _ENGLISH_WORDS)
    return hits / len(alphabetic) * 100 >= MIN_ENGLISH_SHARE


def analyze_ai_writing(text: str) -> Dict:
    """
    Returns a heuristic score from 0 to 100, the signals behind it, and a score
    with evidence for each sentence. The score is null for very short text.
    """
    # Hidden characters break words, so work on clean text and map offsets back
    clean, _, offsets = sanitize_with_offsets(text)
    clean = clean.replace("’", "'")
    spans = sentence_spans(clean)
    sentences = [clean[a:b] for a, b in spans]
    sentence_words = [_WORD_RE.findall(s.lower()) for s in sentences]
    lengths = [len(w) for w in sentence_words]
    words = _WORD_RE.findall(clean.lower())
    std_dev, cv = calculate_burstiness(lengths)
    perplexity = estimate_perplexity_proxy(clean)
    phrase_hits = [(m.start(), m.group(0).lower()) for m in _PHRASE_RE.finditer(clean)]
    phrase_density = round(len(phrase_hits) / max(1, len(words)) * 100, 2)

    base = {
        "perplexity_score": perplexity,
        "burstiness_score": cv,
        "metrics": {
            "burstiness_std_dev": std_dev,
            "coefficient_of_variation": cv,
            "perplexity_index": perplexity,
            "perplexity_is_proxy": True,
            "perplexity_note": PERPLEXITY_NOTE,
            "lexical_diversity_ttr": calculate_lexical_diversity(words),
            "average_sentence_length": round(sum(lengths) / len(lengths), 1) if lengths else 0.0,
            "stock_phrases_per_100_words": phrase_density,
            "total_sentences": len(sentences),
            "total_words": len(words),
        },
        "confidence": _confidence(len(words), len(sentences)),
        "disclaimer": DISCLAIMER,
        "is_heuristic": True,
    }

    if len(sentences) < MIN_SENTENCES:
        return {
            "status": "insufficient_text",
            "ai_probability": None,
            "verdict": "INSUFFICIENT_TEXT",
            "verdict_label": "Not enough text",
            "message": f"The text is too short for this heuristic. It needs at least {MIN_SENTENCES} sentences.",
            "signals": [],
            "sentence_analysis": [],
            **base,
        }

    if not looks_like_english_prose(words):
        return {
            "status": "unsupported_language",
            "ai_probability": None,
            "verdict": "UNSUPPORTED_LANGUAGE",
            "verdict_label": "Not measured",
            "message": "The text does not look like English prose. This heuristic uses English patterns, so it gives no score.",
            "signals": [],
            "sentence_analysis": [],
            **base,
        }

    openings = [" ".join(w[:2]) for w in sentence_words]
    opening_counts = Counter(o for o in openings if o)
    repeated_openings = sum(c for c in opening_counts.values() if c >= 2)
    opening_share = round(repeated_openings / len(sentences) * 100, 1)
    paragraphs = _paragraph_lengths(clean)
    paragraph_cv = calculate_burstiness(paragraphs)[1] if len(paragraphs) >= 3 else None

    # Variation in a few sentences is mostly chance, so few sentences add few points
    length_reliability = min(1.0, (len(sentences) - 2) / 10)
    signals = [
        _signal(
            "sentence_length_variation", cv, 35.0, _ramp(cv, 0.55, 0.20),
            f"Sentence lengths vary by {cv:.2f} (standard deviation divided by mean). "
            "Low variation adds points. Fewer than 12 sentences add fewer points.",
            reliability=length_reliability,
            absence_is_human=True,
        ),
        _signal(
            "stock_phrase_density", phrase_density, 30.0, _ramp(phrase_density, 0.3, 2.5),
            f"{len(phrase_hits)} stock connectors or phrases, which is {phrase_density:.2f} for each 100 words.",
        ),
        _signal(
            "sentence_opening_repetition", opening_share, 15.0, _ramp(opening_share, 10.0, 50.0),
            f"{opening_share:.0f}% of sentences share their first two words with another sentence.",
        ),
        _signal(
            "paragraph_uniformity", paragraph_cv, 10.0,
            None if paragraph_cv is None else _ramp(paragraph_cv, 0.45, 0.10),
            "Not measured. It needs three or more paragraphs of 15 words." if paragraph_cv is None
            else f"Paragraph lengths vary by {paragraph_cv:.2f}. Low variation adds points.",
            absence_is_human=True,
        ),
        _signal(
            "character_predictability", perplexity, 10.0,
            None if perplexity is None else _ramp(perplexity, 40.0, 20.0),
            f"Not measured. It needs {WINDOW_CHARS} characters or more." if perplexity is None
            else f"Character variety is {perplexity:.0f} of 100. Low variety adds points. {PERPLEXITY_NOTE}",
        ),
    ]
    measured = [s for s in signals if s["contribution"] is not None]
    score = round(100.0 * sum(s["contribution"] for s in measured) / sum(s["weight"] for s in measured), 1)

    if score >= 70.0 and base["confidence"] != "low":
        verdict, label = "HIGHLY_LIKELY_AI", "Many machine-like patterns"
    elif score >= 40.0:
        verdict, label = "SUSPECTED_MIXED_OR_PARAPHRASED", "Some machine-like patterns"
    else:
        verdict, label = "LIKELY_HUMAN", "Few machine-like patterns"

    phrase_starts = [at for at, _ in phrase_hits]
    records = []
    for idx, (start, end) in enumerate(spans):
        first, last = bisect.bisect_left(phrase_starts, start), bisect.bisect_left(phrase_starts, end)
        sentence_score, evidence = _score_sentence(
            sentence_words[idx],
            [phrase for _, phrase in phrase_hits[first:last]],
            len(_PERSONAL_RE.findall(sentences[idx])),
            lengths[max(0, idx - 1) : idx] + lengths[idx + 1 : idx + 2],
            opening_counts.get(openings[idx], 0),
        )
        raw_start, raw_end = offsets.span(start, end)
        records.append(
            {
                "index": idx,
                "sentence": text[raw_start:raw_end],
                "word_count": lengths[idx],
                "ai_probability": round(sentence_score, 1),
                "start_char": raw_start,
                "end_char": raw_end,
                "classification": "AI" if sentence_score >= 60 else ("MIXED" if sentence_score >= 35 else "HUMAN"),
                "evidence": evidence,
            }
        )

    return {
        "status": "success",
        "ai_probability": score,
        "verdict": verdict,
        "verdict_label": label,
        "signals": signals,
        "sentence_method": SENTENCE_METHOD,
        "sentence_analysis": records,
        **base,
    }
