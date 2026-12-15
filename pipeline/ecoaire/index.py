import uuid
from pathlib import Path

from fastembed import SparseTextEmbedding
from qdrant_client import QdrantClient, models

from .config import load_papers, path_for
from .llm import embed_texts
from .schemas import Chunk

COLLECTION = "chunks"
VECTOR_SIZE = 3072
_SPARSE_MODEL = None


def _sparse_model() -> SparseTextEmbedding:
    global _SPARSE_MODEL
    if _SPARSE_MODEL is None:
        _SPARSE_MODEL = SparseTextEmbedding(model_name="Qdrant/bm25")
    return _SPARSE_MODEL


def _chunk_files(doc_ids: list[str] | None = None) -> list[Path]:
    if doc_ids is None:
        doc_ids = [paper["id"] for paper in load_papers()["papers"]]
    return [
        path_for("work", "chunks", f"{doc_id}.jsonl")
        for doc_id in doc_ids
        if path_for("work", "chunks", f"{doc_id}.jsonl").exists()
    ]


def _load_chunks(doc_ids: list[str] | None = None) -> list[Chunk]:
    chunks = []
    for path in _chunk_files(doc_ids):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                chunks.append(Chunk.model_validate_json(line))
    return chunks


def _sparse_vector(embedding) -> models.SparseVector:
    return models.SparseVector(
        indices=[int(index) for index in embedding.indices],
        values=[float(value) for value in embedding.values],
    )


def index_chunks(doc_ids: list[str] | None = None) -> int:
    requested_doc_ids = (
        doc_ids
        if doc_ids is not None
        else [paper["id"] for paper in load_papers()["papers"]]
    )
    requested_doc_ids = list(dict.fromkeys(requested_doc_ids))
    chunks = _load_chunks(requested_doc_ids)
    if not chunks:
        raise ValueError("No chunks found under data/work/chunks")

    work = path_for("work")
    work.mkdir(parents=True, exist_ok=True)
    client = QdrantClient(path=str(work / "qdrant"))
    try:
        if not client.collection_exists(COLLECTION):
            client.create_collection(
                collection_name=COLLECTION,
                vectors_config={
                    "dense": models.VectorParams(
                        size=VECTOR_SIZE,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    "bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            )

        texts = [chunk.text for chunk in chunks]
        dense_vectors = embed_texts(texts)
        sparse_vectors = list(_sparse_model().passage_embed(texts))
        if len(dense_vectors) != len(chunks) or len(sparse_vectors) != len(chunks):
            raise RuntimeError("Embedding count does not match chunk count")

        points = []
        for chunk, dense, sparse in zip(chunks, dense_vectors, sparse_vectors):
            point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id))
            points.append(
                models.PointStruct(
                    id=point_id,
                    vector={"dense": dense, "bm25": _sparse_vector(sparse)},
                    payload=chunk.model_dump(mode="json", exclude={"text"}),
                )
            )
        batch_size = 64
        for doc_id in requested_doc_ids:
            client.delete(
                collection_name=COLLECTION,
                points_selector=models.FilterSelector(
                    filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key="doc_id",
                                match=models.MatchValue(value=doc_id),
                            )
                        ]
                    )
                ),
                wait=True,
            )
        for start in range(0, len(points), batch_size):
            client.upsert(
                collection_name=COLLECTION,
                points=points[start : start + batch_size],
                wait=True,
            )
    finally:
        client.close()
    return len(chunks)


def index_all() -> int:
    return index_chunks()
