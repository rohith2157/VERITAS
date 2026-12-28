"""
Source Code Tokenizer
Splits source code into tokens and gives identifiers canonical names. It reads
JavaScript, TypeScript, C, and C++, and it is the fallback for Python and Java.

This is a tokenizer, not a parser. Known limits: code inside a JavaScript template
literal counts as one string, and C macros are not expanded.
"""

import re
from typing import Dict, List, NamedTuple, Tuple

LANGUAGE_ALIASES = {
    "python": "python", "py": "python",
    "java": "java",
    "javascript": "javascript", "js": "javascript", "jsx": "javascript", "node": "javascript",
    "typescript": "typescript", "ts": "typescript", "tsx": "typescript",
    "c": "c",
    "cpp": "cpp", "c++": "cpp", "cxx": "cpp", "cc": "cpp",
}

_C_KEYWORDS = """auto break case char const continue default do double else enum extern float for goto if inline
int long register restrict return short signed sizeof static struct switch typedef union unsigned void volatile
while bool true false NULL include define ifdef ifndef endif elif undef pragma size_t FILE main printf fprintf
sprintf scanf malloc calloc realloc free strlen strcmp strcpy strcat memcpy memset fopen fclose exit stdin stdout
stderr uint8_t uint16_t uint32_t uint64_t int8_t int16_t int32_t int64_t"""
_CPP_KEYWORDS = _C_KEYWORDS + """ alignas alignof and asm catch class concept consteval constexpr constinit
const_cast co_await co_return co_yield decltype delete dynamic_cast explicit export final friend mutable namespace
new noexcept not nullptr operator or override private protected public reinterpret_cast requires static_assert
static_cast template this thread_local throw try typeid typename using virtual wchar_t std cout cin cerr endl
string vector map set unordered_map unordered_set pair unique_ptr shared_ptr make_unique make_shared move"""
_JS_KEYWORDS = """async await break case catch class const continue debugger default delete do else export extends
false finally for from function get if import in instanceof let new null of return set static super switch this
throw true try typeof undefined var void while with yield NaN Infinity console Math JSON Object Array String Number
Boolean Map Set Promise Date RegExp Error Symbol require module exports window document process parseInt parseFloat
isNaN setTimeout setInterval arguments"""
_TS_KEYWORDS = _JS_KEYWORDS + """ abstract any as asserts bigint boolean declare enum implements infer interface is
keyof namespace never number object override private protected public readonly satisfies string symbol type unique
unknown Record Partial Readonly Pick Omit"""
_PYTHON_KEYWORDS = """False None True and as assert async await break class continue def del elif else except finally
for from global if import in is lambda match nonlocal not or pass raise return try while with yield self cls print
len range int str float bool list dict set tuple open sum min max sorted enumerate zip map filter isinstance super
type Exception ValueError TypeError KeyError"""
_JAVA_KEYWORDS = """abstract assert boolean break byte case catch char class const continue default do double else
enum extends final finally float for goto if implements import instanceof int interface long native new package
private protected public return short static strictfp super switch synchronized this throw throws transient try var
void volatile while true false null String System out println Integer Long Double Boolean Object List ArrayList Map
HashMap Set HashSet Override Exception Math"""

KEYWORDS = {
    "c": frozenset(_C_KEYWORDS.split()),
    "cpp": frozenset(_CPP_KEYWORDS.split()),
    "javascript": frozenset(_JS_KEYWORDS.split()),
    "typescript": frozenset(_TS_KEYWORDS.split()),
    "python": frozenset(_PYTHON_KEYWORDS.split()),
    "java": frozenset(_JAVA_KEYWORDS.split()),
}
KEYWORDS["generic"] = KEYWORDS["cpp"] | KEYWORDS["typescript"]

_C_COMMENT = r"//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)"
_DOUBLE = r'"(?:\\[\s\S]|[^"\\\n])*"?'
_SINGLE = r"'(?:\\[\s\S]|[^'\\\n])*'?"
_TEMPLATE = r"`(?:\\(?:[\s\S]|\Z)|[^`\\])*+(?:`|\Z)"
_CPP_RAW = r'\b(?:u8|u|U|L)?R"(?P<delim>[^()\\\s]{0,16})\([\s\S]*?(?:\)(?P=delim)"|\Z)'
_PYTHON_STRING = (
    r"(?:\b[rbfuRBFU]{1,2})?(?:'''[\s\S]*?(?:'''|\Z)" + r'|"""[\s\S]*?(?:"""|\Z)|' + _DOUBLE + "|" + _SINGLE + ")"
)
_NUMBER = r"(?:0[xXbBoO][\da-fA-F_']+|(?:\d[\d_]*(?:'\d+)*\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\w*"
_NAME = r"#?[^\W\d][\w$]*|\$[\w$]*"
_OPERATOR = (
    r">>>=|\.\.\.|===|!==|\*\*=|<<=|>>=|>>>|&&=|\|\|=|\?\?=|<=>|->\*|"
    r"=>|->|::|\+\+|--|&&|\|\||\?\?|\?\.|==|!=|<=|>=|\+=|-=|\*=|/=|%=|&=|\|=|\^=|:=|//|<<|>>|\*\*|[^\s\w]"
)
# Bounded lengths keep a bad file from causing long rescans
_JS_REGEX_RE = re.compile(r"/(?![/*])(?:\\[^\n]|\[(?:\\[^\n]|[^\]\\\n]){0,100}+\]|[^/\\\n\[]){1,500}+/[a-z]*")
# After one of these words a slash starts a regular expression, not a division
_REGEX_CONTEXT_WORDS = frozenset("return typeof case in of delete void throw new else do await yield".split())


