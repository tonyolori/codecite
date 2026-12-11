"""Retrievers: BM25 (identifier-aware or plain), dense (local embeddings),
hybrid (reciprocal rank fusion) and hybrid + cross-encoder re-rank."""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from pathlib import Path

import os

import numpy as np

# models are cached after the first download; never block on the hub at query time
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from .chunkers import Chunk

CACHE = Path(__file__).resolve().parents[2] / ".cache"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K = 60

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
STOP = set("a an the of to in on for and or is are be by with as at from this that it its how what where which who does do when why into used use uses".split())


def tokenize(text: str, split_identifiers: bool = True) -> list[str]:
    """Identifier-aware tokenizer. Keeps the whole identifier (lower-cased) and,
    when split_identifiers is on, also emits its CamelCase / snake_case parts:
    InsertCustomerOrders -> insertcustomerorders, insert, customer, orders."""
    out: list[str] = []
    for tok in _WORD.findall(text):
        low = tok.lower()
        if low in STOP:
            continue
        out.append(low)
        if split_identifiers:
            parts = [p.lower() for seg in tok.split("_") for p in _CAMEL.findall(seg)]
            if len(parts) > 1:
                out.extend(p for p in parts if p not in STOP)
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = np.array([len(d) for d in docs], dtype=float)
        self.avg = float(self.len.mean()) if len(docs) else 0.0
        df: Counter = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.postings: dict[str, list[int]] = {}
        for i, c in enumerate(self.tf):
            for t in c:
                self.postings.setdefault(t, []).append(i)

    def scores(self, q: list[str]) -> np.ndarray:
        s = np.zeros(len(self.tf))
        for t in set(q):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i in self.postings[t]:
                f = self.tf[i][t]
                s[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
        return s


_models: dict[str, object] = {}


def _device() -> str:
    import torch

    return "mps" if torch.backends.mps.is_available() else "cpu"


def embedder():
    if "embed" not in _models:
        from sentence_transformers import SentenceTransformer

        _models["embed"] = SentenceTransformer(EMBED_MODEL, device=_device())
    return _models["embed"]


def reranker():
    if "rerank" not in _models:
        from sentence_transformers import CrossEncoder

        _models["rerank"] = CrossEncoder(RERANK_MODEL, device=_device(), max_length=512)
    return _models["rerank"]


def embed_chunks(texts: list[str]) -> np.ndarray:
    h = hashlib.sha256((EMBED_MODEL + "\x00" + "\x00".join(texts)).encode()).hexdigest()[:16]
    CACHE.mkdir(exist_ok=True)
    p = CACHE / f"emb-{h}.npy"
    if p.exists():
        return np.load(p)
    vecs = embedder().encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
    np.save(p, vecs)
    return vecs


def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[int]:
    score: dict[int, float] = {}
    for r in rankings:
        for pos, idx in enumerate(r):
            score[idx] = score.get(idx, 0.0) + 1.0 / (k + pos + 1)
    return sorted(score, key=lambda i: -score[i])


MODES = ["bm25", "bm25_nosplit", "dense", "hybrid", "hybrid_rerank"]


class Index:
    def __init__(self, chunks: list[Chunk], use_dense: bool = True):
        self.chunks = chunks
        texts = [c.index_text() for c in chunks]
        self.bm25 = BM25([tokenize(t, True) for t in texts])
        self.bm25_plain = BM25([tokenize(t, False) for t in texts])
        self.vecs = embed_chunks(texts) if use_dense else None
        self.by_id = {c.id: i for i, c in enumerate(chunks)}

    def _bm25(self, q: str, split: bool, n: int) -> list[int]:
        s = (self.bm25 if split else self.bm25_plain).scores(tokenize(q, split))
        order = np.argsort(-s, kind="stable")[:n]
        return [int(i) for i in order if s[i] > 0]

    def _dense(self, q: str, n: int) -> list[int]:
        qv = embedder().encode([BGE_QUERY_PREFIX + q], normalize_embeddings=True, show_progress_bar=False)[0]
        s = self.vecs @ qv
        return [int(i) for i in np.argsort(-s, kind="stable")[:n]]

    def search(self, q: str, k: int = 10, mode: str = "hybrid", pool: int = 50) -> list[dict]:
        """Returns hits [{idx, ranks}] in rank order."""
        ranks: dict[str, list[int]] = {}
        if mode == "bm25":
            order = ranks["bm25"] = self._bm25(q, True, k)
        elif mode == "bm25_nosplit":
            order = ranks["bm25"] = self._bm25(q, False, k)
        elif mode == "dense":
            order = ranks["vector"] = self._dense(q, k)
        elif mode in ("hybrid", "hybrid_rerank"):
            ranks["bm25"] = self._bm25(q, True, pool)
            ranks["vector"] = self._dense(q, pool)
            order = rrf([ranks["bm25"], ranks["vector"]])
            if mode == "hybrid_rerank":
                cand = order[:30]
                pairs = [(q, self.chunks[i].index_text()[:2000]) for i in cand]
                sc = reranker().predict(pairs, show_progress_bar=False)
                order = [cand[j] for j in np.argsort(-np.asarray(sc), kind="stable")] + order[30:]
        else:
            raise ValueError(f"unknown mode {mode}")
        pos = {name: {idx: p + 1 for p, idx in enumerate(r)} for name, r in ranks.items()}
        return [{"idx": i, "ranks": {n: pos[n].get(i) for n in pos}} for i in order[:k]]
