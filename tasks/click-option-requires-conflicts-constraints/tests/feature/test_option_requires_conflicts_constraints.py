import pytest

import click
from click.testing import CliRunner


def make_cli(*options, group=False, callback=None, **kw):
    """Build a command from already decorated option factories."""
    calls = []

    def body(**params):
        calls.append(params)

    fn = body
    for opt in reversed(options):
        fn = opt(fn)
    cmd = click.command(**kw)(fn)
    return cmd, calls


def err_msg(result):
    return result.output


# ---------------------------------------------------------------- R1


def test_r01_str_is_normalized_to_tuple():
    opt = click.Option(["--a"], requires="b", conflicts_with="c")
    assert opt.requires == ("b",)
    assert opt.conflicts_with == ("c",)


def test_r01_sequence_is_normalized_in_order():
    opt = click.Option(["--a"], requires=["z", "b"], conflicts_with=("y", "c"))
    assert opt.requires == ("z", "b")
    assert opt.conflicts_with == ("y", "c")
    assert isinstance(opt.requires, tuple)


def test_r01_default_is_empty_tuple():
    opt = click.Option(["--a"])
    assert opt.requires == ()
    assert opt.conflicts_with == ()
    opt = click.Option(["--a"], requires=None, conflicts_with=None)
    assert opt.requires == ()
    assert opt.conflicts_with == ()


def test_r01_self_reference_raises():
    with pytest.raises(ValueError) as e:
        click.Option(["--a"], requires=["a"])
    assert str(e.value) == "Option 'a' cannot require or conflict with itself."
    with pytest.raises(ValueError) as e:
        click.Option(["--a"], conflicts_with="a")
    assert str(e.value) == "Option 'a' cannot require or conflict with itself."


def test_r01_name_in_both_lists_raises():
    with pytest.raises(ValueError) as e:
        click.Option(["--a"], requires=["b", "c"], conflicts_with=["d", "c"])
    assert str(e.value) == "Option 'a' lists 'c' in both 'requires' and 'conflicts_with'."


def test_r01_self_check_runs_first():
    with pytest.raises(ValueError) as e:
        click.Option(["--a"], requires=["a", "b"], conflicts_with=["b"])
    assert str(e.value) == "Option 'a' cannot require or conflict with itself."


def test_r01_decorator_accepts_keywords():
    @click.command()
    @click.option("--a", requires="b", conflicts_with=["c"])
    @click.option("--b")
    @click.option("--c")
    def cli(a, b, c):
        pass

    a = [p for p in cli.params if p.name == "a"][0]
    assert a.requires == ("b",)
    assert a.conflicts_with == ("c",)


# ---------------------------------------------------------------- R2


