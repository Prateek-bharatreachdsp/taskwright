"""End-to-end factory run with a scripted model: needs Docker, not a key.

The scripted answers are deliberately imperfect (a wrong test, a wrong blind
implementation, a weak test suite) so that each repair path really runs.
"""

import shutil
import subprocess

import pytest

from taskwright import factory, survey, validate
from taskwright.config import Config
from taskwright.llm import Response

docker = subprocess.run(["docker", "info"], capture_output=True).returncode == 0
pytestmark = pytest.mark.skipif(not docker, reason="Docker is not running")

RULES = [
    ("R1", "`click.ribbon(text)` returns `text` wrapped in one `=` on each side: `=text=`."),
    ("R2", "`width` sets how many `=` are put on each side (default 1)."),
    ("R3", "`width=0` returns the text unchanged."),
    ("R4", "A negative width raises `ValueError` with the message `width must be >= 0`."),
    ("R5", "`char` replaces `=`."),
    ("R6", "A `char` that is not exactly one character raises `ValueError` with the message `char must be one character`."),
    ("R7", "Non-string text is converted with `str()`."),
    ("R8", "ANSI styles in the text are kept."),
]
SPEC = {
    "feasible": True, "reason": "", "slug": "ribbon-text", "title": "Add click.ribbon", "summary": "Wrap text.",
    "motivation": "Banners.", "out_of_scope": [], "interactions": ["`style` output can be wrapped (R8)."],
    "compatibility": ["Nothing else changes."],
    "public_api": [{"name": "ribbon", "signature": "click.ribbon(text, width=1, char='=')", "description": "Wrap."}],
    "rules": [{"id": i, "text": t, "example": ""} for i, t in RULES],
}
GOOD = '''

def ribbon(text: object, width: int = 1, char: str = "=") -> str:
    """Wrap text."""
    if width < 0:
        raise ValueError("width must be >= 0")
    if len(char) != 1:
        raise ValueError("char must be one character")
    return char * width + str(text) + char * width
'''
TESTS = '''import click
import pytest


def test_r00_style():
    assert click.unstyle(click.style("x", fg="red")) == "x"


def test_r01_default():
    assert click.ribbon("a") == "=a="


def test_r01_wrong():
    assert click.ribbon("a") == "==a=="


@pytest.mark.parametrize("n", [2, 3])
def test_r02_width(n):
    assert click.ribbon("a", width=n) == "=" * n + "a" + "=" * n


def test_r03_zero():
    assert click.ribbon("a", width=0) == "a"


def test_r04_negative():
    with pytest.raises(ValueError):
        click.ribbon("a", width=-1)


@pytest.mark.parametrize("c", ["*", "-", "~"])
def test_r05_char(c):
    assert click.ribbon("a", char=c) == f"{c}a{c}"


@pytest.mark.parametrize("c", ["", "ab"])
def test_r06_char_length(c):
    with pytest.raises(ValueError):
        click.ribbon("a", char=c)


def test_r07_int():
    assert click.ribbon(1) == "=1="


def test_r08_style():
    s = click.style("a", fg="red")
    assert click.ribbon(s) == f"={s}="
'''
EXTRA = '''

def test_r04_message():
    with pytest.raises(ValueError, match="^width must be >= 0$"):
        click.ribbon("a", width=-1)


def test_r06_message():
    with pytest.raises(ValueError, match="^char must be one character$"):
        click.ribbon("a", char="")
'''


class Scripted:
    """Stands in for LLM: same interface, canned answers."""

    def __init__(self, cfg, candidate, mode):
        self.seq, self.drift, self.seen = 0, [], []

    def _add(self, cwd, body):
        p = cwd / "src/click/utils.py"
        p.write_text(p.read_text() + body)
        i = cwd / "src/click/__init__.py"
        i.write_text(i.read_text() + "\nfrom .utils import ribbon as ribbon\n")

    def call(self, stage, role, prompt, *, cwd, tools=(), schema=None):
        self.seq += 1
        self.seen.append(stage)
        data = None
        if stage == "design":
            data = SPEC
        elif stage.startswith("critic"):
            data = {"issues": []}
        elif stage == "implement":
            self._add(cwd, GOOD)
        elif stage == "tests":
            (cwd / "tests/test_ribbon_text.py").write_text(TESTS)
        elif stage.startswith("adjudicate-ref"):
            assert "test_r01_wrong" in prompt and "E   " in prompt
            data = {"verdicts": [{"test": "test_r01_wrong", "verdict": "test_wrong", "reason": "R1", "fix": "delete",
                                  "rule_id": "", "new_text": ""}]}
        elif stage.startswith("fix-tests"):
            p = cwd / "tests/test_ribbon_text.py"
            p.write_text(factory.testfile.remove(p.read_text(), {"test_r01_wrong"}))
        elif stage == "blind":
            self._add(cwd, GOOD.replace("str(text)", "text"))
        elif stage.startswith("adjudicate-blind"):
            data = {"verdicts": [{"test": "test_r07_int", "verdict": "implementation_wrong", "reason": "R7",
                                  "fix": "convert", "rule_id": "", "new_text": ""}]}
        elif stage.startswith("fix-blind"):
            p = cwd / "src/click/utils.py"
            p.write_text(p.read_text().replace("char * width + text +", "char * width + str(text) +"))
        elif stage.startswith("strengthen"):
            p = cwd / "tests/test_ribbon_text.py"
            p.write_text(p.read_text() + EXTRA)
            data = {"decisions": [{"id": "M1", "decision": "test", "reason": "R4"}]}
        elif stage == "sabotage":
            data = {"variants": [{"rule": "R3", "description": "zero treated as one", "file": "src/click/utils.py",
                                  "search": "    return char * width + str(text)", "replace":
                                  "    width = width or 1\n    return char * width + str(text)"}]}
        else:
            raise AssertionError(stage)
        return Response("", data, "", False)


@pytest.fixture
def built(tmp_path, monkeypatch):
    cfg = Config.load()
    shutil.copytree(cfg.cache / "repos", tmp_path / ".cache/repos") if (cfg.cache / "repos").exists() else None
    cfg.root = tmp_path
    cfg.data["gates"]["baseline_runs"] = 2
    monkeypatch.setattr(factory, "LLM", Scripted)
    monkeypatch.setattr(survey, "plan", lambda *a: [survey.Cell("c01-utils-rendering", "utils", "rendering", "termui")])
    done = factory.generate(cfg, "live", 1, tmp_path / "tasks")
    return cfg, done


def test_imperfect_answers_become_a_valid_package(built):
    cfg, done = built
    assert len(done) == 1, (cfg.evidence / "factory/c01-utils-rendering.json").read_text()[-1500:]
    c = done[0]
    assert "tests/test_ribbon_text.py::test_r04_message" in c.f2p
    assert not any("wrong" in t for t in c.f2p)
    assert any("test_r00_style" in t for t in c.p2p)
    assert c.stats["blind_first_try"]["passed"] < c.stats["blind_first_try"]["total"]
    assert c.stats["blind_final"]["passed"] == c.stats["blind_final"]["total"]
    assert c.stats["sabotage"]["killed"] == 1
    assert c.stats["mutation"]["score"] >= 0.85
    assert validate.structure(cfg, cfg.root / "tasks" / c.task_id) == []
