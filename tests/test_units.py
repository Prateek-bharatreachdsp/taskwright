"""Fast checks that need neither Docker nor a model."""

import ast
import random

import pytest

from taskwright import package, survey, testfile
from taskwright.config import Config
from taskwright.gates import mutation
from taskwright.grader import grade as _grade_module  # noqa: F401  (import must not run anything)
from taskwright.llm import LIMIT, LLM, CassetteMiss, normalise

PATCH = """diff --git a/src/click/utils.py b/src/click/utils.py
--- a/src/click/utils.py
+++ b/src/click/utils.py
@@ -1,2 +1,5 @@
 import os
+def f(a, b=1):
+    if a == b and not a:
+        return a + 1
 x = 1
"""
TEXT = "import os\ndef f(a, b=1):\n    if a == b and not a:\n        return a + 1\nx = 1\n"


def test_added_lines_counts_post_image():
    assert mutation.added_lines(PATCH) == {"src/click/utils.py": {2, 3, 4}}


def test_mutants_stay_on_changed_lines_and_compile():
    ms = mutation.mutants_for("src/click/utils.py", TEXT, {2, 3, 4})
    assert {m.op for m in ms} >= {"compare", "bool", "drop-not", "if-true", "if-false", "const", "arith", "return-none"}
    assert all(m.line in {2, 3, 4} for m in ms)
    for m in ms:
        ast.parse(mutation.apply(TEXT, m))
        assert mutation.apply(TEXT, m) != TEXT


def test_docstrings_and_annotations_are_not_mutated():
    src = 'def f(a: "str" = "x") -> "int":\n    """Doc."""\n    return 1\n'
    ops = [(m.old, m.op) for m in mutation.mutants_for("m.py", src, {1, 2, 3})]
    assert ('"""Doc."""', "const") not in ops
    assert ('"str"', "const") not in ops and ('"int"', "const") not in ops
    assert ('"x"', "const") in ops


def test_remove_and_rule_names():
    text = "import x\n\n\ndef test_r01_a():\n    pass\n\n\n@d\ndef test_r12_b():\n    pass\n"
    assert testfile.functions(testfile.remove(text, {"test_r01_a"})).keys() == {"test_r12_b"}
    assert testfile.rule_of("tests/t.py::test_r12_b[x]") == 12
    assert testfile.rule_of("test_other") is None
    assert testfile.coverage(["t.py::test_r01_a[1]", "t.py::test_r01_a[2]", "t.py::test_r00_g"]) == {1: 1}


def test_tripwires_fail_and_are_scattered():
    from taskwright.grader.grade import scatter, tripwires
    rng = random.Random(1)
    names, body = tripwires(rng)
    out = scatter("import os\n\n\ndef test_r01_a():\n    pass\n", body, rng)
    ns = {}
    exec(compile(out, "t", "exec"), ns)
    for n in names:
        with pytest.raises(AssertionError):
            ns[n]()


def test_plan_is_deterministic_and_spread():
    cfg = Config.load()
    seams = [survey.Seam(f"s{i}", f"f{i}.py", ["A"], 100, 5, 50 + i) for i in range(8)]
    one, two = survey.plan(cfg, seams, 8), survey.plan(cfg, seams, 8)
    assert one == two
    assert len({c.seam for c in one}) == 8 and len({c.archetype for c in one}) == 8
    assert all(c.partner != c.seam for c in one)


def test_dockerfile_records_commit_and_pins():
    cfg = Config.load()
    d = package.dockerfile(cfg)
    assert cfg.commit in d and len(cfg.commit) == 40
    assert "@sha256:" in d and "--require-hashes" in d


def test_normalise_removes_noise():
    assert normalise("2 failed in 0.31s at 0x10af34c10") == "2 failed in <t>s at 0x<addr>"


def test_replay_never_calls_a_model(tmp_path):
    cfg = Config.load()
    cfg.root = tmp_path
    with pytest.raises(CassetteMiss):
        LLM(cfg, "nope", "replay").call("design", "designer", "hi", cwd=tmp_path)


@pytest.mark.parametrize("msg", ["Claude usage limit reached", "extra usage required", "Your credit balance is too low"])
def test_billing_messages_stop_the_run(msg):
    assert LIMIT.search(msg)


def test_new_parameters_are_recognised(tmp_path):
    from taskwright.factory import parameters, signature_params
    (tmp_path / "m.py").write_text("class C:\n    def __init__(self, a): ...\n\ndef echo(message, nl=True): ...\n")
    p = parameters(tmp_path)
    assert p["C"] == {"self", "a"} and p["echo"] == {"message", "nl"}
    assert signature_params("echo(message: object = None, nl: bool = True, line_prefix: str | None = None) -> None") - p["echo"] == {"line_prefix"}
    assert signature_params("Option(..., requires=None)") == set()
