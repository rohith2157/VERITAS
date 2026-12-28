"""
Veritas citation checker.

Finds in-text citations (APA and other author-date forms, IEEE numeric, MLA author-page),
finds the reference list, and matches the two both ways.

This is a rule-based heuristic. It reads patterns, not meaning. It does not check that a
source exists or that it supports the claim. A person must review the findings.

Every regular expression here has bounded repeats or runs on a short window, so the run
time grows linearly with the text length.
"""

import re
import unicodedata
from datetime import date
from typing import Any, Dict, List, Optional, Set, Tuple

MAX_TEXT_CHARS = 500_000

# Letter classes that work for accented names.
_L = r"[^\W\d_]"
_U = r"[^\W\d_a-zß-öø-ÿ]"
_PARTICLE = r"(?:van|von|der|den|de|del|della|di|da|dos|du|la|le|al|el|bin|ibn|ten|ter)"
_WORD = rf"{_U}(?:{_L}|['’\-]){{0,40}}"
_NAME = rf"(?:{_U}\.[ ]?){{0,3}}(?:{_PARTICLE}[ ]){{0,3}}{_WORD}"
_YEAR = r"(?:1[5-9]\d\d|20\d\d)"
_NO_DATE = r"(?:n\.[ ]?d\.|in press|forthcoming)"

_HEADING = re.compile(
    r"^(?:#{1,6}\s*)?(?:[*_]{1,3})?(?:(?:\d{1,2}|[IVX]{1,5})(?:\.\d{1,2})?[.)]?\s+)?"
    r"(references|reference list|list of references|references cited|bibliography|works cited|literature cited)"
    r"(?:[*_]{1,3})?\s*[:.]?(?:[*_]{1,3})?$",
    re.IGNORECASE,
)
_INLINE_HEADING = re.compile(r"^\s{0,8}(references|bibliography|works cited)\s?:\s(?=\S)", re.IGNORECASE)
_SECTION_END = re.compile(
    r"^(?:#{1,6}\s*)?(?:[*_]{1,3})?(?:appendix|appendices|annex|acknowledge?ments?|about the authors?|author biograph(?:y|ies)|glossary)\b.{0,60}$",
    re.IGNORECASE,
)

# Words that stand before a number or a year but are not authors.
_NOT_AUTHORS = set(
    "january february march april may june july august september october november december "
    "jan feb mar apr jun jul aug sep sept oct nov dec spring summer autumn fall winter "
    "monday tuesday wednesday thursday friday saturday sunday "
    "figure fig figures table tables section sections chapter chapters equation eq appendix page pages line lines "
    "step steps level levels part parts volume vol issue number no item items phase stage grade class unit week day "
    "lecture lesson exercise question problem example algorithm listing theorem lemma definition corollary property "
    "rule article clause act version release python java windows ubuntu android ios office node http https ipv rfc iso "
    "since until circa approximately about before after from in by during copyright revised updated published accessed "
    "retrieved born founded established group team model type case test trial round option scenario experiment sample "
    "total mean median".split()
)
_STARTERS = set(
    "in as the while however although by when but and for both see from since according moreover furthermore "
    "additionally similarly recently also thus therefore later earlier then that this these those with following "
    "unlike like where whereas because if after before yet finally first second third nevertheless consequently "
    "to of on at an a here our we".split()
)
_CONNECTORS = {"&", "and", "of", "the", "for", "on", "in", "et", "al.", "al"} | set(
    "van von der den de del della di da dos du la le el bin ibn ten ter".split()
)
_REPORTING = re.compile(
    r"\b(?:argu|show|found|find|suggest|report|propos|state|describ|not(?:e[sd]?|ing)\b|demonstrat|claim|observ|defin|"
    r"conclud|examin|introduc|present|stud(?:y|ie)|investigat|explain|discuss|develop|identif|highlight|"
    r"wr(?:ite|ote)|assert|point|analy[sz]|compar|review|emphasi|critici|according|cited|citing|see|cf|"
    r"work|theory|findings|approach|method|framework|paper|survey|used|uses|applied|extend|contend|maintain)",
    re.IGNORECASE,
)
_CODE_NAMES = set(
    "array arrays arr list lists data index items item values value args argv nums matrix vector result results "
    "input output buffer tuple dict table string char chars node nodes list row rows cell cells".split()
)
_INTERVAL_WORDS = {"interval", "range", "ranges", "between", "domain", "scale", "bounds", "over", "within"}


# ---------------------------------------------------------------- small helpers

def _fold(value: str) -> str:
    """Lower case, no accents, no punctuation. Used only to compare names."""
    text = unicodedata.normalize("NFKD", value)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = re.sub(r"['’.]", "", text)
    return re.sub(r"[^\w]+", " ", text).strip()


def _mask(text: str, pattern: "re.Pattern[str]") -> str:
    """Blanks the matches and keeps every offset."""
    return pattern.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


_FENCE = re.compile(r"```.{0,20000}?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`\n]{1,300}`")


