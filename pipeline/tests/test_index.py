from types import SimpleNamespace

from qdrant_client import QdrantClient, models

from ecoaire import index as index_module
from ecoaire.schemas import Chunk


def _point(point_id: str, doc_id: str, chunk_id: str):
    return models.PointStruct(
        id=point_id,
        vector={
            "dense": [0.1] * index_module.VECTOR_SIZE,
            "bm25": models.SparseVector(indices=[1], values=[1.0]),
        },
        payload={"doc_id": doc_id, "chunk_id": chunk_id},
    )


def test_indexing_doc_preserves_other_documents_in_memory_qdrant(
    monkeypatch, tmp_path
):
    backend = QdrantClient(":memory:")
    backend.create_collection(
        collection_name=index_module.COLLECTION,
        vectors_config={
            "dense": models.VectorParams(
                size=index_module.VECTOR_SIZE,
                distance=models.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            "bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)
        },
    )
    backend.upsert(
        collection_name=index_module.COLLECTION,
        points=[
            _point("00000000-0000-0000-0000-00000000000a", "docA", "docA:c001"),
            _point("00000000-0000-0000-0000-00000000000b", "docB", "docB:old"),
        ],
    )

    class PersistentClient:
        def __getattr__(self, name):
            return getattr(backend, name)

        def close(self):
            pass

    chunk = Chunk(
        chunk_id="docB:c001",
        doc_id="docB",
        kind="text",
        block_ids=["docB:p1:b001"],
        section_path=["Methods"],
        pages_journal=[1],
        pages_pdf=[1],
        body="Body",
        context="Context",
        text="Context\n\nBody",
    )

    class SparseModel:
        def passage_embed(self, texts):
            return [SimpleNamespace(indices=[2], values=[0.5]) for _ in texts]

    monkeypatch.setattr(index_module, "QdrantClient", lambda **kwargs: PersistentClient())
    monkeypatch.setattr(index_module, "_load_chunks", lambda doc_ids: [chunk])
    monkeypatch.setattr(index_module, "_sparse_model", lambda: SparseModel())
    monkeypatch.setattr(index_module, "embed_texts", lambda texts: [[0.2] * 3072])
    monkeypatch.setattr(index_module, "path_for", lambda name, *parts: tmp_path)

    assert index_module.index_chunks(["docB"]) == 1
    points, _ = backend.scroll(
        collection_name=index_module.COLLECTION,
        limit=10,
        with_payload=True,
        with_vectors=False,
    )
    indexed = {
        (point.payload["doc_id"], point.payload["chunk_id"])
        for point in points
    }
    assert indexed == {("docA", "docA:c001"), ("docB", "docB:c001")}
    backend.close()
