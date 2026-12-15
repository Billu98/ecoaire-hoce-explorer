import argparse
import json
from collections import Counter

from .agents.cross_paper import compare_records, map_concepts
from .agents.figures import analyze_figures
from .agents.run import GROUPS, extract_document
from .chunk import chunk_document
from .config import load_papers, path_for
from .evaluate import evaluate_records
from .export import export_data
from .graphs import build_graphs
from .index import index_chunks
from .ingest import ingest_document
from .llm import call_counts, usage_summary
from .retrieve import hybrid_search
from .schemas import Document


def _paper_ids(doc_ids: list[str] | None) -> list[str]:
    return doc_ids or [paper["id"] for paper in load_papers()["papers"]]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ecoaire")
    subparsers = parser.add_subparsers(dest="command", required=True)

    for name in ("ingest", "chunk", "index", "all"):
        command = subparsers.add_parser(name)
        command.add_argument("--doc", action="append")

    extract = subparsers.add_parser("extract")
    extract.add_argument("--doc", required=True)
    extract.add_argument("--group", choices=GROUPS)

    subparsers.add_parser("figures")
    subparsers.add_parser("usage")

    for name in ("compare", "graphs", "evaluate", "export", "run"):
        subparsers.add_parser(name)

    search = subparsers.add_parser("search")
    search.add_argument("--doc", required=True)
    search.add_argument("--q", action="append", required=True)
    search.add_argument("-k", type=int, default=8)
    search.add_argument("--prefetch", type=int, default=50)
    search.add_argument("--kind", action="append", dest="kinds")
    search.add_argument("--rerank-query")
    return parser


def _run_pipeline() -> dict:
    doc_ids = _paper_ids(None)
    calls_before = call_counts()
    ingestion = {}
    chunks = {}
    for doc_id in doc_ids:
        document = ingest_document(doc_id)
        ingestion[doc_id] = len(document.blocks)
    figure_analysis = analyze_figures(doc_ids)
    for doc_id in doc_ids:
        chunk_records = chunk_document(doc_id)
        chunks[doc_id] = dict(Counter(chunk.kind for chunk in chunk_records))
    indexed = index_chunks(doc_ids)

    for doc_id in doc_ids:
        extract_document(doc_id)
    comparison = compare_records(doc_ids)
    concepts = map_concepts(doc_ids)
    graphs = build_graphs(doc_ids)
    evaluation = evaluate_records(doc_ids)
    exported = export_data(doc_ids)
    calls_after = call_counts()

    figure_summary = {}
    extended_data_fig5 = None
    for doc_id in doc_ids:
        document = Document.model_validate_json(
            path_for("work", "documents", f"{doc_id}.json")
            .read_text(encoding="utf-8")
        )
        figures = [block for block in document.blocks if block.type == "figure"]
        figure_summary[doc_id] = {
            "figures": len(figures),
            "synthetic": sum(
                "figure_region_heuristic" in block.flags for block in figures
            ),
            "analyzed": sum(block.derived_description is not None for block in figures),
        }
        if doc_id == "haase2023":
            extended_data_fig5 = next(
                (
                    block.derived_description
                    for block in figures
                    if block.label == "Extended Data Fig. 5"
                ),
                None,
            )
    return {
        "blocks_by_paper": ingestion,
        "chunks_by_kind": chunks,
        "indexed_chunks": indexed,
        "figure_analysis": figure_analysis,
        "figures": figure_summary,
        "haase_extended_data_fig5_description": extended_data_fig5,
        "comparison": comparison,
        "concept_terms": len(concepts.get("terms", [])),
        "graph_nodes": {
            name: len(graph.get("nodes", []))
            for name, graph in graphs.items()
            if isinstance(graph, dict)
        },
        "evaluation": evaluation,
        "api_calls": {
            "by_role": {
                role: calls_after["api_calls_by_role"][role]
                - calls_before["api_calls_by_role"][role]
                for role in calls_after["api_calls_by_role"]
            },
            "cache_hits_by_role": {
                role: calls_after["cache_hits_by_role"][role]
                - calls_before["cache_hits_by_role"][role]
                for role in calls_after["cache_hits_by_role"]
            },
            "embedding_api_calls": calls_after["embedding_api_calls"]
            - calls_before["embedding_api_calls"],
            "embedding_items": calls_after["embedding_items"]
            - calls_before["embedding_items"],
            "embedding_cache_hits": calls_after["embedding_cache_hits"]
            - calls_before["embedding_cache_hits"],
        },
        "export": exported,
    }


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    doc_arg = getattr(args, "doc", None)
    doc_ids = [doc_arg] if isinstance(doc_arg, str) else _paper_ids(doc_arg)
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
    elif args.command == "extract":
        record = extract_document(args.doc, args.group)
        print(
            json.dumps(
                {
                    "doc_id": args.doc,
                    "groups": list(record.get("groups", {})),
                    "path": f"data/work/records/{args.doc}.json",
                },
                indent=2,
            )
        )
    elif args.command == "figures":
        figure_results = analyze_figures(doc_ids)
        chunks = {
            doc_id: len(chunk_document(doc_id)) for doc_id in doc_ids
        }
        indexed = index_chunks(doc_ids)
        print(
            json.dumps(
                {
                    "figures": figure_results,
                    "chunks": chunks,
                    "indexed": indexed,
                },
                indent=2,
            )
        )
    elif args.command == "compare":
        print(json.dumps(compare_records(), indent=2, ensure_ascii=False))
    elif args.command == "graphs":
        graphs = build_graphs()
        print(
            json.dumps(
                {
                    "path": "data/work/graphs.json",
                    "graphs": {
                        name: len(graph.get("nodes", []))
                        if isinstance(graph, dict)
                        else len(graph)
                        for name, graph in graphs.items()
                    },
                },
                indent=2,
            )
        )
    elif args.command == "evaluate":
        print(json.dumps(evaluate_records(), indent=2, ensure_ascii=False))
    elif args.command == "export":
        print(json.dumps(export_data(), indent=2, ensure_ascii=False))
    elif args.command == "usage":
        print(json.dumps(usage_summary(), indent=2, ensure_ascii=False))
    elif args.command == "run":
        print(json.dumps(_run_pipeline(), indent=2, ensure_ascii=False))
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
