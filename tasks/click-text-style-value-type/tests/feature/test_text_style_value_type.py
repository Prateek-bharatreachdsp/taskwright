import copy
import re

import pytest

import click
from click.testing import CliRunner

COLOR_NAMES = [
    "black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
    "reset", "bright_black", "bright_red", "bright_green", "bright_yellow",
    "bright_blue", "bright_magenta", "bright_cyan", "bright_white",
]  # fmt: skip

ATTRS = [
    "bold", "dim", "underline", "overline",
    "italic", "blink", "reverse", "strikethrough",
]  # fmt: skip


# ---------------------------------------------------------------- R1


def test_r01_list_normalised_to_tuple_and_equality():
    s = click.TextStyle(fg=[255, 0, 0], bold=True)
    assert s.fg == (255, 0, 0) and type(s.fg) is tuple
    assert s == click.TextStyle(fg=(255, 0, 0), bold=True)
    assert hash(s) == hash(click.TextStyle(bold=True, fg=(255, 0, 0)))


def test_r01_all_color_names_accepted():
    for name in COLOR_NAMES:
        assert click.TextStyle(fg=name).fg == name
        assert click.TextStyle(bg=name).bg == name


def test_r01_str_and_int_subclasses_normalised():
    class S(str):
        pass

    class I(int):  # noqa: E742
        pass

    s = click.TextStyle(fg=S("red"), bg=I(7))
    assert type(s.fg) is str and s.fg == "red"
    assert type(s.bg) is int and s.bg == 7
    t = click.TextStyle(fg=(I(1), I(2), I(3)))
    assert t.fg == (1, 2, 3)
    assert all(type(x) is int for x in t.fg)


def test_r01_int_bounds():
    assert click.TextStyle(fg=0).fg == 0
    assert click.TextStyle(fg=255).fg == 255
    with pytest.raises(ValueError, match=re.escape("Unknown color 256")):
        click.TextStyle(fg=256)
    with pytest.raises(ValueError):
        click.TextStyle(bg=-1)


def test_r01_invalid_colors_raise_value_error():
    with pytest.raises(ValueError, match=re.escape("Unknown color 'Red'")):
        click.TextStyle(fg="Red")
    with pytest.raises(ValueError, match=re.escape("Unknown color (1, 2)")):
        click.TextStyle(fg=(1, 2))
    for bad in [True, (True, 0, 0), (1, 2, 256), (1, 2, "3"), (1, 2, 3, 4), [1.0, 2, 3]]:
        with pytest.raises(ValueError):
            click.TextStyle(fg=bad)
        with pytest.raises(ValueError):
            click.TextStyle(bg=bad)


def test_r01_attribute_fields_require_bool_or_none():
    for name in ATTRS:
        assert getattr(click.TextStyle(**{name: True}), name) is True
        assert getattr(click.TextStyle(**{name: False}), name) is False
        assert getattr(click.TextStyle(), name) is None
        for bad in (0, 1, "yes"):
            with pytest.raises(TypeError):
                click.TextStyle(**{name: bad})


def test_r01_immutable():
    s = click.TextStyle(fg="red", bold=True)
    with pytest.raises(AttributeError):
        s.bold = False
    with pytest.raises(AttributeError):
        s.extra = 1
    with pytest.raises(AttributeError):
        del s.bold
    with pytest.raises(AttributeError):
        del s.nothing


def test_r01_copy_and_comparison():
    s = click.TextStyle(fg=(1, 2, 3), bold=True)
    assert copy.copy(s) == s
    assert copy.deepcopy(s) == s
    assert (s == 5) is False
    assert (s != 5) is True
    assert s != click.TextStyle(fg=(1, 2, 3))
    with pytest.raises(TypeError):
        s < s  # noqa: B015


def test_r01_keyword_only():
    with pytest.raises(TypeError):
        click.TextStyle("red")


# ---------------------------------------------------------------- R2


def test_r02_parse_example():
    s = click.TextStyle.parse("  FG:Bright_Red  bg:#FFaa00 Bold no-italic")
    assert s == click.TextStyle(
        fg="bright_red", bg=(255, 170, 0), bold=True, italic=False
    )


