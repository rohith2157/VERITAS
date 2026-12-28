"""
Evasion & Integrity Detection Engine
Detects and neutralizes adversarial attacks designed to bypass plagiarism detection:
- Homoglyph Substitution (e.g., Cyrillic/Greek lookalikes for Latin characters)
- Zero-width and invisible character injection
- Obfuscated whitespace manipulation
"""

import re
import unicodedata
from array import array
from collections import Counter
from typing import Dict, Iterable, List, Optional, Tuple

# Common homoglyph mappings (Cyrillic & Greek lookalikes -> Latin equivalents)
HOMOGLYPH_MAP = {
    # Cyrillic lowercase
    "\u0430": "a",  # Cyrillic small letter a
    "\u0441": "c",  # Cyrillic small letter es
    "\u0435": "e",  # Cyrillic small letter ie
    "\u0451": "e",  # Cyrillic small letter io
    "\u0454": "e",  # Cyrillic small letter Ukrainian ie
    "\u0456": "i",  # Cyrillic small letter byelorussian-ukrainian i
    "\u0458": "j",  # Cyrillic small letter je
    "\u043a": "k",  # Cyrillic small letter ka
    "\u043e": "o",  # Cyrillic small letter o
    "\u0440": "p",  # Cyrillic small letter er
    "\u0455": "s",  # Cyrillic small letter dze
    "\u0443": "y",  # Cyrillic small letter u
    "\u0445": "x",  # Cyrillic small letter ha
    "\u0432": "v",  # Cyrillic small letter ve
    # Cyrillic uppercase
    "\u0410": "A",
    "\u0412": "B",
    "\u0421": "C",
    "\u0415": "E",
    "\u0401": "E",
    "\u041d": "H",
    "\u0406": "I",
    "\u0408": "J",
    "\u041a": "K",
    "\u041c": "M",
    "\u041e": "O",
    "\u0420": "P",
    "\u0405": "S",
    "\u0422": "T",
    "\u0425": "X",
    "\u0423": "Y",
    # Greek lookalikes
    "\u03b1": "a",  # alpha
    "\u03bf": "o",  # omicron
    "\u03bd": "v",  # nu
    "\u03c1": "p",  # rho
    "\u03b9": "i",  # iota
    "\u03ba": "k",  # kappa
    "\u03c7": "x",  # chi
    "\u0391": "A",  # Alpha
    "\u0392": "B",  # Beta
    "\u0395": "E",  # Epsilon
    "\u0397": "H",  # Eta
    "\u0399": "I",  # Iota
    "\u039a": "K",  # Kappa
    "\u039c": "M",  # Mu
    "\u039d": "N",  # Nu
    "\u039f": "O",  # Omicron
    "\u03a1": "P",  # Rho
    "\u03a4": "T",  # Tau
    "\u03a7": "X",  # Chi
}

HOMOGLYPH_DESCRIPTIONS = {
    "\u0430": "Cyrillic Small A (\u0430)",
    "\u0441": "Cyrillic Small C (\u0441)",
    "\u0435": "Cyrillic Small E (\u0435)",
    "\u0451": "Cyrillic Small IO (\u0451)",
    "\u0454": "Cyrillic Small IE (\u0454)",
    "\u0456": "Cyrillic Small I (\u0456)",
    "\u0458": "Cyrillic Small J (\u0458)",
    "\u043a": "Cyrillic Small K (\u043a)",
    "\u043e": "Cyrillic Small O (\u043e)",
    "\u0440": "Cyrillic Small P (\u0440)",
    "\u0455": "Cyrillic Small S (\u0455)",
    "\u0443": "Cyrillic Small Y (\u0443)",
    "\u0445": "Cyrillic Small X (\u0445)",
    "\u0410": "Cyrillic Capital A (\u0410)",
    "\u0412": "Cyrillic Capital B (\u0412)",
    "\u0421": "Cyrillic Capital C (\u0421)",
    "\u0415": "Cyrillic Capital E (\u0415)",
    "\u041d": "Cyrillic Capital H (\u041d)",
    "\u0406": "Cyrillic Capital I (\u0406)",
    "\u041e": "Cyrillic Capital O (\u041e)",
    "\u0420": "Cyrillic Capital P (\u0420)",
    "\u0422": "Cyrillic Capital T (\u0422)",
    "\u0425": "Cyrillic Capital X (\u0425)",
}

