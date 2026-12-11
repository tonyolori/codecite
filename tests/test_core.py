"""Offline tests: no network, no LLM, no embedding model."""

from codecite.chunkers import Chunk, chunk_csharp, chunk_fixed, chunk_markdown, chunk_sql
from codecite.corpus import SourceFile
from codecite.evaluate import is_hit
from codecite.retrieve import BM25, rrf, tokenize

CS = """using System;
namespace Shop.Core;

/// <summary>Basket service.</summary>
public class BasketService : IBasketService
{
    private readonly IRepository _repo;

    public BasketService(IRepository repo)
    {
        _repo = repo;
    }

    /// <summary>Moves items.</summary>
    public async Task TransferBasketAsync(string anon, string user)
    {
        var a = await _repo.Get(anon);
        await _repo.Save(a);
    }
}
"""

SQL = """CREATE PROCEDURE Website.InsertCustomerOrders
@Orders int
AS
BEGIN
    SELECT 1;
END;
GO
CREATE NONCLUSTERED INDEX IX_X ON Sales.Orders (CustomerID);
GO
CREATE VIEW Website.Customers AS SELECT 1 AS A;
"""

MD = """# Title
intro
## Setup
step one
```
# not a heading
```
## Run
go
"""


def sf(path, text):
    return SourceFile(repo="r", path=path, sha="abcdef1234567", text=text)


def test_tokenizer_keeps_whole_and_parts():
    toks = tokenize("InsertCustomerOrders snake_case_name HTTPServer")
    for t in ["insertcustomerorders", "insert", "customer", "orders", "snake_case_name", "snake", "case", "name", "httpserver", "http", "server"]:
        assert t in toks
    assert tokenize("InsertCustomerOrders", split_identifiers=False) == ["insertcustomerorders"]


def test_csharp_chunks_by_type_and_method():
    chunks = chunk_csharp(sf("BasketService.cs", CS))
    syms = {c.symbol: c for c in chunks}
    assert "Shop.Core.BasketService" in syms
    m = syms["Shop.Core.BasketService.TransferBasketAsync"]
    assert m.kind == "method"
    # doc comment included, line range exact
    assert m.text.splitlines()[0].strip().startswith("/// <summary>Moves")
    assert (m.start, m.end) == (14, 19)
    assert "Shop.Core.BasketService.BasketService.ctor" in syms
    assert m.citation == "r/BasketService.cs#L14-L19@abcdef1"


def test_sql_one_chunk_per_object_with_indexes_merged():
    chunks = chunk_sql(sf("x.sql", SQL))
    assert [(c.kind, c.symbol) for c in chunks] == [("procedure", "Website.InsertCustomerOrders"), ("view", "Website.Customers")]
    assert chunks[0].end == 8  # the index batch is merged into the preceding object


def test_markdown_by_heading_ignores_fenced_hash():
    chunks = chunk_markdown(sf("README.md", MD))
    assert [c.symbol for c in chunks] == ["README.md: Title", "README.md: Title > Setup", "README.md: Title > Run"]


def test_fixed_windows_cover_file():
    text = "\n".join(f"word{i} " * 10 for i in range(100))
    chunks = chunk_fixed(sf("a.cs", text))
    assert chunks[0].start == 1 and chunks[-1].end == 100
    assert all(b.start <= a.end + 1 for a, b in zip(chunks, chunks[1:]))  # no gaps


def test_bm25_and_rrf():
    bm = BM25([tokenize(t) for t in ["basket transfer", "order total", "TransferBasketAsync moves items"]])
    s = bm.scores(tokenize("TransferBasketAsync"))
    assert s.argmax() == 2
    assert rrf([[1, 2, 3], [3, 1]])[:2] == [1, 3]


def test_hit_rule():
    c = Chunk(id="x", repo="r", path="p", sha="s", kind="method", symbol="m", start=10, end=20, text="")
    assert is_hit(c, {"repo": "r", "path": "p", "start": 12, "end": 18})
    assert not is_hit(c, {"repo": "r", "path": "p", "start": 21, "end": 40})
    assert not is_hit(c, {"repo": "r", "path": "q", "start": 10, "end": 20})
    # tiny overlap with a big gold range and a big chunk is not a hit
    big = Chunk(id="y", repo="r", path="p", sha="s", kind="window", symbol="w", start=1, end=100, text="")
    assert not is_hit(big, {"repo": "r", "path": "p", "start": 95, "end": 200})