def test_r02_parse_ints_and_empty():
    assert click.TextStyle.parse("fg:007").fg == 7
    assert click.TextStyle.parse("bg:255").bg == 255
    assert type(click.TextStyle.parse("fg:12").fg) is int
    assert click.TextStyle.parse("") == click.TextStyle()
    assert click.TextStyle.parse(" \t\n ") == click.TextStyle()


def test_r02_parse_all_attributes():
    for name in ATTRS:
        assert click.TextStyle.parse(name) == click.TextStyle(**{name: True})
        assert click.TextStyle.parse("NO-" + name.upper()) == click.TextStyle(
            **{name: False}
        )


def test_r02_any_whitespace_separates():
    s = click.TextStyle.parse("bold\tdim\nfg:red")
    assert s == click.TextStyle(bold=True, dim=True, fg="red")


# ---------------------------------------------------------------- R3


def test_r03_error_messages():
    cases = [
        ("fg:Pink", "Unknown color 'Pink'."),
        ("fg:300", "Unknown color '300'."),
        ("bg:", "Unknown color ''."),
        ("fg:-1", "Unknown color '-1'."),
        ("fg:+5", "Unknown color '+5'."),
        ("bg:#12345", "Unknown color '#12345'."),
        ("bg:#12345g", "Unknown color '#12345g'."),
        ("Blod fg:nope", "Unknown style token 'Blod'."),
        ("bold dim no-bold", "Style field 'bold' is set more than once."),
        ("fg:red fg:pink", "Unknown color 'pink'."),
        ("fg:red fg:", "Unknown color ''."),
        ("fg:red FG:blue", "Style field 'fg' is set more than once."),
        ("fg:red fg:blue", "Style field 'fg' is set more than once."),
        ("bg:1 bg:1", "Style field 'bg' is set more than once."),
    ]
    for spec, msg in cases:
        with pytest.raises(ValueError, match=re.escape(msg)):
            click.TextStyle.parse(spec)


def test_r03_first_bad_token_wins():
    with pytest.raises(ValueError, match=re.escape("Unknown color 'pink'.")):
        click.TextStyle.parse("fg:pink xx")
    with pytest.raises(
        ValueError,
        match=re.escape("Style field 'bold' is set more than once."),
    ):
        click.TextStyle.parse("bold bold fg:zz")


# ---------------------------------------------------------------- R4


def test_r04_canonical_str():
    s = click.TextStyle(italic=False, bg=12, fg=(10, 11, 255), bold=True)
    assert str(s) == "fg:#0a0bff bg:12 bold no-italic"
    assert str(click.TextStyle()) == ""
    assert str(click.TextStyle.parse("fg:007")) == "fg:7"
    full = click.TextStyle.parse(
        "strikethrough reverse blink italic overline underline dim bold bg:red fg:blue"
    )
    assert str(full) == (
        "fg:blue bg:red bold dim underline overline italic blink reverse strikethrough"
    )


def test_r04_roundtrip_repr_kwargs():
    s = click.TextStyle(italic=False, bg=12, fg=(10, 11, 255), bold=True)
    assert click.TextStyle.parse(str(s)) == s
    assert s.to_kwargs() == {
        "fg": (10, 11, 255),
        "bg": 12,
        "bold": True,
        "italic": False,
    }
    assert click.TextStyle(**s.to_kwargs()) == s
    assert repr(click.TextStyle(dim=True)) == "TextStyle('dim')"
    assert click.TextStyle().to_kwargs() == {}


def test_r04_to_kwargs_returns_new_dict():
    s = click.TextStyle(bold=True)
    d = s.to_kwargs()
    d["dim"] = True
    assert s.to_kwargs() == {"bold": True}


def test_r04_merge():
    a = click.TextStyle.parse("fg:red bold")
    b = click.TextStyle.parse("no-bold underline")
    assert a.merge(b) == click.TextStyle.parse("fg:red no-bold underline")
    assert a == click.TextStyle.parse("fg:red bold")
    assert b == click.TextStyle.parse("no-bold underline")
    assert a.merge(click.TextStyle()) == a


# ---------------------------------------------------------------- R5


def test_r05_text_style_override_rules():
    assert click.style(
        "x", text_style="fg:red bold", bold=False, underline=None
    ) == click.style("x", fg="red", bold=False)


