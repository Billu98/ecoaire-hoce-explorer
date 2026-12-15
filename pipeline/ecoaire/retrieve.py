from collections import defaultdict
from typing import Any

from fastembed import SparseTextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient, models

from .config import load_config, path_for
from .index import COLLECTION, _sparse_vector
from .llm import embed_texts

_SPARSE_MODEL = None
_RERANKER = None


def _sparse_model() -> SparseTextEmbedding:
    global _SPARSE_MODEL
    if _SPARSE_MODEL is None:
        _SPARSE_MODEL = SparseTextEmbedding(model_name="Qdrant/bm25")
    return _SPARSE_MODEL


def _reranker() -> TextCrossEncoder:
    global _RERANKER
    if _RERANKER is None:
        _RERANKER = TextCrossEncoder(model_name=load_config()["reranker"])
    return _RERANKER


def rrf(
    ranked_id_lists: list[list[str]], *, rank_constant: int = 60
) -> list[tuple[str, float]]:
    scores: dict[str, float] = defaultdict(float)
    for ranked_ids in ranked_id_lists:
        for rank, chunk_id in enumerate(ranked_ids, start=1):
            scores[chunk_id] += 1.0 / (rank_constant + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


def _query_filter(doc_id: str, kinds: list[str] | None) -> models.Filter:
    conditions = [
        models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))
    ]
    if kinds:
        conditions.append(
            models.FieldCondition(key="kind", match=models.MatchAny(any=kinds))
        )
    return models.Filter(must=conditions)


def hybrid_search(
    queries: list[str],
    doc_id: str,
    k: int = 8,
    prefetch: int = 50,
    kinds: list[str] | None = None,
    rerank_query: str | None = None,
) -> list[dict[str, Any]]:
    if not queries:
        return []
    client = QdrantClient(path=str(path_for("work", "qdrant")))
    ranked_lists = []
    payload_by_id: dict[str, dict[str, Any]] = {}
    query_filter = _query_filter(doc_id, kinds)
    try:
        for query in queries:
            dense = embed_texts([query])[0]
            sparse = next(iter(_sparse_model().query_embed(query)))
            response = client.query_points(
                collection_name=COLLECTION,
                prefetch=[
                    models.Prefetch(
                        query=dense,
                        using="dense",
                        limit=prefetch,
                        filter=query_filter,
                    ),
                    models.Prefetch(
                        query=_sparse_vector(sparse),
                        using="bm25",
                        limit=prefetch,
                        filter=query_filter,
                    ),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                query_filter=query_filter,
                limit=prefetch,
                with_payload=True,
                with_vectors=False,
            )
            ranked_ids = []
            for point in response.points:
                payload = point.payload or {}
                chunk_id = payload.get("chunk_id")
                if chunk_id is not None:
                    ranked_ids.append(chunk_id)
                    payload_by_id[chunk_id] = payload
            ranked_lists.append(ranked_ids)
    finally:
        client.close()

    fused = rrf(ranked_lists)[:30]
    if not fused:
        return []
    fused_ids = [chunk_id for chunk_id, _ in fused]
    rerank_text = rerank_query or " ".join(queries)
    rerank_scores = list(
        _reranker().rerank(
            rerank_text,
            [str(payload_by_id[chunk_id].get("body", "")) for chunk_id in fused_ids],
        )
    )
    rrf_scores = dict(fused)
    ordered = sorted(
        zip(fused_ids, rerank_scores),
        key=lambda item: item[1],
        reverse=True,
    )[:k]
    return [
        {
            "chunk_id": chunk_id,
            "kind": payload_by_id[chunk_id].get("kind"),
            "block_ids": payload_by_id[chunk_id].get("block_ids", []),
            "pages_journal": payload_by_id[chunk_id].get("pages_journal", []),
            "pages_pdf": payload_by_id[chunk_id].get("pages_pdf", []),
            "section_path": payload_by_id[chunk_id].get("section_path", []),
            "body": payload_by_id[chunk_id].get("body", ""),
            "rrf_score": rrf_scores[chunk_id],
            "rerank_score": float(score),
        }
        for chunk_id, score in ordered
    ]
