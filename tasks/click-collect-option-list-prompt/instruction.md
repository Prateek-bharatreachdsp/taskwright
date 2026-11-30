# Add click.collect_option to interactively prompt for a list of values

Add a new decorator, `click.collect_option`, that declares a `multiple=True` option. When no value comes from the command line or the environment, it prompts the user for items one at a time ("Tag 1: ", "Tag 2: ", ...) until the user enters an empty line. Each entry is converted once with the option's type, and an invalid entry is asked for again under the same number. You can bound the number of items with `min_items` and `max_items` and optionally reject duplicate entries. If the user presses Enter at the first prompt, the default already resolved by normal consumption (default or default_map value) is accepted. The value source is reported as `ParameterSource.PROMPT`.

## Context

The repository in `/app` is `pallets/click` at release 8.5.1. Change the library source under `/app/src/click`. Today a `multiple=True` option with `prompt=True` can only ask once and gets back a single string, so a CLI that wants "enter tags, blank line to finish" has to write its own loop in a callback. Doing that by hand loses Click's normal handling of envvars, defaults, default_map, required and resilient parsing. A built-in decorator, like `password_option` and `confirmation_option`, makes this common pattern a single line and keeps it consistent with the rest of Option processing.

## Public interface

- `def collect_option(*param_decls: str, item_prompt: str | None = None, min_items: int = 0, max_items: int | None = None, unique: bool = False, **kwargs: t.Any) -> t.Callable[[FC], FC]`: Exported from the top-level `click` package and defined in `click.decorators`. Attaches an option to the command, like `click.option(*param_decls, multiple=True, **kwargs)`. When no value is supplied on the command line or through an environment variable, it collects the values interactively, one prompt per item. `param_decls` is passed to `option` unchanged; there is no default declaration. All other keyword arguments go to `click.option`, except the forbidden ones listed in R2.
- `same as click.collect_option`: The same object as `click.collect_option`.

## Requirements

**R1.** The resulting parameter is a `click.Option` (an instance of `click.Option` or a subclass) with `multiple == True`. When all values come from the command line, the command receives a tuple of converted values, exactly like `click.option(..., multiple=True)`, and nothing is prompted. Example: `--tag a --tag b` gives `('a', 'b')`. Composite item types (a Python tuple of types passed as `type`, or a `click.Tuple` instance), which make Option use nargs > 1 implicitly, are unsupported; their behaviour is unspecified and not tested.

```python
@click.command()
@click.collect_option('--tag')
def cli(tag):
    click.echo(repr(tag))
# invoke(cli, ['--tag','a','--tag','b']).output == "('a', 'b')\n"
```

**R2.** A keyword argument named `prompt`, `multiple`, `is_flag`, `flag_value`, `count`, `nargs`, `confirmation_prompt`, `hide_input`, `prompt_required` or `cls` is rejected whenever its name is present in kwargs, whatever its value (including None and False). Rejection raises `TypeError` with the message `"collect_option() does not accept the '<name>' argument."` (for example `"collect_option() does not accept the 'prompt' argument."`). The error is raised when `collect_option(...)` is called, before it is applied to a function, and before the R3 checks. If several forbidden arguments are given, the first one in the order listed here is reported.

```python
with pytest.raises(TypeError, match="does not accept the 'nargs' argument"):
    click.collect_option('--tag', nargs=2)
with pytest.raises(TypeError, match="does not accept the 'multiple' argument"):
    click.collect_option('--tag', multiple=False)
```

**R3.** Argument validation, done when `collect_option(...)` is called (after R2): if `min_items < 0`, raise `ValueError("'min_items' must not be negative.")`. If `max_items` is not None and `max_items < 1`, raise `ValueError("'max_items' must be at least 1.")`. If `max_items` is not None and `max_items < min_items`, raise `ValueError("'max_items' must not be less than 'min_items'.")`. The checks run in that order. `min_items` and `max_items` are not type-checked beyond these comparisons.

```python
with pytest.raises(ValueError, match="must not be less than 'min_items'"):
    click.collect_option('--tag', min_items=3, max_items=2)
```

