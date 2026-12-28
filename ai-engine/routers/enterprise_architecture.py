"""
Veritas Enterprise Architecture Endpoints Router
1. Text vectors and cosine overlap
2. In-memory vector index
3. Writing style measures
4. Document capture (OCR)
5. Citation check
6. UGC 2018 indicated level and evidence summary
7. DPDP Act 2023 age check and erasure from the index

Rule for every route: return null or an error when a value is not available. Never return a sample value.
"""

import statistics
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core.citations import MAX_TEXT_CHARS, analyze_citations
from core.compliance_dpdp import global_dpdp_manager
from core.compliance_ugc import apply_ugc_exclusions, generate_daip_iaip_report, similarity_against_source
from core.ocr_capture import OcrError, process_document_ocr
from core.semantic_vector import generate_sentence_embedding, get_embedding_engine_status, semantic_document_compare
from core.stylometry import detect_stylometric_anomaly, extract_writeprint
from core.vector_index import global_vector_index


router = APIRouter(prefix="/api/v1", tags=["Enterprise Architecture Guide Endpoints"])


# ==================== 1. TEXT VECTORS ====================

class VectorizeRequest(BaseModel):
    text: str = Field(..., description="Text to convert to a vector")
    dimension: int = Field(384, ge=128, le=1024, description="Vector dimension (default 384)")

@router.post("/semantic/vectorize")
def vectorize_text(req: VectorizeRequest):
    """Converts text to a vector. The response names the engine that made it."""
    embedding = generate_sentence_embedding(req.text, req.dimension)
    engine = get_embedding_engine_status()
    return {
        "status": "success",
        "model": engine.get("model_name"),
        "engine_mode": engine.get("engine_mode"),
        "dimension": len(embedding),
        "embedding": embedding[:16],  # Preview first 16 dimensions
        "embedding_full": embedding,
        "l2_norm": round(sum(x * x for x in embedding) ** 0.5, 4)
    }

class SemanticCompareRequest(BaseModel):
    text_a: str = Field(..., description="Document A text")
    text_b: str = Field(..., description="Document B text")
    lexical_winnowing_score: float = Field(0.0, description="Optional baseline lexical score")

@router.post("/semantic/compare")
def compare_semantics(req: SemanticCompareRequest):
    """Compares two texts with vectors. The response names the engine and its limits."""
    result = semantic_document_compare(req.text_a, req.text_b, req.lexical_winnowing_score)
    return {
        "status": "success",
        "result": result
    }


# ==================== 2. VECTOR INDEX ====================

class IndexDocumentRequest(BaseModel):
    doc_id: str = Field(..., description="Unique document ID")
    text: str = Field(..., description="Document text content")
    metadata: Optional[Dict[str, Any]] = None

@router.post("/vector/index")
def index_document(req: IndexDocumentRequest):
    """Adds a document to the in-memory index. A document with the same ID is replaced."""
    res = global_vector_index.add_document(req.doc_id, req.text, req.metadata)
    return res

class VectorSearchRequest(BaseModel):
    query: Optional[str] = Field(None, description="Query text to search across the index")
    query_text: Optional[str] = Field(None, description="Query text alias")
    n_probe: int = Field(3, ge=1, le=64, description="Accepted for old callers")
    top_k: int = Field(5, ge=1, le=100, description="Number of nearest documents")
    k: Optional[int] = Field(None, ge=1, le=100, description="Alias of top_k")
    threshold: Optional[float] = Field(None, ge=0, le=100, description="Lowest similarity to return. Empty uses the engine default.")

@router.post("/vector/search")
@router.post("/vector/ivf-sdma/search")
def search_vector_corpus(req: VectorSearchRequest):
    """Returns the nearest indexed documents. The list is empty when nothing matches."""
    query = (req.query_text or req.query or "").strip()
    if not query:
        raise HTTPException(status_code=422, detail="Send a query in query_text.")
    res = global_vector_index.search(
        query_text=query,
        n_probe=req.n_probe,
        top_k=req.k if req.k is not None else req.top_k,
        threshold=req.threshold
    )
    res["status"] = "success"
    res["nearest_neighbors"] = [
        {
            "doc_id": m.get("doc_id"),
            "similarity": m.get("similarity_score"),
            "author": (m.get("metadata") or {}).get("author"),
        }
        for m in res.get("matches", [])
    ]
    return res

@router.delete("/vector/document/{doc_id}")
def delete_vector_document(doc_id: str):
    """Removes a document from the index."""
    res = global_vector_index.delete_document(doc_id)
    return res


# ==================== 3. WRITING STYLE MEASURES ====================

# Style measures of a very short text are noise. Longer texts are still better.
MIN_STYLE_WORDS = 50

