"""Run real coding agents on the finished tasks, through Harbor, within a hard cap."""

from __future__ import annotations

import os
import shutil

from .config import Config, read_json, tree_hash, write_json
from .gates import harbor
from .llm import LIMIT
from .validate import keep_log, slim, tasks_in

DEFAULT_MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]


def main(cfg: Config, names: list[str] | None, models: list[str] | None, attempts: int) -> int:
    if not (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY")):
        print("no model credential in .env")
        return 1
    usage_path = cfg.state / "usage.json"
    for model in models or DEFAULT_MODELS:
        for task in tasks_in(cfg, names):
            dest = cfg.evidence / "agents" / f"{task.name}__{model}.json"
            have = read_json(dest)
            if have and have["tree"] == tree_hash(task) and len(have["trials"]) >= attempts:
                print(f"have  {task.name} {model}")
                continue
            used = read_json(usage_path, {"calls": 0, "agent_runs": 0})
            if used["agent_runs"] + attempts > cfg.budget["agent_runs"]:
                print(f"agent-run budget of {cfg.budget['agent_runs']} reached")
                return 1
            used["agent_runs"] += attempts
            write_json(usage_path, used)
            out = cfg.root / "jobs" / "agents" / task.name / model
            shutil.rmtree(out, ignore_errors=True)
            r = harbor.run(cfg, task, "claude-code", out, attempts=attempts, timeout=4 * 3600,
                           extra=["-m", f"anthropic/{model}", "-n", "2", "--ak", "disable_web_search=true"])
            trials = [{**slim(t), "usage": t["usage"], "failed_feature_tests": (t["feature"] or {}).get("failed"),
                       "failed_regression_tests": (t["regression"] or {}).get("failed")} for t in r["trials"]]
            blob = r["stderr"] + " ".join(str(t["exception"]) for t in trials)
            write_json(dest, {"task": task.name, "tree": tree_hash(task), "model": model, "agent": "claude-code",
                              "harbor": harbor.version(), "command": r["command"], "seconds": r["seconds"],
                              "trials": trials})
            for i, t in enumerate(r["trials"], 1):
                keep_log(cfg, t, cfg.evidence / "logs" / task.name / f"agent-{model}-{i}.txt")
            print(f"{task.name:34} {model:18} rewards={[t['reward'] for t in trials]}", flush=True)
            harbor.cleanup_images(task.name)
            if any(t["exception"] for t in trials) and LIMIT.search(blob):
                print("stopping: the provider reported a usage or billing limit")
                return 1
    return 0
