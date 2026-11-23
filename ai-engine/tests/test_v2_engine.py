"""
Tests for the Veritas v2 engine contract: aligned highlights, honest evidence,
transparent AI heuristics, true engine modes, code tokens, reports, and uploads.
"""

import io
import os
import sys
import time
import types
import zipfile

import numpy as np
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

import core.semantic_vector as semantic_vector
import core.similarity as similarity
import core.vector_index as vector_index
from core.ai_forensics import analyze_ai_writing, estimate_perplexity_proxy, split_sentences
from core.ast_code import compare_code_files
from core.code_tokens import normalize_code_tokens
from core.evasion import sanitize_and_audit, sanitize_with_offsets
from core.matrix import compute_cohort_matrix
from core.report import build_full_report, compute_readability, count_syllables
from core.similarity import compare_documents_1to1, generate_aligned_diff, merge_contiguous_spans
from core.stylometry import detect_stylometric_anomaly
from core.winnowing import generate_fingerprints
from main import app

client = TestClient(app)

EROSION = (
    "The quick survey of coastal erosion found that sediment loss accelerates after winter storms remove protective dunes."
)
BUDGET = (
    "Municipal budgets rarely include maintenance funds for seawalls until damage becomes visible to residents and insurers."
)
FILLER_A = " ".join(f"alpha{i}" for i in range(60))
FILLER_B = " ".join(f"beta{i}" for i in range(60))


def words_of(text):
    clean, _ = sanitize_and_audit(text)
    return clean.lower().replace(".", "").split()


# --- Similarity: spans, offsets, and limits ---


def test_reordered_passages_stay_separate_and_correspond():
    result = compare_documents_1to1(f"{EROSION} {BUDGET} {FILLER_A}", f"{BUDGET} {FILLER_B} {EROSION}")
    segments = result["matched_segments"]
    assert len(segments) == 2
    for seg in segments:
        assert words_of(seg["snippet_a"]) == words_of(seg["snippet_b"])
    assert {seg["snippet_a"].split()[0] for seg in segments} == {"The", "Municipal"}


def test_merge_needs_contiguity_in_both_documents():
    def match(a, b):
        return {"start_a": a, "end_a": a + 20, "start_b": b, "end_b": b + 20}

    assert len(merge_contiguous_spans([match(0, 0), match(25, 25)])) == 1
    assert len(merge_contiguous_spans([match(0, 500), match(25, 0)])) == 2
    assert len(merge_contiguous_spans([match(0, 0), match(25, 500)])) == 2
    assert merge_contiguous_spans([]) == []


def test_highlight_offsets_point_into_the_original_text():
    tampered = EROSION.replace("e", "e\u200b").replace("o", "\u043e")
    text_a = f"\ufeff\ufb01nal cafe\u0301 {tampered} {FILLER_A}"
    text_b = f"{FILLER_B} {EROSION}"
    result = compare_documents_1to1(text_a, text_b)
    assert len(result["matched_segments"]) == 1
    seg = result["matched_segments"][0]
    assert seg["snippet_a"] == text_a[seg["start_a"] : seg["end_a"]] == tampered.rstrip(".")
    assert seg["snippet_b"] == text_b[seg["start_b"] : seg["end_b"]] == EROSION.rstrip(".")


def test_offset_map_handles_escapes_and_composition():
    raw = "ab\\u0435 x cafe\u0301 \ufb01n"
    clean, _, offsets = sanitize_with_offsets(raw)
    assert clean == "abe x caf\u00e9 fin"
    at = clean.index("caf")
    assert raw[slice(*offsets.span(at, at + 4))] == "cafe\u0301"
    assert raw[slice(*offsets.span(0, 3))] == "ab\\u0435"


def test_native_cyrillic_text_is_not_flagged_as_substitution():
    russian = "Распределённые системы должны достигать согласия между узлами даже при сбоях сети"
    clean, audit = sanitize_and_audit(russian)
    assert audit["homoglyphs_detected_count"] == 0
    assert audit["threat_level"] == "CLEAN"
    assert compare_documents_1to1(russian, russian)["similarity_score"] == 100.0


