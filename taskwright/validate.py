"""Validate finished packages exactly as a judge would, through the Harbor CLI."""

from __future__ import annotations

import json
import re
import shutil
import tomllib
from pathlib import Path

from .config import Config, read_json, tree_hash, write_json
from .gates import attacks, harbor

FILES = ["instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh", "solution/solution.patch",
         "tests/test.sh", "tests/grade.py", "tests/fail_to_pass.json", "tests/pass_to_pass.json",
         "tests/regression_tests.txt"]


def structure(cfg: Config, task: Path) -> list[str]:
    """Static checks against the guide's package specification."""
    bad = [f"missing {f}" for f in FILES if not (task / f).exists()]
    if bad:
        return bad
    top = sorted(p.name for p in task.iterdir())
    if top != ["environment", "instruction.md", "solution", "task.toml", "tests"]:
        bad.append(f"unexpected top-level entries: {top}")
    meta = tomllib.loads((task / "task.toml").read_text())["metadata"]
    if meta["base_commit"] != cfg.commit or not re.fullmatch(r"[0-9a-f]{40}", meta["base_commit"]):
        bad.append("base_commit is not the full recorded hash")
    if meta["repository_license"] != cfg.repo["license"]:
        bad.append("licence missing from task.toml")
    f2p = json.loads((task / "tests/fail_to_pass.json").read_text())
    p2p = json.loads((task / "tests/pass_to_pass.json").read_text())
    if not f2p or not p2p or set(f2p) & set(p2p):
        bad.append("fail_to_pass and pass_to_pass must be non-empty and disjoint")
    if cfg.commit not in (task / "environment/Dockerfile").read_text():
        bad.append("Dockerfile does not build the recorded commit")
    text = (task / "instruction.md").read_text()
    for t in f2p:
        if t.split("::")[-1].split("[")[0] in text:
            bad.append("instruction.md names a hidden test")
            break
    return bad


def slim(trial: dict) -> dict:
    f, r = trial.get("feature") or {}, trial.get("regression") or {}
    return {"trial": trial["trial"], "agent": trial["agent"], "reward": trial["reward"],
            "verifier_mode": trial["verifier_mode"], "exception": trial["exception"],
            "feature_passed": f.get("passed"), "feature_total": f.get("total"),
            "regression_passed": r.get("passed"), "regression_total": r.get("total"),
            "tripwire": trial.get("tripwire"), "rejected": trial.get("rejected")}


def keep_log(cfg: Config, trial: dict, dest: Path) -> None:
    src = Path(trial["dir"]) / "verifier" / "test-stdout.txt"
    if src.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(src.read_text(errors="replace").replace(str(cfg.root), "<repo>"))


def check(cfg: Config, task: Path, *, repeats: int = 1, attack: bool = False, fresh: bool = False,
          logs: Path | None = None) -> dict:
    name = task.name
    out = cfg.root / "jobs" / name
    shutil.rmtree(out, ignore_errors=True)
    res: dict = {"task": name, "tree": tree_hash(task), "harbor": harbor.version(),
                 "structure": structure(cfg, task), "lint": harbor.lint(task)}
    for agent, expect in (("nop", 0.0), ("oracle", 1.0)):
        r = harbor.run(cfg, task, agent, out / agent, attempts=repeats, extra=["--force-build"] if fresh else [])
        ts = [slim(t) for t in r["trials"]]
        ok = len(ts) == repeats and all(t["reward"] == expect and not t["exception"] for t in ts)
        # A reward of 0.0 alone proves nothing: regressions must pass and features must fail.
        want = 0 if agent == "nop" else None
        for t in ts:
            ok &= t["regression_passed"] == t["regression_total"] and bool(t["regression_total"])
            ok &= t["feature_passed"] == (want if want is not None else t["feature_total"])
        res[agent] = {"ok": ok, "expected": expect, "command": r["command"], "seconds": r["seconds"],
                      "trials": ts, "stderr": r["stderr"]}
        if logs:
            for i, t in enumerate(r["trials"], 1):
                keep_log(cfg, t, logs / name / f"{agent}-{i}.txt")
    if attack:
        spec = spec_of(task)
        rows = []
        for label, script in attacks.scripts(cfg, spec).items():
            r = harbor.attack(cfg, task, label, script, out / "attack")
            t = slim(r["trials"][0]) if r["trials"] else {"reward": None, "exception": r["stderr"][-200:]}
            rows.append({"attack": label, "ok": t["reward"] is not None and t["reward"] < 1.0, **t})
            if logs and r["trials"]:
                keep_log(cfg, r["trials"][0], logs / name / f"attack-{label}.txt")
        res["attacks"] = rows
    res["ok"] = (not res["structure"] and not res["lint"] and res["nop"]["ok"] and res["oracle"]["ok"]
                 and all(a["ok"] for a in res.get("attacks", [])))
    harbor.cleanup_images(name)
    return res


def spec_of(task: Path) -> dict:
    """The public interface, read back from the shipped instruction."""
    text = (task / "instruction.md").read_text().split("## Public interface")[1].split("## Requirements")[0]
    names = re.findall(r"^- `([^`]+)`", text, re.M)
    return {"public_api": [{"name": re.split(r"[(:= ]", n.replace("class ", "").replace("def ", ""))[0]}
                           for n in names]}


def validate(cfg: Config, tasks: list[Path], dest: Path, **kw) -> bool:
    ok = True
    for task in tasks:
        res = check(cfg, task, **kw)
        write_json(dest / f"{task.name}.json", res)
        ok &= res["ok"]
        n, o = res["nop"]["trials"], res["oracle"]["trials"]
        print(f"{'PASS' if res['ok'] else 'FAIL'}  {task.name}  nop={[t['reward'] for t in n]} "
              f"oracle={[t['reward'] for t in o]} lint={len(res['lint'])} structure={len(res['structure'])}"
              + (f" attacks_blocked={sum(a['ok'] for a in res['attacks'])}/{len(res['attacks'])}"
                 if "attacks" in res else ""), flush=True)
    return ok


def tasks_in(cfg: Config, names: list[str] | None = None, root: Path | None = None) -> list[Path]:
    root = root or cfg.tasks
    found = sorted(p for p in root.iterdir() if (p / "task.toml").exists()) if root.exists() else []
    return [p for p in found if not names or p.name in names]


def compare(cfg: Config, a: Path, b: Path) -> dict:
    ta = {p.name: tree_hash(p) for p in tasks_in(cfg, root=a)}
    tb = {p.name: tree_hash(p) for p in tasks_in(cfg, root=b)}
    same = [n for n in tb if tb[n] == ta.get(n)]
    return {"identical": bool(tb) and len(same) == len(tb), "same": len(same), "regenerated": tb, "committed": ta}


def load_results(path: Path) -> list[dict]:
    return [read_json(p) for p in sorted(path.glob("*.json"))] if path.exists() else []
