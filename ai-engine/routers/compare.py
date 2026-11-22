"""
API Router for Document Comparison & Forensics
Exposes endpoints for all 4 Universal Comparison Operators and forensic tools.
"""

from typing import Annotated, List, Optional, Tuple

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, StringConstraints, model_validator

from core.ai_forensics import analyze_ai_writing
from core.ast_code import compare_code_files, normalize_code
from core.evasion import sanitize_and_audit
from core.extractor import ExtractionError, extract_text_from_file
from core.matrix import compute_cohort_matrix
from core.report import build_full_report
from core.similarity import PreparedDocument, compare_documents_1to1, compare_prepared

router = APIRouter(prefix="/api/v1", tags=["Comparison & Forensics"])

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_TEXT_CHARS = 500_000
MAX_CODE_CHARS = 200_000
MAX_DOCUMENTS = 300
MAX_TOTAL_CHARS = 6_000_000

# --- Pydantic Request Schemas ---

TextBody = Annotated[str, Field(max_length=MAX_TEXT_CHARS)]
RequiredText = Annotated[str, StringConstraints(max_length=MAX_TEXT_CHARS, pattern=r"\S")]
CodeBody = Annotated[str, Field(max_length=MAX_CODE_CHARS)]
Label = Annotated[str, Field(max_length=500)]
KGram = Annotated[int, Field(ge=1, le=50)]
Window = Annotated[int, Field(ge=1, le=100)]


class ComparisonOptions(BaseModel):
    k: Optional[KGram] = 5
    w: Optional[Window] = 4
    exclude_quotes: Optional[bool] = True
    exclude_bibliography: Optional[bool] = True

    def k_and_w(self) -> Tuple[int, int]:
        return self.k or 5, self.w or 4

    def prepare(self, text: str, title: str, sanitize_homoglyphs: bool = True) -> PreparedDocument:
        """Null options mean the default, which is true."""
        return PreparedDocument(
            text,
            title,
            exclude_quotes=self.exclude_quotes is not False,
            exclude_bibliography=self.exclude_bibliography is not False,
            sanitize_homoglyphs=sanitize_homoglyphs,
        )


class Compare1to1Request(ComparisonOptions):
    text_a: TextBody = Field(..., description="Content of Document A")
    text_b: TextBody = Field(..., description="Content of Document B")
    title_a: Optional[Label] = "Document A"
    title_b: Optional[Label] = "Document B"
    k_gram_size: Optional[KGram] = None
    window_size: Optional[Window] = None
    sanitize_homoglyphs: Optional[bool] = True


class DocumentItem(BaseModel):
    id: Label
    name: Label
    text: TextBody
    timestamp: Optional[Label] = None


DocumentList = Annotated[List[DocumentItem], Field(max_length=MAX_DOCUMENTS)]


def _check_total_size(documents: List[DocumentItem]) -> None:
    total = sum(len(d.text) for d in documents)
    if total > MAX_TOTAL_CHARS:
        raise ValueError(f"The documents have {total} characters in total. The limit is {MAX_TOTAL_CHARS}.")


class CohortMatrixRequest(ComparisonOptions):
    documents: DocumentList
    collusion_threshold: Optional[Annotated[float, Field(ge=0, le=100)]] = 25.0

    @model_validator(mode="after")
    def _limit_total(self):
        _check_total_size(self.documents)
        return self


class OneToManyRequest(ComparisonOptions):
    query_document: DocumentItem
    corpus: DocumentList

    @model_validator(mode="after")
    def _limit_total(self):
        _check_total_size(self.corpus)
        return self


class ManyToOneRequest(ComparisonOptions):
    documents: DocumentList
    reference_document: DocumentItem

    @model_validator(mode="after")
    def _limit_total(self):
        _check_total_size(self.documents)
        return self


class AiForensicsRequest(BaseModel):
    text: TextBody
    title: Optional[Label] = "Document"


class CodeCompareRequest(BaseModel):
    code_a: CodeBody
    code_b: CodeBody
    language: Optional[Label] = "python"


