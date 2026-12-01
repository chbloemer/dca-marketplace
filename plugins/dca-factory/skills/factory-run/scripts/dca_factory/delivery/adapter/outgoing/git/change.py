"""A change outside a story, as git holds it: the places a person writes (the backlog, the description) and the
pipeline's own, the staged paths, the index against the working tree — and the reports a parity config names."""

from __future__ import annotations

import glob
import hashlib
import os
import time
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from .....sharedkernel.adapter.outgoing.platform.files import read_raw
from .....sharedkernel.adapter.outgoing.platform.paths import posix
from .....sharedkernel.adapter.outgoing.platform.processes import child_environment, inherited
from .....sharedkernel.adapter.outgoing.profile.profile_files import (
    DEFAULTS, evidence_rel, findings_rel, PLACES_REL, read_profile)
from ....domain.model.change import ImplementationReports, ParityFacts, ParityScenario, Snapshot
from ....domain.model.story_words import Count, Place
from ....domain.model.story_state import Detail
from ..stack.commands import tail, TOOL_FOLDERS
from ..stack.test_reports import read_scenarios, reported_names
from ..files.decision_record_files import project_decisions_rel
from ..files.delivery_files import PIPELINE_DIR
from .repository import git
from ....application.shared.change_index import ChangeIndex
from ....application.shared.parity_reports import ParityReports

#: (folders, files) — or (folders, files, never)
Places = typing.Tuple[typing.Any, ...]


def pipeline_owned() -> typing.Callable[[str], bool]:
    """Whether a path is one the pipeline writes itself, outside any story's commit: under `.dca-factory/`, the
    run folder or the evidence beside it, as the profile places them."""
    runs = (PLACES_REL.get("runs") or DEFAULTS["runs"]).strip("/")
    prefixes = tuple(dict.fromkeys(folder + "/" for folder in (".dca-factory", runs, evidence_rel()) if folder))
    return lambda path: posix(path).startswith(prefixes)


#: Where an install or an update writes its copies: the pipeline itself, its commit hook and the agent tools' skill
#: folders.
INSTALL_PLACES = (PIPELINE_DIR, ".githooks/pre-commit", ".githooks/reference-transaction", ".claude/skills/",
                  ".codex/skills/", ".opencode/skills/", ".agents/skills/")


def installed(path: str) -> bool:
    """Whether a path is a copy the pipeline's install wrote: nothing the project builds, runs or tests."""
    return posix(path).startswith(INSTALL_PLACES)


def rel(key: str) -> str:
    return (PLACES_REL.get(key) or DEFAULTS[key]).strip("/")


def backlog_places() -> typing.Tuple[typing.Tuple[str, ...], typing.Set[str]]:
    """The backlog and the description — what a person writes and nothing the project's checks read: the epics with
    their stories, decisions and findings, the project's findings and decision records, the discovery and the
    description's files. Never the spec, never `docs/` (a project's tests may read what it holds). (folders, files)"""
    folders = {rel("epics"), findings_rel(), project_decisions_rel(), rel("discovery")}
    return (tuple(sorted(f.strip("/") + "/" for f in folders if f and f.strip("/") not in ("", "."))),
            {rel("product"), rel("tech"), rel("domain")})


def people_places() -> typing.Tuple[typing.Tuple[str, ...], typing.Set[str], typing.Tuple[str, ...]]:
    """What a request may write and the factory commits: the backlog and the description (`backlog_places`), and
    beside them the folder the epics lie in with everything in it, `docs/` and the agents' instructions a
    description writes a line into. Never the spec: what holds is merged by the gate that delivers.
    (folders, files, never)"""
    folders, files = backlog_places()
    more = {os.path.dirname(rel("epics")) or rel("epics"), "docs"}
    return (tuple(sorted(set(folders) | {f.strip("/") + "/" for f in more if f.strip("/") not in ("", ".")})),
            files | {"AGENTS.md", "CLAUDE.md"}, (rel("spec") + "/",))


def in_places(path: str, places: Places) -> bool:
    """Whether a path lies in (folders, files[, never])."""
    path = posix(path)
    folders, files, never = (tuple(places) + ((),))[:3]
    return bool((path in files or path.startswith(folders)) and not (never and path.startswith(never)))


def backlog_paths(cwd: str, env: typing.Mapping[str, str]) -> typing.Optional[typing.List[str]]:
    """The staged paths when every one of them is the backlog or the description (`backlog_places`) or the pipeline's
    own protocol, else None. A commit that stages nothing is None: it is checked as any other."""
    code, names = git(cwd, "diff", "--cached", "--name-only", "--no-renames", env=env)
    paths = [p for p in names.splitlines() if p] if code == 0 else []
    if not paths:
        return None
    owned, places = pipeline_owned(), backlog_places()
    return paths if all(in_places(p, places) or owned(p) or installed(p) for p in paths) else None