def test_r05_text_style_instance_and_apply():
    ts = click.TextStyle(fg="green", dim=True)
    assert click.style("x", text_style=ts) == click.style("x", fg="green", dim=True)
    assert click.style("x", text_style=ts, fg="blue") == click.style(
        "x", fg="blue", dim=True
    )
    assert click.TextStyle.parse("dim").apply("y", reset=False) == click.style(
        "y", dim=True, reset=False
    )
    assert ts.apply(5) == click.style(5, fg="green", dim=True)


def test_r05_errors():
    with pytest.raises(TypeError):
        click.style("x", text_style=5)
    with pytest.raises(ValueError):
        click.style("x", text_style="fg:pink")


def test_r05_secho_forwards():
    @click.command()
    def cli():
        click.secho("x", text_style="fg:red bold")

    r = CliRunner().invoke(cli, color=True)
    assert r.output == click.style("x", fg="red", bold=True) + "\n"


# ---------------------------------------------------------------- R6


def test_r06_base_handling():
    b = click.TextStyle(bold=True)
    assert click.TextStyleParamType(base=b).base is b
    assert click.TextStyleParamType().base == click.TextStyle()
    assert click.TextStyleParamType().name == "style"
    T = click.TextStyleParamType(base="bold fg:blue")
    assert T.base == click.TextStyle.parse("fg:blue bold")


def test_r06_base_errors():
    with pytest.raises(TypeError):
        click.TextStyleParamType(base=5)
    with pytest.raises(ValueError):
        click.TextStyleParamType(base="fg:pink")


def test_r06_convert_merges_base():
    T = click.TextStyleParamType(base="bold fg:blue")
    assert T.convert("fg:red", None, None) == click.TextStyle(fg="red", bold=True)
    assert T.convert(click.TextStyle(bold=False), None, None) == click.TextStyle(
        fg="blue", bold=False
    )
    assert T.base == click.TextStyle.parse("fg:blue bold")


def test_r06_metavar_in_help():
    @click.command()
    @click.option("--color", type=click.TextStyleParamType())
    def cli(color):
        pass

    assert "--color STYLE" in CliRunner().invoke(cli, ["--help"]).output


# ---------------------------------------------------------------- R7


def test_r07_cli_error_message():
    @click.command()
    @click.option("--color", type=click.TextStyleParamType())
    def cli(color):
        pass

    r = CliRunner().invoke(cli, ["--color", "fg:pink"])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--color': 'fg:pink' is not a valid style: "
        "Unknown color 'pink'." in r.output
    )


def test_r07_non_str_value_message():
    with pytest.raises(
        click.BadParameter,
        match=re.escape("5 is not a valid style: expected a string or TextStyle."),
    ):
        click.TextStyleParamType().convert(5, None, None)


def test_r07_envvar_and_default_errors():
    @click.command()
    @click.option("--c", envvar="CS", type=click.TextStyleParamType())
    def cli(c):
        pass

    r = CliRunner().invoke(cli, env={"CS": "bogus"})
    assert r.exit_code == 2
    assert "'bogus' is not a valid style: Unknown style token 'bogus'." in r.output

    r = CliRunner().invoke(cli, default_map={"c": "fg:nope"})
    assert r.exit_code == 2
    assert "'fg:nope' is not a valid style: Unknown color 'nope'." in r.output


# ---------------------------------------------------------------- R8


def _multi_cli(required=False):
    @click.command()
    @click.option(
        "--s",
        multiple=True,
        required=required,
        envvar="STYLES",
        type=click.TextStyleParamType(base="italic"),
    )
    def cli(s):
        click.echo(repr(s) if not s else " | ".join(map(str, s)))

    return cli


def test_r08_envvar_split_on_commas():
    r = CliRunner().invoke(_multi_cli(), env={"STYLES": "fg:red bold, ,bg:blue,"})
    assert r.output == "fg:red bold italic | bg:blue italic\n"


def test_r08_envvar_no_pieces():
    r = CliRunner().invoke(_multi_cli(), env={"STYLES": ","})
    assert r.output == "()\n"
    r = CliRunner().invoke(_multi_cli(required=True), env={"STYLES": ","})
    assert r.exit_code == 2


