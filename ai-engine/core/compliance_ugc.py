"""
Veritas UGC 2018 reference module.

Source: University Grants Commission (Promotion of Academic Integrity and Prevention of
Plagiarism in Higher Educational Institutions) Regulations, 2018. Gazette of India
Extraordinary, Part III, Section 4, 23 July 2018 (F. 1-18/2010(CPP-II)).
https://www.ugc.gov.in/pdfnews/7771545_academic-integrity-Regulation2018.pdf

The module maps a similarity percentage to the level that regulation 8 describes. It shows
the text of regulation 12 for that level. It does not decide a case. A percentage is not a
finding of plagiarism. The decision rests with the institution's panels.
"""

import hashlib
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from core.citations import analyze_citations
from core.similarity import compare_documents_1to1

STATUTE = (
    "UGC (Promotion of Academic Integrity and Prevention of Plagiarism in Higher Educational "
    "Institutions) Regulations, 2018"
)
SOURCE_URL = "https://www.ugc.gov.in/pdfnews/7771545_academic-integrity-Regulation2018.pdf"
DECISION_NOTE = "Indicated level only. The decision rests with the panel (DAIP and IAIP)."
SCOPE_NOTE = (
    "Regulation 2(o) limits the regulations to work for the award of master's and research level degrees "
    "and to publications. It leaves out assignments, term papers, project reports, course work, essays, "
    "and answer scripts. For those, use the institution's own policy."
)

# (upper limit, level, threshold text, thesis penalty 12.1, publication penalty 12.2)
_LEVELS: List[Tuple[float, str, str, str, str]] = [
    (10.0, "Level 0", "Up to 10%", "Minor similarities, no penalty.", "Minor similarities, no penalty."),
    (
        40.0, "Level 1", "Above 10% to 40%",
        "The student is asked to submit a revised script within a stipulated period of not more than 6 months.",
        "The author is asked to withdraw the manuscript.",
    ),
    (
        60.0, "Level 2", "Above 40% to 60%",
        "The student is debarred from submitting a revised script for a period of one year.",
        "The author is asked to withdraw the manuscript, is denied one annual increment, and may not supervise "
        "any new Master's, M.Phil., or Ph.D. student or scholar for two years.",
    ),
    (
        100.0, "Level 3", "Above 60%",
        "The student's registration for the programme is cancelled.",
        "The author is asked to withdraw the manuscript, is denied two successive annual increments, and may not "
        "supervise any new Master's, M.Phil., or Ph.D. student or scholar for three years.",
    ),
]

PROCEDURE = {
    "statute": STATUTE,
    "source_url": SOURCE_URL,
    "departmental_panel": (
        "Departmental Academic Integrity Panel (DAIP). It investigates, assesses the level, and sends its "
        "recommendation to the IAIP within 45 days of the complaint (regulation 10)."
    ),
    "institutional_panel": (
        "Institutional Academic Integrity Panel (IAIP). It reviews the DAIP recommendation and reports to the head "
        "of the institution within 45 days (regulation 11)."
    ),
    "safeguards": (
        "Both panels follow the principles of natural justice. A penalty applies only after misconduct is "
        "established without doubt, all appeals are exhausted, and the person had enough opportunity to "
        "present a defence (regulation 12)."
    ),
}

GENERIC_ACADEMIC_TERMS = {
    "distributed systems", "machine learning", "artificial intelligence", "deep neural networks",
    "natural language processing", "computer science", "data structures and algorithms", "operating systems",
    "relational database", "concurrency control", "byzantine fault tolerance", "consensus protocol",
    "university grants commission", "higher educational institutions",
}

_SECTION_NAMES = {
    "references": "REFERENCES", "reference list": "REFERENCES", "list of references": "REFERENCES",
    "bibliography": "REFERENCES", "works cited": "REFERENCES", "literature cited": "REFERENCES",
    "table of contents": "TABLE_OF_CONTENTS", "contents": "TABLE_OF_CONTENTS",
    "preface": "PREFACE",
    "acknowledgement": "ACKNOWLEDGEMENTS", "acknowledgements": "ACKNOWLEDGEMENTS",
    "acknowledgment": "ACKNOWLEDGEMENTS", "acknowledgments": "ACKNOWLEDGEMENTS",
}
_OTHER_HEADINGS = {
    "abstract", "summary", "introduction", "background", "literature review", "related work", "method", "methods",
    "methodology", "results", "discussion", "results and discussion", "conclusion", "conclusions", "future work",
    "appendix", "appendices", "list of figures", "list of tables",
}
_HEADING_PREFIX = re.compile(r"^(?:#{1,6}\s{0,3})?(?:\*{1,2})?(?:(?:chapter\s)?(?:\d{1,2}|[ivx]{1,5})(?:\.\d{1,2}){0,2}[.:)]?\s{1,4})?", re.IGNORECASE)
_INLINE_REFERENCES = re.compile(r"(?im)^\s{0,8}(?:references|bibliography|works cited)\s?:\s\S")
_QUOTES = re.compile(r"\"[^\"]{10,2000}\"|“[^”]{10,2000}”|«[^»]{10,2000}»")
MAX_LISTED_SEGMENTS = 50


