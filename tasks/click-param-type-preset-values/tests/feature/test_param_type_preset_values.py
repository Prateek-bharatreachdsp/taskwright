import enum

import pytest
from click.testing import CliRunner

import click


def build(decls, cmd_kwargs=None, **opt_kwargs):
    """Single-option command that records value and source name."""
    seen = {}

    @click.command(**(cmd_kwargs or {}))
    @click.option(*decls, **opt_kwargs)
    def cli(**kw):
        name = next(iter(kw))
        seen["value"] = kw[name]
        seen["source"] = click.get_current_context().get_parameter_source(name).name

    return cli, seen


def level_type():
    return click.Choice(["low", "high"], preset="low")


class Color(enum.Enum):
    RED = 1
    BLUE = 2


def test_r01_float_range_open_clamp_typeerror_before_preset():
    with pytest.raises(TypeError) as ei:
        click.FloatRange(0, 1, min_open=True, clamp=True, preset=5)
    assert str(ei.value) == "Clamping is not supported for open bounds."


def test_r01_float_range_open_clamp_typeerror_not_runtimeerror():
    with pytest.raises(TypeError) as ei:
        click.FloatRange(0, 1, min_open=True, clamp=True, preset=-1)
    assert str(ei.value) == "Clamping is not supported for open bounds."


def test_r07_argument_multiple_typeerror_message():
    with pytest.raises(TypeError) as ei:
        click.Argument(["x"], multiple=True)
    assert str(ei.value) == "__init__() got an unexpected keyword argument 'multiple'."


def test_r07_argument_nargs_zero_not_required():
    assert click.Argument(["x"], nargs=0).required is False


def test_r01_invalid_preset_message_exact():
    with pytest.raises(ValueError) as ei:
        click.IntRange(0, 10, preset=20)
    assert str(ei.value) == "Invalid preset: 20 is not in the range 0<=x<=10."
    with pytest.raises(ValueError) as ei:
        click.Choice(["a", "b"], preset="c")
    assert str(ei.value) == "Invalid preset: 'c' is not one of 'a', 'b'."
    assert isinstance(ei.value.__cause__, click.BadParameter)


# ---------------------------------------------------------------- R1


def test_r01_choice_case_insensitive_returns_original():
    t = click.Choice(["Low", "High"], case_sensitive=False, preset="low")
    assert t.preset == "Low"


def test_r01_choice_enum_name_matching():
    t = click.Choice(Color, preset="RED")
    assert t.preset is Color.RED


def test_r01_range_clamp():
    assert click.IntRange(0, 10, clamp=True, preset=20).preset == 10
    assert click.FloatRange(0, 1, clamp=True, preset=5).preset == 1.0


def test_r01_int_range_lossy_conversion():
    assert click.IntRange(preset=4.7).preset == 4


def test_r01_invalid_int_preset_message():
    with pytest.raises(ValueError) as ei:
        click.IntRange(0, 10, preset=20)
    assert str(ei.value) == "Invalid preset: 20 is not in the range 0<=x<=10."
    assert isinstance(ei.value.__cause__, click.BadParameter)


def test_r01_invalid_choice_preset_message():
    with pytest.raises(ValueError) as ei:
        click.Choice(["a", "b"], preset="c")
    assert str(ei.value) == "Invalid preset: 'c' is not one of 'a', 'b'."


def test_r01_invalid_float_preset():
    with pytest.raises(ValueError, match="Invalid preset"):
        click.FloatRange(0, 1, preset=2)


def test_r01_float_open_clamp_typeerror_first():
    with pytest.raises(TypeError, match="Clamping is not supported for open bounds."):
        click.FloatRange(0, 1, min_open=True, clamp=True, preset=5)


def test_r01_other_exceptions_propagate():
    with pytest.raises(TypeError):
        click.IntRange(0, 10, preset=object())


def test_r01_no_preset_is_none():
    assert click.Choice(["a"]).preset is None
    assert click.IntRange(0, 3).preset is None
    assert click.FloatRange(0, 3).preset is None
    assert click.INT.preset is None
    assert click.STRING.preset is None


# ---------------------------------------------------------------- R2