# Invisible / Zero-width characters often used to break shingles
INVISIBLE_CHARS = {
    "\u200b": "Zero-Width Space (U+200B)",
    "\u200c": "Zero-Width Non-Joiner (U+200C)",
    "\u200d": "Zero-Width Joiner (U+200D)",
    "\ufeff": "Zero-Width No-Break Space (BOM)",
    "\u00ad": "Soft Hyphen (U+00AD)",
    "\u200e": "Left-To-Right Mark (U+200E)",
    "\u200f": "Right-To-Left Mark (U+200F)",
    "\u202a": "Left-To-Right Embedding (U+202A)",
    "\u202b": "Right-To-Left Embedding (U+202B)",
    "\u202c": "Pop Directional Formatting (U+202C)",
    "\u202d": "Left-To-Right Override (U+202D)",
    "\u202e": "Right-To-Left Override (U+202E)",
    "\u2060": "Word Joiner (U+2060)",
    "\u2061": "Function Application (U+2061)",
    "\u2062": "Invisible Times (U+2062)",
    "\u2063": "Invisible Separator (U+2063)",
    "\u2064": "Invisible Plus (U+2064)",
}


_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")


def _is_foreign_letter(ch: str) -> bool:
    """True for a Greek or Cyrillic letter (the scripts in HOMOGLYPH_MAP)."""
    return "\u0370" <= ch <= "\u052f" and ch.isalpha()


def _is_native_foreign_text(text: Iterable[str]) -> bool:
    """
    True when the text is really Greek or Cyrillic. Such text has many letters
    with no Latin lookalike. Substitution tricks use only lookalike letters.
    """
    letters = native_only = 0
    for ch in text:
        if ch.isalpha():
            letters += 1
            if _is_foreign_letter(ch) and ch not in HOMOGLYPH_MAP:
                native_only += 1
    return native_only * 5 > letters


def _joins_previous(ch: str) -> bool:
    """True when NFKC can combine this character with the one before it."""
    return (
        unicodedata.category(ch)[0] == "M"
        or "\u1160" <= ch <= "\u11ff"  # Hangul vowel and final jamo
        or ch in "\uff9e\uff9f"  # Halfwidth katakana voice marks
    )


def _nfkc_with_offsets(
    chars: List[str], starts: List[int], ends: List[int]
) -> Tuple[str, List[int], List[int]]:
    """Applies NFKC one combining sequence at a time and keeps the raw offsets."""
    joined = "".join(chars)
    if unicodedata.is_normalized("NFKC", joined):
        return joined, starts, ends

    out: List[str] = []
    out_starts: List[int] = []
    out_ends: List[int] = []
    n = len(chars)
    i = 0
    while i < n:
        j = i + 1
        while j < n and _joins_previous(chars[j]):
            j += 1
        piece = unicodedata.normalize("NFKC", joined[i:j])
        out.append(piece)
        out_starts.extend([starts[i]] * len(piece))
        out_ends.extend([ends[j - 1]] * len(piece))
        i = j
    return "".join(out), out_starts, out_ends


class OffsetMap:
    """Maps character spans of the sanitized text back to the original text."""

    def __init__(self, starts: Optional[List[int]] = None, ends: Optional[List[int]] = None):
        # Compact arrays, because a cohort can hold hundreds of maps
        self._starts = None if starts is None else array("I", starts)
        self._ends = None if ends is None else array("I", ends)

    def span(self, start: int, end: int) -> Tuple[int, int]:
        """Returns the original [start, end) span for a sanitized [start, end) span."""
        if self._starts is None or end <= start:
            return start, end
        return self._starts[start], self._ends[end - 1]


def sanitize_and_audit(text: str) -> Tuple[str, Dict]:
    """
    Analyzes input text for adversarial tampering techniques and returns:
    1. A normalized clean version of the text for hashing/comparison
    2. An integrity audit report detailing any tampering patterns found
    """
    clean, report, _ = sanitize_with_offsets(text)
    return clean, report