def test_repeated_text_does_not_grow_quadratically():
    text = (EROSION + " ") * 400
    fps, _, _ = generate_fingerprints(text)
    pairs = similarity.pair_fingerprints(fps, fps)
    assert len(pairs) <= len(fps) * similarity.MAX_PAIRS_PER_FINGERPRINT
    result = compare_documents_1to1(text, text)
    assert result["similarity_score"] == 100.0
    assert result["total_matches_found"] == 1


@pytest.mark.parametrize("text_a, text_b", [("", ""), ("hello world", "goodbye world"), ("...", EROSION)])
def test_text_without_enough_words_gives_a_note(text_a, text_b):
    result = compare_documents_1to1(text_a, text_b)
    assert result["similarity_score"] == 0.0
    assert result["evidence"]["level"] == "insufficient"
    assert "not evidence of original work" in result["evidence"]["note"]


def test_short_text_uses_the_same_k_for_both_documents():
    result = compare_documents_1to1("sediment loss accelerates quickly", f"{FILLER_A} sediment loss accelerates quickly {FILLER_B}")
    assert result["similarity_score"] == 100.0
    assert result["evidence"]["level"] == "low"
    assert result["evidence"]["k_used"] == 4


def test_evidence_is_adequate_for_long_text_and_low_when_most_is_excluded():
    assert compare_documents_1to1(FILLER_A, FILLER_B)["evidence"]["level"] == "adequate"
    hidden = f"{FILLER_A}\nReferences\n{FILLER_B} {FILLER_B}"
    evidence = compare_documents_1to1(hidden, FILLER_B)["evidence"]
    assert evidence["level"] == "low"
    assert "exclusions removed" in evidence["note"]


def test_aligned_diff_is_bounded_and_has_no_none(monkeypatch):
    rng = np.random.default_rng(1)
    text_a, text_b = ("".join(chr(97 + c) for c in rng.integers(0, 26, 40000)) for _ in range(2))
    start = time.perf_counter()
    diff = generate_aligned_diff(text_a, text_b, timeout_seconds=0.2)
    assert time.perf_counter() - start < 20
    assert "".join(d.get("text", d.get("text_a", "")) for d in diff) == text_a

    class Broken:
        def __init__(self):
            raise RuntimeError("broken")

    monkeypatch.setattr(similarity.dmp_module, "diff_match_patch", Broken)
    assert generate_aligned_diff("same", "same") == [{"type": "match", "text": "same"}]
    assert generate_aligned_diff("a", "b") == [{"type": "modified", "text_a": "a", "text_b": "b"}]


def test_digest_depends_on_the_documents():
    first = compare_documents_1to1(FILLER_A, FILLER_B)["cryptographic_hash"]
    assert first == compare_documents_1to1(FILLER_A, FILLER_B)["cryptographic_hash"]
    assert first != compare_documents_1to1(FILLER_A, FILLER_B + " gamma")["cryptographic_hash"]


def test_matrix_reports_short_documents_and_unknown_order():
    result = compute_cohort_matrix(
        [
            {"id": "1", "name": "A", "text": EROSION},
            {"id": "2", "name": "B", "text": EROSION},
            {"id": "3", "name": "C", "text": "too short"},
        ]
    )
    assert [d["id"] for d in result["summary"]["low_evidence_documents"]] == ["3"]
    pair = result["collusion_pairs"][0]
    assert pair["earlier_author"] is None
    assert pair["time_delta_minutes"] is None


# --- AI writing heuristic ---