def pipeline_paths(cwd: str, env: typing.Mapping[str, str]) -> typing.Optional[typing.List[str]]:
    """The staged paths when they are the installed pipeline (`INSTALL_PLACES`) — with its protocol beside it at
    most — else None: an update of the pipeline, nothing of the project's."""
    code, names = git(cwd, "diff", "--cached", "--name-only", "--no-renames", env=env)
    paths = [p for p in names.splitlines() if p] if code == 0 else []
    owned = pipeline_owned()
    return paths if paths and any(installed(p) for p in paths) and all(installed(p) or owned(p) for p in paths) \
        else None


def snapshot(cwd: str, env: typing.Mapping[str, str]) -> Snapshot:
    """The index tree against the working tree. The agent tools' own folders — skill links, a settings file the
    install wrote — are no input to any check, and refusing every commit over them would stop the first commit after
    an install. Nor is what the pipeline writes itself while a runner works: a person's commit is not refused by a
    running factory's protocol."""
    code, _top = git(cwd, "rev-parse", "--show-toplevel", env=env)
    if code:
        return Snapshot(Detail("--staged needs a git repository"), Detail(""), (), Count(0))
    code, tree = git(cwd, "write-tree", env=env)
    if code:
        return Snapshot(Detail(f"the index cannot be written as a tree: {tail(tree, 300)}"), Detail(""), (), Count(0))
    _, unstaged = git(cwd, "diff", "--name-only", env=env)
    _, untracked = git(cwd, "ls-files", "--others", "--exclude-standard", env=env)

    def tooling(path: str) -> bool:
        return any(folder in "/" + path for folder in TOOL_FOLDERS)
    owned = pipeline_owned()
    left = [p for p in unstaged.splitlines() + untracked.splitlines() if p and owned(p)]
    drift = [f"modified, not staged: {p}" for p in unstaged.splitlines() if p and not tooling(p) and not owned(p)] \
        + [f"untracked: {p}" for p in untracked.splitlines() if p and not tooling(p) and not owned(p)]
    return Snapshot(None, Detail(tree), tuple(Detail(d) for d in drift), Count(len(left)))


def parity_facts(config_path: str) -> ParityFacts:
    """A parity config read: its scenario contract and each implementation's reports. The gate's error where the
    config or its contract cannot be read."""
    config = read_profile(config_path)
    if not config:
        raise GateError(f"{config_path}: no parity config (`scenarios:` and `implementation.<name>:` lines)")
    base = os.path.dirname(os.path.abspath(config_path))
    contract = os.path.join(base, config.get("scenarios", ""))
    if not config.get("scenarios") or not os.path.isfile(contract):
        raise GateError(f"{config_path}: `scenarios:` names no readable contract ({contract})")
    digest = hashlib.sha256(read_raw(contract)).hexdigest()[:12]
    scenarios = tuple(ParityScenario(Detail(s["id"]), Detail(s["title"]),
                                     s["runs"].strip().lower() == "always")
                      for s in read_scenarios(contract))
    implementations = []
    for key in sorted(k for k in config if k.startswith("implementation.")):
        paths = sorted(p for p in glob.glob(os.path.join(base, config[key]), recursive=True) if os.path.isfile(p))
        names = reported_names(paths) if paths else {}
        newest = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(os.path.getmtime(p) for p in paths))) \
            if paths else ""
        implementations.append(ImplementationReports(
            Detail(key.split(".", 1)[1]), Detail(config[key]), Count(len(paths)), Detail(newest),
            tuple((Detail(title), Detail(outcome)) for title, outcome in names.items())))
    return ParityFacts(Place(config_path), Detail(config["scenarios"]), Detail(digest), scenarios,
                       tuple(implementations))


class ChangeIndexFiles(ChangeIndex):
    """The index and the working tree of the project <cwd>, as git holds them — inside a commit hook the index of the
    commit being made (its `GIT_INDEX_FILE`, passed on to these git calls alone; no other child inherits it)."""

    def __init__(self, cwd: str) -> None:
        self._cwd = cwd
        self._env = child_environment(inherited("GIT_INDEX_FILE"))

    def backlog_paths(self) -> typing.Optional[typing.List[str]]:
        return backlog_paths(self._cwd, self._env)

    def pipeline_paths(self) -> typing.Optional[typing.List[str]]:
        return pipeline_paths(self._cwd, self._env)

    def snapshot(self) -> Snapshot:
        return snapshot(self._cwd, self._env)

    def head(self) -> typing.Optional[str]:
        code, head = git(self._cwd, "rev-parse", "--short", "HEAD", env=self._env)
        return head if code == 0 else None

    def tree(self) -> str:
        return git(self._cwd, "write-tree", env=self._env)[1]


class ParityReportFiles(ParityReports):
    """The parity configs, each read with the reports it names."""

    def facts(self, config: str) -> ParityFacts:
        return parity_facts(config)
