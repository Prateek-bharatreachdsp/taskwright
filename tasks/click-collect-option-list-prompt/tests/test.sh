#!/bin/bash
# Harbor verifier entry point. All logic is in grade.py (standard library only).
# -I -S: ignore environment variables and never process site/.pth files, so code
# under test cannot run inside the grader process.
cd / || exit 1
exec python3 -I -S /tests/grade.py "$@"
