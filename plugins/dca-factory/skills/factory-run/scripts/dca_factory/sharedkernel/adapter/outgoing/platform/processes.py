"""Processes as the factory starts them, on every platform alike — the one place in the package that starts one.

- **An explicit environment.** A child gets this process's environment without what would locate another
  repository, index or object store for it (`LOCATING`: a commit hook's `GIT_INDEX_FILE` and `GIT_DIR`, a caller's
  `PYTHONDONTWRITEBYTECODE`) unless the caller passes such a variable on purpose (`child_environment(meant)`). A test a
  stage runs never reads the commit's temporary index as its own, and a fixture never commits into the repository the
  hook runs in.
- **An explicit signal disposition.** No child inherits an ignored interrupt: a process started in the background
  ignores SIGINT, `exec` keeps an ignored signal ignored, and an interrupt sent to the factory's children would reach
  nobody. `enter_process` gives the factory's own process a handler (a handled signal is reset to its default in a
  child), and the launcher does it again before each start. A child in a process group of its own (`group`) is out
  of reach of a terminal's interrupt and is stopped with its whole tree (`stop_tree`), on each platform its way.
- **Output read as the factory reads text:** UTF-8 whatever the console's code page, lines ending in `\\n`, and the
  answer is stdout alone (`Completed.out`); stderr is beside it (`err`), joined only where asked (`both`).
- **One tool lookup** (`which`: PATH, with Windows' executable extensions), and on Windows the bash of the Git
  installation for a profile's POSIX commands (`posix_shell`).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import threading
import typing
import weakref

from .files import unix_lines

PIPE = subprocess.PIPE
DEVNULL = subprocess.DEVNULL
STDOUT = subprocess.STDOUT
TimeoutExpired = subprocess.TimeoutExpired
#: A started process — what `start` returns.
Process = subprocess.Popen
WINDOWS = os.name == "nt"

#: What locates a repository, an index or an object store for git — git's own list ("The Git Repository" in
#: git(1)), the prefix and quarantine a hook is handed, and the interpreter flag that says whether bytecode is
#: written. A child inherits none of them; a caller that means one passes it (`child_environment(meant)`).
LOCATING = frozenset((
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_INDEX_VERSION", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES",
    "GIT_DISCOVERY_ACROSS_FILESYSTEM", "GIT_DEFAULT_HASH", "GIT_PREFIX", "GIT_QUARANTINE_PATH",
    "PYTHONDONTWRITEBYTECODE",
))

#: A port a server left a moment ago (TIME_WAIT) may be bound again at once — on Windows the option would let another
#: process bind the same port beside it, so there it stays off.
REUSE_ADDRESS = not WINDOWS


def host_platform() -> str:
    """This host's platform under the word a profile names it by: windows, macos or linux."""
    return "windows" if sys.platform.startswith(("win", "cygwin", "msys")) else \
        "macos" if sys.platform == "darwin" else "linux"


Stream = typing.Union[None, int, typing.IO[typing.Any]]


def child_environment(meant: typing.Optional[typing.Mapping[str, typing.Optional[str]]] = None,
                      base: typing.Optional[typing.Mapping[str, str]] = None) -> typing.Dict[str, str]:
    """The environment a child starts with: <base> (this process's environment where none) without `LOCATING`, then
    <meant> over it — a value sets a variable, None removes one."""
    env = {k: v for k, v in (os.environ if base is None else base).items() if k not in LOCATING}
    for name, value in (meant or {}).items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    return env


def inherited(*names: str) -> typing.Dict[str, str]:
    """{name: value} of those <names> this process was started with — the variables a caller passes on to a child on
    purpose (`child_environment(inherited("GIT_INDEX_FILE"))`: a commit hook's index, read by the check of that
    commit)."""
    return {name: os.environ[name] for name in names if name in os.environ}


def home_folder() -> str:
    """The user's home folder — `HOME` where set (a POSIX shell, Git Bash), else the platform's own answer."""
    return os.environ.get("HOME") or os.path.expanduser("~")


