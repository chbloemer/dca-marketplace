"""The runner wired: the run of `factory.sh run`, of a request's own process and of a settled press — the main
checkout it stands in, the places its profile sets, the worker whose claim it runs under."""

from __future__ import annotations

from ..delivery.adapter.outgoing.process.outcomes import exit_of, maybe_exit_of

import argparse
import os
import typing

from ..delivery.application.requests.check_request import CheckRequestCommand
from ..delivery.application.requests.settle_request import SettleRequestCommand
from ..delivery.application.requests.work_request import RequestWorked
from ..delivery.application.shared.requests import KIND, RequestFacts
from ..delivery.adapter.incoming.runner.usage import book_request_usage
from ..delivery.adapter.outgoing.process.console_lines import ConsoleLines
from ..delivery.adapter.outgoing.files.request_files import stamp_utc
from ..delivery.application.backlog.run_backlog import RunBacklogCommand, RunBacklogUseCase
# the rules a refused gate routes by: the modules of checks register them, as in the gate's composition root
from ..delivery.application.delivery import pass_actions, process_checks, stage_checks  # noqa: F401
from ..delivery.application.delivery.integrate_story import IntegrateStoryCommand, IntegrateStoryUseCase
from ..delivery.application.delivery.resolve_conflicts import ResolveConflictsCommand, ResolveConflictsUseCase
from ..delivery.application.delivery.run_story import RunStoryCommand, RunStoryUseCase
from ..delivery.application.requests.request_queue import RequestQueue
from ..delivery.application.backlog.ask_reread import AskRereadCommand
from ..delivery.application.shared.reread_journal import RereadAsked
from ..delivery.domain.model.story_words import Detail
from ..delivery.application.requests.work_request import WorkRequestCommand, WorkRequestUseCase
from ..delivery.application.delivery.show_brief import ShowBriefQuery, ShowEveryStageUseCase, ShowProcessBriefUseCase
from ..delivery.domain.model.workflow_rule import ProcessName
from ..delivery.domain.model.stage import StageName, StageText, Window
from ..delivery.domain.model.story import StoryId
from ..delivery.domain.service.stage_brief import Brief
from ..delivery.adapter.outgoing.process.runner_ports import (
    RunnerBacklog, RunnerIntegration, RunnerRequestSkill, RunnerStages)
from ..delivery.adapter.outgoing.process.runner_process import Run
from ..delivery.adapter.outgoing.git.checkout import Checkouts
from ..sharedkernel.adapter.outgoing.profile.profile_files import (
    place,
    read_profile,
    resolve_profile,
    set_places,
)
from . import delivery, learning
from . import requests
from .workflow import load_workflow

# the stages and the rules, from their repositories — once per process, held against every binding
load_workflow()


