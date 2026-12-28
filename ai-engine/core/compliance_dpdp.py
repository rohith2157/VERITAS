"""
Veritas helper for the Digital Personal Data Protection (DPDP) Act, 2023.

What this module does:
1. Section 9 check: it tells whether the stated age needs consent from a parent or guardian.
2. Section 12 erasure: it removes a document from this engine's search index and reports what it removed.

What this module does not do:
- It does not verify an age, an identity, or a consent token.
- It does not store data on disk. Records stay in memory and a restart removes them.
- It does not control where the server runs or which country holds the data.
- It does not reach the gateway database. The gateway has its own erasure endpoint.
"""

import hashlib
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from core import semantic_vector
from core.vector_index import global_vector_index

STORAGE_NOTE = "This record is in the memory of one engine process. A restart removes it. Keep your own consent record."
LEGAL_NOTE = (
    "DPDP Act 2023, section 9 (children's data) and section 12 (correction and erasure). The DPDP Rules, 2025 "
    "(notified 14 November 2025) start in phases, and rules 5 to 16 start eighteen months after publication. "
    "The Fourth Schedule has limited exemptions for educational institutions. Take legal advice before you rely "
    "on this check."
)
MAX_RECORDS = 10_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _remember(store: Dict[str, Dict[str, Any]], key: str, record: Dict[str, Any]) -> None:
    store.pop(key, None)
    while len(store) >= MAX_RECORDS:
        store.pop(next(iter(store)))
    store[key] = record


class DPDPComplianceManager:
    """Keeps consent checks and erasure receipts in memory."""

    def __init__(self, index: Any = None):
        self.index = index if index is not None else global_vector_index
        self.consent_registry: Dict[str, Dict[str, Any]] = {}
        self.tombstone_ledger: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    def register_consent(
        self,
        student_id: Optional[str],
        student_age: int,
        parental_consent_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Applies the age rule of section 9 to the stated age. The token is not verified and not stored."""
        if student_age is None or not 0 <= student_age <= 120:
            raise ValueError("Give an age from 0 to 120.")
        is_minor = student_age < 18
        token_provided = bool(parental_consent_token and parental_consent_token.strip())
        if not is_minor:
            status = "PARENTAL_CONSENT_NOT_REQUIRED"
            message = (
                "The stated age is 18 or more, so section 9 does not ask for parental consent. "
                "The age is not verified. You still need consent or another lawful use for the processing."
            )
        elif token_provided:
            status = "TOKEN_PROVIDED_NOT_VERIFIED"
            message = "A consent token was provided. Veritas did not verify it. A person must confirm the consent before processing."
        else:
            status = "PARENTAL_CONSENT_REQUIRED"
            message = "The stated age is under 18. Section 9 needs verifiable consent from a parent or lawful guardian."

        result = {
            "status": status,
            "message": message,
            "stated_age": student_age,
            "age_verified": False,
            "is_minor": is_minor,
            "parental_consent_required": is_minor,
            "parental_consent_token_provided": token_provided,
            "parental_consent_verified": False if is_minor else None,
            # Null for an adult: this check cannot confirm that another lawful basis exists.
            "processing_permitted": False if is_minor else None,
            "record_stored": False,
            "consent_record": None,
            "storage": STORAGE_NOTE if student_id else "No student ID was given, so nothing was stored.",
            "legal_framework": LEGAL_NOTE,
        }
        if student_id:
            record = {
                "student_id": student_id, "stated_age": student_age, "is_minor": is_minor, "status": status,
                "parental_consent_token_provided": token_provided, "recorded_at": _now(),
            }
            with self._lock:
                _remember(self.consent_registry, student_id, record)
            result.update(record_stored=True, consent_record=dict(record))
        return result

    def execute_right_to_erasure(self, student_id: str, document_id: str) -> Dict[str, Any]:
        """Removes one document from the search index of this engine. Reports only what it checked."""
        started = time.perf_counter()
        with self._lock:
            removed = _scrub_document(self.index, document_id)
            left = _count_document(self.index, document_id)
            found = removed["index_entries"] > 0
            erased = found and not left
            receipt = None
            if erased:
                erased_at = _now()
                receipt = hashlib.sha256(f"ERASED\x1f{document_id}\x1f{erased_at}".encode("utf-8", "surrogatepass")).hexdigest()
                _remember(self.tombstone_ledger, document_id, {
                    "document_id": document_id, "erased_at": erased_at, "tombstone_hash": receipt,
                })
        status = "ERASED_FROM_INDEX" if erased else "NOT_FOUND" if not found else "PARTLY_ERASED"
        message = {
            "ERASED_FROM_INDEX": "The document's index entry, text snippet, and vector were removed from this engine's memory.",
            "NOT_FOUND": "This engine's index does not hold a document with this ID. Nothing was removed.",
            "PARTLY_ERASED": "Some data for this document is still in the index. Restart the engine to clear its memory.",
        }[status]
        return {
            "status": status,
            "message": message,
            "document_id": document_id,
            "student_id": student_id,
            "removed": removed,
            "entries_still_present": left,
            "tombstone_hash": receipt,
            "not_covered": [
                "The gateway database. Use the erase action on the submission there.",
                "Copies outside this engine, such as exports, backups, and saved index files.",
                "Consent records in this engine. They hold the student ID and the stated age until a restart.",
            ],
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 3),
        }


def _count_document(index: Any, document_id: str) -> int:
    entries = sum(
        1 for slabs in index.inverted_lists.values() for slab in slabs for entry in slab.vectors if entry[0] == document_id
    )
    return entries + index.faiss_id_map.count(document_id)


def _scrub_document(index: Any, document_id: str) -> Dict[str, int]:
    """Removes the entry, its FAISS vector, and its cached embedding now. The index alone removes the last two later."""
    with index._lock:
        vectors = [vector for doc_id, vector, _ in index._active_documents() if doc_id == document_id]
        in_faiss = index.faiss_id_map.count(document_id)
        if index.delete_document(document_id)["status"] == "NOT_FOUND":
            return {"index_entries": 0, "faiss_vectors": 0, "cached_vectors": 0}
        index._refresh_faiss()
        in_faiss -= index.faiss_id_map.count(document_id)

    cached = 0
    with semantic_vector._CACHE_LOCK:
        cache = semantic_vector._EMBEDDING_CACHE
        for key in [k for k, v in cache.items() if any(v is vector for vector in vectors)]:
            del cache[key]
            cached += 1
    return {"index_entries": len(vectors), "faiss_vectors": in_faiss, "cached_vectors": cached}


global_dpdp_manager = DPDPComplianceManager()
