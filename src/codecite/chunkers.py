"""Chunkers. Structure-aware (C# by type and method, SQL by batch/object,
Markdown by heading, config files whole or windowed) and a fixed-size
token-window baseline. Every chunk keeps repo, path, symbol and a 1-based
inclusive line range, so citations come from metadata, never from a model."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

import tree_sitter_c_sharp as tscs
from tree_sitter import Language, Node, Parser

from .corpus import SourceFile

MAX_CHUNK_LINES = 120
SPLIT_WINDOW_LINES = 80


@dataclass
class Chunk:
    id: str
    repo: str
    path: str
    sha: str
    kind: str  # method | type | toplevel | procedure | function | view | table | sql | doc_section | config | window
    symbol: str
    start: int  # 1-based, inclusive
    end: int  # 1-based, inclusive
    text: str  # exactly the cited lines
    context: str = ""  # extra text used for indexing only (path, namespace, member list)
    language: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def citation(self) -> str:
        return f"{self.repo}/{self.path}#L{self.start}-L{self.end}@{self.sha[:7]}"

    def index_text(self) -> str:
        return f"{self.context}\n{self.text}" if self.context else self.text

    def to_dict(self) -> dict:
        d = asdict(self)
        d["citation"] = self.citation
        return d


def language_of(path: str) -> str:
    p = path.lower()
    if p.endswith(".cs"):
        return "csharp"
    if p.endswith(".sql"):
        return "sql"
    if p.endswith(".md"):
        return "markdown"
    return "config"


def _make(f: SourceFile, lines: list[str], kind: str, symbol: str, start: int, end: int, context: str = "") -> list[Chunk]:
    """Build one chunk, or several windows if it is too long. start/end are 1-based."""
    while start < end and not lines[start - 1].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    spans = [(start, end)]
    if end - start + 1 > MAX_CHUNK_LINES:
        spans = []
        s = start
        while s <= end:
            e = min(end, s + SPLIT_WINDOW_LINES - 1)
            spans.append((s, e))
            if e == end:
                break
            s = e - 9  # 10-line overlap
    out = []
    for i, (a, b) in enumerate(spans):
        sym = symbol if len(spans) == 1 else f"{symbol} (part {i + 1}/{len(spans)})"
        out.append(
            Chunk(
                id=f"{f.repo}/{f.path}#L{a}-L{b}",
                repo=f.repo,
                path=f.path,
                sha=f.sha,
                kind=kind,
                symbol=sym,
                start=a,
                end=b,
                text="\n".join(lines[a - 1 : b]),
                context=f"// {f.repo}/{f.path}\n// {kind}: {sym}" + (f"\n{context}" if context else ""),
                language=language_of(f.path),
            )
        )
    return out


# ---------------------------------------------------------------- C#
_CS = Parser(Language(tscs.language()))
TYPE_NODES = {"class_declaration", "interface_declaration", "struct_declaration", "record_declaration", "record_struct_declaration", "enum_declaration"}
METHOD_NODES = {"method_declaration", "constructor_declaration", "destructor_declaration", "operator_declaration", "conversion_operator_declaration", "local_function_statement"}
NS_NODES = {"namespace_declaration", "file_scoped_namespace_declaration"}


def _name(node: Node) -> str:
    n = node.child_by_field_name("name")
    return n.text.decode() if n is not None else "?"


def _leading_start(lines: list[str], row0: int) -> int:
    """Extend a 0-based start row upwards over doc comments and attributes."""
    r = row0
    while r > 0:
        s = lines[r - 1].strip()
        if s.startswith("//") or (s.startswith("[") and s.endswith("]")):
            r -= 1
        else:
            break
    return r


def chunk_csharp(f: SourceFile) -> list[Chunk]:
    src = f.text.encode()
    lines = f.text.split("\n")
    tree = _CS.parse(src)
    chunks: list[Chunk] = []
    file_ns = ""

    def visit(node: Node, ns: str, outer: str) -> None:
        nonlocal file_ns
        for child in node.children:
            t = child.type
            if t in NS_NODES:
                name = _name(child)
                if t == "file_scoped_namespace_declaration":
                    file_ns = name
                visit(child, name, outer)
            elif t == "declaration_list":
                visit(child, ns, outer)
            elif t in TYPE_NODES:
                do_type(child, ns or file_ns, outer)

    def do_type(node: Node, ns: str, outer: str) -> None:
        tname = f"{outer}.{_name(node)}" if outer else _name(node)
        full = f"{ns}.{tname}" if ns else tname
        body = node.child_by_field_name("body")
        members = list(body.children) if body is not None else []
        methods = [m for m in members if m.type in METHOD_NODES]
        nested = [m for m in members if m.type in TYPE_NODES]
        t_start = _leading_start(lines, node.start_point[0]) + 1
        t_end = node.end_point[0] + 1
        sigs = []
        for m in methods:
            first = lines[m.start_point[0]].strip()
            sigs.append(first[:160])
        if methods:
            first_m = _leading_start(lines, methods[0].start_point[0]) + 1
            head_end = max(t_start, first_m - 1)
            ctx = f"// namespace {ns}\n// members: " + "; ".join(sigs)
            chunks.extend(_make(f, lines, "type", full, t_start, head_end, ctx))
        else:
            # no methods: the whole type (minus nested types, which get their own chunks)
            end = t_end if not nested else max(t_start, _leading_start(lines, nested[0].start_point[0]))
            chunks.extend(_make(f, lines, "type", full, t_start, end, f"// namespace {ns}"))
        for m in methods:
            a = _leading_start(lines, m.start_point[0]) + 1
            b = m.end_point[0] + 1
            mname = _name(m) if m.type != "constructor_declaration" else f"{_name(m)}.ctor"
            chunks.extend(_make(f, lines, "method", f"{full}.{mname}", a, b, f"// namespace {ns}\n// in type {full}"))
        for n in nested:
            do_type(n, ns, tname)

    visit(tree.root_node, "", "")

    # top-level statements (Program.cs style), grouped into ~50-line runs
    globals_ = [c for c in tree.root_node.children if c.type == "global_statement"]
    run: list[Node] = []

    def flush() -> None:
        if run:
            a = _leading_start(lines, run[0].start_point[0]) + 1
            b = run[-1].end_point[0] + 1
            chunks.extend(_make(f, lines, "toplevel", f"{f.path.rsplit('/', 1)[-1]} top-level statements", a, b))
            run.clear()

    for g in globals_:
        if run and g.end_point[0] - run[0].start_point[0] > 50:
            flush()
        run.append(g)
    flush()

    if not chunks:
        chunks.extend(_make(f, lines, "type", f.path.rsplit("/", 1)[-1], 1, len(lines)))
    return chunks


# ---------------------------------------------------------------- SQL
_SQL_CREATE = re.compile(
    r"^\s*(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?(?:UNIQUE\s+)?(?:(?:NON)?CLUSTERED\s+)?"
    r"(PROCEDURE|PROC|FUNCTION|VIEW|TABLE|TYPE|SEQUENCE|SCHEMA|TRIGGER|INDEX|ROLE|USER|PARTITION\s+FUNCTION|PARTITION\s+SCHEME|FILEGROUP|SECURITY\s+POLICY)\s+"
    r"([\[\]\w\.\s]+?)(?:\s|\(|$)",
    re.IGNORECASE | re.MULTILINE,
)
_SQL_KIND = {"PROC": "procedure", "PROCEDURE": "procedure", "FUNCTION": "function", "VIEW": "view", "TABLE": "table"}


def chunk_sql(f: SourceFile) -> list[Chunk]:
    lines = f.text.split("\n")
    chunks: list[Chunk] = []
    start = 1
    batches: list[tuple[int, int]] = []
    for i, line in enumerate(lines, 1):
        if re.fullmatch(r"\s*GO\s*;?\s*", line, re.IGNORECASE):
            if i - 1 >= start:
                batches.append((start, i - 1))
            start = i + 1
    if start <= len(lines):
        batches.append((start, len(lines)))
    # one chunk per object; follow-on batches (indexes, constraints, extended
    # properties) are merged into the object they belong to
    objs: list[list] = []  # [kind, symbol, start, end]
    for a, b in batches:
        body = "\n".join(lines[a - 1 : b])
        if not body.strip():
            continue
        m = _SQL_CREATE.search(body)
        kind = _SQL_KIND.get(m.group(1).upper().split()[0], "sql") if m else "sql"
        if m and kind != "sql" or not objs:
            symbol = re.sub(r"[\[\]\s]", "", m.group(2)) if m else f.path.rsplit("/", 1)[-1]
            if m and kind == "sql":
                symbol = re.sub(r"[\[\]\s]", "", m.group(2))
            objs.append([kind, symbol, a, b])
        else:
            objs[-1][3] = b
    for kind, symbol, a, b in objs:
        chunks.extend(_make(f, lines, kind, symbol, a, b))
    return chunks


# ---------------------------------------------------------------- Markdown
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def chunk_markdown(f: SourceFile) -> list[Chunk]:
    lines = f.text.split("\n")
    heads: list[tuple[int, int, str]] = []  # (line, level, title)
    fence = False
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            fence = not fence
            continue
        m = None if fence else _HEADING.match(line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2)))
    chunks: list[Chunk] = []
    fname = f.path.rsplit("/", 1)[-1]
    first = heads[0][0] if heads else len(lines) + 1
    if first > 1 and "\n".join(lines[: first - 1]).strip():
        chunks.extend(_make(f, lines, "doc_section", fname, 1, first - 1))
    stack: list[tuple[int, str]] = []
    for idx, (ln, level, title) in enumerate(heads):
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        end = heads[idx + 1][0] - 1 if idx + 1 < len(heads) else len(lines)
        path_sym = " > ".join(t for _, t in stack)
        chunks.extend(_make(f, lines, "doc_section", f"{fname}: {path_sym}", ln, max(ln, end)))
    return chunks


# ---------------------------------------------------------------- config
def chunk_config(f: SourceFile) -> list[Chunk]:
    lines = f.text.split("\n")
    return _make(f, lines, "config", f.path.rsplit("/", 1)[-1], 1, max(1, len(lines)))


def chunk_structural(f: SourceFile) -> list[Chunk]:
    lang = language_of(f.path)
    if lang == "csharp":
        return chunk_csharp(f)
    if lang == "sql":
        return chunk_sql(f)
    if lang == "markdown":
        return chunk_markdown(f)
    return chunk_config(f)


# ---------------------------------------------------------------- baseline
WINDOW_TOKENS = 200  # whitespace tokens, roughly 400-500 model word-pieces for code
WINDOW_STRIDE = 150  # so consecutive windows overlap by about 25%


def chunk_fixed(f: SourceFile) -> list[Chunk]:
    lines = f.text.split("\n")
    counts = [len(line.split()) for line in lines]
    out: list[Chunk] = []
    s = 0
    n = len(lines)
    while s < n:
        tok, e = 0, s
        while e < n and (tok < WINDOW_TOKENS or e == s):
            tok += counts[e]
            e += 1
        a, b = s + 1, e
        if "\n".join(lines[a - 1 : b]).strip():
            out.append(
                Chunk(
                    id=f"{f.repo}/{f.path}#L{a}-L{b}",
                    repo=f.repo, path=f.path, sha=f.sha, kind="window",
                    symbol=f"{f.path.rsplit('/', 1)[-1]} L{a}-L{b}", start=a, end=b,
                    text="\n".join(lines[a - 1 : b]), context=f"// {f.repo}/{f.path}",
                    language=language_of(f.path),
                )
            )
        if e >= n:
            break
        # advance by ~WINDOW_STRIDE tokens
        tok, ns = 0, s
        while ns < e - 1 and tok < WINDOW_STRIDE:
            tok += counts[ns]
            ns += 1
        s = max(ns, s + 1)
    return out


CHUNKERS = {"structural": chunk_structural, "fixed": chunk_fixed}


def chunk_all(files: list[SourceFile], chunker: str) -> list[Chunk]:
    fn = CHUNKERS[chunker]
    out: list[Chunk] = []
    seen: dict[str, int] = {}
    for f in files:
        for c in fn(f):
            if c.id in seen:
                seen[c.id] += 1
                c.id = f"{c.id}~{seen[c.id]}"
            else:
                seen[c.id] = 0
            out.append(c)
    return out