def test_r02_longest_opt_is_display_name():
    cli, _ = make_cli(
        click.option("-o", "--out", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, ["-o", "1"])
    assert r.exit_code == 2
    assert "Error: Option '--out' requires '--b'." in r.output


def test_r02_tie_first_wins():
    cli, _ = make_cli(
        click.option("-x", "-y", "xx", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, ["-y", "1"])
    assert r.exit_code == 2
    assert "Error: Option '-x' requires '--b'." in r.output


def test_r02_argument_display_name_is_upper_case():
    cli, _ = make_cli(
        click.option("--a", requires="src"),
        click.argument("src", required=False),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert r.exit_code == 2
    assert "Error: Option '--a' requires 'SRC'." in r.output


def test_r02_argument_metavar_is_display_name():
    cli, _ = make_cli(
        click.option("--a", requires="src"),
        click.argument("src", required=False, metavar="FILE"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert "Error: Option '--a' requires 'FILE'." in r.output


# ---------------------------------------------------------------- R3


def test_r03_unknown_name_raises_type_error():
    cli, _ = make_cli(click.option("--a", requires="nope"))
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert isinstance(r.exception, TypeError)
    assert str(r.exception) == "Option '--a' refers to unknown parameter 'nope'."


def test_r03_unknown_name_checked_with_help():
    cli, _ = make_cli(click.option("--a", requires="nope"))
    r = CliRunner().invoke(cli, ["--help"])
    assert isinstance(r.exception, TypeError)
    assert str(r.exception) == "Option '--a' refers to unknown parameter 'nope'."


def test_r03_unknown_conflicts_name_checked_before_parsing():
    cli, _ = make_cli(click.option("--a", conflicts_with="nope"))
    r = CliRunner().invoke(cli, ["--bogus-option"])
    assert isinstance(r.exception, TypeError)
    assert str(r.exception) == "Option '--a' refers to unknown parameter 'nope'."


def test_r03_checked_under_resilient_parsing():
    cli, _ = make_cli(click.option("--a", requires="nope"))
    with pytest.raises(TypeError):
        cli.make_context("cli", ["--a", "1"], resilient_parsing=True)


def test_r03_group_option_cannot_refer_to_subcommand_param():
    @click.group()
    @click.option("--g", requires="sub_opt")
    def cli(g):
        pass

    @cli.command()
    @click.option("--sub-opt")
    def sub(sub_opt):
        pass

    r = CliRunner().invoke(cli, ["--g", "1", "sub", "--sub-opt", "2"])
    assert isinstance(r.exception, TypeError)
    assert str(r.exception) == "Option '--g' refers to unknown parameter 'sub_opt'."


# ---------------------------------------------------------------- R4


def test_r04_default_map_does_not_count():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    with pytest.raises(click.OptionConstraintError):
        cli.main(["--a", "1"], default_map={"b": "x"}, standalone_mode=False)
    assert calls == []


def test_r04_default_value_does_not_count():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b", default="x"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert r.exit_code == 2
    assert "Option '--a' requires '--b'." in r.output


def test_r04_default_does_not_conflict():
    cli, calls = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", default="x"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "x"}]


def test_r04_envvar_counts():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b", envvar="CT_B_VAR"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], env={"CT_B_VAR": "x"})
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "x"}]


def test_r04_auto_envvar_prefix_counts():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], auto_envvar_prefix="CT", env={"CT_B": "x"})
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "x"}]


def test_r04_envvar_provided_option_triggers_its_rules():
    cli, _ = make_cli(
        click.option("--a", requires="b", envvar="CT_A_VAR"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, [], env={"CT_A_VAR": "1"})
    assert r.exit_code == 2
    assert "Option '--a' requires '--b'." in r.output


def test_r04_false_bool_flag_on_command_line_does_not_count():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b/--no-b"),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--no-b"])
    assert r.exit_code == 2
    assert "Option '--a' requires '--b'." in r.output
    r = CliRunner().invoke(cli, ["--a", "1", "--b"])
    assert r.exit_code == 0


def test_r04_false_bool_flag_from_env_does_not_count():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b/--no-b", envvar="CT_B_FLAG"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], env={"CT_B_FLAG": "0"})
    assert r.exit_code == 2
    r = CliRunner().invoke(cli, ["--a", "1"], env={"CT_B_FLAG": "1"})
    assert r.exit_code == 0


def test_r04_false_bool_flag_does_not_conflict():
    cli, _ = make_cli(
        click.option("--json", is_flag=True, conflicts_with="table"),
        click.option("--table/--no-table"),
    )
    assert CliRunner().invoke(cli, ["--json", "--no-table"]).exit_code == 0
    assert CliRunner().invoke(cli, ["--json", "--table"]).exit_code == 2


def test_r04_expose_value_false_judged_by_source():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b", expose_value=False),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--b", "2"])
    assert r.exit_code == 0
    assert calls == [{"a": "1"}]
    assert CliRunner().invoke(cli, ["--a", "1"]).exit_code == 2


# ---------------------------------------------------------------- R5


def test_r05_requires_violation():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert r.exit_code == 2
    assert r.output.endswith("Error: Option '--a' requires '--b'.\n")
    assert calls == []


def test_r05_requires_satisfied():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--b", "2"])
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "2"}]


def test_r05_unprovided_option_rules_not_checked():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, [])
    assert r.exit_code == 0
    r = CliRunner().invoke(cli, ["--b", "2"])
    assert r.exit_code == 0


