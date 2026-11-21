"""
Full Document Report
Joins the single-document checks into one result: text statistics, readability,
hidden characters, the AI writing heuristic, and stylometry.
The notes state facts that were counted in the text. They do not judge the author.
"""

import re
from collections import Counter
from typing import Dict, List, Optional

from core.ai_forensics import analyze_ai_writing, looks_like_english_prose, split_sentences
from core.evasion import sanitize_and_audit
from core.stylometry import extract_writeprint
from core.winnowing import strip_exclusions

WORDS_PER_MINUTE = 200
MIN_RELIABLE_WORDS = 100

_WORD_RE = re.compile(r"\w+(?:['’-]\w+)*")
_LABELS = [
    (90.0, "Very easy"),
    (80.0, "Easy"),
    (70.0, "Fairly easy"),
    (60.0, "Plain English"),
    (50.0, "Fairly difficult"),
    (30.0, "Difficult"),
]


def count_syllables(word: str) -> int:
    """
    Estimates the syllables of an English word from its vowel groups. A final silent
    "e", "es", or "ed" does not count. The estimate is wrong for some words.
    """
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 1
    count = len(re.findall(r"[aeiouy]+", w))
    if re.search(r"[^aeiouy]e$", w) and not re.search(r"[^aeiouy]le$", w):
        count -= 1
    elif re.search(r"[^aeiouytd]ed$", w) or re.search(r"[^aeiouyscxzgh]es$", w):
        count -= 1
    return max(1, count)


def compute_readability(words: List[str], sentence_count: int, language: Optional[str] = None) -> Dict:
    """
    Returns Flesch Reading Ease and the Flesch-Kincaid grade level. The formulas are
    for English only, so other languages give null values.
    """
    is_english = looks_like_english_prose(words) if not (language or "").strip() else language.strip().lower().split("-")[0].split("_")[0] in ("en", "english", "eng")
    latin_words = [w for w in words if re.search(r"[A-Za-z]", w)]
    if not is_english or not latin_words or len(latin_words) < len(words) / 2:
        reason = "No words to measure" if not words else "Not available for this language"
        return {"fleschReadingEase": None, "gradeLevel": None, "label": reason}
    words_per_sentence = len(words) / max(1, sentence_count)
    syllables_per_word = sum(count_syllables(w) for w in words) / len(words)
    ease = round(206.835 - 1.015 * words_per_sentence - 84.6 * syllables_per_word, 1)
    grade = round(max(0.0, 0.39 * words_per_sentence + 11.8 * syllables_per_word - 15.59), 1)
    label = next((name for limit, name in _LABELS if ease >= limit), "Very difficult")
    return {"fleschReadingEase": ease, "gradeLevel": grade, "label": label}


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _build_notes(clean: str, words: List[str], sentences: List[str], readability: Dict, audit: Dict, forensics: Dict) -> List[str]:
    notes = []
    if len(words) < MIN_RELIABLE_WORDS:
        notes.append(
            f"The text has {_plural(len(words), 'word')}. Readability and style values are not stable below {MIN_RELIABLE_WORDS} words."
        )
    if sentences:
        lengths = [len(_WORD_RE.findall(s)) for s in sentences]
        notes.append(
            f"Sentences have {sum(lengths) / len(lengths):.1f} words on average. The longest has {max(lengths)} words."
        )
    if readability["gradeLevel"] is not None:
        notes.append(f"The Flesch-Kincaid grade level is {readability['gradeLevel']}. Syllable counts are estimates.")

    if audit["homoglyphs_detected_count"]:
        notes.append(f"Letters from another alphabet that look like Latin letters: {audit['homoglyphs_detected_count']}.")
    if audit["zero_width_spaces_stripped_count"]:
        notes.append(
            f"The text has {_plural(audit['zero_width_spaces_stripped_count'], 'invisible character')}. "
            "Copying from a web page or a PDF can also add these."
        )

    repeats = sum(c - 1 for c in Counter(re.sub(r"\W+", " ", s.lower()).strip() for s in sentences).values())
    if repeats:
        notes.append(f"Sentences that repeat an earlier sentence: {repeats}.")

    exclusions = Counter(e["type"] for e in strip_exclusions(clean)[1])
    if exclusions["QUOTATION"]:
        notes.append(f"The text has {_plural(exclusions['QUOTATION'], 'quoted passage')} of 10 characters or more.")
    notes.append(
        "The text has a reference list heading." if exclusions["BIBLIOGRAPHY"]
        else "The text has no reference list heading."
    )

    if forensics["ai_probability"] is None:
        notes.append("The text is too short for the AI writing heuristic.")
    else:
        notes.append(
            f"The AI writing heuristic gives {forensics['ai_probability']} of 100, with {forensics['confidence']} "
            "confidence from text length. This is not proof of how the text was written."
        )
    return notes


def build_full_report(text: str, title: Optional[str] = None, language: Optional[str] = None) -> Dict:
    """Runs every single-document check and returns one report."""
    clean, audit = sanitize_and_audit(text)
    words = _WORD_RE.findall(clean)
    sentences = split_sentences(clean)
    sentence_count = len(sentences) or (1 if words else 0)
    readability = compute_readability(words, sentence_count, language)
    forensics = analyze_ai_writing(text)
    return {
        "title": title or "Untitled document",
        "stats": {
            "words": len(words),
            "sentences": sentence_count,
            "characters": len(text),
            "readingMinutes": round(len(words) / WORDS_PER_MINUTE, 1),
        },
        "readability": readability,
        "evasion": audit,
        "ai_forensics": forensics,
        "stylometry": extract_writeprint(clean),
        "notes": _build_notes(clean, words, sentences, readability, audit, forensics),
    }