def test_r02_preset_when_nothing_given():
    cli, seen = build(["--level"], type=level_type(), envvar="LVL")
    r = CliRunner().invoke(cli, [])
    assert r.exit_code == 0
    assert seen == {"value": "low", "source": "TYPE_PRESET"}


def test_r02_envvar_beats_preset():
    cli, seen = build(["--level"], type=level_type(), envvar="LVL")
    CliRunner().invoke(cli, [], env={"LVL": "high"})
    assert seen == {"value": "high", "source": "ENVIRONMENT"}


def test_r02_auto_envvar_beats_preset():
    cli, seen = build(["--level"], type=level_type())
    CliRunner().invoke(cli, [], auto_envvar_prefix="APP", env={"APP_LEVEL": "high"})
    assert seen == {"value": "high", "source": "ENVIRONMENT"}


def test_r02_commandline_beats_preset():
    cli, seen = build(["--level"], type=level_type(), envvar="LVL")
    CliRunner().invoke(cli, ["--level", "high"], env={"LVL": "low"})
    assert seen == {"value": "high", "source": "COMMANDLINE"}


def test_r02_default_map_beats_preset():
    cli, seen = build(["--level"], type=level_type())
    CliRunner().invoke(cli, [], default_map={"level": "high"})
    assert seen == {"value": "high", "source": "DEFAULT_MAP"}


def test_r02_own_default_beats_preset():
    cli, seen = build(["--level"], type=level_type(), default="high")
    CliRunner().invoke(cli, [])
    assert seen == {"value": "high", "source": "DEFAULT"}


# ---------------------------------------------------------------- R3


def test_r03_default_none_blocks_preset():
    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=4), default=None)
    CliRunner().invoke(cli, [])
    assert seen == {"value": None, "source": "DEFAULT"}


def test_r03_callable_default_none_blocks_preset():
    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=4), default=lambda: None)
    CliRunner().invoke(cli, [])
    assert seen == {"value": None, "source": "DEFAULT"}


def test_r03_default_map_none_blocks_preset():
    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=4))
    CliRunner().invoke(cli, [], default_map={"n": None})
    assert seen == {"value": None, "source": "DEFAULT_MAP"}


def test_r03_empty_env_ignored():
    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=4), envvar="NN")
    CliRunner().invoke(cli, [], env={"NN": ""})
    assert seen == {"value": 4, "source": "TYPE_PRESET"}


# ---------------------------------------------------------------- R4


def test_r04_callback_receives_converted_value_and_source():
    def cb(ctx, p, v):
        return (v, ctx.get_parameter_source(p.name).name)

    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=4), callback=cb)
    CliRunner().invoke(cli, [])
    assert seen["value"] == (4, "TYPE_PRESET")


def test_r04_conversion_applied_at_invocation():
    cli, seen = build(["--n"], type=click.FloatRange(0, 9, preset=4))
    CliRunner().invoke(cli, [])
    assert seen["value"] == 4.0
    assert isinstance(seen["value"], float)


def test_r04_enum_choice_preset_converted():
    cli, seen = build(["--c"], type=click.Choice(Color, preset="BLUE"))
    CliRunner().invoke(cli, [])
    assert seen == {"value": Color.BLUE, "source": "TYPE_PRESET"}


# ---------------------------------------------------------------- R5


@pytest.mark.parametrize("preset", [0, 4])
def test_r05_required_satisfied(preset):
    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=preset), required=True)
    r = CliRunner().invoke(cli, [])
    assert r.exit_code == 0
    assert seen["value"] == preset


def test_r05_required_without_preset_still_fails():
    cli, _ = build(["--n"], type=click.IntRange(0, 9), required=True)
    assert CliRunner().invoke(cli, []).exit_code == 2


# ---------------------------------------------------------------- R6


def test_r06_prompt_shows_preset_and_accepts_empty():
    cli, seen = build(["--level"], type=level_type(), prompt=True)
    r = CliRunner().invoke(cli, input="\n")
    assert r.output.startswith("Level (low, high) [low]: ")
    assert seen == {"value": "low", "source": "PROMPT"}


def test_r06_show_choices_false():
    cli, _ = build(["--level"], type=level_type(), prompt=True, show_choices=False)
    r = CliRunner().invoke(cli, input="\n")
    assert r.output.startswith("Level [low]: ")


