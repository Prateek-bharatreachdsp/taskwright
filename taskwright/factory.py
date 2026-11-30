"""The task factory: from an empty slot in the variation plan to a validated package."""

from __future__ import annotations

import ast
import json
import shutil
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from string import Template

from . import __version__, package, repo, sandbox, schemas, survey, testfile
from .config import Config, read_json, sha, tree_hash, write_json
from .gates import mutation
from .llm import LLM, WRITE, BudgetStop, CassetteMiss, normalise

PROMPTS = Path(__file__).parent / "prompts"


class Reject(Exception):
    """This candidate cannot become a valid task; the reason is kept as evidence."""


def prompt(name: str, **kw) -> str:
    return Template((PROMPTS / f"{name}.md").read_text()).substitute(**kw)


def identifiers(root: Path) -> set[str]:
    """Every name defined, taken as a parameter, or set as an attribute in a source tree."""
    out: set[str] = set()
    for p in root.rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text())):
            if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                out.add(n.name)
            elif isinstance(n, ast.arg):
                out.add(n.arg)
            elif isinstance(n, ast.Attribute):
                out.add(n.attr)
            elif isinstance(n, ast.Name):
                out.add(n.id)
            elif isinstance(n, ast.keyword) and n.arg:
                out.add(n.arg)
    return out


def parameters(root: Path) -> dict[str, set[str]]:
    """Parameter names of every function and class (through __init__), by simple name."""
    out: dict[str, set[str]] = {}

    def args(fn) -> set[str]:
        a = fn.args
        return {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs]}

    for p in root.rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text())):
            if isinstance(n, ast.FunctionDef):
                out.setdefault(n.name, set()).update(args(n))
            elif isinstance(n, ast.ClassDef):
                for m in n.body:
                    if isinstance(m, ast.FunctionDef) and m.name == "__init__":
                        out.setdefault(n.name, set()).update(args(m))
    return out


def signature_params(sig: str) -> set[str]:
    """Parameter names in a signature written by the designer, e.g. "f(a, b: int = 1)"."""
    inner = sig[sig.find("(") + 1: sig.rfind(")")] if "(" in sig else ""
    try:
        fn = ast.parse(f"def _({inner}): ...").body[0]
    except SyntaxError:
        return set()
    return {x.arg for x in [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]}


class Context:
    """Facts shared by every candidate."""

    def __init__(self, cfg: Config, mode: str):
        self.cfg, self.mode = cfg, mode
        self.work = cfg.work / mode
        sandbox.build_image(cfg)
        self.base = repo.checkout(cfg, self.work / "base")
        self.upstream = {name: repo.checkout(cfg, self.work / f"upstream-{name}", sha_)
                         for name, sha_ in cfg.upstream["pins"].items()}
        self.base_names = identifiers(self.base / cfg.repo["src"])
        self.base_params = parameters(self.base / cfg.repo["src"])
        self.upstream_params = [parameters(p / cfg.repo["src"]) for p in self.upstream.values()]
        self.upstream_names = set().union(*(identifiers(p / cfg.repo["src"]) for p in self.upstream.values()))
        self.baseline = baseline(cfg, self.base)
        self.seams = survey.survey(cfg, self.base)
        self.by_id = {s.id: s for s in self.seams}


def baseline(cfg: Config, base: Path) -> dict:
    """Run the untouched suite repeatedly; only tests that pass every time are regression tests."""
    path = cfg.evidence / "baseline.json"
    have = read_json(path)
    if have and have["commit"] == cfg.commit and have["image"] == sandbox.image_tag(cfg):
        return have
    runs = cfg.gates["baseline_runs"]
    with ThreadPoolExecutor(sandbox.workers()) as ex:
        res = list(ex.map(lambda i: sandbox.run_outcomes(cfg, base / cfg.repo["src"], None, seed=i), range(runs)))
    for r in res:
        r.pop("<log>")
    failing = sorted({t for r in res for t, o in r.items() if o in ("failed", "xpassed")})
    passing = sorted(t for t in res[0] if all(r.get(t) == "passed" for r in res))
    flaky = sorted(t for r in res for t in r if len({x.get(t) for x in res}) > 1)
    out = {"commit": cfg.commit, "image": sandbox.image_tag(cfg), "runs": runs, "seeds": list(range(runs)),
           "passing": len(passing), "failing": failing, "flaky": sorted(set(flaky)),
           "skipped": sum(o == "skipped" for o in res[0].values()),
           "xfailed": sum(o == "xfailed" for o in res[0].values()), "pass_to_pass": passing}
    write_json(path, out)
    if failing:
        raise RuntimeError(f"baseline is not green: {failing[:5]}")
    return out


