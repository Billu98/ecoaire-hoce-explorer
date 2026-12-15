import argparse
import json

from .chunk import chunk_document
from .config import load_papers
from .index import index_chunks
from .ingest import ingest_document
from .llm import call_counts
from .retrieve import hybrid_search


def _paper_ids(doc_ids: list[str] | None) -> list[str]:
    return doc_ids or [paper["id"] for paper in load_papers()["papers"]]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ecoaire")
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name in ("ingest", "chunk", "index", "all"):
        command = subparsers.add_parser(name)
        command.add_argument("--doc", action="append")

    search = subparsers.add_parser("search")
    search.add_argument("--doc", required=True)
    search.add_argument("--q", action="append", required=True)
    search.add_argument("-k", type=int, default=8)
    search.add_argument("--prefetch", type=int, default=50)
    search.add_argument("--kind", action="append", dest="kinds")
    search.add_argument("--rerank-query")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    doc_ids = _paper_ids(getattr(args, "doc", None))
    if args.command == "ingest":
        for doc_id in doc_ids:
            document = ingest_document(doc_id)
            print(f"{doc_id}: {len(document.blocks)} blocks")
    elif args.command == "chunk":
        for doc_id in doc_ids:
            chunks = chunk_document(doc_id)
            print(f"{doc_id}: {len(chunks)} chunks")
    elif args.command == "index":
        print(f"Indexed {index_chunks(doc_ids)} chunks")
    elif args.command == "all":
        for doc_id in doc_ids:
            document = ingest_document(doc_id)
            chunks = chunk_document(doc_id)
            print(f"{doc_id}: {len(document.blocks)} blocks, {len(chunks)} chunks")
        print(f"Indexed {index_chunks(doc_ids)} chunks")
        print(json.dumps(call_counts(), sort_keys=True))
    elif args.command == "search":
        results = hybrid_search(
            args.q,
            doc_id=args.doc,
            k=args.k,
            prefetch=args.prefetch,
            kinds=args.kinds,
            rerank_query=args.rerank_query,
        )
        print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0
