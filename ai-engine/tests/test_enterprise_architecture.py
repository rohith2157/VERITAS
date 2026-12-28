"""
Comprehensive Test Suite for Veritas Enterprise Architecture Guide Implementations:
1. Text vectors and cosine similarity
2. In-memory vector index and deletion
3. Writing style measures
4. Document capture (OCR)
5. UGC 2018 levels
6. DPDP Act 2023 age check and erasure
7. Code structure comparison
"""

import pytest
import sys
import os

# Add ai-engine to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from fastapi.testclient import TestClient
from main import app
from core.stylometry import calculate_yules_k, extract_writeprint, detect_stylometric_anomaly
from core.semantic_vector import generate_sentence_embedding, compute_cosine_similarity
from core.vector_index import IVFFlatIndexSDMA
from core.compliance_ugc import classify_ugc_2018_level, apply_ugc_exclusions
from core.ast_code import compare_code_files


client = TestClient(app)


def test_text_vectors_rank_a_paraphrase_above_an_unrelated_text():
    text_a = "Distributed consensus algorithms ensure node clusters agree on state despite network partitions."
    text_b = "A cluster of network nodes utilizes consensus protocols to reach agreement on values across partitions."
    unrelated = "Photosynthesis in green plants turns sunlight, water, and carbon dioxide into glucose and oxygen."

    vec_a = generate_sentence_embedding(text_a, dim=384)
    vec_b = generate_sentence_embedding(text_b, dim=384)
    vec_c = generate_sentence_embedding(unrelated, dim=384)
    assert len(vec_a) == len(vec_b) == 384

    # The old test asked for 70 or more. Only hardcoded lists of the demo topics gave that score.
    # The default engine hashes subwords and no neural model runs, so a paraphrase scores about 52 here
    # and an unrelated text scores about 0. The ranking is the honest promise, so the test checks the gap.
    paraphrase = compute_cosine_similarity(vec_a, vec_b)
    other = compute_cosine_similarity(vec_a, vec_c)
    assert paraphrase >= other + 20.0, f"paraphrase {paraphrase}, unrelated {other}"

    # API Test
    resp = client.post("/api/v1/semantic/compare", json={
        "text_a": text_a,
        "text_b": text_b,
        "lexical_winnowing_score": 85.0
    })
    assert resp.status_code == 200
    data = resp.json()["result"]
    assert "semantic_cosine_score" in data
    assert "hybrid_plagiarism_score" in data
    assert data["hybrid_plagiarism_score"] > 0.0


def test_faiss_ivf_flat_sdma_memory_lifecycle():
    index = IVFFlatIndexSDMA(num_centroids=4, slab_capacity=16)
    
    doc1 = "Distributed lock management in cloud datacenters."
    doc2 = "Raft consensus leader election algorithm."
    doc3 = "Photosynthesis mechanism in green plant thylakoids."
    
    res1 = index.add_document("doc-1", doc1, {"author": "Arjun Patel"})
    res2 = index.add_document("doc-2", doc2, {"author": "Rohan Gupta"})
    res3 = index.add_document("doc-3", doc3, {"author": "Biology Text"})
    
    assert res1["status"] == "INDEXED"
    assert index.total_indexed_count == 3
    
    # Search for Raft query
    search_res = index.search("Raft leader election protocol for cluster", n_probe=3, top_k=2)
    assert search_res["matches_found"] >= 1
    top_doc = search_res["matches"][0]
    assert top_doc["doc_id"] == "doc-2"
    
    # Test SDMA O(1) non-blocking bitmap deletion (Section 11 of Guide)
    del_res = index.delete_document("doc-1")
    assert del_res["status"] == "DELETED_SDMA_TOMBSTONE"
    assert del_res["memory_reallocation_avoided"] is True
    assert index.total_indexed_count == 2
    
    # Ensure deleted document is no longer returned in search
    search_after_del = index.search("Distributed lock management in cloud datacenters.", n_probe=4)
    matching_ids = [m["doc_id"] for m in search_after_del["matches"]]
    assert "doc-1" not in matching_ids


