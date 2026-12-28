"""
Veritas Text Vectorization Module

Two modes exist, and every result names the mode that produced it:
- "subword_hashing" (default): a 384-dimension hashed count of character 3-grams and
  4-grams. It finds shared spelling and word stems. It does not understand meaning.
- "sentence_transformers" (opt-in): a real sentence embedding model. Set the
  environment variable VERITAS_SBERT_MODEL to a model with 384 dimensions, for example
  "sentence-transformers/all-MiniLM-L6-v2". The first call loads the model.

If the opt-in model cannot load, the module uses subword hashing and reports the reason.
"""

import hashlib
import logging
import os
import re
import threading
import time
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384
SBERT_ENV_VAR = "VERITAS_SBERT_MODEL"

MODE_HASHING = "subword_hashing"
MODE_SBERT = "sentence_transformers"
HASHING_MODEL_NAME = "subword-hashing-384"
MODE_NOTES = {
    MODE_HASHING: "Scores show shared words and word stems. No neural model runs, so a paraphrase with different words scores low.",
    MODE_SBERT: "Scores come from a sentence embedding model and show similar meaning.",
}

# In-memory embedding cache. The oldest entries leave first.
_EMBEDDING_CACHE: Dict[str, List[float]] = {}
_CACHE_MAX_SIZE = 10000
_CACHE_STATS = {"hits": 0, "misses": 0, "total_evals": 0}
_CACHE_LOCK = threading.Lock()

# Opt-in model state. The model loads one time, and a failed load is not repeated.
_model: Any = None
_model_name: Optional[str] = None
_load_attempted = False
_fallback_reason: Optional[str] = None
_MODEL_LOCK = threading.Lock()


def _get_sbert_model() -> Any:
    """Returns the opt-in model, or None when subword hashing must be used."""
    global _model, _model_name, _load_attempted, _fallback_reason
    if _load_attempted:
        return _model
    name = os.environ.get(SBERT_ENV_VAR, "").strip()
    if not name:
        return None
    with _MODEL_LOCK:
        if _load_attempted:
            return _model
        try:
            # Import here, because this package loads torch
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(name)
            dimension = model.get_sentence_embedding_dimension()
            if dimension != EMBEDDING_DIM:
                _fallback_reason = f"The model has {dimension} dimensions. The index needs {EMBEDDING_DIM}."
            else:
                _model, _model_name = model, name
        except Exception as exc:
            logger.exception("Could not load the sentence-transformers model")
            _fallback_reason = f"The model could not load ({type(exc).__name__})."
        _load_attempted = True
        return _model


def reset_embedding_engine() -> None:
    """Clears the loaded model and the cache. The next call reads the environment again."""
    global _model, _model_name, _load_attempted, _fallback_reason
    with _MODEL_LOCK:
        _model, _model_name, _load_attempted, _fallback_reason = None, None, False, None
    with _CACHE_LOCK:
        _EMBEDDING_CACHE.clear()


def get_engine_mode() -> str:
    """Returns the mode in use now. This call does not load a model."""
    return MODE_SBERT if _model is not None else MODE_HASHING


def get_embedding_engine_status() -> Dict[str, Any]:
    """Returns the true engine mode and the cache counters. It does not load a model."""
    total = _CACHE_STATS["hits"] + _CACHE_STATS["misses"]
    hit_rate = round((_CACHE_STATS["hits"] / total) * 100.0, 2) if total > 0 else 0.0
    mode = get_engine_mode()
    requested = os.environ.get(SBERT_ENV_VAR, "").strip() or None
    return {
        "status": "OPERATIONAL",
        "model_name": _model_name or HASHING_MODEL_NAME,
        "engine_mode": mode,
        "mode_note": MODE_NOTES[mode],
        "neural_model_active": mode == MODE_SBERT,
        "requested_model": requested,
        "model_load_pending": bool(requested) and not _load_attempted,
        "fallback_reason": _fallback_reason,
        "embedding_dimension": EMBEDDING_DIM,
        "cache_entries": len(_EMBEDDING_CACHE),
        "cache_hit_rate_pct": hit_rate,
        "cache_hits": _CACHE_STATS["hits"],
        "cache_misses": _CACHE_STATS["misses"],
        "numpy_acceleration": True,
    }


def _extract_subwords(word: str) -> List[str]:
    """Generates character 3-grams and 4-grams of a word, with edge markers."""
    w = f"<{word.lower().strip()}>"
    return [w[i : i + n] for n in (3, 4) for i in range(len(w) - n + 1)]


@lru_cache(maxsize=20000)
def _hash_word(word: str, dim: int) -> Tuple[Tuple[int, ...], Tuple[float, ...]]:
    """Returns the vector positions and signs for the subwords of one word."""
    positions, signs = [], []
    for subword in _extract_subwords(word):
        h = int.from_bytes(hashlib.md5(subword.encode("utf-8")).digest()[:8], "big")
        # The sign uses a separate bit, so that unrelated collisions cancel out
        signs.append(1.0 if h & 1 else -1.0)
        positions.append((h >> 1) % dim)
    return tuple(positions), tuple(signs)


def _hash_embedding(sentence: str, dim: int) -> List[float]:
    vec = np.zeros(dim, dtype=np.float32)
    for token in re.findall(r"[\w-]+", sentence.lower()):
        positions, signs = _hash_word(token, dim)
        np.add.at(vec, list(positions), signs)
    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec = vec / norm
    return [round(float(x), 5) for x in vec]


