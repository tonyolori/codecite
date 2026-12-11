"""Ask-the-codebase web UI (P15): FastAPI + one HTML page, local only.

Feedback (thumbs, "this citation is wrong") is appended to
feedback/candidates.jsonl as golden-set candidates for later review."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .engine import get_engine
from .retrieve import MODES

ROOT = Path(__file__).resolve().parents[2]
FEEDBACK = ROOT / "feedback" / "candidates.jsonl"
PAGE = Path(__file__).with_name("static") / "index.html"

app = FastAPI(title="codecite: ask the codebase")


class Ask(BaseModel):
    question: str
    mode: str = "hybrid"
    k: int = 6


class Feedback(BaseModel):
    question: str
    signal: str  # "up" | "down" | "wrong_citation"
    answer: str | None = None
    mode: str = "hybrid"
    citations: list[dict] = []
    flagged_chunk_id: str | None = None
    note: str | None = None


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE.read_text()


@app.post("/api/ask")
def ask(req: Ask) -> dict:
    if req.mode not in MODES:
        raise HTTPException(400, f"mode must be one of {MODES}")
    q = req.question.strip()
    if not q:
        raise HTTPException(400, "empty question")
    eng = get_engine()
    t = time.perf_counter()
    try:
        out = eng.answer(q, req.k, req.mode)
        out["llm"] = "ok"
    except Exception as e:  # LLM down, no key, or no balance: fall back to retrieval only
        hits = eng.search(q, req.k, req.mode)["hits"]
        out = {
            "question": q,
            "answer": None,
            "llm": f"unavailable ({type(e).__name__}); showing retrieved sources only",
            "citations": [{"n": n, **{k: h[k] for k in ("chunk_id", "citation", "url", "path", "symbol", "lines")}} for n, h in enumerate(hits, 1)],
            "invalid_markers": [],
            "retrieved": [h["chunk_id"] for h in hits],
        }
    # attach snippets so the page can show the cited code
    for c in out["citations"]:
        c["snippet"] = eng.get_chunk(c["chunk_id"])["text"].split("\n")[:40]
    out["mode"] = req.mode
    out["ms"] = round((time.perf_counter() - t) * 1000)
    return out


@app.post("/api/feedback")
def feedback(fb: Feedback) -> dict:
    if fb.signal not in ("up", "down", "wrong_citation"):
        raise HTTPException(400, "signal must be up, down or wrong_citation")
    row = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "status": "candidate",  # a human reviews before it joins golden/golden.jsonl
        "question": fb.question,
        "signal": fb.signal,
        "mode": fb.mode,
        "answer": fb.answer,
        "cited": [c.get("citation") for c in fb.citations],
        "flagged_chunk_id": fb.flagged_chunk_id,
        "note": fb.note,
    }
    FEEDBACK.parent.mkdir(exist_ok=True)
    with FEEDBACK.open("a") as f:
        f.write(json.dumps(row) + "\n")
    return {"ok": True, "saved_to": str(FEEDBACK.relative_to(ROOT))}