def test_r08_single_value_envvar_not_split():
    @click.command()
    @click.option("--s", envvar="ST", type=click.TextStyleParamType())
    def cli(s):
        click.echo(str(s))

    r = CliRunner().invoke(cli, env={"ST": "fg:red, bold"})
    assert r.exit_code == 2
    assert "'fg:red, bold' is not a valid style: Unknown color 'red,'." in r.output
    r = CliRunner().invoke(cli, env={"ST": "fg:red bold"})
    assert r.output == "fg:red bold\n"


def test_r08_default_map():
    cli = _multi_cli()
    r = CliRunner().invoke(cli, default_map={"s": "fg:red"})
    assert r.exit_code == 2
    assert "Invalid value for '--s': Value must be an iterable." in r.output
    r = CliRunner().invoke(cli, default_map={"s": ["fg:red", "dim"]})
    assert r.output == "fg:red italic | dim italic\n"


def test_r08_split_envvar_value_direct():
    T = click.TextStyleParamType()
    assert T.split_envvar_value(" a b , ,c,") == ["a b", "c"]


# ---------------------------------------------------------------- R9


def test_r09_absent_values_not_converted():
    @click.command()
    @click.option("--a", type=click.TextStyleParamType(base="bold"))
    @click.option("--m", multiple=True, type=click.TextStyleParamType(base="bold"))
    def cli(a, m):
        click.echo(repr((a, m)))

    assert CliRunner().invoke(cli, []).output == "(None, ())\n"


# ---------------------------------------------------------------- R10


def test_r10_help_canonical_defaults():
    @click.command()
    @click.option(
        "--color",
        type=click.TextStyleParamType(base="bold"),
        default="Underline  FG:Red",
        show_default=True,
    )
    @click.option(
        "--many",
        multiple=True,
        type=click.TextStyleParamType(base="dim"),
        default=["fg:red", "bg:blue"],
        show_default=True,
    )
    @click.option(
        "--bad",
        multiple=True,
        type=click.TextStyleParamType(base="dim"),
        default=["fg:red", "fg:pink"],
        show_default=True,
    )
    @click.option(
        "--plain", type=click.TextStyleParamType(), default="", show_default=True
    )
    @click.option(
        "--odd", type=click.TextStyleParamType(), default="fg:nope", show_default=True
    )
    def cli(color, many, bad, plain, odd):
        pass

    out = CliRunner().invoke(cli, ["--help"]).output
    assert "[default: fg:red bold underline]" in out
    assert "[default: fg:red dim, bg:blue dim]" in out
    assert "[default: fg:red, fg:pink]" in out
    assert '[default: ""]' in out
    assert "[default: fg:nope]" in out


def test_r10_show_default_string_and_dynamic_precedence():
    @click.command()
    @click.option(
        "--a", type=click.TextStyleParamType(), default="bold", show_default="mine"
    )
    @click.option(
        "--b",
        type=click.TextStyleParamType(),
        default=lambda: "bold",
        show_default=True,
    )
    def cli(a, b):
        pass

    out = CliRunner().invoke(cli, ["--help"]).output
    assert "[default: (mine)]" in out
    assert "[default: (dynamic)]" in out


def test_r10_default_map_and_no_show():
    @click.command()
    @click.option("--a", type=click.TextStyleParamType(base="dim"), show_default=True)
    @click.option("--b", type=click.TextStyleParamType(), default="bold")
    def cli(a, b):
        pass

    out = CliRunner().invoke(cli, ["--help"], default_map={"a": "FG:Red"}).output
    assert "[default: fg:red dim]" in out
    assert "default: bold" not in out


def test_r10_textstyle_instance_default():
    @click.command()
    @click.option(
        "--a",
        type=click.TextStyleParamType(base="bold"),
        default=click.TextStyle(fg="red"),
        show_default=True,
    )
    def cli(a):
        pass

    assert "[default: fg:red bold]" in CliRunner().invoke(cli, ["--help"]).output


# ---------------------------------------------------------------- R11


def _prompt_cli(**kw):
    @click.command()
    def cli():
        click.echo(repr(click.prompt("C", **kw)))

    return cli


