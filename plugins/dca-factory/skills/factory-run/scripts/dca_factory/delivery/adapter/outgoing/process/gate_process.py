"""The gate beside the runner — a process of its own, or its command line in the runner's process where the two are one
package (WP-94: the evidence out of a stage's reach; WP-197): a stage's gate run
with its report kept, the person's parts recorded and compared across a stage window, the story's base and changes
recorded, and the one observation of the working tree at each edge of a window."""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import shutil
import sys
import typing

from ..files.owned_files import OWNED_DIGEST, WINDOW_DIGEST
from ..files.snapshots import Edge, observe_edge
from ..git.checkout import Checkouts
from ....domain.model.tree_observation import Hashing
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir, place
from ..tools.tool_processes import err, flush, utc
from .....sharedkernel.adapter.outgoing.platform.files import open_raw, open_utf8, read_raw
from .....sharedkernel.adapter.outgoing.platform.processes import DEVNULL, PIPE, STDOUT, child_environment, start



def hashing() -> bool:
    return os.environ.get("FACTORY_SHA256", "") != "none"


def file_sha(path: str) -> str:
    try:
        return hashlib.sha256(read_raw(path)).hexdigest()
    except OSError:
        return ""


class GateHost(typing.Protocol):
    """What of the run the gate's process reads: where the gate and the run folder are, the key that signs the suites
    it records, and the run's own journal, profile and child processes."""

    gate_path: str
    runs: str
    suites_key: str
    checkouts: Checkouts

    def evidence(self, story: str) -> str: ...

    def journal_line(self, story: str, line: str) -> None: ...

    def profile(self) -> typing.Mapping[str, typing.Any]: ...

    def run(self, argv: typing.List[str], *, capture: bool = False, quiet: bool = False, merge: bool = False,
            cwd: typing.Optional[str] = None, env: typing.Optional[typing.Mapping[str, str]] = None,
            stdin: typing.Optional[int] = None, stdout: typing.Optional[int] = None) -> typing.Tuple[int, str]: ...

    def runs_the_gate(self, gate_path: str) -> bool: ...

    def gate_here(self, argv: typing.Sequence[str], *, quiet: bool = False) -> int: ...


