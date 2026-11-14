"""
Veritas Vector Index
An in-memory index for each institution, with exact cosine search on the CPU.

- With FAISS installed, search uses faiss.IndexFlatIP. Without it, search uses NumPy.
  Both are exact, and every search result names the path in `search_backend`.
- Documents live in fixed-size slabs. A delete clears the vector and the metadata at
  once and marks the slot in a bitmap. The FAISS copy is rebuilt before the next
  search or save, so a deleted vector is never returned and never written to disk.
- No GPU code runs here. Search does not use the slab clusters to skip documents.
"""

import json
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

try:
    import faiss
    FAISS_AVAILABLE = True
except ImportError:
    faiss = None
    FAISS_AVAILABLE = False

from core.semantic_vector import (
    EMBEDDING_DIM,
    MODE_SBERT,
    compute_cosine_similarity,
    generate_sentence_embedding,
    get_engine_mode,
)

# Hashed vectors score lower than model vectors for the same relation
DEFAULT_THRESHOLDS = {MODE_SBERT: 60.0}
DEFAULT_HASHING_THRESHOLD = 35.0


class SlabNode:
    """A fixed-capacity block of vectors with a bitmap of the active slots."""

    def __init__(self, slab_id: int, capacity: int = 32):
        self.slab_id = slab_id
        self.capacity = capacity
        self.vectors: List[Tuple[str, List[float], Dict[str, Any]]] = []  # (doc_id, vector, metadata)
        self.bitmap: int = 0  # 1 bit per vector: 1 = active, 0 = deleted

    def insert(self, doc_id: str, vector: List[float], meta: Dict[str, Any]) -> bool:
        if len(self.vectors) >= self.capacity:
            return False
        self.bitmap |= 1 << len(self.vectors)
        self.vectors.append((doc_id, vector, meta))
        return True

    def delete(self, doc_id: str) -> bool:
        """Clears the slot and its content. The other slots do not move."""
        for i, (d_id, _, _) in enumerate(self.vectors):
            if d_id == doc_id and self.bitmap & (1 << i):
                self.bitmap &= ~(1 << i)
                self.vectors[i] = ("", [], {})
                return True
        return False

    def get_active_vectors(self) -> List[Tuple[str, List[float], Dict[str, Any]]]:
        return [item for i, item in enumerate(self.vectors) if self.bitmap & (1 << i)]


