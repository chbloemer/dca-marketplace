"""A test command run whole for a story: the tests that are the story's own, and a red test outside them run again
alone, once."""

from __future__ import annotations

import glob
import os
import re
import time
import typing

from ..files.run_shots import collect_shots
from ....domain.model.shot import Instant, RunOrigin, taken_since
from ..files.hand_over_patterns import SELECTOR
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import journals_under, evidence_dir, evidence_rel, JOURNAL, runs_top
from ..files.journal_files import append_event, journal_path, read_events
from ....domain.model.story_words import Count, Selector
from ....domain.model.suite_run import CommandKey, CommandRun, Retried, SuiteCommands, SuiteRule, SuiteRun, SUITE_RULE_FORM
from ..files.rule_run_files import failing_rules
from ....domain.model.suite import FLAKY_LIMIT, SuiteJudged
from ....domain.model.story_state import Detail
from ..files.delivery_files import SKIP_DIRS, TEST_FILE
from ..files.design_files import locate_selector
from ..files.kept_files import TESTS_BASELINE
from .commands import recorded_run, tail, test_command_keys
from .....sharedkernel.adapter.outgoing.platform.paths import relative
from .....sharedkernel.adapter.outgoing.platform.processes import run
from .test_reports import failing_cases, fill, outcome_for, this_runs_reports
from ....domain.model.test_identity import ReportedCase, TestIdentity

Profile = typing.Mapping[str, typing.Any]
Ran = typing.Dict[typing.Tuple[str, str], str]



class SuiteOwner(typing.NamedTuple):
    """Whose change a whole suite run judges: the story's run folder, id and criterion-to-test table."""
    runs: str
    story_id: str
    mapping: typing.Mapping[str, typing.Sequence[str]]


def story_test_files(cwd: str, owner: SuiteOwner) -> typing.Optional[typing.List[str]]:
    """The test files the story wrote or changed — not in its baseline, or another blob than there — or None without a
    baseline: then which tests are the story's cannot be told, and none is run again."""
    path = os.path.join(evidence_dir(owner.runs, owner.story_id), TESTS_BASELINE)
    if not os.path.isfile(path):
        return None
    before: typing.Dict[str, str] = {}
    for line in read_text(path).splitlines():
        if "  " in line:
            blob, rel = line.split("  ", 1)
            before[rel] = blob
    files = test_files(cwd)
    if not files:
        return []
    try:
        completed = run(["git", "hash-object", "--stdin-paths"], cwd, input="\n".join(files) + "\n")
    except OSError:
        return None
    blobs = completed.out.split()
    if completed.code or len(blobs) != len(files):
        return None
    return [rel for rel, blob in zip(files, blobs) if before.get(rel) != blob]


def story_owns(cwd: str, owner: SuiteOwner, own_files: typing.Sequence[str], cls: str, method: str) -> bool:
    """Whether a reported test is the story's: named in its table, or a class of a test file it wrote or changed —
    by the file's name or by a declaration in it. When in doubt it is the story's: its red proof must stay exact."""
    case = ReportedCase(Detail(cls), Detail(method))
    if any(TestIdentity(Selector(selector), None).reported_as(case) is not None
           for selectors in (owner.mapping or {}).values() for selector in selectors):
        return True
    names = [n for n in re.split(r"[.$+/:]", cls) if n][-2:]
    for rel in own_files:
        stem = os.path.splitext(os.path.basename(rel))[0]
        if stem in names:
            return True
        text = read_text(os.path.join(cwd, rel)) if os.path.isfile(os.path.join(cwd, rel)) else ""
        if names and re.search(rf"\b{re.escape(names[-1])}\b", text):
            return True
    return False


def alone_invocation(cwd: str, profile: Profile, command: str, cls: str, method: str) -> typing.Optional[str]:
    """The profile's way to run one test of `command` — `<command> <filterFlag> "<filterFormat>"` — or None where the
    profile names none: then nothing is run again."""
    flag, fmt = profile.get("filterFlag", ""), profile.get("filterFormat", "")
    if not flag and not fmt:
        return None
    fmt = fmt or "{class}.{method}"
    test_path = None
    if "{file}" in fmt:
        located = locate_selector(cwd, f"{cls}#{method}") if SELECTOR.match(f"{cls}#{method}") else None
        if not located:
            return None
        test_path = relative(located, cwd)
    return f'{command} {flag} "{fill(fmt, cls, method, test_path)}"'.strip()


def test_files(cwd: str) -> typing.List[str]:
    found = []
    skipped = SKIP_DIRS | {runs_top()}
    for root, dirs, files in os.walk(cwd):
        dirs[:] = sorted(d for d in dirs if d not in skipped and not d.startswith("."))
        for name in sorted(files):
            if TEST_FILE.search(name):
                found.append(relative(os.path.join(root, name), cwd))
    return found