def _build_scanner(language: str) -> "re.Pattern[str]":
    if language == "python":
        comment, string = r"#[^\n]*", _PYTHON_STRING
    elif language == "java":
        comment, string = _C_COMMENT, r'"""[\s\S]*?(?:"""|\Z)|' + _DOUBLE + "|" + _SINGLE
    elif language in ("c", "cpp"):
        comment, string = _C_COMMENT, (_CPP_RAW + "|" if language == "cpp" else "") + _DOUBLE + "|" + _SINGLE
    else:
        comment, string = _C_COMMENT, _DOUBLE + "|" + _SINGLE + "|" + _TEMPLATE
    # A Python "#" is a comment, and a C "#" starts a directive. Only JavaScript has #names.
    name = _NAME if language in ("javascript", "typescript") else _NAME.replace("#?", "", 1)
    return re.compile(
        rf"(?P<space>\s+)|(?P<comment>{comment})|(?P<string>{string})|(?P<number>{_NUMBER})"
        rf"|(?P<name>{name})|(?P<op>{_OPERATOR})|(?P<other>.)"
    )


_SCANNERS = {language: _build_scanner(language) for language in KEYWORDS}


class CodeToken(NamedTuple):
    kind: str  # string, number, name, or op
    text: str
    line: int


def canonical_language(lang: str) -> str:
    """Returns the internal language name, or "generic" for an unknown language."""
    return LANGUAGE_ALIASES.get((lang or "").strip().lower(), "generic")


def _scan(source: str, language: str) -> List[CodeToken]:
    scanner = _SCANNERS[language]
    has_regex_literals = language in ("javascript", "typescript")
    tokens: List[CodeToken] = []
    pos, line = 0, 1
    while pos < len(source):
        m = None
        if has_regex_literals and source[pos] == "/":
            previous = tokens[-1] if tokens else None
            starts_expression = (
                previous is None
                or (previous.kind == "op" and previous.text not in (")", "]", "}", "++", "--"))
                or (previous.kind == "name" and previous.text in _REGEX_CONTEXT_WORDS)
            )
            if starts_expression:
                m = _JS_REGEX_RE.match(source, pos)
        kind = "string"
        if m is None:
            m = scanner.match(source, pos)
            if m is None:  # Not reachable, because the last pattern takes any character
                break
            kind = m.lastgroup or "op"
        text = m.group(0)
        if kind not in ("space", "comment"):
            tokens.append(CodeToken("op" if kind == "other" else kind, text, line))
        line += text.count("\n")
        pos = m.end()
    return tokens


def _canonicalize(tokens: List[CodeToken], language: str) -> Tuple[List[CodeToken], Dict[str, Dict[str, str]]]:
    """Gives user-defined names canonical names, and replaces each string with STR."""
    keywords = KEYWORDS[language]
    maps: Dict[str, Dict[str, str]] = {"FUNC": {}, "CLASS": {}, "ATTR": {}, "VAR": {}}
    kind_of: Dict[str, str] = {}
    result = []
    for i, token in enumerate(tokens):
        text = token.text
        if token.kind == "string":
            text = "STR"
        elif token.kind == "name" and text not in keywords:
            before = tokens[i - 1].text if i else ""
            after = tokens[i + 1].text if i + 1 < len(tokens) else ""
            if before in (".", "->", "?."):
                kind = "ATTR"
            else:
                # The first use decides the kind, so one name always maps to one symbol
                if before in ("class", "struct", "interface", "enum", "new"):
                    first_kind = "CLASS"
                else:
                    first_kind = "FUNC" if after == "(" else "VAR"
                kind = kind_of.setdefault(text, first_kind)
            text = maps[kind].setdefault(text, f"{kind}_{len(maps[kind]) + 1}")
        result.append(token._replace(text=text))
    return result, maps


def tokenize_code(source: str, language: str, canonical_names: bool = False) -> List[CodeToken]:
    """
    Returns the code tokens with source line numbers, without comments. Set
    canonical_names to rename identifiers. Leave it off for normalized source.
    """
    tokens = _scan(source, language)
    return _canonicalize(tokens, language)[0] if canonical_names else tokens


def normalize_code_tokens(source: str, language: str) -> Tuple[str, Dict]:
    """Returns normalized code, with one source line on each line, and its name maps."""
    tokens, maps = _canonicalize(_scan(source, language), language)
    lines: List[List[str]] = []
    last_line = 0
    for token in tokens:
        if token.line != last_line:
            lines.append([])
            last_line = token.line
        lines[-1].append(token.text)
    return "\n".join(" ".join(parts) for parts in lines), {
        "success": True,
        "method": "token_normalization",
        "node_count": len(tokens),
        "variables_renamed": len(maps["VAR"]),
        "functions_renamed": len(maps["FUNC"]),
        "classes_renamed": len(maps["CLASS"]),
        "attributes_renamed": len(maps["ATTR"]),
        "var_map": maps["VAR"],
        "func_map": maps["FUNC"],
        "class_map": maps["CLASS"],
        "attr_map": maps["ATTR"],
    }
