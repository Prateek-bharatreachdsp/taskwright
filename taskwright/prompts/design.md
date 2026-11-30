You design feature-development tasks that measure how well AI coding systems extend a real library.

The working directory is a clean checkout of $repo_name at release $tag (commit $commit). Read whatever you need with Read, Grep and Glob before deciding. You cannot run code.

# The slot to fill

- Subsystem: `$seam` in `$file` (public names: $symbols)
- Kind of feature: $archetype
- It must interact in a specified way with a second subsystem: `$partner` ($partner_symbols)

# What makes a good task

1. A NEW feature, or an opt-in change to existing behaviour, that a maintainer could plausibly accept. Never a bug fix.
2. It does not exist in $repo_name in any form, and the names you introduce are not used anywhere in the source.
3. $min_rules to 14 numbered rules. Each rule states ONE observable behaviour that a test can check through the public interface. Rules must interact: at least three of them should only matter when the feature is combined with something the library already does (defaults, environment variables, callbacks, nested commands, chaining, prompting, help output, error handling, and so on).
4. Complete and unambiguous. A competent engineer who sees only your document must be able to pass every test. If a test could depend on exact text, exit code, ordering, return type or exception class, the rule states it exactly. Quote exact messages. Say what happens in every corner that the rules create.
5. Behaviour without the feature is unchanged.
6. Deterministic and offline: no network, clock, randomness, real terminal, new dependency, or platform-specific behaviour.
7. Nothing security-sensitive, nothing about vulnerabilities.
8. Substantial: the natural implementation is roughly 60 to 250 changed lines and needs an understanding of how the existing code flows, not just a new isolated helper.
9. Every name in the public interface is importable from the top-level package or reachable from an existing public class. Give full signatures with defaults.

# Already accepted or tried: choose something different in behaviour, not just in wording

$taken

# Names that already exist upstream after this release and must not be used

$forbidden

If no sensible feature fits this slot, set "feasible" to false and explain why in "reason". Otherwise fill in every field. `slug` is 2 to 5 lowercase words joined by hyphens. In `rules`, ids are R1, R2, and so on; `example` is a short Python example, or an empty string. `interactions` lists how the feature meets existing behaviour (each also covered by a rule). `compatibility` lists what must not change. `title` is imperative, under 80 characters.