**R4.** Interactive collection happens if and only if both hold: (a) after normal consumption (command line, then environment, then default_map, then default) the value is missing or its source is `ParameterSource.DEFAULT` or `ParameterSource.DEFAULT_MAP`; (b) `ctx.resilient_parsing` is False. Prompt number n (starting at 1) is shown as `f"{label} {n}: "`. `label` is `item_prompt` used verbatim whenever it is not None, including the empty string (the prompt is then `" 1: "`). Only `item_prompt=None` selects the derived label `name.replace('_', ' ').capitalize()` (so `--release-tag` gives `Release tag`). Prompts are written to stdout, never show a default, and append the choice list exactly as `click.prompt` does when the type is a `click.Choice` and `show_choices` is True (for example `Color 1 (red, green): `). Prompting happens during the option's own value processing, so when a command has several prompting options their prompts follow Click's normal parameter processing order.

```python
@click.command()
@click.collect_option('--tag')
def cli(tag):
    click.echo(repr(tag))
# invoke(cli, [], input='a\nb\n\n').output == "Tag 1: a\nTag 2: b\nTag 3: \n('a', 'b')\n"
```

**R5.** Only a completely empty input line ends collection. A line of only whitespace is an entry and goes through type conversion like any other. The terminating empty line is never passed to type conversion, never causes an `Error:` line, and is never compared for uniqueness, whatever the option type (int, Choice, etc.). The value passed on is the tuple of converted entries in the order they were entered. After an interactive collection, `ctx.get_parameter_source(name)` returns `ParameterSource.PROMPT`, including when the result is empty or is the default accepted under R7.

```python
# input='  \n\n' with default STRING type -> ('  ',)
# type=int, input='1\n\n' -> output "Tag 1: 1\nTag 2: \n(1,)\n", no 'Error:' line
```

**R6.** Each typed entry is converted with the option's `type` at prompt time. If conversion raises a `click.UsageError` (such as `BadParameter`), the line `Error: <message>` is written to stdout (where `<message>` is the error's `.message`, as `click.prompt` prints it) and the same item number is asked again. A failed entry is not counted and not recorded. Entries collected interactively are converted exactly once: the type's `convert()` is called exactly once per typed entry, and accepted entries are not passed through the option's type again later. Values from the command line, environment, default_map or default are converted exactly once, during the option's normal value processing. A callback never sees an unconverted or invalid entry.

```python
# type=int, input='1\nx\n2\n\n' -> result.stdout contains "Tag 2: x\nError: 'x' is not a valid integer.\nTag 2: 2\nTag 3: \n" and value (1, 2)
# a ParamType subclass counting convert() calls: input='a\nb\n\n' -> exactly 2 calls
```

**R7.** Interaction with defaults: the default used for the empty-first-line case is the value already produced by normal consumption (the default_map value or the option's default, as resolved by Click's usual consume_value logic). The prompt loop never resolves the default again, so a callable default is invoked at most once per command invocation. If the user enters an empty line at prompt 1 and such a value exists, it is processed exactly as `click.option(..., multiple=True)` would process the same value: a non-empty list/tuple is converted item by item with the option's type, an empty sequence or None gives `()`, and a value that `click.option(..., multiple=True)` would reject (for example a plain str default, which fails with `Value must be an iterable.`) fails the same way. If no default exists, an empty line at prompt 1 gives `()`. If at least one item was entered, the default is ignored completely. Defaults are never merged with entered items.

```python
calls = []
def d():
    calls.append(1); return ['x', 'y']
@click.command()
@click.collect_option('--tag', default=d)
def cli(tag): click.echo(repr(tag))
# input='\n' -> "('x', 'y')" and len(calls) == 1;  input='z\n\n' -> "('z',)"
```

**R8.** Interaction with environment variables: if the option's `envvar` (or the automatic `auto_envvar_prefix` variable) resolves to a non-empty value, the values are split the way a normal `multiple=True` option splits them (whitespace for the default STRING type), the source is `ParameterSource.ENVIRONMENT`, and no prompt is shown. This includes a non-empty value that splits to no items (for example whitespace only): it still counts as supplied, no prompt is shown, the source is ENVIRONMENT, the value is `()`, and R11/R10 then apply. An environment variable that is unset or set to the empty string counts as not supplied, and interactive collection starts (subject to R4). Command-line values still take precedence over the environment, as usual.