class RunnerCases:
    """The use cases a step of a run starts, tied to the run's adapters here — the run calls them, never builds them
    (`RunCases`); the gate it calls in its process stands in the run's checkouts."""

    def __init__(self, checkouts: typing.Optional[Checkouts] = None) -> None:
        self._checkouts = checkouts if checkouts is not None else Checkouts()

    def run_story(self, run: Run, tool: str, story: str, start: typing.Optional[str], dry: bool, gate_first: bool,
                  shared: typing.FrozenSet[Window]) -> int:
        stages = RunnerStages(run, tool)          # the run's journal and its steps, one adapter
        return exit_of(RunStoryUseCase(stages, stages, ConsoleLines()).execute(
            RunStoryCommand(story, start, dry, gate_first, shared)))

    def integrate(self, run: Run, tool: str, story: str, dry: bool) -> typing.Optional[int]:
        return maybe_exit_of(self._integration(run, tool).execute(IntegrateStoryCommand(story, dry)))

    def resolve(self, run: Run, tool: str, story: str, out: str) -> typing.Optional[int]:
        return maybe_exit_of(ResolveConflictsUseCase(RunnerIntegration(run, tool), ConsoleLines()).execute(
            ResolveConflictsCommand(story, out)))

    def run_backlog(self, run: Run, tool: str, slots: int, watch: bool, interval: int, dry: bool) -> int:
        backlog = RunnerBacklog(run, tool)
        return RunBacklogUseCase(backlog, backlog, backlog, self.queue(run), ConsoleLines(),
                                 learning.propose_lessons(run.home), stamp_utc).execute(
            RunBacklogCommand(slots, watch, interval, dry, run.keep_going, run.stay, run.lane))

    def queue(self, run: Run) -> RequestQueue:
        return requests.request_queue(run.home, run.worker, run.profile)

    def ask_reread(self, run: Run, story: str, digest: str) -> RereadAsked:
        # in the main checkout (`Run.as_home`): its request queue, its story journals
        return requests.ask_reread(os.getcwd(), place("runs")).execute(AskRereadCommand(StoryId(story), Detail(digest)))

    def work_request(self, run: Run, request_id: str, tool: str) -> RequestWorked:
        return self._work_request(run).execute(WorkRequestCommand(request_id, tool, run.worker))

    def book_request_cost(self, run: Run, request_id: str, tool: str, measured: str) -> None:
        book_request_usage(delivery.book_request_cost(run.home, place("runs")), request_id, tool, measured)

    def brief(self, run: Run, story: str, stage: str) -> Brief:
        return delivery.show_brief(os.getcwd()).execute(ShowBriefQuery(StoryId(story), StageName(stage)))

    def every_stage(self, run: Run) -> StageText:
        return ShowEveryStageUseCase().execute()

    def told_to(self, run: Run, process: str) -> StageText:
        return ShowProcessBriefUseCase().execute(ProcessName(process))

    def cli_here(self, argv: typing.Sequence[str]) -> int:
        from . import cli
        return cli.main(list(argv))

    def gate_here(self, argv: typing.Sequence[str]) -> int:
        from ..delivery.adapter.outgoing.stack import commands
        from . import gate
        # what a gate's process starts without: the tools it found missing, the suite record of its last call
        commands.MISSING_TOOLS.clear()
        commands.SUITES_RECORD = None
        return gate.main(list(argv), self._checkouts)

    @staticmethod
    def _integration(run: Run, tool: str) -> IntegrateStoryUseCase:
        return IntegrateStoryUseCase(RunnerIntegration(run, tool), ConsoleLines())

    @staticmethod
    def _work_request(run: Run) -> WorkRequestUseCase:
        return requests.work_request(run.home, run.runs_rel, run.profile, run.locked,
                                     RunnerRequestSkill(run))


def placed(cwd: str) -> None:
    set_places(read_profile(resolve_profile(os.environ.get("FACTORY_PROFILE") or None, cwd)))


def wired_run(options: argparse.Namespace, home: str, worker: typing.Optional[str]) -> Run:
    """A run and its use cases over one set of checkouts — built here, once for the run, and dropped with it: the
    claim renewed before every stage, a window's observation and the gate the run calls in its process ask git where
    a checkout is once (WP-202)."""
    checkouts = Checkouts()
    return Run(options, home, place("runs"), worker=worker, cases=RunnerCases(checkouts), checkouts=checkouts)


def run_for(options: argparse.Namespace) -> Run:
    """The run in the checkout it is started in — or, as a story's child, under its parent's worker."""
    cwd = os.getcwd()
    home = os.environ.get("FACTORY_HOME") or os.path.realpath(cwd)
    placed(cwd)
    worker = os.environ.get("FACTORY_RUNNER_WORKER") if options.child else None
    return wired_run(options, home, worker)


def request_run_for(options: argparse.Namespace, worker: typing.Optional[str]) -> Run:
    """The run a request's own process works under: the runner's claim (`worker`), else one of its own."""
    cwd = os.getcwd()
    placed(cwd)
    return wired_run(options, os.path.realpath(cwd), worker)


def settle(cwd: str, kind_name: str, fields: typing.Mapping[str, str], words: str, by: str,
           options: argparse.Namespace) -> typing.Tuple[RequestFacts, typing.Optional[RequestWorked]]:
    """A press settled at once where the factory can: the request as it would be written, and what settling it said
    — None where a skill must work it. The settle and its commit hold the checkout's commit lock, as the factory's
    own requests do, whether a factory is up or not."""
    placed(cwd)
    checked = delivery.check_request(cwd).execute(CheckRequestCommand(kind_name, dict(fields), words,
                                                                      against_waiting=True))
    worker = os.environ.get("FACTORY_RUNNER_WORKER")
    run = wired_run(options, os.path.realpath(cwd), worker)
    request = run.press(kind_name, checked.fields, checked.words, by)
    return request, requests.settle_request(run.home, run.runs_rel, run.profile, run.locked).execute(
        SettleRequestCommand(request, KIND[kind_name]))
