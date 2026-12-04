"""The runner's process: the run of `factory.sh run` and of the requests it works — its claim on the checkout, the
places it stands in, its stage arrays, the tool's and the gate's processes it starts, its children beside a parallel
run.

The use cases a step starts it gets from the composition root (`RunCases`); the ports those use cases call on this
process are `runner_ports`; what it reads from the project's files the gate's way is `files/run_readers`. A story's
worktree steps, the layout migrations, the stage files' skeletons, the tool's and the gate's processes are adapters of
their own.
"""

from __future__ import annotations

from ....domain.model.stage import Role
from ..pipeline.stage_rows import stage_of

import argparse
import contextlib
import glob
import io
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import traceback
import typing
from .factory_process import scripts_dir
from .desired_state import StopAsked, stop_record
from ..git.worktree_steps import integrate_finish, link_places, worktree_prepare, worktree_remove
from ..git.worktrees import has_worktree, worktree_of
from ..pipeline.stage_rows import stage_windows, stage_named, stage_files, stage_order
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from .....sharedkernel.adapter.outgoing.profile.profile_files import (
    kept_places, place, PROFILE_FILE, read_profile, resolve_profile, set_places)
from ..files.story_layout import find_story, is_delivered, story_kind
from ..git.main_line import commit_on_main_line, tracked_file
from ..git.main_line_lock import MainLineLockFolder
from ....application.shared.main_line_lock import MainLineHeld
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter, read_text
from ..tools.streams import tokens_of
from .....infrastructure.schedule import start_of
from ..claims.remote_claims import claim_config_here
from ..claims.checkout_claim import claim
from ..git.checkout import Checkouts
from ..files.story_record import keep_streams
from ..files.usage_files import journal_usage
from ..files.run_marks import run_stories, step_open
from ..files.journal_files import journal_events, journal_writer
from ..files.kept_files import stale_red_proof
from ..stack.commands import run as run_command
from ..git.integration import integration_target, lost_text
from ....application.profile.profile_rules import REVIEW_SKILL, first_word
from ..tools.agents import TOOL, TOOLS, checkout_walls
from .gate_process import GateProcess, hashing
from ..files.guarded_files import announced_changes, guarded_set, present_files
from ..files.round_files import clear_fresh, fresh_stage, ROUNDS_RECORD
from ..files.pipeline_digest import GATE_FILES, PIPELINE_FILES, STAMP, pipeline_digest
from ..files.snapshots import Edge
from ..files.verdicts import hand_over_reads, inputs_digest, reads_field, standing_pass
from ..tools.tool_choice import ToolChoice
from ..tools.tool_processes import err, exit_field, flush, ToolProcesses, utc
from .....sharedkernel.adapter.outgoing.platform.files import append_utf8, open_utf8, read_raw, unix_lines, write_utf8
from .....sharedkernel.adapter.outgoing.platform.paths import at_or_below, posix, posix_join
from .....sharedkernel.adapter.outgoing.platform.processes import (
    DEVNULL, PIPE, STDOUT, Process, child_environment, run as run_process, start as start_process, which)
from ....application.shared.run_stop import DOWN_EXIT, Stopped
from ....domain.model.stage import RefusalClass, StageName, StageText, StoryKind, Window
from ..files.hand_over_files import story_hand_over
from ....domain.model.story_words import Place
from ....domain.model.reach import Reach
from ....domain.model.story import StorySource
from ..files.stage_evidence_files import source_of
from ..files.status_facts import changed_production
from ..stack.mutation_runs import mutation_command, run_mutation, score_of
from ....domain.service.stage_brief import Brief, written
from ..files.brief_files import brief_dir, EVERY_STAGE, given_digest, write_brief, write_every_stage, write_file, write_told_everywhere

#: The one review process of a story — its unit, its journal window, its stream's name —, and the brief it is told.
REVIEW_PROCESS = "review"
REVIEW_BRIEF = "review.md"
#: The folder of the brief folder that holds the rule sets' indexes the reviewer loads, one `<rule set>.md` each.
RULE_INDEXES = "rules"
from ..files.request_files import default_by, REQUEST_JOURNAL, requests_dir
from ..files.review_report_files import KEPT_FILE, ProjectAnchors, refused_reviews
from ..files.rule_index import rule_set_indexes
from ..files.skill_rules import SKILL_FOLDERS
from ....domain.model.review_report import REVIEW_REPORT
from ....application.requests.list_requests import target_text
from ..files.run_readers import contradiction_in, needs_human_lines, open_decision_files, verdict_of_story
from ....application.requests.request_queue import RequestQueue
from ....application.requests.work_request import RequestWorked
from ....application.shared.requests import RequestFacts
from ....application.shared.reread_journal import RereadAsked
from ....application.shared.story_integration import Lost
from ....application.delivery.pipeline_rules import decides
from ....application.shared.pipeline_workflow import workflow
from ....application.shared.backlog_worker import Child
from .....sharedkernel.application.profile_source import ProfileSource


# --- the run: what `factory.sh run` starts once its checks before the first stage passed -------------------------
# One process per stage, so every stage starts with a fresh context and reads only its story and its predecessor's
# file. The runner composes and starts; every project file it reads it reads with the cli's readers, in its own
# process, after `Run.profile` set the places from where it stands — the checkout or a story's worktree — exactly
# as a cli started there would. The claim and a skeleton run as the cli, a process of its own (`Run.cli`); a story's
# worktree steps run in this process from the checkout (`Run.as_home`); what it may not decide — whether a stage is
# done — is the gate's, a process of its own.
#
# Its entry points — the arguments, the signals, the exit codes — are the incoming adapter
# `delivery/adapter/incoming/runner/run_command.py`; the composition root `infrastructure/runner.py` builds the run.

#: how a stage reads its briefs: what it reads stays in its context for every later turn, so a second read is paid on all
#: of them — and a shell that prints two files at once cuts the output short, which is what made the second read
READ_ONCE = ("Read each of these files once, whole, with a read of its own — never two in one shell command, whose "
             "output is cut short — and do not read one again: it stays in front of you.")



class RunCases(typing.Protocol):
    """The use cases a step of a run starts — a story's stages, its integration, the backlog, a request, a request's
    cost —, handed in by the composition root: the run and its adapters carry out steps and never build a use case."""

    def run_story(self, run: Run, tool: str, story: str, start: typing.Optional[str], dry: bool, gate_first: bool,
                  shared: typing.FrozenSet[Window]) -> int:
        """The story's stages from <start> on (`RunStoryUseCase`); its exit."""

    def integrate(self, run: Run, tool: str, story: str, dry: bool) -> typing.Optional[int]:
        """The story integrated into the main line (`IntegrateStoryUseCase`); its exit."""

    def resolve(self, run: Run, tool: str, story: str, out: str) -> typing.Optional[int]:
        """A merge's conflicts resolved by the integrate stage; its exit, None to run on."""

    def run_backlog(self, run: Run, tool: str, slots: int, watch: bool, interval: int, dry: bool) -> int:
        """Story after story in the schedule's order (`RunBacklogUseCase`); its exit."""

    def queue(self, run: Run) -> RequestQueue:
        """The requests as the run works them (`RequestQueue`)."""

    def ask_reread(self, run: Run, story: str, digest: str) -> RereadAsked:
        """The fresh readers asked to read a released story again (`AskRereadUseCase`): how its re-read stands."""

    def work_request(self, run: Run, request_id: str, tool: str) -> RequestWorked:
        """One request worked (`WorkRequestUseCase`): what it said and its exit."""

    def book_request_cost(self, run: Run, request_id: str, tool: str, measured: str) -> None:
        """A request's usage booked on the stories it worked on (`BookRequestCostUseCase`)."""

    def brief(self, run: Run, story: str, stage: str) -> Brief:
        """What <stage> is told for <story> (`ShowBriefUseCase`)."""

    def every_stage(self, run: Run) -> StageText:
        """What every stage is told, for a session that works no stage (`ShowEveryStageUseCase`)."""

    def told_to(self, run: Run, process: str) -> StageText:
        """What a process beside the stages is told — the reviewers (`ShowProcessBriefUseCase`)."""

    def gate_here(self, argv: typing.Sequence[str]) -> int:
        """The gate's command line (`story-gate.py <argv>`) in this process, wired by its composition root; its exit."""

    def cli_here(self, argv: typing.Sequence[str]) -> int:
        """The cli's command line (`factory-cli.py <argv>`) in this process, wired by its composition root; its exit."""


