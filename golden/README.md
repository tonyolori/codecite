# Golden set

`golden.jsonl`: 127 questions over the pinned corpus, in three slices.

| slice | n | what it tests |
|---|---|---|
| identifier | 51 | the question names a method, procedure, table or view exactly, in backticks |
| conceptual | 44 | plain-English behaviour questions with no identifiers from the code |
| config | 32 | "where is X configured / set / registered" (appsettings, Program.cs, EF config, bicep, CI yaml, SQL schema scripts) |

Each row has `gold`: one or more `{repo, path, symbol, start, end}` locations. A hit on any gold counts.

## How it was made
1. `scripts/draft_golden.py` sampled structural chunks (tests and the near-duplicate DataLoadSimulation procedures excluded) and asked DeepSeek (deepseek-flash) for one question per chunk, per slice. The gold label is the source chunk's location, so it comes from metadata, not from the model. Output: `draft.jsonl` (131 rows).
2. I read every draft row against the code at the pinned SHA. `scripts/finalize_golden.py` records the review: 4 rows dropped as near-duplicates, and extra gold locations added for 6 questions whose answer genuinely lives in more than one file (for example the same connection string in two `appsettings.json` files).

## Known bias
Questions were drafted *from* the gold chunk, so their wording leans towards that chunk's vocabulary. This flatters every retriever, and BM25 most. The identifier slice in particular names the symbol that the gold chunk defines, which makes it close to saturated (see the main README). Harder identifier questions (an identifier that is only *used* in the answer chunk, or cross-file flows) are the next thing to add.

## Growing it
The web UI writes thumbs up/down and "this citation is wrong" to `feedback/candidates.jsonl`. Those are candidates only: a person reads them against the code before adding them here.
