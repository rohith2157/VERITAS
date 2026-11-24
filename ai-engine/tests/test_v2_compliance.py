"""
Tests for the citation check, OCR capture, UGC 2018 levels, DPDP check, and the style route.
The rule under test everywhere: return null or an error, never a sample value.
"""

import base64
import io
import json
import os
import sys
import time
import types

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

from core import compliance_dpdp, ocr_capture
from core.citations import analyze_citations
from core.compliance_ugc import apply_ugc_exclusions, classify_ugc_2018_level, similarity_against_source
from core.vector_index import IVFFlatIndexSDMA
from main import app

client = TestClient(app)


# ==================== CITATIONS ====================

def check(text):
    """Runs the check and proves the offset rules for every result."""
    result = analyze_citations(text)
    last_end = 0
    for cite in result["in_text"]:
        assert text[cite["start_char"]:cite["end_char"]] == cite["raw"]
        assert cite["start_char"] >= last_end, "citation spans must not overlap"
        last_end = cite["end_char"]
    assert [r["index"] for r in result["references"]] == list(range(1, len(result["references"]) + 1))
    return result


def keys(result, matched=None):
    return [c["key"] for c in result["in_text"] if matched is None or c["matched"] is matched]


APA_LIST = """

References

Lamport, L. (1998). The part-time parliament. ACM Transactions on Computer Systems,
    16(2), 133-169. https://doi.org/10.1145/279227.279229
Ongaro, D., & Ousterhout, J. (2014). In search of an understandable consensus algorithm.
    USENIX ATC, 305-319.
Lee, A., Kim, B., & Park, C. (2019). Three authors and one paper. Journal of Tests.
"""


def test_apa_parenthetical_group_narrative_and_et_al():
    r = check("Consensus is hard (Lamport, 1998; Ongaro & Ousterhout, 2014, p. 4). Lee et al. (2019) agree. "
              "Ongaro and Ousterhout (2014) explain why." + APA_LIST)
    assert r["style"] == "APA"
    assert keys(r) == ["Lamport, 1998", "Ongaro & Ousterhout, 2014", "Lee et al., 2019", "Ongaro and Ousterhout, 2014"]
    assert r["summary"] == {
        "references": 3, "citations": 4, "orphan_references": 0, "missing_references": 0, "score": 100.0,
    }
    assert all(ref["issues"] == [] and ref["cited"] for ref in r["references"])


def test_hanging_indent_entries_are_joined():
    refs = check("Text." + APA_LIST)["references"]
    assert len(refs) == 3
    assert refs[1]["raw"].endswith("consensus algorithm. USENIX ATC, 305-319.")


def test_wrapped_entries_without_indent_are_joined():
    refs = check("""Text (Smith, 2001).

Bibliography
Smith, J. (2001). A long title that wraps to the next line
and continues here. Journal of Lines, 4, 1-9.
Brown, K. (2003). Another title. Science Press.
""")["references"]
    assert [r["key"] for r in refs] == ["Smith, 2001", "Brown, 2003"]
    assert "and continues here" in refs[0]["raw"]


def test_missing_and_orphan_are_reported_both_ways():
    r = check("One claim (Nobody, 2001). Another (Lamport, 1998)." + APA_LIST)
    assert keys(r, matched=False) == ["Nobody, 2001"]
    assert [ref["key"] for ref in r["references"] if not ref["cited"]] == ["Ongaro, 2014", "Lee, 2019"]
    assert r["summary"]["missing_references"] == 1
    assert r["summary"]["orphan_references"] == 2
    assert r["summary"]["score"] == 40.0  # (1 matched + 1 cited) of (2 citations + 3 references)


def test_wrong_year_is_not_a_match_and_names_the_listed_year():
    r = check("A claim (Lamport, 2001)." + APA_LIST)
    assert r["in_text"][0]["matched"] is False
    assert "1998" in r["in_text"][0]["note"]


SMITHS = """

References

Smith, J., & Jones, B. (2020a). First joint work. Journal of Tests.

Smith, J., & Jones, B. (2020b). Second joint work. Journal of Tests.

Smith, J., & Lee, C. (2020). A work with another partner. Journal of Tests.
"""


def test_letter_suffixes_and_second_author_select_the_right_entry():
    r = check("See (Smith & Jones, 2020b) and (Smith & Lee, 2020)." + SMITHS)
    assert [ref["cited"] for ref in r["references"]] == [False, True, True]
    assert all(c["matched"] for c in r["in_text"])