def test_r11_option_prompt_flow():
    @click.command()
    @click.option(
        "--color",
        prompt="Color",
        type=click.TextStyleParamType(base="dim"),
        default="FG:Green",
    )
    def cli(color):
        click.echo(repr(color))

    r = CliRunner().invoke(cli, input="blod\n\n")
    assert r.output == (
        "Color [fg:green dim]: blod\n"
        "Error: 'blod' is not a valid style: Unknown style token 'blod'.\n"
        "Color [fg:green dim]: \n"
        "TextStyle('fg:green dim')\n"
    )


def test_r11_prompt_previews():
    r = CliRunner().invoke(
        _prompt_cli(
            default=click.TextStyle(fg="green"),
            type=click.TextStyleParamType(base="bold"),
        ),
        input="\n",
    )
    assert r.output.startswith("C [fg:green bold]: ")
    r = CliRunner().invoke(
        _prompt_cli(
            default="FG:Green", type=click.TextStyleParamType(), show_default=False
        ),
        input="\n",
    )
    assert r.output.startswith("C: ")
    r = CliRunner().invoke(
        _prompt_cli(
            default="FG:Green", type=click.TextStyleParamType(), show_default="green"
        ),
        input="\n",
    )
    assert r.output.startswith("C [(green)]: ")


def test_r11_empty_canonical_and_invalid_default():
    r = CliRunner().invoke(
        _prompt_cli(default="", type=click.TextStyleParamType()), input="\n"
    )
    assert r.output.startswith("C []: ")
    r = CliRunner().invoke(
        _prompt_cli(default="fg:nope", type=click.TextStyleParamType()),
        input="\nbold\n",
    )
    assert r.output == (
        "C [fg:nope]: \n"
        "Error: 'fg:nope' is not a valid style: Unknown color 'nope'.\n"
        "C [fg:nope]: bold\n"
        "TextStyle('bold')\n"
    )


def test_r11_hide_input_preview_same():
    r = CliRunner().invoke(
        _prompt_cli(
            default="FG:Green", type=click.TextStyleParamType(), hide_input=True
        ),
        input="\n",
    )
    assert r.output.startswith("C [fg:green]: ")


# ---------------------------------------------------------------- R12


def test_r12_info_dict():
    assert click.TextStyleParamType("BOLD fg:Red").to_info_dict() == {
        "param_type": "TextStyle",
        "name": "style",
        "base": "fg:red bold",
    }
    assert click.TextStyleParamType().to_info_dict()["base"] == ""


def test_r12_subclass_and_context_info():
    class FancyParamType(click.TextStyleParamType):
        pass

    d = FancyParamType("dim").to_info_dict()
    assert d["param_type"] == "Fancy"
    assert d["base"] == "dim"

    @click.command()
    @click.option("--c", type=click.TextStyleParamType("bold"))
    def cli(c):
        pass

    info = click.Context(cli).to_info_dict()
    param = [p for p in info["command"]["params"] if p["name"] == "c"][0]
    assert param["type"] == {
        "param_type": "TextStyle",
        "name": "style",
        "base": "bold",
    }


# ---------------------------------------------------------------- R13


def test_r13_nested_groups_shared_type():
    T = click.TextStyleParamType(base="bold")

    @click.group()
    @click.option("--a", type=T, default=click.TextStyle(fg="red"))
    def g(a):
        click.echo(str(a))

    @g.command()
    @click.option("--b", type=T, default="no-bold")
    def sub(b):
        click.echo(str(b))

    assert CliRunner().invoke(g, ["sub"]).output == "fg:red bold\nno-bold\n"
    assert (
        CliRunner().invoke(g, ["--a", "fg:blue", "sub", "--b", "dim"]).output
        == "fg:blue bold\nbold dim\n"
    )
    assert CliRunner().invoke(g, ["sub"]).output == "fg:red bold\nno-bold\n"
    assert T.base == click.TextStyle(bold=True)


def test_r13_callback_sees_merged_value():
    seen = []

    def cb(ctx, param, value):
        seen.append(value)
        return "replaced"

    @click.command()
    @click.option(
        "--a",
        type=click.TextStyleParamType(base="bold"),
        default=click.TextStyle(fg="red"),
        callback=cb,
    )
    def cli(a):
        click.echo(a)

    r = CliRunner().invoke(cli, [])
    assert seen == [click.TextStyle(fg="red", bold=True)]
    assert r.output == "replaced\n"


