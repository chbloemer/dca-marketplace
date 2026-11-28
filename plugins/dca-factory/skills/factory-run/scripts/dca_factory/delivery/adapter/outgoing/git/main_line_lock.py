"""The main line's lock as a folder beside the run folder (`integrate.lock`), with a `holder` file that names who
holds it. One lock for every writer of the main line: integrate from its merge to its landing, the verbs, the asked
questions and acceptances, the applied answers, the lessons and cleanup drafts, the requests, the delivery commit —
and the commit hook, which waits for it and then refuses a person's commit, naming the holder.

The lock is reentrant: a process that holds it takes it again at no cost, and a process it starts — the gate, git
and the commit hook git runs — inherits its token through the environment and counts as the holder too."""

from __future__ import annotations

import contextlib
import os
import secrets
import sys
import time
import typing

from ....application.shared.main_line_lock import MainLineHeld, MainLineLock
from ....domain.model.story_state import Detail

#: The token of the holder, handed to every process it starts.
TOKEN_VARIABLE = "FACTORY_MAIN_LINE_LOCK"
#: How long a bounded wait lasts, in seconds (a person's verb and commit wait that long, then are refused).
WAIT_VARIABLE = "FACTORY_MAIN_LINE_WAIT"
DEFAULT_WAIT = 300
LOCK_NAME = "integrate.lock"
HOLDER_FILE = "holder"
#: The git process a commit runs in, as its hooks name it (`$PPID`): a person's commit holds the lock from its
#: pre-commit hook to the end of its ref update, for as long as that process lives.
COMMIT_VARIABLE = "FACTORY_COMMIT_PID"

#: How often this process holds each lock (by its real path).
_DEPTH: typing.Dict[str, int] = {}
#: The locks this process made itself — the ones it removes when it gives them back.
_MADE: typing.Set[str] = set()


def lock_path(home: str, runs: str) -> str:
    """The lock beside the run folder <runs> — relative to the main checkout <home>, or absolute."""
    absolute = os.path.isabs(runs) or (len(runs) > 1 and runs[1] == ":")
    parent = os.path.dirname(runs) if absolute else os.path.join(home, os.path.dirname(runs))
    return os.path.join(parent, LOCK_NAME).replace("\\", "/")


def bounded_wait() -> float:
    try:
        return float(os.environ.get(WAIT_VARIABLE) or DEFAULT_WAIT)
    except ValueError:
        return float(DEFAULT_WAIT)