def test_r05_exception_attributes():
    cli, _ = make_cli(
        click.option("-a", "--alpha", requires="b"),
        click.option("--b"),
    )
    with pytest.raises(click.OptionConstraintError) as e:
        cli.main(["--alpha", "1"], standalone_mode=False)
    exc = e.value
    assert exc.option_name == "--alpha"
    assert exc.other_name == "--b"
    assert exc.constraint == "requires"
    assert exc.message == "Option '--alpha' requires '--b'."
    assert exc.exit_code == 2


def test_r05_requires_argument():
    cli, _ = make_cli(
        click.option("--a", requires="src"),
        click.argument("src", required=False),
    )
    assert CliRunner().invoke(cli, ["--a", "1"]).exit_code == 2
    assert CliRunner().invoke(cli, ["--a", "1", "file"]).exit_code == 0


# ---------------------------------------------------------------- R6


def test_r06_conflict_violation():
    cli, calls = make_cli(
        click.option("--json", is_flag=True, conflicts_with="table"),
        click.option("--table", is_flag=True),
    )
    r = CliRunner().invoke(cli, ["--json", "--table"])
    assert r.exit_code == 2
    assert "Error: Option '--json' cannot be used together with '--table'." in r.output
    assert calls == []


def test_r06_conflict_attributes():
    cli, _ = make_cli(
        click.option("--json", is_flag=True, conflicts_with="table"),
        click.option("--table", is_flag=True),
    )
    with pytest.raises(click.OptionConstraintError) as e:
        cli.main(["--json", "--table"], standalone_mode=False)
    assert e.value.constraint == "conflicts_with"
    assert e.value.option_name == "--json"
    assert e.value.other_name == "--table"


def test_r06_only_one_present_is_fine():
    cli, _ = make_cli(
        click.option("--json", is_flag=True, conflicts_with="table"),
        click.option("--table", is_flag=True),
    )
    assert CliRunner().invoke(cli, ["--json"]).exit_code == 0
    assert CliRunner().invoke(cli, ["--table"]).exit_code == 0


def test_r06_declaring_side_named_first_regardless_of_cli_order():
    cli, _ = make_cli(
        click.option("--json", is_flag=True),
        click.option("--table", is_flag=True, conflicts_with="json"),
    )
    r = CliRunner().invoke(cli, ["--json", "--table"])
    assert r.exit_code == 2
    assert "Error: Option '--table' cannot be used together with '--json'." in r.output


# ---------------------------------------------------------------- R7


def test_r07_class_hierarchy():
    assert issubclass(click.OptionConstraintError, click.BadOptionUsage)
    assert issubclass(click.OptionConstraintError, click.UsageError)
    assert click.exceptions.OptionConstraintError is click.OptionConstraintError


def test_r07_standalone_output_shape():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
        name="cli",
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert r.exit_code == 2
    assert "Usage: cli [OPTIONS]" in r.output
    assert "Try 'cli --help' for help." in r.output
    assert "Error: Option '--a' requires '--b'." in r.output
    assert "Usage: cli [OPTIONS]" in r.stderr


def test_r07_ctx_is_set():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
        name="cli",
    )
    with pytest.raises(click.OptionConstraintError) as e:
        cli.main(["--a", "1"], standalone_mode=False)
    assert e.value.ctx is not None
    assert e.value.ctx.command is cli


def test_r07_constructor_signature():
    e = click.OptionConstraintError("--a", "--b", "requires", "msg")
    assert e.option_name == "--a"
    assert e.other_name == "--b"
    assert e.constraint == "requires"
    assert e.message == "msg"
    assert e.ctx is None
    assert e.exit_code == 2


# ---------------------------------------------------------------- R8


def test_r08_missing_parameter_wins():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
        click.option("--c", required=True),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert r.exit_code == 2
    assert "Missing option '--c'" in r.output
    assert "requires" not in r.output


def test_r08_bad_parameter_wins():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
        click.option("--n", type=int),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--n", "x"])
    assert r.exit_code == 2
    assert "Invalid value for '--n'" in r.output
    assert "requires" not in r.output


