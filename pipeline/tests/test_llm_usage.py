import json
from types import SimpleNamespace

from ecoaire import cli, llm
from ecoaire.config import model_config


def _configure_temporary_cache(monkeypatch, tmp_path):
    cache = tmp_path / "cache"
    monkeypatch.setattr(llm, "_USAGE_PATH", cache / "usage.jsonl")
    monkeypatch.setattr(llm, "_COUNTERS_PATH", cache / "call_counts.json")
    monkeypatch.setattr(
        llm, "path_for", lambda name, *parts: tmp_path.joinpath(*parts)
    )
    monkeypatch.setattr(
        llm,
        "model_config",
        lambda role: SimpleNamespace(name=f"{role}-model", effort="low"),
    )


def _response_usage():
    return SimpleNamespace(
        input_tokens=100,
        input_tokens_details=SimpleNamespace(cached_tokens=20),
        output_tokens=30,
        output_tokens_details=SimpleNamespace(reasoning_tokens=7),
    )


def test_model_role_configuration():
    expected = {
        "context": ("gpt-6-luna", "low"),
        "planner": ("gpt-6-luna", "low"),
        "extractor": ("gpt-6.3-astra", "medium"),
        "support_check": ("gpt-6.2-sol", "low"),
        "figure": ("gpt-6.1-terra", "medium"),
        "comparer": ("gpt-6.3-astra", "medium"),
        "judge": ("gpt-6.2-sol", "medium"),
        "gold_compare": ("gpt-6-luna", "low"),
        "concept_mapper": ("gpt-6-luna", "low"),
    }
    assert {
        role: (model_config(role).name, model_config(role).effort)
        for role in expected
    } == expected


def test_response_modes_log_usage_only_on_cache_misses(
    monkeypatch, tmp_path, capsys
):
    _configure_temporary_cache(monkeypatch, tmp_path)

    class FakeResponses:
        def __init__(self):
            self.calls = 0

        def create(self, **kwargs):
            self.calls += 1
            return SimpleNamespace(
                output_text='{"ok": true}', usage=_response_usage()
            )

    responses = FakeResponses()
    monkeypatch.setattr(
        llm, "_client", lambda: SimpleNamespace(responses=responses)
    )
    image = tmp_path / "figure.png"
    image.write_bytes(b"offline image fixture")

    assert llm.generate_text("prompt", role="context") == '{"ok": true}'
    assert llm.generate_text("prompt", role="context") == '{"ok": true}'
    assert llm.generate_structured(
        "structured prompt", {"type": "object"}, role="extractor"
    ) == {"ok": True}
    assert llm.generate_structured(
        "structured prompt", {"type": "object"}, role="extractor"
    ) == {"ok": True}
    assert llm.generate_vision_text(
        "vision prompt", image, role="figure"
    ) == '{"ok": true}'
    assert llm.generate_vision_text(
        "vision prompt", image, role="figure"
    ) == '{"ok": true}'
    assert responses.calls == 3

    entries = [
        json.loads(line)
        for line in (tmp_path / "cache" / "usage.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert [entry["role"] for entry in entries] == [
        "context",
        "extractor",
        "figure",
    ]
    assert entries[0] == {
        "role": "context",
        "model": "context-model",
        "effort": "low",
        "input_tokens": 100,
        "cached_input_tokens": 20,
        "output_tokens": 30,
        "reasoning_tokens": 7,
    }
    assert llm.call_counts()["api_calls_by_role"]["context"] == 1
    assert llm.call_counts()["cache_hits_by_role"]["context"] == 1

    assert cli.main(["usage"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["api_calls"] == 3
    assert summary["by_role_model"][0] == {
        "role": "context",
        "model": "context-model",
        "calls": 1,
        "efforts": ["low"],
        "input_tokens": 100,
        "cached_input_tokens": 20,
        "output_tokens": 30,
        "reasoning_tokens": 7,
    }


def test_embedding_cache_miss_logs_prompt_tokens(monkeypatch, tmp_path):
    _configure_temporary_cache(monkeypatch, tmp_path)

    class FakeEmbeddings:
        def __init__(self):
            self.calls = 0

        def create(self, **kwargs):
            self.calls += 1
            return SimpleNamespace(
                data=[SimpleNamespace(index=0, embedding=[0.1, 0.2])],
                usage=SimpleNamespace(prompt_tokens=17, total_tokens=17),
            )

    embeddings = FakeEmbeddings()
    monkeypatch.setattr(
        llm, "_client", lambda: SimpleNamespace(embeddings=embeddings)
    )

    assert llm.embed_texts(["embedding text"]) == [[0.1, 0.2]]
    assert llm.embed_texts(["embedding text"]) == [[0.1, 0.2]]
    assert embeddings.calls == 1
    entry = json.loads(
        (tmp_path / "cache" / "usage.jsonl").read_text(encoding="utf-8")
    )
    assert entry == {
        "role": "embedding",
        "model": "embedding-model",
        "effort": None,
        "input_tokens": 17,
        "cached_input_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
    }


def test_client_disables_automatic_retries(monkeypatch):
    calls = []

    def fake_openai(**kwargs):
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(llm, "OpenAI", fake_openai)
    llm._client.cache_clear()
    try:
        llm._client()
    finally:
        llm._client.cache_clear()
    assert calls == [{"max_retries": 0}]