class Candidate:
    def __init__(self, ctx: Context, cell: survey.Cell):
        self.ctx, self.cfg, self.cell = ctx, ctx.cfg, cell
        self.dir = ctx.work / "cands" / cell.id
        self.llm = LLM(ctx.cfg, cell.id, ctx.mode)
        self.events: list[dict] = []
        self.status, self.reason = "designing", ""
        self.spec: dict = {}
        self.stats: dict = {}

    # ---- helpers -------------------------------------------------------------------

    def log(self, stage: str, **kw) -> None:
        self.events.append({"stage": stage, **kw})
        shown = " ".join(f"{k}={v}" for k, v in kw.items() if not isinstance(v, (list, dict)))
        print(f"[{self.cell.id}] {stage}: {shown}", flush=True)
        self.save()

    def save(self) -> None:
        write_json(self.cfg.evidence / "factory" / f"{self.cell.id}.json",
                   {"cell": vars(self.cell), "status": self.status, "reason": self.reason,
                    "title": self.spec.get("title"), "slug": self.spec.get("slug"),
                    "stats": self.stats, "events": self.events, "replay_drift": self.llm.drift})

    @property
    def instruction(self) -> str:
        return package.instruction(self.cfg, self.spec)

    @property
    def common(self) -> dict:
        r = self.cfg.repo
        return {"repo_name": r["name"], "tag": r["tag"], "commit": self.cfg.commit, "src": r["src"],
                "package": r["package"], "min_rules": str(self.cfg.gates["min_rules"])}

    @property
    def test_name(self) -> str:
        return f"test_{self.spec['slug'].replace('-', '_')}.py"

    @property
    def test_file(self) -> str:
        return f"{self.cfg.repo['tests']}/{self.test_name}"

    @property
    def test_path(self) -> Path:
        return self.dir / "tests" / self.test_file

    @property
    def test_text(self) -> str:
        return self.test_path.read_text()

    def src(self, tree: str) -> Path:
        return self.dir / tree / self.cfg.repo["src"]

    def outcomes(self, src: Path, seed: int = 0) -> dict[str, str]:
        return sandbox.run_outcomes(self.cfg, src, {self.test_name: self.test_text}, seed=seed)

    def patch(self, tree: str = "ref") -> str:
        return repo.diff(self.dir / tree, self.cfg.repo["src"])

    # ---- 1. design and review -------------------------------------------------------

    def design(self, taken: list[str]) -> None:
        seam, partner = self.ctx.by_id[self.cell.seam], self.ctx.by_id[self.cell.partner]
        arch = next(a["text"] for a in self.cfg.plan["archetypes"] if a["id"] == self.cell.archetype)
        new_up = sorted(self.ctx.upstream_names - self.ctx.base_names)
        resp = self.llm.call("design", "designer", prompt(
            "design", **self.common, seam=seam.id, file=seam.file, symbols=", ".join(seam.symbols[:12]),
            archetype=arch, partner=partner.id, partner_symbols=", ".join(partner.symbols[:8]),
            taken="\n".join(f"- {t}" for t in taken) or "(none yet)",
            forbidden=", ".join(new_up[:200]) or "(none)")
            + (prompt("hard") if self.cell.tier == "hard" else ""), cwd=self.ctx.base, schema=schemas.SPEC)
        self.spec = resp.data
        if not self.spec.get("feasible"):
            raise Reject(f"designer found no sensible feature for this slot: {self.spec.get('reason', '')[:300]}")
        self.log("design", title=self.spec["title"], rules=len(self.spec["rules"]))
        for round_ in range(self.cfg.gates["max_critic_rounds"]):
            issues = self.static_issues()
            resp = self.llm.call(f"critic{round_ + 1}", "critic",
                                 prompt("critic", **self.common, instruction=self.instruction),
                                 cwd=self.ctx.base, schema=schemas.ISSUES)
            issues += resp.data["issues"]
            blocking = [i for i in issues if i["severity"] == "blocking"]
            self.log("critic", round=round_ + 1, blocking=len(blocking), minor=len(issues) - len(blocking),
                     issues=issues)
            if not blocking:
                break
            resp = self.llm.call(f"revise{round_ + 1}", "designer", prompt(
                "revise", **self.common, spec=json.dumps(self.spec, indent=1), issues=json.dumps(issues, indent=1)),
                cwd=self.ctx.base, schema=schemas.SPEC)
            self.spec = resp.data
            self.log("revise", round=round_ + 1, title=self.spec["title"], rules=len(self.spec["rules"]))
        left = self.static_issues()
        if left:
            raise Reject("specification still breaks a static rule: " + "; ".join(i["problem"] for i in left))
        self.status = "designed"
        self.save()

    def static_issues(self) -> list[dict]:
        out = []
        changed: set[str] = set()

        def issue(rule, problem, suggestion):
            out.append({"rule": rule, "severity": "blocking", "problem": problem, "suggestion": suggestion})

        for api in self.spec["public_api"]:
            name = api["name"].split("(")[0].split(".")[-1].strip()
            if name.startswith("__"):
                name = api["name"].split("(")[0].split(".")[-2].strip() if "." in api["name"] else name
            if name in self.ctx.base_params:  # an existing callable may only gain new parameters
                new = signature_params(api["signature"]) - self.ctx.base_params[name]
                clash = sorted(n for n in new for up in self.ctx.upstream_params if n in up.get(name, set()))
                if clash:
                    issue("public_api", f"`{name}` already has {', '.join(clash)} upstream", "use a different name")
                elif not new and name not in changed:
                    changed.add(name)
                continue
            where = [w for w, names in (("the starting commit", self.ctx.base_names),
                                        ("upstream main", self.ctx.upstream_names)) if name in names]
            if where:
                issue("public_api", f"the name `{name}` already occurs in {' and '.join(where)}",
                      "introduce a name that is not used anywhere in the source")
        if len(changed) == len(self.spec["public_api"]):
            issue("public_api", "nothing in the public interface is new", "add a new name or a new parameter")
        ids = [r["id"] for r in self.spec["rules"]]
        if ids != [f"R{i + 1}" for i in range(len(ids))] or len(ids) > 16:
            issue("rules", "rule ids must be R1, R2, ... in order, at most 16", "renumber the rules")
        if len(ids) < self.cfg.gates["min_rules"]:
            issue("rules", f"only {len(ids)} rules", f"write at least {self.cfg.gates['min_rules']}")
        words = [w for w in self.spec["slug"].split("-") if w]
        if not all(w.isalnum() and w.islower() for w in words) or not 2 <= len(words) <= 6:
            issue("slug", "slug is not 2 to 6 lowercase words joined by hyphens", "fix the slug")
        return out

    # ---- 2. reference, tests, and the argument between them ---------------------------

    def build(self) -> None:
        for tree in ("ref", "tests", "blind"):
            repo.checkout(self.cfg, self.dir / tree)
        self.llm.call("implement", "implementer", prompt("implement", **self.common, instruction=self.instruction),
                      cwd=self.dir / "ref", tools=WRITE)
        self.confine("ref")
        if not self.patch().strip():
            raise Reject("reference implementation is empty")
        self.no_regressions("ref")
        self.llm.call("tests", "tester", prompt("tests", **self.common, instruction=self.instruction,
                                                test_file=self.test_file), cwd=self.dir / "tests", tools=WRITE)
        self.check_test_file()
        self.reconcile("ref")
        self.llm.call("blind", "blind", prompt("implement", **self.common, instruction=self.instruction),
                      cwd=self.dir / "blind", tools=WRITE)
        self.confine("blind")
        out = self.outcomes(self.src("blind"))
        real = {t: o for t, o in out.items() if "::" in t}
        self.stats["blind_first_try"] = {"passed": sum(o == "passed" for o in real.values()), "total": len(real)}
        self.log("blind", passed=self.stats["blind_first_try"]["passed"], total=len(real))
        self.reconcile("blind")
        self.reconcile("ref")
        self.mutate()
        self.sabotage()
        self.close_gaps()
        self.finish()

    def confine(self, tree: str) -> None:
        """Keep only changes inside the package source."""
        path = self.dir / tree
        patch = self.patch(tree)
        repo.reset(path)
        repo.apply_patch(path, patch)

    def check_test_file(self) -> None:
        if not self.test_path.exists():
            # Models sometimes save the right file in the wrong folder. Move it; never edit it.
            found = sorted(p for p in (self.dir / "tests").rglob(self.test_name) if ".git" not in p.parts)
            if len(found) != 1:
                raise Reject("test author did not create the test file")
            self.log("tests", relocated=str(found[0].relative_to(self.dir / "tests")))
            self.test_path.parent.mkdir(parents=True, exist_ok=True)
            found[0].rename(self.test_path)
        text = self.test_text
        repo.reset(self.dir / "tests")
        self.test_path.write_text(text)
        names = testfile.functions(text)
        bad = {n for n in names if testfile.rule_of(n) is None}
        if bad:
            self.test_path.write_text(testfile.remove(text, bad))
            self.log("tests", removed_unnamed=sorted(bad))
        self.log("tests", functions=len(testfile.functions(self.test_text)))

    def no_regressions(self, tree: str, rounds: int = 2) -> None:
        p2p = self.ctx.baseline["pass_to_pass"]
        for i in range(rounds + 1):
            out = sandbox.run_outcomes(self.cfg, self.src(tree), None)
            broken = [t for t in p2p if out.get(t) != "passed"]
            self.log("regression", tree=tree, round=i, broken=len(broken), tests=broken[:20])
            if not broken:
                return
            if i == rounds:
                raise Reject(f"implementation breaks {len(broken)} existing tests")
            log = normalise(out["<log>"])
            fixes = "\n\n".join(f"Existing test `{t}` now fails:\n{testfile.failure_excerpt(log, testfile.func_of(t))}"
                                for t in broken[:12])
            if tree == "ref":
                self.llm.call(f"fix-regression{i + 1}", "implementer", prompt(
                    "fix_impl", **self.common, fixes=fixes, instruction=self.instruction),
                    cwd=self.dir / tree, tools=WRITE)
                self.confine(tree)
            else:
                return

    def failing(self, tree: str) -> tuple[list[str], dict[str, str]]:
        out = self.outcomes(self.src(tree))
        log = normalise(out.pop("<log>"))
        if any(t.startswith("<collect>") for t in out) or not out:
            return ["<collection>"], {"<collection>": log[-2500:]}
        bad: dict[str, str] = {}
        for t, o in out.items():
            name = testfile.func_of(t)
            if o != "passed" and name not in bad:
                bad[name] = testfile.failure_excerpt(log, name)
        return sorted(bad), bad

    def reconcile(self, tree: str) -> None:
        rounds = self.cfg.gates["max_reconcile_rounds"]
        for i in range(1, rounds + 1):
            names, logs = self.failing(tree)
            if not names:
                self.log("reconcile", tree=tree, round=i, failing=0)
                return
            if names == ["<collection>"]:
                self.log("reconcile", tree=tree, round=i, failing=-1)
                self.fix_tests(tree, i, [f"The file does not import or collect:\n{logs['<collection>']}"])
                continue
            shown = names[:25]
            block = "\n\n".join(f"### {n}\n```python\n{testfile.source_of(self.test_text, n)}\n```\n"
                                f"```\n{logs[n]}\n```" for n in shown)
            resp = self.llm.call(f"adjudicate-{tree}{self.llm.seq}", "adjudicator", prompt(
                "adjudicate", **self.common, which="reference" if tree == "ref" else "second, independent",
                instruction=self.instruction, failures=block), cwd=self.dir / tree, schema=schemas.VERDICTS)
            verdicts = [v for v in resp.data["verdicts"] if testfile.func_of(v["test"]) in names]
            count = {k: sum(v["verdict"] == k for v in verdicts)
                     for k in ("implementation_wrong", "test_wrong", "spec_unclear")}
            self.log("reconcile", tree=tree, round=i, failing=len(names), **count,
                     verdicts=[{k: v[k] for k in ("test", "verdict", "reason")} for v in verdicts])
            self.apply_verdicts(tree, i, verdicts)
        names, _ = self.failing(tree)
        if names and names != ["<collection>"]:
            # A test only one of two careful implementations can satisfy is not trustworthy.
            kept = testfile.remove(self.test_text, set(names))
            self.log("reconcile", tree=tree, round=rounds + 1, dropped=len(names), tests=names)
            self.test_path.write_text(kept)
        elif names:
            raise Reject("test file cannot be collected")

    def apply_verdicts(self, tree: str, i: int, verdicts: list[dict]) -> None:
        clarified = {}
        for v in verdicts:
            if v["verdict"] == "spec_unclear" and v["new_text"].strip():
                for r in self.spec["rules"]:
                    if r["id"] == v["rule_id"].strip() and r["id"] not in clarified:
                        r["text"] = v["new_text"].strip()
                        clarified[r["id"]] = r["text"]
        notes = [f"Requirement {k} was clarified and now reads: {t}" for k, t in clarified.items()]
        tests = [f"`{v['test']}`: {v['reason']} {v['fix']}" for v in verdicts if v["verdict"] != "implementation_wrong"]
        impl = [f"{v['reason']} {v['fix']}" for v in verdicts if v["verdict"] == "implementation_wrong"]
        if tests:
            self.fix_tests(tree, i, tests + notes)
        if impl or notes:
            self.fix_impl(tree, impl + notes)
            other = "blind" if tree == "ref" else "ref"
            if notes and (self.patch(other).strip()):
                self.fix_impl(other, notes)

    def fix_tests(self, tree: str, i: int, fixes: list[str]) -> None:
        before = self.test_text
        self.llm.call(f"fix-tests{self.llm.seq}", "tester", prompt(
            "fix_tests", **self.common, test_file=self.test_file, instruction=self.instruction,
            fixes="\n".join(f"- {f}" for f in fixes)), cwd=self.dir / "tests", tools=WRITE)
        try:
            names = testfile.functions(self.test_text)
        except SyntaxError:
            self.test_path.write_text(before)
            return
        bad = {n for n in names if testfile.rule_of(n) is None}
        self.test_path.write_text(testfile.remove(self.test_text, bad) if bad else self.test_text)

    def fix_impl(self, tree: str, fixes: list[str]) -> None:
        role = "implementer" if tree == "ref" else "blind"
        self.llm.call(f"fix-{tree}{self.llm.seq}", role, prompt(
            "fix_impl", **self.common, instruction=self.instruction, fixes="\n".join(f"- {f}" for f in fixes)),
            cwd=self.dir / tree, tools=WRITE)
        self.confine(tree)
        self.no_regressions(tree)

    # ---- 3. make the tests strong -------------------------------------------------------

    def classify(self) -> tuple[list[str], list[str]]:
        base = self.outcomes(self.ctx.base / self.cfg.repo["src"])
        ref = self.outcomes(self.src("ref"))
        base.pop("<log>"), ref.pop("<log>")
        if any(t.startswith("<collect>") for t in base):
            raise Reject("test file does not import without the feature")
        f2p = sorted(t for t, o in ref.items() if o == "passed" and base.get(t) != "passed")
        guards = sorted(t for t, o in ref.items() if o == "passed" and base.get(t) == "passed")
        return f2p, guards

    def tests_dir(self) -> Path:
        f2p, guards = self.classify()
        return sandbox.make_tests_dir(self.cfg, self.dir / "pkg-tests", {self.test_name: self.test_text},
                                      f2p, self.ctx.baseline["pass_to_pass"] + guards)

    def mutate(self) -> None:
        patch = self.patch()
        res = mutation.run(self.cfg, self.dir / "ref", patch, self.tests_dir(), self.cfg.gates["max_mutants"])
        self.log("mutation", round=0, run=res["run"], killed=res["killed"], score=res["score"])
        decided: dict[str, dict] = {}
        for i in range(1, self.cfg.gates["max_strengthen_rounds"] + 1):
            open_ = [s for s in res["survivors"] if decided.get(s["id"] + s["new"], {}).get("decision")
                     not in ("equivalent", "unspecified")][:24]
            if not open_:
                break
            items = []
            for n, s in enumerate(open_, 1):
                lines = (self.dir / "ref" / s["file"]).read_text().splitlines()
                a = max(0, s["line"] - 6)
                ctx = "\n".join(f"{j + 1:5d} {x}" for j, x in list(enumerate(lines))[a: s["line"] + 5])
                items.append(f"### M{n}\n{s['file']} line {s['line']}: replace `{s['old'][:200]}` "
                             f"with `{s['new'][:200] or '(nothing)'}`\n```python\n{ctx}\n```")
            dec = self.strengthen(f"mutants{i}", "\n\n".join(items))
            for n, s in enumerate(open_, 1):
                if f"M{n}" in dec:
                    decided[s["id"] + s["new"]] = dec[f"M{n}"]
            res = mutation.run(self.cfg, self.dir / "ref", patch, self.tests_dir(), self.cfg.gates["max_mutants"])
            self.log("mutation", round=i, run=res["run"], killed=res["killed"], score=res["score"])
        for s in res["survivors"]:
            s["triage"] = decided.get(s["id"] + s["new"], {"decision": "untriaged", "reason": ""})
        excused = sum(s["triage"]["decision"] in ("equivalent", "unspecified") for s in res["survivors"])
        self.mutants, self.decided = res, decided
        self.stats["mutation"] = {
            "generated": res["generated"], "run": res["run"], "killed": res["killed"], "score": res["score"],
            "killed_by_feature": res["killed_by_feature"], "killed_by_regression": res["killed_by_regression"],
            "survivors_equivalent_or_unspecified": excused,
            "survivors_open": len(res["survivors"]) - excused,
            "survivors": [{k: s[k] for k in ("id", "old", "new", "triage")} for s in res["survivors"]]}
        self.save()
        if res["score"] < self.cfg.gates["min_mutation_score"]:
            raise Reject(f"mutation score {res['score']} is below {self.cfg.gates['min_mutation_score']}")

    def strengthen(self, label: str, survivors: str) -> dict[str, dict]:
        before = self.test_text
        resp = self.llm.call(f"strengthen-{label}", "tester", prompt(
            "strengthen", **self.common, test_file=self.test_file, instruction=self.instruction,
            survivors=survivors), cwd=self.dir / "tests", tools=WRITE, schema=schemas.STRENGTHEN)
        try:
            new = set(testfile.functions(self.test_text)) - set(testfile.functions(before))
        except SyntaxError:
            self.test_path.write_text(before)
            new = set()
        dropped = {}
        for tree in ("ref", "blind"):
            names, _ = self.failing(tree)
            if names == ["<collection>"]:
                self.test_path.write_text(before)
                new = set()
                break
            lost = set(names) & new
            if lost:  # a new test must hold for both independent implementations
                dropped[tree] = sorted(lost)
                self.test_path.write_text(testfile.remove(self.test_text, lost))
                new -= lost
        old_lost = set(testfile.functions(before)) - set(testfile.functions(self.test_text))
        if old_lost:
            self.log("strengthen", label=label, note="an existing test was removed; change discarded")
            self.test_path.write_text(before)
            new = set()
        self.log("strengthen", label=label, added=len(new), dropped=dropped,
                 decisions={k: sum(d["decision"] == k for d in resp.data["decisions"])
                            for k in ("test", "equivalent", "unspecified")})
        return {d["id"]: d for d in resp.data["decisions"]}

    def sabotage(self) -> None:
        resp = self.llm.call("sabotage", "saboteur", prompt(
            "sabotage", **self.common, instruction=self.instruction, patch=self.patch()),
            cwd=self.dir / "ref", schema=schemas.SABOTAGE)
        variants = []
        for n, v in enumerate(resp.data["variants"], 1):
            path = self.dir / "ref" / v["file"]
            if not v["file"].startswith(self.cfg.repo["src"]) or not path.exists():
                continue
            text = path.read_text()
            if text.count(v["search"]) != 1:
                continue
            new = text.replace(v["search"], v["replace"])
            try:
                compile(new, v["file"], "exec")
            except SyntaxError:
                continue
            variants.append({**v, "id": f"S{n}", "text": new})

        def grade_all() -> None:
            td = self.tests_dir()

            def one(v):
                rep = mutation.run_variant(self.cfg, self.src("ref"), td, {v["file"]: v["text"]})
                v["killed"], v["by"] = mutation.killed(rep), rep["by"]
                v["rules_hit"] = sorted({testfile.rule_of(t) or 0 for t in rep.get("feature", {}).get("failed", [])})

            with ThreadPoolExecutor(sandbox.workers()) as ex:
                list(ex.map(one, variants))

        self.variants, self.grade_variants = variants, grade_all
        grade_all()
        self.log("sabotage", variants=len(variants), killed=sum(v["killed"] for v in variants))
        alive = [v for v in variants if not v["killed"]]
        if alive:
            block = "\n\n".join(f"### {v['id']}\nViolates {v['rule']}: {v['description']}\nIn {v['file']} replace\n"
                                f"```python\n{v['search']}\n```\nwith\n```python\n{v['replace']}\n```" for v in alive)
            dec = self.strengthen("sabotage", block)
            grade_all()
            for v in variants:
                v["triage"] = dec.get(v["id"])
            self.log("sabotage", variants=len(variants), killed=sum(v["killed"] for v in variants), after="strengthen")
        self.stats["sabotage"] = {
            "variants": len(variants), "killed": sum(v["killed"] for v in variants),
            "detail": [{k: v.get(k) for k in ("id", "rule", "description", "killed", "by", "rules_hit", "triage")}
                       for v in variants]}
        self.save()

    def close_gaps(self) -> None:
        """One last look at every broken implementation the tests still accept."""
        settled = ("equivalent", "unspecified")
        open_m = [s for s in self.mutants["survivors"] if s["triage"]["decision"] not in settled]
        open_v = [v for v in self.variants
                  if not v["killed"] and (v.get("triage") or {}).get("decision") not in settled]
        if not open_m and not open_v:
            return
        items = []
        for n, s in enumerate(open_m, 1):
            lines = (self.dir / "ref" / s["file"]).read_text().splitlines()
            a = max(0, s["line"] - 12)
            ctx = "\n".join(f"{j + 1:5d} {x}" for j, x in list(enumerate(lines))[a: s["line"] + 8])
            items.append(f"### M{n}\n{s['file']} line {s['line']}: replace `{s['old'][:200]}` with "
                         f"`{s['new'][:200] or '(nothing)'}`\n```python\n{ctx}\n```")
        for v in open_v:
            items.append(f"### {v['id']}\nViolates {v['rule']}: {v['description']}\nIn {v['file']} replace\n"
                         f"```python\n{v['search']}\n```\nwith\n```python\n{v['replace']}\n```")
        head = ("You have looked at these before and said a test could catch them, but every current test still passes "
                "with the change applied. Either the added test does not reach the changed line with a value for which "
                "it matters, or the change cannot be observed (for example the line is unreachable, the value is always "
                "passed explicitly, or the library fills in the same information elsewhere). Trace the path again and "
                "either write a test that really fails, or decide \"equivalent\" or \"unspecified\" and say exactly why.\n\n")
        dec = self.strengthen("closing", head + "\n\n".join(items))
        patch = self.patch()
        res = mutation.run(self.cfg, self.dir / "ref", patch, self.tests_dir(), self.cfg.gates["max_mutants"])
        for n, s in enumerate(open_m, 1):
            if f"M{n}" in dec:
                self.decided[s["id"] + s["new"]] = dec[f"M{n}"]
        for s in res["survivors"]:
            s["triage"] = self.decided.get(s["id"] + s["new"], {"decision": "untriaged", "reason": ""})
        excused = sum(s["triage"]["decision"] in settled for s in res["survivors"])
        self.stats["mutation"].update(
            killed=res["killed"], score=res["score"], killed_by_feature=res["killed_by_feature"],
            killed_by_regression=res["killed_by_regression"], survivors_equivalent_or_unspecified=excused,
            survivors_open=len(res["survivors"]) - excused,
            survivors=[{k: s[k] for k in ("id", "old", "new", "triage")} for s in res["survivors"]])
        if self.variants:
            self.grade_variants()
            for v in open_v:
                v["triage"] = dec.get(v["id"]) or v.get("triage")
            self.stats["sabotage"].update(
                killed=sum(v["killed"] for v in self.variants),
                detail=[{k: v.get(k) for k in ("id", "rule", "description", "killed", "by", "rules_hit", "triage")}
                        for v in self.variants])
        self.log("closing", killed=res["killed"], run=res["run"], open=len(res["survivors"]) - excused,
                 saboteurs_killed=self.stats["sabotage"]["killed"], saboteurs=len(self.variants))

    # ---- 4. final gates and emission ------------------------------------------------------

    def finish(self) -> None:
        g = self.cfg.gates
        self.no_regressions("ref", rounds=0)
        f2p, guards = self.classify()
        cov = testfile.coverage(f2p + guards)
        f2p_cov = testfile.coverage(f2p)
        ids = [int(r["id"][1:]) for r in self.spec["rules"]]
        missing = [f"R{i}" for i in ids if cov.get(i, 0) < g["min_tests_per_rule"]]
        if missing:
            raise Reject(f"requirements without a trustworthy test: {', '.join(missing)}")
        strong = sum(f2p_cov.get(i, 0) > 0 for i in ids)
        if strong < 0.8 * len(ids) or len(f2p) < 10:
            raise Reject(f"only {strong} of {len(ids)} requirements have a fail-to-pass test ({len(f2p)} tests)")

        def stable(args) -> tuple[str, int, dict]:
            which, seed = args
            out = self.outcomes(self.src("ref") if which == "ref" else self.ctx.base / self.cfg.repo["src"], seed)
            out.pop("<log>")
            return which, seed, out

        jobs = [(w, s) for w in ("ref", "base") for s in range(g["repeat_runs"])]
        with ThreadPoolExecutor(sandbox.workers()) as ex:
            runs = list(ex.map(stable, jobs))
        wobble = sorted({t for w, _, o in runs for t in f2p + guards
                         if (o.get(t) == "passed") != (w == "ref" or t in guards)})
        self.log("repeat", runs=len(runs), unstable=len(wobble), tests=wobble)
        if wobble:
            raise Reject(f"unstable tests: {wobble[:5]}")
        for name, tree in self.ctx.upstream.items():
            out = self.outcomes(tree / self.cfg.repo["src"])
            got = sorted(t for t in f2p if out.get(t) == "passed")
            self.log("novelty", upstream=name, commit=self.cfg.upstream["pins"][name], passing=len(got), tests=got)
            if got:
                raise Reject(f"{len(got)} feature tests already pass on upstream {name}")
        blind = self.outcomes(self.src("blind"))
        ok = sum(blind.get(t) == "passed" for t in f2p)
        self.stats["blind_final"] = {"passed": ok, "total": len(f2p)}
        if ok < len(f2p):
            raise Reject(f"an independent implementation satisfies only {ok} of {len(f2p)} feature tests")
        patch = self.patch()
        self.stats.update(
            f2p=len(f2p), guards=len(guards), rules=len(ids), test_functions=len(testfile.functions(self.test_text)),
            patch_added=sum(x.startswith("+") and not x.startswith("+++") for x in patch.splitlines()),
            patch_files=sorted(mutation.added_lines(patch)), tests_per_rule={f"R{i}": cov.get(i, 0) for i in ids})
        self.status = "accepted"
        self.f2p, self.p2p = f2p, sorted(self.ctx.baseline["pass_to_pass"] + guards)
        self.log("accepted", f2p=len(f2p), guards=len(guards), rules=len(ids))

    @property
    def task_id(self) -> str:
        return f"{self.cfg.repo['package']}-{self.spec['slug']}"

    def emit(self, root: Path) -> Path:
        patch = self.patch()
        meta = {"task_id": self.task_id, "version": __version__, "subsystem": self.cell.seam,
                "archetype": self.cell.archetype, "tier": self.cell.tier, "solution_sha256": sha(patch)}
        return package.emit(self.cfg, root / self.task_id, self.spec, patch, {self.test_name: self.test_text},
                            self.f2p, self.p2p, meta)

    def guarded(self, fn, *args) -> None:
        try:
            fn(*args)
        except Reject as exc:
            self.status, self.reason = "rejected", str(exc)
            self.log("rejected", reason=str(exc))
        except (BudgetStop, CassetteMiss):
            self.save()
            raise
        except Exception as exc:  # keep the factory running; the failure is evidence
            self.status, self.reason = "error", f"{type(exc).__name__}: {exc}"
            self.log("error", reason=self.reason, trace=traceback.format_exc()[-1500:])