def utf8_streams() -> None:
    """The lines carry `—` and `→`; a Windows console's code page cannot encode `→`, and the print raises. And every
    line ends in `\\n` alone: on Windows a text stream writes `\\r\\n`, and whoever reads the output — the runner,
    factory.sh's `$(…)` — would keep the `\\r` on the last field of every line ("plan\\r" names no stage)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace", newline="\n")


def interrupt_heard() -> None:
    """This process hears an interrupt, and so does every child it starts: an ignored SIGINT (a process started in
    the background) becomes Python's own handler. Only the main thread may set one; elsewhere it stays as it is."""
    if hasattr(signal, "SIGINT") and threading.current_thread() is threading.main_thread() \
            and signal.getsignal(signal.SIGINT) == signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.default_int_handler)


def enter_process() -> None:
    """What an entry point does first: UTF-8 streams, an interrupt heard."""
    utf8_streams()
    interrupt_heard()


def _group_flags(group: bool, detached: bool) -> typing.Dict[str, typing.Any]:
    if WINDOWS:
        flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if group or detached else 0) \
            | (getattr(subprocess, "DETACHED_PROCESS", 0) if detached else 0)
        return {"creationflags": flags} if flags else {}
    return {"start_new_session": group or detached}


class _WindowsJobs:
    """On Windows a process tree is held in a job object: everything a grouped process starts — a test runner a shell
    started, the processes Git's bash forks — belongs to its job, and ending the job ends them all. A tree walk by
    parent ids (`taskkill /T`) misses a process whose parent has already ended, and Git's bash ends its forked parents
    as it goes; one left alive holds the pipes, and reading the output waits for it. The process starts suspended,
    is put into its job and only then runs, so nothing it starts is outside it."""

    CREATE_SUSPENDED = 0x00000004
    ACCESS = 0x1F001F                                     # JOB_OBJECT_ALL_ACCESS

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes
        load: typing.Any = getattr(ctypes, "WinDLL")      # ctypes has WinDLL on Windows alone; the checker reads Linux
        self.kernel32: typing.Any = load("kernel32", use_last_error=True)
        self.ntdll: typing.Any = load("ntdll")
        self.kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        self.kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
        self.kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        self.kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        self.kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
        self.jobs: typing.Dict[int, int] = {}

    def started(self, process: "subprocess.Popen[typing.Any]") -> None:
        """<process>, started suspended, put into a job of its own and resumed."""
        handle = int(process._handle)  # type: ignore[attr-defined]
        try:
            job = self.kernel32.CreateJobObjectW(None, None)
            if job and self.kernel32.AssignProcessToJobObject(job, handle):
                self.jobs[process.pid] = job
                weakref.finalize(process, self.release, process.pid)
            elif job:
                self.kernel32.CloseHandle(job)
        finally:
            self.ntdll.NtResumeProcess(handle)

    def release(self, pid: int) -> None:
        """The job of a process that ended on its own, closed — what it held has ended with it or runs on."""
        job = self.jobs.pop(pid, None)
        if job is not None:
            self.kernel32.CloseHandle(job)

    def stop(self, process: "subprocess.Popen[typing.Any]") -> bool:
        """The job of <process> ended with all it holds; False where it has none."""
        job = self.jobs.pop(process.pid, None)
        if job is None:
            return False
        self.kernel32.TerminateJobObject(job, 1)
        self.kernel32.CloseHandle(job)
        return True


_JOBS: typing.Optional[_WindowsJobs] = None


def _jobs() -> _WindowsJobs:
    global _JOBS
    if _JOBS is None:
        _JOBS = _WindowsJobs()
    return _JOBS