class GateProcess:
    """The gate's process for one run (<host>)."""

    def __init__(self, host: GateHost) -> None:
        self._host = host

    def installed(self) -> bool:
        return os.path.isfile(self._host.gate_path)

    def call(self, argv: typing.List[str], *, quiet: bool = False) -> int:
        """The gate's command line: in the runner's process where the runner's package is the installed gate's, by
        content (WP-197: a process start is what the run pays most for on Windows) — else as a process of its own."""
        host = self._host
        if host.runs_the_gate(host.gate_path):
            return host.gate_here(argv, quiet=quiet)
        return host.run([sys.executable, host.gate_path, *argv], quiet=quiet,
                        stdout=DEVNULL if quiet else None)[0]

    def owned(self, edge: str, window: str, story: str, code: typing.Optional[int] = None) -> int:
        """What is the person's is unchanged across a stage window — recorded at its start, compared at its end."""
        if not self.installed():
            return 0
        return self.call(["--owned", edge, window, *([str(code)] if code is not None else []), "--story", story])

    def fresh_window(self, story: str, by: str = "--from") -> None:
        """A run takes the story's checkout — `--from <stage>`, or a resume: the claim is one worker's, so a window the
        journal still shows open is a run that ended without closing it, and it is closed — its digest of the story is
        gone, and a story the person changed since reads as changed after its plan, never as changed under a stage. A
        digest belongs to its run, never to the next (WP-243 #25)."""
        self._host.profile()
        folder = evidence_dir(place("runs"), story)
        left = [name for name in (OWNED_DIGEST, WINDOW_DIGEST) if os.path.isfile(os.path.join(folder, name))]
        for name in left:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(folder, name))
        if OWNED_DIGEST in left:
            self._host.journal_line(story, f"{utc()}\twindow-closed\t-\tby={by}")
            print(f"factory: {by} closes the stage window an earlier run of {story} left open.")

    def record(self, flag: str, story: str, *more: str) -> None:
        """`--record-base` / `--record-changes <stage>`: what the story's diff is taken against, and what it changed."""
        if self.installed():
            self.call([flag, *more, "--story", story], quiet=True)

    def gate(self, stage: str, story: str, gate_path: str, before: bool = False) -> int:
        """The gate of <stage> run over <story> — <before> the stage, over its inputs alone (`--before`) —, its report
        shown and kept for the observer; a refusal is kept where the next stage reads it."""
        host = self._host
        report = f"{host.runs}/{story}/.gate-{stage}.txt"
        journal = host.evidence(story)
        flush()
        argv = ["--story", story, "--stage", stage, "--record-suites"] + (["--before"] if before else [])
        code = self._kept(argv, report, gate_path)
        # Every gate run is kept for the observer, with its verdict; only a refusal is kept where the next stage
        # reads it. 3 is not a refusal: every check passed and a human is asked (acceptance).
        shutil.copy(report, f"{journal}/gate-{stage}.{utc('%H%M%S')}.txt")
        if code in (0, 3):
            os.remove(report)
        return code

    def reviews(self, story: str) -> int:
        """The sift of the review reports (`--reviews`, `GATE-REVIEW-ANCHORS`), its report shown and kept for the
        observer, and a refusal kept where the refused reviewer reads it."""
        host = self._host
        report = f"{host.runs}/{story}/.gate-reviews.txt"
        flush()
        code = self._kept(["--reviews", "--story", story], report, host.gate_path)
        shutil.copy(report, f"{host.evidence(story)}/gate-reviews.{utc('%H%M%S')}.txt")
        if code == 0:
            os.remove(report)
        return code

    def _kept(self, argv: typing.List[str], report: str, gate_path: str) -> int:
        """The gate's command line run with what it prints kept in <report> and shown on the terminal — in the
        runner's process where it runs the gate, else as a process of its own."""
        host = self._host
        if host.runs_the_gate(gate_path):
            return self._gate_here(argv, report)
        env = child_environment({"FACTORY_SUITES_KEY": host.suites_key})
        process = start([sys.executable, gate_path, *argv], stdout=PIPE, stderr=STDOUT, env=env)
        assert process.stdout is not None
        with open_raw(report, "wb") as kept:
            for chunk in iter(process.stdout.readline, b""):
                kept.write(chunk)
                sys.stdout.buffer.write(chunk)
                sys.stdout.flush()
        return process.wait()

    def _gate_here(self, argv: typing.List[str], report: str) -> int:
        """The stage's gate in the runner's process: what it prints, its errors among it, into the report and onto
        the terminal, as its process's lines would go; the suites key in the environment for this call alone."""
        before = os.environ.get("FACTORY_SUITES_KEY")
        os.environ["FACTORY_SUITES_KEY"] = self._host.suites_key
        try:
            with open_utf8(report, "w") as kept:
                both = _Both(kept, sys.stdout)
                with contextlib.redirect_stdout(both), contextlib.redirect_stderr(both):
                    return self._host.gate_here(argv)
        finally:
            if before is None:
                os.environ.pop("FACTORY_SUITES_KEY", None)
            else:
                os.environ["FACTORY_SUITES_KEY"] = before

    def observe(self, story: str, edge: Edge, window: str) -> None:
        """The one observation of a window's edge (WP-202): what the working tree looks like right now, so a later
        stage's claim about what it changed can be checked rather than believed — the end's with the tree the story's
        record reads, a start's with the base where the story has none yet."""
        hashed = hashing()
        if not hashed:
            err("factory: no sha256 command found (shasum, sha256sum, openssl) — the tree snapshots")
            err("factory:   record file names without content, and factory-verify reports every check")
            err("factory:   that needs a digest as not observed. Install one of the three for full evidence.")
        with contextlib.suppress(OSError):
            observe_edge(os.getcwd(), self._host.evidence(story), edge, window,
                         Hashing.HASHED if hashed else Hashing.NAMES_ONLY, self._host.checkouts)


class _Both(io.TextIOBase):
    """Every line written to the report and to the terminal, the terminal's flushed at once."""

    def __init__(self, kept: typing.TextIO, shown: typing.TextIO) -> None:
        self._kept, self._shown = kept, shown

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        self._kept.write(text)
        self._shown.write(text)
        self._shown.flush()
        return len(text)

    def flush(self) -> None:
        # the tee is collected after the report's `with` closed it; then only the terminal is left to flush
        if not self._kept.closed:
            self._kept.flush()
        self._shown.flush()
