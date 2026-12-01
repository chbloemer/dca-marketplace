"""Files as the factory reads and writes them, on every platform alike: text is UTF-8, never the locale's code page,
and its lines end in `\\n` once read — a checkout with `core.autocrlf`, an editor on Windows or a tool that writes
`\\r\\n` gives the same text as one with `\\n`. A file a person owns keeps the line ends it came with when the factory
writes it back (`read_utf8_kept`, `write_utf8(…, newline=kept.newline)`).

The one place in the package that opens a file; every other module asks here."""

from __future__ import annotations

import contextlib
import itertools
import os
import shutil
import tempfile
import typing

#: What an operating system or an interpreter drops into a folder by itself — never a project's file, never part of
#: what a digest, a copy or a comparison of a tree covers.
LITTER = frozenset(("__pycache__", ".DS_Store", "Thumbs.db", "desktop.ini"))


def is_litter(name: str) -> bool:
    """Whether a file or folder name is one the platform drops by itself (`LITTER`, or bytecode)."""
    return name in LITTER or name.endswith((".pyc", ".pyo"))


def unix_lines(text: str) -> str:
    """<text> with every `\\r\\n` as `\\n` — a lone `\\r` is content and stays."""
    return text.replace("\r\n", "\n")


class KeptText(typing.NamedTuple):
    """A person's file as read: its text with `\\n` line ends, and the line end it was written with."""

    text: str
    newline: str


def read_utf8(path: str, errors: str = "strict") -> str:
    """The text of the file at <path>: UTF-8, lines ending in `\\n`. Raises OSError (and UnicodeDecodeError where
    <errors> is strict) as `open` does."""
    with open(path, encoding="utf-8", errors=errors, newline="") as handle:
        return unix_lines(handle.read())


def read_utf8_kept(path: str, errors: str = "strict") -> KeptText:
    """The text of a file a person owns, and the line end it uses (`\\r\\n` where any line ends so), so a rewrite
    hands it back as written."""
    with open(path, encoding="utf-8", errors=errors, newline="") as handle:
        raw = handle.read()
    return KeptText(unix_lines(raw), "\r\n" if "\r\n" in raw else "\n")


def write_utf8(path: str, text: str, newline: str = "\n", errors: str = "strict", exclusive: bool = False) -> None:
    """<text> as the file at <path>, UTF-8, every line ending in <newline> — whatever the platform's own line end
    is. <exclusive> refuses a file that exists (FileExistsError)."""
    with open(path, "x" if exclusive else "w", encoding="utf-8", errors=errors, newline=newline) as handle:
        handle.write(unix_lines(text))


def append_utf8(path: str, text: str, newline: str = "\n") -> None:
    """<text> at the end of the file at <path> (created where missing), UTF-8, lines ending in <newline>."""
    with open(path, "a", encoding="utf-8", newline=newline) as handle:
        handle.write(unix_lines(text))


def read_raw(path: str) -> bytes:
    """The bytes of the file at <path>, as they are."""
    with open(path, "rb") as handle:
        return handle.read()


def write_raw(path: str, data: bytes, exclusive: bool = False) -> None:
    """<data> as the file at <path>, byte for byte. <exclusive> refuses a file that exists."""
    with open(path, "xb" if exclusive else "wb") as handle:
        handle.write(data)


def open_utf8(path: str, mode: str = "r", errors: str = "strict") -> typing.TextIO:
    """A text stream on the file at <path> for a reader or a writer that goes line by line: UTF-8, lines read with
    `\\n` (any `\\r\\n` translated), lines written with `\\n`. <mode> is `r`, `w`, `a` or `x`."""
    if mode not in ("r", "w", "a", "x"):
        raise ValueError(f"open_utf8: mode {mode!r} — r, w, a or x")
    return typing.cast(typing.TextIO, open(path, mode, encoding="utf-8", errors=errors,
                                           newline=None if mode == "r" else "\n"))


def open_raw(path: str, mode: str = "rb") -> typing.BinaryIO:
    """A byte stream on the file at <path> — a process's output written as it comes, a large file hashed in
    pieces. <mode> is `rb`, `wb`, `ab` or `xb`."""
    if mode not in ("rb", "wb", "ab", "xb"):
        raise ValueError(f"open_raw: mode {mode!r} — rb, wb, ab or xb")
    return typing.cast(typing.BinaryIO, open(path, mode))


def open_descriptor_utf8(descriptor: int) -> typing.TextIO:
    """A UTF-8 text writer, lines ending in `\\n`, on a descriptor `os.open` returned — a file created with its
    permissions set before anything is written."""
    return os.fdopen(descriptor, "w", encoding="utf-8", newline="\n")


