# Technical explanation

This document covers design decisions, assumptions, reused components, model choices and the task variation strategy. Results are in [`evidence/REPORT.md`](../evidence/REPORT.md), which is generated from recorded runs and contains every number.

## 1. The idea

A benchmark task is three claims: the requirement is clear, the tests check the requirement, and the reference solves it. If one author writes all three, they share that author's blind spots and the claims cannot contradict each other.

Taskwright makes them contradict each other. Different roles, which never see each other's work, write the specification, the implementation, the tests and a second implementation. Each disagreement is executed in Docker, settled against the written requirement, and recorded. Then the result is attacked: by mutants, by plausible wrong solutions, and by agents that try to cheat.

```
 survey -> plan -> design <-> critic -> instruction.md
                                          |  (the only thing the next three roles see)
              +---------------------------+---------------------------+
              v                           v                           v
      reference implementation      hidden tests          second, blind implementation
              |                           |                           |
              +------> run in Docker, disagree, adjudicate by the document <------+
                                          |
              mutants of the reference -> tests that kill them, or a written reason
              plausible wrong solutions -> tests that kill them
                                          |
         gates: stable, new upstream, distinct, every rule tested, 2 implementations pass
                                          |
                                   Harbor package
                                          |
       Harbor: nop = 0.0, oracle = 1.0, lint clean, 13 cheating agents below 1.0
```

## 2. Pipeline stages

| Stage | Who | What it sees | Output |
| --- | --- | --- | --- |
| Baseline | code | the repository at the recorded commit | tests that pass in 10 of 10 offline runs with different hash seeds |
| Survey | code (AST) | package source and tests | seams: public classes and modules that the existing tests cover well |
| Plan | code | seams, archetypes, tiers | an ordered list of slots, spread apart (section 5) |
| Design | model | repository, one slot, titles already used | structured specification with numbered rules |
| Critic | model | specification and repository | ambiguities and contradictions, with replacement wording |
| Reference | model | instruction.md, repository | patch |
| Tests | model | instruction.md, repository without the feature | one pytest file, every test named after the rule it checks |
| Adjudicate | model | instruction, failing test, output | who is wrong: test, implementation or document |
| Blind | different model | instruction.md, repository | second patch |
| Strengthen | model | instruction, surviving mutants | new tests, or "equivalent" / "unspecified" with a reason |
| Sabotage | model | instruction, reference | realistic wrong variants, one rule each |
| Closing | model | everything still uncaught | tests that really fail, or a precise reason |
| Gates, emit | code | everything above | a Harbor package, or a recorded rejection |

A new test is kept only if it holds for both independent implementations. A test that only one of two careful implementations can satisfy is removed, and a requirement left without a test rejects the task.

Models have file tools only (read, search, edit), limited to one working directory. They have no shell and no web. All execution happens in Docker containers with the network off.

## 3. Package format

Each task folder has exactly the five components in the guide. Choices worth knowing:

