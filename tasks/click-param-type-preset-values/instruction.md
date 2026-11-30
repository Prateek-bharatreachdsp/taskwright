# Add a lowest-precedence preset value to Choice, IntRange and FloatRange

`click.Choice`, `click.IntRange` and `click.FloatRange` get a new keyword argument, `preset`. It is a value the type supplies itself when no other source gives one. Sources are checked in this order: command line, then environment variable, then `Context.default_map`, then the parameter's own `default`, then the type preset. A value that comes from the preset is reported as the new `ParameterSource.TYPE_PRESET`. It is converted and passed to callbacks like any other value, and it satisfies `required`. It is offered as the prompt default and shown as the default in `--help` when `show_default` is enabled. It also makes an argument optional and appears in the type's `to_info_dict()`. The preset is checked when the type is constructed. It cannot be used with `multiple`, `nargs` other than 1, flags or counters. `Parameter.get_default` and `Context.invoke` are unchanged and never return the preset.

## Context

The repository in `/app` is `pallets/click` at release 8.5.1. Change the library source under `/app/src/click`. Reusable types often have a natural value. For example, a shared `LOG_LEVEL = click.Choice(["debug", "info", "warning"])` should mean "info" wherever it is used, and a shared `PERCENT = click.IntRange(0, 100)` should mean 50. Today every option that uses the type must repeat `default=...`, which can drift out of sync. That default also ranks the same as a deliberate per-option default, so `get_parameter_source` cannot tell them apart. A type-level preset keeps the value with the type. It still lets each option, default_map, environment variable or the user override it. Help and prompts can show it, and callbacks can tell that the type implied the value rather than someone choosing it.

## Public interface

- `Choice(choices, case_sensitive=True, preset: Any = None); IntRange(min=None, max=None, min_open=False, max_open=False, clamp=False, preset: Any = None); FloatRange(min=None, max=None, min_open=False, max_open=False, clamp=False, preset: Any = None); attribute ParamType.preset: Any = None (class attribute on the base type)`: New keyword-only-by-convention constructor argument on the three types, and a new attribute on every parameter type. On the three types, a non-None `preset` is converted when the type is constructed (see R1), and the converted result is stored in the instance's `.preset`. On the base parameter type, `preset` is a class attribute defaulting to `None`, which means "no preset". Custom subclasses may set it as a class or instance attribute. It is not validated when set, but it goes through normal conversion when used.
- `click.core.ParameterSource.TYPE_PRESET`: New enum member, declared after DEFAULT, so it is the least explicit source and `TYPE_PRESET > DEFAULT`. The existing members keep their names and values. `Context.get_parameter_source(name)` returns it when the value came from the type preset. Existing checks of the form `source >= ParameterSource.DEFAULT_MAP` ("not explicitly provided") therefore also treat TYPE_PRESET as not explicit.

## Requirements

**R1.** Constructing Choice, IntRange or FloatRange with `preset` not None converts the preset with the instance's own `convert(preset, None, None)` and stores the result in `.preset`. The conversion runs at the end of each public constructor: at the end of `Choice.__init__`, at the end of `IntRange` construction (for example at the end of `_NumberRangeBase.__init__` or an `IntRange.__init__`), and at the end of `FloatRange.__init__` after its existing open-bound/clamp TypeError check. It must not run in a shared hook that runs before that FloatRange check. So `FloatRange(..., min_open=True, clamp=True, preset=...)` still raises the unchanged TypeError and never a RuntimeError from `_clamp`. Behaviour for user subclasses that finish initialising after calling `super().__init__()` is unspecified. For Choice the result is the original matching choice, so case-insensitive matching and Enum-name matching apply. For ranges, clamping applies, and lossy numeric conversion is accepted as the type already does it (`IntRange(preset=4.7).preset == 4`). Only `click.BadParameter` is caught. When it is, the constructor raises `ValueError(f'Invalid preset: {e.message}')` chained `from e`, where `e.message` is the raw message without the 'Invalid value' prefix. Any other exception from conversion (for example the TypeError from `int(object())`) propagates unchanged. No Context exists at construction, so `Context.token_normalize_func` is not applied then. At invocation the stored preset is converted again with the real context, like any other value. Without `preset`, `.preset` is `None`.

