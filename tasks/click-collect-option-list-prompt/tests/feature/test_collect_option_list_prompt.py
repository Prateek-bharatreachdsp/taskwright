import click
import pytest
from click.testing import CliRunner


def make(*decls, **kwargs):
    @click.command()
    @click.collect_option(*decls, **kwargs)
    def cli(**kw):
        ctx = click.get_current_context()
        name = next(iter(kw))
        click.echo(repr(kw[name]))
        click.echo(f"source={ctx.get_parameter_source(name).name}")

    return cli


def run(cli, args=(), **kw):
    return CliRunner().invoke(cli, list(args), **kw)


def val(result):
    return result.output.split("\n")[-3] if "source=" in result.output else None


def lines(result):
    return result.output.splitlines()


def test_r00_option_multiple_cli_values():
    @click.command()
    @click.option("--tag", multiple=True)
    def cli(tag):
        click.echo(repr(tag))

    r = run(cli, ["--tag", "a", "--tag", "b"])
    assert r.output == "('a', 'b')\n"


def test_r00_password_option_still_works():
    @click.command()
    @click.password_option()
    def cli(password):
        click.echo(password)

    r = run(cli, input="pw\npw\n")
    assert r.exit_code == 0
    assert "pw" in r.output.replace("Password: ", "")


def test_r00_required_multiple_missing():
    @click.command()
    @click.option("--tag", multiple=True, required=True)
    def cli(tag):
        pass

    r = run(cli)
    assert r.exit_code == 2
    assert "Error: Missing option '--tag'." in r.output


def test_r00_confirmation_option_abort():
    @click.command()
    @click.confirmation_option()
    def cli():
        click.echo("ran")

    r = run(cli, input="n\n")
    assert r.exit_code == 1


def test_r01_exported_and_same_object():
    import click.decorators

    assert click.collect_option is click.decorators.collect_option


def test_r01_param_is_multiple_option():
    cli = make("--tag")
    p = cli.params[0]
    assert isinstance(p, click.Option)
    assert p.multiple is True


def test_r01_cli_values_no_prompt():
    r = run(make("--tag"), ["--tag", "a", "--tag", "b"])
    assert r.exit_code == 0
    assert lines(r)[0] == "('a', 'b')"
    assert "Tag 1" not in r.output
    assert lines(r)[1] == "source=COMMANDLINE"


def test_r01_int_type_cli_values():
    r = run(make("--n", type=int), ["--n", "1", "--n", "2"])
    assert lines(r)[0] == "(1, 2)"


@pytest.mark.parametrize(
    "name",
    [
        "prompt",
        "multiple",
        "is_flag",
        "flag_value",
        "count",
        "nargs",
        "confirmation_prompt",
        "hide_input",
        "prompt_required",
        "cls",
    ],
)
def test_r02_forbidden_kwargs(name):
    with pytest.raises(TypeError) as e:
        click.collect_option("--tag", **{name: None})
    assert str(e.value) == f"collect_option() does not accept the '{name}' argument."


def test_r02_false_value_rejected():
    with pytest.raises(TypeError, match="does not accept the 'multiple' argument"):
        click.collect_option("--tag", multiple=False)


def test_r02_first_in_order_reported():
    with pytest.raises(TypeError, match="does not accept the 'prompt' argument"):
        click.collect_option("--tag", cls=None, nargs=2, prompt="x")


def test_r02_before_r3_checks():
    with pytest.raises(TypeError):
        click.collect_option("--tag", min_items=-1, nargs=2)


def test_r03_negative_min():
    with pytest.raises(ValueError) as e:
        click.collect_option("--tag", min_items=-1)
    assert str(e.value) == "'min_items' must not be negative."


def test_r03_max_below_one():
    with pytest.raises(ValueError) as e:
        click.collect_option("--tag", max_items=0)
    assert str(e.value) == "'max_items' must be at least 1."


def test_r03_max_less_than_min():
    with pytest.raises(ValueError) as e:
        click.collect_option("--tag", min_items=3, max_items=2)
    assert str(e.value) == "'max_items' must not be less than 'min_items'."


def test_r03_order_of_checks():
    with pytest.raises(ValueError, match="must not be negative"):
        click.collect_option("--tag", min_items=-1, max_items=0)


