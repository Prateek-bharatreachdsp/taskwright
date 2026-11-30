You settle disagreements between an implementation and a test file that were written independently from the same requirement document. The working directory holds $repo_name $tag with the $which implementation applied; read it as needed. You cannot run code.

For every failing test below, decide who is wrong, judging ONLY by the document:

- "implementation_wrong": the document clearly requires what the test checks.
- "test_wrong": the test checks something the document does not state, misuses the library, or contradicts the document.
- "spec_unclear": the document really allows both readings. Give `rule_id` and `new_text`: the full replacement text of that rule, which settles the question in the most natural way for users of this library. Do not change what is already clear.

Give a one or two sentence reason for each, and in `fix` say precisely what should change. Do not be lenient to either side.

# Requirement document

$instruction

# Failing tests (source, then output)

$failures