def _lines(text: str) -> List[Tuple[int, str]]:
    out, pos = [], 0
    for line in text.splitlines(keepends=True):
        out.append((pos, line.rstrip("\r\n")))
        pos += len(line)
    return out


# ---------------------------------------------------------------- reference list

def find_reference_section(text: str) -> Optional[Tuple[int, int, int, str]]:
    """Returns (heading start, content start, end, heading) of the last list that has content."""
    lines = _lines(text)
    # Walk back from the end, so a "References" line in a table of contents loses to the real list.
    end, has_content = len(text), False
    for i in range(len(lines) - 1, -1, -1):
        pos, line = lines[i]
        stripped = line.strip()
        short = len(stripped) <= 60
        heading = _HEADING.match(stripped) if short else None
        if heading and has_content:
            return pos, lines[i + 1][0], end, heading.group(1).lower()
        inline = None if heading else _INLINE_HEADING.match(line[:60])
        if inline:
            return pos, pos + inline.end(), end, inline.group(1).lower()
        if len(stripped) <= 90 and _SECTION_END.match(stripped):
            end, has_content = pos, False
        elif stripped and not heading:
            has_content = True
    return None


_BRACKET_MARK = re.compile(r"^\s{0,12}\[(\d{1,3})\]\s*")
_NUMBER_MARK = re.compile(r"^\s{0,12}(\d{1,3})[.)]\s+(?=\S)")
_BULLET_MARK = re.compile(r"^\s{0,12}[•▪●*\-–]\s+(?=\S)")
_ENTRY_START = re.compile(
    rf"^(?:(?:{_PARTICLE}[ ]){{0,3}}{_WORD}(?:[ ]{_WORD}){{0,2}},[ ]{_U}(?:\.|{_L}{{1,20}}[.,]|{_L}{{1,20}}[ ])"
    rf"|(?:{_U}\.[ -]?){{1,4}}{_WORD}|-{{3}}\.|—{{1,3}}\.)"
)


def _split_entries(section: str) -> List[Tuple[Optional[int], str]]:
    """Splits the list into (number, raw entry). Joins hanging-indent and wrapped lines."""
    lines = [line for _, line in _lines(section)]
    content = [line for line in lines if line.strip()]
    if not content:
        return []

    marker = next((m for m in (_BRACKET_MARK, _NUMBER_MARK, _BULLET_MARK) if m.match(content[0])), None)
    if marker:
        entries: List[List[Any]] = []
        previous = None
        for line in content:
            m = marker.match(line)
            number = int(m.group(1)) if m and marker is not _BULLET_MARK else None
            # A wrapped line can start with "12. ". Only the next numbers in sequence start an entry.
            if m and marker is _NUMBER_MARK and previous is not None and not previous < number <= previous + 3:
                m = None
            if m or not entries:
                entries.append([number, [line]])
                previous = number if number is not None else previous
            else:
                entries[-1][1].append(line)
        return [(n, _join(parts)) for n, parts in entries]

    blocks: List[List[str]] = [[]]
    for line in lines:
        if line.strip():
            blocks[-1].append(line.expandtabs(4))
        elif blocks[-1]:
            blocks.append([])
    entries_out: List[Tuple[Optional[int], str]] = []
    for block in (b for b in blocks if b):
        indents = [len(line) - len(line.lstrip()) for line in block]
        base = indents[0]
        hanging = any(i > base for i in indents[1:])
        current = [block[0]]
        has_year = re.search(_YEAR, block[0]) is not None
        for line, indent in zip(block[1:], indents[1:]):
            if hanging:
                starts = indent <= base
            else:
                tail = current[-1].rstrip()
                closed = tail.endswith((".", ")", "/")) or tail[-1:].isdigit() or "http" in tail[-90:] or "doi" in tail[-90:].lower()
                starts = closed and (
                    _ENTRY_START.match(line.strip()) is not None
                    or (has_year and line.strip()[:1].isupper() and re.search(rf"\({_YEAR}[a-z]?\)", line) is not None)
                )
            if starts:
                entries_out.append((None, _join(current)))
                current, has_year = [line], False
            else:
                current.append(line)
            has_year = has_year or re.search(_YEAR, line) is not None
        entries_out.append((None, _join(current)))
    return entries_out


_WRAPPED_LINK = re.compile(r"(?:https?://|doi|10\.\d{4})\S{0,200}[/\-._]$", re.IGNORECASE)


def _join(parts: List[str]) -> str:
    out: List[str] = []
    for part in (p.strip() for p in parts):
        # A link that wraps at a slash or hyphen continues without a space.
        if out and not _WRAPPED_LINK.search(out[-1][-240:]):
            out.append(" ")
        out.append(part)
    return re.sub(r"\s+", " ", "".join(out)).strip()


