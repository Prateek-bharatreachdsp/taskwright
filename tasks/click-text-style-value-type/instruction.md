# Add a parseable TextStyle value and a TextStyleParamType for options

Add `click.TextStyle`, an immutable value that holds the arguments `click.style()` accepts. It parses from a compact spec such as "fg:red bg:#0a0b0c bold no-italic" and prints back to a canonical spec that round-trips. It can be merged with another style and applied to text. `click.style()` (and so `click.secho()`) gets a `text_style` parameter. Add `click.TextStyleParamType(base=None)` so users can choose output styles through options, arguments, environment variables, defaults and prompts. Each converted value is layered on the type's base style. Help and prompt default previews show the canonical form of the value the command would actually receive.

## Context

The repository in `/app` is `pallets/click` at release 8.5.1. Change the library source under `/app/src/click`. CLIs often let users customise colours, for example `--error-style "fg:red bold"` or `MYTOOL_HEADER_STYLE`. Today each project writes its own parser for this, maps the result onto style() keyword arguments, and gets inconsistent errors and help output. A first-class value type with a canonical form makes such options validate, document and round-trip the same way across tools.

## Public interface

- `class TextStyle(*, fg: int | tuple[int, int, int] | str | None = None, bg: int | tuple[int, int, int] | str | None = None, bold: bool | None = None, dim: bool | None = None, underline: bool | None = None, overline: bool | None = None, italic: bool | None = None, blink: bool | None = None, reverse: bool | None = None, strikethrough: bool | None = None)`: An immutable, hashable value holding style fields. All constructor arguments are keyword-only. Each field is readable as an attribute with the same name. None means 'not set'. Stored colour values are always a plain str, a plain int or a tuple of three plain ints.
- `@classmethod parse(cls, value: str) -> TextStyle`: Parse a whitespace-separated style spec. Raises ValueError with the exact messages given in the rules.
- `merge(self, other: TextStyle) -> TextStyle`: Return a new TextStyle. Each field is other's value if other's field is not None, otherwise self's value. Neither operand is changed.
- `to_kwargs(self) -> dict[str, t.Any]`: Return a new dict that holds only the fields that are not None, keyed by field name, suitable for click.style(**kwargs).
- `apply(self, text: t.Any, reset: bool = True) -> str`: Return exactly click.style(text, text_style=self, reset=reset).
- `style(text, fg=None, bg=None, bold=None, dim=None, underline=None, overline=None, italic=None, blink=None, reverse=None, strikethrough=None, reset=True, text_style: TextStyle | str | None = None) -> str`: New parameter giving a base style. It is a normal positional-or-keyword parameter added after reset, and callers should pass it by keyword. Explicit colour or attribute arguments that are not None override its fields. click.secho forwards it through **styles.
- `class TextStyleParamType(ParamType[TextStyle, str]); __init__(self, base: TextStyle | str | None = None) -> None; name = "style"; attribute base: TextStyle`: Parameter type that converts specs (or TextStyle instances) to TextStyle, layered on `base`. `self.base` is set once in __init__ and is always a TextStyle: TextStyle() when None was given, the parsed value when a str was given, and the very same object (identity preserved) when a TextStyle was given. It is read-only by convention; the type itself never reassigns it.

## Requirements

**R1.** TextStyle construction validates its fields. For fg/bg it accepts: a str (including str subclasses) that is exactly one of the colour names click.style supports (black, red, green, yellow, blue, magenta, cyan, white, reset, bright_black, bright_red, bright_green, bright_yellow, bright_blue, bright_magenta, bright_cyan, bright_white; case-sensitive); an int (including int subclasses other than bool) in 0..255; or a tuple or list of exactly three such ints, each in 0..255. Accepted values are stored normalised: a plain str, a plain int, or a tuple of three plain ints. Any other non-None colour raises ValueError with the message "Unknown color {value!r}". This includes a bool, an out-of-range int, a list or tuple of the wrong length, and a list or tuple containing a bool, a non-int or an out-of-range element. The eight attribute fields must be True, False or None; any other value (including 0 and 1) raises TypeError. Instances are immutable: setting or deleting any attribute, including names that are not fields, raises AttributeError. copy.copy and copy.deepcopy return an equal instance. Two TextStyles are equal exactly when all ten fields are equal, and equal instances have equal hashes. Comparing with a non-TextStyle: `ts == 5` is False and `ts != 5` is True. No ordering is defined: `ts < ts` raises TypeError.

