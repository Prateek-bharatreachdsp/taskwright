"""Configuration and paths. One TOML file describes the target repository."""

from __future__ import annotations

import hashlib
import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    path: Path
    data: dict[str, Any]
    root: Path = field(default=ROOT)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        p = Path(path) if path else ROOT / "config" / "click.toml"
        return cls(p, tomllib.loads(p.read_text()))

    def __getattr__(self, name: str) -> Any:
        try:
            return self.__dict__["data"][name]
        except KeyError:
            raise AttributeError(name) from None

    @property
    def commit(self) -> str:
        return self.data["repo"]["commit"]

    @property
    def target(self) -> str:
        return f"{self.data['repo']['package']}-{self.data['repo']['tag']}"

    @property
    def cache(self) -> Path:
        return self.root / ".cache"

    @property
    def work(self) -> Path:
        return self.root / ".work"

    @property
    def state(self) -> Path:
        return self.root / ".state"

    @property
    def tasks(self) -> Path:
        return self.root / "tasks"

    @property
    def evidence(self) -> Path:
        return self.__dict__.get("evidence_dir") or self.root / "evidence"

    @property
    def cassettes(self) -> Path:
        return self.root / "cassettes" / self.target


def load_env(root: Path = ROOT) -> None:
    """Load KEY=VALUE lines from the git-ignored .env without overriding the shell."""
    env = root / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and value.strip() and not line.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())


def sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def tree_hash(path: Path) -> str:
    """Hash of every file name, mode bit and content under a directory."""
    h = hashlib.sha256()
    for p in sorted(path.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            h.update(p.relative_to(path).as_posix().encode() + b"\0")
            h.update(b"x" if os.access(p, os.X_OK) else b"-")
            h.update(p.read_bytes() + b"\0")
    return h.hexdigest()


def write_json(path: Path, obj: Any, sort: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=sort, ensure_ascii=False) + "\n")


def read_json(path: Path, default: Any = None) -> Any:
    return json.loads(path.read_text()) if path.exists() else default