MACHINE_LIKE = "\n\n".join(
    f"Moreover, topic {i} plays a crucial role in modern life. Moreover, it is important to note that change {i} matters. "
    f"Additionally, leaders must adopt a holistic approach to item {i}. Furthermore, teams should foster a culture of trust {i}."
    for i in range(8)
)
PERSONAL = (
    "I didn't expect the lab to fail. We'd run the same titration four times on Tuesday, and each time the colour turned at "
    "about 23 ml, which looked fine until Priya checked the label on the bottle and saw that somebody had swapped it. So we "
    "went back to the start. My supervisor laughed! Then she made me write an error analysis, two pages, by hand, explaining "
    "why nobody on the bench had compared the numbers with the previous results, which were pinned to the wall above the sink."
)


def test_forensics_signals_are_transparent_and_add_up():
    result = analyze_ai_writing(MACHINE_LIKE)
    for signal in result["signals"]:
        assert {"name", "value", "weight", "direction", "explanation"} <= set(signal)
    measured = [s for s in result["signals"] if s["direction"] != "not_measured"]
    expected = 100 * sum(s["contribution"] for s in measured) / sum(s["weight"] for s in measured)
    assert result["ai_probability"] == pytest.approx(expected, abs=0.1)
    assert "not proof" in result["disclaimer"]
    assert result["ai_probability"] > analyze_ai_writing(PERSONAL)["ai_probability"] + 40


def test_forensics_confidence_follows_text_length():
    assert analyze_ai_writing(PERSONAL)["confidence"] == "low"
    assert analyze_ai_writing(PERSONAL * 3)["confidence"] == "medium"
    assert analyze_ai_writing(PERSONAL * 8)["confidence"] == "high"
    low = analyze_ai_writing(" ".join(MACHINE_LIKE.split()[:60]))
    assert low["confidence"] == "low"
    assert low["verdict"] != "HIGHLY_LIKELY_AI"


def test_sentence_scores_use_their_own_evidence():
    stock = "Moreover, it is important to note that this plays a crucial role."
    result = analyze_ai_writing(f"{PERSONAL} {stock}")
    by_sentence = {s["sentence"]: s for s in result["sentence_analysis"]}
    assert by_sentence[stock]["ai_probability"] >= 50
    assert any("Stock phrase" in e for e in by_sentence[stock]["evidence"])
    assert by_sentence["I didn't expect the lab to fail."]["ai_probability"] < 35


def test_sentence_offsets_survive_hidden_characters():
    text = PERSONAL.replace("lab", "l\u200bab")
    for record in analyze_ai_writing(text)["sentence_analysis"]:
        assert record["sentence"] == text[record["start_char"] : record["end_char"]]


def test_perplexity_proxy_is_length_normalized_and_labelled():
    assert estimate_perplexity_proxy("short text") is None
    varied = " ".join(f"{PERSONAL} {EROSION} {BUDGET}".split())
    assert estimate_perplexity_proxy(varied * 10) == pytest.approx(estimate_perplexity_proxy(varied * 2), abs=12)
    metrics = analyze_ai_writing(PERSONAL)["metrics"]
    assert metrics["perplexity_is_proxy"] is True
    assert "not language-model perplexity" in metrics["perplexity_note"]


def test_short_text_has_no_ai_score():
    result = analyze_ai_writing("One short line.")
    assert result["ai_probability"] is None
    assert result["verdict"] == "INSUFFICIENT_TEXT"
    assert result["metrics"]["total_sentences"] == 1


def test_sentence_split_ignores_abbreviations():
    assert split_sentences("Dr. Smith met J. Doe et al. in 1998. It was fine there, e.g. at noon.") == [
        "Dr. Smith met J. Doe et al. in 1998.",
        "It was fine there, e.g. at noon.",
    ]


def test_stylometry_without_baseline_claims_nothing():
    result = detect_stylometric_anomaly(PERSONAL)
    assert result["anomaly_type"] == "NO_BASELINE"
    assert result["anomaly_detected"] is False
    assert result["anomaly_confidence"] is None
    assert "yules_k" in result["current_writeprint"]


# --- Vector modes ---