```python
s = click.TextStyle(fg=[255, 0, 0], bold=True)
assert s.fg == (255, 0, 0) and type(s.fg) is tuple
assert s == click.TextStyle(fg=(255, 0, 0), bold=True)
assert hash(s) == hash(click.TextStyle(bold=True, fg=(255, 0, 0)))
assert copy.deepcopy(s) == s and (s == 5) is False and (s != 5) is True
click.TextStyle(fg='Red')        # ValueError: Unknown color 'Red'
click.TextStyle(fg=(1, 2))       # ValueError: Unknown color (1, 2)
click.TextStyle(fg=(True, 0, 0)) # ValueError
click.TextStyle(fg=256)          # ValueError: Unknown color 256
click.TextStyle(bold=1)          # TypeError
s.bold = False                   # AttributeError
s.extra = 1                      # AttributeError
```

**R2.** TextStyle.parse splits the input with str.split() (any whitespace) and handles the tokens left to right. Tokens match case-insensitively. 'bold', 'dim', 'underline', 'overline', 'italic', 'blink', 'reverse' and 'strikethrough' set that field to True. The same word prefixed with 'no-' sets it to False. 'fg:X' and 'bg:X' set the colour. X is valid when, after lowercasing, it is a supported colour name (stored lowercase); or it consists only of ASCII digits 0-9 and its integer value is <= 255 (stored as an int; leading zeros are allowed); or it is '#' followed by exactly six hex digits (stored as an RGB tuple). Signs, underscores, whitespace and non-ASCII digits are not digits here, so 'fg:+5' and 'fg:-1' are invalid colours. An empty or whitespace-only spec gives TextStyle() with every field None.

```python
s = click.TextStyle.parse('  FG:Bright_Red  bg:#FFaa00 Bold no-italic')
assert s == click.TextStyle(fg='bright_red', bg=(255, 170, 0), bold=True, italic=False)
assert click.TextStyle.parse('fg:007').fg == 7
assert click.TextStyle.parse('') == click.TextStyle()
assert click.TextStyle.parse(' \t\n ') == click.TextStyle()
```

**R3.** TextStyle.parse raises ValueError for the first bad token from the left. The message quotes the text as written in the input (original case) using repr. Each token is checked in this order: (1) classification: a token that is neither an attribute word, a 'no-' attribute word, nor an fg:/bg: token gives "Unknown style token 'TOKEN'."; (2) value validation: for fg:/bg: tokens, an invalid colour value (including an empty one, an int above 255, a signed number or a bad hex form) gives "Unknown color 'X'.", where X is the text after the first colon; (3) duplication: only a token that passed (1) and (2) is checked, and if it sets a field already set earlier in the same spec, with any value, it gives "Style field 'NAME' is set more than once.", where NAME is the field name (fg, bg, bold, ...). So 'fg:red fg:pink' gives "Unknown color 'pink'.", while 'fg:red fg:blue' and 'bold no-bold' give the duplicate-field error.

```python
for spec, msg in [('fg:Pink', "Unknown color 'Pink'."), ('fg:300', "Unknown color '300'."), ('bg:', "Unknown color ''."), ('fg:-1', "Unknown color '-1'."), ('Blod fg:nope', "Unknown style token 'Blod'."), ('bold dim no-bold', "Style field 'bold' is set more than once."), ('fg:red fg:pink', "Unknown color 'pink'."), ('fg:red fg:', "Unknown color ''."), ('fg:red FG:blue', "Style field 'fg' is set more than once.")]:
    with pytest.raises(ValueError, match=re.escape(msg)): click.TextStyle.parse(spec)
```

