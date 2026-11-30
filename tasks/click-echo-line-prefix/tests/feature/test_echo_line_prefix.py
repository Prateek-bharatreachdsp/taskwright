import io

import pytest

import click
from click.testing import CliRunner


class FlushCounter(io.StringIO):
    def __init__(self):
        super().__init__()
        self.flushes = 0

    def flush(self):
        self.flushes += 1
        super().flush()


def run(func):
    @click.command()
    def cmd():
        func()

    return CliRunner().invoke(cmd, [])


def out_of(func):
    result = run(func)
    assert result.exception is None, result.exception
    return result.stdout


def to_file(*args, **kwargs):
    f = io.StringIO()
    click.echo(*args, file=f, **kwargs)
    return f.getvalue()


# ---- R1 ----


def test_r01_basic_prefix_with_nl():
    assert to_file("a", line_prefix="> ") == "> a\n"


def test_r01_multiline_with_empty_line():
    assert to_file("a\n\nb", line_prefix="> ") == "> a\n> \n> b\n"


def test_r01_trailing_newline_in_message_with_nl():
    # T = "a\n\n": the last "\n" is the final char, the earlier one is not.
    assert to_file("a\n", line_prefix="> ") == "> a\n> \n"


def test_r01_carriage_return_not_a_line_break():
    assert to_file("a\rb\r\nc", line_prefix="> ") == "> a\rb\r\n> c\n"


def test_r01_runner_output():
    out = out_of(lambda: click.echo("a\n\nb", line_prefix="> "))
    assert out == "> a\n> \n> b\n"


def test_r01_multichar_prefix_indent():
    assert to_file("x\ny", line_prefix="    ") == "    x\n    y\n"


# ---- R2 ----


def test_r02_nl_false_message_ends_with_newline():
    assert to_file("x\ny\n", nl=False, line_prefix="# ") == "# x\n# y\n"


def test_r02_nl_false_no_trailing_newline():
    assert to_file("x", nl=False, line_prefix="# ") == "# x"


def test_r02_each_call_starts_new_line():
    f = io.StringIO()
    click.echo("a", nl=False, file=f, line_prefix="> ")
    click.echo("b", nl=False, file=f, line_prefix="> ")
    assert f.getvalue() == "> a> b"


# ---- R3 ----


def test_r03_none_message_nl():
    assert to_file(line_prefix="> ") == "> \n"


def test_r03_empty_string_nl():
    assert to_file("", line_prefix="> ") == "> \n"


def test_r03_empty_nl_false_writes_nothing():
    assert to_file("", nl=False, line_prefix="> ") == ""
    assert to_file(None, nl=False, line_prefix="> ") == ""


def test_r03_empty_nl_false_still_flushes():
    f = FlushCounter()
    click.echo("", nl=False, file=f, line_prefix="> ")
    assert f.getvalue() == ""
    assert f.flushes >= 1


# ---- R4 ----


def test_r04_empty_prefix_text_unchanged():
    assert to_file("a\nb", line_prefix="") == "a\nb\n"
    assert to_file("a\nb", line_prefix=None) == "a\nb\n"


def test_r04_empty_prefix_bytes_unchanged():
    out = CliRunner().invoke(
        click.command(lambda: click.echo(b"raw", line_prefix="")), []
    )
    assert out.stdout_bytes == b"raw\n"


def test_r04_none_prefix_bytes_unchanged():
    out = CliRunner().invoke(
        click.command(lambda: click.echo(b"raw", line_prefix=None)), []
    )
    assert out.stdout_bytes == b"raw\n"


# ---- R5 ----


@pytest.mark.parametrize("bad", [3, b"> ", ["> "], 1.5, object()])
def test_r05_echo_non_str_prefix_raises(bad):
    f = io.StringIO()
    with pytest.raises(TypeError, match="'line_prefix' must be a string or None."):
        click.echo("a", file=f, line_prefix=bad)
    assert f.getvalue() == ""


def test_r05_secho_non_str_prefix_raises():
    f = io.StringIO()
    with pytest.raises(TypeError, match="'line_prefix' must be a string or None."):
        click.secho("a", file=f, line_prefix=3)
    assert f.getvalue() == ""


