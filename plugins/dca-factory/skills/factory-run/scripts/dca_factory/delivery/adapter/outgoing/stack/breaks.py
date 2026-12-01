"""A break of the production code, as files: the patch a test's break is kept in, a scratch copy of the project to
apply it to, and the tests an adoption wrote itself."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import tempfile
import typing
from .....sharedkernel.adapter.outgoing.profile.profile_files import runs_top
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from ..files.design_files import BREAK_IGNORE
from .commands import LIMITED_TREES, STOPPED_TREES
from .....sharedkernel.adapter.outgoing.platform.files import link, read_raw, write_raw
from .....sharedkernel.adapter.outgoing.platform.paths import at_or_below
from .....sharedkernel.adapter.outgoing.platform.processes import run, run_raw

#: How long one break's run may take, in seconds, where the profile names no `breakTimeout`: long enough for the
#: first break to compile the copy, short of the hours a test that hangs under its break would hold the gate.
BREAK_TIMEOUT = 900


def copy_for_break(cwd: str, copy: str) -> None:
    """The project as a scratch copy for a break: in git the files git sees — tracked, and new ones it does not
    ignore — so a package that happens to be called `build` comes along; outside git, everything but
    the build outputs and the run folder at the project's top level."""
    listed = run_raw(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd)
    if listed.code != 0:
        top = os.path.abspath(cwd)
        ignored = BREAK_IGNORE + (runs_top(),)
        shutil.copytree(cwd, copy, symlinks=True,
                        ignore=lambda folder, names: [n for n in names if n in ignored
                                                      and (os.path.abspath(folder) == top or n in (".git", "node_modules"))])
        return
    # A story's worktree links the pipeline, the runs and the epics to the checkout's own folders; the index
    # still lists the files below such a link. The copy takes the link and nothing below it — a file copied
    # through the link would be copied onto itself. Where the platform makes no link, the copy takes what the link
    # leads to.
    linked = set()
    for name in sorted({n for n in listed.out.decode("utf-8", "replace").split("\0") if n}):
        source, target = os.path.join(cwd, name), os.path.join(copy, name)
        parts = name.split("/")
        if any("/".join(parts[:i]) in linked for i in range(1, len(parts))):
            continue
        if not os.path.lexists(source):
            continue                          # deleted in the tree, still in the index
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.islink(source):
            if not link(os.readlink(source), target):
                if os.path.isdir(source):
                    shutil.copytree(source, target, symlinks=True)
                elif os.path.isfile(source):
                    shutil.copy2(source, target)
            linked.add(name)
        elif os.path.isfile(source):
            shutil.copy2(source, target)


def break_path(runs: str, story_id: str, selector: str) -> str:
    return os.path.join(runs, story_id, "breaks", selector.replace("#", "--").replace("/", "_") + ".patch")


def characterization_tests(runs: str, story_id: str) -> typing.List[str]:
    """The selectors under `## Characterization` in tests.md — the tests the adoption wrote itself."""
    text = read_text(os.path.join(runs, story_id, "tests.md")) if os.path.isfile(os.path.join(runs, story_id, "tests.md")) else ""
    section = text.split("## Characterization", 1)[1].split("\n## ", 1)[0] if "## Characterization" in text else ""
    return [m.group(1) for m in re.finditer(r"^\s*-\s+`?([\w.$]+#[\w$]+)`?", section, re.M)]


def qualify_selector(selector: str, by_selector: typing.Mapping[str, str], cwd: str) -> str:
    """A test named by its simple class (`WidgetTest#shows`) as the table names it, or with the package its file
    declares: the report the gate reads names the class in full."""
    cls, _, method = selector.partition("#")
    if "." in cls:
        return selector
    for known in by_selector:
        known_cls, _, known_method = known.partition("#")
        if known_method == method and known_cls.rsplit(".", 1)[-1] == cls:
            return known
    for root, dirs, files in os.walk(cwd):
        dirs[:] = [d for d in dirs if d not in BREAK_IGNORE]
        for name in files:
            if os.path.splitext(name)[0] == cls:
                package = re.search(r"^\s*(?:package|namespace)\s+([\w.]+)", read_text(os.path.join(root, name)), re.M)
                if package:
                    return f"{package.group(1)}.{cls}#{method}"
    return selector


def break_patch(runs: str, story_id: str, selector: str) -> typing.Optional[str]:
    """The break a selector has — under its full name or its simple class —, or None."""
    patch = break_path(runs, story_id, selector)
    if not os.path.isfile(patch):
        short = selector.split("#")[0].rsplit(".", 1)[-1] + "#" + selector.split("#", 1)[-1]
        patch = break_path(runs, story_id, short) if os.path.isfile(break_path(runs, story_id, short)) else patch
    return patch if os.path.isfile(patch) else None


def apply_break(copy: str, scratch: str, patch: str, reverse: bool = False) -> typing.Tuple[int, str]:
    """`git apply` of a break on the scratch copy (`-R` to take it back): (exit code, what git said). An editor on
    Windows writes the patch with CRLF, which git reads as part of each line — retried with LF."""
    args = ["git", "apply", "--whitespace=nowarn"] + (["-R"] if reverse else [])
    applied = run(args + [os.path.abspath(patch)], copy)
    raw = read_raw(patch)
    if applied.code != 0 and b"\r\n" in raw:
        unix = os.path.join(scratch, "break.patch")
        write_raw(unix, re.sub(rb"\r+\n", b"\n", raw))
        applied = run(args + [unix], copy)
    return applied.code, (applied.err or applied.out).strip()


@contextlib.contextmanager
def break_copy(cwd: str, limit: int = BREAK_TIMEOUT) -> typing.Iterator[typing.Tuple[str, str]]:
    """One scratch copy of the project for every break of a gate run (WP-148): the first break compiles it, the ones
    after it build on that. Every command on it runs under <limit> seconds. Removed afterwards; the tree is never
    touched."""
    scratch = tempfile.mkdtemp(prefix="dca-break-")
    real = os.path.realpath(scratch)
    LIMITED_TREES[real] = limit
    try:
        copy = os.path.join(scratch, "tree")
        copy_for_break(cwd, copy)
        yield copy, scratch
    finally:
        LIMITED_TREES.pop(real, None)
        for tree in [t for t in STOPPED_TREES if at_or_below(t, real)]:
            STOPPED_TREES.pop(tree, None)
        shutil.rmtree(scratch, ignore_errors=True)


def break_limit(profile: typing.Mapping[str, typing.Any]) -> int:
    """The profile's `breakTimeout` in seconds, else `BREAK_TIMEOUT`."""
    try:
        return int(profile.get("breakTimeout") or BREAK_TIMEOUT)
    except (TypeError, ValueError):
        return BREAK_TIMEOUT


def stopped_at(copy: str) -> typing.Optional[int]:
    """The limit a command on <copy> ran past since the last ask, else None — asking clears it."""
    return STOPPED_TREES.pop(os.path.realpath(copy), None)