**R4.** str(TextStyle) is its canonical spec. It holds one token per set field, in the order fg, bg, bold, dim, underline, overline, italic, blink, reverse, strikethrough, joined by single spaces. Colour names appear as stored, ints in decimal without leading zeros, and tuples as '#rrggbb' in lowercase hex. True fields appear as the bare word and False fields as 'no-' plus the word. An empty style gives ''. TextStyle.parse(str(s)) == s for every valid s. repr(s) is 'TextStyle(' + repr(str(s)) + ')'. to_kwargs() returns only the fields that are not None, and TextStyle(**s.to_kwargs()) == s. a.merge(b) takes each field from b when b's field is not None, otherwise from a.

```python
s = click.TextStyle(italic=False, bg=12, fg=(10, 11, 255), bold=True)
assert str(s) == 'fg:#0a0bff bg:12 bold no-italic'
assert s.to_kwargs() == {'fg': (10, 11, 255), 'bg': 12, 'bold': True, 'italic': False}
assert repr(click.TextStyle(dim=True)) == "TextStyle('dim')"
assert str(click.TextStyle()) == ''
assert click.TextStyle.parse('fg:red bold').merge(click.TextStyle.parse('no-bold underline')) == click.TextStyle.parse('fg:red no-bold underline')
```

**R5.** click.style(text, ..., text_style=X) accepts a TextStyle, a str (parsed with TextStyle.parse, so a bad spec raises its ValueError), or None. Any other type raises TypeError; tests may check only the exception class. text_style is validated before any ANSI output is built. The result equals click.style(text, reset=reset, **merged), where merged is X.to_kwargs() updated with every explicit colour or attribute argument that is not None. An explicit argument passed as None does not clear a field of text_style. TextStyle.apply(text, reset) returns the same string. click.secho passes text_style through to style. When text_style is None, style output is unchanged byte for byte.

```python
assert click.style('x', text_style='fg:red bold', bold=False, underline=None) == click.style('x', fg='red', bold=False)
assert click.TextStyle.parse('dim').apply('y', reset=False) == click.style('y', dim=True, reset=False)
with pytest.raises(TypeError): click.style('x', text_style=5)
with pytest.raises(ValueError): click.style('x', text_style='fg:pink')
```

**R6.** TextStyleParamType(base) accepts a TextStyle, a str or None as base. A str base is parsed at construction time, so an invalid base raises the parse ValueError when the type is created. Any other base type raises TypeError at construction. self.base is set once in __init__; a TextStyle passed as base is stored as the same object (this is safe because TextStyle is immutable). type.convert(value, param, ctx) works like this: a str is parsed and the result is self.base.merge(parsed); a TextStyle instance gives self.base.merge(value); any other value fails (R7). None never reaches convert, because ParamType.__call__ returns None for None. Its name is 'style', so an option with no explicit metavar shows 'STYLE' in help (for example '--color STYLE'). Conversion never changes or reassigns self.base and never changes the input object, so one instance can be shared by several parameters and commands, and one command can be invoked many times, with no value carrying over between them.

```python
b = click.TextStyle(bold=True)
assert click.TextStyleParamType(base=b).base is b
T = click.TextStyleParamType(base='bold fg:blue')
assert T.convert('fg:red', None, None) == click.TextStyle(fg='red', bold=True)
assert T.convert(click.TextStyle(bold=False), None, None) == click.TextStyle(fg='blue', bold=False)
assert T.base == click.TextStyle.parse('fg:blue bold')
assert click.TextStyleParamType().base == click.TextStyle()
with pytest.raises(TypeError): click.TextStyleParamType(base=5)
with pytest.raises(ValueError): click.TextStyleParamType(base='fg:pink')
```

**R7.** A conversion failure goes through ParamType.fail, so it raises BadParameter. For an invalid str the message is "{value!r} is not a valid style: {parse message}". For a value that is neither str nor TextStyle the message is "{value!r} is not a valid style: expected a string or TextStyle.". The same applies whatever the source: command line, environment variable, default_map or default. On the command line the result is the usual usage error with exit code 2.

