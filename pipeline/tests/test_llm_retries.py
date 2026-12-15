import httpx
import openai
import pytest

from ecoaire import llm


def _status_error(error_type, status_code):
    response = httpx.Response(
        status_code,
        request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
    )
    return error_type("test response", response=response, body=None)


def test_retries_server_errors_with_backoff_then_succeeds(monkeypatch):
    class FakeResponses:
        def __init__(self):
            self.calls = 0

        def create(self):
            self.calls += 1
            if self.calls < 3:
                raise _status_error(openai.InternalServerError, 503)
            return "success"

    responses = FakeResponses()
    client = type("FakeClient", (), {"responses": responses})()
    monkeypatch.setattr(llm, "_client", lambda: client)
    delays = []
    monkeypatch.setattr(llm.time, "sleep", delays.append)

    result = llm._call_with_retries(lambda: llm._client().responses.create())

    assert result == "success"
    assert responses.calls == 3
    assert delays == [15, 45]


def test_rate_limit_error_is_not_retried(monkeypatch):
    class FakeResponses:
        def __init__(self):
            self.calls = 0

        def create(self):
            self.calls += 1
            raise _status_error(openai.RateLimitError, 429)

    responses = FakeResponses()
    client = type("FakeClient", (), {"responses": responses})()
    monkeypatch.setattr(llm, "_client", lambda: client)
    delays = []
    monkeypatch.setattr(llm.time, "sleep", delays.append)

    with pytest.raises(openai.RateLimitError):
        llm._call_with_retries(lambda: llm._client().responses.create())

    assert responses.calls == 1
    assert delays == []
