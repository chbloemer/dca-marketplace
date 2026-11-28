"""Check a change outside a story: the profile's checks over one tree — a direct edit, a commit (the index, refused
where the working tree differs from it) and CI get one verdict."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ...domain.model.story_words import Count
from ...domain.model.suite_run import CommandKey
from ...domain.model.story_state import Detail
from ...domain.model.verdict import CheckName, FindingState
from ...domain.model import change
from ...domain.model.change import BACKLOG_ALONE, CHANGE_CHECKS, CheckKeys, NO_TEST
from ..shared.change_index import ChangeIndex
from ..shared.main_line_lock import MainLineLock
from ..shared.stage_runs import StageRuns
from .check_stage import Verdict
from .pipeline_rules import decides
from .process_checks import judge_suite, requirement_of


def names(text: typing.Any) -> typing.List[str]:
    """The keys a profile line or a flag names, comma- or space-separated."""
    return [part for part in str(text or "").replace(",", " ").split() if part]


@dataclasses.dataclass(frozen=True)
class CheckChangeCommand:
    """`staged`: the commit's index rather than the working tree; `only`: the checks a person named."""

    staged: bool
    only: typing.Optional[str]


class CheckChangeInputPort(UseCase[CheckChangeCommand, Verdict], typing.Protocol):
    """Check a change outside a story."""


class CheckChangeUseCase(CheckChangeInputPort):
    """The profile declares the commands; its `required:` line declares which of them must hold. Without that line
    the check reports what it ran and what it skipped, and fails only on a red command. A commit of the backlog alone
    runs what `checks.backlog` names and nothing more. A commit (`staged`) that passed waits a bounded time while
    another writer holds the main line — integrate between its merge and its landing — and is refused, naming the
    holder, when it still does: the main line has one writer."""

    def __init__(self, profile: typing.Mapping[str, typing.Any], index: ChangeIndex, runs: StageRuns,
                 main_line: MainLineLock) -> None:
        self._profile = profile
        self._index = index
        self._runs = runs
        self._main_line = main_line

    @decides(
        "GATE-POLICY",
        "GATE-SNAPSHOT",
        "GATE-SCOPE",
        "GATE-ONE-WRITER",
    )
    def execute(self, command: CheckChangeCommand) -> Verdict:
        result = self._checked(command)
        if command.staged and not result.failed:
            # last: the checks may take minutes, the lock is taken after them and held through the commit itself
            holder = self._main_line.hold_for_commit()
            if holder is not None:
                result.take((change.main_line_held(holder),))
        return result

    def _checked(self, command: CheckChangeCommand) -> Verdict:
        result, profile = Verdict(), self._profile
        required = set(names(profile.get("required")))
        result.take(CheckKeys(tuple(CommandKey(r) for r in sorted(required))).policy_findings())
        tree = None
        installs = self._index.pipeline_paths() if command.staged and not names(command.only) else None
        if installs:
            result.take((change.pipeline_alone(Count(len(installs))),))
            self._index.detach()
            return result
        paths = self._index.backlog_paths() if command.staged and not names(command.only) else None
        if command.staged:
            if paths and not names(profile.get("checks.backlog")):
                result.take((BACKLOG_ALONE,))
            else:
                index = self._index.snapshot()
                found = index.finding()
                result.take((found,))
                if found.state is not FindingState.PASS:
                    return result
                tree = index.tree.value
            self._index.detach()
        else:
            head = self._index.head()
            result.take((change.working_tree(Detail(head) if head is not None else None),))
        scope = names(command.only) or list(CHANGE_CHECKS)
        declared = self._runs.test_keys()
        test_keys = declared + sorted(r for r in required if (r == "e2eTest" or r.startswith("test."))
                                      and r not in declared)
        # A commit of the backlog alone — stories, decisions, findings, the pipeline's protocol — changes no code: it
        # runs what `checks.backlog` names (a project whose tests read the backlog names them), by each check's or
        # test command's own key, and nothing more. An explicit `--checks` scope is the person's and wins.
        test_scope = None
        if paths:
            named = names(profile.get("checks.backlog"))
            result.take(CheckKeys(tuple(CommandKey(n) for n in named)).backlog_findings(
                tuple(CommandKey(k) for k in test_keys), Count(len(paths))))
            test_scope = {n for n in named if n in test_keys}
            scope = [n for n in named if n in CHANGE_CHECKS and n != "test"] + (["test"] if test_scope else [])
        for check in CHANGE_CHECKS:
            if check == "test":
                self._tests(result, scope, test_keys, test_scope, required)
                continue
            requirement = requirement_of(required, (check,))
            if check not in scope:
                result.take((change.test_out_of_scope(CommandKey(check), requirement),))
                continue
            line = profile.get(check)
            if not line:
                result.take((change.missing(CheckName(check), CommandKey(check), requirement),))
                continue
            result.take((self._runs.command(line).verdict(CheckName(check), requirement),))
        if tree:
            after = self._index.tree()
            if after != tree:
                result.take((change.index_changed(Detail(tree), Detail(after)),))
        return result

    def _tests(self, result: Verdict, scope: typing.List[str], test_keys: typing.List[str],
               test_scope: typing.Optional[typing.Set[str]], required: typing.Set[str]) -> None:
        required_tests = [k for k in test_keys if k in required]
        if "test" not in scope:
            result.take((change.out_of_scope(CheckName("test"), tuple(CommandKey(k) for k in required_tests)),))
            return
        commands: typing.Dict[str, typing.List[str]] = {}
        for key in test_keys:
            if test_scope is not None and key not in test_scope:
                result.take((change.test_out_of_scope(CommandKey(key), requirement_of(required, (key,))),))
                continue
            if self._profile.get(key):
                commands.setdefault(self._profile[key], []).append(key)
            elif key in required:
                result.take((change.missing_test(CommandKey(key)),))
        if not commands and not required_tests:
            result.take((NO_TEST,))
        for line, keys in commands.items():
            judge_suite(result, self._runs.suite("/".join(keys), line, None, {}), requirement_of(required, keys))