def test_r03_valid_boundaries():
    click.collect_option("--tag", min_items=1, max_items=1)
    click.collect_option("--tag", min_items=0, max_items=None)


def test_r04_basic_prompts():
    @click.command()
    @click.collect_option("--tag")
    def cli(tag):
        click.echo(repr(tag))

    r = run(cli, input="a\nb\n\n")
    assert r.output == "Tag 1: a\nTag 2: b\nTag 3: \n('a', 'b')\n"


def test_r04_derived_label():
    r = run(make("--release-tag"), input="a\n\n")
    assert r.output.startswith("Release tag 1: a\nRelease tag 2: \n")


def test_r04_item_prompt_verbatim_and_empty():
    r = run(make("--tag", item_prompt="Item"), input="a\n\n")
    assert r.output.startswith("Item 1: a\nItem 2: \n")
    r = run(make("--tag", item_prompt=""), input="a\n\n")
    assert r.output.startswith(" 1: a\n 2: \n")


def test_r04_choice_listing():
    r = run(
        make("--color", type=click.Choice(["red", "green"])),
        input="red\n\n",
    )
    assert r.output.startswith("Color 1 (red, green): red\n")


def test_r04_default_not_shown():
    r = run(make("--tag", default=["x"]), input="a\n\n")
    assert r.output.startswith("Tag 1: a\n")
    assert "[x]" not in r.output


def test_r04_prompt_order_follows_params():
    @click.command()
    @click.collect_option("--aa")
    @click.collect_option("--bb")
    def cli(aa, bb):
        click.echo(f"{aa!r} {bb!r}")

    r = run(cli, input="1\n\n2\n\n")
    assert r.output == "Aa 1: 1\nAa 2: \nBb 1: 2\nBb 2: \n('1',) ('2',)\n"


def test_r04_resilient_parsing_no_prompt():
    cli = make("--tag")
    ctx = cli.make_context("cli", [], resilient_parsing=True)
    assert ctx.resilient_parsing


def test_r05_whitespace_line_is_entry():
    r = run(make("--tag"), input="  \n\n")
    assert lines(r)[-2] == "('  ',)"


def test_r05_terminator_not_converted_int():
    r = run(make("--tag", type=int), input="1\n\n")
    assert r.output.startswith("Tag 1: 1\nTag 2: \n(1,)\n")
    assert "Error:" not in r.output


def test_r05_terminator_with_choice():
    r = run(make("--c", type=click.Choice(["a", "b"])), input="a\n\n")
    assert "Error:" not in r.output
    assert "('a',)" in r.output


def test_r05_source_prompt_and_empty():
    r = run(make("--tag"), input="\n")
    assert r.exit_code == 0
    assert lines(r)[-2:] == ["()", "source=PROMPT"]
    r = run(make("--tag"), input="a\n\n")
    assert lines(r)[-1] == "source=PROMPT"


def test_r06_invalid_entry_reasked():
    r = run(make("--tag", type=int), input="1\nx\n2\n\n")
    assert (
        "Tag 2: x\nError: 'x' is not a valid integer.\nTag 2: 2\nTag 3: \n"
        in r.output
    )
    assert "(1, 2)" in r.output


def test_r06_convert_called_once_per_entry():
    calls = []

    class T(click.ParamType):
        name = "t"

        def convert(self, value, param, ctx):
            calls.append(value)
            return value

    r = run(make("--tag", type=T()), input="a\nb\n\n")
    assert r.exit_code == 0
    assert calls == ["a", "b"]


def test_r06_cli_value_converted_once():
    calls = []

    class T(click.ParamType):
        name = "t"

        def convert(self, value, param, ctx):
            calls.append(value)
            return value

    run(make("--tag", type=T()), ["--tag", "a", "--tag", "b"])
    assert calls == ["a", "b"]


def test_r07_callable_default_once_and_accepted():
    calls = []

    def d():
        calls.append(1)
        return ["x", "y"]

    r = run(make("--tag", default=d), input="\n")
    assert lines(r)[-2:-1] == ["('x', 'y')"]
    assert lines(r)[-1] == "source=PROMPT"
    assert len(calls) == 1


