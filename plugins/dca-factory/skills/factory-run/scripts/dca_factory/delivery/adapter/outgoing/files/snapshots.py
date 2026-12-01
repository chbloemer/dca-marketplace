"""The checkout's tree at a window's edges: one observation per edge (WP-202), the files a stage and the story changed
read from them, and the ones a hand-over lists."""

from __future__ import annotations

import enum
import hashlib
import os
import re
import shutil
import tempfile
import typing
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir, evidence_rel
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.platform.files import open_raw, open_utf8, write_raw, write_utf8
from .....sharedkernel.adapter.outgoing.platform.processes import child_environment, run, run_raw
from ..git.checkout import Checkout, Checkouts
from ....domain.model.project_path import ProjectPath
from ....domain.model.tree_observation import (
    DELETED as DELETED_DIGEST, Digest, Hashing, ObjectName, ObservedFile, TreeObservation, UNHASHED)


DELETED = DELETED_DIGEST.value


#: The paths every stage window of a pass changed, one per line: what the story's commit takes of the untracked files.
STAGES_MADE = "stages-made.txt"


#: The first line of an observation or a changed-files record that carries no observation, and says why.
NOT_OBSERVED = "# not observed: "
#: The first line of an observation taken without content digests (`FACTORY_SHA256=none`): names only. The observer
#: reads such a file as absent — placeholder digests compare equal and would read as "nothing changed".
NO_HASHES = "# no-sha256-command: names only, no content hashes"
#: The header lines of an observation, and the line after which its untracked paths follow.
HEAD_LINE, TREE_LINE, UNTRACKED_LINE = "# head ", "# tree ", "# untracked"
#: The tree the story's diff is taken against: the tree at its first window's start.
BASE_TREE = "base-tree"


class Edge(enum.Enum):
    """Which edge of a window an observation is taken at — the word in its file name."""

    START = "before"
    END = "after"


def take_tree(cwd: str, checkouts: typing.Optional[Checkouts] = None) -> typing.Optional[str]:
    """A tree object of the project as it is — `git add -A` into a throwaway index, never a commit. The index starts
    as a copy of the checkout's, so a file git tracks although the ignore rules name it (an editor's settings committed
    on purpose) stays in the tree as it is in a commit's, and git hashes only what changed since the checkout's index
    saw it: the base a worktree takes from the main line is a commit's tree, and an empty index would drop the file and
    count it removed by the story."""
    place = (checkouts or Checkouts()).at(cwd)
    if place is None:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        index = os.path.join(scratch, "index")
        env = child_environment({"GIT_INDEX_FILE": index})
        try:
            shutil.copyfile(place.index_file, index)
        except OSError:
            run_raw(["git", "read-tree", "HEAD"], cwd, env=env)   # no HEAD: stays empty
        if run_raw(["git", "add", "-A", "--", "."], cwd, env=env).code != 0:
            return None
        tree = run(["git", "write-tree"], cwd, env=env)
        return tree.out.strip() if tree.code == 0 and tree.out.strip() else None


def git_tree(cwd: str, checkouts: typing.Optional[Checkouts] = None) -> typing.Optional[str]:
    """The tree of the project now, between two edges — a gate inside an open window, the red tree at the test gate."""
    return take_tree(cwd, checkouts)


class Take(enum.Enum):
    """Whether an observation takes the tree object too — at a window's end, and at a start with no base yet."""

    FILES = "files"
    WITH_TREE = "files and tree"