def test_r06_show_default_false_hides_brackets():
    cli, seen = build(["--level"], type=level_type(), prompt=True, show_default=False)
    r = CliRunner().invoke(cli, input="\n")
    assert "[low]" not in r.output
    assert seen["value"] == "low"


def test_r06_string_show_default():
    cli, _ = build(["--level"], type=level_type(), prompt=True, show_default="custom")
    r = CliRunner().invoke(cli, input="\n")
    assert "[(custom)]" in r.output


def test_r06_own_default_wins_as_prompt_default():
    cli, seen = build(["--level"], type=level_type(), prompt=True, default="high")
    r = CliRunner().invoke(cli, input="\n")
    assert r.output.startswith("Level (low, high) [high]: ")
    assert seen["value"] == "high"


def test_r06_default_none_gives_no_prompt_default():
    cli, _ = build(["--level"], type=level_type(), prompt=True, default=None)
    r = CliRunner().invoke(cli, input="\n")
    assert "[low]" not in r.output
    assert r.exit_code == 1


def test_r06_default_map_wins_as_prompt_default():
    cli, seen = build(["--level"], type=level_type(), prompt=True)
    CliRunner().invoke(cli, input="\n", default_map={"level": "high"})
    assert seen["value"] == "high"


def test_r06_typed_input_overrides():
    cli, seen = build(["--level"], type=level_type(), prompt=True)
    CliRunner().invoke(cli, input="high\n")
    assert seen == {"value": "high", "source": "PROMPT"}


def test_r06_prompt_required_false_skips_prompt():
    cli, seen = build(["--level"], type=level_type(), prompt=True, prompt_required=False)
    r = CliRunner().invoke(cli, [])
    assert r.exit_code == 0
    assert "Level" not in r.output
    assert seen == {"value": "low", "source": "TYPE_PRESET"}


def test_r06_int_prompt_value_converted():
    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=4), prompt=True)
    r = CliRunner().invoke(cli, input="\n")
    assert "[4]" in r.output
    assert seen == {"value": 4, "source": "PROMPT"}


# ---------------------------------------------------------------- R7


def argcli(**kw):
    seen = {}

    @click.command()
    @click.argument("level", **kw)
    def cli(level):
        seen["value"] = level

    return cli, seen


def test_r07_int_argument_optional_usage_and_value():
    cli, seen = argcli(type=click.IntRange(0, 9, preset=4))
    r = CliRunner().invoke(cli, ["--help"])
    assert "Usage: cli [OPTIONS] [LEVEL]" in r.output
    CliRunner().invoke(cli, [])
    assert seen["value"] == 4


def test_r07_choice_argument_optional_usage():
    cli, seen = argcli(type=click.Choice(["low", "high"], preset="low"))
    r = CliRunner().invoke(cli, ["--help"])
    assert "Usage: cli [OPTIONS] [low|high]" in r.output
    CliRunner().invoke(cli, [])
    assert seen["value"] == "low"


def test_r07_explicit_required_kept():
    cli, seen = argcli(type=click.IntRange(0, 9, preset=4), required=True)
    r = CliRunner().invoke(cli, ["--help"])
    assert "Usage: cli [OPTIONS] LEVEL\n" in r.output
    r = CliRunner().invoke(cli, [])
    assert r.exit_code == 0
    assert seen["value"] == 4


def test_r07_explicit_required_choice_metavar():
    cli, _ = argcli(type=click.Choice(["low", "high"], preset="low"), required=True)
    r = CliRunner().invoke(cli, ["--help"])
    assert "Usage: cli [OPTIONS] {low|high}" in r.output


def test_r07_own_default_keeps_autodetection():
    cli, seen = argcli(type=click.IntRange(0, 9, preset=4), default=2)
    CliRunner().invoke(cli, [])
    assert seen["value"] == 2


def test_r07_given_value_wins():
    cli, seen = argcli(type=click.IntRange(0, 9, preset=4))
    CliRunner().invoke(cli, ["7"])
    assert seen["value"] == 7


def test_r07_no_preset_argument_still_required():
    cli, _ = argcli(type=click.IntRange(0, 9))
    assert CliRunner().invoke(cli, []).exit_code == 2


# ---------------------------------------------------------------- R8

