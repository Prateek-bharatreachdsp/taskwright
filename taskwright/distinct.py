"""Executable proof that the tasks are different: every test file against every solution."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import repo, sandbox
from .config import Config
from .gates.mutation import added_lines
from .validate import tasks_in


def solved(cfg: Config, task: Path) -> Path:
    tree = repo.checkout(cfg, cfg.work / "distinct" / task.name)
    repo.apply_patch(tree, (task / "solution/solution.patch").read_text())
    return tree


def words(task: Path) -> set[str]:
    text = (task / "instruction.md").read_text().split("## Requirements")[1].split("## Compatibility")[0]
    return {w for w in re.findall(r"[a-z_]{4,}", text.lower())}


def matrix(cfg: Config) -> dict:
    tasks = tasks_in(cfg)
    sandbox.build_image(cfg)
    trees = {t.name: solved(cfg, t) for t in tasks}
    f2p = {t.name: json.loads((t / "tests/fail_to_pass.json").read_text()) for t in tasks}
    files = {t.name: {p.name: p.read_text() for p in (t / "tests/feature").glob("test_*.py")} for t in tasks}

    def cell(pair):
        a, b = pair
        out = sandbox.run_outcomes(cfg, trees[b] / cfg.repo["src"], files[a])
        return a, b, sum(out.get(x) == "passed" for x in f2p[a]), len(f2p[a])

    names = [t.name for t in tasks]
    with ThreadPoolExecutor(sandbox.workers()) as ex:
        cells = list(ex.map(cell, [(a, b) for a in names for b in names]))
    touched = {t.name: {(f, n) for f, ns in added_lines((t / "solution/solution.patch").read_text()).items()
                        for n in ns} for t in tasks}
    lex = {t.name: words(t) for t in tasks}
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            pairs.append({"a": a, "b": b,
                          "shared_files": sorted({f for f, _ in touched[a]} & {f for f, _ in touched[b]}),
                          "requirement_word_jaccard": round(len(lex[a] & lex[b]) / len(lex[a] | lex[b]), 3)})
    ok = all((p == n) if a == b else p == 0 for a, b, p, n in cells)
    return {"ok": ok, "tasks": names, "pairs": pairs,
            "cells": [{"tests": a, "solution": b, "passed": p, "total": n} for a, b, p, n in cells]}


def show(res: dict) -> str:
    rows = ["rows: feature tests, columns: solutions (passed/total)"]
    for a in res["tasks"]:
        rows.append("  ".join(f"{c['passed']:>3}/{c['total']:<3}" for b in res["tasks"] for c in res["cells"]
                              if c["tests"] == a and c["solution"] == b) + f"  {a}")
    return "\n".join(rows)
