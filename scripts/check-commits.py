#!/usr/bin/env python3
"""A fix of the plugins names its cause: a `fix(…)` commit that touches `plugins/` carries a `Cause:` line in its
message — why the failure could happen at all, and where it is fixed.

A fix that cannot say why the failure could happen hides it: a retry, a tolerance, a special case or a skip makes the
failure go away and leaves its cause where it was, and the same failure comes back elsewhere. The factory tells every
stage of every project it builds the same and its judge counts a symptom fix as a major; this is the factory's own
commits held to it.

    check-commits.py --range <base>..<head>     every commit in the range (CI)
    check-commits.py --message-file <path>      the commit being made, its staged files (a commit-msg hook)
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import typing

FIX = re.compile(r"^fix(\([^)]*\))?!?:")
CAUSE = re.compile(r"^Cause:\s*\S", re.MULTILINE)
GUARDED = "plugins/"


def refusal(message: str, files: typing.Iterable[str]) -> typing.Optional[str]:
    """Why the commit is refused — None where it is not a fix of the plugins, or names its cause."""
    subject = message.strip().splitlines()[0] if message.strip() else ""
    if not FIX.match(subject) or not any(f.startswith(GUARDED) for f in files):
        return None
    if CAUSE.search(message):
        return None
    return (f"{subject!r} fixes {GUARDED} and names no cause — add a line `Cause: <why it could happen, and where "
            f"it is fixed>` to the message")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          check=True).stdout


def in_range(spec: str) -> typing.List[str]:
    found = []
    for sha in git("rev-list", "--no-merges", spec).split():
        message = git("log", "-1", "--format=%B", sha)
        files = git("diff-tree", "--no-commit-id", "--name-only", "-r", sha).split("\n")
        why = refusal(message, files)
        if why:
            found.append(f"{sha[:12]}: {why}")
    return found


def main(argv: typing.Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--range")
    parser.add_argument("--message-file")
    args = parser.parse_args(argv)
    if args.message_file:
        with open(args.message_file, encoding="utf-8") as handle:
            message = "\n".join(line for line in handle.read().splitlines() if not line.startswith("#"))
        why = refusal(message, git("diff", "--cached", "--name-only").split("\n"))
        found = [why] if why else []
    elif args.range:
        found = in_range(args.range)
    else:
        parser.error("--range or --message-file")
    for line in found:
        print(f"check-commits: {line}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
