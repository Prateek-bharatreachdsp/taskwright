"""Local clone of the target repository at the recorded commit."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .config import Config


def git(*args: str, cwd: Path, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def mirror(cfg: Config) -> Path:
    """Clone once into the cache and verify the pinned commit and tag."""
    path = cfg.cache / "repos" / cfg.repo["name"].replace("/", "__")
    if not (path / ".git").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "-q", cfg.repo["url"], str(path), cwd=path.parent)
    if subprocess.run(["git", "cat-file", "-e", cfg.commit], cwd=path, capture_output=True).returncode:
        git("fetch", "-q", "--tags", "origin", cwd=path)
    tag = git("rev-list", "-n1", cfg.repo["tag"], cwd=path).strip()
    if tag != cfg.commit:
        raise RuntimeError(f"tag {cfg.repo['tag']} is {tag}, expected {cfg.commit}")
    return path


def checkout(cfg: Config, dest: Path, commit: str | None = None) -> Path:
    """A clean, standalone working copy with no remote and no later history."""
    src = mirror(cfg)
    commit = commit or cfg.commit
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    git("init", "-q", "-b", "task", ".", cwd=dest)
    git("fetch", "-q", "--depth", "1", f"file://{src}", commit, cwd=dest)
    git("checkout", "-q", "FETCH_HEAD", cwd=dest)
    return dest


def diff(path: Path, pathspec: str = ".") -> str:
    git("add", "-A", "-N", ".", cwd=path)
    return git("diff", "--no-color", "--no-ext-diff", "HEAD", "--", pathspec, cwd=path)


def apply_patch(path: Path, patch: str) -> None:
    if not patch.strip():
        return
    r = subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], cwd=path, input=patch,
                       text=True, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"patch does not apply: {r.stderr.strip()[:400]}")


def reset(path: Path) -> None:
    git("reset", "-q", "--hard", "HEAD", cwd=path)
    git("clean", "-q", "-fd", cwd=path)
