"""Mutation testing limited to the lines the reference solution adds or changes."""

from __future__ import annotations

import ast
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ..config import Config
from .. import sandbox

CMP = {ast.Eq: "!=", ast.NotEq: "==", ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">",
       ast.Is: "is not", ast.IsNot: "is", ast.In: "not in", ast.NotIn: "in"}
CMP_SRC = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=",
           ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in"}
BIN = {ast.Add: ("+", "-"), ast.Sub: ("-", "+"), ast.Mult: ("*", "//"), ast.FloorDiv: ("//", "*"),
       ast.Mod: ("%", "*"), ast.BitOr: ("|", "&"), ast.BitAnd: ("&", "|")}


@dataclass(frozen=True)
class Mutant:
    file: str
    line: int
    op: str
    start: int
    end: int
    new: str
    old: str

    @property
    def id(self) -> str:
        return f"{Path(self.file).name}:{self.line}:{self.op}:{self.start}"


def added_lines(patch: str) -> dict[str, set[int]]:
    """Post-image line numbers added by a unified diff, per file."""
    out: dict[str, set[int]] = {}
    current, n = None, 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            n = int(re.match(r"@@ -\S+ \+(\d+)", line).group(1))
        elif current and line.startswith("+"):
            out.setdefault(current, set()).add(n)
            n += 1
        elif current and not line.startswith("-") and not line.startswith("\\"):
            n += 1
    return out


def _offsets(text: str) -> list[int]:
    pos, out = 0, []
    for line in text.splitlines(keepends=True):
        out.append(pos)
        pos += len(line.encode())
    return out


def mutants_for(file: str, text: str, lines: set[int]) -> list[Mutant]:
    tree = ast.parse(text)
    raw = text.encode()
    off = _offsets(text)
    out: list[Mutant] = []
    skip: set[int] = set()

    def span(node) -> tuple[int, int]:
        return off[node.lineno - 1] + node.col_offset, off[node.end_lineno - 1] + node.end_col_offset

    def add(node, op, new, a=None, b=None):
        s, e = span(node) if a is None else (a, b)
        old = raw[s:e].decode()
        if old != new:
            out.append(Mutant(file, node.lineno, op, s, e, new, old))

    # Docstrings, annotations, overload stubs and TYPE_CHECKING blocks carry no behaviour.
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Module, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
                skip.update(id(n) for n in ast.walk(node.body[0]))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            for a in [*args.args, *args.posonlyargs, *args.kwonlyargs, args.vararg, args.kwarg]:
                if a is not None and a.annotation:
                    skip.update(id(n) for n in ast.walk(a.annotation))
            if node.returns:
                skip.update(id(n) for n in ast.walk(node.returns))
            if any("overload" in ast.unparse(d) for d in node.decorator_list):
                skip.update(id(n) for n in ast.walk(node))
        if isinstance(node, ast.AnnAssign):
            skip.update(id(n) for n in ast.walk(node.annotation))
            if node.value is None:
                skip.add(id(node))
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
            skip.update(id(n) for n in ast.walk(node))
        if isinstance(node, ast.Call) and ast.unparse(node.func) in ("t.cast", "cast", "t.TypeVar"):
            skip.update(id(n) for n in ast.walk(node.args[0])) if node.args else None
        if isinstance(node, ast.JoinedStr):
            skip.update(id(n) for n in node.values if isinstance(n, ast.Constant))
            for v in node.values:
                if isinstance(v, ast.FormattedValue) and v.format_spec:
                    skip.update(id(n) for n in ast.walk(v.format_spec))

    for node in ast.walk(tree):
        if id(node) in skip or getattr(node, "lineno", None) not in lines:
            continue
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in CMP:
            a = off[node.left.end_lineno - 1] + node.left.end_col_offset
            b = off[node.comparators[0].lineno - 1] + node.comparators[0].col_offset
            gap, src = raw[a:b].decode(), CMP_SRC[type(node.ops[0])]
            if src in gap:
                add(node, "compare", gap.replace(src, CMP[type(node.ops[0])], 1), a, b)
        elif isinstance(node, ast.BoolOp):
            x, y = node.values[0], node.values[1]
            a = off[x.end_lineno - 1] + x.end_col_offset
            b = off[y.lineno - 1] + y.col_offset
            gap = raw[a:b].decode()
            p, q = ("and", "or") if isinstance(node.op, ast.And) else ("or", "and")
            if p in gap:
                add(node, "bool", gap.replace(p, q, 1), a, b)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            s, e = span(node.operand)
            add(node, "drop-not", f"bool({raw[s:e].decode()})")
        elif isinstance(node, ast.BinOp) and type(node.op) in BIN:
            a = off[node.left.end_lineno - 1] + node.left.end_col_offset
            b = off[node.right.lineno - 1] + node.right.col_offset
            gap = raw[a:b].decode()
            p, q = BIN[type(node.op)]
            if p in gap:
                add(node, "arith", gap.replace(p, q, 1), a, b)
        elif isinstance(node, ast.Constant):
            v = node.value
            if v is True or v is False:
                add(node, "const", str(not v))
            elif isinstance(v, int):
                add(node, "const", str(v + 1))
            elif isinstance(v, str) and v and raw[span(node)[0]:span(node)[0] + 1] in (b'"', b"'"):
                add(node, "const", repr(v + "XX"))
        elif isinstance(node, (ast.If, ast.While)):
            add(node.test, "if-true", "True")
            add(node.test, "if-false", "False")
        elif isinstance(node, ast.IfExp):
            add(node.test, "ifexp-true", "True")
            add(node.test, "ifexp-false", "False")
        elif isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            add(node.value, "return-none", "None")
        elif isinstance(node, (ast.Expr, ast.AugAssign, ast.Raise)) and not isinstance(
                getattr(node, "value", None), ast.Constant):
            add(node, "drop-stmt", "pass")
        elif isinstance(node, ast.Break):
            add(node, "loop", "continue")
        elif isinstance(node, ast.Continue):
            add(node, "loop", "break")
        elif isinstance(node, ast.JoinedStr) and raw[span(node)[0]:span(node)[0] + 2] in (b'f"', b"f'"):
            add(node, "fstring", '""')
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg and kw.lineno in lines and len(node.keywords) + len(node.args) > 1:
                    s = off[kw.lineno - 1] + kw.col_offset
                    e = off[kw.end_lineno - 1] + kw.end_col_offset
                    tail = re.match(rb"\s*,", raw[e:])
                    if tail:
                        add(kw, "drop-kwarg", "", s, e + tail.end())
    uniq = {(m.start, m.end, m.new): m for m in out}
    valid = []
    for m in sorted(uniq.values(), key=lambda m: (m.start, m.op, m.new)):
        try:
            compile(apply(text, m), file, "exec")
            valid.append(m)
        except SyntaxError:
            pass
    return valid


