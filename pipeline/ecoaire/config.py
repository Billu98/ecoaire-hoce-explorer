from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config.yaml"
PAPERS_PATH = ROOT / "data" / "papers.yaml"


@dataclass(frozen=True)
class ModelConfig:
    name: str
    effort: str | None = None


@lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    load_dotenv(ROOT / ".env")
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache(maxsize=1)
def load_papers() -> dict[str, Any]:
    with PAPERS_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def model_config(role: str) -> ModelConfig:
    value = load_config()["models"][role]
    if isinstance(value, str):
        return ModelConfig(name=value)
    return ModelConfig(name=value["name"], effort=value.get("effort"))


def path_for(name: str, *parts: str) -> Path:
    return ROOT / load_config()["paths"][name] / Path(*parts)


def paper_config(doc_id: str) -> dict[str, Any]:
    for paper in load_papers()["papers"]:
        if paper["id"] == doc_id:
            return paper
    raise KeyError(f"Unknown paper: {doc_id}")