def _normalize(text: str) -> Tuple[str, OffsetMap, Counter, List[Dict]]:
    """
    Decodes escapes, removes invisible characters, maps lookalike letters, and
    applies NFKC. Returns the text, its offset map, the invisible character
    counts, and the substitutions (with positions in the original text).
    """
    # Decode raw unicode escape literals (e.g. \\u0435) from raw string feeds.
    # Surrogate code points stay as they are: they are not valid text on their own.
    chars: List[str] = []
    starts: List[int] = []
    ends: List[int] = []
    pos = 0
    for m in _ESCAPE_RE.finditer(text):
        code = int(m.group(1), 16)
        if 0xD800 <= code <= 0xDFFF:
            continue
        chars.extend(text[pos : m.start()])
        starts.extend(range(pos, m.start()))
        ends.extend(range(pos + 1, m.start() + 1))
        chars.append(chr(code))
        starts.append(m.start())
        ends.append(m.end())
        pos = m.end()
    chars.extend(text[pos:])
    starts.extend(range(pos, len(text)))
    ends.extend(range(pos + 1, len(text) + 1))

    invisible = Counter(ch for ch in chars if ch in INVISIBLE_CHARS)
    if invisible:
        keep = [i for i, ch in enumerate(chars) if ch not in INVISIBLE_CHARS]
        chars = [chars[i] for i in keep]
        starts = [starts[i] for i in keep]
        ends = [ends[i] for i in keep]

    substitutions = []
    if not _is_native_foreign_text(chars):
        for idx, ch in enumerate(chars):
            if ch in HOMOGLYPH_MAP:
                chars[idx] = HOMOGLYPH_MAP[ch]
                substitutions.append(
                    {
                        "original": ch,
                        "replacement": chars[idx],
                        "position": starts[idx],
                        "codepoint": f"U+{ord(ch):04X}",
                        "description": HOMOGLYPH_DESCRIPTIONS.get(ch, f"Homoglyph U+{ord(ch):04X} -> {chars[idx]}"),
                    }
                )

    normalized, starts, ends = _nfkc_with_offsets(chars, starts, ends)
    offsets = OffsetMap() if normalized == text else OffsetMap(starts, ends)
    return normalized, offsets, invisible, substitutions


def sanitize_with_offsets(text: str) -> Tuple[str, Dict, OffsetMap]:
    """
    Does the work of sanitize_and_audit and also returns an OffsetMap, because
    removed or changed characters move every later offset.
    """
    if text.isascii() and "\\u" not in text:
        # ASCII text has nothing to decode, remove, or map
        normalized_text, offsets, invisible, substituted_chars = text, OffsetMap(), Counter(), []
    else:
        normalized_text, offsets, invisible, substituted_chars = _normalize(text)

    flags = []
    invisible_detected = [
        {"char_name": name, "count": invisible[ch], "codepoint": f"U+{ord(ch):04X}"}
        for ch, name in INVISIBLE_CHARS.items()
        if invisible[ch]
    ]
    evasion_types_set = {item["char_name"] for item in invisible_detected}
    evasion_types_set.update(item["description"] for item in substituted_chars)

    # 1. Report invisible and zero-width characters
    if invisible_detected:
        flags.append(
            {
                "type": "INVISIBLE_CHARS",
                "severity": "HIGH",
                "description": f"Found {sum(invisible.values())} invisible/zero-width character(s) that can break word tokenization.",
                "details": invisible_detected,
            }
        )

    # 2. Report homoglyphs (script mixing)
    if substituted_chars:
        flags.append(
            {
                "type": "HOMOGLYPH_SUBSTITUTION",
                "severity": "CRITICAL",
                "description": f"Detected {len(substituted_chars)} foreign lookalike character(s) (e.g. Cyrillic instead of Latin).",
                "details": substituted_chars[:20],  # sample first 20
            }
        )

    # 3. Audit excessive whitespace / padding
    excessive_spaces = len(re.findall(r" {5,}", text))
    if excessive_spaces > 3:
        flags.append(
            {
                "type": "EXCESSIVE_WHITESPACE",
                "severity": "MEDIUM",
                "description": f"Detected {excessive_spaces} instances of abnormally wide space padding.",
            }
        )

    integrity_score = 100
    for f in flags:
        if f["severity"] == "CRITICAL":
            integrity_score -= 40
        elif f["severity"] == "HIGH":
            integrity_score -= 20
        elif f["severity"] == "MEDIUM":
            integrity_score -= 10
    integrity_score = max(0, integrity_score)

    zero_width_count = sum(item["count"] for item in invisible_detected)
    homoglyph_count = len(substituted_chars)
    is_suspicious = len(flags) > 0

    threat_level = (
        "SUSPICIOUS_CHARACTERS_FOUND"
        if (homoglyph_count > 0 or zero_width_count > 0)
        else "CLEAN"
    )

    report = {
        "integrity_score": integrity_score,
        "is_suspicious": is_suspicious,
        "flags_count": len(flags),
        "flags": flags,
        "homoglyph_count": homoglyph_count,
        "homoglyphs_detected_count": homoglyph_count,
        "invisible_char_count": zero_width_count,
        "zero_width_spaces_stripped_count": zero_width_count,
        "zero_width_spaces_detected": zero_width_count,
        "homoglyphs_detected": homoglyph_count,
        "evasion_types_found": sorted(list(evasion_types_set)),
        "threat_level": threat_level,
        "sanitized_text": normalized_text,
    }

    return normalized_text, report, offsets

