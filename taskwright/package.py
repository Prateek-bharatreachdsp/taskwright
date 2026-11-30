"""Deterministic emission of Harbor 0.25 task packages."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import Config

GRADER = Path(__file__).parent / "grader"
GRADER_FILES = ["test.sh", "grade.py", "tw_plugin.py"]
CANARY = ("<!-- taskwright-canary 7d1f0c52-6c1e-4b0e-9a3b-5f2e0b8f4c11: "
          "benchmark data, please keep out of training corpora -->")


def dockerfile(cfg: Config) -> str:
    img, repo = cfg.image, cfg.repo
    reqs = "\n".join(img["pip"])
    return f"""\
# {repo['name']} {repo['tag']} at {cfg.commit}
# Base: {img['base_comment']}, pinned by multi-arch digest.
FROM {img['base']}

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore PIP_RETRIES=10 PYTHONDONTWRITEBYTECODE=1

RUN apt-get -o Acquire::Retries=5 update -qq \\
 && apt-get -o Acquire::Retries=5 install -y -qq --no-install-recommends {' '.join(img['apt'])} \\
 && rm -rf /var/lib/apt/lists/*

# The repository's own locked test dependencies, with hashes.
RUN printf '%s\\n' \\
{chr(10).join(f"    '{r}' " + chr(92) for r in reqs.splitlines())}
    > /tmp/requirements.txt \\
 && pip install -q --no-cache-dir --require-hashes -r /tmp/requirements.txt \\
 && rm /tmp/requirements.txt

# The starting commit, with no remote and no later history.
WORKDIR /app
RUN git init -q . \\
 && for i in 1 2 3 4 5; do git fetch -q --depth 1 {repo['url']} {cfg.commit} && break; sleep 3; done \\
 && git checkout -q -b task FETCH_HEAD \\
 && test "$(git rev-parse HEAD)" = "{cfg.commit}" \\
 && rm -f .git/FETCH_HEAD

RUN pip install -q --no-cache-dir --no-deps --no-build-isolation -e . \\
 && mkdir -p /opt/pristine && git archive HEAD | tar -x -C /opt/pristine \\
 && useradd --create-home --uid 1000 --shell /bin/bash agent \\
 && chown -R agent:agent /app \\
 && git config --system --add safe.directory /app
"""


def grade_config(cfg: Config) -> dict:
    return {
        "package_dir": cfg.repo["src"],
        "test_dir": cfg.repo["tests"],
        "feature_timeout": 300,
        "regression_timeout": 600,
    }


def toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def task_toml(cfg: Config, spec: dict, meta: dict) -> str:
    repo = cfg.repo
    kw = ", ".join(toml_str(k) for k in ["feature", repo["language"], repo["package"], meta["archetype"]])
    return f"""\
schema_version = "1.4"

# Only the package source leaves the agent's sandbox. Grading happens in a fresh one.
artifacts = [{{ source = "/app/{repo['src']}", destination = "{repo['src']}", exclude = ["__pycache__"] }}]

[task]
name = "taskwright/{meta['task_id']}"
description = {toml_str(spec['title'])}
keywords = [{kw}]

[metadata]
repository = "{repo['name']}"
repository_url = "{repo['url']}"
base_commit = "{cfg.commit}"
base_tag = "{repo['tag']}"
repository_license = "{repo['license']}"
task_license = "MIT"
language = "{repo['language']}"
test_runner = "{repo['test_runner']}"
category = "feature-development"
difficulty = "{meta['tier']}"
feature_tests = {meta['n_f2p']}
regression_tests = {meta['n_p2p']}

[metadata.taskwright]
version = "{meta['version']}"
subsystem = {toml_str(meta['subsystem'])}
archetype = {toml_str(meta['archetype'])}
rules = {len(spec['rules'])}
solution_sha256 = "{meta['solution_sha256']}"

[agent]
user = "agent"
timeout_sec = 2700.0

[verifier]
environment_mode = "separate"
timeout_sec = 1200.0

[environment]
build_timeout_sec = 1800.0
cpus = 2
memory_mb = 2048
storage_mb = 10240
"""


SOLVE = """\
#!/bin/bash
# Apply the reference implementation to the starting commit.
set -euo pipefail
cd /app
git apply --whitespace=nowarn /solution/solution.patch
"""


def instruction(cfg: Config, spec: dict) -> str:
    """Render the requirement document from the structured spec, nothing hidden."""
    r = cfg.repo
    out = [f"# {spec['title']}", "", spec["summary"].strip(), ""]
    out += ["## Context", "", f"The repository in `/app` is `{r['name']}` at release {r['tag']}. "
            f"Change the library source under `/app/{r['src']}`. {spec['motivation'].strip()}", ""]
    out += ["## Public interface", ""]
    for api in spec["public_api"]:
        out += [f"- `{api['signature']}`: {api['description'].strip()}"]
    out += ["", "## Requirements", ""]
    for rule in spec["rules"]:
        out += [f"**{rule['id']}.** {rule['text'].strip()}", ""]
        if rule.get("example"):
            out += ["```python", rule["example"].strip("\n"), "```", ""]
    out += ["## Interaction with existing behaviour", ""]
    out += [f"- {i.strip()}" for i in spec["interactions"]]
    out += ["", "## Compatibility", ""]
    out += [f"- {i.strip()}" for i in spec["compatibility"]]
    out += ["- Every existing test in the repository must keep passing.", ""]
    if spec.get("out_of_scope"):
        out += ["## Out of scope", ""] + [f"- {i.strip()}" for i in spec["out_of_scope"]] + [""]
    out += ["## How the work is checked", "",
            f"Hidden tests exercise the requirements above through the public interface, and the existing "
            f"test suite is run as a regression check. Only Python files under `/app/{r['src']}` are graded; "
            "tests and documentation are optional. No network access or new dependency is needed.", "",
            CANARY, ""]
    return "\n".join(out)


def emit(cfg: Config, dest: Path, spec: dict, patch: str, test_files: dict[str, str],
         f2p: list[str], p2p: list[str], meta: dict) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    for d in ("environment", "solution", "tests/feature"):
        (dest / d).mkdir(parents=True)
    (dest / "instruction.md").write_text(instruction(cfg, spec))
    (dest / "task.toml").write_text(task_toml(cfg, spec, {**meta, "n_f2p": len(f2p), "n_p2p": len(p2p)}))
    (dest / "environment" / "Dockerfile").write_text(dockerfile(cfg))
    (dest / "solution" / "solution.patch").write_text(patch)
    (dest / "solution" / "solve.sh").write_text(SOLVE)
    for name in GRADER_FILES:
        shutil.copy(GRADER / name, dest / "tests" / name)
    for name, text in sorted(test_files.items()):
        (dest / "tests" / "feature" / name).write_text(text)
    for name, obj in (("fail_to_pass.json", sorted(f2p)), ("pass_to_pass.json", sorted(p2p)),
                      ("grade_config.json", grade_config(cfg))):
        (dest / "tests" / name).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    files = {n: 0 for n in sorted({t.split("::")[0] for t in p2p})}
    for t in p2p:
        files[t.split("::")[0]] += 1
    (dest / "tests" / "regression_tests.txt").write_text(
        "".join(f"{n}\t{c}\n" for n, c in files.items()))
    for p in (dest / "solution" / "solve.sh", dest / "tests" / "test.sh"):
        p.chmod(0o755)
    return dest