def _heading_name(line: str) -> Optional[str]:
    text = line.strip()
    if not text or len(text) > 60:
        return None
    text = _HEADING_PREFIX.sub("", text, count=1).strip(" *:.").lower()
    return text if text in _SECTION_NAMES or text in _OTHER_HEADINGS else None


def _excluded_sections(text: str) -> List[Tuple[int, int, str]]:
    """Finds the references, contents, preface, and acknowledgements by their headings."""
    lines, pos = [], 0
    for line in text.splitlines(keepends=True):
        lines.append((pos, line))
        pos += len(line)
    headings = [(i, start, _heading_name(line)) for i, (start, line) in enumerate(lines)]
    headings = [h for h in headings if h[2]]
    spans = []
    for n, (i, start, name) in enumerate(headings):
        kind = _SECTION_NAMES.get(name or "")
        if not kind:
            continue
        if n + 1 < len(headings):
            end = headings[n + 1][1]
        elif kind == "REFERENCES":
            end = len(text)
        else:
            # No later heading marks the end. Stop after the first paragraph, so that the body stays in.
            end, seen = len(text), False
            for start_of_line, line in lines[i + 1:]:
                if line.strip():
                    seen = True
                elif seen:
                    end = start_of_line
                    break
        if text[start:end].strip():
            spans.append((start, end, kind))
    inline = _INLINE_REFERENCES.search(text)
    if inline and not any(kind == "REFERENCES" for _, _, kind in spans):
        spans.append((inline.start(), len(text), "REFERENCES"))
    return spans


def apply_ugc_exclusions(text: str) -> Dict[str, Any]:
    """
    Blanks the parts that regulation 7 leaves out of a similarity check and that software can find:
    (i) quoted work with attribution, (ii) references, bibliography, table of contents, preface,
    and acknowledgements. Offsets do not change.

    Regulation 7(iii) also leaves out generic terms, laws, standard symbols, and standard equations.
    Software cannot decide these. The result lists known terms for review and does not remove them.
    """
    chars = list(text)
    segments: List[Dict[str, Any]] = []
    not_excluded: List[Dict[str, Any]] = []

    def blank(start: int, end: int, kind: str) -> None:
        segments.append({"type": kind, "start_char": start, "end_char": end, "snippet": text[start:end].strip()[:150]})
        for i in range(start, end):
            if chars[i] not in "\r\n":
                chars[i] = " "

    for start, end, kind in _excluded_sections(text):
        blank(start, end, kind)
    body = "".join(chars)
    citations = [(c["start_char"], c["end_char"]) for c in analyze_citations(text)["in_text"]]
    for m in _QUOTES.finditer(body):
        # The regulation covers quotes "with permission and/or attribution". A citation near the quote shows it.
        inside = re.search(r"\b(?:1[5-9]|20)\d\d\b", m.group(0)) and re.search(r"\b[A-Z][a-z]+", m.group(0))
        near = any(start <= m.end() + 60 and end >= m.start() - 120 for start, end in citations)
        if near or inside:
            blank(m.start(), m.end(), "ATTRIBUTED_QUOTATION")
        else:
            not_excluded.append({
                "type": "QUOTATION_WITHOUT_CITATION", "start_char": m.start(), "end_char": m.end(),
                "snippet": m.group(0)[:150],
            })

    filtered = "".join(chars)
    lowered = filtered.lower()
    terms = sorted(t for t in GENERIC_ACADEMIC_TERMS if re.search(rf"\b{re.escape(t)}\b", lowered))
    segments.sort(key=lambda s: s["start_char"])
    return {
        "original_char_count": len(text),
        "effective_evaluated_char_count": len(text) - sum(s["end_char"] - s["start_char"] for s in segments),
        "excluded_segments_count": len(segments),
        "excluded_segments": segments[:MAX_LISTED_SEGMENTS],
        "quotations_without_citation": not_excluded[:MAX_LISTED_SEGMENTS],
        "generic_terms_for_review": terms,
        "filtered_text": filtered,
        "limits": (
            "Veritas finds sections by their headings and quotations by their marks and a nearby citation. It does not "
            "check permission. It does not remove generic terms, laws, symbols, equations, or common phrases of up to "
            "14 consecutive words. The panel considers these."
        ),
    }


