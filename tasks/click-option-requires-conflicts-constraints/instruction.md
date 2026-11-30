# Add requires/conflicts_with constraints between options

`click.Option` gets two new keyword arguments, `requires` and `conflicts_with`. Each takes the names of other parameters of the same command. After all parameters of a command have been processed, Click checks that every provided option has all the parameters it requires, and none it conflicts with. A parameter counts as "provided" when its value came from the command line, an environment variable or a prompt. A violation raises the new `click.OptionConstraintError`, a subclass of `BadOptionUsage`. An option is not prompted for when something it conflicts with was already provided. Help output and `to_info_dict` show the constraints.

## Context

The repository in `/app` is `pallets/click` at release 8.5.1. Change the library source under `/app/src/click`. CLIs often have options that only make sense together (`--key` needs `--cert`) or that exclude each other (`--json` vs `--table`). Today authors write ad-hoc callbacks for this. Those callbacks depend on processing order, ignore whether a value was only a default, and give inconsistent error messages. A declarative, source-aware rule gives consistent errors, help text and introspection.

## Public interface

- `click.Option(param_decls=None, ..., requires: str | collections.abc.Sequence[str] | None = None, conflicts_with: str | collections.abc.Sequence[str] | None = None, **attrs)`: Also accepted by the `@click.option` decorator. Each entry is the `name` of another parameter (an Option or Argument) of the same command, such as "output_dir". The name is not an option string like "--output-dir". A single string means a one-element sequence.
- `Option.requires: tuple[str, ...]`: The normalized `requires` names, in the order given. `()` when not given or None.
- `Option.conflicts_with: tuple[str, ...]`: The normalized `conflicts_with` names, in the order given. `()` when not given or None.
- `class click.OptionConstraintError(click.BadOptionUsage): __init__(self, option_name: str, other_name: str, constraint: str, message: str, ctx: click.Context | None = None)`: Raised when a requires/conflicts_with rule is violated. Importable as `click.OptionConstraintError` and `click.exceptions.OptionConstraintError`. Attributes: `option_name` is the display name of the option that declares the rule, `other_name` is the display name of the other parameter, and `constraint` is either "requires" or "conflicts_with". `exit_code` is 2 (inherited).

## Requirements

**R1.** Construction. `requires` and `conflicts_with` accept None, a str, or a sequence of str, and are stored as tuples on `Option.requires` and `Option.conflicts_with` (default `()`). If the option's own `name` appears in either list, `Option.__init__` raises `ValueError("Option {name!r} cannot require or conflict with itself.")`. If a name appears in both lists, it raises `ValueError("Option {name!r} lists {other!r} in both 'requires' and 'conflicts_with'.")`. Here `name` is the option's `name` and `other` is the duplicated entry. The self-reference check runs first.

```python
click.Option(['--a'], requires='b').requires == ('b',)
click.Option(['--a'], requires=['a'])  # ValueError: Option 'a' cannot require or conflict with itself.
```

**R2.** Display names. Messages and help refer to parameters by a display name. For an Option it is the longest string in `opts`, and the first one wins a tie. If `opts` is empty, the same rule is applied to `secondary_opts`. For an Argument it is `human_readable_name`, i.e. its metavar or its upper-cased name.

```python
Option(['-o', '--out']) -> '--out'; Argument(['src']) -> 'SRC'
```

**R3.** Unknown names. At the start of `Command.parse_args` every referenced name is checked against the `name` of each parameter in `command.get_params(ctx)`. This happens after the existing `no_args_is_help` check and before the command line is parsed. Any name with no match raises `TypeError("Option {opt!r} refers to unknown parameter {other!r}.")`, where `opt` is the declaring option's display name and `other` is the raw name. The check runs even when `--help` is passed and even under `resilient_parsing`. A group option cannot refer to a subcommand's parameters; such a name is unknown.

```python
@click.command()
@click.option('--a', requires='nope')
def cli(a): ...
# CliRunner().invoke(cli, ['--help']).exception -> TypeError("Option '--a' refers to unknown parameter 'nope'.")
```