```python
click.Choice(['Low','High'], case_sensitive=False, preset='low').preset == 'Low'
click.IntRange(0, 10, clamp=True, preset=20).preset == 10
click.IntRange(0, 10, preset=20)  # ValueError('Invalid preset: 20 is not in the range 0<=x<=10.')
click.Choice(['a','b'], preset='c')  # ValueError("Invalid preset: 'c' is not one of 'a', 'b'.")
click.FloatRange(0, 1, min_open=True, clamp=True, preset=5)  # TypeError('Clamping is not supported for open bounds.')
```

**R2.** Resolution order for a parameter whose type has a non-None preset: command line, then environment variable (including auto_envvar_prefix), then Context.default_map, then the parameter's own default, then the preset. The preset step is implemented in `Parameter.consume_value`, after the existing default step. It runs only when the value is still UNSET and `self.type.preset is not None`. It sets the value to `self.type.preset` and the source to `ParameterSource.TYPE_PRESET`. When any other source wins, the source is reported exactly as it is today.

```python
@click.command()
@click.option('--level', type=click.Choice(['low','high'], preset='low'), envvar='LVL')
def cli(level): click.echo(f"{level} {click.get_current_context().get_parameter_source('level').name}")
# no args -> 'low TYPE_PRESET'; LVL=high -> 'high ENVIRONMENT'; --level high -> 'high COMMANDLINE'
```

**R3.** Any default that counts today blocks the preset. This includes an explicit `default=None`, a callable default that returns None, and a default_map entry whose value is None. In those cases the value is None, and the source is DEFAULT, DEFAULT or DEFAULT_MAP respectively. An environment variable set to the empty string still counts as unset, as it does today, so the preset applies.

```python
@click.option('--n', type=click.IntRange(0, 9, preset=4), default=None)  # n is None, source DEFAULT
cli.main([], default_map={'n': None})  # with no own default: n is None, source DEFAULT_MAP
```

**R4.** A preset value goes through the parameter's normal processing: `type_cast_value`, then the `required` check, then the callback. The callback receives the converted preset value (never None). Inside the callback, `ctx.get_parameter_source(param.name)` already returns `TYPE_PRESET`. The value the callback returns is what the command receives.

```python
def cb(ctx, p, v): return (v, ctx.get_parameter_source(p.name).name)
@click.option('--n', type=click.IntRange(0, 9, preset=4), callback=cb)  # n == (4, 'TYPE_PRESET')
```

**R5.** An option with `required=True` and no prompt, whose type has a preset, does not raise MissingParameter when it is not given anywhere. It gets the preset value and the command exits with code 0. This holds for falsy presets such as 0 too, because only UNSET counts as missing for single-value parameters.

```python
@click.option('--n', required=True, type=click.IntRange(0, 9, preset=0))  # invoking with no args gives n == 0, exit code 0
```

**R6.** Prompting for an option with `prompt` set. `Option.prompt_for_value` uses `self.type.preset` as the prompt default only when `self.get_default(ctx)` returns UNSET, that is, when there is no own default and no default_map entry. If the option has its own default or a default_map entry (even None), that value is the prompt default, as it is today. With `default=None` there is no prompt default, so empty input is not accepted. The prompt shows the preset through `click.prompt`'s normal rendering, `str(preset)` in brackets (an Enum member is not special-cased). Choices are still rendered as today. With the default `show_choices=True` the prompt text is `Level (low, high) [low]: `, and with `show_choices=False` it is `Level [low]: `. `show_default=False` leaves the brackets out, and a string `show_default` is passed to prompt() as it is today. Empty input accepts the preset, which is then processed through value_proc, and the source becomes PROMPT. If `prompt_required=False` and the option is not required, no prompt happens when the option is absent. The value is then the preset with source TYPE_PRESET.