def test_years_that_share_an_author_are_split():
    r = check("See (Smith & Jones, 2020a, 2020b)." + SMITHS)
    assert keys(r) == ["Smith & Jones, 2020a; Smith & Jones, 2020b"]
    assert [ref["cited"] for ref in r["references"]] == [True, True, False]


def test_missing_letter_is_reported_as_ambiguous():
    r = check("See (Smith & Jones, 2020)." + SMITHS)
    assert "More than one entry" in r["in_text"][0]["note"]


def test_two_authors_with_the_same_year_stay_apart():
    r = check("Both agree (Adams, 2015; Baker, 2015). Clark (2015) argues against it.\n\nReferences\n\n"
              "Adams, A. (2015). First title here. Press.\n\nBaker, B. (2015). Second title here. Press.\n")
    assert keys(r, matched=True) == ["Adams, 2015", "Baker, 2015"]
    assert keys(r, matched=False) == ["Clark, 2015"]


@pytest.mark.parametrize("text", [
    "The event took place later (in 2019) than planned.",
    "The film Titanic (1997) won awards.",
    "It changed (May 2020) and again (Spring, 2021).",
    "The final (World Cup 2014) was in Rio.",
    "The population grew (2010) and fell (2011-2015).",
    "See (Figure 3), (Table 2), (Section 4), and (Python 3).",
    "Set a[1] = 5 and b[2][3] = arr[1]; then call f(x)[1].",
    "x = [1, 2, 3]\nreturn [1]\nfoo([1, 2])",
    "Values in the interval [1, 5] and the range [0, 1].",
    "```\nSmith (2020) shows [1]\n```",
    "Use `data[1]` or `(Smith, 2020)` in the template.",
    "This is (a very ordinary) sentence with (some) brackets.",
])
def test_text_that_is_not_a_citation(text):
    r = check(text)
    assert r["in_text"] == []
    assert r["summary"]["score"] is None


def test_code_arrays_stay_out_when_the_text_uses_numeric_citations():
    r = check("Raft [1] sets a[1] and data[1] before arr[2]. It is safe[2].\n\nReferences\n"
              "[1] D. Ongaro, \"A paper about consensus,\" in Proc. ATC, 2014.\n"
              "[2] L. Lamport, \"The part-time parliament,\" ACM TOCS, 1998.\n")
    assert [c["raw"] for c in r["in_text"]] == ["[1]", "[2]"]


IEEE_LIST = """

REFERENCES
[1] D. Ongaro and J. Ousterhout, "In search of an understandable consensus algorithm," in Proc.
USENIX ATC, 2014, pp. 305-319.
[2] L. Lamport, "The part-time parliament," ACM Trans. Comput. Syst., vol. 16, pp. 133-169, 1998.
[3] L. Lamport, Specifying Systems. Addison-Wesley, 2002.
"""


def test_ieee_single_list_and_range():
    r = check("Raft [1] and others [1]-[3], then [2, 3] and [1–2]. One is lost [9]." + IEEE_LIST)
    assert r["style"] == "IEEE"
    assert keys(r) == ["[1]", "[1]; [2]; [3]", "[2]; [3]", "[1]; [2]", "[9]"]
    assert keys(r, matched=False) == ["[9]"]
    assert [ref["key"] for ref in r["references"]] == ["[1]", "[2]", "[3]"]
    assert all(ref["issues"] == [] for ref in r["references"])


def test_partly_missing_numeric_group_names_the_missing_number():
    cite = check("Claims [2, 7]." + IEEE_LIST)["in_text"][0]
    assert cite["matched"] is False
    assert cite["missing_keys"] == ["[7]"]


def test_numbered_list_with_dots_ignores_a_wrapped_number():
    refs = check("Text [1].\n\nReferences\n1. Smith J. A title about things. Nature, vol.\n12. London, 2001.\n"
                 "2. Brown K. Another title about things. Science, 2002.\n")["references"]
    assert [r["key"] for r in refs] == ["[1]", "[2]"]


def test_mla():
    r = check('"A quote" (Smith 45). More (Jones and Brown 12-14). Lost (Lee 9). See (Figure 3).\n\nWorks Cited\n\n'
              'Smith, John. The Long Road. Penguin, 2006.\n\n'
              'Jones, Mary, and Alan Brown. "An Article Title." Journal of Things, vol. 3, 2010, pp. 10-20.\n')
    assert r["style"] == "MLA"
    assert keys(r, matched=True) == ["Smith", "Jones and Brown"]
    assert keys(r, matched=False) == ["Lee"]