class StylometryRequest(BaseModel):
    text: str = Field(..., max_length=MAX_TEXT_CHARS, description="Document text to analyze")
    historical_submissions: Optional[List[str]] = Field(None, max_length=50, description="Earlier texts by the same author")
    baseline_author: Optional[str] = Field(None, description="Author name. The response repeats it.")
    baseline_yules_k: Optional[float] = Field(None, description="Known Yule's K of earlier work")
    baseline_avg_sentence_len: Optional[float] = Field(None, description="Known mean sentence length of earlier work")

def _style_values(writeprint: Dict[str, Any]) -> Dict[str, Optional[float]]:
    """Reads the measures from core.stylometry. A missing value stays null."""
    burstiness = writeprint.get("burstiness") or {}
    return {
        "yules_k": writeprint.get("yules_k"),
        "ttr": writeprint.get("type_token_ratio"),
        "avg_sentence_length": burstiness.get("mean_length"),
        "burstiness": burstiness.get("std_dev"),
    }

_STYLE_LABELS = {
    "avg_sentence_length": ("Mean sentence length", "words", 6.0),
    "ttr": ("Vocabulary variety (type-token ratio)", "", 0.18),
    "yules_k": ("Vocabulary repetition (Yule's K)", "", 20.0),
    "burstiness": ("Sentence length variation (standard deviation)", "words", 3.0),
}

def _style_differences(current: Dict[str, Optional[float]], baseline: Dict[str, Optional[float]]) -> List[Dict[str, Any]]:
    out = []
    for name, (label, unit, notable) in _STYLE_LABELS.items():
        here, before = current.get(name), baseline.get(name)
        if here is None or before is None:
            continue
        gap = round(here - before, 3)
        out.append({
            "measure": name, "label": label, "unit": unit or None, "submission": here, "samples": round(before, 3),
            "difference": gap, "notable": abs(gap) > notable,
        })
    return out

@router.post("/stylometry/analyze")
@router.post("/forensics/stylometry")
def analyze_writeprint(req: StylometryRequest):
    """
    Measures writing style and compares it with supplied samples. This is a heuristic. Topic, genre,
    and length also change these values. A difference does not show who wrote the text.
    """
    writeprint = extract_writeprint(req.text)
    words = writeprint.get("word_count", 0)
    samples = [t for t in (req.historical_submissions or []) if t and t.strip()]
    base = {
        "author": req.baseline_author,
        "word_count": words,
        "minimum_words": MIN_STYLE_WORDS,
        "heuristic": True,
    }
    if words < MIN_STYLE_WORDS:
        return {
            **base, "status": "insufficient_text",
            **dict.fromkeys(("yules_k", "ttr", "avg_sentence_length", "burstiness", "anomaly_detected")),
            "differences": [], "samples_used": 0,
            "verdict": f"The text has {words} words. A style measure needs at least {MIN_STYLE_WORDS}.",
            "stylometric_analysis": None,
        }

    current = _style_values(writeprint)
    usable = [t for t in samples if extract_writeprint(t).get("word_count", 0) >= MIN_STYLE_WORDS]
    differs: Optional[bool] = None
    analysis: Dict[str, Any] = {"current_writeprint": writeprint, "has_historical_baseline": bool(usable)}
    if usable:
        found = detect_stylometric_anomaly(req.text, usable)
        differs = found.get("anomaly_detected")
        prints = [_style_values(extract_writeprint(t)) for t in usable]
        means = {k: statistics.fmean(v) for k in current if (v := [p[k] for p in prints if p[k] is not None])}
        differences = _style_differences(current, means)
        flags = [
            f"{d['label']} is {d['submission']:g}. The samples have {d['samples']:g}." for d in differences if d["notable"]
        ]
        analysis.update(
            baseline_summary=found.get("baseline_summary"), anomaly_detected=differs,
            anomaly_confidence=found.get("anomaly_confidence"), flags=flags,
        )
        verdict = (
            "The style differs from the supplied samples." if differs else "The style is close to the supplied samples."
        )
    else:
        differences = _style_differences(
            current, {"yules_k": req.baseline_yules_k, "avg_sentence_length": req.baseline_avg_sentence_len}
        )
        if differences:
            differs = any(d["notable"] for d in differences)
            verdict = (
                "The style differs from the supplied baseline values." if differs
                else "The style is close to the supplied baseline values."
            )
        elif samples:
            verdict = f"Each supplied sample has fewer than {MIN_STYLE_WORDS} words, so no comparison was made."
        else:
            verdict = "No samples were supplied, so no comparison was made."
    analysis["explanation"] = verdict
    return {
        **base, "status": "success", **current,
        "anomaly_detected": differs,
        "differences": differences,
        "samples_used": len(usable),
        "verdict": verdict,
        "note": "Topic, genre, and length also change these values. A difference does not show who wrote the text.",
        "stylometric_analysis": analysis,
    }