MSG = "A type preset cannot be used with multiple, nargs other than 1, flags or counters."


def preset_int():
    return click.IntRange(0, 9, preset=4)


@pytest.mark.parametrize(
    "kw",
    [
        {"multiple": True},
        {"count": True},
        {"nargs": 2},
        {"is_flag": True},
        {"flag_value": "x"},
    ],
)
def test_r08_option_forbidden(kw):
    with pytest.raises(TypeError) as ei:
        click.Option(["--n"], type=preset_int(), **kw)
    assert str(ei.value) == MSG


def test_r08_option_secondary_names_flag():
    with pytest.raises(TypeError) as ei:
        click.Option(["--n/--no-n"], type=preset_int())
    assert str(ei.value) == MSG


def test_r08_option_raised_before_validate():
    with pytest.raises(TypeError) as ei:
        click.Option(["--n"], type=preset_int(), is_flag=True, multiple=True)
    assert str(ei.value) == MSG


def test_r08_no_preset_unaffected():
    click.Option(["--n"], type=click.IntRange(0, 9), multiple=True)
    click.Option(["--n"], type=click.IntRange(0, 9), count=True)
    click.Option(["--n"], type=click.IntRange(0, 9), nargs=2)
    click.Argument(["n"], type=click.IntRange(0, 9), nargs=-1)


@pytest.mark.parametrize("nargs", [-1, 2])
def test_r08_argument_nargs(nargs):
    with pytest.raises(TypeError) as ei:
        click.Argument(["n"], type=preset_int(), nargs=nargs)
    assert str(ei.value) == MSG


def test_r08_argument_nargs_none_ok():
    click.Argument(["n"], type=preset_int(), nargs=None)
    click.Argument(["n"], type=preset_int(), nargs=1)


def test_r08_argument_multiple_still_typeerror():
    with pytest.raises(TypeError):
        click.Argument(["n"], type=preset_int(), multiple=True)


# ---------------------------------------------------------------- R9


def ctx():
    return click.Context(click.Command("x"))


def test_r09_help_extra_with_range():
    opt = click.Option(["--n"], type=click.IntRange(0, 10, preset=3), show_default=True)
    assert opt.get_help_extra(ctx()) == {"default": "3", "range": "0<=x<=10"}


def test_r09_empty_string_preset():
    opt = click.Option(["--s"], type=click.Choice(["", "x"], preset=""), show_default=True)
    assert opt.get_help_extra(ctx())["default"] == '""'


def test_r09_enum_preset_shows_name():
    opt = click.Option(["--c"], type=click.Choice(Color, preset="BLUE"), show_default=True)
    assert opt.get_help_extra(ctx())["default"] == "BLUE"


def test_r09_not_shown_without_show_default():
    opt = click.Option(["--n"], type=click.IntRange(0, 10, preset=3))
    assert "default" not in opt.get_help_extra(ctx())


def test_r09_show_default_false_overrides_context():
    c = click.Context(click.Command("x"), show_default=True)
    opt = click.Option(["--n"], type=click.IntRange(0, 10, preset=3), show_default=False)
    assert "default" not in opt.get_help_extra(c)


def test_r09_context_show_default():
    c = click.Context(click.Command("x"), show_default=True)
    opt = click.Option(["--n"], type=click.IntRange(0, 10, preset=3))
    assert opt.get_help_extra(c)["default"] == "3"


def test_r09_string_show_default():
    opt = click.Option(
        ["--n"], type=click.IntRange(0, 10, preset=3), show_default="three"
    )
    assert opt.get_help_extra(ctx())["default"] == "(three)"


def test_r09_default_none_suppresses_preset():
    opt = click.Option(
        ["--n"], type=click.IntRange(0, 10, preset=3), default=None, show_default=True
    )
    assert "default" not in opt.get_help_extra(ctx())


def test_r09_default_map_none_suppresses_preset():
    c = click.Context(click.Command("x"), default_map={"n": None})
    opt = click.Option(["--n"], type=click.IntRange(0, 10, preset=3), show_default=True)
    assert "default" not in opt.get_help_extra(c)


def test_r09_own_default_shown_instead():
    opt = click.Option(
        ["--n"], type=click.IntRange(0, 10, preset=3), default=5, show_default=True
    )
    assert opt.get_help_extra(ctx())["default"] == "5"