def test_r07_entered_items_replace_default():
    r = run(make("--tag", default=["x", "y"]), input="z\n\n")
    assert "('z',)" in r.output
    assert "'x'" not in r.output


def test_r07_default_converted_and_default_map():
    r = run(make("--n", type=int, default=["1", "2"]), input="\n")
    assert "(1, 2)" in r.output
    r = run(make("--n", type=int), input="\n", default_map={"n": ["3"]})
    assert "(3,)" in r.output


def test_r07_str_default_fails_like_option():
    r = run(make("--tag", default="abc"), input="\n")
    assert r.exit_code == 2
    assert "Value must be an iterable." in r.output


def test_r08_envvar_no_prompt():
    r = run(make("--tag", envvar="TAGS"), env={"TAGS": "a b"})
    assert "Tag 1:" not in r.output
    assert lines(r)[0] == "('a', 'b')"
    assert lines(r)[1] == "source=ENVIRONMENT"


def test_r08_empty_env_prompts():
    r = run(make("--tag", envvar="TAGS"), env={"TAGS": ""}, input="c\n\n")
    assert "Tag 1: c" in r.output
    assert "('c',)" in r.output


def test_r08_whitespace_env_supplied():
    r = run(make("--tag", envvar="TAGS"), env={"TAGS": " "})
    assert "Tag 1:" not in r.output
    assert lines(r) == ["()", "source=ENVIRONMENT"]


def test_r08_whitespace_env_required_fails():
    r = run(make("--tag", envvar="TAGS", required=True), env={"TAGS": " "})
    assert r.exit_code == 2
    assert "Missing option '--tag'." in r.output


def test_r08_whitespace_env_not_prompted_even_with_input():
    r = run(make("--tag", envvar="TAGS"), env={"TAGS": "  "}, input="a\n\n")
    assert r.exit_code == 0
    assert "Tag 1" not in r.output
    assert lines(r) == ["()", "source=ENVIRONMENT"]


def test_r08_whitespace_env_min_items_got_0():
    r = run(make("--tag", envvar="TAGS", min_items=1), env={"TAGS": " "}, input="a\n\n")
    assert r.exit_code == 2
    assert "Tag 1" not in r.output
    assert "Expected at least 1 item(s), got 0." in r.output


def test_r08_cli_beats_env():
    r = run(make("--tag", envvar="TAGS"), ["--tag", "z"], env={"TAGS": "a b"})
    assert lines(r)[0] == "('z',)"


def test_r08_auto_envvar_prefix():
    r = run(make("--tag"), env={"APP_TAG": "a b"}, auto_envvar_prefix="APP")
    assert "Tag 1:" not in r.output
    assert lines(r)[0] == "('a', 'b')"


def test_r09_max_stops_without_extra_prompt():
    r = run(make("--tag", max_items=2), input="a\nb\n")
    assert r.exit_code == 0
    assert r.output.startswith("Tag 1: a\nTag 2: b\n('a', 'b')\n")
    assert "Tag 3" not in r.output


def test_r09_default_exceeds_max():
    r = run(make("--tag", max_items=2, default=["a", "b", "c"]), input="\n")
    assert r.exit_code == 2
    assert "Usage:" in r.output
    assert "Error: Invalid value for '--tag': Expected at most 2 item(s), got 3." in r.output


def test_r09_cli_exceeds_max_multi_name_hint():
    r = run(make("-t", "--tag", max_items=1), ["-t", "a", "-t", "b"])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '-t' / '--tag': Expected at most 1 item(s), got 2."
        in r.output
    )


def test_r10_min_not_reprompted():
    r = run(make("--tag", min_items=2), input="a\n\n")
    assert r.exit_code == 2
    assert "Tag 3" not in r.output
    assert "Error: Invalid value for '--tag': Expected at least 2 item(s), got 1." in r.output


def test_r10_default_below_min():
    r = run(make("--tag", min_items=2, default=["x"]), input="\n")
    assert r.exit_code == 2
    assert "Expected at least 2 item(s), got 1." in r.output


def test_r10_empty_not_required_fails_with_got_0():
    r = run(make("--tag", min_items=1), input="\n")
    assert r.exit_code == 2
    assert "Error: Invalid value for '--tag': Expected at least 1 item(s), got 0." in r.output