```python
# envvar='TAGS': invoke(cli, [], env={'TAGS': 'a b'}) -> ('a', 'b'), no 'Tag 1:' in output
# invoke(cli, [], env={'TAGS': ''}, input='c\n\n') -> output contains 'Tag 1: c', value ('c',)
# invoke(cli, [], env={'TAGS': ' '}) -> no 'Tag 1:' in output, value ()
```

**R9.** `max_items`: during interactive collection, once `max_items` items have been accepted, collection ends without showing another prompt (no extra 'Tag N: ' line, and no input is read for it). For values that were not typed item by item (command line, environment, or a default accepted with an empty first line, even though its source is PROMPT), a tuple with more than `max_items` items fails with `click.BadParameter(f"Expected at most {max_items} item(s), got {n}.", ctx=ctx, param=<the option>)` raised from the option's value processing. The command therefore exits with code 2 and Click's normal usage-error output: the usage line, the `Try '... --help' for help.` hint, and `Error: Invalid value for <hint>: Expected at most {max_items} item(s), got {n}.`, where `<hint>` is Click's normal param hint (for example `'--tag'`, or `'-t' / '--tag'` for an option with several names).

```python
# max_items=2, input='a\nb\n' -> output "Tag 1: a\nTag 2: b\n('a', 'b')\n"
# max_items=2, default=['a','b','c'], input='\n' -> exit_code 2, "Error: Invalid value for '--tag': Expected at most 2 item(s), got 3."
```

**R10.** `min_items`: if the final tuple, whatever its source (command line, environment, typed items, or an accepted default), has 1 or more items but fewer than `min_items`, the option fails with `click.BadParameter(f"Expected at least {min_items} item(s), got {n}.", ctx=ctx, param=<the option>)` raised from the option's value processing. The output and exit code are as in R9: exit code 2 and `Error: Invalid value for <hint>: Expected at least {min_items} item(s), got {n}.`. The same check and message (with `got 0`) apply to an empty tuple when `min_items > 0` and `required` is False. During interactive collection, an empty line entered before `min_items` items does not re-prompt. It ends collection and the check above then fails.

```python
# min_items=2, input='a\n\n' -> exit_code 2, "Error: Invalid value for '--tag': Expected at least 2 item(s), got 1."
# min_items=2, default=['x'], input='\n' -> exit_code 2, "got 1."
```

**R11.** Interaction with `required=True`: if the final tuple is empty (for example the user enters an empty line at prompt 1 and there is no default), Click's normal missing-parameter error is raised: exit code 2 and `Error: Missing option '--tag'.`. This takes priority over the `min_items` error. Prompting still happens first, as in R4.

```python
# required=True, input='\n' -> exit_code 2, "Error: Missing option '--tag'." in result.output
```

**R12.** `unique=True`: for each typed line, conversion happens first (R6). Only if conversion succeeds is the converted value compared with the converted values already accepted, using `==`. If it equals one of them, `Error: {raw!r} was already entered.` is written to stdout, where `raw` is the text the user typed, the entry is not recorded, and the same item number is asked again. An entry that fails conversion only produces the conversion error from R6, never the duplicate message, and is never recorded. Values from the command line, environment or defaults are never deduplicated or rejected, even with `unique=True`.

```python
# unique=True, input='a\na\nb\n\n' -> result.stdout contains "Tag 2: a\nError: 'a' was already entered.\nTag 2: b\n" and value ('a', 'b')
# unique=True, type=int, input='1\n01\n2\n\n' -> "Error: '01' was already entered.", value (1, 2)
```

**R13.** Order of processing after the value is obtained (from the command line, environment, prompting or an accepted default): type conversion of values not typed interactively (typed entries were already converted once at prompt time and are not converted again, per R6), then the `required` check (R11), then the `max_items` check (R9), then the `min_items` check (R10), then the user `callback`. A failure at any step stops all later steps. A user `callback` passed in kwargs is called exactly once with `(ctx, param, value)`, where `value` is the final tuple, and its return value is what the command receives. All these checks run inside the option's value processing. In `resilient_parsing` mode no prompt is shown, and if any of these steps fails the error is swallowed exactly as Click swallows any other processing error for a parameter: no error output, no exit, the callback is not called, and the parameter's value is Click's missing value (UNSET in `ctx.params`, exposed as None if the command is invoked).

