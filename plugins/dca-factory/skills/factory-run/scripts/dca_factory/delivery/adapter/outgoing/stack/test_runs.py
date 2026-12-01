"""A story's mapped tests run as the profile declares them: one process per test command, each test identified in
that run's reports by its identity — and the red ledger the verdicts are held to."""

from __future__ import annotations

from ....domain.model.stage import Role
from ..pipeline.stage_rows import stage_of

import os
import typing

from ..files.hand_over_patterns import SELECTOR
from ..pipeline.stage_rows import stage_files
from ....domain.model.decision_record import RecordId
from ....domain.model.story_words import Count, Place, ScenarioKey, Selector
from ....domain.model.suite_run import CommandKey, RedLedger, RunEnd, RunState, TestOutcome, TestRun
from ....domain.model.story_state import Detail
from ..files.decision_record_files import reaching, story_records
from ..files.red_ledger_files import has_ledger, moved_tests, red_record, RED_LEDGER
from .commands import command_for, joined_filter, recorded_run, tail
from .test_reports import fill, outcome_for
from ....domain.model.test_identity import Match, ReportedCase, TestIdentity

Located = typing.Mapping[str, str]
#: {command: (key, code, output, ran)} of a command run whole
WholeRuns = typing.Dict[str, typing.Tuple[str, int, str, typing.Dict[typing.Tuple[str, str], str]]]


def run_tests(profile: typing.Mapping[str, typing.Any], cwd: str, mapping: typing.Mapping[str, typing.Sequence[str]],
              located: Located, whole_for: typing.Iterable[str] = (),
              titles: typing.Optional[typing.Mapping[str, str]] = None) -> typing.Tuple[TestRun, WholeRuns]:
    """Every mapped test run, in the order of the commands that cover them.

    One process per test command, not per selector: every selector a command covers goes into one invocation, and
    each test is identified in that run's reports by its identity — its qualified name and, for a scenario's test,
    the scenario's title from <titles> (`TestIdentity`) — and by nothing else; how the report named it travels with
    the outcome, for the title check. A command in `whole_for` (the policy's `required:` commands at the
    build and tidy gates) runs whole instead, and the run is returned, so the suite check reads it rather than running
    the same command again."""
    fallback = profile.get("e2eTest") or profile.get("test")
    flag = profile.get("filterFlag", "")
    fmt = profile.get("filterFormat", "{class}.{method}")
    whole = set(whole_for or ())
    whole_runs: WholeRuns = {}
    if not fallback:
        return TestRun(False, ()), whole_runs
    items: typing.List[typing.Union[TestOutcome, RunEnd]] = []

    def outcome(key: str, selector: str, test_path: typing.Optional[str], command_key: typing.Optional[str],
                state: RunState, how: str = "", invocation: str = "", alone: typing.Optional[str] = None,
                code: int = 0, output: str = "", cases: int = 0, timeout: bool = False,
                match: typing.Optional[Match] = None) -> TestOutcome:
        return TestOutcome(ScenarioKey(key), Selector(selector), Place(test_path) if test_path else None,
                           CommandKey(command_key) if command_key else None, state, Detail(how),
                           Detail(invocation), Detail(alone) if alone else None, Count(code), Detail(tail(output)),
                           Count(cases), timeout, match)

    # 1. Every selector resolves to the command that covers it — or to a configuration fail — before anything runs.
    #    Grouped by command, one process then carries every selector it covers.
    groups: typing.Dict[str, typing.List[typing.Tuple[str, str, TestIdentity, typing.Optional[str], str, str]]] = {}
    for key, selectors in sorted(mapping.items()):
        for selector in selectors:
            match = SELECTOR.match(selector)
            assert match is not None, selector
            cls, method = match.groups()
            test_path = located.get(selector)
            if "{file}" in fmt and not test_path:
                # The filter names the file, and no file was found for this selector — running the placeholder
                # literally would select nothing.
                items.append(outcome(key, selector, None, None, RunState.NO_FILE))
                continue
            pattern = fill(fmt, cls, method, test_path)
            command_key, command = command_for(profile, test_path) if test_path else (None, None)
            if not command and test_path:
                items.append(outcome(key, selector, test_path, None, RunState.UNCOVERED))
                continue
            if not command:
                command_key, command = "e2eTest" if profile.get("e2eTest") else "test", fallback
            title = (titles or {}).get(key)
            identity = TestIdentity(Selector(selector), Detail(title) if title else None)
            groups.setdefault(command, []).append((key, selector, identity, test_path, command_key or "", pattern))

    # 2. One process per command. Where the policy runs the command whole at this gate anyway, the whole run is the
    #    evidence for its selectors too; elsewhere every selector goes into one filtered run.
    for command, group in groups.items():
        command_key = group[0][4]
        patterns = list(dict.fromkeys(item[5] for item in group))
        runs_whole = command_key in whole
        invocation = command if runs_whole else f"{command} {joined_filter(profile, flag, patterns)}".strip()
        code, output, ran, reused, timed_out = recorded_run(invocation, cwd, profile, with_reports=True)
        if runs_whole:
            whole_runs[command] = (command_key, code, output, ran)
        shared = runs_whole or len(patterns) > 1
        for key, selector, identity, test_path, command_key, pattern in group:
            state, how, reported = outcome_for(ran, identity)
            item_output, alone, item_timeouts = output, None, timed_out
            if state is None and shared:
                # Not in the shared run's report. Before that fails the selector it runs alone, once: a runner that
                # honours one filter and drops the second, or a whole run that skipped a source set, must not fail a
                # test that a run of its own would show.
                alone_invocation = f'{command} {flag} "{pattern}"'.strip()
                _code_alone, item_output, ran_alone, reused, item_timeouts = recorded_run(
                    alone_invocation, cwd, profile, with_reports=True)
                state, how, reported = outcome_for(ran_alone, identity)
                if state is not None:
                    alone = alone_invocation
            if state is None:
                items.append(outcome(key, selector, test_path, command_key, RunState.NOT_REPORTED, how=how or "",
                                     invocation=invocation, output=item_output, cases=len(ran)))
                continue
            if state == "skipped":
                items.append(outcome(key, selector, test_path, command_key, RunState.SKIPPED, invocation=invocation,
                                     alone=alone, match=reported))
                continue
            # The report decides, not the exit code: a build can fail for reasons beside this test, and a runner can
            # exit 0 with a failure recorded. A timeout is the test's own failure in the report, never the run's words.
            passed = state == "passed"
            timeout = not passed and any(identity.reported_as(ReportedCase(Detail(c), Detail(n))) is not None
                                         for c, n in item_timeouts)
            items.append(outcome(key, selector, test_path, command_key,
                                 RunState.PASSED if passed else RunState.FAILED, how=f"report {how}{reused}",
                                 invocation=invocation, alone=alone, output=item_output, timeout=timeout,
                                 match=reported))
        items.append(RunEnd(Detail(invocation), shared, Count(len(group)),
                            Count(0 if runs_whole or reused else unnamed_cases(ran, group))))
    return TestRun(True, tuple(items)), whole_runs


