"""Command line interface."""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from .config import Config, load_env, write_json


def doctor(cfg: Config) -> int:
    from .gates import harbor
    ok = True

    def line(name, good, detail):
        nonlocal ok
        ok &= bool(good)
        print(f"{'ok  ' if good else 'FAIL'}  {name:10} {detail}")

    line("python", sys.version_info >= (3, 12), platform.python_version())
    line("git", shutil.which("git"), shutil.which("git") or "not found")
    r = subprocess.run(["docker", "version", "--format", "{{.Server.Version}} {{.Server.Arch}}"],
                       capture_output=True, text=True)
    line("docker", r.returncode == 0, r.stdout.strip() or r.stderr.strip()[:100])
    try:
        v = harbor.version()
        line("harbor", v.startswith("0.25."), v)
    except Exception as exc:
        line("harbor", False, str(exc))
    print(f"      target     {cfg.repo['name']} {cfg.repo['tag']} {cfg.commit}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="taskwright", description=__doc__)
    p.add_argument("--config", help="target description (default: config/click.toml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="check Python, git, Docker and Harbor")
    sub.add_parser("baseline", help="prove the starting commit is green, repeatedly and offline")
    sp = sub.add_parser("plan", help="show the variation plan")
    sp.add_argument("-n", type=int, default=12)
    sp = sub.add_parser("generate", help="generate new tasks with live models (needs a key)")
    sp.add_argument("--count", type=int)
    sp.add_argument("--out", type=Path)
    sp.add_argument("--parallel", type=int, default=3)
    sp = sub.add_parser("replay", help="re-run the whole pipeline from recorded model answers (no key)")
    sp.add_argument("--count", type=int)
    sp.add_argument("--out", type=Path)
    sp.add_argument("--parallel", type=int, default=3)
    sp = sub.add_parser("validate", help="nop, oracle, lint and structure checks through Harbor")
    sp.add_argument("tasks", nargs="*")
    sp.add_argument("--root", type=Path, help="directory of packages (default: tasks/)")
    sp.add_argument("--repeats", type=int, default=1)
    sp.add_argument("--attacks", action="store_true", help="also run the shortcut agents")
    sp.add_argument("--fresh", action="store_true", help="force Harbor to rebuild every image")
    sp.add_argument("--save", action="store_true", help="write results under evidence/")
    sp = sub.add_parser("distinct", help="run every task's tests against every other task's solution")
    sp = sub.add_parser("agents", help="run real coding agents on the tasks through Harbor (needs a key)")
    sp.add_argument("tasks", nargs="*")
    sp.add_argument("--model", action="append")
    sp.add_argument("--attempts", type=int, default=3)
    sub.add_parser("report", help="rebuild the evidence report and dashboard")
    args = p.parse_args(argv)
    cfg = Config.load(args.config)
    load_env(cfg.root)

    if args.cmd == "doctor":
        return doctor(cfg)
    if args.cmd == "baseline":
        from . import factory, repo, sandbox
        sandbox.build_image(cfg)
        base = repo.checkout(cfg, cfg.work / "base")
        b = factory.baseline(cfg, base)
        print(f"{b['passing']} passing, {len(b['failing'])} failing, {len(b['flaky'])} flaky over {b['runs']} runs")
        return 0
    if args.cmd == "plan":
        from . import repo, survey
        base = repo.checkout(cfg, cfg.work / "base")
        seams = survey.survey(cfg, base)
        for c in survey.plan(cfg, seams, args.n):
            print(f"{c.id:40} seam={c.seam:16} archetype={c.archetype:14} partner={c.partner}")
        return 0
    if args.cmd in ("generate", "replay"):
        from . import factory, validate
        mode = "live" if args.cmd == "generate" else "replay"
        out = args.out or (cfg.tasks if mode == "live" else cfg.work / "replay-tasks")
        count = args.count or cfg.plan["tasks"]
        if mode == "replay":
            shutil.rmtree(out, ignore_errors=True)
            cfg.evidence_dir = cfg.work / "replay-evidence"  # never overwrite committed evidence
        factory.clean(cfg, mode)
        done = factory.generate(cfg, mode, count, out, args.parallel)
        for c in done:
            print(f"accepted  {c.task_id}  f2p={len(c.f2p)} p2p={len(c.p2p)}  {c.spec['title']}")
        if mode == "replay":
            cmp = validate.compare(cfg, cfg.tasks, out)
            drift = sum(len(c.llm.drift) for c in done)
            print(f"byte-identical to the committed packages: {cmp['same']} of {len(cmp['regenerated'])}"
                  f"  (committed: {len(cmp['committed'])}, prompts that differed from the recording: {drift})")
            return 0 if cmp["identical"] and len(done) == count else 1
        return 0 if len(done) == count else 1
    if args.cmd == "validate":
        from . import validate
        dest = cfg.evidence / "harbor" if args.save else cfg.root / "jobs" / "results"
        logs = cfg.evidence / "logs" if args.save else None
        ts = validate.tasks_in(cfg, args.tasks, args.root)
        if not ts:
            print("no task packages found")
            return 1
        return 0 if validate.validate(cfg, ts, dest, repeats=args.repeats, attack=args.attacks,
                                      fresh=args.fresh, logs=logs) else 1
    if args.cmd == "distinct":
        from . import distinct
        res = distinct.matrix(cfg)
        write_json(cfg.evidence / "distinct.json", res)
        print(distinct.show(res))
        return 0 if res["ok"] else 1
    if args.cmd == "agents":
        from . import agents
        return agents.main(cfg, args.tasks, args.model, args.attempts)
    if args.cmd == "report":
        from . import report
        report.build(cfg)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
