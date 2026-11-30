"""The runs of the profile's test commands: what a check requires, each run and its tests, the red ledger."""

from __future__ import annotations

import enum
import re
import typing

from ....building_blocks import Value
from .decision_record import RecordId
from .story_state import Detail
from .story_words import Count, Place, ScenarioKey, Selector
from .verdict import CheckName, Finding, Findings, Said


#: The check over a suite's commands and runs.
SUITE = CheckName("suite")


class Requirement(enum.Enum):
    """How the project's policy ranks a check: no policy declared — every check decides —, required by it, or
    declared and not named in it — optional."""

    UNDECLARED = "undeclared"
    REQUIRED = "required"
    OPTIONAL = "optional"

    def red(self, check: CheckName, said: Said) -> Finding:
        """A red check fails the verdict — unless it is optional: the red run is reported, and it is not what the
        commit is judged by."""
        if self is Requirement.OPTIONAL:
            return check.note(Said(said.value + " — optional (not in `required:`), so it does not decide"))
        return check.fail(said)


class CommandKey(Value):
    """A profile key of a test command — `test`, `e2eTest`, `test.journey`."""

    value: str

    def missing(self, check: CheckName) -> Finding:
        """The check skipped: the profile names no command under this key."""
        return check.skip(Said(f"no `{self.value}:` command in the stack profile"))


class Expectation(enum.Enum):
    """What a gate expects of a story's mapped tests: red before the code exists, green after."""

    RED = "red"
    GREEN = "green"


class RunState(enum.Enum):
    """What one run said of a mapped test — or why no run could say anything."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    #: no report of the run shows it ran
    NOT_REPORTED = "not reported"
    #: the filter selects by file, and no file was located for the test
    NO_FILE = "no file"
    #: its file lies where no declared test command runs
    UNCOVERED = "uncovered"
    #: by exit code alone: the run answered like one of a test that cannot exist
    NOT_DISCRIMINATED = "not discriminated"


class Evidence(enum.Enum):
    """What a verdict rests on: the run's reports, or its exit code alone."""

    REPORT = "report"
    EXIT_CODE = "exit code"


class TestOutcome(Value):
    """One mapped test as its run left it: the command that ran it, the state, how the report showed it, the
    invocation (and, where it ran alone after a shared run missed it, that invocation), the exit code, the end of
    the output, how many cases the report held, and whether a red came from a timeout."""

    key: ScenarioKey
    selector: Selector
    place: typing.Optional[Place]
    command: typing.Optional[CommandKey]
    state: RunState
    evidence: Evidence
    how: Detail
    invocation: Detail
    alone: typing.Optional[Detail]
    code: Count
    output: Detail
    cases: Count
    _timed_out: bool

    @property
    def timed_out(self) -> bool:
        """Whether the test ran into a timeout."""
        return self._timed_out


#: Below this many cases nobody named, a filter that does not narrow costs too little to report.
UNNAMED_FLOOR = 10


class RunEnd(Value):
    """The end of one invocation's outcomes — shared where it carried several tests —, with how many tests its
    selection named and how many cases its report shows ran that the selection did not name (0 for a whole run)."""

    invocation: Detail
    _shared: bool
    selected: Count
    unnamed: Count

    @property
    def unnarrowed(self) -> bool:
        """Whether the selection did not narrow the command: far more cases ran than it named."""
        return self.unnamed.value > max(UNNAMED_FLOOR, 4 * self.selected.value)

    @property
    def shared(self) -> bool:
        """Whether the invocation carried several tests."""
        return self._shared


class TestRun(Value):
    """A gate's run of the mapped tests: whether the profile names a test command at all, and what each
    invocation said, in order."""

    _has_command: bool
    items: typing.Tuple[typing.Union[TestOutcome, RunEnd], ...]

    @property
    def has_command(self) -> bool:
        """Whether the profile names a test command."""
        return self._has_command


class RedLedger(Value):
    """The red ledger as a run reads it: whether there is one (and its name), the tests it names, the decisions and
    corrections that changed an expectation, whether an earlier pass's build met the tests, and the tests whose file
    changed since they were seen red."""

    _present: bool
    name: Detail
    was_red: typing.FrozenSet[Selector]
    changed_on: typing.Tuple[RecordId, ...]
    _built_before: bool
    moved: typing.FrozenSet[Selector]

    @property
    def present(self) -> bool:
        """Whether there is a red ledger."""
        return self._present

    @property
    def built_before(self) -> bool:
        """Whether an earlier pass's build met the tests."""
        return self._built_before


#: A rule of a DCA rule suite as a test case names it, in every stack: `dca_tac_025` (a Rust test), `DCA-ADV-001` (a
#: .NET case's argument, a Java or Python test's name) — case aside, `-` or `_` between the parts.
SUITE_RULE = re.compile(r"dca[-_]([a-z]+)[-_](\d{3})", re.IGNORECASE)
SUITE_RULE_FORM = re.compile(r"DCA-[A-Z]+-\d{3}")