def test_r08_all_callbacks_run_before_violation():
    seen = []

    def cb(ctx, param, value):
        seen.append(param.name)
        return value

    cli, calls = make_cli(
        click.option("--a", requires="b", callback=cb),
        click.option("--b", callback=cb),
        click.option("--c", callback=cb),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert r.exit_code == 2
    assert sorted(seen) == ["a", "b", "c"]
    assert calls == []


def test_r08_checked_before_extra_argument_error():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "junk"])
    assert r.exit_code == 2
    assert "Error: Option '--a' requires '--b'." in r.output
    assert "unexpected extra argument" not in r.output


def test_r08_params_order_then_requires_before_conflicts():
    cli, _ = make_cli(
        click.option("--first", is_flag=True, conflicts_with="x"),
        click.option("--second", requires=["m1", "m2"], conflicts_with="x"),
        click.option("--m1"),
        click.option("--m2"),
        click.option("--x", is_flag=True),
    )
    # --first is declared before --second in get_params order? decorators apply
    # bottom-up, but click.command reverses them, so declaration order holds.
    r = CliRunner().invoke(cli, ["--second", "1", "--x"])
    assert "Error: Option '--second' requires '--m1'." in r.output
    r = CliRunner().invoke(cli, ["--second", "1", "--m1", "1", "--x"])
    assert "Error: Option '--second' requires '--m2'." in r.output
    r = CliRunner().invoke(cli, ["--second", "1", "--m1", "1", "--m2", "2", "--x"])
    assert "Error: Option '--second' cannot be used together with '--x'." in r.output


def test_r08_first_violation_only_in_option_order():
    cli, _ = make_cli(
        click.option("--first", requires="m"),
        click.option("--second", requires="m"),
        click.option("--m"),
    )
    r = CliRunner().invoke(cli, ["--second", "1", "--first", "1"])
    assert "Error: Option '--first' requires '--m'." in r.output
    assert "'--second'" not in r.output


# ---------------------------------------------------------------- R9


def test_r09_help_exits_before_check():
    cli, calls = make_cli(
        click.option("--json", is_flag=True, conflicts_with="table"),
        click.option("--table", is_flag=True),
    )
    r = CliRunner().invoke(cli, ["--json", "--table", "--help"])
    assert r.exit_code == 0
    assert "Usage:" in r.output
    assert calls == []


def test_r09_version_exits_before_check():
    cli, _ = make_cli(
        click.version_option("1.2.3", prog_name="prog"),
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--version"])
    assert r.exit_code == 0
    assert "1.2.3" in r.output


def test_r09_resilient_parsing_skips_violations():
    cli, _ = make_cli(
        click.option("--a", requires="b"),
        click.option("--json", is_flag=True, conflicts_with="table"),
        click.option("--table", is_flag=True),
        click.option("--b"),
    )
    ctx = cli.make_context(
        "cli", ["--a", "1", "--json", "--table"], resilient_parsing=True
    )
    assert ctx.params["a"] == "1"
    with pytest.raises(click.OptionConstraintError):
        cli.make_context("cli", ["--a", "1"])


# ---------------------------------------------------------------- R10


def test_r10_prompted_requires_is_prompted_and_satisfied():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b", prompt=True),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], input="v\n")
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "v"}]


def test_r10_prompted_option_counts_as_provided():
    cli, _ = make_cli(
        click.option("--a", requires="c", prompt=True),
        click.option("--c"),
    )
    r = CliRunner().invoke(cli, [], input="v\n")
    assert r.exit_code == 2
    assert "Error: Option '--a' requires '--c'." in r.output


# ---------------------------------------------------------------- R11


def test_r11_conflicting_option_not_prompted_declared_on_other():
    cli, calls = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", prompt=True, default="x"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], input="")
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "x"}]
    assert r.output == ""


def test_r11_conflict_relation_declared_on_prompting_option():
    cli, calls = make_cli(
        click.option("--a"),
        click.option("--b", prompt=True, default="x", conflicts_with="a"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], input="")
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "x"}]
    assert r.output == ""