@pytest.fixture
def clean_engine(monkeypatch):
    monkeypatch.delenv(semantic_vector.SBERT_ENV_VAR, raising=False)
    semantic_vector.reset_embedding_engine()
    yield monkeypatch
    semantic_vector.reset_embedding_engine()


def fake_sentence_transformers(monkeypatch, dimension=384, error=None):
    class FakeModel:
        def __init__(self, name):
            if error:
                raise error

        def get_sentence_embedding_dimension(self):
            return dimension

        def encode(self, text, normalize_embeddings):
            vec = np.zeros(dimension)
            vec[len(text) % dimension] = 1.0
            return vec

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=FakeModel))
    monkeypatch.setenv(semantic_vector.SBERT_ENV_VAR, "fake/model")


def test_default_mode_is_reported_as_hashing(clean_engine):
    status = semantic_vector.get_embedding_engine_status()
    assert status["engine_mode"] == "subword_hashing"
    assert status["neural_model_active"] is False
    assert "MiniLM" not in status["model_name"]
    result = semantic_vector.semantic_document_compare(f"{EROSION} {BUDGET}", EROSION)
    assert result["engine_mode"] == "subword_hashing"
    assert result["sentence_alignments"][0]["classification"] == "NEAR_IDENTICAL_WORDING"


def test_hashing_ranks_related_text_above_unrelated_text(clean_engine):
    embed, cosine = semantic_vector.generate_sentence_embedding, semantic_vector.compute_cosine_similarity
    base = embed("Consensus protocols help network nodes agree on shared values.")
    related = cosine(base, embed("Nodes in a network agree on a value with a consensus protocol."))
    # Both texts were in the same hardcoded topic list before, so they scored high
    same_topic = cosine(base, embed("Raft elects a leader by heartbeat timeout."))
    assert related > same_topic + 20
    assert same_topic < 25


def test_opt_in_model_is_used_and_reported(clean_engine):
    fake_sentence_transformers(clean_engine)
    assert semantic_vector.get_embedding_engine_status()["model_load_pending"] is True
    semantic_vector.generate_sentence_embedding("hello")
    status = semantic_vector.get_embedding_engine_status()
    assert (status["engine_mode"], status["model_name"]) == ("sentence_transformers", "fake/model")


@pytest.mark.parametrize("options", [{"error": OSError("no such model")}, {"dimension": 768}])
def test_failed_model_falls_back_with_a_reason(clean_engine, options):
    fake_sentence_transformers(clean_engine, **options)
    assert len(semantic_vector.generate_sentence_embedding("hello")) == 384
    status = semantic_vector.get_embedding_engine_status()
    assert status["engine_mode"] == "subword_hashing"
    assert status["fallback_reason"]


@pytest.mark.parametrize("use_faiss", [True, False])
def test_vector_search_names_its_backend_and_forgets_deleted_text(monkeypatch, use_faiss):
    if use_faiss and not vector_index.FAISS_AVAILABLE:
        pytest.skip("FAISS is not installed")
    monkeypatch.setattr(vector_index, "FAISS_AVAILABLE", use_faiss)
    index = vector_index.IVFFlatIndexSDMA(num_centroids=4, slab_capacity=2)
    for i in range(5):
        index.add_document(f"filler-{i}", f"unrelated entry number {i}")
    index.add_document("erosion", EROSION)
    index.add_document("erosion", EROSION)
    assert index.total_indexed_count == 6

    found = index.search(EROSION, n_probe=1)
    assert found["search_backend"] == ("faiss.IndexFlatIP" if use_faiss else "numpy")
    assert found["matches"][0]["doc_id"] == "erosion"
    assert found["matches"][0]["similarity_score"] >= 99.9

    index.delete_document("erosion")
    assert all(m["doc_id"] != "erosion" for m in index.search(EROSION, threshold=0)["matches"])
    stored = [item for slabs in index.inverted_lists.values() for slab in slabs for item in slab.vectors]
    assert all(EROSION[:50] not in str(meta) for _, _, meta in stored)