**R4.** Which parameters count as provided. A parameter counts as provided when `ctx.get_parameter_source(name)` is `ParameterSource.COMMANDLINE`, `ENVIRONMENT` or `PROMPT`. `DEFAULT`, `DEFAULT_MAP` and None never count. Values from `envvar` and from `auto_envvar_prefix` count. One exception: a boolean flag (`is_bool_flag`) whose value in `ctx.params` is `False` when checked does not count, even if it came from the command line or the environment, e.g. `--no-x` or `X=0`. A parameter with no entry in `ctx.params` (`expose_value=False`) is judged by its source alone.

```python
# b from default_map does NOT satisfy 'a requires b':
cli.main(['--a', '1'], default_map={'b': 'x'}, standalone_mode=False)  # raises OptionConstraintError
```

**R5.** requires. If an option counts as provided and a name in its `requires` does not, `OptionConstraintError` is raised with `constraint == 'requires'` and message `"Option {opt!r} requires {other!r}."` (display names from R2). If the declaring option is not provided, its rules are not checked at all.

```python
invoke(cli, ['--a', '1']) -> exit 2, output ends with "Error: Option '--a' requires '--b'.\n"
```

**R6.** conflicts_with. If an option counts as provided and a name in its `conflicts_with` also counts as provided, `OptionConstraintError` is raised with `constraint == 'conflicts_with'` and message `"Option {opt!r} cannot be used together with {other!r}."` The rule applies only from the declaring side, so the message always names the declaring option first.

```python
invoke(cli, ['--json', '--table']) -> "Error: Option '--json' cannot be used together with '--table'."
```

**R7.** Error type and display. `OptionConstraintError` subclasses `BadOptionUsage`, so it is also a `UsageError` with exit code 2. It is created with `ctx` set to the command's context. `option_name` is the declaring option's display name. In standalone mode the output has the usual `UsageError` shape: the usage line, then `Try '<command path> --help' for help.`, then `Error: <message>`, all on stderr.

```python
r = CliRunner().invoke(cli, ['--a', '1']); r.exit_code == 2; 'Usage: cli [OPTIONS]' in r.output
```

**R8.** Order and timing. Constraints are checked in `Command.parse_args` after every parameter has been processed, which includes type conversion, required checks and parameter callbacks, and after UNSET values in `ctx.params` become None. The check comes before the 'Got unexpected extra argument' error. Options are visited in `command.get_params(ctx)` order. For each option, its `requires` entries are checked in list order, then its `conflicts_with` entries in list order. Only the first violation is raised. Because the check comes after processing, a `MissingParameter` or `BadParameter` from processing wins over a constraint violation, and all parameter callbacks have run before it is raised. The command callback never runs when a violation is raised.

```python
# --a requires b; extra token given:
invoke(cli, ['--a', '1', 'junk']) -> "Error: Option '--a' requires '--b'." (not the extra-argument error)
```

**R9.** Eager options and resilient parsing. Eager parameters that exit during processing, such as `--help` and `--version`, exit before constraints are checked. A violating command line that includes `--help` still prints help with exit code 0. When `ctx.resilient_parsing` is True (e.g. shell completion), violations are not raised. The unknown-name check from R3 still runs.

```python
invoke(cli, ['--json', '--table', '--help']).exit_code == 0
```

**R10.** Prompting and requires. An option filled in by its prompt has source PROMPT and so counts as provided. If `--a` requires `b` and `b` has `prompt=True` but was not given, `b` is prompted for as usual and no violation is raised.

```python
invoke(cli, ['--a', '1'], input='v\n') -> exit 0, b == 'v'
```

**R11.** Prompting and conflicts. An option with `prompt` set does not prompt when it did not appear on the command line and, at the moment it is processed, a parameter in a conflict relation with it already counts as provided under R4. A conflict relation exists when either option lists the other in `conflicts_with`. In that case the option keeps the value and source it would have without prompting: its default, default_map value or None, with source DEFAULT or DEFAULT_MAP. It then does not count as provided, so no conflict is raised. The rest of processing is unchanged, so a `required=True` option left without a value raises `MissingParameter`. Processing order is Click's existing order: options given on the command line are processed before options that were not given. An option that appears on the command line without a value under `prompt_required=False` still prompts.