def test_r11_no_default_gives_none():
    cli, calls = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", prompt=True),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], input="")
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": None}]


def test_r11_default_map_value_kept():
    cli, calls = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", prompt=True),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], input="", default_map={"b": "dm"})
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "dm"}]


def test_r11_prompts_when_no_conflicting_option_provided():
    cli, calls = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", prompt=True, default="x"),
    )
    r = CliRunner().invoke(cli, [], input="typed\n")
    assert r.exit_code == 0
    assert calls == [{"a": None, "b": "typed"}]


def test_r11_explicit_on_command_line_still_conflicts():
    cli, _ = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", prompt=True, default="x"),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--b", "y"])
    assert r.exit_code == 2
    assert "Error: Option '--a' cannot be used together with '--b'." in r.output


def test_r11_required_option_still_missing():
    cli, calls = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", prompt=True, required=True),
    )
    r = CliRunner().invoke(cli, ["--a", "1"], input="")
    assert r.exit_code == 2
    assert "Missing option '--b'" in r.output
    assert calls == []


def test_r11_prompt_required_false_with_bare_option_still_prompts():
    cli, _ = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option(
            "--b", prompt=True, prompt_required=False, is_flag=False, flag_value="fv"
        ),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--b"], input="v\n")
    assert r.exit_code == 2
    assert "Error: Option '--a' cannot be used together with '--b'." in r.output


# ---------------------------------------------------------------- R12


def test_r12_group_violation_stops_everything():
    ran = []

    @click.group()
    @click.option("--a", requires="b")
    @click.option("--b")
    def cli(a, b):
        ran.append("group")

    @cli.command()
    def sub():
        ran.append("sub")

    r = CliRunner().invoke(cli, ["--a", "1", "sub"])
    assert r.exit_code == 2
    assert ran == []
    assert "Usage: cli [OPTIONS] COMMAND [ARGS]..." in r.output
    assert "Error: Option '--a' requires '--b'." in r.output


def test_r12_subcommand_constraints_checked_in_own_context():
    ran = []

    @click.group()
    def cli():
        ran.append("group")

    @cli.command()
    @click.option("--a", requires="b")
    @click.option("--b")
    def sub(a, b):
        ran.append("sub")

    r = CliRunner().invoke(cli, ["sub", "--a", "1"])
    assert r.exit_code == 2
    assert "Usage: cli sub [OPTIONS]" in r.output
    assert "Error: Option '--a' requires '--b'." in r.output
    assert ran == ["group"]
    r = CliRunner().invoke(cli, ["sub", "--a", "1", "--b", "2"])
    assert r.exit_code == 0
    assert ran == ["group", "group", "sub"]


def test_r12_chain_later_step_violation():
    ran = []

    @click.group(chain=True)
    def cli():
        ran.append("group")

    @cli.command()
    @click.option("--a", requires="b")
    @click.option("--b")
    def sub(a, b):
        ran.append("sub")

    r = CliRunner().invoke(
        cli, ["sub", "--a", "1", "--b", "2", "sub", "--a", "3"]
    )
    assert r.exit_code == 2
    assert "Error: Option '--a' requires '--b'." in r.output
    assert ran == ["group"]


def test_r12_chain_valid_steps_run():
    ran = []

    @click.group(chain=True)
    def cli():
        pass

    @cli.command()
    @click.option("--a", requires="b")
    @click.option("--b")
    def sub(a, b):
        ran.append((a, b))

    r = CliRunner().invoke(cli, ["sub", "--a", "1", "--b", "2", "sub"])
    assert r.exit_code == 0
    assert ran == [("1", "2"), (None, None)]


def test_r12_no_state_between_invocations():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b"),
    )
    runner = CliRunner()
    assert runner.invoke(cli, ["--a", "1"]).exit_code == 2
    r = runner.invoke(cli, ["--a", "1", "--b", "2"])
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": "2"}]


# ---------------------------------------------------------------- R13