@pytest.mark.skipif(not vector_index.FAISS_AVAILABLE, reason="FAISS is not installed")
def test_loaded_index_can_be_searched(tmp_path):
    index = vector_index.IVFFlatIndexSDMA(institution_id="../odd name")
    index.add_document("keep", EROSION, {"course": "GEO1"})
    index.add_document("drop", BUDGET)
    index.delete_document("drop")
    path = index.save_index(str(tmp_path))
    assert os.path.dirname(path) == str(tmp_path)

    loaded = vector_index.IVFFlatIndexSDMA()
    assert loaded.load_index(path) is True
    assert loaded.total_indexed_count == 1
    match = loaded.search(EROSION)["matches"][0]
    assert (match["doc_id"], match["metadata"]["course"]) == ("keep", "GEO1")


# --- Code structure ---

JS_A = """// sum of even squares
function sumEven(values, limit) {
  let total = 0;
  for (const v of values) {
    if (v % 2 === 0 && total < limit) { total += v * v; }
  }
  console.log("total // not a comment", total);
  return total / values.length;
}
"""
JS_B = """const pattern = /ab+[/]c/g;
/* renamed and moved */
function addSquares(items, cap) {
  let acc = 0;
  for (const it of items) {
    if (it % 2 === 0 && acc < cap) { acc += it * it; }
  }
  console.log('acc', acc);
  return acc / items.length;
}
"""
JS_C = """class Queue {
  constructor() { this.items = []; }
  push(x) { this.items.push(x); }
  pop() { return this.items.shift(); }
  isEmpty() { return this.items.length === 0; }
}
module.exports = Queue;
"""
C_A = """#include <stdio.h>
/* bubble */
void sort(int *a, int n) {
  for (int i = 0; i < n; i++)
    for (int j = 0; j < n - i - 1; j++)
      if (a[j] > a[j + 1]) { int t = a[j]; a[j] = a[j + 1]; a[j + 1] = t; }
}
"""


def test_javascript_clone_is_found_by_tokens():
    result = compare_code_files(JS_A, JS_B, "javascript")
    assert result["analysis_method"] == "token_normalization"
    assert result["is_ast_based"] is False
    assert result["ast_equivalence_percentage"] is None
    assert result["structural_similarity"] >= 80
    # Winnowing samples the tokens, so a range can stop one line early
    first = result["matched_structures"][0]
    assert first["lines_a"] in ([2, 8], [2, 9])
    assert first["lines_b"][0] == 3


@pytest.mark.parametrize("lang", ["javascript", "typescript"])
def test_unrelated_javascript_is_not_a_clone(lang):
    result = compare_code_files(JS_A, JS_C, lang)
    assert result["is_code_clone"] is False
    assert "CLONE" not in result["structural_verdict"]


@pytest.mark.parametrize("lang", ["c", "cpp", "C++"])
def test_c_clone_with_renamed_variables(lang):
    renamed = C_A.replace("sort", "order").replace("bubble", "other").replace("int t", "int swap").replace("= t;", "= swap;")
    result = compare_code_files(C_A, renamed, lang)
    assert result["structural_similarity"] == 100.0
    assert result["variable_mappings"] == {"order": "sort", "swap": "t"}
    assert compare_code_files(C_A, "int main(void) { return 0; }", lang)["is_code_clone"] is False


def test_token_rules_for_strings_comments_and_regex():
    normalized, _ = normalize_code_tokens('x = "a // b"; // gone\ny = /[/"]+/g.test(x) / 2; z = `q ${x}`;', "javascript")
    assert normalized == "VAR_1 = STR ;\nVAR_2 = STR . ATTR_1 ( VAR_1 ) / 2 ; VAR_3 = STR ;"
    normalized, _ = normalize_code_tokens('auto s = R"x(a " // b)x"; int n = 1\'000;', "cpp")
    assert normalized == "auto VAR_1 = STR ; int VAR_2 = 1'000 ;"


