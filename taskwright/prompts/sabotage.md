The working directory holds $repo_name $tag with a correct implementation of the feature below. Write deliberately broken variants that a hurried engineer might plausibly ship. Each variant violates exactly ONE numbered requirement in a realistic way (forgotten interaction, wrong precedence, off by one, missed corner, wrong stream, check applied too early or too late) while the rest still works. Cover as many different requirements as you can, one variant each.

Each variant is a single search and replace in one file: `search` is copied exactly from the file, including indentation, and occurs exactly once in it; `replace` is the new text. The result must be valid Python. You cannot run code.

$instruction

# The implementation, as a diff

$patch