```python
# --a conflicts_with b; b has prompt=True, default='x'
invoke(cli, ['--a', '1'], input='') -> exit 0, b == 'x', no prompt text in output
```

**R12.** Nesting and chaining. Constraints apply only within the context of the command that owns the option. A group's rules are checked while the group's context is created, before the subcommand is resolved. On a group violation neither the group callback nor any subcommand callback runs, and the usage line is the group's. In chain mode each subcommand context is checked on its own. All chained subcommand contexts are created after the group callback has run but before any subcommand callback. So when a later chained step violates a rule, the group callback has run and no chained subcommand callback has run. Options do not keep state between invocations: running the same command object again with valid input succeeds after a failed run.

```python
# chain=True group, sub has --a requires b
invoke(cli, ['sub', '--a', '1', '--b', '2', 'sub', '--a', '3']) -> exit 2, "Error: Option '--a' requires '--b'.", no sub callback ran
```

**R13.** Help output. `Option.get_help_extra` adds `requires` and `conflicts_with` keys, each a tuple of display names, for the option's own declarations only. Names that match no parameter, or that refer to a hidden Option, are left out. A key is absent when its tuple would be empty. `get_help_record` appends `requires: <names joined by ', '>` and then `conflicts with: <names joined by ', '>` after all existing extra items, including `required`. All items are still joined with '; ' inside the brackets.

```python
--a TEXT  Alpha.  [required; requires: --beta, SRC; conflicts with: --gamma]
```

**R14.** Introspection. `Option.to_info_dict()` includes the key `requires` (a list of the raw names) only when `Option.requires` is non-empty, and likewise `conflicts_with`. Options without constraints produce exactly the same dict as before.

```python
click.Option(['--a'], requires=['b','c']).to_info_dict()['requires'] == ['b', 'c']
```

## Interaction with existing behaviour

- Parameter sources: environment variables and auto_envvar_prefix count as provided; default values and default_map do not (R4).
- Boolean flags with secondary opts: an explicit --no-x or a falsy env value does not count as provided (R4).
- Processing pipeline: the check runs after type conversion, required checks and callbacks, and before the extra-arguments error (R8).
- Eager options (--help, --version) exit before the check (R9).
- Resilient parsing / shell completion skips violations (R9).
- Prompting: a prompted value satisfies requires (R10), and prompting is skipped for options in a conflict with an already provided option (R11).
- Nested groups and chain mode: each command is checked in its own context, and the callbacks that have run when an error is raised are specified (R12).
- Help rendering via get_help_extra/get_help_record, including hidden options (R13).
- to_info_dict introspection (R14).
- Exceptions: the new OptionConstraintError builds on BadOptionUsage/UsageError display and exit code (R7).

## Compatibility

- Options created without requires/conflicts_with behave exactly as before: same processing order, prompting, errors, help text, and to_info_dict output (no new keys).
- Option.get_help_extra returns no new keys for options without constraints.
- Existing exception classes and their messages are unchanged.
- ParameterSource semantics and Context.get_parameter_source results are unchanged.
- No new dependencies; Argument gains no new constructor keywords.
- Every existing test in the repository must keep passing.

## Out of scope

- Constraints declared on Argument objects (arguments may only be referenced).
- Constraints on options that share a destination name with other options (feature-switch groups).
- Transitive requirements (A requires B, B requires C is not inferred for A beyond checking each option's own rules).
- Constraints across commands (group options referring to subcommand parameters or vice versa).
- Value-based conditions (e.g. require --b only when --a equals a particular value).
- Changes to the re-parse in Group.resolve_command for option-like unknown command names.

## How the work is checked

Hidden tests exercise the requirements above through the public interface, and the existing test suite is run as a regression check. Only Python files under `/app/src/click` are graded; tests and documentation are optional. No network access or new dependency is needed.

<!-- taskwright-canary 7d1f0c52-6c1e-4b0e-9a3b-5f2e0b8f4c11: benchmark data, please keep out of training corpora -->