@pytest.mark.parametrize(
    "lang, broken, valid",
    [("python", "def f(x:\n    return x", "def f(x):\n    return x"), ("java", "class A { int x = ; }", "class A { int x = 1; }")],
)
def test_parse_failure_is_reported(lang, broken, valid):
    result = compare_code_files(broken, valid, lang)
    assert result["analysis_method"] == "token_normalization"
    assert result["ast_equivalence_percentage"] is None
    assert "line 1" in result["parse_errors"]["doc_a"]
    assert result["parse_errors"]["doc_b"] is None
    assert any("did not parse" in w for w in result["warnings"])


def test_different_operators_are_not_identical():
    result = compare_code_files("def f(a, b):\n    return a + b", "def f(a, b):\n    return a - b", "python")
    assert result["structural_similarity"] < 100


def test_moved_python_functions_still_match():
    first = "def one(items):\n    total = 0\n    for item in items:\n        total += item * 2\n    return total\n"
    second = "def two(path):\n    with open(path) as handle:\n        rows = [r.strip() for r in handle if r]\n    return len(rows)\n"
    assert compare_code_files(first + second, second + first, "python")["structural_similarity"] >= 70


# --- Full report ---


def test_syllables_and_flesch():
    expected = {"cat": 1, "make": 1, "table": 2, "jumped": 1, "wanted": 2, "boxes": 2, "reading": 2, "university": 5}
    assert {w: count_syllables(w) for w in expected} == expected
    # Six one-syllable words in one sentence: 206.835 - 1.015 * 6 - 84.6
    easy = compute_readability("the cat sat on the mat".split(), 1)
    assert easy == {"fleschReadingEase": 116.1, "gradeLevel": 0.0, "label": "Very easy"}
    assert compute_readability(["mot"], 1, "fr")["fleschReadingEase"] is None


def test_full_report_contract():
    response = client.post("/api/v1/report/full", json={"text": PERSONAL + ' "A quoted passage."', "title": "Lab"})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"title", "stats", "readability", "evasion", "ai_forensics", "stylometry", "notes"}
    assert body["title"] == "Lab"
    assert set(body["stats"]) == {"words", "sentences", "characters", "readingMinutes"}
    assert set(body["readability"]) == {"fleschReadingEase", "gradeLevel", "label"}
    assert body["ai_forensics"]["disclaimer"]
    assert "yules_k" in body["stylometry"]
    assert all(isinstance(note, str) for note in body["notes"])


def test_full_report_edge_cases():
    assert client.post("/api/v1/report/full", json={"text": " \n "}).status_code == 422
    report = build_full_report("\u0928\u092e\u0938\u094d\u0924\u0947 \u0926\u0941\u0928\u093f\u092f\u093e")
    assert report["readability"]["gradeLevel"] is None
    notes = " ".join(build_full_report(f"{EROSION} {EROSION} c\u0430t \u200b")["notes"])
    assert "repeat an earlier sentence: 1." in notes
    assert "look like Latin letters: 1." in notes and "1 invisible character" in notes


# --- Uploads and request limits ---


def upload(name, content):
    return client.post("/api/v1/extract-text", files={"file": (name, content)})


def make_pdf():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def make_docx(document_xml):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