def observe(cwd: str, tree: Take, hashing: Hashing = Hashing.HASHED,
            checkouts: typing.Optional[Checkouts] = None) -> typing.Optional[TreeObservation]:
    """The working tree now: every file under `cwd` git reports as differing from HEAD, with its sha256 or `deleted`,
    whether git tracks it, HEAD — and the tree object where `tree` asks for it. None outside a repository: an empty
    observation would read as "nothing changed", the strongest claim a record can make, from no evidence at all.
    `checkouts` are the run's, so a run asks git where the folder sits once per checkout (WP-202)."""
    listing = run_raw(["git", "-c", "core.fileMode=false", "status", "--porcelain=v2", "--branch", "-z",
                       "-uall", "--", "."], cwd)
    if listing.code != 0:
        return None
    checkouts = checkouts if checkouts is not None else Checkouts()
    place: typing.Optional[Checkout] = checkouts.at(cwd)       # asked only once `status` found a repository
    prefix = place.prefix if place else ""
    local = lambda path: path[len(prefix):] if prefix and path.startswith(prefix) else path
    # the story journals are committed (WP-150), and the pipeline appends to them all the time: no one's change
    protocol = evidence_rel().rstrip("/") + "/"
    files: typing.Dict[str, ObservedFile] = {}
    head: typing.Optional[ObjectName] = None

    def seen(path: str, tracked: bool, code: str) -> None:
        """One listed path; `code` is git's two-letter state, a `D` in it a file gone from the working tree."""
        if not path or path.startswith(protocol):
            return
        full = os.path.join(cwd, path)
        if "D" in code:
            files[path] = ObservedFile(ProjectPath(path), DELETED_DIGEST, tracked)
        elif os.path.isfile(full):
            files[path] = ObservedFile(ProjectPath(path), digest_of(full) if hashing is Hashing.HASHED else UNHASHED,
                                       tracked)
    entries = iter(listing.out.decode("utf-8", "replace").split("\0"))
    for entry in entries:
        if entry.startswith("# branch.oid "):
            oid = entry[len("# branch.oid "):].strip()
            head = ObjectName(oid) if oid and oid != "(initial)" else None
        elif entry.startswith("? "):
            seen(local(entry[2:]), False, "??")
        elif entry[:2] in ("1 ", "u "):
            fields = entry.split(" ", 8 if entry[0] == "1" else 10)
            seen(local(fields[-1]), True, fields[1])
        elif entry.startswith("2 "):
            fields = entry.split(" ", 9)
            origin = local(next(entries, ""))       # -z writes a rename's source as the next entry
            if fields[1][0] == "R" and origin and not origin.startswith(protocol):
                files[origin] = ObservedFile(ProjectPath(origin), DELETED_DIGEST, True)
            seen(local(fields[-1]), True, fields[1])
    taken = take_tree(cwd, checkouts) if tree is Take.WITH_TREE and place else None
    return TreeObservation(tuple(files[path] for path in sorted(files)), head,
                           ObjectName(taken) if taken else None, hashing)


def digest_of(path: str) -> Digest:
    with open_raw(path) as handle:
        return Digest(hashlib.sha256(handle.read()).hexdigest())


def tree_snapshot(cwd: str) -> typing.Optional[typing.Dict[str, str]]:
    """{path: sha256 or `deleted`} of every file under `cwd` that git reports as differing from HEAD, now — or None
    outside a repository."""
    seen = observe(cwd, Take.FILES)
    return digest_map(seen) if seen is not None else None


def digest_map(seen: TreeObservation) -> typing.Dict[str, str]:
    """{path: digest} as the snapshot's readers take it."""
    return {f.place.value: f.digest.value for f in seen.files}


def write_observation(path: str, seen: typing.Optional[TreeObservation]) -> None:
    """One file per edge: the header (HEAD, the tree), the tracked paths, then the untracked ones — `<digest>  <path>`
    per line, the snapshot's shape, so a reader of digests reads it as it always did."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open_utf8(path, "w") as handle:
        if seen is None:
            handle.write(NOT_OBSERVED + "not a git repository, so the tree cannot be compared\n")
            return
        lines = [NO_HASHES] if seen.hashing is Hashing.NAMES_ONLY else []
        lines += [HEAD_LINE + (seen.head.value if seen.head else "none"),
                  TREE_LINE + (seen.tree.value if seen.tree else "none")]
        lines += [f"{f.digest.value}  {f.place.value}" for f in seen.files if f.tracked]
        untracked = [f"{f.digest.value}  {f.place.value}" for f in seen.files if not f.tracked]
        lines += [UNTRACKED_LINE] + untracked if untracked else []
        handle.write("".join(line + "\n" for line in lines))


def read_observation(path: str) -> typing.Optional[TreeObservation]:
    """The observation an edge's file holds, or None when there is none or it carries none (outside git). A file an
    older release wrote (no HEAD line) reads with every path tracked."""
    if not os.path.isfile(path):
        return None
    head: typing.Optional[ObjectName] = None
    tree: typing.Optional[ObjectName] = None
    hashing, tracked = Hashing.HASHED, True
    files = []
    for line in read_text(path).splitlines():
        if line.startswith(NOT_OBSERVED):
            return None
        if line.startswith(NO_HASHES.split(":")[0]):
            hashing = Hashing.NAMES_ONLY
        elif line.startswith(HEAD_LINE) or line.startswith(TREE_LINE):
            value = line.split(" ", 2)[2].strip()
            name = ObjectName(value) if value and value != "none" else None
            head, tree = (name, tree) if line.startswith(HEAD_LINE) else (head, name)
        elif line == UNTRACKED_LINE:
            tracked = False
        else:
            digest, _, name_ = line.partition("  ")
            if name_:
                files.append(ObservedFile(ProjectPath(name_), Digest(digest), tracked))
    return TreeObservation(tuple(files), head, tree, hashing)


def load_snapshot(path: str) -> typing.Optional[typing.Dict[str, str]]:
    """{path: digest} from an observation's file, or None when there is none (or it carries no digests)."""
    seen = read_observation(path)
    return digest_map(seen) if seen is not None and seen.hashing is Hashing.HASHED else None


