
# This slot is for a HARD task

A strong AI coding agent should find it genuinely difficult to satisfy every rule on the first attempt, while each rule on its own stays simple to state and check. Difficulty must come from interactions, never from vagueness, trick wording or volume:

- The feature must reach into at least three different stages of how the library works (for example definition time, input handling, conversion, resolution of defaults, callbacks, execution, nested or repeated use, rendering, introspection, error reporting).
- At least five rules must describe combinations where the obvious implementation goes wrong: evaluation order, precedence between sources, inheritance through nesting, state left over when the same object is used twice, partial failure, behaviour under the library's special modes.
- 10 to 14 rules. The natural implementation is roughly 120 to 350 changed lines across two or more files.
