"""Small, deterministic operations on generated test files."""

from __future__ import annotations

import ast
import re


def functions(text: str) -> dict[str, tuple[int, int]]:
    """Top-level and class-level test functions with their line ranges."""
    out = {}
    tree = ast.parse(text)
    bodies = [tree.body] + [n.body for n in tree.body if isinstance(n, ast.ClassDef)]
    for body in bodies:
        for n in body:
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_"):
                out[n.name] = (min([n.lineno, *(d.lineno for d in n.decorator_list)]), n.end_lineno)
    return out


def source_of(text: str, name: str) -> str:
    a, b = functions(text)[name]
    return "\n".join(text.splitlines()[a - 1: b])


def remove(text: str, names: set[str]) -> str:
    lines = text.splitlines()
    for a, b in sorted((r for n, r in functions(text).items() if n in names), reverse=True):
        del lines[a - 1: b]
    return re.sub(r"\n{4,}", "\n\n\n", "\n".join(lines).rstrip() + "\n")


def func_of(nodeid: str) -> str:
    return nodeid.split("::")[-1].split("[")[0]


def rule_of(name: str) -> int | None:
    m = re.match(r"test_r(\d\d)_", func_of(name))
    return int(m.group(1)) if m else None


def coverage(nodeids: list[str]) -> dict[int, int]:
    out: dict[int, int] = {}
    for n in {func_of(x) for x in nodeids}:
        r = rule_of(n)
        if r:
            out[r] = out.get(r, 0) + 1
    return out


def failure_excerpt(log: str, name: str, limit: int = 1400) -> str:
    """The pytest failure block for one test."""
    m = re.search(rf"^_+ (?:\w+\.)?{re.escape(name)}(?:\[.*?\])? _+$(.*?)(?=^_{{4,}} |^=+ |\Z)", log, re.M | re.S)
    return (m.group(1).strip()[-limit:] if m else "(no traceback captured)")