def similarity_against_source(text: str, source_text: str) -> Dict[str, Any]:
    """Share of the text that also occurs in the source, before and after the exclusions."""
    options = {"exclude_quotes": False, "exclude_bibliography": False}
    before = compare_documents_1to1(text, source_text, **options)
    exclusions = apply_ugc_exclusions(text)
    remaining = exclusions["filtered_text"]
    after = compare_documents_1to1(remaining, source_text, **options) if remaining.strip() else None
    return {
        "before": before["containment_a_in_b"],
        "after": after["containment_a_in_b"] if after else None,
        "evidence": (after or before).get("evidence"),
        "exclusions": exclusions,
    }


def classify_ugc_2018_level(
    similarity_percentage: float,
    user_role: str = "STUDENT",
    document_type: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns the level that regulation 8 describes for a percentage, with the penalty text of regulation 12.
    user_role: STUDENT, RESEARCHER, or FACULTY. document_type: THESIS, PUBLICATION, or ASSIGNMENT.
    """
    value = float(similarity_percentage)
    if not math.isfinite(value) or not 0.0 <= value <= 100.0:
        raise ValueError("The similarity must be a number from 0 to 100.")
    # Compare the unrounded value. 10.004 is above 10.
    _, level, threshold, thesis, publication = next(row for row in _LEVELS if value <= row[0])

    kind = (document_type or "").upper() or None
    if kind == "ASSIGNMENT":
        applies, penalty, basis = False, None, None
    elif kind == "THESIS" or (kind is None and user_role.upper() == "STUDENT"):
        applies, penalty, basis = (True if kind else None), thesis, "12.1 (thesis and dissertation)"
    else:
        applies, penalty, basis = (True if kind else None), publication, "12.2 (academic and research publication)"
    return {
        "ugc_level": level,
        "similarity_index": round(value, 2),
        "statutory_threshold": threshold,
        "decision_status": DECISION_NOTE,
        "regulation_applies": applies,
        "scope_note": SCOPE_NOTE,
        "penalty_in_regulation": penalty,
        "penalty_basis": basis,
        "penalties_by_document": {"thesis_or_dissertation": thesis, "publication": publication},
        "procedure": dict(PROCEDURE),
    }


def generate_daip_iaip_report(
    student_name: Optional[str],
    course_name: Optional[str],
    raw_similarity: float,
    after_exclusions_similarity: Optional[float],
    user_role: str = "STUDENT",
    document_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Builds an evidence summary that a panel can read. It makes no recommendation."""
    has_net = after_exclusions_similarity is not None
    basis_value = after_exclusions_similarity if has_net else raw_similarity
    indicated = classify_ugc_2018_level(basis_value, user_role, document_type)
    seed = "\x1f".join(map(str, (student_name, course_name, raw_similarity, after_exclusions_similarity, user_role, document_type)))
    return {
        "summary_id": "UGC-" + hashlib.sha256(seed.encode("utf-8", "surrogatepass")).hexdigest()[:12].upper(),
        "subject": {"name": student_name, "role": user_role, "course": course_name},
        "forensic_metrics": {
            "gross_similarity_index": round(raw_similarity, 2),
            "net_similarity_after_ugc_exclusions": round(after_exclusions_similarity, 2) if has_net else None,
        },
        "classification_basis": "after_exclusions" if has_net else "raw",
        "classification_note": (
            "The level uses the similarity after the exclusions of regulation 7."
            if has_net else
            "The level uses the raw similarity. The similarity after exclusions is not known, because no source text "
            "was supplied or no text remains after the exclusions. The raw value can be too high."
        ),
        "indicated_level": indicated,
        "next_step": (
            "The regulations list no penalty at this level."
            if indicated["ugc_level"] == "Level 0" else
            "If a member of the academic community suspects plagiarism with appropriate proof, regulation 9 "
            "sends the case to the DAIP. Veritas makes no recommendation."
        ),
    }