def _help_cli():
    @click.command()
    @click.option(
        "--a",
        help="Alpha.",
        required=True,
        requires=["beta", "src"],
        conflicts_with=["gamma"],
    )
    @click.option("--beta")
    @click.option("--gamma")
    @click.argument("src", required=False)
    def cli(a, beta, gamma, src):
        pass

    return cli


def test_r13_help_record_text():
    cli = _help_cli()
    r = CliRunner().invoke(cli, ["--help"])
    assert r.exit_code == 0
    normalized = " ".join(r.output.split())
    assert "[required; requires: --beta, SRC; conflicts with: --gamma]" in normalized


def test_r13_get_help_extra_keys():
    cli = _help_cli()
    ctx = click.Context(cli)
    a = [p for p in cli.params if p.name == "a"][0]
    extra = a.get_help_extra(ctx)
    assert tuple(extra["requires"]) == ("--beta", "SRC")
    assert tuple(extra["conflicts_with"]) == ("--gamma",)


def test_r13_keys_absent_when_empty():
    cli = _help_cli()
    ctx = click.Context(cli)
    beta = [p for p in cli.params if p.name == "beta"][0]
    extra = beta.get_help_extra(ctx)
    assert "requires" not in extra
    assert "conflicts_with" not in extra


def test_r13_hidden_option_left_out():
    @click.command()
    @click.option("--a", help="Alpha.", requires=["beta", "hid"], conflicts_with="hid2")
    @click.option("--beta")
    @click.option("--hid", hidden=True)
    @click.option("--hid2", hidden=True)
    def cli(a, beta, hid, hid2):
        pass

    ctx = click.Context(cli)
    a = [p for p in cli.params if p.name == "a"][0]
    extra = a.get_help_extra(ctx)
    assert tuple(extra["requires"]) == ("--beta",)
    assert "conflicts_with" not in extra
    r = CliRunner().invoke(cli, ["--help"])
    assert "[requires: --beta]" in r.output
    assert "conflicts with" not in r.output


def test_r13_unknown_names_left_out_of_help_extra():
    cli, _ = make_cli(
        click.option("--a", requires=["beta", "nope"]),
        click.option("--beta"),
    )
    ctx = click.Context(cli)
    a = [p for p in cli.params if p.name == "a"][0]
    assert tuple(a.get_help_extra(ctx)["requires"]) == ("--beta",)


# ---------------------------------------------------------------- R14


def test_r14_info_dict_has_raw_names():
    d = click.Option(["--a"], requires=["b", "c"]).to_info_dict()
    assert d["requires"] == ["b", "c"]
    assert "conflicts_with" not in d
    d = click.Option(["--a"], conflicts_with="z").to_info_dict()
    assert d["conflicts_with"] == ["z"]
    assert "requires" not in d


def test_r14_info_dict_unchanged_without_constraints():
    d = click.Option(["--a"]).to_info_dict()
    assert "requires" not in d
    assert "conflicts_with" not in d


def test_r14_info_dict_via_command():
    cli, _ = make_cli(
        click.option("--a", requires="b", conflicts_with=["c"]),
        click.option("--b"),
        click.option("--c"),
    )
    info = cli.to_info_dict(click.Context(cli))
    a = [p for p in info["params"] if p["name"] == "a"][0]
    assert a["requires"] == ["b"]
    assert a["conflicts_with"] == ["c"]
    b = [p for p in info["params"] if p["name"] == "b"][0]
    assert "requires" not in b


def test_r03_checks_names_after_argument_params():
    cli, _ = make_cli(
        click.argument("src", required=False),
        click.option("--a", requires="nope"),
    )
    r = CliRunner().invoke(cli, ["--a", "1"])
    assert isinstance(r.exception, TypeError)
    assert str(r.exception) == "Option '--a' refers to unknown parameter 'nope'."