class Run(ProfileSource):
    """One runner process: the story or the backlog it runs, and what it keeps between stages. The use cases a step
    starts are the composition root's (`cases`)."""

    def __init__(self, options: argparse.Namespace, home: str, runs: str, worker: typing.Optional[str] = None,
                 cases: typing.Optional[RunCases] = None, checkouts: typing.Optional[Checkouts] = None) -> None:
        self._cases = cases
        #: the checkouts this run stands in — the main one and a story's worktree — each asked of git once for the
        #: run (WP-202), given by the composition root
        self.checkouts = checkouts if checkouts is not None else Checkouts()
        self.py = os.environ.get("FACTORY_RUNNER_PYTHON") or "python3"   # the name the prompts and the list carry
        self.scripts = scripts_dir()
        self.cli_path = os.path.join(self.scripts, "factory-cli.py")
        self.gate_rel = ".agents/factory/story-gate.py"
        self.gate_path = self.gate_rel
        self.home = home
        self.pwd = os.getcwd()
        self.runs_rel = runs
        self.runs = runs
        absolute = os.path.isabs(runs) or re.match(r"^[A-Za-z]:", runs)
        parent = os.path.dirname(runs) if absolute else os.path.join(home, os.path.dirname(runs))
        self.stop_file = posix_join(parent, "stop") if absolute else f"{home}/{os.path.dirname(runs)}/stop"
        # `up` lays it, `down` takes it away: while it is there the worker takes the backlog's stories (WP-177)
        self.backlog_file = os.path.join(os.path.dirname(self.stop_file), "backlog")
        self.lock_dir = f"{os.path.dirname(runs)}/integrate.lock" if absolute else f"{home}/{os.path.dirname(runs)}/integrate.lock"
        self.worker = worker or f"runner:{socket.gethostname() or 'host'}:{os.getpid()}"
        self.suites_key = secrets.token_hex(16)
        self.invocations = 0
        self.gate_first = False
        self.max_stages = options.max_stages
        self.story_budget = options.story_budget
        self.shared_builder = options.builder == "shared"
        self.shared_verifier = options.verifier == "shared"
        self.parallel = options.parallel
        self.keep_going = getattr(options, "keep_going", False)
        self.stay = getattr(options, "stay", False)
        self.lane = getattr(options, "lane", False)
        self.backlog_seen = False
        #: story → its tests whose red proof a merge left stale
        self.red_stale: typing.Dict[str, typing.List[str]] = {}
        self.options = options
        self.add_dirs: typing.List[str] = []
        self.read_dirs: typing.List[str] = []
        self.tool_in_flight = ""
        self.request_in_flight = ""         # the request whose process runs: a window it opens is its to measure
        self.pipeline_sha = ""              # the stamp's hash, read at every story's start (`take_pipeline`)
        self.claimed = False
        self.lock_held = False
        self.sleeping = False
        self.pending: typing.Optional[int] = None
        self.tools = ToolChoice(self.profile, self.py, self.gate_rel, self.cli_rel)
        self.timeout = self.tools.stage_timeout(self.gate_installed())
        self.processes = ToolProcesses(self, self.tools)
        self.gates = GateProcess(self)
        #: gate folder → whether its gate is this process's own package, by content (`runs_the_gate`)
        self.same_gate: typing.Dict[str, bool] = {}
        self.own_digest: typing.Optional[str] = None

    @property
    def holder(self) -> str:
        """The process that holds a stage it starts, as the journal names it (`holder=`): this host and this process —
        whether the stage still runs is whether this process does (`run_marks.holder_alive`)."""
        return f"runner:{socket.gethostname() or 'host'}:{os.getpid()}"

    @property
    def cases(self) -> RunCases:
        """The composition root's use cases; a run built without them reads, and starts no step."""
        if self._cases is None:
            raise RuntimeError("this run was built without the use cases a step starts")
        return self._cases

    # --- processes -----------------------------------------------------------------------------------------
    def wait(self, process: "Process[bytes]", timeout: typing.Optional[float] = None) -> int:
        return process.wait(timeout=timeout)

    def checkpoint(self) -> None:
        """A TERM or HUP that arrived, or the stop record `down` wrote, ends the run here — between stages, never
        inside one; the record is the channel on every OS."""
        if self.pending is None and stop_record(self.stop_file, self.worker) is StopAsked.STAGE:
            err("factory: down was asked — after the running stage, nothing more starts")
            self.pending = DOWN_EXIT
        if self.pending is not None:
            code, self.pending = self.pending, None
            raise Stopped(code)

    def run(self, argv: typing.List[str], *, capture: bool = False, quiet: bool = False, merge: bool = False,
            cwd: typing.Optional[str] = None, env: typing.Optional[typing.Mapping[str, str]] = None,
            stdin: typing.Optional[int] = None, stdout: typing.Optional[int] = None) -> typing.Tuple[int, str]:
        """A child process run to its end: (exit code, its stdout when captured)."""
        out = PIPE if capture else stdout
        errors = STDOUT if merge else (DEVNULL if quiet else None)
        flush()
        process = start_process(argv, cwd, env=env, stdin=stdin, stdout=out, stderr=errors)
        data = b""
        if capture:
            data, _ = process.communicate()
            code = process.returncode
        else:
            code = self.wait(process)
        text = unix_lines(data.decode("utf-8", errors="replace")) if capture else ""
        return code, text.rstrip("\n")

    def cli(self, *args: str, quiet: bool = True, merge: bool = False, cwd: typing.Optional[str] = None,
            env: typing.Optional[typing.Mapping[str, str]] = None) -> typing.Tuple[int, str]:
        """The cli beside this runner: (exit code, stdout without its last newlines). The runner is that cli's own
        package, so a question asked from here, in this folder and environment, is answered in this process — no
        process start for it (WP-197); FACTORY_CLI_PROCESS=1 keeps the process."""
        if cwd is None and env is None and self._cases is not None and os.environ.get("FACTORY_CLI_PROCESS") != "1":
            return self.cli_answer(args, quiet=quiet and not merge, merge=merge)
        return self.run([sys.executable, self.cli_path, *args], capture=True, quiet=quiet and not merge, merge=merge,
                        cwd=cwd, env=env)

    def cli_answer(self, argv: typing.Sequence[str], *, quiet: bool, merge: bool) -> typing.Tuple[int, str]:
        """The cli's command line in this process, as its own process would answer: what it prints kept (its errors
        among it with `merge`, dropped with `quiet`), its places and this process's folder put back afterwards, an exit
        it asks for its code and a failure its traceback and exit 1."""
        flush()
        out, dropped = io.StringIO(), io.StringIO()
        here = os.getcwd()
        with kept_places(), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out if merge else dropped if quiet else sys.stderr):
            try:
                code = self.cases.cli_here(argv)
            except SystemExit as ended:
                code = ended.code if isinstance(ended.code, int) else (0 if ended.code is None else 1)
            except Exception:                   # noqa: BLE001 — a crashed cli process would say the same and exit 1
                traceback.print_exc()
                code = 1
            finally:
                os.chdir(here)
        return code, out.getvalue().rstrip("\n")

    def profile(self) -> typing.Dict[str, str]:
        """The stack profile as a cli started here would read it, with the places set from it — in a story's
        worktree the main checkout's (FACTORY_HOME). Read again on every question: a person may edit the profile
        while a run waits, and the places change as the runner moves between the checkout and a worktree."""
        profile = read_profile(resolve_profile(os.environ.get("FACTORY_PROFILE") or None, os.getcwd()))
        set_places(profile)
        return profile

    def home_env(self) -> typing.Dict[str, str]:
        """The environment of a call made in the main checkout: no FACTORY_HOME, as there."""
        return child_environment({"FACTORY_HOME": None})

    def journal_line(self, story: typing.Optional[str], line: str) -> None:
        """Every journal line is numbered under the journal's lock, a folder — the same for the gate, the cli and
        a reviewer appending beside the runner."""
        self.profile()
        if not story:                       # a request's process belongs to no story: the request journal takes it
            with contextlib.suppress(OSError):
                os.makedirs(requests_dir(), exist_ok=True)
                append_utf8(os.path.join(requests_dir(), REQUEST_JOURNAL), line + "\n")
            return
        with contextlib.suppress(OSError, GateError, ValueError):   # an unwritable journal costs the line, not the run
            journal_writer(place("runs"), story).write(line + "\n")

    @contextlib.contextmanager
    def step(self, story: str, name: str) -> typing.Iterator[None]:
        """A step the runner works itself — integrate, merge, format — journaled as running (`step-start`/
        `step-end`), so the status shows it with its clock; no stage's reader counts it as a stage run. A delivery
        ends its integrate step itself, before its commit; the runner ends a step the journal still shows open."""
        self.journal_line(story, f"{utc()}\tstep-start\t{name}\tby=runner\tholder={self.holder}")
        code: typing.Optional[int] = None
        try:
            yield
            code = 0
        finally:
            if step_open(place("runs"), story, name):
                self.journal_line(story, f"{utc()}\tstep-end\t{name}\texit={'0' if code == 0 else 'stopped'}")

    def gate_installed(self) -> bool:
        return os.path.isfile(self.gate_path)

    # --- places --------------------------------------------------------------------------------------------
    def evidence(self, story: str) -> str:
        parent = os.path.dirname(self.runs)
        parent = ".dca-factory" if parent in (".", "") else parent
        return f"{parent}/evidence/{story}"

    def evidence_rel(self) -> str:
        parent = os.path.dirname(self.runs_rel)
        parent = ".dca-factory" if parent in (".", "") else parent
        return f"{parent}/evidence"

    def stage_file(self, stage: str) -> str:
        return stage_files().get(stage, "")

    def artefact(self, story: str, stage: str) -> str:
        return f"{self.runs}/{story}/{self.stage_file(stage)}"

    # --- the pipeline, unchanged ---------------------------------------------------------------------------
    def pipeline_hash(self, folder: typing.Optional[str] = None,
                      names: typing.Sequence[str] = ()) -> typing.Optional[str]:
        """One SHA-256 over the installed files' digests — the stamp's `sha256:` line (or over <names> alone)."""
        return pipeline_digest(folder or os.path.join(self.home, ".agents", "factory"), names or PIPELINE_FILES)

    def runs_the_gate(self, gate_path: str) -> bool:
        """The gate at <gate_path> is this process's own package — its modules, its workflow and its entry point the
        same by content —, so its command line may run here instead of in a process of its own (WP-197). Asked once
        per gate folder; a run built without the composition root's use cases, or FACTORY_GATE_PROCESS=1, keeps the
        process."""
        if self._cases is None or os.environ.get("FACTORY_GATE_PROCESS") == "1" or not hashing():
            return False
        folder = os.path.realpath(os.path.dirname(os.path.abspath(gate_path)))
        if folder not in self.same_gate:
            if self.own_digest is None:
                self.own_digest = self.pipeline_hash(self.scripts, GATE_FILES) or ""
            self.same_gate[folder] = bool(self.own_digest) and self.own_digest == self.pipeline_hash(folder, GATE_FILES)
        return self.same_gate[folder]

    def gate_here(self, argv: typing.Sequence[str], *, quiet: bool = False) -> int:
        """The gate's command line in this process, as its own process would end: its places put back afterwards
        (`kept_places`), what it prints dropped where the process's would be (`quiet`), an exit it asks for its code,
        and a failure its traceback on stderr and exit 1."""
        flush()
        sink = io.StringIO()
        quieted = (contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink)) if quiet else ()
        with kept_places(), contextlib.ExitStack() as stack:
            for redirect in quieted:
                stack.enter_context(redirect)
            try:
                return self.cases.gate_here(argv)
            except SystemExit as ended:
                return ended.code if isinstance(ended.code, int) else (0 if ended.code is None else 1)
            except Exception:                   # noqa: BLE001 — a crashed gate process would say the same and exit 1
                traceback.print_exc()
                return 1
            finally:
                flush()

    def take_pipeline(self) -> int:
        """At the run's start and at every story's and request's start: the pipeline's identity is what the install
        stamp records, read from disk each time — never one held from an earlier start, so an `update` installed while
        the runner waited is the pipeline the next story runs on. A pipeline on disk that is not the one the stamp
        records was changed by hand: nothing starts."""
        stamp = os.path.join(self.home, STAMP)
        if not os.path.isfile(stamp):
            self.pipeline_sha = ""
            return 0
        now = self.pipeline_hash() or ""
        if not now:
            self.pipeline_sha = ""
            return 0
        stamped = next((line.split(":", 1)[1].strip() for line in read_text(stamp).splitlines()
                        if line.startswith("sha256:")), "")
        if not stamped:
            err(f"factory: {STAMP} carries no hash (installed before 0.68.0) — the gates compare against the pipeline as it")
            err("factory:   is now; 'factory.sh update' records one.")
            self.pipeline_sha = now
            return 0
        if stamped != now:
            err(f"factory: the installed pipeline is not the one {STAMP} records — a file under .agents/factory/ changed")
            err("factory:   since the install. Nothing was started; 'factory.sh update' installs it again.")
            return 7
        if self.pipeline_sha and self.pipeline_sha != stamped:
            err("factory: the pipeline was updated while the runner waited — the next story runs on it")
        self.pipeline_sha = stamped
        return 0

    def guard_pipeline(self, stage: str, story: str) -> int:
        """Before every gate the runner runs: the pipeline is still the one the run started with."""
        if not self.pipeline_sha:
            return 0
        now = self.pipeline_hash()
        if not now or now == self.pipeline_sha:
            return 0
        err(f"factory: the installed pipeline changed during {story}'s run, before its {stage} gate — a stage never writes")
        err("factory:   .agents/factory/. Nothing more runs; 'factory.sh update' installs it again, and the story runs")
        err("factory:   from the stage that changed it.")
        self.journal_line(story, f"{utc()}\tpipeline-changed\t{stage}")
        with contextlib.suppress(OSError):
            write_utf8(self.stop_file, "")
        return 7

    # --- the checkout ----------------------------------------------------------------------------------------
    def take_checkout(self) -> int:
        if not self.gate_installed():
            err(f"factory: no gate at {self.gate_rel} — the checkout is not claimed; install the pipeline")
            return 0
        if self.take_claim(print) != 0:
            err("factory: another worker holds this checkout — see 'factory.sh status'. Nothing was started.")
            return 5
        self.claimed = True
        return 0

    def release(self) -> None:
        if self.claimed:
            self.claimed = False
            with contextlib.suppress(Exception):
                run_process([sys.executable, self.cli_path, "--release", self.worker], self.home, stdout="null",
                            stderr="null", env=self.home_env())

    def renew(self) -> bool:
        """The claim, renewed before a stage: False when another worker took the checkout over."""
        if not self.gate_installed():
            return True
        return self.take_claim(lambda _line: None) == 0

    def take_claim(self, say: typing.Callable[..., typing.Any]) -> int:
        """Take or renew the checkout's claim — one per main checkout, so a worktree renews its home's — after the
        ended processes' streams are kept. 3 when another worker holds it; 1 when the claim cannot be written."""
        self.profile()
        self.keep_upkeep(keep_streams(place("runs")))
        try:
            return claim(os.getcwd(), self.worker, say, self.checkouts)
        except (OSError, ValueError):
            return 1

    def keep_upkeep(self, changed: typing.List[str]) -> None:
        """The committed journals the upkeep wrote — a frozen stream, a `pruned` line — committed at once, those paths
        only: left in the working tree, they would hold up a person's commit. A journal git does not track yet is a
        running story's, which its own commit takes."""
        tracked = [j for j in changed if tracked_file(j)]
        if tracked:
            commit_on_main_line(os.path.dirname(tracked[0]), tracked,
                                "chore(factory): keep the delivered stories' streams in their journals\n")

    def take_lock(self) -> int:
        """The main line's one lock (`MainLineLockFolder`), beside the run folder: integrate holds it from its merge
        to its landing, the worktrees are laid and the requests worked under it; waited for until it is free. 1 when
        it has no place."""
        try:
            self.main_line().take()
        except MainLineHeld as held:
            err(f"factory: {held}")
            return 1
        self.lock_held = True
        return 0

    def drop_lock(self) -> int:
        if self.lock_held:
            self.lock_held = False
            self.main_line().drop()
        return 0

    def main_line(self) -> MainLineLockFolder:
        return MainLineLockFolder(self.lock_dir, self.worker, None, self.sleep)

    def sleep(self, seconds: float) -> None:
        """A pause a TERM or HUP ends at once — nothing runs beside it."""
        self.checkpoint()
        self.sleeping = True
        try:
            time.sleep(seconds)
        finally:
            self.sleeping = False
        self.checkpoint()

    # --- the tool ----------------------------------------------------------------------------------------------
    def protected_dirs(self) -> typing.List[str]:
        dirs = [".agents/factory", self.evidence_rel(), *TOOL_SKILL_DIRS, ".agents/skills"]
        return [d if os.path.isabs(d) or re.match(r"^[A-Za-z]:", d) else f"{self.home}/{d}" for d in dirs]

    def guarded_walls(self, story: typing.Optional[str]) -> typing.List[str]:
        """What judges a stage of <story>, absolute, for the tool to refuse every edit to: the stack profile — the
        main checkout's and the copy where the stage works — and the profile's `guarded:` globs where the stage
        works, but for the paths the story's plan announces under `## Guarded changes`."""
        guarded = guarded_set(self.profile())
        announced = (announced_changes(self.runs, story) or ()) if story else ()
        here = os.getcwd()
        walls: typing.List[str] = []
        for wall in guarded.walled(announced, present_files(here, guarded.opened(announced))):
            if wall.value == PROFILE_FILE:
                walls += [f"{self.home}/{PROFILE_FILE}", f"{here}/{PROFILE_FILE}"]
            else:
                walls.append(f"{here}/{wall.value}")
        return list(dict.fromkeys(posix(w) for w in walls))

    def checkout_walls(self) -> typing.List[str]:
        """The main checkout outside the story's worktree and the folders linked to it — refused to every editing tool
        of a stage that works in the worktree, so the stage cannot change the main checkout at all."""
        return checkout_walls(self.home, self.pwd, self.add_dirs)

    def skill_reach(self) -> typing.List[str]:
        """Where the skills a run reads really are (WP-184): a linked skill folder's target and the plugins the tool
        loads its method skills from — outside the project, so a run that reads only inside its working folders is
        given them to read, and never to edit."""
        found: typing.List[str] = []
        for folder in (*TOOL_SKILL_DIRS, ".agents/skills"):
            base = f"{self.home}/{folder}"
            entries = sorted(os.listdir(base)) if os.path.isdir(base) else []
            for name in entries:
                path = os.path.join(base, name)
                if os.path.islink(path) and os.path.isdir(path):
                    found.append(os.path.realpath(path))
            if os.path.islink(base) and os.path.isdir(base):
                found.append(os.path.realpath(base))
        for tool in TOOLS:
            plugins = os.path.join(os.path.expanduser("~"), tool.plugin_home) if tool.plugin_home else ""
            if plugins and os.path.isdir(plugins):
                found.append(os.path.realpath(plugins))
        inside = os.path.realpath(self.home)
        return list(dict.fromkeys(f for f in found if not at_or_below(f, inside)))

    def invoke(self, tool: str, prompt: str, raw: str, stage: str, story: typing.Optional[str],
               count: bool = True) -> int:
        """One stage's tool process (`ToolProcesses.invoke`), a session of its own, counted against `--max-stages`
        where `count`."""
        if count:
            self.invocations += 1
        return self.processes.invoke(tool, prompt, raw, stage, story)

    # --- what the files say --------------------------------------------------------------------------------
    def verdict_of(self, story: str) -> str:
        self.profile()
        return verdict_of_story(place("runs"), story)

    def asks_human(self, path: str) -> bool:
        self.profile()
        return needs_human_lines(path) is not None

    def refusal_of(self, story: str, stage: str) -> typing.Optional[RefusalClass]:
        """The refusal class <stage>'s hand-over names on its `back:` line — the file the stage table names for it;
        None where it names none or the stage wrote nothing."""
        self.profile()
        block = story_hand_over(place("runs"), story, stage)
        return workflow().refusal_named(StageName(stage), block) if block is not None else None

    def sent_here(self, story: str, stage: str, verdict: bool = True) -> str:
        """The hand-overs that named a refusal class the stage table routes to <stage> for <story>'s kind — a round
        sent here, said in its prompt with the file to read; the judge's among them unless its verdict is said apart
        (<verdict> False)."""
        kind = StoryKind(self.kind_of(story))
        judges = stage_of(Role.JUDGES)
        said = ""
        for sender in stage_order(kind.value):
            if sender == stage or (sender == judges and not verdict):
                continue
            named = self.refusal_of(story, sender)
            if named is not None and workflow().taker(kind, named) == StageName(stage):
                said += (f" The {sender} stage sent the story here (`back: {named.value}`): "
                         f"{self.runs}/{story}/{stage_files()[sender]}.")
        return said

    def start_stage(self, story: str) -> str:
        self.profile()
        found = start_of(os.getcwd(), place("epics"), place("runs"), story, 1)
        return "" if found is None else found[1] or "none"

    def open_decisions(self, story: str) -> str:
        self.profile()
        return "\n".join(open_decision_files(os.getcwd(), story))

    def delivered(self, story: str) -> bool:
        self.profile()
        try:
            return is_delivered(read_front_matter(find_story(place("epics"), story))[0])
        except GateError:
            return False

    def measure_mutation(self, story: str) -> None:
        """After the judge passed <story>: the profile's `mutation:` over the production files it changed, its score
        journaled (`mutation` with `score=`) and said — informational, never a refusal. Without the key, or without a
        changed production file, skipped and named."""
        profile = self.profile()
        command = str(profile.get("mutation") or "").strip()
        files = changed_production(place("runs"), story)
        if not command or not files:
            why = "the profile names no `mutation:`" if not command else "the story changed no production file"
            print(f"factory: mutation — skipped: {why}; the tests' strength is not measured.")
            self.journal_line(story, f"{utc()}\tmutation\t-\tskipped={'no-key' if not command else 'no-files'}")
            return
        run = mutation_command(command, files)
        print(f"── mutation  (informational — {len(files)} production file(s))")
        code, output = run_mutation(run, os.getcwd(), self.timeout)
        score = score_of(output)
        said = f"{score} % of the mutants killed" if score is not None else "no score in its output"
        print(f"factory: mutation — {said} (exit {code}); a measure to read, never a gate.")
        self.journal_line(story, f"{utc()}\tmutation\t-\texit={code}" + (f"\tscore={score}" if score is not None else ""))

    def stage_reach(self, story: typing.Optional[str]) -> Reach:
        """What a stage of <story> may reach: a stage's, or — for a story whose text did not come from a person
        (`source:`) — an untrusted stage's: offline, no web, no secret in its environment."""
        if not story:
            return Reach.stage()
        self.profile()
        try:
            source = source_of(read_front_matter(find_story(place("epics"), story))[0])
        except GateError:
            return Reach.stage()
        return Reach.stage() if source is StorySource.PERSON else Reach.untrusted_stage()

    def kind_of(self, story: str) -> str:
        """`story`, `journey`, `adopt` or `task` — `story` for one that cannot be read."""
        self.profile()
        try:
            return story_kind(read_front_matter(find_story(place("epics"), story))[0])
        except GateError:
            return "story"

    def stopped_for_human(self, artefact: str, stage: str, story: str) -> int:
        """A stage whose hand-over asks a person (`needs_human:`) has stopped: name the record and the command that
        resumes. 3 when the question is a record — what a backlog run can wait on —, 1 when it names none."""
        err(f"factory: stage '{stage}' asks a person (`needs_human:` in its hand-over) — the run stops here.")
        self.profile()
        rows = [line.split("\t") for line in needs_human_lines(artefact, story) or [] if line.strip()]
        ids = [row[0] for row in rows]
        said = contradiction_in(artefact)
        if said is not None:
            # a specification that contradicts itself is counted apart from a failure (WP-190 F)
            self.journal_line(story, f"{utc()}\tcontradiction\t{stage}" + (f"\tdecision={','.join(ids)}" if ids else ""))
            err(f"factory:   the stage found the specification contradicting itself: {said}")
        if not ids:
            err("factory:   it names no decision record — the stage has to write the question as")
            err("factory:   <story>/decisions/<nn>.md in the story's folder; the next gate refuses a question nobody was asked.")
        for rid in ids:
            record = next((row[2] for row in rows if row[0] == rid and len(row) > 2), "")
            if record and record != "-" and os.path.isfile(record):
                applies = next((row[1] for row in rows if row[0] == rid and len(row) > 1 and row[1] != "-"), "")
                err(f"factory:   decision {rid} → {record} — answer it: factory.sh answer {rid} <option> --why \"…\"")
                err(f"factory:   then: factory.sh run --story {story} — it resumes at "
                    f"{applies or stage}, or earlier where the answer's applies: names an earlier stage")
            else:
                err(f"factory:   decision {rid} is named but its record {record or 'beside the story'} does not exist.")
        # the question is the person's to answer in the main checkout: committed there now, never left for their
        # next commit to meet
        asked = [row[2] for row in rows if len(row) > 2 and row[2] not in ("", "-") and os.path.isfile(row[2])]
        if asked:
            kept = commit_on_main_line(os.path.dirname(asked[0]), asked,
                                       f"chore({story}): ask {', '.join(ids)}\n\nStory: {story}\n")
            if kept.refusal:
                err(f"factory:   the question could not be committed on the main line: {kept.refusal}")
                return 1
        err(f"factory:   read {artefact} and decide; the stages after it were not run.")
        return 3 if ids else 1

    def bump_rounds(self, story: str) -> int:
        path = f"{self.evidence(story)}/.rounds"
        count = int("".join(c for c in read_text(path) if c.isdigit()) or 0) if os.path.isfile(path) else 0
        count += 1
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_utf8(path, f"{count}\n")
        return count

    def reset_rounds(self, story: str, given_from: str) -> None:
        """A person's --from restarts the story's count; the old one is kept beside it, never deleted."""
        path = f"{self.evidence(story)}/.rounds"
        if not os.path.isfile(path):
            return
        os.replace(path, f"{self.evidence(story)}/rounds.{utc('%Y%m%dT%H%M%SZ')}")
        self.journal_line(story, f"{utc()}\trounds-reset\t-\tby=--from")
        print(f"factory: --from {given_from} starts a new count of rounds for {story} (the old one is under "
              f"{self.evidence(story)}/).")

    # --- what a stage is told ----------------------------------------------------------------------------------
    def skill_dirs(self, tool: str) -> typing.List[str]:
        first = TOOL[tool].skills if tool in TOOL else ""
        return [d for d in (first, *TOOL_SKILL_DIRS, ".agents/skills") if d]

    def where_things_are(self, tool: str, story: typing.Optional[str], rules: bool = False, unit: str = "") -> str:
        """What a stage otherwise searches for — the profile, the run folder, the gate's expectations, the
        catalog — named in its prompt, and the shell <unit> has, written from the list its allow-list is written from;
        with <rules>, what every stage is told, for a session without a brief."""
        common = f" What every stage is told: {self.told_everywhere()}." if rules else ""
        catalog = ""
        profile = self.profile()
        knowledge = first_word(profile.get("knowledge", ""))
        if knowledge:
            at = next((f"{d}/{knowledge}/catalog/" for d in self.skill_dirs(tool)
                       if os.path.isdir(f"{d}/{knowledge}/catalog")), "")
            if at:
                catalog = f" The {knowledge} skill's catalog: {at}."
                read = [f"{at}{path}" for path in profile.get("knowledge.read", "").replace(",", " ").split()
                        if os.path.isfile(f"{at}{path}")]
                if read:
                    catalog += f" Before you write code, read once: {', '.join(read)}."
        cli_path = self.cli_rel()
        folders = (f"; the story's run folder {self.runs}/{story}/; its evidence folder {self.evidence_rel()}/{story}/"
                   if story else "")
        return (f"Where things are: the stack profile is {PROFILE_FILE}{folders}; what the gate checks in a stage's file: "
                f"`{self.py} {cli_path} --contract <stage>`.{common}{catalog} {self.tools.offered(unit)}")

    def told_everywhere(self) -> str:
        """What every stage is told, written for a session that works no stage — the file, as its prompt names it."""
        return write_told_everywhere(self.runs, self.cases.every_stage(self).value)

    def cli_rel(self) -> str:
        """The cli as a stage's prompt names it and its allow-list grants it (`ToolChoice.heads`): the project's copy
        (`.agents/factory/factory-cli.py`, linked into a story's worktree), else relative to where the stage works."""
        if os.path.isfile(".agents/factory/factory-cli.py"):
            return ".agents/factory/factory-cli.py"
        return self.cli_path[len(self.pwd) + 1:] if self.cli_path.startswith(self.pwd + "/") else self.cli_path

    def later_refusals(self, story: str, stage: str, where: str) -> str:
        """The reports of the gates after <stage> that refused the story and sent it back."""
        found, seen = "", False
        for later in stage_order():
            if later == stage:
                seen = True
                continue
            if seen and os.path.isfile(f"{self.runs}/{story}/.gate-{later}.txt"):
                found += (f" The {later} gate refused the story and sent it back to {where}: "
                          f"{self.runs}/{story}/.gate-{later}.txt.")
        return found

    def worktree_sentence(self) -> str:
        home = os.environ.get("FACTORY_HOME")
        return f" This story's own worktree: {self.pwd}; the main checkout: {home}." if home else ""

    def guard_sentence(self) -> str:
        """The skills a stage that writes production code applies to every file: the guard, and the frontend craft
        for the files of a page."""
        guard = first_word(self.profile().get("carrier.guard", ""))
        frontend = first_word(self.profile().get("carrier.frontend", ""))
        return ((f" The guard (the profile's carrier.guard): the {guard} skill." if guard else "")
                + (f" The frontend craft for every page, template, stylesheet and client script (the profile's "
                   f"carrier.frontend): the {frontend} skill." if frontend else ""))

    def briefs(self, story: str, stages: typing.Sequence[str],
               dry: bool = False) -> typing.Tuple[str, typing.List[str]]:
        """What <stages> are told for <story>, written into its evidence folder (named only, in a dry run): what every
        stage is told once, each stage's own brief beside it — the files as the prompt names them."""
        folder = posix(brief_dir(self.runs, story))   # a prompt names places with `/`, on Windows too
        every = f"{folder}/{EVERY_STAGE}"
        own = [f"{folder}/{stage}.md" for stage in stages]
        if dry:
            return every, own
        common = None
        for stage in stages:
            brief = self.cases.brief(self, story, stage)
            if common is None:
                common = brief.common
                write_every_stage(self.runs, story, common.value)
            told = brief.own if brief.common == common else brief.said
            write_brief(self.runs, story, stage, written(brief, told, Place(every)).value)
        return every, own

    def opening(self, stage: str, story: str, dry: bool = False) -> str:
        """The prompt's first sentence for one stage: the stage, the story and the brief it works by."""
        every, (own,) = self.briefs(story, [stage], dry)
        return (f"Carry out the {stage} stage of the delivery pipeline for backlog story {story}. Its brief: {own}; "
                f"what every stage is told: {every} — read both whole, then work by them.{self.brief_lines(story, [stage], dry)} "
                f"{READ_ONCE}")

    def brief_lines(self, story: str, stages: typing.Sequence[str], dry: bool) -> str:
        """The brief each stage's hand-over names in its block, said in the prompt itself: a session that works two stages
        reads the second brief less carefully than the first, and the gate refuses a hand-over without it."""
        if dry:
            return ""
        said = [(stage, given_digest(self.runs, story, stage)) for stage in stages]
        said = [(stage, digest) for stage, digest in said if digest]
        if not said:
            return ""
        return " The block of each hand-over names its brief: " + ", ".join(
            f"{stage} `brief: {digest}`" for stage, digest in said) + "."

    def fresh_sentence(self, story: str, stages: typing.Sequence[str], dry: bool) -> typing.Optional[str]:
        """What a fresh restart (RUN-ROUNDS-3) is told in place of the earlier attempt's account: where it works from.
        None where no fresh restart waits for one of <stages>; the mark goes once a real run took it."""
        self.profile()
        fresh = fresh_stage(place("runs"), story)
        if fresh is None or fresh not in stages:
            return None
        if not dry:
            clear_fresh(place("runs"), story)
        report = f"{self.runs}/{story}/.gate-{fresh}.txt"
        plan = f"{self.runs}/{story}/{self.stage_file(stage_of(Role.PLANS))}"
        return (f" This is a fresh restart of the {fresh} stage: the round before was refused exactly as the one before "
                f"it. Work from the story, the plan ({plan}), the gate's report ({report}) and the round record "
                f"({self.evidence(story)}/{ROUNDS_RECORD}) alone — the earlier attempt's hand-over is set aside and its "
                f"account is not yours to continue. The working tree is as that attempt left it; the round record "
                f"names what it changed, and part of it may be right.")

    def reviewed_change(self, story: str, stage: str) -> str:
        """What the stage the reviews run before (`Workflow.reviewed_before`) works from, named in its prompt: it
        starts in a session of its own — never the builder's —, so its input is the story's change as the one change
        set's views hold it (`story.diff`, `changed.txt`) and the review findings the gate kept of it (`reviews.md`,
        `GATE-REVIEW-ANCHORS`) — never the review's report, whose dropped findings are not its. "" for any other
        stage."""
        if workflow().reviewed_before(StoryKind(self.kind_of(story))) != StageName(stage):
            return ""
        evidence = self.evidence(story)
        kept = f"{self.runs}/{story}/{KEPT_FILE}"
        return (f" You start in a session of your own, without the builder's: your input is the story's change — "
                f"{evidence}/story.diff, its files in {evidence}/changed.txt — and the review findings the gate kept "
                f"of it, {kept if os.path.isfile(kept) else f'none ({kept} was not written)'}; never the reports "
                f"under {self.runs}/{story}/reviews/.")

    def prompt_for(self, stage: str, story: str, dry: bool = False) -> str:
        fresh = self.fresh_sentence(story, [stage], dry)
        reviewed = self.reviewed_change(story, stage)
        if fresh is not None:
            guard = self.guard_sentence() if stage in stage_named() and stage_named()[stage].guarded else ""
            return (f"{self.opening(stage, story, dry)}{self.worktree_sentence()} "
                    f"{self.where_things_are(self.tool_in_flight, story, unit=stage)}{guard}{reviewed}{fresh}")
        repeat = ""
        if os.path.isfile(f"{self.runs}/{story}/.gate-{stage}.txt"):
            repeat = f" The gate refused this stage before: {self.runs}/{story}/.gate-{stage}.txt."
        later = self.later_refusals(story, stage, "this stage")
        if later and stage == self.start_stage(story):
            repeat += later
        if stage != stage_of(Role.JUDGES):
            repeat += self.sent_here(story, stage)
        if stage == stage_of(Role.TESTS):
            repeat += self.red_stale_sentence(story)
        if stage == stage_of(Role.JUDGES) and os.path.isfile(f"{self.runs}/{story}/.judge-previous.md"):
            repeat = f" This is a repeat round; the previous verdict: {self.runs}/{story}/.judge-previous.md."
        guard = self.guard_sentence() if stage in stage_named() and stage_named()[stage].guarded else ""
        return (f"{self.opening(stage, story, dry)}{self.worktree_sentence()} "
                f"{self.where_things_are(self.tool_in_flight, story, unit=stage)}{guard}{reviewed}{repeat}")

    def integrate_prompt(self, story: str, conflicts: str, lost: typing.Optional[Lost] = None) -> str:
        if lost:
            target = integration_target(self.runs, story) or "the main line"
            return (f"{self.opening('integrate', story)} The resolution of the merge changed a "
                    f"test the main line holds — {lost_text(lost)}. Put the main line's side back beside the story's "
                    f"(`git show {target}:<file>` shows it) and edit nothing else; the merge is committed, add a row "
                    f"for each file to integrate.md.{self.worktree_sentence()} "
                    f"{self.where_things_are(self.tool_in_flight, story, unit=stage_of(Role.INTEGRATES))}")
        return (f"{self.opening('integrate', story)} Merging the main line into this story's "
                f"branch stopped on conflicts in: {conflicts}. Their list: {self.evidence(story)}/conflicts."
                f"{self.worktree_sentence()} "
                f"{self.where_things_are(self.tool_in_flight, story, unit=stage_of(Role.INTEGRATES))}")

    # --- the gate --------------------------------------------------------------------------------------------
    def owned_invoke(self, story: str, window: str, call: typing.Callable[[], int]) -> int:
        """The tool of an owned window. Stopped inside it — an interrupt, a signal that ends the tool — the window is
        closed before the run ends: its end journaled, the person's parts compared and the digest gone, so a person
        may change the story before the next run."""
        try:
            return call()
        except (Stopped, KeyboardInterrupt):
            self.journal_line(story, f"{utc()}\tstage-end\t{window}\texit=stopped")
            self.gates.owned("end", window, story, 1)
            raise

    def gate(self, stage: str, story: str, gate_path: typing.Optional[str] = None, before: bool = False) -> int:
        """The gate of <stage> over <story> (`GateProcess.gate`), never under a pipeline that changed under the run;
        <before> the stage, over its inputs alone."""
        gate_path = gate_path or self.gate_path
        if not os.path.isfile(gate_path):
            err(f"factory: no gate at {gate_path} — run 'factory.sh setup'")
            return 2
        os.makedirs(f"{self.runs}/{story}", exist_ok=True)
        os.makedirs(self.evidence(story), exist_ok=True)
        if self.guard_pipeline(stage, story):
            raise Stopped(7)
        if self.verdict_stands(stage, story, before):
            return 0
        return self.gates.gate(stage, story, gate_path, before)

    @decides("RUN-WINDOW-4")
    def verdict_stands(self, stage: str, story: str, before: bool = False) -> bool:
        """A builder stage's gate whose newest verdict on today's inputs is a pass is not judged again: the pass stands,
        journaled as standing (`reused=<seq>`) so the order of the passes stays the story's. Only the builder's gates —
        the verifier's and integrate's deliver, and a delivery is no verdict to reuse."""
        found = workflow().stage(StageName(stage))
        if found is None or found.window is not Window.BUILDER:
            return False
        self.profile()
        runs = place("runs")
        try:
            story_path: typing.Optional[str] = find_story(place("epics"), story)
        except GateError:
            story_path = None
        inputs = inputs_digest(os.getcwd(), runs, story, stage, story_path, self.checkouts, before)
        passed = standing_pass(runs, story, stage, inputs)
        if passed is None:
            return False
        print(f"factory: gate '{stage}' passed on these inputs at journal line {passed} — the verdict stands, it is not "
              f"judged again.")
        stood: typing.Mapping[str, str] = next((e["fields"] for e in journal_events(runs, story)
                                                if e["seq"] == passed), {})
        self.journal_line(story, "\t".join([utc(), "gate", stage, "exit=0", "by=runner"]
                                            + ([f"contract={stood['contract']}"] if stood.get("contract") else [])
                                            + (["before=1"] if before else [])
                                            + [f"inputs={inputs}", reads_field(hand_over_reads(runs, story, stage, before)),
                                               f"reused={passed}"]))
        return True


    # --- the budget before a dispatch ------------------------------------------------------------------------
    def used_tokens(self, story: str) -> int:
        try:
            self.profile()
            runs = place("runs")
            return sum(tokens_of(entry) for s in run_stories(runs) if s == story for entry in journal_usage(runs, s).values())
        except (OSError, ValueError, GateError):
            return 0

    def may_dispatch(self, story: str, what: str, count: int = 1) -> typing.Union[int, str, None]:
        """The claim renewed, the story's budget and the cap on stages checked before an invocation, never after.
        None when it may run, else the exit code (5 the checkout is gone, 4 a limit)."""
        self.checkpoint()
        if not self.renew():
            err(f"factory: the checkout was taken over by another worker before {what} — stopping.")
            return 5
        if self.story_budget and self.used_tokens(story) >= self.story_budget:
            return "budget"
        if self.max_stages and self.invocations + count - 1 >= self.max_stages:
            return "stages"
        return None

    def window(self, story: str, tool: str, window: str, stages: typing.Sequence[str], prompt: str) -> int:
        """One shared process — the builder or the verifier — from its snapshot to its usage line; the tool's exit
        code, or 7 when a person's file changed in it."""
        raw = f"{self.evidence(story)}/{window}.{utc('%H%M%S')}.out"
        self.gates.observe(story, Edge.START, window)
        self.gates.owned("start", window, story)
        tool = self.tools.tool_for(window, tool)
        self.journal_line(story, f"{utc()}\tstage-start\t{window}\ttool={tool}{self.tools.effort_field(tool, window)}"
                                 f"\tstages={','.join(stages)}\tholder={self.holder}")
        began = time.time()
        invoked = self.owned_invoke(story, window, lambda: self.invoke(tool, prompt, raw, window, story))
        self.processes.record_usage(story, window, tool, raw, int(time.time() - began))
        self.journal_line(story, f"{utc()}\tstage-end\t{window}\texit={exit_field(invoked)}")
        # What the window changed is recorded however it ended: a file a stage made before the tool failed or a signal
        # stopped it is the story's all the same, and only `stages-made.txt` takes an untracked file into its commit.
        self.gates.observe(story, Edge.END, window)
        self.gates.record("--record-changes", story, window)
        # The window closes before a signal that arrived ends the run: the person may change the story before the next.
        if self.gates.owned("end", window, story, invoked) != 0:
            return 7
        self.checkpoint()
        if invoked != 0:
            err("factory: the tool exited non-zero during the shared stages.")
            return 1
        return 0

    # --- the shared processes ----------------------------------------------------------------------------------
    @decides("RUN-LIMIT-3")
    def budget_note(self, story: str, what: str) -> int:
        err(f"factory: story {story} has reached its --story-budget {self.story_budget} — {what} are not dispatched.")
        return 4

    def builder_window(self, story: str, tool: str, stages: typing.Sequence[str], start: str, dry: bool) -> int:
        """Plan to tidy in one tool process, so each stage builds on what the one before read; the process runs each
        stage's gate itself. The tool's exit, 0 in a dry run."""
        tool = self.tools.tool_for("builder", tool)
        prompt = (f"Carry out these stages of the delivery pipeline for backlog story {story}, one after another, in "
                  f"this one session: {', '.join(stages)}. {self.window_briefs(story, stages, dry)} The gate: "
                  f"`{self.py} {self.gate_rel} --story {story} --stage <stage> --brief`; the skeletons: "
                  f"`{self.py} {self.cli_rel()} --files-skeleton {story} <stage>`, "
                  f"`{self.py} {self.cli_rel()} --plan-skeleton {story}`. "
                  f"{self.where_things_are(tool, story, unit='builder')}")
        prompt += self.guard_sentence()
        fresh = self.fresh_sentence(story, stages, dry)
        if fresh is not None:
            prompt += fresh
        else:
            prompt += "".join(self.sent_here(story, stage, verdict=False) for stage in stages)
        if stage_of(Role.TESTS) in stages:
            prompt += self.red_stale_sentence(story)
        for earlier in stages if fresh is None else ():
            if os.path.isfile(f"{self.runs}/{story}/.gate-{earlier}.txt"):
                prompt += f" The gate refused stage {earlier} before: {self.runs}/{story}/.gate-{earlier}.txt."
        prompt += self.later_refusals(story, stages[-1], f"stage {start}") if fresh is None else ""
        judged = f"{self.runs}/{story}/{stage_files()[stage_of(Role.JUDGES)]}"
        if fresh is None and os.path.isfile(judged) and self.verdict_of(story) == "changes-requested":
            prompt += f" The judge asked for changes: {judged}."
        print(f"── stage {'+'.join(stages)}  (tool: {tool}, one shared context)")
        if dry:
            self.processes.dry_lines(tool, prompt, "builder")
            return 0
        refused = self.may_dispatch(story, "the shared stages")
        if refused == "budget":
            return self.budget_note(story, "the shared stages")
        if refused == "stages":
            err(f"factory: --max-stages {self.max_stages} reached before the shared stages of {story}.")
            return 4
        if isinstance(refused, int):
            return refused
        return self.window(story, tool, "builder", stages, prompt)

    def window_briefs(self, story: str, stages: typing.Sequence[str], dry: bool) -> str:
        every, own = self.briefs(story, stages, dry)
        return (f"What every stage is told: {every} — read it whole first; each stage's brief, read whole before the "
                f"stage: {', '.join(f'{stage} {path}' for stage, path in zip(stages, own))}."
                f"{self.brief_lines(story, stages, dry)} {READ_ONCE}")

    def run_reviews(self, story: str, tool: str, dry: bool) -> int:
        """One review process per story: the review skill with the project's rule sets loaded beside it — the skills with
        rule ids the stages that write the change carry, so what is checked is what was loaded —, writing
        reviews/review.md in the skill's format; the gate then keeps the findings that hold in reviews.md, which tidy and
        the judge read. A rule set reaches the reviewer as its rule index, written into the story's brief folder from
        the skill as the project installs it — a published rule set or the project's own alike —, never stale; the
        skill itself is opened only to understand one of its rules."""
        self.profile()
        profile = read_profile(resolve_profile(None, os.getcwd()))
        anchors = ProjectAnchors(os.getcwd(), profile)
        sets = anchors.rule_sets()
        # where this project writes its rules down beyond its documents — the factory's knowledge, never the skill's
        sources = anchors.sources()
        folder = f"{self.runs}/{story}/reviews"
        report = f"{folder}/{REVIEW_REPORT}.md"
        against = ", ".join(sets) or "the project's written rules alone"
        # A rule a check this project runs holds is the check's to judge: its rule set's index leaves it out.
        holding = anchors.holding()
        held = f", {len(holding.held)} rule(s) held by checks this project runs left out" if holding.held else ""
        print(f"   review: {against} — one process{held}; the gate keeps the "
              f"findings that hold in {self.runs}/{story}/{KEPT_FILE}")
        # The reviewer is told what reaches it by name (`processes: [review]`), not what every stage is told; the form
        # of its report is the review skill's, the one the gate reads.
        every = f"{posix(brief_dir(self.runs, story))}/{REVIEW_BRIEF}"
        indexes = [(skill, folder, f"{posix(brief_dir(self.runs, story))}/{RULE_INDEXES}/{skill}.md", text)
                   for skill, folder, text in rule_set_indexes(os.getcwd(), sets, SKILL_FOLDERS, holding)]
        if not dry:
            write_file(every, self.cases.told_to(self, REVIEW_PROCESS).value.rstrip() + "\n")
            for _skill, _folder, path, text in indexes:
                write_file(path, text)
        loaded = (f"with the rule sets {', '.join(f'`{s}`' for s in sets)} loaded beside it as their rule indexes — "
                  f"{', '.join(path for _skill, _folder, path, _text in indexes)}: one line per rule, its id and its "
                  f"words, and at the top `applies_to:`, the parts of a change the rule set is about — check each changed "
                  f"file against the rule sets that apply to its part, a finding citing its rule as "
                  f"`rule:<skill>/<slug>`; open a skill itself "
                  f"({', '.join(f'`{folder}/`' for _skill, folder, _path, _text in indexes)}) only to understand one of "
                  f"its rules; another skill's rule anchors nothing here"
                  if sets
                  else "with no rule set — no stage that writes the change carries a skill with rule ids — check the "
                       "change against the project's written rules")
        prompt = (f"Review the change of backlog story {story}: apply the `{REVIEW_SKILL.value}` skill, {loaded}, to the "
                  f"diff {self.evidence(story)}/story.diff, as *A review the runner started* in {every} says; the "
                  f"skill's report format is the one the gate reads.{sources} Its input beside the diff: the story and "
                  f"its epic (epic.md beside it), {self.runs}/{story}/plan.md with its amendments.md, tests.md and "
                  f"build.md, and the product and technical description. Your report: {report}. "
                  f"{self.where_things_are(self.tools.tool_for(REVIEW_PROCESS, tool), story, unit=REVIEW_PROCESS)}")
        if dry:
            print(f"   would run ({REVIEW_PROCESS}): {prompt}")
            return 0
        refused = self.may_dispatch(story, "the review")
        if refused == "budget":
            return self.budget_note(story, "the review")
        if refused == "stages":
            err(f"factory: --max-stages {self.max_stages} reached before the review of {story}.")
            return 4
        if isinstance(refused, int):
            return refused
        os.makedirs(folder, exist_ok=True)
        os.makedirs(self.evidence(story), exist_ok=True)
        # a repeat round reviews today's change, never last round's — and keeps nothing of last round's findings
        for old in glob.glob(f"{folder}/*.md") + glob.glob(f"{self.runs}/{story}/{KEPT_FILE}"):
            os.remove(old)
        self.reviewer(story, tool, prompt)
        if self.sift_reviews(story):
            gate_report = f"{self.runs}/{story}/.gate-reviews.txt"
            print("   review: not in the review skill's format, back to the reviewer once")
            self.reviewer(story, tool, prompt + (
                f" The gate refused your report as not in the review skill's format ({gate_report}): write it again, "
                f"in the skill's report format."))
            self.sift_reviews(story)
        self.checkpoint()
        return 0

    def reviewer(self, story: str, tool: str, prompt: str) -> None:
        """The review process, one tool process, waited for — one window in the journal and in the usage, `review`."""
        report = f"{self.runs}/{story}/reviews/{REVIEW_REPORT}.md"
        used = self.tools.tool_for(REVIEW_PROCESS, tool)
        began = time.time()
        self.journal_line(story, f"{utc()}\tstage-start\t{REVIEW_PROCESS}\ttool={used}"
                                 f"{self.tools.effort_field(used, REVIEW_PROCESS)}\tholder={self.holder}")
        raw = f"{self.evidence(story)}/{REVIEW_PROCESS}.{utc('%H%M%S')}.out"
        code = self.invoke(used, prompt, raw, REVIEW_PROCESS, story, count=False)
        self.invocations += 1
        self.processes.record_usage(story, REVIEW_PROCESS, used, raw, int(time.time() - began))
        self.journal_line(story, f"{utc()}\tstage-end\t{REVIEW_PROCESS}\texit={exit_field(code)}")
        if not os.path.isfile(report):
            err(f"factory: the reviewer left no {report} — the judge runs its passes itself and says so.")

    @decides("RUN-REVIEWS-1")
    def sift_reviews(self, story: str) -> typing.List[str]:
        """The gate keeps the review findings that hold (`GATE-REVIEW-ANCHORS`); the report it refused as not in the
        review skill's format, which goes back to the reviewer once — empty where it refused none."""
        if not self.gates.installed():
            return []
        os.makedirs(f"{self.runs}/{story}", exist_ok=True)
        return refused_reviews(place("runs"), story) if self.gates.reviews(story) else []

    def verifier_window(self, story: str, tool: str, stages: typing.Sequence[str], dry: bool) -> int:
        """Judge and document in one tool process — never one process with the builder: the judge's independence
        from the builder is the point of the split. The tool's exit, 0 in a dry run."""
        tool = self.tools.tool_for("verifier", tool)
        document = (f" The skeleton: `{self.py} {self.cli_rel()} --document-skeleton {story}`; the document gate: "
                    f"`{self.py} {self.gate_rel} --story {story} --stage document --brief`.") if stage_of(Role.DELIVERS) in stages else ""
        prompt = (f"Carry out these stages of the delivery pipeline for backlog story {story}, one after another, in "
                  f"this one session: {', '.join(stages)}. {self.window_briefs(story, stages, dry)}{document} "
                  f"{self.where_things_are(tool, story, unit='verifier')}")
        print(f"── stage {'+'.join(stages)}  (tool: {tool}, one shared context)")
        if dry:
            self.processes.dry_lines(tool, prompt, "verifier")
            return 0
        refused = self.may_dispatch(story, "the shared stages")
        if refused == "budget":
            return self.budget_note(story, "the shared stages")
        if refused == "stages":
            err(f"factory: --max-stages {self.max_stages} reached before the shared stages of {story}.")
            return 4
        if isinstance(refused, int):
            return refused
        judge = f"{self.runs}/{story}/judge.md"
        if os.path.isfile(judge):
            os.replace(judge, f"{self.runs}/{story}/.judge-previous.md")
        return self.window(story, tool, "verifier", stages, prompt)

    # --- a story's stages ----------------------------------------------------------------------------------------
    def run_stages(self, story: str, tool: str, start: typing.Optional[str] = None, dry: bool = False) -> int:
        """The story's stages from <start> on, in the checkout it is called in (`RunStoryUseCase`)."""
        shared = frozenset(window for window, on in ((Window.BUILDER, self.shared_builder),
                                                     (Window.VERIFIER, self.shared_verifier)) if on)
        gate_first, self.gate_first = self.gate_first, False
        return self.cases.run_story(self, tool, story, start, dry, gate_first, shared)

    def red_proof_stale(self, story: str, start: str) -> bool:
        """A story whose red proof went stale goes to its test stage: a gate that holds the red proof (build, tidy)
        refuses a test changed after it was seen failing, and only the test stage can record it again — as a step of
        the runner, never as a stage's question and never as a round. A merge of the main line into the story's
        branch is what changes a test that way (the resumed story's merge, the integrate stage's resolution, the
        integration a gate refused afterwards); the test stage records the tests as they now are, a break where the
        code already meets them. True when it went stale."""
        self.profile()
        moved = stale_red_proof(os.getcwd(), place("runs"), story, start)
        if not moved:
            self.red_stale.pop(story, None)
            return False
        self.red_stale[story] = moved
        self.journal_line(story, f"{utc()}\tred-stale\ttest\tfrom={start}\ttests={len(moved)}")
        print(f"factory: {', '.join(moved)} changed after the test stage saw it fail — the red proof is about the "
              f"earlier version, so the story goes to its test stage to record it on the files as they are, then "
              f"'{start}' runs again.")
        return True

    def red_stale_sentence(self, story: str) -> str:
        moved = self.red_stale.get(story)
        if not moved:
            return ""
        return (f" The story's tests changed after the test stage saw them fail — the main line was merged into the "
                f"story's branch: {', '.join(moved)}. Record each as it now is and change nothing it asserts: red "
                f"where the code before this story fails it, else its break under {self.runs}/{story}/breaks/ "
                f"(`<Class>--<method>.patch`, the smallest change to the production code that turns it red).")

    def gate_before(self, stage: str, story: str) -> int:
        """The gate of <stage> before the stage runs (`--before`): it judges the stage's inputs — never the stage's own
        hand-over, which is its output, whatever an earlier pass left of it — and opens a new pass of the stage."""
        return self.gate(stage, story, before=True)

    def quiet_gate(self, stage: str, story: str) -> int:
        """A gate whose lines nobody reads — the runner asks it only whether a file already holds."""
        with open_utf8(os.devnull, "w") as null:
            saved = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = null
            try:
                return self.gate(stage, story)
            finally:
                sys.stdout, sys.stderr = saved

    def run_one(self, story: str, tool: str, stage: str) -> int:
        """One stage in a process of its own, a new session of its tool; 0 when it ran and its file stands, else the
        run's exit code."""
        self.checkpoint()
        if not self.renew():
            err(f"factory: the checkout was taken over by another worker before stage '{stage}' — stopping.")
            return 5
        if self.story_budget and self.used_tokens(story) >= self.story_budget:
            err(f"factory: story {story} has used {self.used_tokens(story)} tokens of its")
            err(f"factory:   --story-budget {self.story_budget} — stage '{stage}' is not dispatched; the work so far stays.")
            return 4
        if self.max_stages and self.invocations >= self.max_stages:
            err(f"factory: --max-stages {self.max_stages} reached before stage '{stage}' of {story} — nothing more is")
            err("factory:   dispatched; the work so far stays as it is and the next run continues from it.")
            return 4
        stage_started = utc()
        # The previous verdict is an input to the next one, not something to overwrite.
        if stage == stage_of(Role.JUDGES) and os.path.isfile(f"{self.runs}/{story}/judge.md"):
            os.replace(f"{self.runs}/{story}/judge.md", f"{self.runs}/{story}/.judge-previous.md")
        artefact = self.artefact(story, stage)
        evidence = self.evidence(story)
        had_file = os.path.isfile(artefact)
        # The plan's and the document's file start as the pipeline's skeleton; a skeleton the pipeline wrote is kept
        # aside, so a stage that left it untouched produced nothing. A file an earlier pass left is no skeleton.
        skeleton = {"document": "--document-skeleton", "plan": "--plan-skeleton"}.get(stage)
        if skeleton and self.gate_installed():
            self.cli(skeleton, story)
        with contextlib.suppress(OSError):
            os.remove(f"{evidence}/{stage}.skeleton")
        if not had_file and skeleton and os.path.isfile(artefact):
            os.makedirs(evidence, exist_ok=True)
            shutil.copy(artefact, f"{evidence}/{stage}.skeleton")
        self.gates.observe(story, Edge.START, stage)
        tool = self.tools.tool_for(stage, tool)
        flags, note = self.tools.model_choice(tool, stage)
        requested = self.tools.model_key(tool, stage)
        model_fields = (f"\tmodel_requested={requested}" if requested else "") + \
            (f"\tmodel_applied=no ({note})" if note else "")
        if note:
            print(f"factory: model.{tool}.{stage}: {requested} — {note}")
        self.gates.owned("start", stage, story)
        self.journal_line(story, f"{stage_started}\tstage-start\t{stage}\ttool={tool}{model_fields}"
                                 f"{self.tools.effort_field(tool, stage)}\tholder={self.holder}")
        raw = f"{evidence}/{stage}.{utc('%H%M%S')}.out"
        began = time.time()
        invoked = self.owned_invoke(story, stage, lambda: self.invoke(tool, self.prompt_for(stage, story), raw, stage,
                                                                       story))
        self.processes.record_usage(story, stage, tool, raw, int(time.time() - began))
        # recorded however the stage ended, as a shared window's: the files it made reach the story's commit
        self.gates.observe(story, Edge.END, stage)
        self.gates.record("--record-changes", story, stage)
        if self.gates.owned("end", stage, story, invoked) != 0:
            self.journal_line(story, f"{utc()}\tstage-end\t{stage}\texit=owned")
            return 7
        if invoked != 0:
            self.journal_line(story, f"{utc()}\tstage-end\t{stage}\texit={exit_field(invoked)}")
            self.checkpoint()
            err(f"factory: the tool exited non-zero during stage '{stage}'.")
            return 1
        self.journal_line(story, f"{utc()}\tstage-end\t{stage}\texit=0")
        self.checkpoint()
        if not os.path.isfile(artefact):
            err(f"factory: stage '{stage}' produced no {artefact} — a stage is finished when its file exists.")
            return 1
        kept = f"{evidence}/{stage}.skeleton"
        if os.path.isfile(kept) and read_raw(kept) == read_raw(artefact):
            err(f"factory: stage '{stage}' produced no {artefact} beyond the pipeline's skeleton — a stage is finished "
                "when it wrote its file.")
            return 1
        return 0

    # --- a story in its worktree (WP-92) -------------------------------------------------------------------------
    def as_home(self, step: typing.Callable[..., typing.Optional[int]], *args: str,
                capture: str = "merged") -> typing.Tuple[int, str]:
        """A worktree step done in this process as in the main checkout — its directory, no FACTORY_HOME, the places
        its profile sets — and everything restored after it: (exit code, what it said). `capture` keeps what it
        says: `merged` both streams, `out` its standard output (the rest goes on to the terminal), `none` nothing."""
        home = os.environ.get("FACTORY_HOME") or self.home
        saved_cwd, saved_home = os.getcwd(), os.environ.pop("FACTORY_HOME", None)
        said = io.StringIO()
        flush()
        try:
            os.chdir(home)
            set_places(read_profile(resolve_profile(os.environ.get("FACTORY_PROFILE") or None, home)))
            out = contextlib.redirect_stdout(said) if capture in ("merged", "out") else contextlib.nullcontext()
            errors = contextlib.redirect_stderr(said) if capture == "merged" else contextlib.nullcontext()
            with out, errors:
                code = step(home, *args)
        finally:
            os.chdir(saved_cwd)
            if saved_home is not None:
                os.environ["FACTORY_HOME"] = saved_home
            self.profile()
        return code or 0, said.getvalue().rstrip("\n")

    def link_worktree(self, story: str) -> None:
        def link(home: str, story: str) -> int:
            if not has_worktree(story, home):
                print(f"factory: {story} has no worktree", file=sys.stderr)
                return 1
            link_places(worktree_of(story, home), home, place("runs"))
            return 0
        self.as_home(link, story, capture="none")

    def integrate_stage(self, story: str, tool: str, conflicts: str,
                        lost: typing.Optional[Lost] = None) -> typing.Optional[int]:
        """One integrate stage session — the conflicts, or a repair of a resolution that lost the main line's side of a
        test — then the profile's formatter and the merge committed and squashed. None when it is, else an exit code."""
        what = f"the resolution lost the main line's side of {', '.join(rel for rel, _ in lost)}" if lost \
            else f"the merge stopped on: {conflicts}"
        print(f"── stage integrate  (tool: {tool}, fresh context — {what})")
        self.link_worktree(story)
        self.tool_in_flight = tool
        raw = f"{self.evidence(story)}/integrate.{utc('%H%M%S')}.out"
        began = time.time()
        self.gates.owned("start", "integrate", story)
        tool = self.tools.tool_for("integrate", tool)
        self.journal_line(story, f"{utc()}\tstage-start\tintegrate\ttool={tool}\tholder={self.holder}")
        code = self.owned_invoke(story, "integrate", lambda: self.invoke(
            tool, self.integrate_prompt(story, conflicts, lost), raw, "integrate", story))
        self.processes.record_usage(story, "integrate", tool, raw, int(time.time() - began))
        self.journal_line(story, f"{utc()}\tstage-end\tintegrate\texit={exit_field(code)}")
        if self.gates.owned("end", "integrate", story, code) != 0:
            return 7
        self.checkpoint()
        record = f"{self.runs}/{story}/integrate.md"
        if os.path.isfile(record) and self.asks_human(record):
            self.drop_lock()
            return self.stopped_for_human(record, "integrate", story)
        # The formatter is mechanical: what the resolution left for it is corrected here, not spent as a round.
        fix = self.profile().get("formatFix", "").strip()
        if fix:
            print(f"── formatFix  (the profile's, over what the integrate stage resolved: {fix})")
            with self.step(story, "format"):
                fixed, said = run_command(fix, self.pwd)
            if fixed != 0:
                err(f"factory: the profile's formatFix exited {fixed} — the gate's format check decides: "
                    f"{said.strip()[-300:]}")
        code, out = self.as_home(lambda home, story: integrate_finish(home, place("runs"), place("epics"), story), story)
        print(out)
        if code != 0:
            err(f"factory: the conflicts of {story} are not resolved — needs-human: the worktree {self.pwd} holds the "
                "merge.")
            return 1
        return None

    def run_story(self, story: str, tool: str, start: typing.Optional[str], dry: bool) -> int:
        """Every story in its worktree: made or brought up to date and linked, under the lock; the stages run in it
        with the run folder named absolutely and FACTORY_HOME naming this checkout; delivered, its worktree goes."""
        if dry:
            return self.run_stages(story, tool, start, dry)
        code = self.take_pipeline()
        if code:
            return code
        # Several factories on one backlog (WP-93): the story is claimed on the remote before anything runs —
        # another factory's claim skips it, a branch rule or an id collision stops for a person.
        if claim_config_here(self.home):
            code, out = self.cli("--claim-story", story, quiet=False)
            if out:
                print(out)
            if code == 3:
                return 0
            if code != 0:
                err(f"factory: {story} could not be claimed — needs-human (see above).")
                return 1
        # A story resumed in its worktree is merged with the main line here: the runner's own step, shown running.
        resumed = has_worktree(story, self.home)
        with self.step(story, "merge") if resumed else contextlib.nullcontext():
            self.take_lock()
            try:
                _, out = self.as_home(lambda home, story: worktree_prepare(home, place("runs"), story,
                                                                           self.checkouts), story, capture="out")
            finally:
                self.drop_lock()
        wt = out.split("\n")[-1] if out else ""
        if wt.startswith("none"):
            print(f"factory: {story} runs in the checkout — {wt[len('none — '):] if wt.startswith('none — ') else wt}")
            return self.run_stages(story, tool, start, dry)
        if not wt:
            err(f"factory: no worktree could be made for {story} — nothing ran.")
            return 1
        print(f"factory: {story} works in its worktree, {wt[len(self.home) + 1:] if wt.startswith(self.home + '/') else wt}")
        self.profile()
        self.add_dirs = [f"{self.home}/{linked}" for linked in (self.runs_rel, place("epics"), place("discovery"))
                         if linked and os.path.isdir(f"{self.home}/{linked}")]
        self.read_dirs = [f"{self.home}/{linked}" for linked in
                          (".agents/factory", self.evidence_rel(), *TOOL_SKILL_DIRS, ".agents/skills")
                          if os.path.isdir(f"{self.home}/{linked}")]
        os.chdir(wt)
        self.pwd = wt
        self.checkouts.enter(wt)                 # the story's worktree: a checkout of its own, asked as it is entered
        os.environ["FACTORY_HOME"] = self.home
        self.runs = f"{self.home}/{self.runs_rel}"
        try:
            # Resumed onto a main line that changed what the story changes: the conflicts are resolved first, so the
            # next stage works on the main line as it is.
            resolved = self.cases.resolve(self, tool, story, out) if "\nconflict: " in "\n" + out else None
            if resolved is None:
                if "\nconflict: " in "\n" + out:
                    self.link_worktree(story)
                code = self.run_stages(story, tool, start, dry)
            else:
                code = resolved
        finally:
            os.chdir(self.home)
            self.pwd = self.home
            os.environ.pop("FACTORY_HOME", None)
            self.runs = self.runs_rel
            self.add_dirs, self.read_dirs = [], []
            self.profile()
        if code == 0 and self.delivered(story):
            self.take_lock()
            try:
                self.as_home(worktree_remove, story, capture="none")
            finally:
                self.drop_lock()
            self.checkouts.leave(wt)
        return code

    # --- requests (WP-91) --------------------------------------------------------------------------------------
    # A request is worked in a process of its own, `factory-cli.py --work-request <id>`, in the main checkout and under
    # this runner's claim: before the next story, between the stages of a running one (never one about that story), and
    # in a slot of its own in a parallel run. `run` and `stop` are the runner's own: a story to run next, the end.
    def queue(self) -> RequestQueue:
        """The requests as this runner works them (`RequestQueue`), read where the profile puts them."""
        return self.cases.queue(self)

    def request_argv(self, request: RequestFacts, tool: str) -> typing.List[str]:
        argv = [sys.executable, self.cli_path, "--work-request", request["id"], "--tool", tool]
        return argv

    def request_env(self) -> typing.Dict[str, str]:
        env = self.home_env()
        env.update(FACTORY_RUNNER_WORKER=self.worker,
                   FACTORY_RUNNER_PYTHON=self.py)
        return env

    def work_requests(self, tool: str, busy: typing.Iterable[str] = ()) -> None:
        """Every request a skill works that is not about a story in <busy>, one after another, each in its own process
        in the main checkout. A signal that arrived ends the loop between two of them."""
        if not self.gate_installed():
            return
        worked: typing.Set[str] = set()
        while True:
            self.checkpoint()
            request = self.queue().next(busy)
            if request is None or request["id"] in worked:
                return
            worked.add(request["id"])
            print(f"══ request {request['id']}  ({request['kind']} {target_text(request)}, by {request.get('by', '?')})")
            code, _ = self.run(self.request_argv(request, tool), cwd=self.home, env=self.request_env())
            self.queue().ended(request, code)

    def between_stages(self, story: str, tool: str) -> None:
        """Before a stage of a story: `down` asked — the run ends here, as after a TERM, the story resumable —; then,
        where the runner runs the story alone, the requests that are not about it."""
        self.checkpoint()
        if self.options.child:
            return
        self.work_requests(tool, busy=(story,))
        self.profile()

    def wait_or_wake(self, interval: float) -> None:
        """The watch's pause, cut short by a request: a person's press runs within seconds, not after the interval."""
        end = time.time() + interval
        while time.time() < end:
            self.sleep(min(2, max(0.1, end - time.time())))
            if stop_record(self.stop_file, self.worker) is not None or (self.lane and os.path.isfile(self.backlog_file) != self.backlog_seen):
                return
            with contextlib.suppress(OSError):
                if self.queue().any_queued():
                    return

    # --- one request, in its own process ----------------------------------------------------------------------
    @contextlib.contextmanager
    def locked(self) -> typing.Iterator[None]:
        self.take_lock()
        try:
            yield
        finally:
            self.drop_lock()

    def work_request(self, request_id: str, tool: str) -> RequestWorked:
        """One request worked (`WorkRequestUseCase`): what it said and its exit — 0 when it is done (and gone), 3 when
        its skill asked a person (waiting), 1 when it failed (kept, `error:`)."""
        self.profile()
        code = self.take_pipeline()
        if code:
            return RequestWorked(1, [])
        return self.cases.work_request(self, request_id, tool)

    def press(self, kind_name: str, fields: typing.Mapping[str, str], words: str, by: str) -> RequestFacts:
        """A press as the request it would write: its fields, an id of now, the person who pressed."""
        return dict(fields, id=f"{utc('%Y%m%dT%H%M%S')}-{kind_name}", kind=kind_name, words=words,
                    by=" ".join((by or default_by(self.home)).split()), path=None)

    def default_tool(self) -> str:
        return first_word(self.profile().get("tool", "")) or "stand-in"

    def tools_ready(self, tool: str) -> int:
        """Before the first stage: every tool the run may start is a known record whose binary is on the PATH — a run
        that could not start a later unit's tool starts nothing. A `tool.<stage>` for a stage a shared process carries
        is named: the unit is the process (`tool.builder`, `tool.verifier`), never a silent split."""
        if os.environ.get("FACTORY_TOOL_CMD") or tool == "stand-in":
            return 0
        missing = [t for t in self.tools.tools_of_run(tool) if t not in TOOL or not which(TOOL[t].command[0])]
        if missing:
            err(f"factory: the run would start {', '.join(missing)}, which "
                + ("is" if len(missing) == 1 else "are") + " no known tool or not on the PATH (tool / tool.<unit> in "
                "the profile) — nothing started")
            return 2
        shared = {stage for stages in stage_windows().values() for stage in stages}
        for key in sorted(self.profile()):
            if key.startswith("tool.") and key[5:] in shared:
                print(f"factory: note — `{key}` names a stage a shared process carries; the unit is the process "
                      f"(`tool.builder` / `tool.verifier`), with `stages: separate` each stage is one")
        return 0

    # --- the backlog -------------------------------------------------------------------------------------------
    def parallel_slots(self) -> typing.Optional[int]:
        """How many stories run at once: --parallel, else FACTORY_PARALLEL, else the profile's `parallel:`, else 1."""
        given = self.parallel or os.environ.get("FACTORY_PARALLEL") or first_word(self.profile().get("parallel", "")) or "1"
        if not given.isdigit() or int(given) == 0:
            err(f"factory: parallel takes a whole number of stories, 1 or more — not '{given}'")
            return None
        return int(given)

    def run_backlog(self, tool: str, watch: bool, interval: int, dry: bool) -> int:
        """Story after story, in the order the schedule names, read off the files every time (`RunBacklogUseCase`)."""
        if not self.gate_installed():
            err(f"factory: no gate at {self.gate_rel} — run 'factory.sh setup'")
            return 2
        slots = self.parallel_slots()
        if slots is None:
            return 2
        return self.cases.run_backlog(self, tool, slots, watch, interval, dry)

    def start_request_child(self, request: RequestFacts, tool: str) -> ChildProcess:
        """A request's process beside the stories of a parallel run, its lines named with the request's id."""
        print(f"══ request {request['id']}  ({request['kind']} {target_text(request)}, by {request.get('by', '?')})")
        flush()
        process = start_process(self.request_argv(request, tool), self.home, env=self.request_env(), stdout=PIPE,
                                stderr=STDOUT)

        stream = typing.cast(typing.IO[bytes], process.stdout)    # a pipe: Popen was given one
        return ChildProcess(process, pumped(stream, f"[request {request['id']}] ", sys.stdout))

    def start_child(self, story: str, tool: str, start: str) -> ChildProcess:
        """One story's run as a runner process of its own — the same worker on the claim, the run's pipeline hash —
        its lines named with the story's id."""
        options = self.options
        argv = [sys.executable, self.cli_path, "--run", "--child", "--story", story, "--from", start, "--tool", tool,
                "--builder", options.builder, "--verifier", options.verifier]
        argv += ["--max-stages", str(options.max_stages)] if options.max_stages else []
        argv += ["--story-budget", str(options.story_budget)] if options.story_budget else []
        env = child_environment({"FACTORY_RUNNER_WORKER": self.worker})
        flush()
        process = start_process(argv, stdout=PIPE, stderr=STDOUT, env=env)

        stream = typing.cast(typing.IO[bytes], process.stdout)    # a pipe: Popen was given one
        return ChildProcess(process, pumped(stream, f"[{story}] ", sys.stdout))


def pumped(stream: typing.IO[bytes], prefix: str, shown: typing.TextIO) -> threading.Thread:
    """A child's lines, each named with <prefix>, onto <shown> — the stream the runner's own lines go to when the child
    starts, held by the thread. Never `sys.stdout` as the thread finds it: the runner answers the cli's questions in its
    own process with `sys.stdout` redirected for the answer (WP-197), and a child's line written meanwhile would land in
    that answer instead of the log."""

    def pump() -> None:
        for line in iter(stream.readline, b""):
            shown.write(f"{prefix}{line.decode('utf-8', errors='replace').rstrip(chr(13) + chr(10))}\n")
            shown.flush()
    thread = threading.Thread(target=pump, daemon=True)
    thread.start()
    return thread


TOOL_SKILL_DIRS = tuple(tool.skills for tool in TOOLS)


class ChildProcess(Child):
    """A story's or a request's process beside a parallel run, its lines pumped to the runner's."""

    def __init__(self, process: "Process[bytes]", pump: threading.Thread) -> None:
        self.process = process
        self.pump = pump

    def ended(self) -> typing.Optional[int]:
        if self.process.poll() is None:
            return None
        self.pump.join()
        return self.process.returncode

