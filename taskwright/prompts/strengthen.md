The hidden tests in `$test_file` did not notice the deliberately broken implementations listed below. Each one is the correct implementation with a single change. For every item decide, judging only by the requirement document:

- "test": the change violates something the document states. Add one or more tests to `$test_file` that fail with the change and pass without it. Name them `test_rNN_<what>` for the requirement they check.
- "equivalent": no test through the public interface could tell the difference.
- "unspecified": the difference is observable but the document does not settle it, for example internal names, repr text or wording it does not quote.

Be honest: most surviving changes that touch a stated rule deserve a test. Edit only `$test_file`, never weaken or remove existing tests, keep the file importable without the feature, test only through the public interface, and follow the document exactly. The working directory is the repository without the feature. You cannot run code.

# Requirement document

$instruction

# Surviving changes

$survivors
