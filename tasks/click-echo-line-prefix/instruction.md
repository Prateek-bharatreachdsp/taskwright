# Add a line_prefix option to echo, secho and echo_via_pager

Add an opt-in keyword argument `line_prefix: str | None = None` to `click.echo`, `click.secho` and `click.echo_via_pager`. When it is a non-empty string, it is written at the start of every output line, which makes quoted, indented or tagged output easy (for example "> ", "    ", "[build] "). A line counts as started when its first character is written, so a trailing newline never produces a dangling prefix. In the pager, lines that span generator chunks get exactly one prefix. The prefix goes in before ANSI stripping, so styles inside the prefix follow the same colour rules as the message. With secho, the prefix stays outside the requested styling.

## Context

The repository in `/app` is `pallets/click` at release 8.5.1. Change the library source under `/app/src/click`. CLI tools often need to show quoted or indented blocks, such as nested command output, log tagging or quoting a file's content. Today users split and re-join text by hand. That breaks with styled text, trailing newlines and streaming generators passed to echo_via_pager, where a line can be split across chunks. Doing it inside echo and echo_via_pager handles these cases once and consistently.

## Public interface

- `echo(message: object = None, file: t.IO[t.Any] | None = None, nl: bool = True, err: bool = False, color: bool | None = None, line_prefix: str | None = None) -> None`: New keyword `line_prefix`. When it is a non-empty str, it is written at the start of every line of the output, as described in the rules. None or "" keeps today's behaviour exactly.
- `secho(message: t.Any | None = None, file: t.IO[t.AnyStr] | None = None, nl: bool = True, err: bool = False, color: bool | None = None, line_prefix: str | None = None, **styles: t.Any) -> None`: New keyword `line_prefix`, passed to echo. It is never passed to style() and never styled by **styles.
- `echo_via_pager(text_or_generator: cabc.Iterable[str] | t.Callable[[], cabc.Iterable[str]] | str, color: bool | None = None, line_prefix: str | None = None) -> None`: New keyword `line_prefix`. It is written at the start of every line sent to the pager, including the final newline that echo_via_pager always appends. Lines may span chunks.

## Requirements

**R1.** In echo, when line_prefix is a non-empty str and the message is text, let T be the text after the nl newline has been added (if any). The written text is line_prefix + T, with line_prefix also inserted right after every "\n" in T that is not the last character of T. Only "\n" separates lines: "\r" is kept unchanged and does not start a line. Empty lines inside T get the prefix too.

```python
runner output of echo("a\n\nb", line_prefix="> ") == "> a\n> \n> b\n"
```

**R2.** With nl=False, the rule applies to the message as given. If the message ends with "\n", nothing is written after that newline. If it does not end with "\n", the output ends with no newline. Each echo call starts a new line for prefix purposes, whatever earlier calls wrote.

```python
echo("x\ny\n", nl=False, line_prefix="# ") writes "# x\n# y\n"; echo("x", nl=False, line_prefix="# ") writes "# x"
```

**R3.** Empty messages: if T is empty (message None or "" with nl=False), nothing is written, but the stream is still flushed as it is today. If the message is None or "" with nl=True, the output is line_prefix + "\n".

```python
echo(line_prefix="> ") writes "> \n"; echo("", nl=False, line_prefix="> ") writes ""
```

**R4.** line_prefix=None (the default) and line_prefix="" both give output byte-for-byte identical to today's, for every message type including bytes.

```python
echo(b"raw", line_prefix="") writes b"raw\n" as before
```

**R5.** If line_prefix is not None and not a str, echo, secho and echo_via_pager raise TypeError("'line_prefix' must be a string or None."). The check runs before anything else, including stream lookup, so nothing is written and no pager is opened.

```python
pytest.raises(TypeError, match="'line_prefix' must be a string or None.") for echo("a", line_prefix=3)
```

**R6.** If echo or secho gets a non-empty line_prefix with a bytes or bytearray message, it raises TypeError("'line_prefix' cannot be used with a bytes message.") and writes nothing. Other non-str objects are first turned into str as they are today, then prefixed.

