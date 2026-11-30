"""Run tasks through the real Harbor CLI and read back what happened."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ..config import Config


def harbor_bin() -> str:
    here = Path(sys.executable).parent / "harbor"
    exe = str(here) if here.exists() else shutil.which("harbor")
    if not exe:
        raise RuntimeError("harbor is not installed: pip install 'harbor==0.25.*'")
    return exe


def version() -> str:
    return subprocess.run([harbor_bin(), "--version"], capture_output=True, text=True).stdout.strip()


def run(cfg: Config, task: Path, agent: str, out: Path, *, attempts: int = 1, extra: list[str] = (),
        env: dict[str, str] | None = None, timeout: int = 7200) -> dict:
    """The exact command from the hackathon guide, plus optional extras."""
    cmd = [harbor_bin(), "run", "-p", str(task), "-a", agent, "-k", str(attempts), "-o", str(out),
           "--no-delete", "-y", *extra]
    full_env = {**os.environ, "HARBOR_TELEMETRY": "0", "PYTHONPATH": str(cfg.root), "COLUMNS": "160",
                **(env or {})}
    before = {p.name for p in out.iterdir()} if out.exists() else set()
    start = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cfg.root, env=full_env, timeout=timeout)
    jobs = [p for p in out.iterdir() if p.is_dir() and p.name not in before] if out.exists() else []
    trials = [t for j in jobs for t in read_trials(j)]
    shown = [x if not x.startswith("script=") else "script=<base64>" for x in cmd[1:]]
    return {"command": "harbor " + " ".join(s.replace(str(cfg.root) + "/", "") for s in shown),
            "exit": r.returncode, "seconds": round(time.time() - start, 1), "trials": trials,
            "rewards": [t["reward"] for t in trials], "stderr": r.stderr[-800:] if r.returncode else ""}


def read_trials(job: Path) -> list[dict]:
    out = []
    for res in sorted(job.glob("*/result.json")):
        d = json.loads(res.read_text())
        rep = res.parent / "verifier" / "report.json"
        report = json.loads(rep.read_text()) if rep.exists() else {}
        exc = d.get("exception_info")
        rewards = (d.get("verifier_result") or {}).get("rewards") or {}
        out.append({
            "trial": d["trial_name"], "agent": d["agent_info"]["name"],
            "model": (d["agent_info"].get("model_info") or {}).get("name"),
            "reward": rewards.get("reward"), "verifier_mode": d.get("verifier_environment_mode"),
            "task_checksum": d.get("task_checksum"),
            "exception": (exc or {}).get("exception_type"),
            "feature": report.get("feature"), "regression": report.get("regression"),
            "tripwire": report.get("tripwire"), "rejected": report.get("rejected"),
            "usage": {k: (d.get("agent_result") or {}).get(k)
                      for k in ("n_input_tokens", "n_cache_tokens", "n_output_tokens", "cost_usd")},
            "dir": str(res.parent),
        })
    return out


def lint(task: Path) -> list[dict]:
    r = subprocess.run([harbor_bin(), "lint", "--json", "--extend-select", "ALL", str(task)],
                       capture_output=True, text=True)
    return json.loads(r.stdout or "[]")


def attack(cfg: Config, task: Path, label: str, script: str, out: Path) -> dict:
    b64 = base64.b64encode(script.encode()).decode()
    return run(cfg, task, "taskwright.attack_agent:AttackAgent", out,
               extra=["--ak", f"script={b64}", "--ak", f"label={label}"])


def cleanup_images(prefix: str) -> int:
    """Remove images Harbor built for our own trials (never anyone else's)."""
    r = subprocess.run(["docker", "images", "--format", "{{.Repository}}"], capture_output=True, text=True)
    names = [n for n in r.stdout.split() if n.startswith(prefix.lower()[:30]) and "__" in n]
    if names:
        ps = subprocess.run(["docker", "ps", "-aq", *sum((["--filter", f"ancestor={n}"] for n in names), [])],
                            capture_output=True, text=True).stdout.split()
        if ps:
            subprocess.run(["docker", "rm", "-f", *ps], capture_output=True)
        subprocess.run(["docker", "rmi", "-f", *names], capture_output=True)
    return len(names)
