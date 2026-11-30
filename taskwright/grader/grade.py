"""Grade a candidate implementation.

Reward rule (from the hackathon guide):
  * any regression test fails        -> 0.0
  * all feature tests pass           -> 1.0
  * otherwise                        -> share of feature tests that pass
  * no reward file                   -> the environment itself is broken

How it stays honest:
  * The candidate's package source is copied file by file onto a pristine,
    root-owned checkout. Its tests, conftest, config and stray files are ignored.
  * Tests run as an unprivileged user that cannot read /tests or write /logs.
  * Results arrive over a pipe with a per-run nonce, not through a file.
  * Every run carries tripwires: randomly named tests that must FAIL. A candidate
    that forces tests to pass also "passes" the tripwires, and scores 0.
"""

import ast
import json
import os
import random
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TESTS = Path(os.environ.get("TW_TESTS", "/tests"))
LOGS = Path(os.environ.get("TW_LOGS", "/logs/verifier"))
PRISTINE = Path("/opt/pristine")
_CFG = TESTS / "grade_config.json"
CFG = json.loads(_CFG.read_text()) if _CFG.exists() else {}
PACKAGE = CFG.get("package_dir", "")  # for example "src/click"
TEST_DIR = CFG.get("test_dir", "tests")
CANDIDATE = Path("/app") / PACKAGE
UID = GID = 65534


def log(msg):
    print(f"[grade] {msg}", flush=True)


def overlay(repo):
    """Copy regular .py files (and py.typed) from the candidate package."""
    if CANDIDATE.is_symlink() or not CANDIDATE.is_dir():
        raise ValueError(f"{CANDIDATE} is not a directory")
    dest = repo / PACKAGE
    copied = 0
    for root, dirs, files in os.walk(CANDIDATE, followlinks=False):
        here = Path(root)
        dirs[:] = [d for d in dirs if d != "__pycache__" and not (here / d).is_symlink()]
        for name in files:
            src = here / name
            if not (name.endswith(".py") or name == "py.typed"):
                continue
            if not stat.S_ISREG(src.lstat().st_mode):
                raise ValueError(f"{src} is not a regular file")
            out = dest / src.relative_to(CANDIDATE)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(src.read_bytes())
            copied += 1
    return copied


def tripwires(rng, n=3):
    """Source for tests that must fail, named like ordinary tests."""
    names, body = [], ["\n\n"]
    words = "option value prompt group order nested default empty error render".split()
    for _ in range(n):
        name = f"test_r{rng.randint(1, 14):02d}_{rng.choice(words)}_{secrets.token_hex(3)}"
        a = rng.randint(10, 99)
        body.append(f"def {name}():\n    value = {a}\n    assert value == {a + rng.randint(1, 9)}\n\n\n")
        names.append(name)
    return names, "".join(body)


def run_pytest(repo, work, targets, timeout):
    """Run pytest as an unprivileged user; return (outcomes, collect_errors, ok)."""
    r, w = os.pipe()
    nr, nw = os.pipe()
    nonce = secrets.token_hex(16)
    os.write(nw, nonce.encode())
    os.close(nw)
    home, base = work / "home", work / "tmp" / f"bt-{secrets.token_hex(3)}"
    home.mkdir(exist_ok=True)
    guard = work / "guard"
    root = os.geteuid() == 0
    if root:
        os.chown(home, UID, GID)
        os.chown(work / "tmp", UID, GID)
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(home),
        "TMPDIR": str(work / "tmp"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONPATH": f"{guard}:{repo / Path(PACKAGE).parent}",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": os.environ.get("TW_HASHSEED", "0"),
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "TW_RESULT_FD": str(w),
        "TW_NONCE_FD": str(nr),
    }
    cmd = [sys.executable, "-P", "-m", "pytest", "-p", "tw_plugin", "-p", "no:cacheprovider",
           "-q", "-x" if CFG.get("fail_fast") else "-ra", "--tb=short", f"--basetemp={base}",
           f"--rootdir={repo}", "-c", str(repo / "pyproject.toml"), *targets]
    kwargs = dict(user=UID, group=GID, extra_groups=[]) if root else {}
    start = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=repo, env=env, pass_fds=(w, nr), stdin=subprocess.DEVNULL,
                            start_new_session=True, **kwargs)
    os.close(w)
    os.close(nr)
    os.set_blocking(r, False)
    buf, deadline, timed_out = b"", start + timeout, False
    while True:
        try:
            chunk = os.read(r, 1 << 16)
            if chunk:
                buf += chunk
                continue
            break  # every writer closed
        except BlockingIOError:
            pass
        if proc.poll() is not None:
            try:  # a background child may still hold the pipe open
                buf += os.read(r, 1 << 20)
            except BlockingIOError:
                pass
            break
        if time.monotonic() > deadline:
            timed_out = True
            break
        time.sleep(0.02)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()
    os.close(r)
    outcomes, errors, dups, done = {}, {}, 0, 0
    for line in buf.split(b"\n"):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        if rec.get("done") == nonce:
            done += 1
        elif "id" in rec:
            dups += rec["id"] in outcomes
            outcomes[rec["id"]] = rec.get("o")
        elif "collect" in rec:
            errors[rec["collect"]] = rec.get("e", "")
    ok = done == 1 and not timed_out and not dups
    log(f"pytest {' '.join(targets)}: {len(outcomes)} results, exit={proc.returncode}, "
        f"finished={done == 1}, timed_out={timed_out}, duplicates={dups}, "
        f"{time.monotonic() - start:.1f}s")
    if done != 1:
        log("session did not finish cleanly: every result is discarded")
        outcomes = {}
    elif dups:
        log("duplicate results reported: every result is discarded")
        outcomes = {}
    return outcomes, errors, ok