```python
@click.command()
@click.option('--color', type=click.TextStyleParamType())
def cli(color): pass
r = CliRunner().invoke(cli, ['--color', 'fg:pink'])
assert r.exit_code == 2
assert "Error: Invalid value for '--color': 'fg:pink' is not a valid style: Unknown color 'pink'." in r.output
with pytest.raises(click.BadParameter, match=re.escape('5 is not a valid style: expected a string or TextStyle.')):
    click.TextStyleParamType().convert(5, None, None)
```

**R8.** TextStyleParamType.split_envvar_value splits on ',' instead of whitespace, strips each piece, and drops pieces that are empty after stripping. Click calls it, as it already does, for envvars of options with multiple=True or nargs != 1, and for default_map strings of parameters with nargs != 1. For nargs != 1 the resulting pieces are used as in existing behaviour (batched by nargs when multiple=True). So for an option with multiple=True, STYLES='fg:red bold, ,bg:blue,' gives two values. An envvar that yields no pieces, such as ',', gives () for a non-required multiple=True option: it is not treated as unset, the default is not used, and no error is raised. For a required option the same envvar raises MissingParameter (exit code 2), because () counts as missing. For a single-value option the envvar is not split: the whole string is parsed, so 'fg:red, bold' fails with "'fg:red, bold' is not a valid style: Unknown color 'red,'.". As in existing behaviour, an empty envvar counts as unset and the next source applies. A default_map str for an option with multiple=True and nargs == 1 is not split and keeps today's behaviour: a usage error (exit code 2) containing "Invalid value for '--s': Value must be an iterable.", and the type's convert is not called. A default_map list of strs is converted item by item. Whatever the source, every value that is actually converted has the base merged in.

```python
@click.command()
@click.option('--s', multiple=True, envvar='STYLES', type=click.TextStyleParamType(base='italic'))
def cli(s): click.echo(repr(s) if not s else ' | '.join(map(str, s)))
r = CliRunner().invoke(cli, env={'STYLES': 'fg:red bold, ,bg:blue,'})
assert r.output == 'fg:red bold italic | bg:blue italic\n'
assert CliRunner().invoke(cli, env={'STYLES': ','}).output == '()\n'
r = CliRunner().invoke(cli, default_map={'s': 'fg:red'})
assert r.exit_code == 2 and "Invalid value for '--s': Value must be an iterable." in r.output
assert CliRunner().invoke(cli, default_map={'s': ['fg:red', 'dim']}).output == 'fg:red italic | dim italic\n'
```

**R9.** When no source supplies a value (no command line value, envvar, default_map entry or default), existing behaviour is unchanged. The callback and ctx.params get None for a single-value parameter, or () for multiple=True or nargs=-1. The base is not applied, because convert is not called. The base is merged only into values that are actually converted.

```python
@click.command()
@click.option('--a', type=click.TextStyleParamType(base='bold'))
@click.option('--m', multiple=True, type=click.TextStyleParamType(base='bold'))
def cli(a, m): click.echo(repr((a, m)))
assert CliRunner().invoke(cli, []).output == '(None, ())\n'
```