def test_r10_cli_below_min_and_satisfied():
    r = run(make("--tag", min_items=2), ["--tag", "a"])
    assert r.exit_code == 2
    r = run(make("--tag", min_items=2), ["--tag", "a", "--tag", "b"])
    assert r.exit_code == 0


def test_r11_required_empty():
    r = run(make("--tag", required=True), input="\n")
    assert r.exit_code == 2
    assert r.output.startswith("Tag 1: \n")
    assert "Error: Missing option '--tag'." in r.output


def test_r11_priority_over_min():
    r = run(make("--tag", required=True, min_items=2), input="\n")
    assert "Missing option '--tag'." in r.output
    assert "Expected at least" not in r.output


def test_r12_duplicate_rejected():
    r = run(make("--tag", unique=True), input="a\na\nb\n\n")
    assert "Tag 2: a\nError: 'a' was already entered.\nTag 2: b\n" in r.output
    assert "('a', 'b')" in r.output


def test_r12_converted_comparison():
    r = run(make("--n", type=int, unique=True), input="1\n01\n2\n\n")
    assert "Error: '01' was already entered." in r.output
    assert "(1, 2)" in r.output


def test_r12_conversion_error_not_duplicate():
    r = run(make("--n", type=int, unique=True), input="1\nx\n\n")
    assert "Error: 'x' is not a valid integer." in r.output
    assert "already entered" not in r.output


def test_r12_cli_values_not_deduplicated():
    r = run(make("--tag", unique=True), ["--tag", "a", "--tag", "a"])
    assert r.exit_code == 0
    assert lines(r)[0] == "('a', 'a')"


def test_r13_callback_sum():
    seen = []

    def cb(c, p, v):
        seen.append(v)
        return sum(v)

    @click.command()
    @click.collect_option("--n", type=int, callback=cb)
    def cli(n):
        click.echo(repr(n))

    r = run(cli, input="1\n2\n\n")
    assert r.output.endswith("3\n")
    assert seen == [(1, 2)]


def test_r13_callback_not_called_on_min_failure():
    seen = []

    def cb(c, p, v):
        seen.append(v)
        return v

    @click.command()
    @click.collect_option("--n", type=int, min_items=3, callback=cb)
    def cli(n):
        pass

    r = run(cli, input="1\n\n")
    assert r.exit_code == 2
    assert seen == []


def test_r13_max_before_min_and_required_order():
    r = run(make("--tag", max_items=1, min_items=1), ["--tag", "a", "--tag", "b"])
    assert "Expected at most 1 item(s), got 2." in r.output


def test_r13_resilient_swallows_failure():
    seen = []

    def cb(c, p, v):
        seen.append(v)
        return v

    @click.command()
    @click.collect_option("--tag", min_items=2, callback=cb)
    def cli(tag):
        pass

    ctx = cli.make_context("cli", ["--tag", "a"], resilient_parsing=True)
    assert seen == []
    assert not isinstance(ctx.params.get("tag"), tuple)


def test_r05_empty_first_line_no_min_ok():
    r = run(make("--tag"), input="\n")
    assert r.exit_code == 0
    assert "Error" not in r.output


def test_r12_unique_default_off_function():
    r = run(make("--tag"), input="a\na\n\n")
    assert r.exit_code == 0
    assert "already entered" not in r.output
    assert "('a', 'a')" in r.output


def test_r12_unique_default_off_decorator_object():
    @click.command()
    @click.collect_option("--tag")
    def cli(tag):
        click.echo(repr(tag))

    r = run(cli, input="a\na\nb\n\n")
    assert r.output == "Tag 1: a\nTag 2: a\nTag 3: b\nTag 4: \n('a', 'a', 'b')\n"


def test_r06_convert_receives_param_and_ctx():
    seen = []

    class T(click.ParamType):
        name = "t"

        def convert(self, value, param, ctx):
            seen.append((param, ctx))
            return value

    cli = make("--tag", type=T())
    r = run(cli, input="a\n\n")
    assert r.exit_code == 0
    assert len(seen) == 1
    assert seen[0][0] is cli.params[0]
    assert seen[0][1] is not None


def test_r04_show_choices_false():
    r = run(
        make("--color", type=click.Choice(["red", "green"]), show_choices=False),
        input="red\n\n",
    )
    assert r.output.startswith("Color 1: red\n")
    assert "(red, green)" not in r.output