def apply(text: str, m: Mutant) -> str:
    raw = text.encode()
    return (raw[: m.start] + m.new.encode() + raw[m.end:]).decode()


def all_mutants(cfg: Config, ref: Path, patch: str) -> list[Mutant]:
    out = []
    for file, lines in sorted(added_lines(patch).items()):
        if file.startswith(cfg.repo["src"] + "/") and file.endswith(".py"):
            out += mutants_for(file, (ref / file).read_text(), lines)
    return out


def sample(mutants: list[Mutant], limit: int) -> list[Mutant]:
    """Deterministic, evenly spread sample when there are more than the limit."""
    if len(mutants) <= limit:
        return mutants
    step = len(mutants) / limit
    return [mutants[int(i * step)] for i in range(limit)]


def killed(report: dict) -> bool:
    return report.get("reward") != 1.0


def run_variant(cfg: Config, ref_src: Path, tests_dir: Path, edits: dict[str, str],
                full: bool = True) -> dict:
    """Grade the reference with some files replaced. Feature tests first, then everything."""
    with tempfile.TemporaryDirectory(prefix="tw-var-") as d:
        src = Path(d) / "src"
        shutil.copytree(ref_src, src, ignore=shutil.ignore_patterns("__pycache__"))
        for rel, text in edits.items():
            p = src / Path(rel).relative_to(cfg.repo["src"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        rep = sandbox.grade(cfg, src, tests_dir, "feature", timeout=200)
        rep["by"] = "feature"
        if full and not killed(rep):
            rep = sandbox.grade(cfg, src, tests_dir, "regression", timeout=700)
            rep["by"] = "regression"
        return rep


def run(cfg: Config, ref: Path, patch: str, tests_dir: Path, limit: int) -> dict:
    every = all_mutants(cfg, ref, patch)
    chosen = sample(every, limit)
    src = ref / cfg.repo["src"]

    def one(m: Mutant) -> dict:
        rep = run_variant(cfg, src, tests_dir, {m.file: apply((ref / m.file).read_text(), m)})
        return {"id": m.id, "file": m.file, "line": m.line, "op": m.op, "old": m.old, "new": m.new,
                "killed": killed(rep), "by": rep["by"] if killed(rep) else None,
                "n_failed": len(rep.get("feature", {}).get("failed", []))}

    with ThreadPoolExecutor(sandbox.workers()) as ex:
        results = list(ex.map(one, chosen))
    k = sum(r["killed"] for r in results)
    return {"generated": len(every), "run": len(results), "killed": k,
            "killed_by_feature": sum(r["by"] == "feature" for r in results),
            "killed_by_regression": sum(r["by"] == "regression" for r in results),
            "score": round(k / len(results), 4) if results else None,
            "survivors": [r for r in results if not r["killed"]], "results": results}