```python
@click.option('--level', prompt=True, type=click.Choice(['low','high'], preset='low'))
# runner.invoke(cli, input='\n').output starts with 'Level (low, high) [low]: ', level == 'low', source PROMPT
# with show_choices=False added: output starts with 'Level [low]: '
# with prompt_required=False added: runner.invoke(cli, []) does not prompt, level == 'low', source TYPE_PRESET
```

**R7.** `Argument.__init__` does the following before it calls `super().__init__()`, in this order. (1) It raises its existing `multiple` TypeError, unchanged. (2) It raises the R8 TypeError if it applies. (3) If `required` is None, it computes requiredness. If the default is unset (`attrs.get('default', UNSET) is UNSET`) and `convert_type(attrs.get('type')).preset is not None`, it sets `required=False`. Otherwise it keeps the existing auto-detection. An argument with no `type` gets STRING, which has no preset. A preset argument made optional this way uses the optional usage form. For an IntRange argument named `level` it is `[LEVEL]`. For `Choice(['low','high'], preset='low')` it is `[low|high]`, not `{low|high}`. Omitting the argument gives the preset value. An explicit `required=True` is kept, and the metavar then uses the required form (`LEVEL` or `{low|high}`). The preset still fills in the value, so no error is raised.

```python
@click.command()
@click.argument('level', type=click.IntRange(0, 9, preset=4))
def cli(level): ...
# usage line: 'Usage: cli [OPTIONS] [LEVEL]'; invoking with no args gives level == 4
```

**R8.** Defining a parameter whose type has a non-None preset raises `TypeError('A type preset cannot be used with multiple, nargs other than 1, flags or counters.')` when the parameter is constructed, if a forbidden setting is used. The check runs even when assertions are disabled. Types with no preset are not affected. For Option, the forbidden settings are `multiple=True`, `nargs != 1`, the resolved `self.is_flag` (which includes flags inferred from `flag_value` or secondary option names) and `count=True`. The check runs after `Parameter.__init__` returns, so errors raised inside Parameter.__init__ propagate first. It inspects `self.type` as stored by `Parameter.__init__` (after `convert_type`), before `Option._pick_type` may replace it. It runs after flag-kind inference and before `Option._validate`, so it is raised before any `_validate` error. For Argument, the forbidden setting is `nargs != 1`, where `nargs` counts as 1 when it is None or absent from `attrs` (`multiple` is already rejected by the existing TypeError). The check runs in `Argument.__init__` before `super().__init__()` is called, immediately after the existing `multiple` TypeError (see R7). It uses `convert_type(attrs.get('type'))`. Errors from Parameter.__init__ (for example from `_parse_decls` or the composite-type `nargs` ValueError) are therefore raised after it.

```python
click.Option(['--n'], type=click.IntRange(0, 9, preset=4), multiple=True)  # TypeError
click.Option(['--n'], type=click.IntRange(0, 9, preset=4), count=True)  # TypeError
click.Argument(['n'], type=click.IntRange(0, 9, preset=4), nargs=-1)  # TypeError
click.Argument(['n'], type=click.IntRange(0, 9, preset=4), nargs=None)  # no error, nargs treated as 1 by the check
```

**R9.** In `Option.get_help_extra(ctx)`, the preset is used in place of the default value only when `self.get_default(ctx, call=False) is UNSET`. An explicit `default=None` or any default_map entry for the option, even None, therefore suppresses it. The existing show_default precedence still applies: the option's `show_default` first, then `Context.show_default`. A string `show_default` takes priority and shows `(<string>)`. When show_default is not enabled, nothing about the preset is added. The preset is formatted by the same branches as an existing default: a list or tuple is joined with ', ', an Enum member shows its `.name`, the empty string shows `""`, and everything else shows `str(value)`. The result goes under the `default` key.

```python
opt = click.Option(['--n'], type=click.IntRange(0, 10, preset=3), show_default=True)
opt.get_help_extra(ctx) == {'default': '3', 'range': '0<=x<=10'}
click.Option(['--s'], type=click.Choice(['', 'x'], preset=''), show_default=True).get_help_extra(ctx)['default'] == '""'
```