# ==================== 4. DOCUMENT CAPTURE (OCR) ====================

class OcrCaptureRequest(BaseModel):
    filename: str = Field(..., max_length=255, description="File name of an image or a PDF")
    base64_data: Optional[str] = Field(None, description="File content as base64 or a data URL")

@router.post("/ocr/extract")
def extract_ocr(req: OcrCaptureRequest):
    """Reads text from an image or a PDF. Returns 501 when this server has no OCR engine."""
    try:
        return process_document_ocr(filename=req.filename, base64_data=req.base64_data)
    except OcrError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


# ==================== 5. CITATION CHECK ====================

class CitationRequest(BaseModel):
    text: str = Field(..., max_length=MAX_TEXT_CHARS, description="Full text with its reference list")

@router.post("/detect/citations")
def detect_citations(req: CitationRequest):
    """Matches in-text citations (APA, IEEE, MLA) with the reference list, both ways."""
    return analyze_citations(req.text)


# ==================== 6. UGC 2018 REGULATIONS ====================

class UgcComplianceRequest(BaseModel):
    text: str = Field(..., max_length=MAX_TEXT_CHARS, description="Submitted text")
    raw_similarity: Optional[float] = Field(None, ge=0, le=100, description="Similarity percentage. Not needed with source_text.")
    source_text: Optional[str] = Field(None, max_length=MAX_TEXT_CHARS, description="Source to compare with, before and after the exclusions")
    student_name: Optional[str] = Field(None, description="Student name")
    course_name: Optional[str] = Field(None, description="Course name")
    user_role: Literal["STUDENT", "RESEARCHER", "FACULTY"] = Field("STUDENT", description="STUDENT, RESEARCHER, or FACULTY")
    document_type: Optional[Literal["THESIS", "PUBLICATION", "ASSIGNMENT"]] = Field(None, description="THESIS, PUBLICATION, or ASSIGNMENT")

@router.post("/compliance/ugc-2018")
def evaluate_ugc_compliance(req: UgcComplianceRequest):
    """Applies the exclusions of regulation 7 and shows the level that regulation 8 describes."""
    source = (req.source_text or "").strip()
    if req.raw_similarity is None and not source:
        raise HTTPException(status_code=422, detail="Send raw_similarity, or source_text to compute it.")
    raw, net, comparison = req.raw_similarity, None, None
    if source:
        measured = similarity_against_source(req.text, req.source_text or "")
        exclusions, net = measured["exclusions"], measured["after"]
        comparison = {
            "measure": "Share of the submitted text that also occurs in the source",
            "similarity_before_exclusions": measured["before"],
            "similarity_after_exclusions": net,
            "submitted_raw_similarity": req.raw_similarity,
            "evidence": measured["evidence"],
        }
        # Use one measure for both values. A supplied value can come from another tool.
        raw = measured["before"]
    else:
        exclusions = apply_ugc_exclusions(req.text)
    return {
        "status": "success",
        "exclusions_applied": exclusions,
        "source_comparison": comparison,
        "ugc_dossier": generate_daip_iaip_report(
            student_name=req.student_name,
            course_name=req.course_name,
            raw_similarity=raw,
            after_exclusions_similarity=net,
            user_role=req.user_role,
            document_type=req.document_type,
        ),
    }


# ==================== 7. DPDP ACT 2023 AGE CHECK & ERASURE ====================

class DpdpVerifyRequest(BaseModel):
    student_age: Optional[int] = Field(None, ge=0, le=120, description="Student age")
    age: Optional[int] = Field(None, ge=0, le=120, description="Student age alias")
    student_id: Optional[str] = Field(None, max_length=200, description="Student ID. Without it, nothing is stored.")
    parent_consent_token: Optional[str] = Field(None, description="Parental consent token")
    parental_consent_token: Optional[str] = Field(None, description="Parental consent token alias")

@router.post("/compliance/dpdp-2023/verify")
@router.post("/compliance/dpdp/consent")
def register_dpdp_consent(req: DpdpVerifyRequest):
    """Applies the age rule of section 9. The age is required. A token is reported as provided, not verified."""
    age = req.student_age if req.student_age is not None else req.age
    if age is None:
        raise HTTPException(status_code=422, detail="Send the age in student_age. Veritas does not assume an age.")
    return global_dpdp_manager.register_consent(req.student_id, age, req.parent_consent_token or req.parental_consent_token)

class DpdpErasureRequest(BaseModel):
    student_id: str = Field(..., description="Student ID")
    document_id: str = Field(..., description="Document ID to erase")

@router.post("/compliance/dpdp/erasure")
def execute_dpdp_erasure(req: DpdpErasureRequest):
    """Removes a document from this engine's index and reports what was removed and what is not covered."""
    return global_dpdp_manager.execute_right_to_erasure(req.student_id, req.document_id)