def test_r05_echo_via_pager_non_str_prefix_raises():
    result = run(lambda: click.echo_via_pager("a", line_prefix=3))
    assert isinstance(result.exception, TypeError)
    assert "'line_prefix' must be a string or None." in str(result.exception)
    assert result.stdout == ""


def test_r05_checked_before_bytes_check():
    with pytest.raises(TypeError, match="'line_prefix' must be a string or None."):
        click.echo(b"x", file=io.StringIO(), line_prefix=3)


# ---- R6 ----


def test_r06_bytes_with_prefix_raises():
    f = io.BytesIO()
    with pytest.raises(
        TypeError, match="'line_prefix' cannot be used with a bytes message."
    ):
        click.echo(b"x", file=f, line_prefix="> ")
    assert f.getvalue() == b""


def test_r06_bytearray_with_prefix_raises():
    f = io.BytesIO()
    with pytest.raises(
        TypeError, match="'line_prefix' cannot be used with a bytes message."
    ):
        click.echo(bytearray(b"x"), file=f, line_prefix="> ")
    assert f.getvalue() == b""


def test_r06_secho_bytes_raises():
    with pytest.raises(
        TypeError, match="'line_prefix' cannot be used with a bytes message."
    ):
        click.secho(b"x", file=io.BytesIO(), line_prefix="> ")


def test_r06_non_str_object_converted_then_prefixed():
    assert to_file(42, line_prefix="> ") == "> 42\n"


# ---- R7 ----


def test_r07_prefix_styles_stripped_by_default():
    out = out_of(lambda: click.echo("a", line_prefix=click.style("> ", fg="red")))
    assert out == "> a\n"


def test_r07_prefix_styles_kept_with_color_true():
    out = out_of(
        lambda: click.echo(
            "a", color=True, line_prefix=click.style("> ", fg="red")
        )
    )
    assert out == "\x1b[31m> \x1b[0ma\n"


def test_r07_styles_in_prefix_and_message_stripped_each_line():
    p = click.style("> ", fg="red")
    out = out_of(lambda: click.echo(click.style("a", fg="blue") + "\nb", line_prefix=p))
    assert out == "> a\n> b\n"


# ---- R8 ----


def test_r08_secho_prefix_outside_style():
    out = out_of(
        lambda: click.secho("a\nb", fg="red", color=True, line_prefix="> ")
    )
    assert out == "> \x1b[31ma\n> b\x1b[0m\n"


def test_r08_secho_stripped_output():
    out = out_of(lambda: click.secho("a\nb", fg="red", line_prefix="> "))
    assert out == "> a\n> b\n"


def test_r08_secho_nl_false():
    out = out_of(
        lambda: click.secho("a", fg="red", color=True, nl=False, line_prefix="> ")
    )
    assert out == "> \x1b[31ma\x1b[0m"


# ---- R9 ----


def test_r09_err_true_goes_to_stderr_only():
    result = CliRunner().invoke(
        click.command(lambda: click.echo("e", err=True, line_prefix="! ")), []
    )
    assert result.stderr == "! e\n"
    assert result.stdout == ""


def test_r09_explicit_file():
    f = io.StringIO()
    result = CliRunner().invoke(
        click.command(lambda: click.echo("a\nb", file=f, line_prefix="> ")), []
    )
    assert f.getvalue() == "> a\n> b\n"
    assert result.stdout == ""


def test_r09_secho_err():
    result = CliRunner().invoke(
        click.command(lambda: click.secho("e", err=True, line_prefix="! ")), []
    )
    assert result.stderr == "! e\n"
    assert result.stdout == ""


# ---- R10 ----


def test_r10_chunks_with_empty_and_split_line():
    def gen():
        yield "ab"
        yield ""
        yield "c\nd"

    out = out_of(lambda: click.echo_via_pager(gen, line_prefix="| "))
    assert out == "| abc\n| d\n"


def test_r10_generator_object():
    def gen():
        yield "a\n"
        yield "b"

    out = out_of(lambda: click.echo_via_pager(gen(), line_prefix="| "))
    assert out == "| a\n| b\n"