_PAREN_YEAR = re.compile(
    rf"\(\s?(?:c\.\s?)?(?:({_YEAR})([a-z])?|({_NO_DATE}))(?:[,/–\-][^()]{{0,30}})?\)", re.IGNORECASE
)
_URL = re.compile(r"(?:https?://|www\.)\S{1,500}", re.IGNORECASE)
_DOI_HINT = re.compile(r"(?:\bdoi\s?:\s?(?:https?://(?:dx\.)?doi\.org/)?|(?:https?://)?(?:dx\.)?doi\.org/)(\S{0,300})", re.IGNORECASE)
_DOI_VALID = re.compile(r"^10\.\d{4,9}/[^\s\"<>]{1,280}$")
_QUOTED = re.compile(r"[\"“][^\"“”]{3,400}[\"”]")


def _first_break(text: str) -> int:
    """Position of the first sentence break that is not an initial or a short form."""
    for m in re.finditer(r"\.\s", text[:2000]):
        word = re.search(r"(\S{1,20})$", text[: m.start()][-20:])
        token = word.group(1).strip("(,") if word else ""
        if len(token) == 1 or token.lower() in {"al", "jr", "sr", "dr", "st", "ed", "eds"} or re.fullmatch(rf"(?:{_U}\.){{1,5}}{_U}", token):
            continue
        return m.start()
    return len(text)


def _names_only(text: str) -> bool:
    words = re.findall(r"[^\s,]+", text)
    return bool(words) and all(w[:1].isupper() or w.lower() in _CONNECTORS for w in words)


_SURNAME = rf"(?:{_PARTICLE}[ ]){{0,3}}{_WORD}(?:[ ]{_WORD}){{0,2}}"
_FORWARD = rf"((?:{_U}\.[ \-]?){{1,4}})((?:{_PARTICLE}[ ]){{0,3}}{_WORD})"
_FORWARD_LIST = re.compile(rf"(?:{_FORWARD}(?:,[ ]and[ ]|,[ ]&[ ]|,[ ]|[ ]and[ ]|[ ]&[ ])?){{1,30}}")

_INVERTED = rf"{_SURNAME},[ ]?(?:{_U}\.[ \-]?){{1,4}}"
_INVERTED_LIST = re.compile(rf"{_INVERTED}(?:,?[ ]?(?:&[ ]|and[ ])?{_INVERTED}){{0,30}}")


def _parse_authors(lead: str) -> Tuple[List[str], List[str], bool]:
    """Returns (folded surnames, first author initials, is organisation)."""
    lead = lead.strip(" .,;:")[:1500]
    if not lead:
        return [], [], False
    # IEEE order: J. A. Smith, B. Jones
    if re.match(_FORWARD, lead):
        found = re.findall(_FORWARD, lead)
        return [_fold(n) for _, n in found], re.findall(_U, found[0][0]), False
    # Inverted order: Smith, J. A. or Smith, John
    first = re.match(rf"({_SURNAME}),[ ]?({_U})(\.|{_L}|$)", lead)
    if first:
        names = [_fold(first.group(1))]
        for m in re.finditer(rf"(?:,[ ]?|&[ ]|\band[ ])(?:&[ ]|and[ ])?({_SURNAME}),[ ]?{_U}(?:\.|$)", lead[first.end():]):
            names.append(_fold(m.group(1)))
        if len(names) == 1:
            last = re.search(rf"(?:\band|&)[ ](?:{_WORD}[ ]|{_U}\.[ ]?){{1,3}}({_WORD})$", lead[-200:])
            if last:
                names.append(_fold(last.group(1)))
        if re.search(r"\bet al\b", lead):
            names += ["", ""]
        return names, [first.group(2)], False
    # Vancouver order: Smith JA, Jones B
    if re.match(rf"{_SURNAME}[ ][A-Z]{{1,3}}(?:,|$)", lead):
        found = re.findall(rf"(?:^|, )({_SURNAME})[ ]([A-Z]{{1,3}})(?=,|$)", lead)
        if found:
            return [_fold(n) for n, _ in found], list(found[0][1]), False
    return [_fold(re.sub(r"\([^()]{0,40}\)", "", lead))], [], True


