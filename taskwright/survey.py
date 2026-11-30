"""Static survey of the target repository, and the variation plan built from it.

Nothing here knows about click: seams are found from the package's own modules,
public names and tests.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import Config


@dataclass
class Seam:
    id: str
    file: str
    symbols: list[str]
    lines: int
    methods: int
    test_refs: int
    api: list[str] = field(default_factory=list)


def public_names(init: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.parse(init.read_text()).body:
        if isinstance(node, ast.ImportFrom) and node.level:
            names |= {a.asname or a.name for a in node.names}
    return {n for n in names if not n.startswith("_")}


def _sig(node: ast.FunctionDef) -> str:
    return f"{node.name}({ast.unparse(node.args)})"[:160]


def survey(cfg: Config, root: Path) -> list[Seam]:
    src = root / cfg.repo["src"]
    public = public_names(src / "__init__.py")
    tests = "\n".join(p.read_text(errors="replace") for p in sorted((root / cfg.repo["tests"]).rglob("test_*.py")))
    seams: list[Seam] = []
    for path in sorted(src.glob("*.py")):
        tree = ast.parse(path.read_text())
        tops = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in public]
        big = [n for n in tops if isinstance(n, ast.ClassDef) and n.end_lineno - n.lineno > 250]
        groups: list[tuple[str, list]] = [(f"{path.stem}.{n.name}", [n]) for n in big]
        rest = [n for n in tops if n not in big]
        if rest:
            groups.append((path.stem, rest))
        for gid, nodes in groups:
            api = []
            for n in nodes:
                if isinstance(n, ast.ClassDef):
                    api += [f"{n.name}.{_sig(m)}" for m in n.body
                            if isinstance(m, ast.FunctionDef) and (not m.name.startswith("_") or m.name == "__init__")]
                else:
                    api.append(_sig(n))
            api = list(dict.fromkeys(api))
            names = list(dict.fromkeys(n.name for n in nodes))
            refs = sum(len(re.findall(rf"\b{re.escape(n)}\b", tests)) for n in names)
            refs += sum(len(re.findall(rf"\.{re.escape(a.split('.')[1].split('(')[0])}\b", tests))
                        for a in api if "." in a.split("(")[0] and "__" not in a)
            seams.append(Seam(gid, f"{cfg.repo['src']}/{path.name}", names,
                              sum(n.end_lineno - n.lineno + 1 for n in nodes), len(api), refs, api))
    return [s for s in seams if s.lines >= 60 and s.test_refs >= 15]


@dataclass
class Cell:
    id: str
    seam: str
    archetype: str
    partner: str
    tier: str = "standard"


def plan(cfg: Config, seams: list[Seam], n: int) -> list[Cell]:
    """Greedy maximin over (seam, archetype, partner): no two cells share a seam or an
    archetype until every one has been used, and files are spread before they repeat."""
    seed = str(cfg.plan["seed"])
    arch = [a["id"] for a in cfg.plan["archetypes"]]
    tiers = cfg.plan.get("tiers", ["standard"])

    def noise(*parts: str) -> float:
        return int(hashlib.sha256("|".join((seed, *parts)).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF

    by_id = {s.id: s for s in seams}
    cells: list[Cell] = []
    while len(cells) < n:
        best, best_score = None, None
        for s in seams:
            for a in arch:
                if any(c.seam == s.id and c.archetype == a for c in cells):
                    continue
                score = (
                    -sum(c.seam == s.id for c in cells),
                    -sum(c.archetype == a for c in cells),
                    -sum(by_id[c.seam].file == s.file for c in cells),
                    min(s.test_refs, 120) / 120 + noise(s.id, a),
                )
                if best_score is None or score > best_score:
                    best, best_score = (s, a), score
        if best is None:
            break
        s, a = best
        partners = [p for p in seams if p.file != s.file] or seams
        partner = min(partners, key=lambda p: (sum(c.partner == p.id for c in cells), noise(p.id, s.id, a)))
        cells.append(Cell(f"c{len(cells) + 1:02d}-{s.id.lower().replace('.', '-')}-{a}", s.id, a, partner.id,
                          tiers[len(cells) % len(tiers)]))
    return cells


def to_dict(seams: list[Seam], cells: list[Cell]) -> dict:
    return {"seams": [asdict(s) for s in seams], "plan": [asdict(c) for c in cells]}
