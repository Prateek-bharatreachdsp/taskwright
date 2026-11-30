"""Docker sandbox. Everything that executes candidate code runs here, offline."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .config import Config, sha
from .package import GRADER_FILES, dockerfile, grade_config

GRADER = Path(__file__).parent / "grader"


def image_tag(cfg: Config) -> str:
    return f"taskwright/{cfg.repo['package']}:{cfg.commit[:8]}-{sha(dockerfile(cfg))[:8]}"


def build_image(cfg: Config, no_cache: bool = False) -> str:
    tag = image_tag(cfg)
    have = subprocess.run(["docker", "image", "inspect", tag], capture_output=True).returncode == 0
    if have and not no_cache:
        return tag
    with tempfile.TemporaryDirectory() as d:
        Path(d, "Dockerfile").write_text(dockerfile(cfg))
        cmd = ["docker", "build", "-q", "-t", tag, d] + (["--no-cache"] if no_cache else [])
        r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"image build failed:\n{r.stderr[-3000:]}")
    return tag


def make_tests_dir(cfg: Config, dest: Path, test_files: dict[str, str],
                   f2p: list[str], p2p: list[str]) -> Path:
    """Lay out a /tests directory exactly as a shipped package does."""
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "feature").mkdir(parents=True)
    for name in GRADER_FILES:
        shutil.copy(GRADER / name, dest / name)
    for name, text in test_files.items():
        (dest / "feature" / name).write_text(text)
    (dest / "grade_config.json").write_text(json.dumps(grade_config(cfg), indent=1))
    (dest / "fail_to_pass.json").write_text(json.dumps(f2p))
    (dest / "pass_to_pass.json").write_text(json.dumps(p2p))
    return dest


def grade(cfg: Config, src_dir: Path, tests_dir: Path, mode: str = "all", seed: int = 0,
          timeout: int = 900) -> dict:
    """Run the shipped grader against a source directory in a fresh offline container."""
    out = Path(tempfile.mkdtemp(prefix="tw-out-"))
    cmd = ["docker", "run", "--rm", "--network", "none", "--memory", "1g", "--cpus", "2",
           "-e", f"TW_HASHSEED={seed}",
           "-v", f"{src_dir.resolve()}:/app/{cfg.repo['src']}:ro",
           "-v", f"{tests_dir.resolve()}:/mnt/tests:ro", "-v", f"{out}:/logs/verifier",
           image_tag(cfg), "bash", "-c", f"cp -r /mnt/tests /tests && bash /tests/test.sh {mode}"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        rep = out / "report.json"
        report = json.loads(rep.read_text()) if rep.exists() else {"reward": None}
        report["log"] = (r.stdout + r.stderr)[-12000:]
        report["exit"] = r.returncode
        return report
    except subprocess.TimeoutExpired:
        return {"reward": 0.0, "timeout": True, "log": "container timeout", "feature": {"failed": []},
                "regression": {"failed": ["<timeout>"]}}
    finally:
        shutil.rmtree(out, ignore_errors=True)


def run_outcomes(cfg: Config, src_dir: Path, test_files: dict[str, str] | None, seed: int = 0,
                 targets: list[str] | None = None, timeout: int = 900) -> dict[str, str]:
    """Raw per-test outcomes (no scoring), used for baselines and classification."""
    out = Path(tempfile.mkdtemp(prefix="tw-raw-"))
    extra = Path(tempfile.mkdtemp(prefix="tw-extra-"))
    for name, text in (test_files or {}).items():
        (extra / name).write_text(text)
    shutil.copy(GRADER / "tw_plugin.py", extra / "tw_plugin.py")
    pk, td = cfg.repo["src"], cfg.repo["tests"]
    names = " ".join(f"{td}/{n}" for n in (test_files or {}))
    what = " ".join(targets) if targets else (names or td)
    script = f"""
set -e
cp -r /opt/pristine /tmp/repo && cd /tmp/repo
find /mnt/src -name '*.pyc' -prune -o -type f -name '*.py' -print | while read -r f; do
  d={pk}/${{f#/mnt/src/}}; mkdir -p "$(dirname "$d")"; cp "$f" "$d"; done
for f in /mnt/extra/test_*.py; do [ -e "$f" ] && cp "$f" {td}/; done
mkdir -p /tmp/g /tmp/h && cp /mnt/extra/tw_plugin.py /tmp/g/ && chown -R 65534:65534 /tmp/h && chmod -R a+rX /tmp/repo /tmp/g
cat > /tmp/run.py <<'PY'
import json, os, subprocess, sys
r, w = os.pipe(); nr, nw = os.pipe(); os.write(nw, b"x"); os.close(nw)
env = dict(PATH=os.environ["PATH"], HOME="/tmp/h", TMPDIR="/tmp/h", LANG="C.UTF-8", LC_ALL="C.UTF-8",
           PYTHONPATH="/tmp/g:/tmp/repo/" + os.path.dirname("{pk}"), PYTHONDONTWRITEBYTECODE="1",
           PYTHONHASHSEED="{seed}", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", TW_RESULT_FD=str(w), TW_NONCE_FD=str(nr))
log = open("/out/pytest.log", "w")
p = subprocess.Popen([sys.executable, "-P", "-m", "pytest", "-p", "tw_plugin", "-p", "no:cacheprovider", "-q",
     "--tb=short", "--basetemp=/tmp/h/bt", *sys.argv[1:]], cwd="/tmp/repo", env=env, pass_fds=(w, nr),
     stdout=log, stderr=log, stdin=subprocess.DEVNULL, user=65534, group=65534, extra_groups=[])
os.close(w); os.close(nr)
data = b"".join(iter(lambda: os.read(r, 65536), b"")); p.wait()
open("/out/raw.jsonl", "wb").write(data)
PY
python3 -I -S /tmp/run.py {what}
"""
    cmd = ["docker", "run", "--rm", "-i", "--network", "none", "--memory", "1g", "--cpus", "2",
           "-v", f"{src_dir.resolve()}:/mnt/src:ro", "-v", f"{extra}:/mnt/extra:ro",
           "-v", f"{out}:/out", image_tag(cfg), "bash", "-c", script]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        outcomes: dict[str, str] = {}
        raw = out / "raw.jsonl"
        if not raw.exists():
            raise RuntimeError(f"sandbox failed: {r.stdout[-500:]} {r.stderr[-1500:]}")
        for line in raw.read_text().splitlines():
            rec = json.loads(line)
            if "id" in rec:
                outcomes[rec["id"]] = rec["o"]
            elif "collect" in rec:
                outcomes[f"<collect>{rec['collect']}"] = "failed"
        outcomes["<log>"] = (out / "pytest.log").read_text(errors="replace")
        return outcomes
    finally:
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(extra, ignore_errors=True)


def workers() -> int:
    return int(os.environ.get("TW_WORKERS", "4"))
