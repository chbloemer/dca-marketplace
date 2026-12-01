"""A path as the project names it. The file system takes native paths (`os.path.join` builds them); the moment a path
becomes a name — in a record, a prompt, a git argument, a comparison, a view — it has `/` between its folders on every
platform and, where it lies in the project, is relative to the root it is anchored at. This module is the one place a
native path turns into such a name, and the one list of folder names a common ignore file drops."""

from __future__ import annotations

import os
import typing


def posix(path: str) -> str:
    """<path> with `/` between its folders — a Windows path's `\\` too, wherever the path came from."""
    return path.replace("\\", "/")


def posix_join(*parts: str) -> str:
    """The parts joined into one name with `/`, as `os.path.join` joins them (an absolute part restarts it)."""
    return posix(os.path.join(*parts)) if parts else ""


def relative(path: str, root: typing.Optional[str] = None) -> str:
    """<path> as named from <root> (the working folder where none): relative, `/` between its folders. Raises
    ValueError where the two lie on different drives (Windows), as `os.path.relpath` does."""
    return posix(os.path.relpath(path, root) if root is not None else os.path.relpath(path))


def below(path: str, folder: str) -> bool:
    """Whether <path> lies inside <folder> — not the folder itself —, compared as the platform compares names
    (without case on Windows). Both as given: the caller resolves links where it means real paths."""
    inner, outer = os.path.normcase(os.path.normpath(path)), os.path.normcase(os.path.normpath(folder))
    return inner.startswith(outer.rstrip(os.sep) + os.sep)


def at_or_below(path: str, folder: str) -> bool:
    """Whether <path> is <folder> or lies inside it."""
    return os.path.normcase(os.path.normpath(path)) == os.path.normcase(os.path.normpath(folder)) or below(path, folder)


def first_folder(path: str) -> str:
    """The first folder of a relative name — `spec` of `spec/cart/scenarios.md`, the name itself where it has none."""
    return posix(path).split("/", 1)[0]


#: Folder names a common ignore file drops — a language's build output, a tool's cache, a log. A folder the factory
#: writes its own output into never takes one of these names: a project's `.gitignore` would swallow it, and a
#: record committed there would never reach the repository (`output_folder`).
COMMONLY_IGNORED = frozenset((
    "build", "dist", "out", "target", "bin", "obj", "node_modules", "vendor", "coverage", "tmp", "temp", "log",
    "logs", "cache", ".cache", "__pycache__", ".gradle", ".venv", "venv", "env", ".tox", ".idea", ".vs",
    "TestResults",
))


def output_folder(name: str) -> str:
    """<name> as the name of a folder the factory writes into — refused (ValueError) where a common ignore file drops
    it (`COMMONLY_IGNORED`)."""
    if name in COMMONLY_IGNORED or name.lower() in {n.lower() for n in COMMONLY_IGNORED}:
        raise ValueError(f"{name}: a common ignore file drops a folder of this name — the factory's output folders "
                         f"take another")
    return name