def link(source: str, target: str) -> bool:
    """A symbolic link at <target> to <source>. False where the platform makes none — Windows without the right to,
    a file system without links —, and nothing is made then: the caller copies instead."""
    try:
        os.symlink(source, target, target_is_directory=os.path.isdir(source))
    except (OSError, NotImplementedError):
        return False
    return True


def link_folder(source: str, target: str) -> typing.Optional[str]:
    """A folder at <target> that points to the folder <source>: a symbolic link, on Windows without the right to one
    a junction. Returns which ("link", "junction"), or None where neither can be made — the caller copies then."""
    if link(source, target):
        return "link"
    if os.name == "nt":
        try:
            import _winapi
            getattr(_winapi, "CreateJunction")(source, target)
            return "junction"
        except Exception:                        # no junction either: the caller copies and says so
            pass
    return None


def is_linked(path: str) -> bool:
    """A symbolic link, or on Windows a junction — something that points elsewhere and goes without its target."""
    if os.path.islink(path):
        return True
    if os.name == "nt" and os.path.isdir(path):
        with contextlib.suppress(OSError, ValueError):
            return bool(os.readlink(path))
    return False


def unlink_folder(path: str) -> None:
    """A link or a junction `link_folder` made, removed — its target stays."""
    if os.path.islink(path):
        os.unlink(path)
    elif is_linked(path):
        os.rmdir(path)


def links_in(folder: str) -> bool:
    """Whether links can be made inside <folder>, probed there the way `link` makes them."""
    probe = os.path.join(folder, f".dca-factory-link-probe-{os.getpid()}")
    try:
        os.makedirs(probe, exist_ok=True)
        write_raw(os.path.join(probe, "a"), b"")
        return link(os.path.join(probe, "a"), os.path.join(probe, "b"))
    except OSError:
        return False
    finally:
        for name in ("b", "a"):
            try:
                os.remove(os.path.join(probe, name))
            except OSError:
                pass
        try:
            os.rmdir(probe)
        except OSError:
            pass


class FolderNotReplaced(Exception):
    """A folder that could not be staged or swapped in, with the platform's own words for why."""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path, self.reason = path, reason


def stage_folder(source: str, target: str) -> str:
    """A copy of the folder <source> made to replace <target>, in a fresh hidden folder beside it (the same file system,
    so `swap_folder` is a rename), without litter and with links kept as links. <target> itself is not touched: what
    the platform writes into it meanwhile cannot meet the copy. Raises FolderNotReplaced with the reason."""
    parent, name = os.path.split(os.path.abspath(target))
    staged = tempfile.mkdtemp(prefix=f".{name}.", suffix=".new", dir=parent)
    try:
        # bytecode left out while copying, not only after: a process importing the source beside the copy may write
        # or replace a .pyc under it at that moment, and the copy would fail on a file that changed under it
        shutil.copytree(source, staged, symlinks=True, copy_function=shutil.copy, dirs_exist_ok=True,
                        ignore=lambda _folder, names: [n for n in names if is_litter(n)])
        for top, dirs, _files in os.walk(staged):
            for litter in [d for d in dirs if is_litter(d)]:
                shutil.rmtree(os.path.join(top, litter))
                dirs.remove(litter)
    except (OSError, shutil.Error) as failed:
        shutil.rmtree(staged, ignore_errors=True)
        raise FolderNotReplaced(target, str(failed)) from failed
    return staged


def discard_staged(staged: str) -> None:
    """A staged copy not swapped in, removed."""
    shutil.rmtree(staged, ignore_errors=True)


def swap_folder(staged: str, target: str) -> typing.Optional[str]:
    """The staged copy put in place of <target> by renames alone: the old one moved aside, the new one in, the old one
    deleted. Where the new one cannot go in, the old one is put back — <target> never stands without either. Returns
    the path of an old copy the platform did not let go of (left beside it, hidden), else None. Raises
    FolderNotReplaced with the reason, the staged copy removed."""
    parent, name = os.path.split(os.path.abspath(target))
    aside = None
    if os.path.lexists(target):
        aside = next(path for path in (os.path.join(parent, f".{name}.{os.getpid()}.{n}.old")
                                       for n in itertools.count()) if not os.path.lexists(path))
        try:
            os.rename(target, aside)
        except OSError as failed:
            discard_staged(staged)
            raise FolderNotReplaced(target, str(failed)) from failed
    try:
        os.rename(staged, target)
    except OSError as failed:
        if aside is not None:
            os.rename(aside, target)
        discard_staged(staged)
        raise FolderNotReplaced(target, str(failed)) from failed
    if aside is None:
        return None
    if os.path.islink(aside) or os.path.isfile(aside):
        os.unlink(aside)
    else:
        shutil.rmtree(aside, ignore_errors=True)
    return aside if os.path.lexists(aside) else None
