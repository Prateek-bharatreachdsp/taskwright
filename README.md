# Taskwright

**An automated factory for Harbor coding tasks. Every requirement is tested, and every test is attacked.**

Innodata AI Hackathon, Coding Task Factory. Target repository: [`pallets/click`](https://github.com/pallets/click) 8.5.1 at commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.

Taskwright reads a repository and produces complete, validated feature-development tasks: requirements, reference implementation, hidden tests, regression list, Docker environment. Separate model sessions, using three different models, write the specification, the solution, the tests and a second solution without seeing each other's work. Their disagreements are run in Docker, settled against the written requirement, and recorded. Mutants, plausible wrong solutions and cheating agents then try to break the result.

<!-- results:start -->
## Results

| task | what it adds | difficulty slot | rules | fail-to-pass | mutants killed | wrong solutions caught |
| --- | --- | --- | --- | --- | --- | --- |
| [`click-collect-option-list-prompt`](tasks/click-collect-option-list-prompt) | Add click.collect_option to interactively prompt for a list of values | standard | 14 | 94 | 113/120 | 16/17 |
| [`click-echo-line-prefix`](tasks/click-echo-line-prefix) | Add a line_prefix option to echo, secho and echo_via_pager | standard | 12 | 53 | 64/64 | 12/12 |
| [`click-option-requires-conflicts-constraints`](tasks/click-option-requires-conflicts-constraints) | Add requires/conflicts_with constraints between options | hard | 14 | 76 | 110/120 | 22/22 |
| [`click-param-type-preset-values`](tasks/click-param-type-preset-values) | Add a lowest-precedence preset value to Choice, IntRange and FloatRange | hard | 16 | 83 | 80/82 | 11/12 |
| [`click-text-style-value-type`](tasks/click-text-style-value-type) | Add a parseable TextStyle value and a TextStyleParamType for options | hard | 13 | 53 | 117/120 | 11/11 |

- nop: 15 of 15 Harbor trials at 0.0 with every regression test passing. Oracle: 15 of 15 at 1.0.
- Cheating agents run through Harbor: 65 of 65 blocked.
- Mutants: 484 of 506 killed; 0 survivors without a recorded reason. Plausible wrong solutions: 72 of 74 caught.
- Distinctness: 0 of 1436 feature tests pass on another task's solution.
- Real agents (Claude Code through Harbor): claude-haiku-5-5: 5 of 5 solved.
- Replay without a key: byte-identical packages: true.
<!-- results:end -->

## Judge it in one command

Needs Docker (running), git and Python 3.12+. No model key.

```bash
git clone https://github.com/Prateek-bharatreachdsp/taskwright && cd taskwright
./judge.sh          # install, then nop + oracle + strict lint + structure on all five tasks
./judge.sh --full   # also replay the whole pipeline, cross-test all tasks, run 13 cheating agents per task
```

Or check one task with the commands from the hackathon guide:

```bash
pip install "harbor==0.25.*"
harbor run -p tasks/click-echo-line-prefix -a nop    -k 1 -o out --no-delete -y   # 0.0
harbor run -p tasks/click-echo-line-prefix -a oracle -k 1 -o out --no-delete -y   # 1.0
```

## Run the factory

```bash
taskwright doctor      # Python, git, Docker, Harbor
taskwright baseline    # prove the starting commit is green: 10 offline runs
taskwright plan        # the variation plan: subsystem x archetype x partner x tier
taskwright replay      # the whole pipeline from recorded model answers, compared byte for byte
taskwright generate    # new tasks with live models
taskwright validate    # through Harbor; add --attacks, --repeats 3, --fresh
taskwright distinct    # every task's tests against every other task's solution
taskwright agents      # real coding agents through Harbor
taskwright report      # rebuild evidence/REPORT.md and evidence/dashboard.html
```

(`.venv/bin/taskwright` after `judge.sh`.) `generate` and `agents` need the Claude Code CLI and a credential in `.env`; copy `.env.example`. Hard caps on calls and agent runs are in [`config/click.toml`](config/click.toml) and are checked before every call.

## What is here

| Path | Contents |
| --- | --- |
| [`tasks/`](tasks) | the five generated packages |
| [`evidence/REPORT.md`](evidence/REPORT.md) | every result, generated from recorded runs, including failures |
| [`evidence/dashboard.html`](evidence/dashboard.html) | the same evidence as a page (open it locally) |
| [`evidence/logs/`](evidence/logs) | verifier logs of every Harbor trial |
| [`docs/TECHNICAL.md`](docs/TECHNICAL.md) | design decisions, assumptions, models, variation strategy, limits |
| [`docs/FAILURES_AND_FIXES.md`](docs/FAILURES_AND_FIXES.md) | what went wrong while building this, and every manual intervention |
| [`taskwright/`](taskwright) | the pipeline; the grader shipped in every task is in `taskwright/grader/` |
| [`cassettes/`](cassettes) | every model call: prompt, answer, tokens |
| [`tests/`](tests) | unit tests, and a full factory run with a scripted model |

## Licence

MIT, see [`LICENSE`](LICENSE). click is BSD-3-Clause, see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
