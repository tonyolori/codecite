"""Web API with a fake engine: ask falls back to retrieval-only when the LLM
fails, and feedback rows are appended as golden-set candidates."""

import json

from fastapi.testclient import TestClient

import codecite.web as web
from tests.test_answer import make_engine


def test_ask_fallback_and_feedback(tmp_path, monkeypatch):
    eng = make_engine()

    def boom(*a, **k):
        raise RuntimeError("no balance")

    monkeypatch.setattr(eng, "answer", boom)
    monkeypatch.setattr(web, "get_engine", lambda: eng)
    monkeypatch.setattr(web, "FEEDBACK", tmp_path / "candidates.jsonl")
    monkeypatch.setattr(web, "ROOT", tmp_path)
    c = TestClient(web.app)
    r = c.post("/api/ask", json={"question": "how?", "k": 2}).json()
    assert r["answer"] is None and r["llm"].startswith("unavailable")
    assert r["citations"][0]["citation"] == "eShopOnWeb/a.cs#L1-L5@4da8212"
    assert c.post("/api/feedback", json={"question": "how?", "signal": "wrong_citation", "flagged_chunk_id": "eShopOnWeb/a.cs#L1-L5"}).json()["ok"]
    row = json.loads((tmp_path / "candidates.jsonl").read_text())
    assert row["status"] == "candidate" and row["signal"] == "wrong_citation"
    assert c.post("/api/feedback", json={"question": "x", "signal": "bogus"}).status_code == 400