```python
@click.collect_option('--n', type=int, callback=lambda c,p,v: sum(v))
# input='1\n2\n\n' -> command receives 3
# with min_items=3 and input='1\n\n' -> exit_code 2, callback not called
```

**R14.** End of input and help: if the input stream ends (EOF) or is interrupted during any prompt, the partial collection is discarded and Click's normal abort happens: `Aborted!` is written to stderr by Click's main() handler and the exit code is 1. With CliRunner, it appears in `result.stderr` (and in `result.output`, which mixes both streams). In `--help` output the option is shown exactly as `click.option(<same decls>, multiple=True, <same kwargs>)` would show it. Passing `--help` triggers no prompts, and neither does shell completion (`resilient_parsing`).

```python
# input='a\n' (no terminating empty line) -> exit_code 1, 'Aborted!' in result.stderr
```

## Interaction with existing behaviour

- Parameter sources (R4, R5, R8): prompting only replaces DEFAULT/DEFAULT_MAP/missing values. A prompted result, including an accepted default, is recorded as ParameterSource.PROMPT. Command-line and non-empty environment values (even ones that split to no items) are never prompted for.
- Defaults and default_map (R7): an empty line at the first prompt accepts the value already resolved by normal consumption, so a callable default is invoked at most once. That value is processed exactly as click.option(multiple=True) would process it. Entered items replace the default entirely.
- Type conversion and Choice (R4, R5, R6, R12): each typed entry is converted exactly once, at prompt time, and never again. Invalid entries are asked for again with Click's standard 'Error: ...' line on stdout. Duplicate checks compare converted values and happen only after a successful conversion. The terminating empty line is never converted. Choice prompts list the choices. Non-typed values are converted once during normal value processing.
- Environment variables and auto_envvar_prefix (R8): non-empty values from the environment are split like a normal multiple option and stop prompting. Empty or unset variables do not stop it.
- Count checks (R9, R10): max_items and min_items apply to every non-typed source, including an accepted default. They raise click.BadParameter with Click's normal param hint and usage output.
- required=True (R11, R13): an empty result gives the standard 'Missing option' usage error, which runs before the max_items and min_items checks.
- Callbacks (R13): the user callback runs once, after conversion, required and count checks, and receives the full tuple. It is not called when any check fails, including in resilient parsing mode.
- Help, completion and abort handling (R13, R14): help rendering is unchanged. Resilient parsing skips prompting and swallows check errors, leaving the parameter missing (UNSET). EOF goes through Click's normal Abort path on stderr.

## Compatibility

- click.option, Option.prompt_for_value and Option.consume_value behave exactly as before for options not created by collect_option, including multiple=True options with prompt=True.
- password_option, confirmation_option, version_option, custom_version_option and help_option are unchanged.
- Help output for every existing option is unchanged.
- No new dependency. Prompting reads and writes through Click's normal terminal I/O (the same streams click.prompt uses), so CliRunner input and output work as for other prompts.
- Existing public names and signatures in click and click.decorators keep working. collect_option is only added to the exports.
- Every existing test in the repository must keep passing.

## Out of scope

- Hidden input or confirmation prompts for list items.
- Editing or removing already-entered items (no undo, no 'back' command).
- Changing the terminator to anything other than an empty line.
- Support for nargs > 1 or composite item types (a tuple of types or click.Tuple), and support for arguments (click.argument).
- Custom Option classes (cls is forbidden), and therefore custom type_cast_value or process_value overrides.
- Deduplicating values that come from the command line, environment or defaults.
- Splitting str defaults or str default_map values differently from click.option(multiple=True).
- Showing a prompt marker or item limits in the --help output.

## How the work is checked

Hidden tests exercise the requirements above through the public interface, and the existing test suite is run as a regression check. Only Python files under `/app/src/click` are graded; tests and documentation are optional. No network access or new dependency is needed.

<!-- taskwright-canary 7d1f0c52-6c1e-4b0e-9a3b-5f2e0b8f4c11: benchmark data, please keep out of training corpora -->
