"""
Code Structure Comparison
Compares source code after identifiers get canonical names, so that renamed
variables, moved functions, and changed comments do not hide shared structure.

- Python and Java: the source must parse. The method is "python_ast" or "java_ast".
- JavaScript, TypeScript, C, and C++: core.code_tokens reads the tokens. There is no
  syntax tree, and the method is "token_normalization".
- If Python or Java source does not parse, both files use the token method, and the
  result names the parse error.
"""

import ast
import builtins
import hashlib
import re
from typing import Dict, List, Tuple

from core.code_tokens import CodeToken, canonical_language, normalize_code_tokens, tokenize_code
from core.similarity import merge_contiguous_spans, pair_fingerprints
from core.winnowing import Fingerprint

BUILTIN_NAMES = set(dir(builtins))


def _describe_parse_error(error: Exception) -> str:
    """Gives a short parse error with its line. It never includes a stack trace."""
    if isinstance(error, SyntaxError):
        return f"{error.msg} (line {error.lineno})" if error.lineno else str(error.msg)
    position = getattr(getattr(error, "at", None), "position", None)
    text = getattr(error, "description", None) or f"The parser stopped ({type(error).__name__})"
    return f"{text} (line {position[0]})" if position else str(text)


def _token_fallback(source_code: str, language: str, error: Exception) -> Tuple[str, Dict]:
    """Normalizes by tokens when the source does not parse, and records the reason."""
    normalized, meta = normalize_code_tokens(source_code, language)
    return normalized, {**meta, "success": False, "fallback_used": True, "error": _describe_parse_error(error)}


class PythonAstNormalizer(ast.NodeTransformer):
    """
    Transforms a Python AST by replacing user-defined identifiers (variables, arguments,
    function names, class names) with canonical tokens (VAR_1, FUNC_1, CLASS_1)
    while stripping type annotations and docstrings.
    """

    def __init__(self):
        super().__init__()
        self.var_map: Dict[str, str] = {}
        self.func_map: Dict[str, str] = {}
        self.class_map: Dict[str, str] = {}
        self.attr_map: Dict[str, str] = {}
        self.var_counter = 0
        self.func_counter = 0
        self.class_counter = 0
        self.attr_counter = 0
        self.node_count = 0

    def visit(self, node):
        self.node_count += 1
        return super().visit(node)

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Load, ast.Del)):
            if node.id not in BUILTIN_NAMES and not node.id.startswith("__") and node.id not in ("self", "cls"):
                if node.id not in self.var_map:
                    self.var_counter += 1
                    self.var_map[node.id] = f"VAR_{self.var_counter}"
                node.id = self.var_map[node.id]
        return self.generic_visit(node)

    def visit_arg(self, node):
        if not node.arg.startswith("__") and node.arg not in ("self", "cls"):
            if node.arg not in self.var_map:
                self.var_counter += 1
                self.var_map[node.arg] = f"VAR_{self.var_counter}"
            node.arg = self.var_map[node.arg]
        node.annotation = None
        return self.generic_visit(node)

    def visit_FunctionDef(self, node):
        if not node.name.startswith("__"):
            if node.name not in self.func_map:
                self.func_counter += 1
                self.func_map[node.name] = f"FUNC_{self.func_counter}"
            node.name = self.func_map[node.name]
        node.returns = None
        return self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node):
        if not node.name.startswith("__"):
            if node.name not in self.func_map:
                self.func_counter += 1
                self.func_map[node.name] = f"FUNC_{self.func_counter}"
            node.name = self.func_map[node.name]
        node.returns = None
        return self.generic_visit(node)

    def visit_ClassDef(self, node):
        if not node.name.startswith("__"):
            if node.name not in self.class_map:
                self.class_counter += 1
                self.class_map[node.name] = f"CLASS_{self.class_counter}"
            node.name = self.class_map[node.name]
        return self.generic_visit(node)

    def visit_Attribute(self, node):
        if not node.attr.startswith("__"):
            if node.attr not in self.attr_map:
                self.attr_counter += 1
                self.attr_map[node.attr] = f"ATTR_{self.attr_counter}"
            node.attr = self.attr_map[node.attr]
        return self.generic_visit(node)

    def visit_AnnAssign(self, node):
        # Convert annotated assignment into a normal assignment
        if node.value is not None:
            new_node = ast.Assign(targets=[node.target], value=node.value)
            return self.visit(new_node)
        return None


def normalize_python_code(source_code: str) -> Tuple[str, Dict]:
    """
    Parses and normalizes Python source code using the AST.
    Strips docstrings, renames variables/functions, removes annotations,
    and returns canonical unparsed code.
    """
    try:
        tree = ast.parse(source_code)
        # Strip all docstrings from AST
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    node.body.pop(0)

        normalizer = PythonAstNormalizer()
        normalized_tree = normalizer.visit(tree)
        ast.fix_missing_locations(normalized_tree)
        normalized_code = ast.unparse(normalized_tree)

        return normalized_code, {
            "success": True,
            "node_count": normalizer.node_count,
            "variables_renamed": normalizer.var_counter,
            "functions_renamed": normalizer.func_counter,
            "classes_renamed": normalizer.class_counter,
            "attributes_renamed": normalizer.attr_counter,
            "var_map": normalizer.var_map,
            "func_map": normalizer.func_map,
            "class_map": normalizer.class_map,
            "attr_map": normalizer.attr_map,
        }
    except Exception as e:
        return _token_fallback(source_code, "python", e)