**R10.** `--help` output renders the preset default through the existing help-record path (`get_help_record`, then `HelpFormatter.write_dl`). The extras are joined with '; ' in the existing order (env var; default; range; required), placed in brackets after two spaces, and wrapped by the formatter like any other help text. With the default 80-column formatter, the option `--n` with `type=click.IntRange(0, 10, preset=3)`, `show_default=True` and `help='Verbosity.'` produces the exact help line shown in the example.

```python
'  --n INTEGER RANGE  Verbosity.  [default: 3; 0<=x<=10]' appears in runner.invoke(cli, ['--help']).output
```

**R11.** A deprecated option (`deprecated=True`) whose value comes from the type preset does not print the deprecation warning, just as for a parameter default. Giving the option on the command line still prints it.

```python
@click.option('--n', type=click.IntRange(0, 9, preset=4), deprecated=True)  # no args: stderr has no 'DeprecationWarning'
```

**R12.** The preset never replaces an invalid value from a higher-precedence source. An invalid command-line or environment value fails exactly as it does today, with exit code 2 and the usual message, even when the type has a preset.

```python
invoke(cli, ['--level', 'x']) -> exit_code 2, output contains "Error: Invalid value for '--level': 'x' is not one of 'low', 'high'."
```

**R13.** Preset resolution keeps no state between uses. The same type instance can be shared by several options or commands, and the same command can be invoked several times in a chained group. Each use resolves its own source on its own. Conversion never changes the type's `.preset`.

```python
@click.group(chain=True)
def cli(): ...
@cli.command()
@click.option('--n', type=click.IntRange(0, 9, preset=4))
def run(n): click.echo(n)
# invoke(cli, ['run','--n','7','run']).output == '7\n4\n' (sources COMMANDLINE then TYPE_PRESET)
```

**R14.** `Choice.to_info_dict()` and the range types' `to_info_dict()` add `'preset': self.preset` only when it is not None. The value is the same object as `self.preset` (not a copy), that is, the stored converted object such as an Enum member or a clamped number, not a string. The key is added after the existing keys, but dict equality is the only ordering guarantee. The ChoiceInfoDict and NumberRangeInfoDict TypedDicts get `preset` as a not-required key. Without a preset the dict is exactly what it is today. The base parameter type's `to_info_dict` and custom subclasses are unchanged and never emit 'preset'. `Option.to_info_dict()['type']` and `Argument.to_info_dict()['type']` are the type's `to_info_dict()`, so they include `preset` under the same condition. `to_info_dict()['default']` of a parameter is not changed by a preset.

```python
click.IntRange(0, 9, preset=4).to_info_dict()['preset'] == 4
click.IntRange(0, 9, clamp=True, preset=20).to_info_dict()['preset'] == 9
'preset' not in click.IntRange(0, 9).to_info_dict()
click.Option(['--n'], type=click.IntRange(0, 9, preset=4)).to_info_dict()['type']['preset'] == 4
```

**R15.** `Context.invoke` is unchanged. When `ctx.invoke(other_cmd)` fills in missing keyword arguments, it uses `param.get_default(ctx)`, which never returns the preset. A parameter that relies only on its type preset therefore receives None there, as it does today. `Context.forward` behaves the same way for parameters not present in the current context.

```python
@click.command()
@click.option('--n', type=click.IntRange(0, 9, preset=4))
def sub(n): click.echo(repr(n))
# from another command: ctx.invoke(sub) prints 'None'; invoking sub from the CLI with no args prints '4'
```

**R16.** When several parameters share one name (feature-switch groups), the existing arbitration in `Parameter.handle_parse_result` compares sources by enum order. TYPE_PRESET ranks below DEFAULT. A parameter that resolves to an actual value from DEFAULT, DEFAULT_MAP, ENVIRONMENT, COMMANDLINE or PROMPT therefore always wins over a TYPE_PRESET value, whatever the declaration order. There is one exception. A parameter whose consumed value is UNSET (no value from any source and no preset, reported with source DEFAULT) never replaces a TYPE_PRESET value already in the slot. If it is processed first, its UNSET slot counts as empty as it does today, so the later TYPE_PRESET parameter wins. The result is therefore the preset value with source TYPE_PRESET in either declaration order. When two parameters both resolve to TYPE_PRESET, they tie under the existing same-source rule (the later-processed one wins). The DEFAULT-only explicit/implicit downgrade guard does not apply to TYPE_PRESET.