def start(argv: typing.Union[typing.Sequence[str], str], cwd: typing.Optional[str] = None, *,
          env: typing.Optional[typing.Mapping[str, str]] = None, stdin: Stream = None, stdout: Stream = None,
          stderr: Stream = None, group: bool = False, detached: bool = False, shell: bool = False,
          text: bool = False) -> "subprocess.Popen[typing.Any]":
    """A process started: <argv> in <cwd>, with <env> (a `child_environment`; the plain one where none), its streams
    as given. <group>: a process group of its own — a session on POSIX, a new process group on Windows — so a
    terminal's interrupt does not reach it and `stop_tree` stops all it started; <detached>: one that outlives this
    process. <text>: its pipes read and written as UTF-8 text. Raises OSError where it cannot be started."""
    interrupt_heard()
    extra: typing.Dict[str, typing.Any] = dict(encoding="utf-8", errors="replace") if text else {}
    flags = _group_flags(group, detached)
    held = WINDOWS and group and not detached
    jobs = _jobs() if held else None
    if jobs is not None:
        flags["creationflags"] = flags.get("creationflags", 0) | _WindowsJobs.CREATE_SUSPENDED
    process = subprocess.Popen(argv if shell or isinstance(argv, str) else list(argv), cwd=cwd,
                               env=dict(env) if env is not None else child_environment(), stdin=stdin, stdout=stdout,
                               stderr=stderr, shell=shell, restore_signals=True, **flags, **extra)
    if jobs is not None:
        jobs.started(process)
    return process


class Completed(typing.NamedTuple):
    """What a finished process said: its exit code, stdout alone, stderr alone — as text."""

    code: int
    out: str
    err: str

    @property
    def both(self) -> str:
        """stdout and stderr together, for a message that names what went wrong."""
        return self.out + self.err


class CompletedRaw(typing.NamedTuple):
    """What a finished process said, as bytes."""

    code: int
    out: bytes
    err: bytes


def _streams(stderr: str) -> typing.Dict[str, typing.Any]:
    if stderr not in ("capture", "inherit", "null", "stdout"):
        raise ValueError(f"stderr={stderr!r} — capture, inherit, null or stdout")
    return {"stderr": {"capture": PIPE, "inherit": None, "null": DEVNULL, "stdout": STDOUT}[stderr]}


def run(argv: typing.Union[typing.Sequence[str], str], cwd: typing.Optional[str] = None, *,
        env: typing.Optional[typing.Mapping[str, str]] = None, input: typing.Optional[str] = None,
        stdout: str = "capture", stderr: str = "capture", timeout: typing.Optional[float] = None,
        shell: bool = False, errors: str = "replace") -> Completed:
    """A process run to its end, its output read as UTF-8 text with `\\n` line ends. <stdout>: `capture` or
    `inherit` (this process's own) or `null`; <stderr>: `capture` (beside stdout), `inherit`, `null` or `stdout`
    (joined into it). Raises OSError where it cannot be started, TimeoutExpired past <timeout>."""
    interrupt_heard()
    done = subprocess.run(argv if shell or isinstance(argv, str) else list(argv), cwd=cwd,
                          env=dict(env) if env is not None else child_environment(), input=input,
                          stdout={"capture": PIPE, "inherit": None, "null": DEVNULL}[stdout],
                          timeout=timeout, shell=shell,
                          restore_signals=True, text=True, encoding="utf-8", errors=errors, **_streams(stderr))
    return Completed(done.returncode, unix_lines(done.stdout or ""), unix_lines(done.stderr or ""))


def run_raw(argv: typing.Sequence[str], cwd: typing.Optional[str] = None, *,
            env: typing.Optional[typing.Mapping[str, str]] = None, input: typing.Optional[bytes] = None,
            stderr: str = "capture", timeout: typing.Optional[float] = None) -> CompletedRaw:
    """A process run to its end, its output as bytes — a listing split on NUL, a blob as git holds it."""
    interrupt_heard()
    done = subprocess.run(list(argv), cwd=cwd, env=dict(env) if env is not None else child_environment(),
                          input=input, stdout=PIPE, timeout=timeout, restore_signals=True, **_streams(stderr))
    return CompletedRaw(done.returncode, done.stdout or b"", done.stderr or b"")