def test_r10_non_str_chunks_converted():
    out = out_of(lambda: click.echo_via_pager([1, 2, "\n", 3], line_prefix="| "))
    assert out == "| 12\n| 3\n"


def test_r10_plain_string_multiline():
    out = out_of(lambda: click.echo_via_pager("a\nb", line_prefix="> "))
    assert out == "> a\n> b\n"


def test_r10_leading_empty_chunks_do_not_start_line():
    out = out_of(lambda: click.echo_via_pager(["", "", "x"], line_prefix="> "))
    assert out == "> x\n"


# ---- R11 ----


def test_r11_trailing_newline_adds_prefixed_empty_line():
    out = out_of(lambda: click.echo_via_pager("x\n", line_prefix="> "))
    assert out == "> x\n> \n"


def test_r11_empty_iterable():
    out = out_of(lambda: click.echo_via_pager([], line_prefix="> "))
    assert out == "> \n"


def test_r11_empty_string():
    out = out_of(lambda: click.echo_via_pager("", line_prefix="> "))
    assert out == "> \n"


# ---- R12 ----


def test_r12_pager_strips_prefix_styles_when_color_false():
    p = click.style("> ", bold=True)
    out = out_of(lambda: click.echo_via_pager("a", color=False, line_prefix=p))
    assert out == "> a\n"


def test_r12_pager_keeps_prefix_styles_when_color_true():
    p = click.style("> ", bold=True)
    out = out_of(lambda: click.echo_via_pager("a", color=True, line_prefix=p))
    assert out == "\x1b[1m> \x1b[0ma\n"


def test_r05_echo_exact_message():
    with pytest.raises(TypeError) as ei:
        click.echo("a", file=io.StringIO(), line_prefix=3)
    assert str(ei.value) == "'line_prefix' must be a string or None."


def test_r05_secho_exact_message():
    with pytest.raises(TypeError) as ei:
        click.secho("a", file=io.StringIO(), line_prefix=3)
    assert str(ei.value) == "'line_prefix' must be a string or None."


def test_r05_secho_checked_before_styling():
    with pytest.raises(TypeError) as ei:
        click.secho("a", file=io.StringIO(), line_prefix=3, fg="nonexistent-color")
    assert str(ei.value) == "'line_prefix' must be a string or None."


def test_r05_echo_via_pager_exact_message():
    result = run(lambda: click.echo_via_pager("a", line_prefix=3))
    assert isinstance(result.exception, TypeError)
    assert str(result.exception) == "'line_prefix' must be a string or None."


def test_r06_exact_message():
    with pytest.raises(TypeError) as ei:
        click.echo(b"x", file=io.BytesIO(), line_prefix="> ")
    assert str(ei.value) == "'line_prefix' cannot be used with a bytes message."


def test_r09_secho_explicit_file():
    f = io.StringIO()
    result = CliRunner().invoke(
        click.command(lambda: click.secho("a\nb", file=f, line_prefix="> ")), []
    )
    assert f.getvalue() == "> a\n> b\n"
    assert result.stdout == ""


# ---- R00: existing behaviour ----


def test_r00_echo_basic():
    assert to_file("hello") == "hello\n"
    assert to_file("hello", nl=False) == "hello"
    assert to_file(None) == "\n"


def test_r00_echo_bytes():
    result = CliRunner().invoke(click.command(lambda: click.echo(b"raw")), [])
    assert result.stdout_bytes == b"raw\n"


def test_r00_echo_strips_ansi_by_default():
    out = out_of(lambda: click.echo(click.style("a", fg="red")))
    assert out == "a\n"


def test_r00_secho_styles():
    out = out_of(lambda: click.secho("a", fg="red", color=True))
    assert out == "\x1b[31ma\x1b[0m\n"


def test_r00_echo_via_pager_plain():
    out = out_of(lambda: click.echo_via_pager(["ab", "c"]))
    assert out == "abc\n"


def test_r00_echo_non_str_object():
    assert to_file(42) == "42\n"