def _parse_reference(index: int, number: Optional[int], raw: str, previous: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    marker = _BULLET_MARK if number is None else _BRACKET_MARK if raw.lstrip().startswith("[") else _NUMBER_MARK
    body = marker.sub("", raw, count=1)[:4000]
    issues: List[str] = []

    dois = []
    for m in _DOI_HINT.finditer(body):
        doi = m.group(1).rstrip(".,;)]")
        if _DOI_VALID.match(doi):
            dois.append(doi.lower())
        else:
            issues.append("malformed DOI")
            break
    plain = _URL.sub(" ", _DOI_HINT.sub(" ", body))
    plain = re.sub(r"\b(?:accessed|retrieved)\b(?: on)?[ ][^.]{0,40}", " ", plain, flags=re.IGNORECASE)

    year = suffix = ""
    paren = _PAREN_YEAR.search(plain)
    quoted = _QUOTED.search(plain)
    bare = re.search(rf"\b({_YEAR})([a-z])?\b", plain[:200])
    if paren and paren.start() <= 300:
        year, suffix = (paren.group(1) or "n.d."), (paren.group(2) or "").lower()
        lead, rest = plain[: paren.start()], plain[paren.end():]
        if quoted and quoted.start() < paren.start():
            lead, rest = plain[: quoted.start()], plain[quoted.start():]
        elif not _names_only(lead) and len(lead) > 60:
            cut = _first_break(lead)
            lead, rest = lead[:cut], lead[cut:] + " " + rest
    elif bare and not quoted and _names_only(plain[: bare.start()]) and re.search(rf"{_U}\.", plain[: bare.start()]) \
            and re.search(rf"{_L}{{3}}", plain[bare.end():]):
        year, suffix = bare.group(1), bare.group(2) or ""
        lead, rest = plain[: bare.start()], plain[bare.end():]
    else:
        limit = date.today().year + 1
        no_ranges = re.sub(r"\b\d{1,5}\s?[–\-]\s?\d{1,5}\b", " ", plain)
        years = [(y, s) for y, s in re.findall(rf"\b({_YEAR})([a-z])?\b", no_ranges) if int(y) <= limit]
        if years:
            year, suffix = years[-1]
        elif re.search(rf"\b{_NO_DATE}", plain, re.IGNORECASE):
            year = "n.d."
        names = None if quoted else _FORWARD_LIST.match(plain) or _INVERTED_LIST.match(plain)
        cut = quoted.start() if quoted else names.end() if names else _first_break(plain)
        lead, rest = plain[:cut], plain[cut:]
    if not year:
        issues.append("missing year")

    if previous and re.match(r"^(?:-{3}|—{1,3})", lead.strip()):
        authors, initials, org = previous["_authors"], previous["_initials"], previous["_org"]
        label = previous["_label"]
    else:
        authors, initials, org = _parse_authors(lead)
        label = _label(lead, org)

    title = re.sub(rf"\b(?:vol|pp|no|issue|{_YEAR})\b\.?", " ", rest, flags=re.IGNORECASE)
    if not _QUOTED.search(rest) and len(re.findall(rf"{_L}{{3,}}", title)) < 2:
        issues.append("missing title")

    key = f"[{number}]" if number is not None else (f"{label}, {year}{suffix}" if year else label or f"entry {index}")
    return {
        "index": index, "raw": raw, "key": key, "cited": False, "issues": issues,
        "_number": number, "_authors": authors, "_initials": initials, "_org": org, "_label": label,
        "_year": year, "_suffix": suffix, "_dois": dois, "_text": _fold(body), "_title": _fold(rest)[:80],
        "_acronyms": _acronyms(lead) if org else set(),
    }


def _label(lead: str, org: bool) -> str:
    lead = lead.strip(" .,;:")
    if org:
        return re.sub(r"\s?\([^()]{0,40}\)", "", lead)[:80].strip()
    forward = re.match(_FORWARD, lead)
    if forward:
        return forward.group(2)
    m = re.match(rf"({_SURNAME}),", lead) or re.match(rf"({_SURNAME})[ ][A-Z]{{1,3}}\b", lead)
    return m.group(1) if m else lead[:60]


def _acronyms(name: str) -> Set[str]:
    out = {_fold(a) for a in re.findall(r"\(([A-Z][A-Za-z&]{1,9})\)", name)}
    words = [w for w in re.findall(rf"{_L}+", re.sub(r"\([^()]{0,40}\)", " ", name)) if w[0].isupper()]
    if len(words) > 1:
        out.add("".join(w[0] for w in words).lower())
    return out


def _flag_duplicates(references: List[Dict[str, Any]]) -> None:
    seen: Dict[str, int] = {}
    for ref in references:
        marks = [f"text:{ref['_text']}"] + [f"doi:{d}" for d in ref["_dois"]]
        if ref["_authors"] and ref["_title"]:
            marks.append(f"work:{ref['_authors'][0]}|{ref['_year']}{ref['_suffix']}|{ref['_title']}")
        first = next((seen[m] for m in marks if m in seen), None)
        if first is not None:
            ref["issues"].append(f"duplicate of entry {first}")
        for m in marks:
            seen.setdefault(m, ref["index"])


# ---------------------------------------------------------------- in-text citations

class _Cite:
    __slots__ = ("kind", "start", "end", "authors", "initials", "et_al", "years", "numbers", "strong", "label")

    def __init__(self, kind: str, start: int, end: int, **fields: Any):
        self.kind, self.start, self.end = kind, start, end
        self.authors: List[str] = fields.get("authors", [])
        self.initials: List[str] = fields.get("initials", [])
        self.et_al: bool = fields.get("et_al", False)
        self.years: List[Tuple[str, str]] = fields.get("years", [])
        self.numbers: List[int] = fields.get("numbers", [])
        self.strong: bool = fields.get("strong", True)
        self.label: str = fields.get("label", "")


def _read_authors(text: str) -> Optional[Dict[str, Any]]:
    """Reads "Smith", "Smith & Jones", "Smith et al." or an organisation name."""
    text = text.strip(" ,")
    if not text or len(text) > 150 or any(c.isdigit() for c in text):
        return None
    et_al = re.search(r",?\s+et\s+al\.?$", text)
    core = text[: et_al.start()] if et_al else text
    words = core.split()
    if not words or not all(w[:1].isupper() or w.lower().strip(",") in _CONNECTORS for w in words):
        return None
    if words[0].lower() in {"and", "&", "et", "al"} or words[-1].lower() in {"and", "&", "of", "the", "for"}:
        return None
    if _fold(words[0]) in _NOT_AUTHORS or not any(w[:1].isupper() for w in words):
        return None
    people = [p.strip(" ,") for p in re.split(r",\s*(?:&|and)\s+|\s+(?:&|and)\s+|,\s+", core) if p.strip(" ,")]
    people = [p for p in people if not re.fullmatch(rf"(?:{_U}\.[ ]?){{1,4}}", p)]
    if not people:
        return None
    first_initials = re.match(rf"((?:{_U}\.[ ]?){{1,3}})(?=\S)", people[0])
    names = [_fold(re.sub(rf"^(?:{_U}\.[ ]?){{1,3}}", "", p)) for p in people]
    return {
        "authors": [n for n in names if n], "et_al": bool(et_al), "label": text,
        "initials": re.findall(_U, first_initials.group(1)) if first_initials else [],
        "simple": len(people) > 1 or bool(et_al) or words[0].lower() in _CONNECTORS
        or len(words) - len(re.findall(rf"{_U}\.", core)) == 1,
    }


_PREFIX = re.compile(
    r"^(?:for (?:a )?(?:review|example|instance),?\s|see(?: also)?,?\s|e\.g\.,?\s|i\.e\.,?\s|cf\.\s|also\s|but see\s|compare\s)",
    re.IGNORECASE,
)
_PART_YEAR = re.compile(rf"(,?)\s*(?:\b({_YEAR})([a-z])?(?!\w)|\b({_NO_DATE}))")
_MORE_YEARS = re.compile(rf"^\s?,\s?(?:({_YEAR})([a-z])?|([a-z]))(?![\w.])")
_LOCATOR = re.compile(
    r"^\s?[,:]\s?(?:pp?\.|para(?:s|graph)?\.?|ch(?:ap(?:ter)?)?\.?|sec(?:tion)?\.?|vol\.?|fig(?:ure)?\.?|table|\d|§|"
    r"emphasis|italics|my |our |original|translat)",
    re.IGNORECASE,
)
_PAREN = re.compile(r"\(([^()]{2,300})\)")


def _parse_part(part: str) -> Optional[Dict[str, Any]]:
    """Reads one author-date part, such as "Smith & Jones, 2020a, p. 4"."""
    m = _PART_YEAR.search(part)
    if not m:
        return None
    who = _read_authors(part[: m.start()])
    if not who:
        return None
    years = [(m.group(2) or "n.d.", (m.group(3) or "").lower())]
    tail = part[m.end():]
    while len(years) <= 20:
        more = _MORE_YEARS.match(tail)
        if not more:
            break
        years.append((more.group(1) or years[-1][0], (more.group(2) or more.group(3) or "").lower()))
        tail = tail[more.end():]
    if tail.strip() and not _LOCATOR.match(tail):
        return None
    # "(Smith 2020)" is valid Harvard style. "(World Cup 2014)" is not a citation, so it needs a listed source.
    return {**who, "years": years, "strong": bool(m.group(1)) or who["simple"]}


_MLA_PART = re.compile(r"^(.{2,100}?),?\s(\d{1,4})(?:\s?[–\-]\s?\d{1,4})?(?:,\s?\d{1,4}(?:[–\-]\d{1,4})?){0,4}$")


def _parenthetical(body: str) -> List[_Cite]:
    cites: List[_Cite] = []
    for m in _PAREN.finditer(body):
        content = m.group(1)
        pieces, pos = [], m.start(1)
        for piece in content.split(";"):
            pieces.append((pos, piece))
            pos += len(piece) + 1
        for start, piece in pieces:
            cited_in = re.search(r"\b(?:as )?cited in\s", piece)
            offset = cited_in.end() if cited_in else 0
            offset += len(piece[offset:]) - len(piece[offset:].lstrip())
            prefix = _PREFIX.match(piece[offset:])
            if prefix:
                offset += prefix.end()
            part = piece[offset:].rstrip()
            span = (m.start(), m.end()) if len(pieces) == 1 else (start + offset, start + offset + len(part))
            # APA gives a short name at the first use: "(World Health Organization [WHO], 2021)".
            flat = re.sub(r"\s\[[A-Z]{2,10}\](?=,)", "", re.sub(r"\s+", " ", part)).strip()
            parsed = _parse_part(flat)
            if parsed:
                parsed.pop("simple")
                cites.append(_Cite("author-date", *span, **parsed))
                continue
            mla = _MLA_PART.match(flat)
            who = _read_authors(mla.group(1)) if mla else None
            if who and who.pop("simple"):
                follows = body[m.end(): m.end() + 2].lstrip()
                cites.append(_Cite("mla", *span, **who, strong=not follows or follows[0] in ".,;:?!"))
    return cites


_NARRATIVE_YEAR = re.compile(
    rf"\(\s?(?:({_YEAR})([a-z])?|({_NO_DATE}))((?:\s?,\s?{_YEAR}[a-z]?){{0,6}})"
    rf"(?:\s?[,:]\s?(?:pp?\.|para\.?|ch\.?)[^()]{{0,40}})?\s?\)"
)
_LIST_BEFORE = re.compile(rf"({_NAME}(?:,\s{{1,3}}{_NAME}){{0,6}},?\s{{1,3}}(?:and|&)\s{{1,3}}{_NAME})(?:['’]s?)?\s{{1,3}}$")
_ETAL_BEFORE = re.compile(rf"({_NAME}(?:,\s{{1,3}}{_NAME}){{0,3}},?\s{{1,3}}et\s{{1,3}}al\.?)(?:['’]s?)?\s{{1,3}}$")
_RUN_BEFORE = re.compile(
    rf"((?:{_PARTICLE}[ ]){{0,3}}{_WORD}(?:[ ](?:(?:of|for|the|and|on)[ ]){{0,2}}{_WORD}){{0,7}})\s{{1,3}}$"
)


def _narrative(body: str, matcher: "_Matcher") -> List[_Cite]:
    cites: List[_Cite] = []
    for m in _NARRATIVE_YEAR.finditer(body):
        if body[max(0, m.start() - 2): m.start()].strip()[-1:] in set("()[]{},;:!?0123456789"):
            continue
        # Names do not hold brackets or semicolons, so the look-back can stop there.
        low = max(m.start() - 160, 0, *(body.rfind(c, max(0, m.start() - 160), m.start()) + 1 for c in "()[];:"))
        window = body[low: m.start()]
        # Start on a word, so a cut window does not turn "McSmith" into "Smith".
        if low and body[low - 1].isalnum():
            skip = re.match(r"\w*", window).end()
            low, window = low + skip, window[skip:]
        years = [(m.group(1) or "n.d.", m.group(2) or "")] + re.findall(rf"({_YEAR})([a-z]?)", m.group(4) or "")
        hit, weak = None, False
        if re.search(r"\bet\s+al", window[-14:]):
            hit = _ETAL_BEFORE.search(window)
        elif "&" in window or " and " in window or "\nand " in window or " and\n" in window:
            hit = _LIST_BEFORE.search(window)
        if not hit:
            hit, weak = _RUN_BEFORE.search(window), True
        if not hit:
            continue
        name, start = hit.group(1), low + hit.start(1)
        while True:  # Drop sentence starters: "However, Smith and Jones (2020)".
            head = re.match(r"(\S{1,40})\s{1,3}", name)
            if not head or _fold(head.group(1)) not in _STARTERS:
                break
            name, start = name[head.end():], start + head.end()
        name = re.sub(r"['’]s?$", "", name)
        who = _read_authors(re.sub(r"\s+", " ", name))
        if not who or _fold(name) in _STARTERS:
            continue
        who.pop("simple")
        cite = _Cite("author-date", start, m.end(), **who, years=years)
        if weak and not matcher.lists(cite):
            # The run can hold extra words: "In Practice Smith (2020)". Try shorter tails that are listed.
            for cut in re.finditer(r"\s{1,3}", name):
                shorter = _read_authors(name[cut.end():])
                if not shorter:
                    continue
                shorter.pop("simple")
                trial = _Cite("author-date", start + cut.end(), m.end(), **shorter, years=years)
                if matcher.lists(trial):
                    cite = trial
                    break
            else:
                # A capitalised word before a year can be a film, a place or an event.
                near = body[m.end(): m.end() + 30] + " | " + body[max(0, start - 40): start]
                cite.strong = " " not in name and _REPORTING.search(near) is not None
        cites.append(cite)
    return cites


_NUMERIC = re.compile(
    r"\[(\d{1,3}(?:\s?[–—,;\-]\s?\d{1,3}){0,30})(?:,\s?(?:pp?\.|sec\.|ch\.|fig\.|eq\.|table|theorem)[^\[\]\n]{1,30})?\]"
    r"(?:\s?[–—\-]\s?\[(\d{1,3})\])?",
    re.IGNORECASE,
)


def _numeric(body: str, known: Set[int]) -> List[_Cite]:
    cites: List[_Cite] = []
    for m in _NUMERIC.finditer(body):
        numbers = _expand(m.group(1), m.group(2))
        if numbers and _is_numeric_citation(body, m, numbers, known):
            cites.append(_Cite("numeric", m.start(), m.end(), numbers=list(dict.fromkeys(numbers))))
    return cites


def _expand(inside: str, last: Optional[str]) -> List[int]:
    """Reads "1, 3-5" and "[1]-[3]". Returns an empty list when it is not a citation."""
    numbers: List[int] = []
    for piece in re.split(r"\s?[,;]\s?", inside):
        ends = [int(n) for n in re.split(r"\s?[–—\-]\s?", piece)]
        if len(ends) > 2 or 0 in ends or ends[-1] < ends[0] or ends[-1] - ends[0] > 100:
            return []
        numbers.extend(range(ends[0], ends[-1] + 1))
    if last:
        if len(numbers) != 1 or not numbers[0] < int(last) <= numbers[0] + 100:
            return []
        numbers = list(range(numbers[0], int(last) + 1))
    return numbers


def _is_numeric_citation(body: str, m: "re.Match[str]", numbers: List[int], known: Set[int]) -> bool:
    """Separates citations from array access, list literals and intervals."""
    before = body[max(0, m.start() - 60): m.start()].rsplit("\n", 1)[-1]
    after = body[m.end(): m.end() + 3]
    if re.match(r"\s?(?:=|\+=|\+\+|\[\D|\(\S|\.[a-z_])", after):
        return False
    last = before[-1:]
    if last == "]":
        # "[1][2]" is common in numeric styles. "a[1][2]" is array access.
        return re.search(r"(?:^|[\s.,;(])(?:\[\d{1,3}\]){1,8}$", before) is not None
    if last.isalnum() or last == "_":
        word = re.search(rf"(?:^|[\s(\"“])({_L}{{4,40}})$", before)
        return bool(
            word and (word.group(1).islower() or word.group(1).istitle())
            and word.group(1).lower() not in _CODE_NAMES and set(numbers) <= known
        )
    if last in {")", '"', "'", "”"}:
        return set(numbers) <= known and not re.search(r"\w\([^()]*\)$", before)
    stripped = before.rstrip()
    if stripped[-1:] in set("=([{+*/<>|") and stripped:
        return stripped[-1] == "(" and not re.search(r"\w\($", stripped)
    if stripped.endswith("return"):
        return False
    if len(numbers) > 1 and set(re.findall(r"[a-z]+", stripped.lower())[-3:]) & _INTERVAL_WORDS:
        return False
    return True


# ---------------------------------------------------------------- matching

def _same_name(cited: str, listed: str) -> bool:
    return bool(cited) and bool(listed) and (
        cited == listed or cited.endswith(" " + listed) or listed.endswith(" " + cited)
    )


class _Matcher:
    """Finds the references that fit a citation. Looks up by author, and remembers each answer."""

    def __init__(self, references: List[Dict[str, Any]]):
        self._organisations = [r for r in references if r["_org"] and r["_authors"]]
        self._people: Dict[str, List[Dict[str, Any]]] = {}
        self._answers: Dict[Tuple[str, Optional[str], str], List[Dict[str, Any]]] = {}
        for ref in references:
            if ref["_authors"] and not ref["_org"]:
                self._people.setdefault(ref["_authors"][0].split(" ")[-1], []).append(ref)

    def find(self, cite: _Cite, year: Optional[str], suffix: str) -> List[Dict[str, Any]]:
        """Returns the best matches only. A year of None matches any year."""
        if not cite.authors:
            return []
        key = (cite.label, year, suffix)
        if key not in self._answers:
            self._answers[key] = self._search(cite, year, suffix)
        return self._answers[key]

    def _search(self, cite: _Cite, year: Optional[str], suffix: str) -> List[Dict[str, Any]]:
        def right_year(ref: Dict[str, Any]) -> bool:
            return year is None or (ref["_year"] == year and (not suffix or ref["_suffix"] == suffix))

        whole = _fold(cite.label).removeprefix("the ")
        named = [
            r for r in self._organisations
            if right_year(r) and (whole in r["_acronyms"] or whole == r["_authors"][0].removeprefix("the "))
        ]
        if named:
            return named
        found = []
        for ref in self._people.get(cite.authors[0].split(" ")[-1], []):
            listed = ref["_authors"]
            if not right_year(ref) or not _same_name(cite.authors[0], listed[0]):
                continue
            if len(cite.authors) > 1 and len(listed) > 1 and listed[1] and not _same_name(cite.authors[1], listed[1]):
                continue
            if cite.initials and ref["_initials"] and cite.initials[0] != ref["_initials"][0]:
                continue
            exact = len(listed) >= 3 if cite.et_al else len(listed) == len(cite.authors)
            found.append((exact, ref))
        exact_only = [ref for exact, ref in found if exact]
        return exact_only or [ref for _, ref in found]

    def lists(self, cite: _Cite) -> bool:
        return any(self.find(cite, y, s) for y, s in cite.years)

    def near_miss(self, cite: _Cite, year: str, suffix: str) -> Optional[str]:
        if suffix and self.find(cite, year, ""):
            return f"The list has this author and {year}, but not {year}{suffix}."
        other = sorted({r["_year"] + r["_suffix"] for r in self.find(cite, None, "") if r["_year"]})
        return f"The list has this author with {', '.join(other[:4])}, not {year}{suffix}." if other else None


# ---------------------------------------------------------------- public API

def analyze_citations(text: str) -> Dict[str, Any]:
    """Checks citations against the reference list. Offsets refer to the text as given."""
    clean = _mask(_mask(text, _FENCE), _INLINE_CODE)
    section = find_reference_section(clean)
    references: List[Dict[str, Any]] = []
    body, heading = clean, ""
    if section:
        start, content, end, heading = section
        body = clean[:start] + re.sub(r"[^\n]", " ", clean[start:end]) + clean[end:]
        for number, raw in _split_entries(text[content:end]):
            references.append(_parse_reference(len(references) + 1, number, raw, references[-1] if references else None))
        _flag_duplicates(references)

    by_number: Dict[int, Dict[str, Any]] = {}
    for ref in references:
        if ref["_number"] is not None:
            by_number.setdefault(ref["_number"], ref)
    matcher = _Matcher(references)
    author_cites = _parenthetical(body) + _narrative(body, matcher)
    if not by_number and references and not any(c.kind == "author-date" and c.strong for c in author_cites):
        by_number = {ref["index"]: ref for ref in references}  # An unnumbered list is numbered by its order.

    in_text: List[Dict[str, Any]] = []
    kinds: Dict[str, int] = {}
    missing: Set[str] = set()
    taken = 0
    for cite in sorted(author_cites + _numeric(body, set(by_number)), key=lambda c: (c.start, -c.end)):
        if cite.start < taken:
            continue
        note = None
        if cite.kind == "numeric":
            keys = [f"[{n}]" for n in cite.numbers]
            hits = [[by_number[n]] if n in by_number else [] for n in cite.numbers]
        elif cite.kind == "mla":
            found = matcher.find(cite, None, "")
            # "(Python 3)" looks like "(Smith 45)". Without a listed source it needs more evidence.
            if not found and (heading != "works cited" if references else not cite.strong):
                continue
            keys, hits = [cite.label], [found]
        else:
            keys = [f"{cite.label}, {y}{s}" for y, s in cite.years]
            hits = [matcher.find(cite, y, s) for y, s in cite.years]
            if not any(hits) and not cite.strong:
                continue
            for (y, s), hit in zip(cite.years, hits):
                note = note or (None if hit else matcher.near_miss(cite, y, s))
        for hit in hits:
            for ref in hit:
                ref["cited"] = True
        if any(len(hit) > 1 for hit in hits):
            note = note or "More than one entry in the list fits this citation."
        lost = [k for k, hit in zip(keys, hits) if not hit]
        missing.update(_fold(k) for k in lost)
        item: Dict[str, Any] = {
            "raw": text[cite.start: cite.end], "key": "; ".join(keys),
            "start_char": cite.start, "end_char": cite.end, "matched": not lost,
        }
        if lost and len(keys) > 1:
            item["missing_keys"] = lost
        if note:
            item["note"] = note
        in_text.append(item)
        kinds[cite.kind] = kinds.get(cite.kind, 0) + 1
        taken = cite.end

    matched = sum(1 for c in in_text if c["matched"])
    cited = sum(1 for r in references if r["cited"])
    total = len(in_text) + len(references)
    return {
        "style": _style(kinds, references, heading),
        "references": [{k: v for k, v in ref.items() if not k.startswith("_")} for ref in references],
        "in_text": in_text,
        "summary": {
            "references": len(references),
            "citations": len(in_text),
            "orphan_references": len(references) - cited,
            "missing_references": len(missing),
            "score": round(100.0 * (matched + cited) / total, 1) if total else None,
        },
        "notes": _notes(section, references, in_text),
    }


def _style(kinds: Dict[str, int], references: List[Dict[str, Any]], heading: str) -> str:
    """APA here means any author-date style. Harvard and Chicago author-date look the same in the text."""
    names = {"author-date": "APA", "numeric": "IEEE", "mla": "MLA"}
    total = sum(kinds.values())
    if total:
        major = [k for k, n in kinds.items() if n / total >= 0.2]
        return names[major[0]] if len(major) == 1 else "mixed"
    if not references:
        return "unknown"
    if sum(1 for r in references if r["_number"] is not None) * 2 > len(references):
        return "IEEE"
    if heading == "works cited":
        return "MLA"
    return "APA" if sum(1 for r in references if _PAREN_YEAR.search(r["raw"])) * 2 > len(references) else "unknown"


def _notes(section: Any, references: List[Any], in_text: List[Any]) -> List[str]:
    notes = ["Rule-based check. It compares patterns and does not confirm that a source exists or supports the claim."]
    if not references and not in_text:
        notes.append("No citations and no reference list were found.")
    elif not section:
        notes.append("No reference list heading was found.")
    else:
        notes.append("Score is the share of citations with a listed source and of listed sources that are cited.")
    return notes
