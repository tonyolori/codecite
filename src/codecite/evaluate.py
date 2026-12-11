"""Ablation: chunker x retriever, recall@5 / recall@10 / MRR@10 per slice.

A retrieved chunk counts as a hit for a gold location when it is in the same
file and the line overlap covers at least half of the gold range or at least
half of the chunk. This is chunker-agnostic, so fixed windows and structural
chunks are scored against the same gold labels."""

from __future__ import annotations

import json
import platform
import subprocess
import time
from pathlib import Path

import numpy as np

from .chunkers import chunk_all
from .corpus import iter_files
from .retrieve import EMBED_MODEL, RERANK_MODEL, Index

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "golden" / "golden.jsonl"
RESULTS = ROOT / "results"
SLICES = ["identifier", "conceptual", "config"]


def load_golden() -> list[dict]:
    return [json.loads(x) for x in GOLDEN.read_text().splitlines() if x.strip()]


def is_hit(chunk, gold: dict) -> bool:
    if chunk.repo != gold["repo"] or chunk.path != gold["path"]:
        return False
    ov = min(chunk.end, gold["end"]) - max(chunk.start, gold["start"]) + 1
    if ov <= 0:
        return False
    return ov >= 0.5 * (gold["end"] - gold["start"] + 1) or ov >= 0.5 * (chunk.end - chunk.start + 1)


def first_hit_rank(index: Index, hits: list[dict], golds: list[dict]) -> int | None:
    for rank, h in enumerate(hits, 1):
        c = index.chunks[h["idx"]]
        if any(is_hit(c, g) for g in golds):
            return rank
    return None


def summarize(ranks: list[int | None], lat: list[float]) -> dict:
    n = len(ranks)
    return {
        "n": n,
        "recall@5": round(sum(1 for r in ranks if r and r <= 5) / n, 3),
        "recall@10": round(sum(1 for r in ranks if r and r <= 10) / n, 3),
        "mrr@10": round(sum(1 / r for r in ranks if r and r <= 10) / n, 3),
        "p50_ms": round(float(np.percentile(lat, 50)), 1),
        "p95_ms": round(float(np.percentile(lat, 95)), 1),
    }


def run(modes: list[str], chunkers: list[str], out_name: str = "ablation") -> dict:
    golden = load_golden()
    files = iter_files()
    per_q = []
    summary = []
    for chunker in chunkers:
        t0 = time.time()
        index = Index(chunk_all(files, chunker))
        build_s = time.time() - t0
        for mode in modes:
            index.search("warm up", 10, mode)  # load models outside timing
            ranks: dict[str, list] = {s: [] for s in SLICES}
            lats: dict[str, list] = {s: [] for s in SLICES}
            for q in golden:
                t = time.perf_counter()
                hits = index.search(q["question"], 10, mode)
                ms = (time.perf_counter() - t) * 1000
                r = first_hit_rank(index, hits, q["gold"])
                ranks[q["slice"]].append(r)
                lats[q["slice"]].append(ms)
                per_q.append({"chunker": chunker, "mode": mode, "id": q["id"], "slice": q["slice"], "rank": r, "ms": round(ms, 1), "top3": [index.chunks[h["idx"]].id for h in hits[:3]]})
            row = {"chunker": chunker, "mode": mode, "chunks": len(index.chunks), "index_build_s": round(build_s, 1)}
            for s in SLICES:
                row[s] = summarize(ranks[s], lats[s])
            row["all"] = summarize(sum(ranks.values(), []), sum(lats.values(), []))
            summary.append(row)
            print(f"{chunker:10s} {mode:14s} R@5 id={row['identifier']['recall@5']:.3f} concept={row['conceptual']['recall@5']:.3f} config={row['config']['recall@5']:.3f} all R@10={row['all']['recall@10']:.3f} MRR={row['all']['mrr@10']:.3f}", flush=True)
    RESULTS.mkdir(exist_ok=True)
    meta = {
        "golden_questions": len(golden),
        "embed_model": EMBED_MODEL,
        "rerank_model": RERANK_MODEL,
        "git_commit": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip(),
        "machine": f"{platform.system()} {platform.machine()}",
        "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (RESULTS / f"{out_name}.json").write_text(json.dumps({"meta": meta, "summary": summary}, indent=1))
    with (RESULTS / f"{out_name}_per_question.jsonl").open("w") as f:
        for r in per_q:
            f.write(json.dumps(r) + "\n")
    return {"meta": meta, "summary": summary}


def table(path: Path) -> str:
    data = json.loads(path.read_text())
    lines = [
        "| chunker | retriever | R@5 identifier | R@5 conceptual | R@5 config | R@10 all | MRR@10 all | p95 ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in data["summary"]:
        lines.append(
            f"| {r['chunker']} | {r['mode']} | {r['identifier']['recall@5']:.2f} | {r['conceptual']['recall@5']:.2f} | {r['config']['recall@5']:.2f} | {r['all']['recall@10']:.2f} | {r['all']['mrr@10']:.2f} | {r['all']['p95_ms']:.0f} |"
        )
    lines.append("")
    lines.append("Per-slice recall@10 and MRR@10:")
    lines.append("")
    lines.append("| chunker | retriever | R@10 id | MRR id | R@10 concept | MRR concept | R@10 config | MRR config |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in data["summary"]:
        lines.append(
            f"| {r['chunker']} | {r['mode']} | {r['identifier']['recall@10']:.2f} | {r['identifier']['mrr@10']:.2f} | {r['conceptual']['recall@10']:.2f} | {r['conceptual']['mrr@10']:.2f} | {r['config']['recall@10']:.2f} | {r['config']['mrr@10']:.2f} |"
        )
    return "\n".join(lines)