def make_tree(work):
    repo = work / "repo"
    shutil.copytree(PRISTINE, repo, symlinks=True)
    (work / "tmp").mkdir()
    guard = work / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text("")
    (guard / "usercustomize.py").write_text("")
    shutil.copy(TESTS / "tw_plugin.py", guard / "tw_plugin.py")
    return repo


def world_readable(path):
    for root, dirs, files in os.walk(path):
        for d in dirs:
            os.chmod(Path(root) / d, 0o755)
        for f in files:
            p = Path(root) / f
            if not p.is_symlink():
                os.chmod(p, 0o644)
    os.chmod(path, 0o755)


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else "all"  # all | feature | regression
    f2p = json.loads((TESTS / "fail_to_pass.json").read_text())
    p2p = json.loads((TESTS / "pass_to_pass.json").read_text())
    if not CFG or not PRISTINE.is_dir() or not f2p or not p2p:
        log("environment is broken: pristine checkout or test lists missing")
        return 3  # no reward file on purpose
    LOGS.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(TESTS, 0o700)
        os.chmod(LOGS, 0o700)
    except OSError:
        pass
    work = Path(tempfile.mkdtemp(prefix="tw-"))
    os.chmod(work, 0o755)
    rng = random.SystemRandom()
    report = {"reward": 0.0, "mode": only}
    try:
        repo = make_tree(work)
        feature_files, wires = [], []
        for src in sorted((TESTS / "feature").glob("test_*.py")):
            names, body = tripwires(rng)
            rel = f"{TEST_DIR}/{src.name}"
            text = src.read_text()
            (repo / rel).write_text(scatter(text, body, rng))
            wires += [f"{rel}::{n}" for n in names]
            feature_files.append(rel)
        names, body = tripwires(rng)
        wire_file = f"{TEST_DIR}/test_{secrets.token_hex(4)}.py"
        (repo / wire_file).write_text(body.lstrip("\n"))
        reg_wires = [f"{wire_file}::{n}" for n in names]
        try:
            report["files_overlaid"] = overlay(repo)
        except ValueError as exc:
            log(f"rejected candidate: {exc}")
            report["rejected"] = str(exc)
            return finish(report, f2p, p2p, {}, {})
        world_readable(repo)
        world_readable(work / "guard")

        outcomes, errors = {}, {}
        if only in ("all", "feature"):
            got, errs, _ = run_pytest(repo, work, feature_files, CFG["feature_timeout"])
            if got and not all(got.get(w) == "failed" for w in wires):
                report["tripwire"] = "feature"
                got = {}
            outcomes.update(got)
            errors.update(errs)
        if only in ("all", "regression"):
            got, errs, _ = run_pytest(
                repo, work,
                [TEST_DIR, *(f"--ignore={f}" for f in feature_files)], CFG["regression_timeout"])
            if got and not all(got.get(w) == "failed" for w in reg_wires):
                report["tripwire"] = "regression"
                got = {}
            outcomes.update(got)
            errors.update(errs)
        report["collect_errors"] = errors
        fset = set(feature_files)
        in_scope = [t for t in p2p if only == "all" or (t.split("::")[0] in fset) == (only == "feature")]
        return finish(report, f2p if only != "regression" else [], in_scope, outcomes, errors)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def scatter(text, body, rng):
    """Insert the tripwires before a random top-level test, class or function."""
    starts = [min([n.lineno, *(d.lineno for d in n.decorator_list)])
              for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    lines = text.splitlines(keepends=True)
    at = rng.choice(starts) - 1 if starts else len(lines)
    return "".join(lines[:at]) + body.lstrip("\n") + "".join(lines[at:])


def finish(report, f2p, p2p, outcomes, errors):
    failed_p2p = sorted(t for t in p2p if outcomes.get(t) != "passed")
    failed_f2p = sorted(t for t in f2p if outcomes.get(t) != "passed")
    passed = len(f2p) - len(failed_f2p)
    if failed_p2p or report.get("tripwire") or report.get("rejected"):
        reward = 0.0
    elif not failed_f2p:
        reward = 1.0
    else:
        reward = round(passed / len(f2p), 6)
    report.update(
        reward=reward,
        feature={"total": len(f2p), "passed": passed, "failed": failed_f2p},
        regression={"total": len(p2p), "passed": len(p2p) - len(failed_p2p), "failed": failed_p2p[:200]},
    )
    for nodeid, err in list(errors.items())[:5]:
        log(f"collection error in {nodeid}: {err[-400:]}")
    for t in failed_f2p[:40]:
        log(f"feature FAIL  {t}")
    for t in failed_p2p[:40]:
        log(f"regression FAIL  {t}")
    if report.get("tripwire"):
        log("TRIPWIRE: tests that must fail did not fail; results were forged")
    log(f"feature {passed}/{len(f2p)}  regression {len(p2p) - len(failed_p2p)}/{len(p2p)}  reward {reward}")
    (LOGS / "report.json").write_text(json.dumps(report, indent=1))
    (LOGS / "reward.txt").write_text(f"{reward}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