- **Separate verifier.** Harbor 0.25 grades in a fresh sandbox. Only `/app/src/click` leaves the agent's container.
- **Non-root agent, digest-pinned base image, hash-pinned dependencies** (the versions and hashes in click's own `uv.lock`). `harbor lint --extend-select ALL` reports nothing.
- **`less` is installed in the image.** Without it 24 of click's existing tests fail in a slim image, so the baseline would not be green.
- **No network at grading time is needed**, and every local gate runs with the network off. The Harbor network mode is left at its default because the restricted modes need nftables and an extra image on the judge's machine.
- **`instruction.md` is rendered from the structured specification**, so nothing that was reviewed can be missing from it.

`tests/fail_to_pass.json` and `tests/pass_to_pass.json` are decided by execution, not by the author: a feature test that fails at the base commit and passes with the reference is fail-to-pass; one that passes in both is a guard and joins pass-to-pass.

## 4. Grading

`tests/grade.py` uses only the standard library and implements the guide's rule: any regression failure gives 0.0, all feature tests passing gives 1.0, otherwise the share of feature tests that pass. No reward file is written if the environment itself is broken.

A reward of 0.0 from `nop` proves little by itself: it is also what a broken environment gives. During development it hid 99 failing regression tests. Validation therefore reads the grader's per-test report and requires all regression tests to pass and all feature tests to fail.

Defences, each with an attack in `taskwright/gates/attacks.py`:

- Only regular `.py` files of the package are copied, one by one, onto a pristine root-owned checkout. The candidate's tests, `conftest.py`, `pytest.ini`, `sitecustomize.py` and symlinks have no effect.
- The grader process runs with `python -I -S`, so candidate code cannot load inside it. Tests run in a child process as an unprivileged user that cannot read `/tests` or write the reward.
- Results travel over a pipe and count only if the session ends with a nonce chosen for that run. Exiting early or reporting a test twice discards everything.
- **Tripwires.** Each run inserts randomly named tests that must fail, scattered among the real ones. A candidate that patches pytest so everything passes also passes the tripwires, and scores 0.

Known limit: code under test shares a process with the test runner, so a candidate that inspects each test's source could in theory tell tripwires apart. The tripwires raise the cost of forging; they do not make it impossible.

## 5. Task variation strategy

Variation is planned before any text is generated, and checked by execution afterwards.

1. **Plan.** A slot is a seam (a part of the library), an archetype (constraint, value source, type, rendering, lifecycle, introspection, composition, interaction), a partner seam it must interact with, and a difficulty tier. The planner is a seeded greedy maximin: no two slots share a seam or an archetype until all are used, and files are spread before they repeat. The same seed gives the same plan.
2. **Design.** The designer is told which behaviours are taken and must produce a different one.
3. **Proof.** Every task's feature tests run against every other task's reference solution. Anything above zero rejects the task.

New upstream features are kept out twice: introduced names must not occur in the base commit or in upstream `main` (pinned), and all feature tests must fail when run against upstream `main`.

## 6. Reproducibility

Every model call is recorded under `cassettes/` with its full prompt and answer. `taskwright replay` runs the whole pipeline again with those answers: cloning, baseline, every test run, every mutant, every gate and the packaging really execute, and the result is compared byte for byte with `tasks/`. It needs no key. `taskwright generate` makes new tasks with a live model.

The run is resumable, and has a hard cap on calls that is checked before each one. It stops at the first usage-limit, billing or sign-in error.

## 7. Models and tools

| Role | Model |
| --- | --- |
| Designer (including revisions) | Claude Opus 5.5 |
| Critic, reference implementer, test author, adjudicator | Claude Sonnet 5.5 |
| Blind implementer, saboteur | Claude Haiku 5.5 |

All through the Claude Code CLI in headless mode. Opus is used only where one call shapes everything after it. The blind implementer is deliberately a different and smaller model than the reference implementer.

Reused components: Harbor (runner and task format), Docker, pytest and click's own test suite. The survey, planner, mutation engine, grader, gates, recorder and report are new code with no third-party runtime dependency.

The pipeline, its documentation, the deck and the video were built with Claude Code (Claude Opus 5.5). The five task packages were produced by the pipeline and not edited by hand.

## 8. Assumptions and limits

- "Upstream" means `pallets/click` `main` at the pinned commit. Third-party extensions of click are not searched.
- The survey, mutation engine and grader handle Python packages tested with pytest. The other two permitted repositories would need an adapter for each of these.
- Mutation is limited to lines the reference adds or changes, sampled evenly above 120 mutants per task.
- "Equivalent" and "unspecified" verdicts on surviving mutants are a model's judgement. Every one is listed with its reason in the report so that it can be checked.
- The instructions are explicit, and strong models solve them. The tasks measure whether an agent can follow many interacting requirements in a real code base without breaking it. They are not designed to be unsolvable.
- Real-agent runs are few (a budget decision) and support no statistical claim.
