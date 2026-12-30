# codecite

[![M8ven Score](https://m8ven.ai/badge/mcp/tonyolori-codecite-ny4msh?v=57aa92b0f96c2937470e8958e2f6c008)](https://m8ven.ai/mcp/tonyolori-codecite-ny4msh?s=readme)

Search a C# + SQL codebase by exact identifier or by plain question, and get answers that cite `repo/path#Lx-Ly@sha`. The citations come from chunk metadata, never from the model.

At Stanbic IBTC I built a RAG knowledge base over code, docs and stored procedures for the engineering team. This is a public rebuild of its patterns (structure-aware chunking, hybrid retrieval, cited answers, a golden-set eval) on public code, with the numbers published. No bank code, names or questions are used.

It has four parts:
- **Chunkers.** Markdown by heading, C# by type and method (tree-sitter), and SQL by object (procedure, view, table, with its indexes merged in). A fixed-size token-window baseline is included for comparison.
- **Retrievers.** BM25 with an identifier-aware tokenizer, dense vectors (local `bge-small-en-v1.5`), hybrid fused by reciprocal rank (RRF, k=60), and hybrid plus a local cross-encoder re-ranker.
- **Eval.** A 127-question golden set in three slices, plus a full chunker × retriever ablation.
- **Interfaces.** An MCP server (`search_code`, `get_chunk`, `answer_with_citations`) and a small "Ask the codebase" web page whose feedback buttons log new golden-set candidates.

## Results

Corpus: [eShopOnWeb](https://github.com/dotnet-architecture/eShopOnWeb) @ `4da8212` (C#, Markdown, config; MIT) and [WideWorldImporters SSDT](https://github.com/microsoft/sql-server-samples/tree/master/samples/databases/wide-world-importers/wwi-ssdt) @ `9e2be75` (T-SQL; MIT). That is 570 files: 1,140 structural chunks or 839 fixed windows. The golden set has 127 questions (51 identifier, 44 conceptual, 32 config). Command: `uv run codecite eval --modes bm25,bm25_nosplit,dense,hybrid,hybrid_rerank`. Raw output is in [`results/ablation.json`](results/ablation.json), with per-question ranks in [`results/ablation_per_question.jsonl`](results/ablation_per_question.jsonl).

| chunker | retriever | R@5 identifier | R@5 conceptual | R@5 config | R@10 all | MRR@10 all | p95 ms |
|---|---|---|---|---|---|---|---|
| structural | bm25 | 0.98 | 0.52 | 0.94 | 0.87 | 0.69 | 1 |
| structural | bm25, no id splitting | 0.94 | 0.25 | 0.69 | 0.72 | 0.54 | 0 |
| structural | dense | **1.00** | **0.80** | 0.84 | 0.93 | 0.74 | 13 |
| structural | **hybrid (RRF)** | **1.00** | 0.77 | 0.91 | 0.94 | **0.79** | 17 |
| structural | hybrid + rerank | 0.96 | 0.57 | 0.91 | 0.90 | 0.71 | 174 |
| fixed | bm25 | 0.98 | 0.57 | **0.97** | 0.90 | 0.70 | 1 |
| fixed | bm25, no id splitting | 0.86 | 0.36 | 0.69 | 0.76 | 0.55 | 0 |
| fixed | dense | 0.92 | **0.80** | 0.84 | 0.91 | 0.69 | 13 |
| fixed | hybrid (RRF) | 0.96 | **0.80** | 0.91 | **0.95** | 0.77 | 11 |
| fixed | hybrid + rerank | 0.98 | 0.73 | 0.94 | 0.93 | 0.72 | 171 |

Per-slice recall@10 and MRR@10 are in [`results/ablation_table.md`](results/ablation_table.md). Latency is per query on an Apple-silicon laptop (MPS), with the index in memory.

What happened, including what I didn't expect:
- **Splitting identifiers matters most.** Indexing `InsertCustomerOrders` as the whole token plus `insert`, `customer` and `orders` lifts BM25 recall@5 from 0.25 to 0.52 on conceptual questions and from 0.69 to 0.94 on config questions (structural chunks). Head to head at R@5, splitting wins 26 questions and loses 4.
- **Hybrid has the best ranking overall.** It has the best MRR@10 (0.79 structural) and puts the right chunk first on 47 of 51 identifier questions, against 41 for dense and 42 for BM25. Against BM25 alone at R@5, it wins 14 questions and loses 3.
- **The expected identifier story didn't show up at recall@5.** I expected vector search to miss exact identifiers. On this set, dense already reaches R@5 = 1.00 on the identifier slice with structural chunks. The questions name the symbol that the gold chunk defines, and each structural chunk carries its symbol in a header, so this slice is close to saturated. Hybrid's identifier advantage shows up in rank (MRR 0.96 vs 0.89), not in recall. With fixed windows, which have no symbol header, dense falls to 0.92 and hybrid holds 0.96.
- **The off-the-shelf re-ranker made things worse.** `ms-marco-MiniLM-L-6-v2` is trained on web passages, not code. It drops conceptual R@5 from 0.77 to 0.57, and against plain hybrid it wins 5 questions and loses 16. It also costs about 10x the latency. I left it in the table and out of the default.
- **Structural vs fixed chunking is close on this corpus.** Fixed windows are bigger (median 26 lines vs 8 for structural chunks), so they contain the gold more often. Structural chunks win on precision of the citation (a method, not a window of neighbouring code) and on identifier rank.

## Quickstart

```bash
uv sync && uv run codecite fetch          # clone both repos at the pinned SHAs into corpus/
uv run codecite eval                      # ablation; first run downloads two small local models
uv run codecite web                       # http://127.0.0.1:8765  (answers need DEEPSEEK_API_KEY)
```

Other commands: `uv run codecite search "Where is TransferBasketAsync implemented?" --mode hybrid`, `uv run codecite table`, `uv run pytest`.

MCP (stdio), for example in Claude Code:

```bash
claude mcp add codecite -- uv run --directory /path/to/codecite codecite mcp
```

Tools (all read-only):
- `search_code(query, k=8, mode="hybrid")` returns hits with `chunk_id`, `citation`, `url` (GitHub at the pinned sha), `symbol`, `kind`, `ranks` (`{bm25, vector}`) and a snippet of at most 40 lines. A snippet that contains instruction-like text gets a `warning` flag.
- `get_chunk(chunk_id)` returns the full chunk and its citation.
- `answer_with_citations(question, k=6)` sends the retrieved snippets to DeepSeek. The model may only write `[n]` markers. The server maps each marker to its citation and drops any marker that doesn't match a retrieved chunk. This is the one tool that calls a network API.

`scripts/mcp_smoke.py` starts the server with the official MCP client, lists the tools and calls `search_code` and `get_chunk`. Its output is in `results/mcp_smoke.txt`. Add `--answer` to also call `answer_with_citations`; that needs a DeepSeek key.

## Ask the codebase (web UI)

![Ask the codebase UI](docs/ui.png)

FastAPI serves one HTML page. You ask a question, pick the retrieval mode, and get an answer with `[n]` markers. Each source card links to `path#Lx-Ly@sha` on GitHub and shows the cited lines. The thumbs up/down buttons and the "This citation is wrong" button append a row to `feedback/candidates.jsonl`. Those rows are candidates for the golden set, so the eval grows from real use. A person still reviews each one before it is added.

If the LLM call fails (no key, no balance, network down), the page says so and still shows the retrieved sources. The screenshot above shows that mode: it was taken without a working DeepSeek key, so it shows retrieval only.

## Design decisions

- **Fuse by rank, not score.** BM25 scores and cosine similarities are on different scales, so RRF uses only positions.
- **Citations from metadata.** Every chunk keeps repo, path, sha and a 1-based line range. The model never writes a path.
- **Chunker-agnostic scoring.** A retrieved chunk is a hit if it is in the gold file and the overlap covers at least half the gold range or at least half the chunk. That lets fixed windows and structural chunks be scored against the same labels.
- **Structural chunk headers.** C# method chunks carry `// namespace …` and `// in type …` lines for indexing. Type chunks list member signatures. These lines are indexed but not cited.
- **Local models only for retrieval.** Nothing leaves the machine at query time unless you call the answer tool.
- **Cache and ledger for LLM calls.** Every call is cached on disk by a hash of the request, and its token count and estimated cost go to `results/llm_spend.jsonl`.

## Limitations

- **Small golden set, single annotator.** 127 questions, drafted by an LLM from the gold chunks and reviewed by me. That wording bias favours lexical retrieval, and the identifier slice is near ceiling (see `golden/README.md`). The cross-file flow and "who writes table X" classes from the original plan aren't built yet.
- **Answer quality isn't measured.** The eval covers retrieval only. The answer tool is covered by tests with a fake LLM, but no live end-to-end answer has been run or judged yet. That's the next step.
- **No index persistence or incremental updates.** The index is rebuilt in memory on start. With embeddings cached on disk that takes under a second plus model load. No staleness check against HEAD is implemented yet.
- **SQL parsing is regex over `GO` batches.** It handles one object per batch, as in SSDT projects. Dynamic SQL and PL/SQL bodies are not handled.
- **Only one re-ranker tried**, and it's a general web model. A code-trained cross-encoder may behave differently.
- Generated EF migrations, front-end assets and the WideWorldImporters data-load scripts are excluded from the index.

## Layout

```
src/codecite/   corpus.py chunkers.py retrieve.py evaluate.py engine.py mcp_server.py web.py llm.py
golden/         golden.jsonl (reviewed), draft.jsonl (LLM draft), README.md
results/        ablation.json, ablation_per_question.jsonl, ablation_table.md, mcp_smoke.txt, llm_spend.jsonl
scripts/        draft_golden.py, finalize_golden.py, mcp_smoke.py
corpus/         corpus.json (pinned SHAs + licences); the clones are gitignored
```

MIT licence. The corpus repos keep their own MIT licences.