class SuiteRule(Value):
    """A rule of a rule suite a failing test case names, in its one form — `DCA-TAC-025`."""

    value: str

    def __post_init__(self) -> None:
        if not SUITE_RULE_FORM.fullmatch(self.value):
            raise ValueError(f"{self.value!r} is no rule of a rule suite — DCA-<SET>-<nnn>")

    @staticmethod
    def named_in(cases: typing.Iterable[Detail]) -> typing.Tuple[SuiteRule, ...]:
        """The rules the failing cases name, each once, in the order they are named."""
        found = (SuiteRule(f"DCA-{m.group(1).upper()}-{m.group(2)}")
                 for case in cases for m in SUITE_RULE.finditer(case.value))
        return tuple(dict.fromkeys(found))


class FormatFix(Value):
    """The profile's `formatFix:` run by the factory over a stage's work before its gate judges it: the command, its
    exit code, the end of its output, and the files it changed — the factory's own change, journaled with the gate."""

    command: Detail
    code: Count
    output: Detail
    files: typing.Tuple[Place, ...] = ()

    def finding(self, check: CheckName) -> Finding:
        """A note — never a refusal: the format check (where the stage's gate runs it) decides what is left."""
        if self.code.value != 0:
            return check.note(Said(f"`{self.command.value}` exited {self.code.value} — the format check decides:\n"
                                   f"{self.output.value}"))
        touched = ", ".join(f.value for f in self.files)
        return check.note(Said(f"`{self.command.value}` ran before the checks"
                               + (f" and formatted {touched}" if touched else " and changed nothing")))


class CommandRun(Value):
    """One run of a profile command: the command, its exit code, the end of its output, where it came from when
    the gate did not start it, and the suite rules its failing test cases named in the reports it wrote."""

    command: Detail
    code: Count
    output: Detail
    reused: Detail
    rules: typing.Tuple[SuiteRule, ...] = ()

    def failed(self) -> Said:
        """A refusal's words: the command, the rules its failing cases named — in brackets, so the refusal counts by
        the rule that refused —, and the end of its output."""
        named = f" — rule(s) {' '.join(f'[{r.value}]' for r in self.rules)}" if self.rules else ""
        return Said(f"`{self.command.value}` failed{named}:\n{self.output.value}")

    def finding(self, check: CheckName) -> Finding:
        """A command the stage's gate looks up and runs: it passes or it fails."""
        if self.code.value == 0:
            return check.ok(Said(f"`{self.command.value}` succeeded{self.reused.value}"))
        return check.fail(self.failed())

    def verdict(self, check: CheckName, requirement: Requirement) -> Finding:
        """A command a change's checks run: green passes; red fails — unless the policy ranks it optional."""
        if self.code.value == 0:
            return check.ok(Said(f"`{self.command.value}` succeeded"))
        return requirement.red(check, self.failed())


class Retried(Value):
    """A red test outside the story, run again alone: the test and the invocation that ran it."""

    test: Detail
    alone: Detail


class SuiteRun(Value):
    """A test command run whole: its key, the run, how many cases ran and failed by its reports (after a retry of
    red tests outside the story), the ones green alone (flaky), the ones red again, and whether its exit code is
    the only evidence the profile allows."""

    key: Detail
    run: CommandRun
    executed: Count
    failed: Count
    flaky: typing.Tuple[Retried, ...]
    still: typing.Tuple[Retried, ...]
    _exit_code_only: bool
    #: no delivered story has run a test of this command yet: a project before its first test of the level
    _level_untested: bool = False

    @property
    def exit_code_only(self) -> bool:
        """Whether the exit code is the only evidence the profile allows."""
        return self._exit_code_only

    @property
    def level_untested(self) -> bool:
        """Whether no delivered story has run a test of this command yet — an empty level, not a broken one."""
        return self._level_untested


class SuiteCommands(Value):
    """The test commands the profile declares and the ones its policy requires: every key a run may need, with its
    command where the profile names one."""

    declared: typing.Tuple[typing.Tuple[CommandKey, typing.Optional[Detail]], ...]
    required: typing.FrozenSet[CommandKey]

    def required_findings(self) -> Findings:
        """The test commands the policy requires: a required key without its command fails — silently passed, the
        stage gate would certify a suite nobody can run."""
        if not self.required:
            return ()
        found = [SUITE.fail(Said(f"no `{key.value}:` command in the stack profile — and `{key.value}` is required"))
                 for key, command in self.declared if key in self.required and command is None]
        if not any(key in self.required for key, _command in self.declared):
            found.append(SUITE.skip(Said("`required:` names no declared test command")))
        return tuple(found)

    def task_findings(self) -> Findings:
        """A task proves itself on the existing suite: the profile has to declare a test command."""
        if any(command is not None for _key, command in self.declared):
            return ()
        return (SUITE.fail(Said("a task proves itself on the existing suite, and the stack profile declares no test "
                                "command — declare `test:` (and its siblings)")),)