def overlap(ctx: Context, a: Candidate, b: Candidate) -> tuple[float, float]:
    """Share of each task's feature tests that the other task's solution passes."""
    x = a.outcomes(b.src("ref"))
    y = b.outcomes(a.src("ref"))
    return (sum(x.get(t) == "passed" for t in a.f2p) / len(a.f2p),
            sum(y.get(t) == "passed" for t in b.f2p) / len(b.f2p))


def generate(cfg: Config, mode: str, count: int, out: Path, parallel: int = 3) -> list[Candidate]:
    ctx = Context(cfg, mode)
    cells = survey.plan(cfg, ctx.seams, len(ctx.seams) * len(cfg.plan["archetypes"]))
    write_json(cfg.evidence / "plan.json", survey.to_dict(ctx.seams, cells[:24]))
    accepted: list[Candidate] = []
    taken: list[str] = []
    matrix: list[dict] = []
    it = iter(cells)
    lock = threading.Lock()
    while len(accepted) < count:
        batch: list[Candidate] = []
        while len(batch) < min(parallel, count - len(accepted)):
            cell = next(it, None)
            if cell is None:
                break
            c = Candidate(ctx, cell)
            c.guarded(c.design, list(taken))
            if c.status == "designed":
                taken.append(f"{c.spec['title']}: {c.spec['summary'][:300]}")
                batch.append(c)
        if not batch:
            break
        with ThreadPoolExecutor(parallel) as ex:
            list(ex.map(lambda c: c.guarded(c.build), batch))
        for c in batch:
            if c.status != "accepted":
                continue
            for other in accepted:
                ab, ba = overlap(ctx, c, other)
                matrix.append({"a": c.task_id, "b": other.task_id, "a_tests_on_b": ab, "b_tests_on_a": ba})
                if max(ab, ba) > 0:
                    c.status, c.reason = "rejected", f"overlaps {other.task_id}: {ab:.2f}/{ba:.2f}"
                    c.log("rejected", reason=c.reason)
                    break
            if c.status == "accepted":
                with lock:
                    accepted.append(c)
                path = c.emit(out)
                c.log("emitted", task=c.task_id, tree=tree_hash(path))
    write_json(cfg.evidence / "generation.json", {
        "mode": mode, "requested": count,
        "accepted": [{"cell": c.cell.id, "task": c.task_id, "tree": tree_hash(out / c.task_id)} for c in accepted],
        "overlap": matrix})
    return accepted


def clean(cfg: Config, mode: str) -> None:
    shutil.rmtree(cfg.work / mode, ignore_errors=True)