class IVFFlatIndexSDMA:
    """
    Slab storage grouped by nearest centroid, with an exact flat search on top.
    The class name is kept for existing callers.
    """

    def __init__(self, num_centroids: int = 8, slab_capacity: int = 32, institution_id: str = "default"):
        self.institution_id = institution_id
        self.num_centroids = num_centroids
        self.slab_capacity = slab_capacity
        self.dimension = EMBEDDING_DIM
        self.centroids: List[List[float]] = []
        self.inverted_lists: Dict[int, List[SlabNode]] = {}  # centroid_idx -> list of slabs
        self.doc_to_centroid: Dict[str, int] = {}
        self.total_indexed_count = 0
        self._lock = threading.RLock()

        self.faiss_available = FAISS_AVAILABLE
        self.faiss_index = faiss.IndexFlatIP(self.dimension) if FAISS_AVAILABLE else None
        self.faiss_id_map: List[str] = []
        self._faiss_stale = False  # True after a delete, until the next rebuild

        self._init_centroids()

    def _init_centroids(self):
        """Makes fixed random centroids. They only choose a slab for storage."""
        self.centroids = np.random.default_rng(0).normal(size=(self.num_centroids, self.dimension)).tolist()
        for i in range(self.num_centroids):
            self.inverted_lists[i] = [SlabNode(slab_id=0, capacity=self.slab_capacity)]

    def _find_nearest_centroid(self, vector: List[float]) -> int:
        similarities = [compute_cosine_similarity(vector, c) for c in self.centroids]
        return similarities.index(max(similarities))

    def _store(self, doc_id: str, vector: List[float], meta: Dict[str, Any]) -> int:
        """Puts one document in a slab. Returns the centroid index."""
        centroid_idx = self._find_nearest_centroid(vector)
        slabs = self.inverted_lists[centroid_idx]
        if not slabs[-1].insert(doc_id, vector, meta):
            slabs.append(SlabNode(slab_id=len(slabs), capacity=self.slab_capacity))
            slabs[-1].insert(doc_id, vector, meta)
        self.doc_to_centroid[doc_id] = centroid_idx
        self.total_indexed_count += 1
        return centroid_idx

    def _active_documents(self) -> List[Tuple[str, List[float], Dict[str, Any]]]:
        return [item for slabs in self.inverted_lists.values() for slab in slabs for item in slab.get_active_vectors()]

    def _refresh_faiss(self) -> None:
        """Rebuilds the FAISS index from the active slab entries after a delete."""
        if self.faiss_index is None or not self._faiss_stale:
            return
        documents = self._active_documents()
        self.faiss_index.reset()
        if documents:
            self.faiss_index.add(np.array([vec for _, vec, _ in documents], dtype=np.float32))
        self.faiss_id_map = [doc_id for doc_id, _, _ in documents]
        self._faiss_stale = False

    def add_document(self, doc_id: str, text: str, metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Embeds and stores a document. A document with the same ID is replaced."""
        start_time = time.perf_counter()
        vector = generate_sentence_embedding(text, self.dimension)
        meta = {
            **(metadata or {}),
            "text_snippet": text[:200],
            "timestamp": time.time(),
            "institution_id": self.institution_id,
        }
        with self._lock:
            replaced = doc_id in self.doc_to_centroid
            if replaced:
                self.delete_document(doc_id)
            centroid_idx = self._store(doc_id, vector, meta)
            if self.faiss_index is not None and not self._faiss_stale:
                self.faiss_index.add(np.array([vector], dtype=np.float32))
                self.faiss_id_map.append(doc_id)
            self._refresh_faiss()

            return {
                "status": "INDEXED",
                "doc_id": doc_id,
                "replaced_existing": replaced,
                "centroid_id": centroid_idx,
                "faiss_indexed": self.faiss_index is not None,
                "faiss_total_vectors": self.faiss_index.ntotal if self.faiss_index is not None else 0,
                "embedding_mode": get_engine_mode(),
                "latency_ms": round((time.perf_counter() - start_time) * 1000.0, 3),
                "total_indexed": self.total_indexed_count,
                "institution_id": self.institution_id
            }

    def delete_document(self, doc_id: str) -> Dict[str, Any]:
        """Clears a document from its slab. The FAISS copy is rebuilt before the next use."""
        start_time = time.perf_counter()
        with self._lock:
            if doc_id not in self.doc_to_centroid:
                return {"status": "NOT_FOUND", "doc_id": doc_id, "latency_ms": 0.0}

            deleted = any(slab.delete(doc_id) for slab in self.inverted_lists[self.doc_to_centroid.pop(doc_id)])
            if deleted:
                self.total_indexed_count -= 1
                self._faiss_stale = self.faiss_index is not None

            return {
                "status": "DELETED_SDMA_TOMBSTONE" if deleted else "FAILED",
                "doc_id": doc_id,
                "latency_ms": round((time.perf_counter() - start_time) * 1000.0, 4),
                "memory_reallocation_avoided": True,
                "faiss_rebuild_pending": self._faiss_stale,
            }

    def search(
        self,
        query_text: str,
        n_probe: int = 3,
        top_k: int = 5,
        threshold: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Returns the nearest documents at or above the threshold. The search is exact
        and scans every active vector. `n_probe` is accepted for old callers and has
        no effect. Without a threshold, the default for the embedding mode applies.
        """
        start_time = time.perf_counter()
        query_vec = np.array([generate_sentence_embedding(query_text, self.dimension)], dtype=np.float32)
        if threshold is None:
            threshold = DEFAULT_THRESHOLDS.get(get_engine_mode(), DEFAULT_HASHING_THRESHOLD)
        top_k = max(1, top_k)

        with self._lock:
            self._refresh_faiss()
            documents = self._active_documents()
            metadata = {doc_id: meta for doc_id, _, meta in documents}
            hits: List[Tuple[str, float]] = []
            if documents and self.faiss_index is not None:
                scores, positions = self.faiss_index.search(query_vec, min(top_k, self.faiss_index.ntotal))
                hits = [(self.faiss_id_map[p], float(s)) for s, p in zip(scores[0], positions[0]) if p >= 0]
            elif documents:
                scores = np.array([vec for _, vec, _ in documents], dtype=np.float32) @ query_vec[0]
                order = np.argsort(-scores, kind="stable")[:top_k]
                hits = [(documents[i][0], float(scores[i])) for i in order]

            matches = []
            for doc_id, score in hits:
                percent = round(max(0.0, min(1.0, score)) * 100.0, 2)
                if percent >= threshold:
                    matches.append({
                        "doc_id": doc_id,
                        "similarity_score": percent,
                        "centroid_cluster": self.doc_to_centroid[doc_id],
                        "metadata": metadata[doc_id]
                    })

            return {
                "query_snippet": query_text[:120],
                "n_probe": n_probe,
                "n_probe_applied": False,
                "probed_clusters": sorted(set(self.doc_to_centroid.values())),
                "probed_vector_count": len(documents),
                "total_corpus_count": self.total_indexed_count,
                "threshold": threshold,
                "matches_found": len(matches),
                "matches": matches,
                "search_backend": "faiss.IndexFlatIP" if self.faiss_index is not None else "numpy",
                "search_is_exact": True,
                "embedding_mode": get_engine_mode(),
                "faiss_native_active": self.faiss_index is not None,
                "search_latency_ms": round((time.perf_counter() - start_time) * 1000.0, 3)
            }

    def save_index(self, directory: str) -> str:
        """Writes the FAISS index and a JSON file with the IDs and metadata."""
        if self.faiss_index is None:
            return "FAISS not available for disk serialization."
        os.makedirs(directory, exist_ok=True)
        safe_name = re.sub(r"[^\w.-]", "_", self.institution_id)
        index_file = os.path.join(directory, f"faiss_{safe_name}.index")
        with self._lock:
            self._refresh_faiss()
            metadata = {doc_id: meta for doc_id, _, meta in self._active_documents()}
            faiss.write_index(self.faiss_index, index_file)
            with open(index_file + ".json", "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "embedding_mode": get_engine_mode(),
                        "documents": [{"doc_id": d, "metadata": metadata[d]} for d in self.faiss_id_map],
                    },
                    f,
                    default=str,
                )
        return index_file

    def load_index(self, index_file: str) -> bool:
        """
        Replaces the content of this index with a saved one. Returns False when the
        files are missing, do not agree, or come from another embedding mode.
        """
        sidecar = index_file + ".json"
        if self.faiss_index is None or not os.path.exists(index_file) or not os.path.exists(sidecar):
            return False
        loaded = faiss.read_index(index_file)
        with open(sidecar, encoding="utf-8") as f:
            saved = json.load(f)
        documents = saved["documents"]
        if (
            loaded.d != self.dimension
            or loaded.ntotal != len(documents)
            or saved["embedding_mode"] != get_engine_mode()
        ):
            return False

        with self._lock:
            self.inverted_lists = {i: [SlabNode(0, self.slab_capacity)] for i in range(self.num_centroids)}
            self.doc_to_centroid = {}
            self.total_indexed_count = 0
            for position, item in enumerate(documents):
                self._store(item["doc_id"], loaded.reconstruct(position).tolist(), item["metadata"])
            self.faiss_index = loaded
            self.faiss_id_map = [item["doc_id"] for item in documents]
            self._faiss_stale = False
        return True


# One index for each institution
_INSTITUTION_INDICES: Dict[str, IVFFlatIndexSDMA] = {}
_INDICES_LOCK = threading.Lock()


def get_institution_index(institution_id: str = "default") -> IVFFlatIndexSDMA:
    """Returns the index of an institution. Creates it on the first call."""
    with _INDICES_LOCK:
        if institution_id not in _INSTITUTION_INDICES:
            _INSTITUTION_INDICES[institution_id] = IVFFlatIndexSDMA(institution_id=institution_id)
        return _INSTITUTION_INDICES[institution_id]


# Global singleton instance for backward compatibility
global_vector_index = get_institution_index("default")