def test_r07_none_default_map_gives_empty():
    r = run(make("--tag"), input="\n", default_map={"tag": None})
    assert r.exit_code == 0
    assert lines(r)[-2:] == ["()", "source=PROMPT"]


def test_r07_empty_default_gives_empty():
    r = run(make("--tag", default=[]), input="\n")
    assert r.exit_code == 0
    assert lines(r)[-2:] == ["()", "source=PROMPT"]


def test_r11_required_usage_output():
    r = run(make("--tag", required=True), input="\n")
    assert r.exit_code == 2
    assert "Usage:" in r.output
    assert "Try '" in r.output
    assert "Error: Missing option '--tag'." in r.output


def test_r09_max_exact_message_line_and_usage():
    r = run(make("--tag", max_items=2), ["--tag", "a", "--tag", "b", "--tag", "c"])
    assert r.exit_code == 2
    assert "Usage:" in r.output
    assert "Try '" in r.output
    assert (
        "Error: Invalid value for '--tag': Expected at most 2 item(s), got 3."
        in lines(r)
    )


def test_r10_min_exact_message_line_and_usage():
    r = run(make("--tag", min_items=2), input="a\n\n")
    assert r.exit_code == 2
    assert "Usage:" in r.output
    assert "Try '" in r.output
    assert (
        "Error: Invalid value for '--tag': Expected at least 2 item(s), got 1."
        in lines(r)
    )


def test_r10_min_multi_name_hint():
    r = run(make("-t", "--tag", min_items=2), ["-t", "a"])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '-t' / '--tag': Expected at least 2 item(s), got 1."
        in lines(r)
    )


def test_r09_max_default_exact_line():
    r = run(make("--tag", max_items=1, default=["a", "b"]), input="\n")
    assert (
        "Error: Invalid value for '--tag': Expected at most 1 item(s), got 2."
        in lines(r)
    )


@pytest.mark.parametrize("envval", [" ", "   ", "\t", " \n "])
@pytest.mark.parametrize("kind", ["str", "int", "choice"])
def test_r08_whitespace_env_never_prompts(envval, kind):
    kw = {}
    if kind == "int":
        kw["type"] = int
    elif kind == "choice":
        kw["type"] = click.Choice(["a", "b"])
    r = run(make("--tag", envvar="TAGS", **kw), env={"TAGS": envval}, input="a\n\n")
    assert r.exit_code == 0
    assert "Tag 1" not in r.output
    assert lines(r) == ["()", "source=ENVIRONMENT"]


def test_r08_whitespace_auto_envvar_never_prompts():
    r = run(make("--tag"), env={"APP_TAG": " "}, auto_envvar_prefix="APP", input="a\n\n")
    assert r.exit_code == 0
    assert "Tag 1" not in r.output
    assert lines(r) == ["()", "source=ENVIRONMENT"]


def test_r08_whitespace_env_with_default_not_used_nor_prompted():
    r = run(
        make("--tag", envvar="TAGS", default=["x"]),
        env={"TAGS": " "},
        input="a\n\n",
    )
    assert "Tag 1" not in r.output
    assert lines(r) == ["()", "source=ENVIRONMENT"]


def test_r08_whitespace_env_callback_gets_empty_tuple():
    seen = []

    def cb(c, p, v):
        seen.append(v)
        return v

    r = run(make("--tag", envvar="TAGS", callback=cb), env={"TAGS": " "}, input="a\n\n")
    assert r.exit_code == 0
    assert seen == [()]
    assert "Tag 1" not in r.output


def test_r14_eof_aborts():
    r = run(make("--tag"), input="a\n")
    assert r.exit_code == 1
    assert "Aborted!" in r.stderr


def test_r14_help_same_as_option():
    @click.command("cli")
    @click.collect_option("-t", "--tag", help="Some tags.")
    def a(tag):
        pass

    @click.command("cli")
    @click.option("-t", "--tag", multiple=True, help="Some tags.")
    def b(tag):
        pass

    ra = run(a, ["--help"])
    rb = run(b, ["--help"])
    assert ra.exit_code == 0
    assert ra.output == rb.output
    assert "Tag 1" not in ra.output