def test_r05_text_style_bg_and_every_attr_override():
    assert click.style("x", text_style="bg:blue") == click.style("x", bg="blue")
    assert click.style("x", text_style="bg:blue", bg="red") == click.style(
        "x", bg="red"
    )
    assert click.style("x", text_style="fg:red", fg=None) == click.style(
        "x", fg="red"
    )
    for name in ATTRS:
        only_ts = click.style("x", text_style=name)
        assert only_ts == click.style("x", **{name: True})
        assert click.style("x", text_style="no-" + name) == click.style(
            "x", **{name: False}
        )
        # explicit argument overrides the text_style field
        assert click.style("x", text_style=name, **{name: False}) == click.style(
            "x", **{name: False}
        )
        assert click.style("x", text_style="no-" + name, **{name: True}) == click.style(
            "x", **{name: True}
        )
        # explicit None does not clear
        assert click.style("x", text_style=name, **{name: None}) == only_ts
        # explicit value for another attribute leaves this one alone
        other = "bold" if name != "bold" else "dim"
        assert click.style("x", text_style=name, **{other: True}) == click.style(
            "x", **{name: True, other: True}
        )


def test_r03_exact_duplicate_message():
    with pytest.raises(ValueError) as ei:
        click.TextStyle.parse("bold no-bold")
    assert str(ei.value) == "Style field 'bold' is set more than once."


def test_r02_bad_hex_digit_is_unknown_color():
    for bad in ("#12345X", "#X23456", "#1234X6"):
        with pytest.raises(ValueError) as ei:
            click.TextStyle.parse("fg:" + bad)
        assert str(ei.value) == f"Unknown color {bad!r}."


def test_r07_exact_non_str_message():
    with pytest.raises(click.BadParameter) as ei:
        click.TextStyleParamType().convert(5, None, None)
    assert ei.value.message == "5 is not a valid style: expected a string or TextStyle."


def test_r10_non_multiple_list_default_keeps_existing_rendering():
    @click.command()
    @click.option(
        "--a",
        type=click.TextStyleParamType(base="bold"),
        default=["fg:red", "bg:blue"],
        show_default=True,
    )
    def cli(a):
        pass

    out = CliRunner().invoke(cli, ["--help"]).output
    assert "[default: fg:red, bg:blue]" in out
    assert "bold" not in out


# ---------------------------------------------------------------- R00


def test_r00_style_unchanged():
    assert click.style("x", fg="red", bold=True) == "\x1b[31m\x1b[1mx\x1b[0m"
    assert click.style("x", fg="red", reset=False) == "\x1b[31mx"
    assert click.style("x") == "x\x1b[0m"


def test_r00_style_unknown_color_still_errors():
    with pytest.raises(ValueError):
        click.style("x", fg="nonexistent")


def test_r00_multiple_int_envvar_split_on_whitespace():
    @click.command()
    @click.option("--n", type=int, multiple=True, envvar="NS")
    def cli(n):
        click.echo(repr(n))

    assert CliRunner().invoke(cli, env={"NS": "1 2  3"}).output == "(1, 2, 3)\n"


def test_r00_help_default_display_other_types():
    @click.command()
    @click.option("--a", default="", show_default=True)
    @click.option("--b", default=lambda: 3, show_default=True)
    @click.option("--c", default="x", show_default="custom")
    @click.option("--d", multiple=True, default=["p", "q"], show_default=True)
    def cli(a, b, c, d):
        pass

    out = CliRunner().invoke(cli, ["--help"]).output
    assert '[default: ""]' in out
    assert "[default: (dynamic)]" in out
    assert "[default: (custom)]" in out
    assert "[default: p, q]" in out


def test_r00_prompt_preview_other_types():
    @click.command()
    def cli():
        click.echo(repr(click.prompt("N", default=5, type=int)))

    r = CliRunner().invoke(cli, input="\n")
    assert r.output == "N [5]: \n5\n"


def test_r00_unset_params_none():
    @click.command()
    @click.option("--a")
    @click.option("--m", multiple=True)
    def cli(a, m):
        click.echo(repr((a, m)))

    assert CliRunner().invoke(cli, []).output == "(None, ())\n"
