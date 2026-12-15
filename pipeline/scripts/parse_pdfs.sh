#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
PAPERS_FILE="$REPO_ROOT/data/papers.yaml"
PARSED_ROOT="$REPO_ROOT/data/parsed"

PARSER_PYTHON="${PARSER_PYTHON:-python3}"
MARKER_CMD="${MARKER_CMD:-marker_single}"
MINERU_CMD="${MINERU_CMD:-mineru}"
GROBID_IMAGE="${GROBID_IMAGE:-lfoppiano/grobid:0.8.2.1-crf}"
GROBID_PORT="${GROBID_PORT:-8070}"
GROBID_URL="http://127.0.0.1:${GROBID_PORT}"

usage() {
    printf 'Usage: %s [--doc PAPER_ID]\n' "${0##*/}" >&2
}

doc_filter=""
while (($#)); do
    case "$1" in
        --doc)
            if (($# < 2)) || [[ -n "$doc_filter" ]]; then
                usage
                exit 2
            fi
            doc_filter="$2"
            shift 2
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        *)
            usage
            exit 2
            ;;
    esac
done

paper_rows="$("$PARSER_PYTHON" - "$PAPERS_FILE" "$doc_filter" <<'PY'
import sys
from pathlib import Path

import yaml

papers_path = Path(sys.argv[1])
requested_id = sys.argv[2]
papers = yaml.safe_load(papers_path.read_text(encoding="utf-8")).get("papers", [])
matches = [paper for paper in papers if not requested_id or paper["id"] == requested_id]
if requested_id and not matches:
    raise SystemExit(f"Unknown paper id in {papers_path}: {requested_id}")
for paper in matches:
    print(f'{paper["id"]}\t{paper["pdf"]}')
PY
)"

paper_ids=()
pdf_paths=()
while IFS=$'\t' read -r paper_id pdf_relpath; do
    [[ -n "$paper_id" ]] || continue
    paper_ids+=("$paper_id")
    pdf_paths+=("$REPO_ROOT/$pdf_relpath")
done <<< "$paper_rows"

if ((${#paper_ids[@]} == 0)); then
    printf 'No papers found in %s\n' "$PAPERS_FILE" >&2
    exit 1
fi

grobid_ids=()
grobid_pdfs=()
grobid_paths=()

for index in "${!paper_ids[@]}"; do
    paper_id="${paper_ids[$index]}"
    pdf_path="${pdf_paths[$index]}"
    pdf_stem="$(basename -- "$pdf_path")"
    pdf_stem="${pdf_stem%.*}"

    if [[ ! -f "$pdf_path" ]]; then
        printf 'Missing PDF for %s: %s\n' "$paper_id" "$pdf_path" >&2
        exit 1
    fi

    marker_dir="$PARSED_ROOT/marker/$paper_id"
    marker_json="$marker_dir/$paper_id.json"
    marker_markdown="$marker_dir/$paper_id.md"
    legacy_markdown="$PARSED_ROOT/marker/$paper_id.md"
    mkdir -p "$marker_dir"

    if [[ -f "$marker_json" ]]; then
        printf '[skip] Marker JSON %s exists\n' "$marker_json"
    else
        command -v "$MARKER_CMD" >/dev/null || {
            printf 'Marker command not found: %s\n' "$MARKER_CMD" >&2
            exit 1
        }
        printf '[run] Marker JSON for %s\n' "$paper_id"
        "$MARKER_CMD" "$pdf_path" --output_dir "$PARSED_ROOT/marker" --output_format json
        [[ -f "$marker_json" ]] || {
            printf 'Marker did not create %s\n' "$marker_json" >&2
            exit 1
        }
    fi

    if [[ -f "$marker_markdown" || -f "$legacy_markdown" ]]; then
        printf '[skip] Marker Markdown for %s exists\n' "$paper_id"
    else
        command -v "$MARKER_CMD" >/dev/null || {
            printf 'Marker command not found: %s\n' "$MARKER_CMD" >&2
            exit 1
        }
        printf '[run] Marker Markdown for %s\n' "$paper_id"
        "$MARKER_CMD" "$pdf_path" --output_dir "$PARSED_ROOT/marker" --output_format markdown
        [[ -f "$marker_markdown" ]] || {
            printf 'Marker did not create %s\n' "$marker_markdown" >&2
            exit 1
        }
    fi

    grobid_path="$PARSED_ROOT/grobid/$paper_id/$paper_id.tei.xml"
    if [[ -f "$grobid_path" ]]; then
        printf '[skip] GROBID TEI %s exists\n' "$grobid_path"
    else
        grobid_ids+=("$paper_id")
        grobid_pdfs+=("$pdf_path")
        grobid_paths+=("$grobid_path")
    fi

    mineru_dir="$PARSED_ROOT/mineru/$paper_id"
    mineru_content="$mineru_dir/content_list.json"
    mineru_middle="$mineru_dir/middle.json"
    mineru_auto_dir="$mineru_dir/$pdf_stem/auto"
    mineru_source_content="$mineru_auto_dir/${pdf_stem}_content_list.json"
    mineru_source_middle="$mineru_auto_dir/${pdf_stem}_middle.json"

    if [[ -f "$mineru_content" && -f "$mineru_middle" ]]; then
        printf '[skip] MinerU content_list.json and middle.json for %s exist\n' "$paper_id"
        continue
    fi

    if { [[ ! -f "$mineru_content" && ! -f "$mineru_source_content" ]] ||
         [[ ! -f "$mineru_middle" && ! -f "$mineru_source_middle" ]]; }; then
        command -v "$MINERU_CMD" >/dev/null || {
            printf 'MinerU command not found: %s\n' "$MINERU_CMD" >&2
            exit 1
        }
        mkdir -p "$mineru_dir"
        printf '[run] MinerU for %s\n' "$paper_id"
        "$MINERU_CMD" \
            -p "$pdf_path" \
            -o "$mineru_dir" \
            -b pipeline \
            -m auto \
            -d cpu \
            -f true \
            -t true
    fi

    mkdir -p "$mineru_dir"
    if [[ ! -f "$mineru_content" ]]; then
        [[ -f "$mineru_source_content" ]] || {
            printf 'MinerU content list missing for %s: %s\n' \
                "$paper_id" "$mineru_source_content" >&2
            exit 1
        }
        cp "$mineru_source_content" "$mineru_content"
    fi
    if [[ ! -f "$mineru_middle" ]]; then
        [[ -f "$mineru_source_middle" ]] || {
            printf 'MinerU middle JSON missing for %s: %s\n' \
                "$paper_id" "$mineru_source_middle" >&2
            exit 1
        }
        cp "$mineru_source_middle" "$mineru_middle"
    fi
    printf '[ready] MinerU table inputs at %s\n' "$mineru_dir"
done

if ((${#grobid_ids[@]})); then
    command -v docker >/dev/null || {
        printf 'Docker command not found\n' >&2
        exit 1
    }
    command -v curl >/dev/null || {
        printf 'curl command not found\n' >&2
        exit 1
    }

    container_name="ecoaire-grobid-$$"
    grobid_started=0
    cleanup_grobid() {
        if ((grobid_started)); then
            docker stop "$container_name" >/dev/null 2>&1 || true
        fi
    }
    trap cleanup_grobid EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    printf '[run] GROBID container %s\n' "$GROBID_IMAGE"
    docker run --rm --detach \
        --name "$container_name" \
        --publish "127.0.0.1:${GROBID_PORT}:8070" \
        "$GROBID_IMAGE" >/dev/null
    grobid_started=1

    ready=0
    for _ in {1..90}; do
        if curl --fail --silent "$GROBID_URL/api/isalive" >/dev/null; then
            ready=1
            break
        fi
        sleep 1
    done
    if ((!ready)); then
        docker logs --tail 50 "$container_name" >&2 || true
        printf 'GROBID did not become ready at %s\n' "$GROBID_URL" >&2
        exit 1
    fi

    for index in "${!grobid_ids[@]}"; do
        paper_id="${grobid_ids[$index]}"
        pdf_path="${grobid_pdfs[$index]}"
        grobid_path="${grobid_paths[$index]}"
        mkdir -p "$(dirname -- "$grobid_path")"
        temp_path="$(mktemp "$(dirname -- "$grobid_path")/.${paper_id}.XXXXXX")"
        printf '[run] GROBID processFulltextDocument for %s\n' "$paper_id"
        if ! curl --fail --silent --show-error --max-time 1800 \
            --form "input=@${pdf_path}" \
            --form 'teiCoordinates=figure,table,formula' \
            "$GROBID_URL/api/processFulltextDocument" \
            --output "$temp_path"; then
            rm -f "$temp_path"
            exit 1
        fi
        if ! grep -q '<TEI' "$temp_path"; then
            rm -f "$temp_path"
            printf 'GROBID returned no TEI document for %s\n' "$paper_id" >&2
            exit 1
        fi
        if [[ -e "$grobid_path" ]]; then
            rm -f "$temp_path"
            printf '[skip] GROBID TEI %s appeared during parsing\n' "$grobid_path"
        else
            mv "$temp_path" "$grobid_path"
            printf '[ready] GROBID TEI %s\n' "$grobid_path"
        fi
    done
fi