class AstNormalizeRequest(BaseModel):
    code_a: Optional[CodeBody] = ""
    code_b: Optional[CodeBody] = ""
    code: Optional[CodeBody] = ""
    language: Optional[Label] = "python"


class SanitizeRequest(BaseModel):
    text: TextBody


class FullReportRequest(BaseModel):
    text: RequiredText = Field(..., description="Document text. Blank text gives 422.")
    title: Optional[Label] = None
    language: Optional[Label] = Field(None, description="Language code. Readability needs English.")


# --- Helpers ---


def _read_upload(file: UploadFile) -> Tuple[str, dict]:
    """Reads one upload and maps each extraction failure to an HTTP error."""
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 15 MB.")
    try:
        return extract_text_from_file(file.filename, content)
    except ExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# --- Endpoints ---


@router.post("/compare/one-to-one")
def api_compare_one_to_one(payload: Compare1to1Request):
    """
    FLASH & BASE: 1-to-1 Document Comparison
    Returns Jaccard, Containment, matched passage coordinates, and integrity flags.
    """
    k, w = payload.k_and_w()
    sanitize = payload.sanitize_homoglyphs is not False
    return compare_prepared(
        payload.prepare(payload.text_a, payload.title_a or "Document A", sanitize),
        payload.prepare(payload.text_b, payload.title_b or "Document B", sanitize),
        k=payload.k_gram_size or k,
        w=payload.window_size or w,
    )


@router.post("/compare/upload-one-to-one")
def api_upload_one_to_one(
    file_a: UploadFile = File(...),
    file_b: UploadFile = File(...),
    exclude_quotes: bool = Form(True),
    exclude_bibliography: bool = Form(True),
):
    """Multipart upload variant for direct file-to-file comparison (PDF, Word, TXT, Code)."""
    text_a, meta_a = _read_upload(file_a)
    text_b, meta_b = _read_upload(file_b)
    if max(len(text_a), len(text_b)) > MAX_TEXT_CHARS:
        raise HTTPException(status_code=413, detail=f"A file has more than {MAX_TEXT_CHARS} characters of text.")

    result = compare_documents_1to1(
        text_a=text_a,
        text_b=text_b,
        title_a=file_a.filename or "Document A",
        title_b=file_b.filename or "Document B",
        exclude_quotes=exclude_quotes,
        exclude_bibliography=exclude_bibliography,
    )
    result["file_meta"] = {"doc_a": meta_a, "doc_b": meta_b}
    return result


@router.post("/compare/many-to-many")
def api_compare_many_to_many(payload: CohortMatrixRequest):
    """
    PRO TIER: Intra-Cohort Collusion Matrix
    Computes NxN similarity matrix, groups matching documents, and shows submission order.
    """
    k, w = payload.k_and_w()
    return compute_cohort_matrix(
        documents=[d.model_dump() for d in payload.documents],
        k=k,
        w=w,
        collusion_threshold=25.0 if payload.collusion_threshold is None else payload.collusion_threshold,
        exclude_quotes=payload.exclude_quotes is not False,
        exclude_bibliography=payload.exclude_bibliography is not False,
    )


@router.post("/compare/one-to-many")
def api_compare_one_to_many(payload: OneToManyRequest):
    """
    MAX TIER: One-to-Many Institutional Archive Search
    Compares 1 query document against an entire corpus and returns ranked matches.
    """
    k, w = payload.k_and_w()
    query = payload.prepare(payload.query_document.text, payload.query_document.name)
    results = []
    for item in payload.corpus:
        comp = compare_prepared(query, payload.prepare(item.text, item.name), k=k, w=w, include_diff=False)
        results.append(
            {
                "target_id": item.id,
                "target_name": item.name,
                "similarity_score": comp["similarity_score"],
                "jaccard_score": comp["jaccard_score"],
                "color_tier": comp["color_tier"],
                "matches_count": comp["total_matches_found"],
                "evidence": comp["evidence"],
            }
        )

    results.sort(key=lambda x: x["similarity_score"], reverse=True)
    return {
        "query_document": {
            "id": payload.query_document.id,
            "name": payload.query_document.name,
        },
        "total_targets_scanned": len(payload.corpus),
        "top_matches": results,
    }