def unnamed_cases(ran: typing.Mapping[typing.Tuple[str, str], str],
                  group: typing.Sequence[typing.Tuple[str, str, TestIdentity, typing.Optional[str], str, str]]) -> int:
    """The cases a filtered run's report shows executed that are none of the tests the selection named."""
    return sum(1 for (container, name), outcome in ran.items() if outcome != "skipped"
               and not any(item[2].reported_as(ReportedCase(Detail(container), Detail(name))) for item in group))


def red_ledger(cwd: str, runs: typing.Optional[str], story: typing.Optional[str], red: bool,
               located: Located) -> RedLedger:
    """The red ledger as the run's verdicts read it.

    An expectation that changes on a human's decision: the test was recorded red before the code existed, the
    decision changed what it expects, and the code now meets it. A story that runs again for a human's correction
    keeps the criteria it had already met: their tests were red once, for this very story. A story planned again
    keeps the criteria its earlier pass already built: their tests were seen red for this story, and a build made
    them green."""
    record = red_record(runs or "", story or "")
    changed_on: typing.List[str] = []
    if red:
        changed_on = reaching(story or "", stage_of(Role.TESTS), cwd=cwd) \
            + [r.id.value for r in story_records(story or "", cwd=cwd) if r.corrects()]
    built = bool(runs and story) and os.path.isfile(os.path.join(runs or "", story or "", stage_files()[stage_of(Role.BUILDS)]))
    moved = frozenset(Selector(selector) for selector in moved_tests(cwd, record, located))
    return RedLedger(has_ledger(runs or "", story or ""), Detail(RED_LEDGER), record.tests(),
                     tuple(RecordId(r) for r in changed_on), built, moved)