def stop_tree(process: "subprocess.Popen[typing.Any]", interrupt: bool = False, at_once: bool = False,
              grace: float = 5.0) -> None:
    """<process> and everything it started, stopped — a test binary under a test runner under a shell. On POSIX its
    process group gets SIGINT (<interrupt>) or SIGTERM, then SIGKILL after <grace> seconds (SIGKILL at once where
    <at_once>); on Windows its job is ended, and with it all it started (`_WindowsJobs`). A process outside a group of its own is stopped alone."""
    if WINDOWS:
        if _jobs().stop(process):
            process.wait()
            return
        with contextlib.suppress(OSError):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        with contextlib.suppress(OSError):
            process.kill()
        process.wait()
        return
    steps = [(signal.SIGKILL, grace)] if at_once else \
        [(signal.SIGINT if interrupt else signal.SIGTERM, grace), (signal.SIGKILL, grace)]
    for sig, wait in steps:
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            with contextlib.suppress(OSError):
                process.send_signal(sig)
        except PermissionError:
            with contextlib.suppress(OSError):
                process.kill()
        try:
            process.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue


def alive(pid: typing.Optional[int]) -> bool:
    """Whether a process of this host runs — never asked with a signal on Windows, where signal 0 would end it."""
    if not pid or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if WINDOWS:
        try:
            found = run(["tasklist", "/FI", f"PID eq {pid}", "/NH"])
        except OSError:
            return False
        return str(pid) in found.out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True                              # it runs, as another user's
    return True


def command_of(pid: int) -> typing.Optional[str]:
    """The command line of a running process, where the system says it (`ps`); None where it does not (Windows, a
    process gone)."""
    if WINDOWS:
        return None
    try:
        found = run(["ps", "-o", "command=", "-p", str(pid)])
    except OSError:
        return None
    return found.out if found.code == 0 else None


def interrupt_pid(pid: int) -> None:
    """An interrupt to the process <pid> — to its whole group where it leads one, as a terminal's Ctrl-C reaches it;
    on Windows the interrupt ends the process outright."""
    with contextlib.suppress(OSError):
        if not WINDOWS and os.getpgid(pid) == pid:
            os.killpg(pid, signal.SIGINT)
        else:
            os.kill(pid, signal.SIGINT)


def which(name: str, env: typing.Optional[typing.Mapping[str, str]] = None) -> typing.Optional[str]:
    """The program <name> on the PATH of <env> (this process's where none) — on Windows with the executable
    extensions PATHEXT names; None where there is none."""
    return shutil.which(name, path=(os.environ if env is None else env).get("PATH"))


def spawnable(argv: typing.Sequence[str]) -> typing.List[str]:
    """<argv> as a process can be started with it. On Windows a tool found on the PATH may be a script or a `.cmd`,
    which no process starts by itself: a `.cmd` goes through `cmd /c`, a script without an executable extension
    through `sh`."""
    if not WINDOWS:
        return list(argv)
    found = which(argv[0]) or argv[0]
    if found.lower().endswith((".cmd", ".bat")):
        return ["cmd", "/c", found, *argv[1:]]
    if not found.lower().endswith((".exe", ".com")):
        return ["sh", found, *argv[1:]]
    return [found, *argv[1:]]


def posix_shell() -> typing.Optional[str]:
    """On Windows, the bash that runs profile commands; None elsewhere (the system shell does).

    Not `which("bash")`: on a stock Windows that is `System32\\bash.exe`, the WSL launcher, which starts a Linux
    distribution or fails without one — either way not a shell over this tree. Order: `FACTORY_BASH`; the bash of the
    Git installation that `git` on PATH belongs to (Git Bash, the supported route); any other `bash.exe` on PATH
    outside System32."""
    if not WINDOWS:
        return None
    named = os.environ.get("FACTORY_BASH", "").strip()
    if named:
        return named
    git = which("git")
    if git:
        install = os.path.dirname(os.path.dirname(os.path.realpath(git)))     # <Git>/cmd/git.exe
        for relative in ("bin/bash.exe", "usr/bin/bash.exe", "../bin/bash.exe"):
            candidate = os.path.normpath(os.path.join(install, relative))
            if os.path.isfile(candidate):
                return candidate
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(entry, "bash.exe")
        if os.path.isfile(candidate) and "system32" not in candidate.lower():
            return candidate
    return None


def shell_argv(command: str) -> typing.Tuple[typing.Union[typing.List[str], str], bool]:
    """(argv, shell) that run one POSIX shell command line: `bash -c` on Windows where Git's bash is there, the
    system shell otherwise."""
    bash = posix_shell()
    return ([bash, "-c", command], False) if bash else (command, True)