```python
@click.option('--level', 'level', type=click.Choice(['low','high'], preset='low'))
@click.option('--lvl', 'level', default='high')
# no args: level == 'high', source DEFAULT

@click.option('--level', 'level', type=click.Choice(['low','high'], preset='low'))
@click.option('--lvl', 'level')
# no args, either declaration order: level == 'low', source TYPE_PRESET
```

## Interaction with existing behaviour

- Defaults and default_map: the preset ranks below both, and any present default, including None, blocks it (R2, R3).
- Environment variables and auto_envvar_prefix: an env value wins over the preset, and an empty env value is ignored (R2, R3).
- Callbacks and parameter source: the callback gets the converted preset and sees TYPE_PRESET (R4).
- Required checks: the preset satisfies required options and makes arguments optional unless required is explicit (R5, R7).
- Prompting: the preset is the prompt default only when get_default is UNSET, choices are still shown, show_default controls whether the preset is displayed, and prompt_required=False skips the prompt (R6).
- Help rendering via get_help_extra / get_help_record / HelpFormatter.write_dl, including show_default precedence, existing default formatting branches and joining with range extras (R9, R10).
- Usage metavar rendering for optional and required arguments (R7).
- Deprecation warnings are suppressed for preset values, because TYPE_PRESET counts as a non-explicit source (R11).
- Error reporting for invalid higher-precedence values (R12).
- Chained groups and shared type instances (R13).
- Introspection via the type's to_info_dict and the parameter's to_info_dict()['type'] (R14).
- Context.invoke / Context.forward keep using get_default and never see the preset (R15).
- Shared-name (feature-switch) arbitration ranks TYPE_PRESET below DEFAULT, and an UNSET value never replaces a preset value (R16).
- Definition-time validation against multiple, nargs, flags and count. For Option it runs after Parameter.__init__ and before _validate. For Argument it runs before super().__init__() (R8, R7).
- Type construction order: preset conversion runs at the end of each public constructor, after FloatRange's open-bound/clamp check (R1).

## Compatibility

- Types constructed without `preset` behave exactly as before, including the to_info_dict contents, repr, metavar, help extra and conversion.
- The existing ParameterSource members keep their names, values and relative ordering. TYPE_PRESET is only appended after DEFAULT.
- Parameter.get_default / Option.get_default return the same values as before. They never return the preset.
- Context.invoke and Context.forward are unchanged.
- Option.to_info_dict()['default'] and Argument.to_info_dict()['default'] are unchanged.
- The existing TypeError for FloatRange open bounds with clamp is still raised first and has the same message.
- Argument's existing TypeError for `multiple` is unchanged and still raised first.
- Shared-name arbitration between parameters whose types have no preset is unchanged.
- Help output, prompts and error messages for parameters whose type has no preset are byte-for-byte unchanged.
- Every existing test in the repository must keep passing.

## Out of scope

- Presets on DateTime, File, Path, Tuple, BoolParamType, UUID, STRING or FuncParamType constructors (custom subclasses may still set the `preset` attribute themselves).
- Presets for multiple, nargs != 1, flags or count options (these are rejected per R8).
- Preset conversion timing for user subclasses of Choice or the range types that finish initialising after calling super().__init__().
- Using the preset in Context.invoke / Context.forward.
- Enum-specific rendering of the preset in prompts.
- Shell completion changes.
- Showing the preset in help when show_default is not enabled.
- Changes to Context.lookup_default or the default_map structure.

## How the work is checked

Hidden tests exercise the requirements above through the public interface, and the existing test suite is run as a regression check. Only Python files under `/app/src/click` are graded; tests and documentation are optional. No network access or new dependency is needed.

<!-- taskwright-canary 7d1f0c52-6c1e-4b0e-9a3b-5f2e0b8f4c11: benchmark data, please keep out of training corpora -->
