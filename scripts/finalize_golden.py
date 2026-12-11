"""Apply the hand review of golden/draft.jsonl and write golden/golden.jsonl.

Review notes (done by reading the code at the pinned SHAs):
- Every draft row was read against its gold chunk; the question matches the
  chunk's symbol and content.
- Dropped near-duplicates: q051 (same as q020 on a sibling class), and three
  of the seven "where is schema X created" rows (q110, q112, q127).
- Added extra gold locations where the same answer genuinely lives in more
  than one file (a hit on any gold counts):
"""

import json

from codecite.chunkers import chunk_all
from codecite.corpus import iter_files

DROP = {"q051", "q110", "q112", "q127"}
E = "eShopOnWeb"
EXTRA = {
    # Docker base URLs are identical in three appsettings.Docker.json files
    "q108": [(E, "src/Web/appsettings.Docker.json", None), (E, "src/PublicApi/appsettings.Docker.json", None)],
    # Development base URLs and logging levels: three Development files
    "q109": [(E, "src/PublicApi/appsettings.Development.json", None), (E, "src/BlazorAdmin/wwwroot/appsettings.Development.json", None)],
    # CatalogConnection is set in Web and PublicApi appsettings (+ Docker variants)
    "q116": [(E, "src/PublicApi/appsettings.json", None), (E, "src/Web/appsettings.Docker.json", None), (E, "src/PublicApi/appsettings.Docker.json", None)],
    # health checks are registered (AddHealthChecks, L87) and mapped (MapHealthChecks, L196)
    "q126": [(E, "src/Web/Program.cs", (196, 197))],
    # the 60-minute constant is declared on the type and used in AddCookieSettings
    "q104": [(E, "src/Web/Configuration/ConfigureCookieSettings.cs", (26, 26))],
    # get/list secret permissions appear in both bicep modules
    "q119": [(E, "infra/core/security/keyvault-access.bicep", None)],
}

chunks = chunk_all(iter_files(), "structural")
by_path: dict[tuple, list] = {}
for c in chunks:
    by_path.setdefault((c.repo, c.path), []).append(c)


def gold_for(repo, path, lines):
    cs = by_path[(repo, path)]
    if lines is None:
        return {"repo": repo, "path": path, "symbol": cs[0].symbol, "start": min(c.start for c in cs), "end": max(c.end for c in cs)}
    a, b = lines
    c = next(c for c in cs if c.start <= a and c.end >= b)
    return {"repo": repo, "path": path, "symbol": c.symbol, "start": a, "end": b}


rows = [json.loads(x) for x in open("golden/draft.jsonl")]
kept = 0
with open("golden/golden.jsonl", "w") as f:
    for r in rows:
        if r["id"] in DROP:
            continue
        for g in r["gold"]:
            assert (g["repo"], g["path"]) in by_path, g
        for repo, path, lines in EXTRA.get(r["id"], []):
            r["gold"].append(gold_for(repo, path, lines))
        r["verified"] = True
        f.write(json.dumps(r) + "\n")
        kept += 1
print("golden rows:", kept)
