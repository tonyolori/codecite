"""codecite: hybrid code + docs retrieval with sha-anchored citations."""

import argparse
import json
import sys


def main() -> None:
    p = argparse.ArgumentParser(prog="codecite")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="clone the pinned corpus repos into corpus/")
    e = sub.add_parser("eval", help="run the chunker x retriever ablation")
    e.add_argument("--modes", default="bm25,bm25_nosplit,dense,hybrid")
    e.add_argument("--chunkers", default="structural,fixed")
    e.add_argument("--out", default="ablation")
    t = sub.add_parser("table", help="print the markdown results table")
    t.add_argument("--file", default="results/ablation.json")
    s = sub.add_parser("search", help="search from the command line")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--mode", default="hybrid")
    sub.add_parser("mcp", help="run the MCP server over stdio")
    w = sub.add_parser("web", help="run the Ask-the-codebase web UI")
    w.add_argument("--port", type=int, default=8765)
    a = p.parse_args()

    if a.cmd == "fetch":
        from .corpus import fetch

        fetch()
    elif a.cmd == "eval":
        from .evaluate import run

        run(a.modes.split(","), a.chunkers.split(","), a.out)
    elif a.cmd == "table":
        from pathlib import Path

        from .evaluate import table

        print(table(Path(a.file)))
    elif a.cmd == "search":
        from .engine import get_engine

        json.dump(get_engine().search(a.query, a.k, a.mode), sys.stdout, indent=1)
        print()
    elif a.cmd == "mcp":
        from .mcp_server import main as mcp_main

        mcp_main()
    elif a.cmd == "web":
        import uvicorn

        uvicorn.run("codecite.web:app", host="127.0.0.1", port=a.port)