def test_organisation_acronym_accents_particles_and_no_date():
    r = check("Data (WHO, 2021), (World Health Organization [WHO], 2021), (García Márquez, 1967), van der Berg (2011) shows, and (Doe, n.d.).\n\nReferences\n\n"
              "World Health Organization. (2021). World health statistics.\n\n"
              "García Márquez, G. (1967). Cien años de soledad. Sudamericana.\n\n"
              "van der Berg, H. (2011). Dutch names in lists. Press.\n\nDoe, J. (n.d.). An undated web page.\n")
    assert all(c["matched"] for c in r["in_text"])
    assert r["summary"]["citations"] == 5 and r["summary"]["orphan_references"] == 0


def test_reference_issues():
    refs = check("""Text.

References

Smith, J. (2020). A complete work with a title. Press. https://doi.org/10.1000/abc.123

Brown, K. A work without any year. Press.

Clark, T. (2018).

Davis, P. (2019). A work with a bad link. Press. doi:11.99/bad

Smith, J. (2020). A complete work with a title. Press. https://doi.org/10.1000/abc.123
""")["references"]
    assert [r["issues"] for r in refs] == [
        [], ["missing year"], ["missing title"], ["malformed DOI"], ["duplicate of entry 1"],
    ]


def test_doi_that_wraps_over_two_lines_is_valid():
    refs = check("Text.\n\nReferences\nSmith, J. (2020). A title of a work. Press. https://doi.org/10.1000/\n    abc.123\n")["references"]
    assert refs[0]["issues"] == []


def test_word_references_in_prose_and_contents_is_not_the_list():
    r = check("Contents\nReferences\n\nBody text with references to Smith (2020) shows it.\n\nReferences\n"
              "Smith, J. (2020). The real entry here. Press.\n")
    assert len(r["references"]) == 1 and r["in_text"][0]["matched"]


def test_section_after_the_list_is_scanned_and_not_listed():
    r = check("Body.\n\nReferences\n\nSmith, J. (2020). The real entry here. Press.\n\nAppendix A\n\nMore text (Smith, 2020).\n")
    assert len(r["references"]) == 1 and r["in_text"][0]["matched"]


def test_windows_line_ends_keep_the_offsets():
    r = check(("A claim (Lamport, 1998)." + APA_LIST).replace("\n", "\r\n"))
    assert len(r["references"]) == 3 and r["in_text"][0]["matched"]


@pytest.mark.parametrize("text", ["", "   ", "Plain text with no sources."])
def test_empty_result_has_a_null_score(text):
    r = check(text)
    assert r["style"] == "unknown" and r["summary"]["score"] is None


@pytest.mark.parametrize("text", [
    "(" * 100_000, "[1," * 40_000, "(A, " * 30_000, "A. B. " * 20_000 + "(2020)", "Aa " * 40_000 + "(2020)",
    "References\n" + "Smith, J. " * 10_000, "References\n" + "A" * 100_000, "References\n" + "A. " * 30_000,
    "`" * 100_000, "References\n" * 10_000, "References:\n" + "10.1000/" * 10_000, "\"" * 100_000,
], ids=range(12))
def test_no_catastrophic_backtracking(text):
    start = time.perf_counter()
    analyze_citations(text)
    assert time.perf_counter() - start < 10


def test_citation_route_follows_the_contract():
    body = client.post("/api/v1/detect/citations", json={"text": "A claim (Lamport, 1998)." + APA_LIST}).json()
    assert set(body) >= {"style", "references", "in_text", "summary"}
    assert set(body["references"][0]) == {"index", "raw", "key", "cited", "issues"}
    assert set(body["in_text"][0]) >= {"raw", "key", "start_char", "end_char", "matched"}
    assert set(body["summary"]) == {"references", "citations", "orphan_references", "missing_references", "score"}
    assert client.post("/api/v1/detect/citations", json={}).status_code == 422


# ==================== OCR ====================

def png_bytes():
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, "PNG")
    return buffer.getvalue()