class MainLineLockFolder(MainLineLock):
    """The lock at <path>, taken in the name of <holder>; <wait> seconds at most for another holder (None: until it
    gives the lock back or its lock is stale)."""

    def __init__(self, path: str, holder: str, wait: typing.Optional[float],
                 sleep: typing.Callable[[float], None] = time.sleep) -> None:
        self._path = path
        self._holder = f"{holder} (pid {os.getpid()})"
        self._wait = wait
        self._sleep = sleep

    # --- the port ---------------------------------------------------------------------------------------------
    @contextlib.contextmanager
    def held(self) -> typing.Iterator[None]:
        self.take()
        try:
            yield
        finally:
            self.drop()

    def hold_for_commit(self) -> typing.Optional[Detail]:
        process = commit_process()
        if process is None:
            return self.holder()
        if self._mine():
            return None
        try:
            self.take()
        except MainLineHeld:
            return Detail(self._named())
        # the lock outlives this hook: it is the commit's, given back by its ref update or when git ends
        key = self._key()
        _DEPTH.pop(key, None)
        _MADE.discard(key)
        os.environ.pop(TOKEN_VARIABLE, None)
        self._write_holder(self._token(), f"a person's commit (git pid {process})", process)
        return None

    def end_commit(self) -> None:
        process = commit_process()
        if process is not None and self._life() == process and not self._mine():
            _remove(self._path)

    def holder(self) -> typing.Optional[Detail]:
        end = None if self._wait is None else time.time() + self._wait
        while True:
            if self._mine() or not os.path.isdir(self._path):
                return None
            if self._stale():
                return None
            if end is not None and time.time() >= end:
                return Detail(self._named())
            self._sleep(min(2.0, max(0.1, end - time.time())) if end is not None else 2.0)

    # --- the folder -------------------------------------------------------------------------------------------
    def take(self) -> None:
        key = self._key()
        if _DEPTH.get(key, 0) > 0 or self._mine():
            _DEPTH[key] = _DEPTH.get(key, 0) + 1
            return
        with contextlib.suppress(OSError):
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
        end = None if self._wait is None else time.time() + self._wait
        while True:
            try:
                os.mkdir(self._path)
            except FileExistsError:
                pass
            except OSError as error:
                raise MainLineHeld(f"no place for the main line's lock at {self._path}: {error}") from error
            else:
                token = secrets.token_hex(8)
                self._write_holder(token, self._holder, os.getpid())
                os.environ[TOKEN_VARIABLE] = token
                _DEPTH[key] = 1
                _MADE.add(key)
                return
            if self._stale():
                print(f"factory: {self._path} — {self._named()} ended without giving it back; taken over.",
                      file=sys.stderr)
                _remove(self._path)
                continue
            if end is not None and time.time() >= end:
                raise MainLineHeld(f"the main line is held by {self._named()} ({self._path}) — try again once it "
                                   f"gave it back")
            self._sleep(min(2.0, max(0.1, end - time.time())) if end is not None else 2.0)

    def drop(self) -> None:
        key = self._key()
        depth = _DEPTH.get(key, 0)
        if depth <= 0:
            return
        _DEPTH[key] = depth - 1
        if depth > 1 or key not in _MADE:
            return
        _MADE.discard(key)
        if self._mine():
            os.environ.pop(TOKEN_VARIABLE, None)
            _remove(self._path)

    def _write_holder(self, token: str, name: str, life: int) -> None:
        with open(os.path.join(self._path, HOLDER_FILE), "w", encoding="utf-8") as handle:
            handle.write(f"{token}\n{name}\n{life}\n")

    def _life(self) -> typing.Optional[int]:
        """The process the lock lasts as long as — its third line —; None where it names none."""
        try:
            with open(os.path.join(self._path, HOLDER_FILE), encoding="utf-8") as handle:
                lines = handle.read().split("\n")
            return int(lines[2]) if len(lines) > 2 and lines[2].strip().isdigit() else None
        except OSError:
            return None

    def _key(self) -> str:
        return os.path.realpath(self._path)

    def _token(self) -> str:
        try:
            with open(os.path.join(self._path, HOLDER_FILE), encoding="utf-8") as handle:
                return handle.readline().strip()
        except OSError:
            return ""

    def _mine(self) -> bool:
        token = os.environ.get(TOKEN_VARIABLE, "")
        return bool(token) and token == self._token()

    def _named(self) -> str:
        try:
            with open(os.path.join(self._path, HOLDER_FILE), encoding="utf-8") as handle:
                lines = handle.read().split("\n")
            return lines[1].strip() if len(lines) > 1 and lines[1].strip() else "an unnamed holder"
        except OSError:
            return "a holder that has not named itself yet"

    def _stale(self) -> bool:
        """Its holder ended without giving it back: the process it lasts as long as is gone, or it is older than a
        holder may hold it (`FACTORY_STALE_AFTER`)."""
        life = self._life()
        if life is not None and not alive(life):
            return True
        stale = int(os.environ.get("FACTORY_STALE_AFTER") or 7200)
        try:
            return time.time() - os.path.getmtime(self._path) > stale
        except OSError:
            return False


def _remove(path: str) -> None:
    with contextlib.suppress(OSError):
        os.remove(os.path.join(path, HOLDER_FILE))
    with contextlib.suppress(OSError):
        os.rmdir(path)


def commit_process() -> typing.Optional[int]:
    """The git process of the commit whose hook this is; None outside a commit hook."""
    value = os.environ.get(COMMIT_VARIABLE, "").strip()
    return int(value) if value.isdigit() else None


def alive(pid: int) -> bool:
    """Whether the process lives — where the platform can tell without touching it; on Windows only the lock's age
    says it ended."""
    if os.name == "nt":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True