# ---------------------------------------------------------------- R10


def test_r10_help_line_exact():
    @click.command()
    @click.option(
        "--n", type=click.IntRange(0, 10, preset=3), show_default=True, help="Verbosity."
    )
    def cli(n):
        pass

    r = CliRunner().invoke(cli, ["--help"])
    assert "  --n INTEGER RANGE  Verbosity.  [default: 3; 0<=x<=10]" in r.output


# ---------------------------------------------------------------- R11


def test_r11_deprecated_silent_for_preset():
    cli, seen = build(["--n"], type=click.IntRange(0, 9, preset=4), deprecated=True)
    r = CliRunner().invoke(cli, [])
    assert "DeprecationWarning" not in r.output
    assert seen["value"] == 4


def test_r11_deprecated_warns_when_given():
    cli, _ = build(["--n"], type=click.IntRange(0, 9, preset=4), deprecated=True)
    r = CliRunner().invoke(cli, ["--n", "3"])
    assert "DeprecationWarning" in r.output


# ---------------------------------------------------------------- R12


def test_r12_invalid_commandline():
    cli, _ = build(["--level"], type=level_type())
    r = CliRunner().invoke(cli, ["--level", "x"])
    assert r.exit_code == 2
    assert "Error: Invalid value for '--level': 'x' is not one of 'low', 'high'." in r.output


def test_r12_invalid_env():
    cli, _ = build(["--level"], type=level_type(), envvar="LVL")
    r = CliRunner().invoke(cli, [], env={"LVL": "x"})
    assert r.exit_code == 2
    assert "'x' is not one of 'low', 'high'." in r.output


# ---------------------------------------------------------------- R13


def test_r13_chained_invocations():
    sources = []

    @click.group(chain=True)
    def cli():
        pass

    @cli.command()
    @click.option("--n", type=click.IntRange(0, 9, preset=4))
    def run(n):
        sources.append(click.get_current_context().get_parameter_source("n").name)
        click.echo(n)

    r = CliRunner().invoke(cli, ["run", "--n", "7", "run"])
    assert r.output == "7\n4\n"
    assert sources == ["COMMANDLINE", "TYPE_PRESET"]


def test_r13_shared_type_and_preset_unchanged():
    t = click.IntRange(0, 9, preset=4)
    a, sa = build(["--a"], type=t)
    b, sb = build(["--b"], type=t, default=2)
    CliRunner().invoke(a, ["--a", "8"])
    CliRunner().invoke(b, [])
    CliRunner().invoke(a, [])
    assert sa == {"value": 4, "source": "TYPE_PRESET"}
    assert sb == {"value": 2, "source": "DEFAULT"}
    assert t.preset == 4


# ---------------------------------------------------------------- R14


def test_r14_info_dict_includes_preset():
    assert click.IntRange(0, 9, preset=4).to_info_dict()["preset"] == 4
    assert click.FloatRange(0, 9, preset=4).to_info_dict()["preset"] == 4.0
    assert click.Choice(["a", "b"], preset="a").to_info_dict()["preset"] == "a"


def test_r14_clamped_preset_in_info_dict():
    assert click.IntRange(0, 9, clamp=True, preset=20).to_info_dict()["preset"] == 9


def test_r14_enum_preset_is_same_object():
    t = click.Choice(Color, preset="RED")
    assert t.to_info_dict()["preset"] is Color.RED


def test_r14_absent_without_preset():
    assert "preset" not in click.IntRange(0, 9).to_info_dict()
    assert "preset" not in click.FloatRange(0, 9).to_info_dict()
    assert "preset" not in click.Choice(["a"]).to_info_dict()


def test_r14_param_info_dict_type_and_default():
    opt = click.Option(["--n"], type=click.IntRange(0, 9, preset=4))
    info = opt.to_info_dict()
    assert info["type"]["preset"] == 4
    assert info["default"] is None
    arg = click.Argument(["n"], type=click.IntRange(0, 9, preset=4))
    assert arg.to_info_dict()["type"]["preset"] == 4


def test_r14_base_type_unchanged():
    class Custom(click.ParamType):
        name = "custom"

        def convert(self, value, param, ctx):
            return value

    c = Custom()
    c.preset = 5
    assert "preset" not in c.to_info_dict()
    assert click.ParamType.preset is None