@router.post("/compare/many-to-one")
def api_compare_many_to_one(payload: ManyToOneRequest):
    """
    MAX TIER: Many-to-One Master Solution Key Audit
    Compares multiple student submissions against 1 reference answer/prompt.
    """
    k, w = payload.k_and_w()
    reference = payload.prepare(payload.reference_document.text, payload.reference_document.name)
    scores = []
    for doc in payload.documents:
        comp = compare_prepared(payload.prepare(doc.text, doc.name), reference, k=k, w=w, include_diff=False)
        scores.append(
            {
                "document_id": doc.id,
                "document_name": doc.name,
                "similarity_against_reference": comp["similarity_score"],
                "color_tier": comp["color_tier"],
                "matches_count": comp["total_matches_found"],
                "evidence": comp["evidence"],
            }
        )

    scores.sort(key=lambda x: x["similarity_against_reference"], reverse=True)
    return {
        "reference_document": {
            "id": payload.reference_document.id,
            "name": payload.reference_document.name,
        },
        "total_submissions_audited": len(payload.documents),
        "results": scores,
    }


@router.post("/detect/ai-forensics")
def api_detect_ai_forensics(payload: AiForensicsRequest):
    """
    AI writing heuristic
    Returns a score, the signals behind it, and evidence for each sentence. It is not proof.
    """
    return analyze_ai_writing(payload.text)


@router.post("/detect/code-ast")
def api_detect_code_ast(payload: CodeCompareRequest):
    """
    Code structure comparison
    Uses a syntax tree for Python and Java, and tokens for JavaScript, TypeScript, C, and C++.
    """
    return compare_code_files(payload.code_a, payload.code_b, lang=payload.language or "python")


@router.post("/ast/normalize")
def api_ast_normalize(payload: AstNormalizeRequest):
    """
    AST Code Structural Normalization & Clone Detection
    Direct endpoint for Developer Workstation API Wire Playground.
    """
    code_a = payload.code_a or payload.code or ""
    code_b = payload.code_b or ""
    lang = payload.language or "python"

    if code_b:
        return compare_code_files(code_a, code_b, lang=lang)
    norm, meta = normalize_code(code_a, lang)
    return {
        "status": "success",
        "language": lang,
        # One file has nothing to be equivalent to
        "ast_equivalence_percentage": None,
        "ast_nodes_count": meta["node_count"],
        "normalized_code": norm,
        "meta": meta,
    }


@router.post("/sanitize/homoglyphs")
def api_sanitize_homoglyphs(payload: SanitizeRequest):
    """
    Cyrillic Homoglyph & Zero-Width Sanitizer
    Direct endpoint for Developer Workstation API Wire Playground.
    """
    normalized_text, audit = sanitize_and_audit(payload.text)
    return {
        "status": "success",
        "sanitized_text": normalized_text,
        "homoglyphs_detected_count": audit.get("homoglyphs_detected_count", 0),
        "zero_width_spaces_stripped_count": audit.get("zero_width_spaces_stripped_count", 0),
        "evasion_types_found": audit.get("evasion_types_found", []),
        "threat_level": audit.get("threat_level", "CLEAN"),
        "integrity_score": audit.get("integrity_score", 100),
        "audit_report": audit,
    }


@router.post("/extract-text")
def api_extract_text(file: UploadFile = File(...)):
    """
    Universal text extraction endpoint for PDF, DOCX, TXT, and Code files.
    Gives 413 above 15 MB, 415 for an unsupported type, and 422 for a damaged file.
    """
    text, meta = _read_upload(file)
    return {"metadata": meta, "text": text}


@router.post("/report/full")
def api_full_report(payload: FullReportRequest):
    """Runs every single-document check and returns one report."""
    return build_full_report(payload.text, payload.title, payload.language)
