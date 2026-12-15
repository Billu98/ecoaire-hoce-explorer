import base64
import hashlib
import json
import os
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from openai import OpenAI

from .config import ROOT, model_config, path_for

_COUNTER_LOCK = threading.Lock()
_COUNTERS_PATH = path_for("work", "cache", "call_counts.json")


@lru_cache(maxsize=1)
def _client() -> OpenAI:
    return OpenAI()


def _key(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _update_counts(**increments: int) -> None:
    with _COUNTER_LOCK:
        counts = {}
        if _COUNTERS_PATH.exists():
            counts = json.loads(_COUNTERS_PATH.read_text(encoding="utf-8"))
        for key, increment in increments.items():
            counts[key] = counts.get(key, 0) + increment
        _atomic_json(_COUNTERS_PATH, counts)


def call_counts() -> dict[str, Any]:
    counts = (
        json.loads(_COUNTERS_PATH.read_text(encoding="utf-8"))
        if _COUNTERS_PATH.exists()
        else {}
    )
    roles = ("context", "planner", "extractor", "support_check", "figure", "comparer", "judge")
    counts.setdefault("context_api_calls", 0)
    counts.setdefault("context_cache_hits", 0)
    counts.setdefault("embedding_api_calls", 0)
    counts.setdefault("embedding_items", 0)
    counts.setdefault("embedding_cache_hits", 0)
    counts["api_calls_by_role"] = {
        role: counts.get(f"{role}_api_calls", 0) for role in roles
    }
    counts["cache_hits_by_role"] = {
        role: counts.get(f"{role}_cache_hits", 0) for role in roles
    }
    return counts


def generate_text(
    prompt: str,
    *,
    role: str = "context",
    reasoning_effort: str | None = None,
) -> str:
    config = model_config(role)
    effort = reasoning_effort if reasoning_effort is not None else config.effort
    key = _key({"model": config.name, "effort": effort, "prompt": prompt})
    cache_path = path_for("work", "cache", "responses", f"{key}.json")
    if cache_path.exists():
        _update_counts(**{f"{role}_cache_hits": 1})
        return json.loads(cache_path.read_text(encoding="utf-8"))["text"]

    kwargs: dict[str, Any] = {"model": config.name, "input": prompt}
    if effort is not None:
        kwargs["reasoning"] = {"effort": effort}
    response = _client().responses.create(**kwargs)
    text = response.output_text.strip()
    _atomic_json(cache_path, {"text": text})
    _update_counts(**{f"{role}_api_calls": 1})
    return text


def generate_structured(
    prompt: str,
    schema: dict[str, Any],
    *,
    role: str,
    schema_name: str | None = None,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    config = model_config(role)
    effort = reasoning_effort if reasoning_effort is not None else config.effort
    format_name = schema_name or role
    key = _key(
        {
            "model": config.name,
            "effort": effort,
            "prompt": prompt,
            "schema": schema,
            "schema_name": format_name,
        }
    )
    cache_path = path_for("work", "cache", "responses", f"{key}.json")
    if cache_path.exists():
        _update_counts(**{f"{role}_cache_hits": 1})
        return json.loads(cache_path.read_text(encoding="utf-8"))

    kwargs: dict[str, Any] = {
        "model": config.name,
        "input": prompt,
        "text": {
            "format": {
                "type": "json_schema",
                "name": format_name,
                "schema": schema,
                "strict": True,
            }
        },
    }
    if effort is not None:
        kwargs["reasoning"] = {"effort": effort}
    response = _client().responses.create(**kwargs)
    result = json.loads(response.output_text)
    _atomic_json(cache_path, result)
    _update_counts(**{f"{role}_api_calls": 1})
    return result


def generate_vision_text(
    prompt: str,
    image_path: str | Path,
    *,
    role: str = "figure",
    reasoning_effort: str | None = None,
) -> str:
    config = model_config(role)
    effort = reasoning_effort if reasoning_effort is not None else config.effort
    image = Path(image_path).read_bytes()
    image_hash = hashlib.sha256(image).hexdigest()
    key = _key(
        {
            "model": config.name,
            "effort": effort,
            "prompt": prompt,
            "image_sha256": image_hash,
        }
    )
    cache_path = path_for("work", "cache", "responses", f"{key}.json")
    if cache_path.exists():
        _update_counts(**{f"{role}_cache_hits": 1})
        return json.loads(cache_path.read_text(encoding="utf-8"))["text"]

    data_url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    kwargs: dict[str, Any] = {
        "model": config.name,
        "input": [
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": prompt},
                    {"type": "input_image", "image_url": data_url},
                ],
            }
        ],
    }
    if effort is not None:
        kwargs["reasoning"] = {"effort": effort}
    response = _client().responses.create(**kwargs)
    text = response.output_text.strip()
    _atomic_json(cache_path, {"text": text})
    _update_counts(**{f"{role}_api_calls": 1})
    return text


def embed_texts(texts: list[str], *, batch_size: int = 100) -> list[list[float]]:
    if not texts:
        return []
    config = model_config("embedding")
    model = config.name
    values: dict[str, list[float]] = {}
    missing: dict[str, str] = {}
    cache_dir = path_for("work", "cache", "embeddings")

    for text in texts:
        key = _key({"model": model, "text": text})
        cache_path = cache_dir / f"{key}.json"
        if cache_path.exists():
            values[key] = json.loads(cache_path.read_text(encoding="utf-8"))["embedding"]
            _update_counts(embedding_cache_hits=1)
        else:
            missing.setdefault(key, text)

    missing_items = list(missing.items())
    for start in range(0, len(missing_items), batch_size):
        batch = missing_items[start : start + batch_size]
        response = _client().embeddings.create(
            model=model,
            input=[text for _, text in batch],
        )
        for item in response.data:
            key, _ = batch[item.index]
            embedding = item.embedding
            values[key] = embedding
            _atomic_json(cache_dir / f"{key}.json", {"embedding": embedding})
        _update_counts(embedding_api_calls=1, embedding_items=len(batch))

    return [values[_key({"model": model, "text": text})] for text in texts]