def snapshot_reason(path: str) -> typing.Optional[str]:
    """Why an observation (or a changed-files record) carries none, from its first line; None when it is a real one or
    there is none."""
    if not os.path.isfile(path):
        return None
    first = (read_text(path).splitlines() or [""])[0]
    if first.startswith(NOT_OBSERVED):
        return first[len(NOT_OBSERVED):].strip()
    if first.startswith(NO_HASHES.split(":")[0]):
        return first.lstrip("# ").strip()
    return None


def observation_path(folder: str, edge: Edge, window: str) -> str:
    return os.path.join(folder, f"tree-{edge.value}-{window}.txt")


def observe_edge(cwd: str, folder: str, edge: Edge, window: str, hashing: Hashing = Hashing.HASHED,
                 checkouts: typing.Optional[Checkouts] = None) -> None:
    """The one observation of a window's edge, kept in the story's evidence folder, with the tree object both edges
    carry — what the window changed is the one difference of the two (`change_sets.change_set`). A start where the
    story has no base yet writes the base from it."""
    os.makedirs(folder, exist_ok=True)
    base = os.path.join(folder, BASE_TREE)
    needs_base = edge is Edge.START and not os.path.isfile(base)
    seen = observe(cwd, Take.WITH_TREE, hashing, checkouts)
    write_observation(observation_path(folder, edge, window), seen)
    if needs_base:
        write_utf8(base, (seen.tree.value if seen is not None and seen.tree else "none") + "\n")


def record_base(cwd: str, runs: str, story_id: str, checkouts: typing.Optional[Checkouts] = None) -> None:
    """`--record-base`: the tree the story's diff is taken against, where no window's start wrote it yet. Written
    once."""
    folder = evidence_dir(runs, story_id)
    os.makedirs(folder, exist_ok=True)
    base = os.path.join(folder, BASE_TREE)
    if not os.path.isfile(base):
        tree = git_tree(cwd, checkouts)
        write_utf8(base, (tree or "none") + "\n")


def listed_files(handover: str) -> typing.Optional[typing.Set[str]]:
    """The paths a hand-over names under `## Files`, or in the build's `## Changed` / tidy's `## Moves`
    table: in backticks, as a list item's first word, or in a table's first cell. A table's other cells
    say why, and a backticked route or a lone `/` there is prose, not a path."""
    if not os.path.isfile(handover):
        return None
    names, inside, found = set(), False, False
    for line in read_text(handover).splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower() in ("files", "changed", "moves")
            found = found or inside
            continue
        if not inside:
            continue
        if line.lstrip().startswith("|"):
            cell = line.lstrip()[1:].split("|", 1)[0].strip()
            if cell.startswith("`") and cell.endswith("`") and len(cell) > 2:
                cell = cell[1:-1].strip()
            if cell and " " not in cell and not set(cell) <= set("-:"):
                names.add(cell)
            continue
        names.update(re.findall(r"`([^`\s]+)`", line))
        item = re.match(r"^\s*[-*]\s+([^\s`|]+)", line)
        if item:
            names.add(item.group(1))
    return {name for name in names if re.search(r"[A-Za-z0-9]", name)} if found else None
