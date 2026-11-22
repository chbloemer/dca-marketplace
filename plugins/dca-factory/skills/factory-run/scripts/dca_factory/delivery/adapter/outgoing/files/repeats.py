"""What a story wrote twice: the lines its change added that stand more than once in the project — a sentence, a
literal, a list of bounds written out again, or a copy of what already stood elsewhere —, for the tidy stage to lift
into one place. Read from the change and the tree, not judged."""

from __future__ import annotations

import os
import re
import subprocess
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir

#: A line shorter than this says too little to be a repeat worth lifting (a brace, `Ok(())`, a short import).
SHORTEST = 28
#: A code line this long that stands twice is a list or an expression written out again (bounds, a match arm, a call).
LONG_CODE = 70
#: What a person reads: a comment, or a text in quotes long enough to be a sentence.
SAID = re.compile(r"^(//|#(?!\[)|/\*|\*|--)|\"[^\"]{18,}\"|'[^']{18,}'")
#: Lines that repeat by the language's own shape, never by a decision written twice.
SHAPE = re.compile(r"^(use |import |from |package |namespace |#\[|@|//\s*$|///\s*$|\*\s*$|[})\];,\s]*$)")


def added_lines(cwd: str, base: str) -> typing.List[typing.Tuple[str, str]]:
    """(path, line) of every line the change added since <base>: the tracked files' diff and the untracked files
    whole."""
    found: typing.List[typing.Tuple[str, str]] = []
    done = subprocess.run(["git", "diff", "--unified=0", "--no-color", base, "--"], cwd=cwd, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    path = ""
    for line in done.stdout.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("+") and not line.startswith("+++") and path:
            found.append((path, line[1:]))
    others = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=cwd, capture_output=True,
                            text=True, encoding="utf-8", errors="replace").stdout.splitlines()
    for rel in others:
        if rel.startswith(".dca-factory/"):
            continue
        try:
            found += [(rel, line) for line in read_text(os.path.join(cwd, rel)).splitlines()]
        except Exception:                                   # a binary or unreadable file adds no line
            continue
    return found


def repeats(cwd: str, runs: str, story_id: str) -> typing.List[typing.Tuple[str, int, typing.List[str]]]:
    """(line, how often, where) for every added line that stands twice or more in the project — twice in the change,
    or once in it beside a copy that already stood —, the most frequent first."""
    base_file = os.path.join(evidence_dir(runs, story_id), "base-tree")
    base = read_text(base_file).strip() if os.path.isfile(base_file) else "HEAD"
    untracked = set(subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=cwd,
                                   capture_output=True, text=True, encoding="utf-8",
                                   errors="replace").stdout.splitlines())
    added: typing.Dict[str, typing.List[str]] = {}
    for path, line in added_lines(cwd, base if base and base != "none" else "HEAD"):
        said = line.strip()
        if len(said) < SHORTEST or SHAPE.match(said) or path.startswith(".dca-factory/"):
            continue
        if not SAID.search(said) and len(said) < LONG_CODE:
            continue                       # a short code line repeats by the language's shape, not by a decision
        added.setdefault(said, []).append(path)
    standing = tracked_places(cwd, list(added))
    found = []
    for said, paths in added.items():
        places = standing.get(said, []) + [p for p in paths if p in untracked]
        if len(places) > 1:
            found.append((said, len(places), sorted(set(places))))
    return sorted(found, key=lambda row: (-row[1], row[0]))


def tracked_places(cwd: str, lines: typing.Sequence[str]) -> typing.Dict[str, typing.List[str]]:
    """{line: [path, …]} — each tracked file of the working tree a line stands in, once per time it stands there; the
    pipeline's own files left out."""
    found: typing.Dict[str, typing.List[str]] = {}
    if not lines:
        return found
    wanted = set(lines)
    done = subprocess.run(["git", "grep", "-F", "-I", "--no-color", "--null", "-H", "-f", "-", "--", "."],
                          cwd=cwd, input="\n".join(lines) + "\n", capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    for row in done.stdout.splitlines():
        path, _, text = row.partition("\0")
        said = text.strip()
        if said in wanted and not path.startswith(".dca-factory/"):
            found.setdefault(said, []).append(path)
    return found
