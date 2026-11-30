"""Model access with record and replay.

Every model call goes through `LLM.call`. Live calls run the Claude Code CLI headless
with file tools only (no shell, no web), confined to one working directory, and are
recorded to a cassette. Replay serves the recorded answers in order, so the whole
pipeline can be re-run without a key; everything that is not a model call (Docker,
tests, mutation, gates) still really executes.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config, read_json, sha, write_json
from . import repo

READ = ("Read", "Grep", "Glob")
WRITE = (*READ, "Edit", "Write")
LIMIT = re.compile(r"usage limit|limit reached|extra usage|out of (?:usage|credit)|credit balance|"
                   r"billing|rate.?limit|quota|authenticat|API Error: 40[13]", re.I)
_lock = threading.Lock()


class BudgetStop(RuntimeError):
    """Raised at the configured cap, or at the first usage-limit, billing or sign-in error."""


class CassetteMiss(RuntimeError):
    pass


@dataclass
class Response:
    text: str
    data: Any
    diff: str
    cached: bool


def normalise(text: str) -> str:
    """Strip run-specific noise so prompts (and replay keys) are reproducible."""
    text = re.sub(r"\bin \d+(\.\d+)?s\b", "in <t>s", text)
    text = re.sub(r"0x[0-9a-f]{6,}", "0x<addr>", text)
    text = re.sub(r"/tmp/[\w./-]+", "/tmp/<path>", text)
    return text


class LLM:
    def __init__(self, cfg: Config, candidate: str, mode: str):
        assert mode in ("live", "replay")
        self.cfg, self.candidate, self.mode = cfg, candidate, mode
        self.dir = cfg.cassettes / candidate
        self.seq = 0
        self.drift: list[str] = []

    def call(self, stage: str, role: str, prompt: str, *, cwd: Path, tools: tuple[str, ...] = READ,
             schema: dict | None = None) -> Response:
        self.seq += 1
        model = self.cfg.models[role]
        path = self.dir / f"{self.seq:02d}-{stage}.json"
        key = sha(json.dumps([stage, role, model, prompt, sorted(tools), schema], sort_keys=True))
        rec = read_json(path)
        if rec is None:
            if self.mode == "replay":
                raise CassetteMiss(f"{path.name}: no recording for {self.candidate}")
            rec = self._live(stage, role, model, prompt, cwd, tools, schema)
            rec["key"] = key
            write_json(path, rec, sort=False)  # key order is part of later prompts
        else:
            if rec["key"] != key:
                self.drift.append(path.name)
                if self.mode == "live":
                    raise CassetteMiss(f"{path}: recorded for a different prompt; delete it to re-record")
            if rec["diff"]:
                repo.apply_patch(cwd, rec["diff"])
        return Response(rec["text"], rec["data"], rec["diff"], True)

    def _live(self, stage, role, model, prompt, cwd, tools, schema) -> dict:
        token = {k: os.environ[k] for k in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY") if os.environ.get(k)}
        if not token:
            raise BudgetStop("no model credential: put CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY in .env")
        if len(token) == 2:
            token.pop("ANTHROPIC_API_KEY")
        self._spend()
        snapshot = _tree(cwd)
        home = self.cfg.state / "claude"
        home.mkdir(parents=True, exist_ok=True)
        cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--restricted", "--safe-mode",
               "--strict-mcp-config", "--no-session-persistence", "--permission-mode", "acceptEdits",
               "--permission-prompts", "none", "--tools", ",".join(tools)]
        if self.cfg.data.get("effort", {}).get(role):
            cmd += ["--effort", self.cfg.effort[role]]
        if schema:
            cmd += ["--json-schema", json.dumps(schema)]
        env = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "CLAUDE_CONFIG_DIR": str(home),
               "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "LANG": "en_US.UTF-8",
               **token}
        start = time.time()
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=cwd, env=env, timeout=1200)
        except subprocess.TimeoutExpired:  # a dropped connection, for example after the machine slept
            repo.reset(cwd) if tools == READ else repo.git("checkout", "-q", snapshot, "--", ".", cwd=cwd)
            self._spend()
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=cwd, env=env, timeout=1200)
        try:
            out = json.loads(r.stdout)
        except ValueError:
            out = {"is_error": True, "result": (r.stdout + r.stderr)[-1500:]}
        if isinstance(out, list):
            out = next((x for x in reversed(out) if x.get("type") == "result"), {"is_error": True})
        text = out.get("result") or ""
        if out.get("is_error") or r.returncode:
            msg = str(text)[:400] or r.stderr[-400:]
            kind = BudgetStop if LIMIT.search(msg) else RuntimeError
            raise kind(f"{stage} ({model}): {msg}")
        data = out.get("structured_output")
        if schema and data is None:
            data = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
        diff = _tree_diff(cwd, snapshot)
        used = out.get("modelUsage") or {}
        return {"stage": stage, "role": role, "model": model, "prompt": prompt, "tools": list(tools),
                "text": text, "data": data, "diff": diff, "seconds": round(time.time() - start, 1),
                "turns": out.get("num_turns"), "models_used": sorted(used),
                "api_equivalent_usd": out.get("total_cost_usd"),
                "usage": {k: v for k, v in (out.get("usage") or {}).items() if isinstance(v, int)}}

    def _spend(self) -> None:
        with _lock:
            path = self.cfg.state / "usage.json"
            used = read_json(path, {"calls": 0, "agent_runs": 0})
            if used["calls"] >= self.cfg.budget["calls"]:
                raise BudgetStop(f"call budget of {self.cfg.budget['calls']} reached")
            used["calls"] += 1
            write_json(path, used)


def _tree(cwd: Path) -> str:
    """Snapshot the working tree so the exact change made by a call can be recorded."""
    if not (cwd / ".git").exists():
        return ""
    repo.git("add", "-A", cwd=cwd)
    return repo.git("write-tree", cwd=cwd).strip()


def _tree_diff(cwd: Path, before: str) -> str:
    if not before:
        return ""
    after = _tree(cwd)
    out = repo.git("diff", "--no-color", "--no-ext-diff", before, after, cwd=cwd)
    repo.git("reset", "-q", cwd=cwd)
    return out
