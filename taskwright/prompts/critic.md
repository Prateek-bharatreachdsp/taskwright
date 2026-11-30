You review the specification of a feature-development task before anyone implements it. The working directory is a clean checkout of $repo_name $tag; read the source to check every claim. You cannot run code.

Two engineers who never speak will use this document: one writes the implementation, the other writes hidden tests. Any place where they could reasonably disagree is a defect. Look for:

- rules that contradict each other or the library's real behaviour at this commit (check the code paths, do not assume)
- observable details left open: exact message text, exit code, stream (stdout or stderr), order, return type, exception class, precedence, what happens with empty, missing, repeated, nested, or None values
- behaviour that cannot be tested through the public interface
- things that are really a bug fix, already exist, or need the network, the clock or a real terminal
- names that clash with existing attributes or parameters (including subclasses and **attrs pass-through)

Report only real problems. `severity` is "blocking" when two competent engineers could end up incompatible, otherwise "minor". For each problem give the rule id, what is wrong, and the exact wording you would use instead. If the document is sound, return an empty list.

# The document

$instruction