def generate_sentence_embedding(sentence: str, dim: int = EMBEDDING_DIM, use_cache: bool = True) -> List[float]:
    """
    Returns a unit vector for the text, from the mode in use. Blank text gives a
    zero vector. A dimension other than 384 always uses subword hashing.
    """
    _CACHE_STATS["total_evals"] += 1
    if not sentence or not sentence.strip():
        return [0.0] * dim

    model = _get_sbert_model() if dim == EMBEDDING_DIM else None
    mode = MODE_SBERT if model is not None else MODE_HASHING
    cache_key = hashlib.sha256(f"{mode}::{dim}::{sentence.strip()}".encode("utf-8", "replace")).hexdigest()
    if use_cache:
        cached = _EMBEDDING_CACHE.get(cache_key)
        if cached is not None:
            _CACHE_STATS["hits"] += 1
            return cached
    _CACHE_STATS["misses"] += 1

    if model is not None:
        # An error here goes to the caller. A hashed vector in the same index would be wrong.
        encoded = model.encode(sentence, normalize_embeddings=True)
        result = [round(float(x), 5) for x in encoded]
    else:
        result = _hash_embedding(sentence, dim)

    if use_cache:
        with _CACHE_LOCK:
            if len(_EMBEDDING_CACHE) >= _CACHE_MAX_SIZE:
                for key in list(_EMBEDDING_CACHE)[:1000]:
                    _EMBEDDING_CACHE.pop(key, None)
            _EMBEDDING_CACHE[cache_key] = result
    return result


def generate_batch_embeddings(texts: List[str], dim: int = EMBEDDING_DIM) -> List[List[float]]:
    """Returns one embedding for each text."""
    return [generate_sentence_embedding(t, dim=dim) for t in texts]


def compute_cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    """
    Computes exact Cosine Similarity between two dense embedding vectors using NumPy:
    cos(theta) = (v_A . v_B) / (||v_A|| * ||v_B||)
    Returns similarity score normalized between 0.0% and 100.0%.
    """
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0

    a = np.array(vec_a, dtype=np.float32)
    b = np.array(vec_b, dtype=np.float32)

    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    cos_sim = float(np.dot(a, b) / (norm_a * norm_b))
    return round(max(0.0, min(1.0, cos_sim)) * 100.0, 2)


def _classify_alignment(similarity: float, mode: str) -> str:
    """Names the kind of evidence. Hashing cannot find a paraphrase, so it must not say so."""
    if mode == MODE_SBERT:
        return "PARAPHRASED_SYNTACTIC_CLONE" if similarity >= 80.0 else "CONCEPTUAL_OVERLAP"
    return "NEAR_IDENTICAL_WORDING" if similarity >= 80.0 else "SHARED_WORDING"


def semantic_document_compare(
    text_a: str,
    text_b: str,
    lexical_winnowing_score: float = 0.0
) -> Dict[str, Any]:
    """
    Compares two documents with the vector mode in use. Returns the document score,
    the best matching sentence pairs, and a weighted mix with the lexical score.
    """
    start_time = time.perf_counter()
    sentences_a = [s.strip() for s in re.split(r'[.!?]+', text_a) if len(s.strip()) > 5]
    sentences_b = [s.strip() for s in re.split(r'[.!?]+', text_b) if len(s.strip()) > 5]

    overall_cosine = 0.0
    alignments = []
    if sentences_a and sentences_b:
        overall_cosine = compute_cosine_similarity(
            generate_sentence_embedding(text_a), generate_sentence_embedding(text_b)
        )
        matrix_b = np.array(generate_batch_embeddings(sentences_b), dtype=np.float32)
        mode = get_engine_mode()
        for idx_a, sa in enumerate(sentences_a):
            similarities = matrix_b @ np.array(generate_sentence_embedding(sa), dtype=np.float32)
            idx_b = int(np.argmax(similarities))
            best_sim = round(min(1.0, float(similarities[idx_b])) * 100.0, 2)
            if best_sim >= 60.0:
                alignments.append({
                    "sentence_a_index": idx_a,
                    "sentence_a": sa,
                    "sentence_b_index": idx_b,
                    "sentence_b": sentences_b[idx_b],
                    "cosine_similarity": best_sim,
                    "classification": _classify_alignment(best_sim, mode),
                })

    mode = get_engine_mode()
    comparable = bool(sentences_a and sentences_b)
    hybrid_score = (
        round((overall_cosine * 0.55) + (lexical_winnowing_score * 0.45), 2)
        if comparable else lexical_winnowing_score
    )
    return {
        "semantic_cosine_score": overall_cosine,
        "lexical_winnowing_score": lexical_winnowing_score,
        "hybrid_plagiarism_score": hybrid_score,
        "aligned_sentence_pairs_count": len(alignments),
        "sentence_alignments": alignments[:10],
        "vector_dimension": EMBEDDING_DIM,
        "engine_mode": mode,
        "mode_note": MODE_NOTES[mode],
        "neural_model_active": mode == MODE_SBERT,
        "model_architecture": _model_name or HASHING_MODEL_NAME,
        "evidence_note": None if comparable else "One text has no complete sentence, so no vector comparison was made.",
        "latency_ms": round((time.perf_counter() - start_time) * 1000.0, 2)
    }