def test_stylometric_writeprint_and_yules_k():
    sample_text = (
        "Distributed systems remain fundamentally challenging because individual machines fail independently. "
        "Consequently, engineers must architect protocols that gracefully degrade under partitioned networks. "
        "Paxos and Raft represent two distinct mathematical approaches toward solving this dilemma. "
        "While Paxos provides theoretical elegance, Raft prioritizes intuitive state decomposition."
    )
    
    wp = extract_writeprint(sample_text)
    assert wp["word_count"] > 20
    assert "yules_k" in wp
    assert "type_token_ratio" in wp
    assert "burstiness" in wp
    assert wp["burstiness"]["mean_length"] > 0
    assert len(wp["punctuation_vector"]) > 0
    
    # Test contract ghostwriting detection
    baseline_simple = [
        "I like code. It is good. We run tests. The tests work.",
        "Today we learn raft. It is easy. Leader sends heartbeat.",
        "Code is done. We can submit now. Have a nice day."
    ]
    complex_ghostwritten = (
        "The epistemological foundations of distributed consensus transcend rudimentary token exchange, "
        "necessitating rigorous probabilistic invariants to guarantee Byzantine fault tolerance across disparate nodes."
    )
    
    anomaly = detect_stylometric_anomaly(complex_ghostwritten, baseline_simple)
    assert anomaly["anomaly_detected"] is True
    assert anomaly["anomaly_type"] == "CONTRACT_GHOSTWRITING_SUSPECTED"
    assert len(anomaly["flags"]) > 0


def test_ocr_never_returns_sample_text(monkeypatch):
    monkeypatch.setitem(sys.modules, "pytesseract", None)  # An import of None raises ImportError.
    resp = client.post("/api/v1/ocr/extract", json={"filename": "scanned_homework_submission.png"})
    assert resp.status_code == 501
    assert "OCR engine" in resp.json()["detail"]


def test_ugc_2018_levels():
    for value, level, words in [
        (8.5, "Level 0", "no penalty"), (32.4, "Level 1", "revised script"),
        (54.0, "Level 2", "one year"), (82.5, "Level 3", "cancelled"),
    ]:
        result = classify_ugc_2018_level(value, "STUDENT")
        assert result["ugc_level"] == level
        assert words in result["penalty_in_regulation"]
        assert "rests with the panel" in result["decision_status"]

    filtered = apply_ugc_exclusions(
        "Here is student analysis. \"This is a direct cited quote from Lamport 1998.\" More independent analysis.\n"
        "References: 1. Lamport Leslie Paxos Made Simple."
    )
    assert {s["type"] for s in filtered["excluded_segments"]} == {"ATTRIBUTED_QUOTATION", "REFERENCES"}


def test_dpdp_act_2023_privacy_and_erasure():
    minor = client.post("/api/v1/compliance/dpdp/consent", json={"student_id": "STU-9901", "age": 16})
    assert minor.status_code == 200
    assert minor.json()["status"] == "PARENTAL_CONSENT_REQUIRED"
    assert minor.json()["processing_permitted"] is False

    with_token = client.post("/api/v1/compliance/dpdp/consent", json={
        "student_id": "STU-9901", "age": 16, "parental_consent_token": "TOKEN-PARENT-GUARDIAN-9901"
    }).json()
    assert with_token["status"] == "TOKEN_PROVIDED_NOT_VERIFIED"
    assert with_token["parental_consent_verified"] is False

    client.post("/api/v1/vector/index", json={"doc_id": "DOC-ERASE-TEST-1", "text": "Private student essay to remove."})
    erased = client.post("/api/v1/compliance/dpdp/erasure", json={
        "student_id": "STU-9901", "document_id": "DOC-ERASE-TEST-1"
    }).json()
    assert erased["status"] == "ERASED_FROM_INDEX"
    assert erased["tombstone_hash"]


def test_codebert_ast_bimodal_alignment():
    code_a = """
def calculate_factorial(n):
    total = 1
    for i in range(1, n + 1):
        total = total * i
    return total
"""
    code_b = """
def compute_fact(num):
    res = 1
    for count in range(1, num + 1):
        res = res * count
    return res
"""
    res = compare_code_files(code_a, code_b, "python")
    assert res["status"] == "success"
    assert res["is_code_clone"] is True
    assert res["ast_equivalence_percentage"] >= 80.0
    assert "codebert_semantic_similarity" in res
    assert res["codebert_semantic_similarity"] >= 80.0