# ---------------------------------------------------------------- R15


def test_r15_invoke_does_not_use_preset():
    @click.command()
    @click.option("--n", type=click.IntRange(0, 9, preset=4))
    def sub(n):
        click.echo(repr(n))

    @click.command()
    @click.pass_context
    def main(ctx):
        ctx.invoke(sub)

    assert CliRunner().invoke(main, []).output == "None\n"
    assert CliRunner().invoke(sub, []).output == "4\n"


def test_r15_get_default_never_returns_preset():
    opt = click.Option(["--n"], type=click.IntRange(0, 9, preset=4))
    from click.core import UNSET

    assert opt.get_default(ctx()) is UNSET


# ---------------------------------------------------------------- R16


def switch_cli(first_has_preset, second_default=None):
    seen = {}
    preset_opt = click.option("--level", "level", type=level_type())
    other_kw = {}
    if second_default is not None:
        other_kw["default"] = second_default
    other_opt = click.option("--lvl", "level", **other_kw)
    decos = [preset_opt, other_opt] if first_has_preset else [other_opt, preset_opt]

    def cli(level):
        seen["value"] = level
        seen["source"] = click.get_current_context().get_parameter_source("level").name

    for d in reversed(decos):
        cli = d(cli)
    return click.command()(cli), seen


@pytest.mark.parametrize("first", [True, False])
def test_r16_default_beats_preset(first):
    cli, seen = switch_cli(first, second_default="high")
    CliRunner().invoke(cli, [])
    assert seen == {"value": "high", "source": "DEFAULT"}


@pytest.mark.parametrize("first", [True, False])
def test_r16_unset_does_not_replace_preset(first):
    cli, seen = switch_cli(first)
    CliRunner().invoke(cli, [])
    assert seen == {"value": "low", "source": "TYPE_PRESET"}


def test_r16_commandline_beats_preset():
    cli, seen = switch_cli(True)
    CliRunner().invoke(cli, ["--lvl", "high"])
    assert seen == {"value": "high", "source": "COMMANDLINE"}


# ---------------------------------------------------------------- source enum


def test_r16_type_preset_ordering():
    PS = click.core.ParameterSource
    assert PS.TYPE_PRESET > PS.DEFAULT
    assert PS.TYPE_PRESET >= PS.DEFAULT_MAP
    assert PS.TYPE_PRESET.name == "TYPE_PRESET"


# ---------------------------------------------------------------- R00


def test_r00_parameter_source_values():
    PS = click.core.ParameterSource
    assert [PS.PROMPT, PS.COMMANDLINE, PS.ENVIRONMENT, PS.DEFAULT_MAP, PS.DEFAULT] == sorted(
        [PS.DEFAULT, PS.PROMPT, PS.ENVIRONMENT, PS.COMMANDLINE, PS.DEFAULT_MAP]
    )
    assert PS.PROMPT == 1
    assert PS.DEFAULT == 5


def test_r00_choice_and_range_without_preset_info_dict():
    assert click.Choice(["a", "b"]).to_info_dict() == {
        "param_type": "Choice",
        "name": "choice",
        "choices": ("a", "b"),
        "case_sensitive": True,
    }


def test_r00_default_still_works_and_reports_default():
    cli, seen = build(["--n"], type=click.IntRange(0, 9), default=3)
    CliRunner().invoke(cli, [])
    assert seen == {"value": 3, "source": "DEFAULT"}


def test_r00_no_default_gives_none():
    cli, seen = build(["--n"], type=click.IntRange(0, 9))
    CliRunner().invoke(cli, [])
    assert seen == {"value": None, "source": "DEFAULT"}


def test_r00_argument_without_default_required():
    @click.command()
    @click.argument("name")
    def cli(name):
        pass

    r = CliRunner().invoke(cli, [])
    assert r.exit_code == 2
    assert "Missing argument 'NAME'" in r.output


def test_r00_invalid_range_value_error():
    cli, _ = build(["--n"], type=click.IntRange(0, 9))
    r = CliRunner().invoke(cli, ["--n", "20"])
    assert r.exit_code == 2
    assert "20 is not in the range 0<=x<=9." in r.output
