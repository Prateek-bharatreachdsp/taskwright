Write the hidden test file for the feature described below. The working directory is a clean checkout of $repo_name $tag WITHOUT the feature; read it to learn the library's conventions and existing tests. You have file tools only and cannot run code. Create exactly one file: `$test_file`.

Rules for the tests:

1. Every requirement R1, R2, ... is covered. Name each test `test_rNN_<what>`, where NN is the two-digit number of the requirement it checks. Write several tests per requirement when it has several observable consequences: normal case, boundary, negative case, and each stated interaction. Aim for 25 to 45 tests in total, counting each function once.
2. Test only what the document states, through the public interface (`import $package` and pytest, plus the library's own test runner). Never assert on private names, internal structure or unspecified wording. If the document gives exact text, assert it exactly. If it does not, do not assert on it.
3. Importing the file must succeed WITHOUT the feature: refer to new names inside test functions, never at module level, in decorators, or in parametrize arguments.
4. Each test must be able to fail for a missing or wrong implementation. Prefer asserting concrete outputs, values, exit codes and exceptions over "does not raise".
5. Also write 3 to 6 tests named `test_r00_<what>` that pin existing behaviour the feature could plausibly break. These must pass both with and without the feature.
6. Deterministic and offline. No network, clock, randomness, sleeping, real terminal or writing outside `tmp_path`. Warnings are errors in this repository.
7. Helper functions at module level are fine. Do not import from other test files.

$instruction