def normalize_java_code(source_code: str) -> Tuple[str, Dict]:
    """
    Parses and normalizes Java source code using javalang AST parser.
    Normalizes class declarations, method names, variable names, and control structures.
    """
    try:
        import javalang

        try:
            tree = javalang.parse.parse(source_code)
        except Exception as original_error:
            # Wrap snippet in class if it's a naked method or block
            wrapped = "public class __SnippetWrapper__ {\n" + source_code + "\n}"
            try:
                tree = javalang.parse.parse(wrapped)
            except Exception:
                raise original_error  # Its line number refers to the real source

        var_map, func_map, class_map = {}, {}, {}
        var_c, func_c, class_c = 0, 0, 0
        node_count = 0

        for path, node in tree:
            node_count += 1
            if isinstance(node, javalang.tree.ClassDeclaration):
                if node.name != "__SnippetWrapper__" and node.name not in class_map:
                    class_c += 1
                    class_map[node.name] = f"CLASS_{class_c}"
            elif isinstance(node, (javalang.tree.MethodDeclaration, javalang.tree.ConstructorDeclaration)):
                if node.name not in func_map:
                    func_c += 1
                    func_map[node.name] = f"FUNC_{func_c}"
            elif isinstance(node, (javalang.tree.FormalParameter, javalang.tree.VariableDeclarator)):
                if node.name not in var_map:
                    var_c += 1
                    var_map[node.name] = f"VAR_{var_c}"

        norm_tokens = []
        for tok in javalang.tokenizer.tokenize(source_code):
            val = tok.value
            if isinstance(tok, javalang.tokenizer.Identifier):
                if val in var_map:
                    val = var_map[val]
                elif val in func_map:
                    val = func_map[val]
                elif val in class_map:
                    val = class_map[val]
            norm_tokens.append(val)

        normalized_code = " ".join(norm_tokens)
        return normalized_code, {
            "success": True,
            "node_count": node_count,
            "variables_renamed": var_c,
            "functions_renamed": func_c,
            "classes_renamed": class_c,
            "var_map": var_map,
            "func_map": func_map,
            "class_map": class_map,
        }
    except Exception as e:
        return _token_fallback(source_code, "java", e)


# Structural fingerprints: tokens in each k-gram, and k-grams in each window
CODE_K = 10
CODE_W = 5
CLONE_THRESHOLD = 40.0
MIN_CODE_TOKENS = 30
MAX_MATCHED_STRUCTURES = 20

_CANONICAL_NAME_RE = re.compile(r"(VAR|FUNC|CLASS|ATTR)_\d+$")


def normalize_code(source_code: str, lang: str) -> Tuple[str, Dict]:
    """Normalizes source code with the best method for its language."""
    language = canonical_language(lang)
    if language == "python":
        return normalize_python_code(source_code)
    if language == "java":
        return normalize_java_code(source_code)
    return normalize_code_tokens(source_code, language)


def _structure_fingerprints(tokens: List[CodeToken]) -> List[Fingerprint]:
    """
    Winnows k-grams of normalized tokens. Canonical names get new numbers inside each
    k-gram, so an added variable or a moved function changes only the k-grams near it.
    The span of each fingerprint is a range of token positions.
    """
    k = min(CODE_K, len(tokens))
    if k == 0:
        return []
    names = [_CANONICAL_NAME_RE.match(t.text) for t in tokens]
    hashes = []
    for i in range(len(tokens) - k + 1):
        seen: Dict[str, str] = {}
        gram = []
        for j in range(i, i + k):
            text = tokens[j].text
            name = names[j]
            gram.append(seen.setdefault(text, f"{name.group(1)}#{len(seen)}") if name else text)
        hashes.append(int.from_bytes(hashlib.md5("\x00".join(gram).encode("utf-8", "replace")).digest()[:8], "big"))

    window = CODE_W if len(hashes) > CODE_W else 1
    chosen: List[int] = []
    for i in range(len(hashes) - window + 1):
        best = min(range(i, i + window), key=lambda p: (hashes[p], -p))
        if not chosen or chosen[-1] != best:
            chosen.append(best)
    return [Fingerprint(hashes[p], p, p + k, p, p + k - 1) for p in chosen]


def _matched_structures(source_a: str, source_b: str, language: str) -> List[Dict]:
    """Finds the matching line ranges in the two source files, longest first."""
    tokens_a = tokenize_code(source_a, language, canonical_names=True)
    tokens_b = tokenize_code(source_b, language, canonical_names=True)
    pairs = pair_fingerprints(_structure_fingerprints(tokens_a), _structure_fingerprints(tokens_b))
    segments = merge_contiguous_spans(pairs, max_gap=3)
    segments.sort(key=lambda s: s["start_a"] - s["end_a"])
    return [
        {
            "lines_a": [tokens_a[s["start_a"]].line, tokens_a[s["end_a"] - 1].line],
            "lines_b": [tokens_b[s["start_b"]].line, tokens_b[s["end_b"] - 1].line],
            "token_count": s["end_a"] - s["start_a"],
        }
        for s in segments[:MAX_MATCHED_STRUCTURES]
    ]


