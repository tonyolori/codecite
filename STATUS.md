# STATUS (2026-12-11, evening WAT)

## Done
- P1 corpus: eShopOnWeb @ 4da8212 + WideWorldImporters SSDT (sql-server-samples @ 9e2be75), both MIT, pinned in `corpus/corpus.json`; clones gitignored (`uv run codecite fetch`).
- Chunkers: C# by type/method (tree-sitter), SQL by object, Markdown by heading, config whole/windowed, plus fixed-window baseline. Offline tests.
- Retrievers: BM25 (identifier split on/off), dense (bge-small-en-v1.5, local), hybrid RRF, hybrid + cross-encoder rerank (ms-marco-MiniLM-L-6-v2).
- Golden set: 127 reviewed questions (51 identifier / 44 conceptual / 32 config). Drafted by deepseek-flash from chunks, every row read against code; review recorded in `scripts/finalize_golden.py`.
- Full ablation run (2 chunkers x 5 retrievers): `results/ablation.json`, `results/ablation_per_question.jsonl`, `results/ablation_table.md`.
- MCP server (mcp 2.3 `MCPServer`, stdio): `search_code`, `get_chunk`, `answer_with_citations`, read-only annotations. Smoke test via official client: `results/mcp_smoke.txt` (search and get_chunk work; answer failed live on DeepSeek 402).
- P15 web UI (FastAPI + one page): answer with `[n]` -> clickable `path#Lx-Ly@sha`, thumbs up/down and "citation is wrong" append to `feedback/candidates.jsonl`. Falls back to retrieval-only when the LLM fails. Screenshot `docs/ui.png` (retrieval-only mode, because of the zero balance).
- 10 offline tests pass (`uv run pytest`).

## Real results (structural chunks)
- hybrid: R@10 all 0.94, MRR@10 0.79 (best MRR). dense: 0.93 / 0.74. bm25: 0.87 / 0.69. bm25 without id splitting: 0.72 / 0.54.
- Identifier slice is near ceiling (dense R@5 = 1.00); hybrid's edge there is rank (MRR 0.96 vs 0.89).
- The general web re-ranker hurt: conceptual R@5 0.77 -> 0.57, ~10x latency.

## LLM spend
- 16 calls to deepseek-flash, 34k in / 15k out tokens, est. $0.047 (deliberately high price assumptions, `results/llm_spend.jsonl`). The account then hit "insufficient balance" (HTTP 402), so no more calls were made.

## Still to run (needs DeepSeek balance)
- Live end-to-end answer through MCP:
  `set -a; . /path/to/.env.local; set +a; uv run python scripts/mcp_smoke.py --answer | tee results/mcp_smoke.txt`
- A screenshot of the UI with a generated answer: run `uv run codecite web`, then
  `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --window-size=1100,1500 --virtual-time-budget=30000 --screenshot=docs/ui.png "http://127.0.0.1:8765/?q=How%20does%20the%20shop%20move%20a%20guest%20basket%20to%20the%20signed-in%20user%3F"`

## Left for later
- Harder identifier questions (identifier only used, not defined), cross-file flow and "who writes table X" slices; a second annotator.
- Answer-quality eval (faithfulness / citation correctness) once there's budget.
- find_symbol / index_status tools, staleness check vs HEAD, persistent index, code-trained re-ranker.
- Nothing pushed or published (per rules).