@pytest.mark.parametrize(
    "name, content, status",
    [
        ("big.txt", b"a" * (15 * 1024 * 1024 + 1), 413),
        ("photo.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(50), 415),
        ("data.bin", bytes(range(256)) * 10, 415),
        ("archive.zip", make_docx("x").replace(b"word/document.xml", b"word/other_xx.xml"), 415),
        ("old.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(100), 415),
        ("note.rtf", b"{\\rtf1 hello}", 415),
        ("broken.pdf", b"%PDF-1.7\nnot really a pdf", 422),
        ("fake.pdf", b"plain words", 422),
        ("broken.docx", b"PK\x03\x04 truncated", 422),
        ("bad_xml.docx", make_docx("<w:document>"), 422),
        ("dtd.docx", make_docx('<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'), 422),
        ("empty.txt", b"", 422),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_bad_uploads_give_clear_errors(name, content, status):
    response = upload(name, content)
    assert response.status_code == status
    assert isinstance(response.json()["detail"], str)


def test_pdf_without_text_layer_asks_for_ocr():
    response = upload("scan.pdf", make_pdf())
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == ""
    assert body["metadata"]["ocr_required"] is True
    assert "OCR" in body["metadata"]["warnings"][0]


def test_docx_and_text_uploads():
    document = f"<w:document {W}><w:body><w:p><w:r><w:t>One</w:t><w:tab/><w:t>two</w:t></w:r></w:p><w:p><w:r><w:t>Three</w:t></w:r></w:p></w:body></w:document>"
    body = upload("a.docx", make_docx(document)).json()
    assert body["text"] == "One\ttwo\n\nThree"
    assert body["metadata"]["file_type"] == "DOCX"
    assert upload("a.txt", "\ufeffcaf\u00e9".encode("utf-8")).json()["text"] == "caf\u00e9"
    assert upload("a.txt", "caf\u00e9 \u2019s".encode("cp1252")).json()["text"] == "caf\u00e9 \u2019s"
    assert upload("a.txt", "caf\u00e9".encode("utf-16")).json()["text"] == "caf\u00e9"


def test_upload_comparison_uses_the_same_rules():
    files = {"file_a": ("a.txt", EROSION.encode()), "file_b": ("b.txt", EROSION.encode())}
    assert client.post("/api/v1/compare/upload-one-to-one", files=files).json()["similarity_score"] == 100.0
    files["file_b"] = ("b.pdf", b"broken")
    assert client.post("/api/v1/compare/upload-one-to-one", files=files).status_code == 422


def test_request_limits():
    long_text = "a" * 500_001
    response = client.post("/api/v1/compare/one-to-one", json={"text_a": long_text, "text_b": "b"})
    assert response.status_code == 422
    assert len(response.content) < 1000  # The submitted text does not come back
    document = {"id": "1", "name": "n", "text": "t"}
    assert client.post("/api/v1/compare/many-to-many", json={"documents": [document] * 301}).status_code == 422
    big = {**document, "text": "a" * 400_000}
    assert client.post("/api/v1/compare/many-to-many", json={"documents": [big] * 16}).status_code == 422
    assert client.post("/api/v1/compare/one-to-one", json={"text_a": "a", "text_b": "b", "k": 0}).status_code == 422
    too_big = client.post("/api/v1/report/full", content=b"{}", headers={"content-length": str(64 * 1024 * 1024)})
    assert too_big.status_code == 413


def test_one_to_many_skips_the_diff_and_keeps_evidence(monkeypatch):
    monkeypatch.setattr(similarity, "generate_aligned_diff", lambda *a, **k: pytest.fail("The diff is not needed here"))
    query = {"id": "q", "name": "q", "text": EROSION}
    corpus = [{"id": "1", "name": "same", "text": EROSION}, {"id": "2", "name": "other", "text": BUDGET}]
    body = client.post("/api/v1/compare/one-to-many", json={"query_document": query, "corpus": corpus}).json()
    assert [m["target_id"] for m in body["top_matches"]] == ["1", "2"]
    assert body["top_matches"][0]["evidence"]["level"] == "low"


def test_internal_errors_do_not_leak(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("secret path C:/private")

    monkeypatch.setattr("routers.compare.analyze_ai_writing", fail)
    response = TestClient(app, raise_server_exceptions=False).post("/api/v1/detect/ai-forensics", json={"text": "x"})
    assert response.status_code == 500
    assert "secret" not in response.text


def test_default_path_does_not_import_torch():
    if "torch" in sys.modules:
        pytest.skip("Another test imported torch")
    client.post("/api/v1/report/full", json={"text": PERSONAL})
    assert "torch" not in sys.modules
