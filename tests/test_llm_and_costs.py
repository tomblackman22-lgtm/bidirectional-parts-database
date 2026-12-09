"""The model wrapper, cost ledger and resumable runs, with a fake client. No network calls."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from partsdb import costs, llm
from partsdb.resumable import ResumableRun


class FakeClient:
    def __init__(self):
        self.messages = self
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        self.kwargs = kwargs
        return SimpleNamespace(
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="OK")],
            stop_reason="end_turn",
            model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=500),
            _request_id="req_test",
        )


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(llm, "repo_path", lambda rel: path)
    monkeypatch.setattr(costs, "repo_path", lambda rel: path)
    return path


def test_missing_key_is_reported(monkeypatch):
    for v in llm.KEY_VARIABLES:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(llm, "_client", None)
    with pytest.raises(llm.MissingApiKey):
        llm.get_client()


def test_project_key_variable_is_a_fallback(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("PARTSDB_ANTHROPIC_KEY", "test-key")
    assert llm.api_key() == "test-key"


def test_call_logs_cost_to_ledger(ledger):
    reply = llm.call("unit", "sys", "hi", client=FakeClient())
    assert reply.text == "OK"
    rec = json.loads(ledger.read_text().splitlines()[0])
    # 1000 input at $4/M plus 500 output at $20/M
    assert rec["usd"] == pytest.approx(0.014)
    assert rec["run"] == "unit"


def test_costs_doc_totals_the_ledger(ledger):
    llm.call("unit", "sys", "hi", client=FakeClient())
    llm.call("unit", "sys", "hi", client=FakeClient())
    doc = costs.render_costs_doc()
    assert "| unit | 2 |" in doc
    assert costs.spent_gbp() == pytest.approx(0.028 * 0.79)


def test_resumable_run_skips_finished_items(tmp_path):
    path = tmp_path / "run.jsonl"
    seen = []

    def flaky(key):
        if key == "c":
            raise RuntimeError("credit ran out")
        seen.append(key)
        return key.upper()

    with pytest.raises(RuntimeError):
        ResumableRun(path).run(["a", "b", "c", "d"], flaky)
    assert seen == ["a", "b"]

    seen.clear()
    results = ResumableRun(path).run(["a", "b", "c", "d"], lambda k: k.upper())
    assert results == {"a": "A", "b": "B", "c": "C", "d": "D"}
    assert seen == []  # a and b were not redone
