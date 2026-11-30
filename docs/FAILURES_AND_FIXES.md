# Failures and manual interventions

Per-candidate failures (wrong tests, adjudications, dropped tests) are in [`evidence/REPORT.md`](../evidence/REPORT.md), generated from the run. This page lists what went wrong with the pipeline itself while it was being built, and everything a person or the coding assistant did by hand.

**No task package was edited by hand.** The five packages are exactly what `taskwright generate` wrote, and `taskwright replay` rebuilds them.

## Problems found and fixed in the pipeline

| Problem | How it showed | Fix |
| --- | --- | --- |
| Slim base image lacks `less` | 24 of click's own tests fail at the base commit | installed in the image; baseline must be green 10 of 10 times |
| A nop reward of 0.0 hid a broken environment | nop scored 0.0 while 99 regression tests failed, because the grader's temporary folder was not writable | validation reads per-test results: all regression tests must pass and all feature tests must fail |
| Lint read `--retries 10` as an unpinned package | strict `harbor lint` finding | retries set through the environment |
| Recordings were saved with sorted keys | a later prompt no longer matched on replay | key order is preserved |
| Novelty check rejected new parameters on existing functions | `echo` reported as "already exists" | new parameters and new names are checked separately |
| Models sometimes saved the test file in the repository root | two candidates, one of them rejected for it | the file is moved to the right folder; its content is never changed |
| A model call hung after the laptop slept | a stage waited for 45 minutes | calls time out and retry once |
| Tests added for a surviving mutant did not always reach it | survivors left unexplained in three tasks | a closing round: write a test that really fails, or give a precise reason |
| Image clean-up missed long task names | leftover local images | prefix shortened to match Harbor's naming |

## Manual interventions during generation

1. The key order inside two recordings of the first candidate (`01-design`, `02-critic1`) was restored from the prompt of the call that followed them. The content was compared and is equal.
2. Two recordings of the first candidate (a revision and a second review) were deleted after the novelty check was fixed, because the corrected check no longer asked for that revision.
3. The run was stopped and resumed four times: after sign-in errors, to lower the usage cap and move most roles to cheaper models, after the laptop slept, and to add the closing round. Finished calls were reused each time.
4. Difficulty tiers were added to the plan after the first task, because a small model had solved it on its first try.
5. 71 live calls were made and 59 are in the recordings. The rest were failed sign-ins, connection tests, and calls interrupted or superseded as described above.

## Known gaps

- One of 74 plausible wrong solutions has no test and no "equivalent" verdict from the model: variant S12 of `click-collect-option-list-prompt`. It adds `value == ()` to a condition that already covers every value from a default or default map. Checked by running 768 combinations of command line, environment, default, default map, `required` and type: the value equals `()` only when it comes from a default or default map (40 cases), so the change has no effect in any of them. It is listed as not caught because the model did not classify it.
- The pipeline's models solve their own tasks on the first try when the specification is this explicit. See "Assumptions and limits" in the technical explanation.