**R10.** Help default display in Option.get_help_extra. The decision whether to show a default at all is unchanged: option show_default (or ctx.show_default when the option's is None) must be truthy, and the default, taken from default= or ctx.default_map as get_default(ctx, call=False) already does, must not be None. Branches are checked in this order: (1) a str show_default shows '(that string)' as before; (2) a default for which inspect.isfunction is true shows '(dynamic)' as before; (3) the canonical branch; (4) all existing branches in their existing order. The canonical branch applies only when isinstance(option.type, TextStyleParamType) (subclasses included), the option is neither a flag nor a count, nargs == 1, and either (a) multiple is False and the default is neither a list nor a tuple, or (b) multiple is True and the default is a list or tuple. In case (a) the text after 'default: ' is str(option.type.convert(default, option, ctx)), which includes the base, and if that canonical form is empty the help shows '[default: ""]'. In case (b) each item is converted the same way and the canonical strs are joined with ', '. An item whose canonical form is empty contributes an empty string to the join. If the joined result is empty (for example an empty list), no default is shown, as before. If type.convert raises any Exception (BadParameter or otherwise) for the default or any item, the canonical branch is abandoned and the existing rendering is used for the whole default (for example str(default) for a str, ', '.join(str(d) for d in default) for a list). A failed conversion never propagates out of get_help_extra. Every other combination keeps the existing rendering, including multiple=True with a str or TextStyle default (str(default)), multiple=False with a list or tuple default (the joined str of its items), and options with nargs != 1.

```python
@click.command()
@click.option('--color', type=click.TextStyleParamType(base='bold'), default='Underline  FG:Red', show_default=True)
@click.option('--many', multiple=True, type=click.TextStyleParamType(base='dim'), default=['fg:red', 'bg:blue'], show_default=True)
@click.option('--bad', multiple=True, type=click.TextStyleParamType(base='dim'), default=['fg:red', 'fg:pink'], show_default=True)
@click.option('--plain', type=click.TextStyleParamType(), default='', show_default=True)
@click.option('--odd', type=click.TextStyleParamType(), default='fg:nope', show_default=True)
def cli(color, many, bad, plain, odd): pass
out = CliRunner().invoke(cli, ['--help']).output
assert '[default: fg:red bold underline]' in out
assert '[default: fg:red dim, bg:blue dim]' in out
assert '[default: fg:red, fg:pink]' in out
assert '[default: ""]' in out
assert '[default: fg:nope]' in out
```

**R11.** Prompt default preview: when click.prompt is called with a TextStyleParamType instance as type and a default that is not None and not a list or tuple (a str or a TextStyle), the canonical preview replaces the raw default only where the existing code would show a default preview, that is, when show_default is truthy and not a str. The preview inside the brackets is then str(type.convert(default, None, None)), with the base merged in; an empty canonical form shows '[]'. show_default=False shows no preview. A str show_default still shows '[(that string)]'. If conversion raises any Exception, the existing preview (via _format_default) is used unchanged. The preview does not depend on hide_input. The confirmation_prompt text is built without a default and is unchanged. This also covers option prompts, which pass the option's type and default. Empty input returns the converted default. If the default is invalid, empty input prints 'Error: ' plus the R7 message and prompts again. Invalid typed input prints 'Error: ' plus the R7 message and prompts again. (With CliRunner, typed input, including an empty line, is echoed after the prompt followed by a newline.)

```python
@click.command()
@click.option('--color', prompt='Color', type=click.TextStyleParamType(base='dim'), default='FG:Green')
def cli(color): click.echo(repr(color))
r = CliRunner().invoke(cli, input='blod\n\n')
assert r.output == "Color [fg:green dim]: blod\nError: 'blod' is not a valid style: Unknown style token 'blod'.\nColor [fg:green dim]: \nTextStyle('fg:green dim')\n"
# click.prompt('C', default=click.TextStyle(fg='green'), type=click.TextStyleParamType(base='bold')) shows 'C [fg:green bold]: '
# click.prompt('C', default='FG:Green', type=click.TextStyleParamType(), show_default=False) shows 'C: '
# click.prompt('C', default='FG:Green', type=click.TextStyleParamType(), show_default='green') shows 'C [(green)]: '
```

**R12.** TextStyleParamType().to_info_dict() returns exactly {'param_type': 'TextStyle', 'name': 'style', 'base': str(self.base)}. So 'base' is '' when no base was given. 'param_type' is derived as in ParamType.to_info_dict (the class name up to 'ParamType'), so it is 'TextStyle' for TextStyleParamType itself; a subclass that does not override to_info_dict gets the value derived from its own class name, plus the same 'base' key. The entry appears unchanged inside Context.to_info_dict() for the parameter's 'type'.

```python
assert click.TextStyleParamType('BOLD fg:Red').to_info_dict() == {'param_type': 'TextStyle', 'name': 'style', 'base': 'fg:red bold'}
assert click.TextStyleParamType().to_info_dict()['base'] == ''
```

**R13.** A default given as a TextStyle instance is converted like any other value: the base is merged in before the callback runs. The value returned from an option callback is what reaches the command (existing behaviour). With nested groups, a parent group option and a subcommand option that share one TextStyleParamType instance each get their own value, built only from their own input and the shared base. Invoking the same command object twice with different arguments gives results that do not depend on the earlier call.

```python
T = click.TextStyleParamType(base='bold')
@click.group()
@click.option('--a', type=T, default=click.TextStyle(fg='red'))
def g(a): click.echo(str(a))
@g.command()
@click.option('--b', type=T, default='no-bold')
def sub(b): click.echo(str(b))
assert CliRunner().invoke(g, ['sub']).output == 'fg:red bold\nno-bold\n'
assert CliRunner().invoke(g, ['--a', 'fg:blue', 'sub', '--b', 'dim']).output == 'fg:blue bold\nbold dim\n'
assert CliRunner().invoke(g, ['sub']).output == 'fg:red bold\nno-bold\n'
```

## Interaction with existing behaviour

- Parameter type conversion: command line, envvar, default_map and default values all pass through TextStyleParamType.convert, with the base merged in. Values that are absent from every source stay None or () (R6, R8, R9, R13).
- Error reporting: conversion failures become BadParameter usage errors with exact messages and exit code 2 (R7).
- Environment variables and default_map: split_envvar_value splits on commas and drops empty pieces wherever click already calls it (multi-value envvars, default_map strings for nargs != 1). Single-value options parse the whole string. An empty envvar counts as unset. A default_map str for multiple=True with nargs == 1 still fails with 'Value must be an iterable.'. An envvar that yields no pieces gives () or MissingParameter for required options (R8).
- Help rendering: Option.get_help_extra shows the canonical converted default for single-value options with non-list defaults and for multiple options with list defaults. This includes the base and default_map defaults. The str show_default and (dynamic) branches take precedence, and the help falls back to the existing rendering when any conversion raises (R10).
- Prompting: _build_prompt shows the canonical converted default only where a default preview would already be shown. hide_input and confirmation prompts are unaffected. Empty input and invalid input go through the existing reprompt loop (R11).
- Introspection: to_info_dict and Context.to_info_dict expose the base (R12).
- Callbacks, nested groups and repeated invocation: the base is merged before callbacks, and a shared type instance carries no state over between parameters or calls (R13).
- Rendering: click.style and secho accept text_style, and explicit arguments that are not None override it (R5).

## Compatibility

- click.style and click.secho produce the same output as before when text_style is not given.
- Help output for options of every other type, including the existing '""', '(dynamic)', enum, bool-flag and custom show_default string displays, is unchanged.
- click.prompt previews for types other than TextStyleParamType are unchanged.
- Envvar and default_map splitting for every other ParamType is unchanged, and default_map strings are still split only for nargs != 1.
- No existing public name changes signature apart from the added text_style parameter on click.style.
- Every existing test in the repository must keep passing.

## Out of scope

- Shell completion for style specs.
- Parsing raw ANSI escape sequences back into a TextStyle.
- Colour names beyond those click.style already supports, and colour formats other than names, 0-255 ints and #rrggbb.
- Pickling support and ordering comparisons for TextStyle.
- Adding text_style to echo_via_pager, progressbar or other termui functions.
- Changing when click splits default_map strings (it still splits them only for nargs != 1), or making default_map strs work for multiple=True options.
- Canonical help or prompt previews for options with nargs != 1, flags or counts, and prompt previews for list or tuple defaults.

## How the work is checked

Hidden tests exercise the requirements above through the public interface, and the existing test suite is run as a regression check. Only Python files under `/app/src/click` are graded; tests and documentation are optional. No network access or new dependency is needed.

<!-- taskwright-canary 7d1f0c52-6c1e-4b0e-9a3b-5f2e0b8f4c11: benchmark data, please keep out of training corpora -->