def pdf_bytes(text=None):
    """Builds a small one-page PDF, with or without a text layer."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode() if text else b""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += str(i).encode() + b" 0 obj\n" + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF"


def ocr(filename, content=None):
    payload = {"filename": filename}
    if content is not None:
        payload["base64_data"] = base64.b64encode(content).decode()
    return client.post("/api/v1/ocr/extract", json=payload)


@pytest.fixture
def no_engine(monkeypatch):
    monkeypatch.setitem(sys.modules, "pytesseract", None)


@pytest.fixture
def fake_engine(monkeypatch):
    """Stands in for tesseract. It reports words the way image_to_data does."""
    module = types.ModuleType("pytesseract")
    module.Output = types.SimpleNamespace(DICT="dict")
    module.get_tesseract_version = lambda: "5.0"
    module.image_to_data = lambda image, output_type, timeout: {
        "text": ["", "Hello", "world", "again"], "conf": ["-1", "90", "80", "70"],
        "block_num": [1, 1, 1, 1], "par_num": [1, 1, 1, 1], "line_num": [0, 1, 1, 2],
    }
    monkeypatch.setitem(sys.modules, "pytesseract", module)
    return module


def test_ocr_image_without_engine_is_501(no_engine):
    resp = ocr("scan.png", png_bytes())
    assert resp.status_code == 501
    assert "OCR engine" in resp.json()["detail"]


def test_ocr_with_missing_tesseract_program_is_501(fake_engine):
    def missing():
        raise RuntimeError("not found")
    fake_engine.get_tesseract_version = missing
    assert ocr("scan.png", png_bytes()).status_code == 501


def test_ocr_image_uses_engine_output(fake_engine):
    body = ocr("scan.png", png_bytes()).json()
    assert body["extracted_text"] == "Hello world\nagain"
    assert body["ocr_confidence"] == 80.0
    assert body["ocr_performed"] is True


def test_ocr_blank_image_has_null_confidence(fake_engine):
    fake_engine.image_to_data = lambda *a, **k: {
        "text": [""], "conf": ["-1"], "block_num": [1], "par_num": [1], "line_num": [1],
    }
    body = ocr("scan.png", png_bytes()).json()
    assert body["extracted_text"] == "" and body["ocr_confidence"] is None


def test_pdf_text_layer_needs_no_ocr(no_engine):
    body = ocr("essay.pdf", pdf_bytes("Real words from the file")).json()
    assert "Real words from the file" in body["extracted_text"]
    assert body["ocr_performed"] is False and body["ocr_confidence"] is None


def test_scanned_pdf_without_engine_is_501(no_engine):
    resp = ocr("scan.pdf", pdf_bytes())
    assert resp.status_code == 501
    assert "no text layer" in resp.json()["detail"]


def test_ocr_input_errors(fake_engine, monkeypatch):
    assert ocr("scan.png").status_code == 400
    assert ocr("scan.png", b"not an image").status_code == 400
    assert ocr("scan.pdf", b"not a pdf").status_code == 400
    assert ocr("notes.exe", b"MZ").status_code == 415
    bad = client.post("/api/v1/ocr/extract", json={"filename": "a.png", "base64_data": "***"})
    assert bad.status_code == 400
    monkeypatch.setattr(ocr_capture, "MAX_FILE_BYTES", 10)
    assert ocr("scan.png", png_bytes()).status_code == 413


def test_data_url_is_accepted(fake_engine):
    data = "data:image/png;base64," + base64.b64encode(png_bytes()).decode()
    assert client.post("/api/v1/ocr/extract", json={"filename": "a.png", "base64_data": data}).status_code == 200


# ==================== UGC 2018 ====================

@pytest.mark.parametrize("value,level", [
    (0, 0), (10, 0), (10.004, 1), (10.01, 1), (40, 1), (40.001, 2), (60, 2), (60.001, 3), (100, 3),
])
def test_ugc_boundaries(value, level):
    assert classify_ugc_2018_level(value)["ugc_level"] == f"Level {level}"


@pytest.mark.parametrize("value", [-1, 101, float("nan"), float("inf")])
def test_ugc_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        classify_ugc_2018_level(value)


def test_ugc_penalties_match_regulation_12():
    thesis = classify_ugc_2018_level(50, document_type="THESIS")
    assert "debarred" in thesis["penalty_in_regulation"] and "one year" in thesis["penalty_in_regulation"]
    paper = classify_ugc_2018_level(50, "FACULTY")["penalty_in_regulation"]
    assert "one annual increment" in paper and "two years" in paper
    worst = classify_ugc_2018_level(90, "RESEARCHER")["penalty_in_regulation"]
    assert "two successive annual increments" in worst and "three years" in worst


def test_ugc_does_not_apply_to_assignments():
    result = classify_ugc_2018_level(90, document_type="ASSIGNMENT")
    assert result["regulation_applies"] is False
    assert result["penalty_in_regulation"] is None
    assert "assignments" in result["scope_note"]


def ugc(**payload):
    return client.post("/api/v1/compliance/ugc-2018", json=payload)


def test_ugc_without_source_keeps_the_net_value_null():
    body = ugc(text='He said "a quoted sentence of some length" (Smith, 2020). More text.', raw_similarity=35).json()
    dossier = body["ugc_dossier"]
    assert dossier["forensic_metrics"]["gross_similarity_index"] == 35
    assert dossier["forensic_metrics"]["net_similarity_after_ugc_exclusions"] is None
    assert dossier["classification_basis"] == "raw"
    assert "raw similarity" in dossier["classification_note"]
    assert dossier["subject"]["name"] is None
    assert "makes no recommendation" in dossier["next_step"]


OWN = ("My own analysis looks at how small teams plan their weekly work and share the results with other groups. "
       "It uses notes from ten meetings and compares them with the final reports of each team. ")
QUOTE = ("the committee found that every department had stored its records in a different format and that no person "
         "could read all of them without a long and costly manual conversion of the older files")


def test_ugc_with_source_recomputes_after_exclusions():
    text = f'{OWN}As stated, "{QUOTE}" (Smith, 2020). {OWN}'
    body = ugc(text=text, source_text=QUOTE + ".", raw_similarity=99).json()
    comparison = body["source_comparison"]
    assert comparison["similarity_before_exclusions"] > 10
    assert comparison["similarity_after_exclusions"] == 0
    assert body["ugc_dossier"]["classification_basis"] == "after_exclusions"
    assert body["ugc_dossier"]["indicated_level"]["ugc_level"] == "Level 0"


def test_quote_without_a_citation_is_not_excluded():
    text = f'{OWN}As stated, "{QUOTE}" and so on. {OWN}'
    measured = similarity_against_source(text, QUOTE + ".")
    assert measured["before"] == measured["after"] > 10
    assert len(measured["exclusions"]["quotations_without_citation"]) == 1


def test_ugc_needs_a_similarity_or_a_source():
    assert ugc(text="Some text.").status_code == 422
    assert ugc(text="Some text.", raw_similarity=140).status_code == 422
    assert ugc(text="Some text.", raw_similarity=14, user_role="JUDGE").status_code == 422


def test_exclusions_keep_the_body_and_the_offsets():
    text = ("Preface\nThanks for reading this.\n\nIntroduction\nThis body has references to other work and machine "
            "learning.\n\nAcknowledgements\nI thank my friends.\n\nConclusion\nThe end.\n\nReferences\nSmith, J. (2020). Title of it.\n")
    result = apply_ugc_exclusions(text)
    assert len(result["filtered_text"]) == len(text)
    assert [s["type"] for s in result["excluded_segments"]] == ["PREFACE", "ACKNOWLEDGEMENTS", "REFERENCES"]
    assert "This body has references to other work" in result["filtered_text"]
    assert "The end." in result["filtered_text"]
    assert "Smith" not in result["filtered_text"]
    assert result["generic_terms_for_review"] == ["machine learning"]


# ==================== DPDP ====================

def consent(**payload):
    return client.post("/api/v1/compliance/dpdp-2023/verify", json=payload)


def test_dpdp_age_is_required():
    resp = consent(student_id="s-1")
    assert resp.status_code == 422
    assert "age" in resp.json()["detail"]
    assert consent(student_age=-4).status_code == 422


def test_dpdp_token_is_provided_and_not_verified():
    body = consent(student_id="s-2", student_age=15, parent_consent_token="secret-token-77").json()
    assert body["parental_consent_token_provided"] is True
    assert body["parental_consent_verified"] is False
    assert body["processing_permitted"] is False
    assert "secret-token-77" not in json.dumps(compliance_dpdp.global_dpdp_manager.consent_registry)
    assert "memory" in body["storage"]


def test_dpdp_adult_and_blank_token():
    adult = consent(student_id="s-3", student_age=18).json()
    assert adult["status"] == "PARENTAL_CONSENT_NOT_REQUIRED"
    assert adult["parental_consent_verified"] is None and adult["age_verified"] is False
    assert consent(student_age=17, parent_consent_token="  ").json()["status"] == "PARENTAL_CONSENT_REQUIRED"


def test_dpdp_without_student_id_stores_nothing():
    body = consent(student_age=20).json()
    assert body["record_stored"] is False and body["consent_record"] is None


def test_dpdp_makes_no_hosting_claim():
    assert not any(w in json.dumps(consent(student_age=20).json()).lower() for w in ("on_premise", "on-premise", "sovereignty"))


def test_erasure_removes_text_vector_and_cache():
    index = IVFFlatIndexSDMA(num_centroids=2, slab_capacity=4)
    manager = compliance_dpdp.DPDPComplianceManager(index)
    index.add_document("keep", "A text about rivers and mountains that stays.")
    index.add_document("gone", "A secret text about harbours that must leave.")
    result = manager.execute_right_to_erasure("s-1", "gone")
    assert result["status"] == "ERASED_FROM_INDEX"
    assert result["removed"]["index_entries"] == 1 and result["removed"]["cached_vectors"] == 1
    assert result["entries_still_present"] == 0
    assert "secret text" not in str([slab.vectors for slabs in index.inverted_lists.values() for slab in slabs])
    if index.faiss_index is not None:
        assert result["removed"]["faiss_vectors"] == 1 and index.faiss_index.ntotal == 1
    assert index.search("rivers and mountains", threshold=0)["matches"][0]["doc_id"] == "keep"


def test_erasure_of_an_unknown_document_claims_nothing():
    body = client.post("/api/v1/compliance/dpdp/erasure", json={"student_id": "s", "document_id": "never-indexed"}).json()
    assert body["status"] == "NOT_FOUND"
    assert body["tombstone_hash"] is None
    assert body["removed"] == {"index_entries": 0, "faiss_vectors": 0, "cached_vectors": 0}


# ==================== STYLE ROUTE ====================

PLAIN = "We ran the test. It was fine. The code is short. We like it. " * 8
DENSE = ("Notwithstanding considerable methodological disagreement, contemporary historians increasingly regard municipal "
         "archives as indispensable instruments, because fragmentary correspondence, taxation registers, and parish "
         "inventories illuminate economic relationships that official chronicles deliberately or accidentally concealed; "
         "moreover, comparative reconstruction demands patience, linguistic competence, and institutional cooperation "
         "across several jurisdictions, languages, and administrative traditions, none of which preserved records "
         "according to identical principles.")


def style(**payload):
    return client.post("/api/v1/forensics/stylometry", json=payload).json()


def test_style_values_come_from_the_text():
    plain, dense = style(text=PLAIN), style(text=DENSE)
    for name in ("yules_k", "ttr", "avg_sentence_length", "burstiness"):
        assert plain[name] is not None and dense[name] is not None
    assert plain["yules_k"] != dense["yules_k"]
    assert plain["ttr"] < dense["ttr"]
    assert plain["avg_sentence_length"] < dense["avg_sentence_length"]
    assert plain["yules_k"] == plain["stylometric_analysis"]["current_writeprint"]["yules_k"]


def test_style_without_samples_makes_no_comparison():
    body = style(text=PLAIN)
    assert body["author"] is None and body["anomaly_detected"] is None
    assert "no comparison" in body["verdict"]


def test_style_short_text_is_insufficient():
    body = style(text="Too short to measure.")
    assert body["status"] == "insufficient_text"
    assert body["yules_k"] is None and body["stylometric_analysis"] is None


def test_style_difference_is_neutral():
    body = style(text=DENSE, historical_submissions=[PLAIN, PLAIN])
    assert body["anomaly_detected"] is True and body["samples_used"] == 2
    assert body["verdict"] == "The style differs from the supplied samples."
    text = json.dumps(body).lower()
    assert not any(word in text for word in ("ghostwrit", "cheat", "contract", "arjun", "suspect"))
    assert style(text=PLAIN, historical_submissions=[PLAIN])["anomaly_detected"] is False


def test_style_short_samples_are_not_used():
    body = style(text=PLAIN, historical_submissions=["Tiny sample."])
    assert body["samples_used"] == 0 and body["anomaly_detected"] is None


# ==================== VECTOR SEARCH ====================

def test_vector_search_returns_no_sample_neighbours():
    body = client.post("/api/v1/vector/search", json={"query_text": "zxqv unmatched words", "threshold": 100}).json()
    assert body["matches"] == [] and body["nearest_neighbors"] == []
    assert client.post("/api/v1/vector/search", json={}).status_code == 422