def _name_mappings(meta_a: Dict, meta_b: Dict) -> Dict[str, str]:
    """Maps a renamed identifier of code B to the identifier of A in the same place."""
    mappings: Dict[str, str] = {}
    for key in ("var_map", "func_map"):
        names_a = {canonical: name for name, canonical in meta_a.get(key, {}).items()}
        for name, canonical in meta_b.get(key, {}).items():
            if names_a.get(canonical, name) != name:
                mappings[name] = names_a[canonical]
    return mappings


def compare_code_files(code_a: str, code_b: str, lang: str = "python") -> Dict:
    """
    Compares the structure of two source files. `structural_similarity` is the larger
    of the two containment values. `ast_equivalence_percentage` is null unless both
    files parsed into a syntax tree.
    """
    language = canonical_language(lang)
    norm_a, meta_a = normalize_code(code_a, language)
    norm_b, meta_b = normalize_code(code_b, language)
    warnings = []
    parse_errors = {"doc_a": meta_a.get("error"), "doc_b": meta_b.get("error")}

    if language in ("python", "java"):
        method = f"{language}_ast"
        failed = [name for name, meta in (("A", meta_a), ("B", meta_b)) if not meta["success"]]
        if failed:
            # Both files must use the same method, or the score has no meaning
            method = "token_normalization"
            norm_a, tokens_meta_a = normalize_code_tokens(code_a, language)
            norm_b, tokens_meta_b = normalize_code_tokens(code_b, language)
            meta_a = {**tokens_meta_a, "success": meta_a["success"], "error": parse_errors["doc_a"]}
            meta_b = {**tokens_meta_b, "success": meta_b["success"], "error": parse_errors["doc_b"]}
            warnings.append(
                f"Code {' and '.join(failed)} did not parse as {language}. "
                "Both files were compared by tokens, not by syntax tree."
            )
    else:
        method = "token_normalization"
        if language == "generic":
            warnings.append(f"There are no specific rules for '{lang}'. General C-style token rules were used.")

    # The normalized text uses the same token rules for each language
    tokens_a = tokenize_code(norm_a, language)
    tokens_b = tokenize_code(norm_b, language)
    hashes_a = {fp.hash_val for fp in _structure_fingerprints(tokens_a)}
    hashes_b = {fp.hash_val for fp in _structure_fingerprints(tokens_b)}
    common = hashes_a & hashes_b

    identical = bool(tokens_a) and [t.text for t in tokens_a] == [t.text for t in tokens_b]
    if identical:
        a_in_b = b_in_a = jaccard = 100.0
    else:
        a_in_b = len(common) / len(hashes_a) * 100 if hashes_a else 0.0
        b_in_a = len(common) / len(hashes_b) * 100 if hashes_b else 0.0
        jaccard = len(common) / len(hashes_a | hashes_b) * 100 if common else 0.0
    similarity = round(max(a_in_b, b_in_a), 2)

    shortest = min(len(tokens_a), len(tokens_b))
    if shortest < MIN_CODE_TOKENS:
        warnings.append(
            f"The shorter file has only {shortest} code tokens. Short code often matches by chance, "
            "and a low score is not evidence of original work."
        )

    if identical:
        verdict = "IDENTICAL CODE CLONE DETECTED (same structure after names are normalized)"
    elif similarity >= 85.0:
        verdict = "NEAR-IDENTICAL CODE CLONE DETECTED"
    elif similarity >= CLONE_THRESHOLD:
        verdict = "PARTIAL STRUCTURAL CODE CLONE DETECTED"
    else:
        verdict = "LOW STRUCTURAL OVERLAP"

    is_ast_based = method.endswith("_ast")
    return {
        "status": "success",
        "language": lang,
        "analysis_method": method,
        "is_ast_based": is_ast_based,
        "parse_errors": parse_errors,
        "warnings": warnings,
        "structural_similarity": similarity,
        "containment_a_in_b": round(a_in_b, 2),
        "containment_b_in_a": round(b_in_a, 2),
        "jaccard_similarity": round(jaccard, 2),
        "ast_equivalence_percentage": similarity if is_ast_based else None,
        # CodeBERT does not run. This key repeats the structural score for old callers.
        "codebert_semantic_similarity": similarity,
        "codebert_active": False,
        "is_code_clone": similarity >= CLONE_THRESHOLD,
        "ast_nodes_count": max(meta_a["node_count"], meta_b["node_count"]),
        "matched_structures": _matched_structures(code_a, code_b, language) if common else [],
        "variable_mappings": _name_mappings(meta_a, meta_b),
        "structural_verdict": verdict,
        "normalized_code_a": norm_a,
        "normalized_code_b": norm_b,
        "meta": {"doc_a": meta_a, "doc_b": meta_b},
    }