def test_r04_false_valued_non_flag_option_counts_as_provided():
    cli, calls = make_cli(
        click.option("--a", requires="b"),
        click.option("--b", type=bool),
        click.option("--flag/--no-flag"),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--b", "false"])
    assert r.exit_code == 0
    assert calls == [{"a": "1", "b": False, "flag": False}]


def test_r04_false_valued_non_flag_option_conflicts():
    cli, _ = make_cli(
        click.option("--a", conflicts_with="b"),
        click.option("--b", type=bool),
        click.option("--flag/--no-flag"),
    )
    r = CliRunner().invoke(cli, ["--a", "1", "--b", "false"])
    assert r.exit_code == 2
    assert "Option '--a' cannot be used together with '--b'." in r.output


def test_r06_exact_message():
    cli, _ = make_cli(
        click.option("--json", is_flag=True, conflicts_with="table"),
        click.option("--table", is_flag=True),
    )
    with pytest.raises(click.OptionConstraintError) as e:
        cli.main(["--json", "--table"], standalone_mode=False)
    assert e.value.message == "Option '--json' cannot be used together with '--table'."
    r = CliRunner().invoke(cli, ["--json", "--table"])
    assert r.output.endswith(
        "Error: Option '--json' cannot be used together with '--table'.\n"
    )


def test_r13_conflicts_joined_with_comma_space():
    @click.command()
    @click.option("--a", help="Alpha.", conflicts_with=["g", "d"])
    @click.option("--g")
    @click.option("--d")
    def cli(a, g, d):
        pass

    r = CliRunner().invoke(cli, ["--help"])
    normalized = " ".join(r.output.split())
    assert "[conflicts with: --g, --d]" in normalized


def test_r13_hidden_or_unknown_first_does_not_hide_later_names():
    @click.command()
    @click.option("--a", requires=["hid", "nope", "beta"], conflicts_with=["hid2", "g"])
    @click.option("--beta")
    @click.option("--g")
    @click.option("--hid", hidden=True)
    @click.option("--hid2", hidden=True)
    def cli(a, beta, g, hid, hid2):
        pass

    ctx = click.Context(cli)
    a = [p for p in cli.params if p.name == "a"][0]
    extra = a.get_help_extra(ctx)
    assert tuple(extra["requires"]) == ("--beta",)
    assert tuple(extra["conflicts_with"]) == ("--g",)


# ---------------------------------------------------------------- R00


def test_r00_plain_help_record_unchanged():
    @click.command()
    @click.option("--a", help="Alpha.", required=True)
    def cli(a):
        pass

    r = CliRunner().invoke(cli, ["--help"])
    assert r.exit_code == 0
    assert "--a TEXT  Alpha.  [required]" in r.output


def test_r00_extra_argument_error_unchanged():
    @click.command()
    @click.option("--a")
    def cli(a):
        pass

    r = CliRunner().invoke(cli, ["junk"])
    assert r.exit_code == 2
    assert "Got unexpected extra argument (junk)" in r.output


def test_r00_prompt_still_works():
    @click.command()
    @click.option("--name", prompt=True)
    def cli(name):
        click.echo(f"hi {name}")

    r = CliRunner().invoke(cli, [], input="bob\n")
    assert r.exit_code == 0
    assert "hi bob" in r.output


def test_r00_parameter_sources_unchanged():
    seen = {}

    @click.command()
    @click.option("--a")
    @click.option("--b")
    @click.option("--c", default="d")
    @click.pass_context
    def cli(ctx, a, b, c):
        for n in "abc":
            seen[n] = ctx.get_parameter_source(n)

    r = CliRunner().invoke(cli, ["--a", "1"], default_map={"b": "x"})
    assert r.exit_code == 0
    S = click.core.ParameterSource
    assert seen == {"a": S.COMMANDLINE, "b": S.DEFAULT_MAP, "c": S.DEFAULT}


def test_r00_plain_option_info_dict_keys():
    d = click.Option(["--a"]).to_info_dict()
    assert d["name"] == "a"
    assert d["opts"] == ["--a"]
    assert d["param_type_name"] == "option"


def test_r00_bad_option_usage_exit_code():
    e = click.BadOptionUsage("--a", "oops")
    assert e.exit_code == 2
    assert e.option_name == "--a"
    assert e.message == "oops"