```python
echo(42, line_prefix="> ") writes "> 42\n"; echo(b"x", line_prefix="> ") raises TypeError
```

**R7.** In echo, the prefix is inserted before ANSI stripping. When echo would strip styles (the output is not a terminal and color is not True, e.g. under CliRunner by default), escape codes inside line_prefix are removed along with those in the message. With color=True, they are kept exactly.

```python
echo("a", line_prefix=style("> ", fg="red")) under CliRunner writes "> a\n"; with color=True it writes "\x1b[31m> \x1b[0ma\n"
```

**R8.** secho passes line_prefix to echo. Styles are applied to the message only, never to the prefix. The prefix is then inserted per R1 into the styled string (style output plus the nl newline). So it appears before the opening escape code on the first line, and right after each inner "\n" on later lines.

```python
secho("a\nb", fg="red", color=True, line_prefix="> ") writes "> \x1b[31ma\n> b\x1b[0m\n"
```

**R9.** err=True and an explicit file= work with line_prefix exactly as they do without it: the prefixed text goes to the chosen stream only.

```python
echo("e", err=True, line_prefix="! ") puts "! e\n" on stderr and nothing on stdout
```

**R10.** echo_via_pager with a non-empty line_prefix writes the prefix right before the first character of every line in the full paged stream. The stream is all chunks joined in order, after the existing str() conversion of non-str items, followed by the "\n" that echo_via_pager always appends. A line split across chunks gets exactly one prefix. Empty chunks write nothing and do not affect line state.

```python
def gen(): yield "ab"; yield ""; yield "c\nd" -> echo_via_pager(gen, line_prefix="| ") with stdout not a tty prints "| abc\n| d\n"
```

**R11.** In echo_via_pager, the newline that is always appended counts as a line's first character when it starts a line. So text ending in "\n" produces one extra prefixed empty line, and an empty input produces line_prefix + "\n".

```python
echo_via_pager("x\n", line_prefix="> ") prints "> x\n> \n"; echo_via_pager([], line_prefix="> ") prints "> \n"
```

**R12.** In echo_via_pager, the prefix is written through the same pager file as the text. So the pager's existing colour handling (stripping ANSI when color resolves to off) applies to escape codes in the prefix too. With color=True, they are kept.

```python
echo_via_pager("a", color=False, line_prefix=style("> ", bold=True)) prints "> a\n"
```

## Interaction with existing behaviour

- echo's nl handling: the appended newline ends the last line and never gets a prefix after it (R1, R2, R3)
- echo's ANSI stripping for non-terminal output and the color override apply to the prefix as well (R7)
- echo's bytes/binary-writer path is incompatible with a prefix and raises a defined TypeError (R6)
- secho's style application: the prefix stays outside the styling, and the exact ordering of escape codes is defined (R8)
- err=True / file= stream selection is unchanged (R9)
- echo_via_pager generator/iterable streaming: line state carries across chunk boundaries, including empty and non-str chunks (R10)
- echo_via_pager's always-appended trailing newline (R11)
- get_pager_file's _PagerWriter colour stripping applies to the prefix (R12)

## Compatibility

- With line_prefix omitted, None or "", echo, secho and echo_via_pager behave exactly as in 8.5.1, including bytes output, flushing and ANSI handling
- Existing positional argument order for echo, secho and echo_via_pager is unchanged; line_prefix is added after the existing parameters
- secho still passes all other keyword arguments to style() only
- prompt, confirm, progressbar, clear, style, unstyle and get_pager_file are unchanged
- Every existing test in the repository must keep passing.

## Out of scope

- Prefixing input echoed by prompt/confirm or progressbar rendering
- Treating "\r" or other Unicode line separators as line breaks
- Line-prefix state carried between separate echo calls
- Prefixing bytes output
- Wrapping or width-aware layout

## How the work is checked

Hidden tests exercise the requirements above through the public interface, and the existing test suite is run as a regression check. Only Python files under `/app/src/click` are graded; tests and documentation are optional. No network access or new dependency is needed.

<!-- taskwright-canary 7d1f0c52-6c1e-4b0e-9a3b-5f2e0b8f4c11: benchmark data, please keep out of training corpora -->
