"""Draft golden-set candidates with DeepSeek from sampled structural chunks.

The draft is NOT the golden set. Every row is reviewed by hand against the
code (see golden/README.md) before it goes into golden/golden.jsonl.

  uv run python scripts/draft_golden.py   # writes golden/draft.jsonl
"""

import json
import random

from codecite.chunkers import chunk_all
from codecite.corpus import iter_files
from codecite.llm import chat

random.seed(7)
chunks = chunk_all(iter_files(), "structural")
ok = [c for c in chunks if c.end - c.start + 1 >= 4 and "/tests/" not in "/" + c.path and "(part" not in c.symbol]

ident_pool = [c for c in ok if c.kind in ("method", "procedure", "function", "view", "table") and "DataLoadSimulation" not in c.path]
concept_pool = [c for c in ok if c.kind in ("method", "procedure", "doc_section", "toplevel") and "DataLoadSimulation" not in c.path]
config_pool = [c for c in ok if c.kind in ("config", "toplevel") or any(k in c.path for k in ("Configuration", "Dependencies", "Config", "Settings", "Extensions", "Program.cs", "Startup", "docker-compose", ".bicep", "Security/", "Storage/")) and c.kind != "doc_section"]

SLICES = {
    "identifier": (ident_pool, 55, "Write a question a developer would ask that contains the exact identifier DEFINED in this chunk (the method / procedure / table / view name, written exactly as in the code, in backticks). Example: 'Where is `TransferBasketAsync` implemented and what does it do with the anonymous basket?'"),
    "conceptual": (concept_pool, 55, "Write a question in plain English describing the behaviour or purpose of this chunk WITHOUT using any identifier, class, method, table or file name from the code (paraphrase them). Example: 'How does the shop move items from a guest's cart to the signed-in user's cart?'"),
    "config": (config_pool, 40, "Write a 'where is X configured / set / registered' question answered by this chunk (a setting, connection string, service registration, port, auth option, filegroup, schema permission, CI step and so on). Use plain words; you may name a setting key if it appears in the chunk. Example: 'Where is the catalog database connection string configured?'"),
}

out = []
for slice_name, (pool, n, instr) in SLICES.items():
    picked = random.sample(pool, min(n, len(pool)))
    for b in range(0, len(picked), 10):
        batch = picked[b : b + 10]
        items = "\n\n".join(f"### CHUNK {i}\nfile: {c.repo}/{c.path} lines {c.start}-{c.end}\nsymbol: {c.symbol}\n```\n{c.text[:2500]}\n```" for i, c in enumerate(batch))
        msg = [
            {"role": "system", "content": "You write evaluation questions for a code search engine over a .NET shop app (eShopOnWeb) and a SQL Server sample database (WideWorldImporters). Each question must be answerable mainly by the given chunk. Reply with JSON only."},
            {"role": "user", "content": f"{instr}\n\nFor each chunk below, write exactly one question. If a chunk is too trivial to ask a good question about, return null for it.\nReturn {{\"questions\": [{{\"chunk\": <index>, \"question\": <string or null>}}]}}.\n\n{items}"},
        ]
        resp = json.loads(chat(msg, json_mode=True, temperature=0.4, max_tokens=2000, purpose=f"draft-golden-{slice_name}"))
        for q in resp.get("questions", []):
            if q.get("question") is None:
                continue
            c = batch[int(q["chunk"])]
            out.append({"slice": slice_name, "question": q["question"], "gold": [{"repo": c.repo, "path": c.path, "symbol": c.symbol, "start": c.start, "end": c.end}]})
        print(slice_name, b, len(out), flush=True)

with open("golden/draft.jsonl", "w") as f:
    for i, r in enumerate(out):
        f.write(json.dumps({"id": f"q{i:03d}", **r}) + "\n")
print("wrote", len(out))
