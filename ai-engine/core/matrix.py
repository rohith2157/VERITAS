"""
Intra-Cohort Collusion Matrix & Clustering Engine
Computes NxN similarity heatmaps, discovers collusion rings, and detects
original vs. copycat submitters based on submission timestamps.
"""

import time
from datetime import datetime
from typing import Dict, List, Optional
from core.similarity import MIN_TOKENS, PreparedDocument, get_color_tier, score_documents



def compute_cohort_matrix(
    documents: List[Dict],
    k: int = 5,
    w: int = 4,
    collusion_threshold: float = 25.0,
    exclude_quotes: bool = True,
    exclude_bibliography: bool = True,
) -> Dict:
    """
    Computes an NxN pairwise similarity matrix for a batch of student submissions.

    Each document dict should contain:
    - id: unique identifier
    - name: student or document title
    - text: document string content
    - timestamp: optional ISO timestamp for original author identification

    Returns:
    - matrix: NxN table of similarity percentages
    - documents: summary list of processed items with integrity audits
    - pairs: ranked list of all matching pairs above collusion_threshold
    - collusion_clusters: groups of students sharing significant content
    - summary: high-level classroom statistics
    """
    n = len(documents)
    if n == 0:
        return {"error": "No documents provided for cohort analysis"}

    # 1. Pre-process and fingerprint each document in O(N) time
    processed_docs = []
    for doc in documents:
        doc_id = doc.get("id", f"doc_{len(processed_docs)}")
        doc_name = doc.get("name", f"Document {len(processed_docs) + 1}")
        raw_text = doc.get("text", "")
        timestamp = doc.get("timestamp", None)

        prepared = PreparedDocument(
            raw_text,
            doc_name,
            exclude_quotes=exclude_quotes,
            exclude_bibliography=exclude_bibliography,
        )

        processed_docs.append(
            {
                "id": doc_id,
                "name": doc_name,
                "timestamp": timestamp,
                "prepared": prepared,
                "word_count": len(prepared.tokens),
            }
        )

    start_time = time.perf_counter()
    # 2. Compute pairwise similarity matrix
    # matrix[i][j] represents containment of document i in document j
    matrix = [[0.0 for _ in range(n)] for _ in range(n)]
    pairs = []
    collusion_pairs = []

    for i in range(n):
        matrix[i][i] = 100.0
        for j in range(i + 1, n):
            scores = score_documents(processed_docs[i]["prepared"], processed_docs[j]["prepared"], k, w)
            containment = round(scores["a_in_b"] * 100, 2)
            reverse_containment = round(scores["b_in_a"] * 100, 2)
            matrix[i][j] = containment
            matrix[j][i] = reverse_containment

            if scores["common"]:
                jaccard = round(scores["jaccard"] * 100, 2)
                max_score = max(containment, reverse_containment)

                if max_score >= collusion_threshold:
                    # Determine probable original submitter if timestamps exist
                    ts_i = processed_docs[i]["timestamp"]
                    ts_j = processed_docs[j]["timestamp"]
                    suspected_origin = None
                    earlier_author = None
                    direction = "Submission order is not known"
                    time_delta_minutes = None

                    if ts_i and ts_j:
                        try:
                            dt_i = datetime.fromisoformat(ts_i.replace("Z", "+00:00"))
                            dt_j = datetime.fromisoformat(ts_j.replace("Z", "+00:00"))
                            time_delta_minutes = int(abs((dt_j - dt_i).total_seconds()) // 60)
                            if dt_i <= dt_j:
                                suspected_origin = processed_docs[i]["name"]
                                earlier_author = f"{processed_docs[i]['id']} ({processed_docs[i]['name']})"
                                direction = f"{processed_docs[j]['id']} was submitted after {processed_docs[i]['id']} (Patient Zero). Order alone does not prove copying."
                            else:
                                suspected_origin = processed_docs[j]["name"]
                                earlier_author = f"{processed_docs[j]['id']} ({processed_docs[j]['name']})"
                                direction = f"{processed_docs[i]['id']} was submitted after {processed_docs[j]['id']} (Patient Zero). Order alone does not prove copying."
                        except Exception:
                            suspected_origin = processed_docs[i]["name"] if ts_i <= ts_j else processed_docs[j]["name"]
                            earlier_author = f"{processed_docs[i]['id']} ({processed_docs[i]['name']})" if ts_i <= ts_j else f"{processed_docs[j]['id']} ({processed_docs[j]['name']})"

                    collusion_pairs.append(
                        {
                            "doc_a": f"{processed_docs[i]['id']} ({processed_docs[i]['name']})",
                            "doc_b": f"{processed_docs[j]['id']} ({processed_docs[j]['name']})",
                            "similarity_score": max_score,
                            "earlier_author": earlier_author,
                            "time_delta_minutes": time_delta_minutes,
                            "direction": direction,
                        }
                    )

                    pairs.append(
                        {
                            "doc_a_id": processed_docs[i]["id"],
                            "doc_a_name": processed_docs[i]["name"],
                            "doc_b_id": processed_docs[j]["id"],
                            "doc_b_name": processed_docs[j]["name"],
                            "similarity_score": max_score,
                            "jaccard_score": jaccard,
                            "containment_a_in_b": containment,
                            "containment_b_in_a": reverse_containment,
                            "color_tier": get_color_tier(max_score),
                            "suspected_original_submitter": suspected_origin,
                            "time_delta_minutes": time_delta_minutes,
                            "evidence": scores["evidence"],
                        }
                    )

    # Sort pairs by highest similarity descending
    pairs.sort(key=lambda x: x["similarity_score"], reverse=True)
    collusion_pairs.sort(key=lambda x: x["similarity_score"], reverse=True)

    # 3. Graph clustering to identify Collusion Rings (connected components)
    adjacency: Dict[str, set] = {doc["id"]: set() for doc in processed_docs}
    for p in pairs:
        if p["similarity_score"] >= collusion_threshold:
            adjacency[p["doc_a_id"]].add(p["doc_b_id"])
            adjacency[p["doc_b_id"]].add(p["doc_a_id"])

    visited = set()
    clusters = []
    for doc in processed_docs:
        d_id = doc["id"]
        if d_id not in visited and len(adjacency[d_id]) > 0:
            cluster_members = []
            queue = [d_id]
            visited.add(d_id)

            while queue:
                curr = queue.pop(0)
                curr_doc = next(d for d in processed_docs if d["id"] == curr)
                cluster_members.append(
                    {
                        "id": curr,
                        "name": curr_doc["name"],
                        "timestamp": curr_doc["timestamp"],
                    }
                )
                for neighbor in adjacency[curr]:
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append(neighbor)

            if len(cluster_members) > 1:
                # Sort cluster members by timestamp to find patient zero
                if all(m.get("timestamp") for m in cluster_members):
                    cluster_members.sort(key=lambda x: x["timestamp"])

                clusters.append(
                    {
                        "cluster_id": f"ring_{len(clusters) + 1}",
                        "size": len(cluster_members),
                        "members": cluster_members,
                        "patient_zero": cluster_members[0]["name"]
                        if cluster_members[0].get("timestamp")
                        else "Unknown",
                    }
                )

    # 4. Compile high-level stats
    all_scores = [p["similarity_score"] for p in pairs]
    avg_collusion = round(sum(all_scores) / len(all_scores), 2) if all_scores else 0.0
    latency_ms = round((time.perf_counter() - start_time) * 1000, 2)

    return {
        "status": "success",
        "cohort_size": n,
        "execution_time_ms": latency_ms,
        "document_headers": [
            {"id": d["id"], "name": d["name"]} for d in processed_docs
        ],
        "similarity_matrix": matrix,
        "collusion_pairs": collusion_pairs,
        "flagged_pairs": pairs,
        "collusion_clusters": clusters,
        "summary": {
            "total_documents": n,
            "flagged_pair_count": len(pairs),
            "collusion_cluster_count": len(clusters),
            "highest_similarity_pair": pairs[0] if pairs else None,
            "average_flagged_similarity": avg_collusion,
            "collusion_threshold_applied": collusion_threshold,
            "low_evidence_documents": [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "word_count": d["word_count"],
                    "note": "This text is too short for a reliable comparison. A low score is not evidence of original work.",
                }
                for d in processed_docs
                if d["word_count"] < max(k, MIN_TOKENS)
            ],
        },
    }

