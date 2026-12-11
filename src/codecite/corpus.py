"""Corpus manifest: which pinned repos and files get indexed."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_DIR = PROJECT_ROOT / "corpus"
MANIFEST = CORPUS_DIR / "corpus.json"
MAX_FILE_BYTES = 120_000  # skip generated data dumps


@dataclass
class SourceFile:
    repo: str
    path: str  # path relative to the repo's indexed root
    sha: str
    text: str


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def repo_dir(repo: dict) -> Path:
    return CORPUS_DIR / repo.get("checkout_dir", repo["name"])


def fetch() -> None:
    """Clone each repo at its pinned sha (sparse where the manifest says so)."""
    for repo in load_manifest()["repos"]:
        d = repo_dir(repo)
        if not d.exists():
            subprocess.run(["git", "clone", "--filter=blob:none", "--no-checkout", repo["url"], str(d)], check=True)
            if repo.get("sparse"):
                subprocess.run(["git", "-C", str(d), "sparse-checkout", "set", "--no-cone", *repo["sparse"]], check=True)
        subprocess.run(["git", "-C", str(d), "fetch", "--depth", "1", "origin", repo["sha"]], check=False)
        subprocess.run(["git", "-C", str(d), "checkout", "--quiet", repo["sha"]], check=True)


def iter_files() -> list[SourceFile]:
    man = load_manifest()
    exts = tuple(man["extensions"])
    out: list[SourceFile] = []
    for repo in man["repos"]:
        d = repo_dir(repo)
        root = repo.get("root", ".")
        head = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        if head != repo["sha"]:
            raise RuntimeError(f"{repo['name']} is at {head}, manifest pins {repo['sha']}. Run `codecite fetch`.")
        listed = subprocess.run(["git", "-C", str(d), "ls-files", "--", root], capture_output=True, text=True, check=True).stdout.splitlines()
        for full in sorted(listed):
            if not full.endswith(exts):
                continue
            rel = full if root == "." else full[len(root.rstrip("/")) + 1 :]
            probe = "/" + rel
            if any(x in probe for x in repo.get("exclude", [])):
                continue
            p = d / full
            if not p.is_file() or p.stat().st_size > MAX_FILE_BYTES:
                continue
            text = p.read_text(encoding="utf-8-sig", errors="replace")
            out.append(SourceFile(repo=repo["name"], path=rel, sha=repo["sha"], text=text))
    return out