def retry_outside(cwd: str, profile: Profile, command: str, code: int, ran: Ran, owner: typing.Optional[SuiteOwner]
                  ) -> typing.Tuple[int, Ran, typing.List[Retried], typing.List[Retried]]:
    """(code, ran, flaky, still) after the red tests outside the story ran again, each alone and once (WP-113).

    Only when every red test is outside the story and the profile can select one: a red test of the story's own stands
    as it is. Green alone, the test is flaky and the run counts as green; red again, the run stays red."""
    if owner is None:
        return code, ran, [], []
    failed = sorted(key for key, outcome in ran.items() if outcome == "failed")
    if not failed:
        return code, ran, [], []
    own_files = story_test_files(cwd, owner) if len(failed) <= FLAKY_LIMIT.value else None
    # A story whose own tests cannot be told apart counts every red test as its own.
    own = len(failed) if own_files is None else \
        sum(1 for cls, method in failed if story_owns(cwd, owner, own_files, cls, method))
    if not SuiteJudged.retries(Count(len(failed)), Count(own)):
        return code, ran, [], []
    flaky: typing.List[typing.Tuple[str, str, str]] = []
    still: typing.List[typing.Tuple[str, str, str]] = []
    for cls, method in failed:
        alone = alone_invocation(cwd, profile, command, cls, method)
        if not alone:
            return code, ran, [], []
        _code, _output, ran_alone, _reused, _timed_out = recorded_run(alone, cwd, profile, with_reports=True)
        outcome, _how, _match = outcome_for(ran_alone, TestIdentity(Selector(f"{cls}#{method}"), None))
        (flaky if outcome == "passed" else still).append((cls, method, alone))
    if still:
        return code, ran, [], [Retried(Detail(f"{c}#{m}"), Detail(a)) for c, m, a in still]
    ran = dict(ran)
    for cls, method, _alone in flaky:
        ran[(cls, method)] = "passed"
    return 0, ran, [Retried(Detail(f"{c}#{m}"), Detail(a)) for c, m, a in flaky], []


#: A journal line per whole run of a test command at a story's gate: `suite <key> executed=<n>` — what makes a level
#: tested once the story is delivered.
SUITE_EVENT = "suite"


def level_untested(cwd: str, key: str) -> bool:
    """Whether the project is before its first test of the level `key`: no delivered story's journal shows a run of it
    that executed a test. A delivered story whose journal holds no suite run at all is from before these lines: then
    nothing can be told, and the level counts as tested — the gate stays as strict as it was."""
    delivered = 0
    for path in journals_under(os.path.join(cwd, evidence_rel())):
        events = read_events(path)
        if not any(e["kind"] == "event" and e["name"].startswith("StoryDelivered") for e in events):
            continue
        delivered += 1
        runs = [e for e in events if e["kind"] == SUITE_EVENT]
        if not runs:
            return False
        if any(e["name"] == key and (e["fields"].get("executed") or "0").isdigit()
               and int(e["fields"]["executed"]) > 0 for e in runs):
            return False
    return True


def suite_run(cwd: str, profile: Profile, key: str, command: str, owner: typing.Optional[SuiteOwner] = None,
              already: typing.Optional[typing.Tuple[int, str, Ran]] = None, reused: str = "") -> SuiteRun:
    """The test command run whole — or the run the mapped tests were read from (`already`) — with a red test outside
    the story run again alone, once."""
    started, origin = Instant(time.time()), RunOrigin.RAN
    if already is None:
        code, output, ran, reused, _timed_out = recorded_run(command, cwd, profile, with_reports=True)
    else:
        code, output, ran = already
        origin = RunOrigin.REUSED           # the run the mapped tests were read from, made before this step
    if owner and profile.get("screenshots"):
        # what the end-user tests took a picture of goes to the story's place, whatever the stack (WP-184)
        collect_shots(cwd, str(profile["screenshots"]), os.path.join(owner.runs, owner.story_id), key,
                      taken_since(started, origin))
    code, ran, flaky, still = retry_outside(cwd, profile, command, code, ran, owner)
    executed = sum(1 for outcome in ran.values() if outcome != "skipped")
    if owner:
        append_event(journal_path(owner.runs, owner.story_id), SUITE_EVENT, key, f"executed={executed}")
    return SuiteRun(Detail(key), CommandRun(Detail(command), Count(code), Detail(tail(output)), Detail(reused)),
                    Count(sum(1 for outcome in ran.values() if outcome != "skipped")),
                    Count(sum(1 for outcome in ran.values() if outcome == "failed")), tuple(flaky), tuple(still),
                    not executed and level_untested(cwd, key))


def command_run(cwd: str, command: str, profile: typing.Optional[Profile] = None) -> CommandRun:
    """A profile command run — or the runner's record of it on this tree. A red run names the suite rules of the
    failing cases in the test reports it wrote (a rule suite run as tests: `DCA-TAC-025` from a case `dca_tac_025`),
    or — where the run wrote a SARIF where `ruleRuns:` says — the rules of its `error` results; a command that writes
    neither names none."""
    started = time.time()
    with this_runs_reports(cwd, profile or {}) as written:
        code, output, _ran, reused, _timed_out = recorded_run(command, cwd)
        sarif = failing_rules(cwd, profile or {}, started) if code else None
        rules = (tuple(SuiteRule(r) for r in sarif if SUITE_RULE_FORM.fullmatch(r)) if sarif is not None
                 else SuiteRule.named_in(Detail(name) for name in failing_cases(written())) if code else ())
    return CommandRun(Detail(command), Count(code), Detail(tail(output)), Detail(reused), rules)


def suite_commands(profile: Profile) -> SuiteCommands:
    """The test commands the profile declares, beside the test keys its `required:` names, and the policy's keys."""
    required = {part for part in re.split(r"[\s,]+", str(profile.get("required") or "").strip()) if part}
    wanted = sorted(set(test_command_keys(profile)) | {r for r in required if r == "e2eTest" or r.startswith("test.")})
    return SuiteCommands(tuple((CommandKey(k), Detail(str(profile[k])) if profile.get(k) else None) for k in wanted),
                         frozenset(CommandKey(r) for r in required))
