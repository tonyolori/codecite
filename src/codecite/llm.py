"""Tiny DeepSeek (OpenAI-compatible) client with an on-disk response cache
and a spend ledger. Reads DEEPSEEK_* from the environment; never logs keys."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / ".cache" / "llm"
LEDGER = ROOT / "results" / "llm_spend.jsonl"
# Conservative per-million-token price assumptions (USD) used for the spend
# estimate. Check the provider's price page; these are deliberately high.
PRICE_IN, PRICE_OUT = 0.50, 2.00


def model_name(quality: bool = False) -> str:
    if quality:
        return os.environ.get("DEEPSEEK_MODEL_QUALITY", "deepseek-v4-pro")
    return os.environ.get("DEEPSEEK_MODEL_FAST", "deepseek-flash")


def chat(messages: list[dict], *, quality: bool = False, temperature: float = 0.2, max_tokens: int = 1500, json_mode: bool = False, purpose: str = "") -> str:
    body = {"model": model_name(quality), "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cp = CACHE_DIR / f"{key}.json"
    if cp.exists():
        return json.loads(cp.read_text())["content"]
    base = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is not set")
    t = time.time()
    for attempt in range(4):
        try:
            r = httpx.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {api_key}"}, timeout=180)
            r.raise_for_status()
            break
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            retryable = isinstance(e, httpx.TransportError) or e.response.status_code in (429, 500, 502, 503, 504)
            if attempt == 3 or not retryable:
                raise
            time.sleep(2 * (attempt + 1))
    data = r.json()
    content = data["choices"][0]["message"]["content"] or ""
    usage = data.get("usage", {})
    tin, tout = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
    cost = tin / 1e6 * PRICE_IN + tout / 1e6 * PRICE_OUT
    cp.write_text(json.dumps({"content": content, "usage": usage}))
    LEDGER.parent.mkdir(exist_ok=True)
    with LEDGER.open("a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": body["model"], "purpose": purpose, "in": tin, "out": tout, "usd_est": round(cost, 6), "secs": round(time.time() - t, 2)}) + "\n")
    return content


def total_spend() -> dict:
    if not LEDGER.exists():
        return {"calls": 0, "in": 0, "out": 0, "usd_est": 0.0}
    rows = [json.loads(x) for x in LEDGER.read_text().splitlines() if x.strip()]
    return {"calls": len(rows), "in": sum(r["in"] for r in rows), "out": sum(r["out"] for r in rows), "usd_est": round(sum(r["usd_est"] for r in rows), 4)}
