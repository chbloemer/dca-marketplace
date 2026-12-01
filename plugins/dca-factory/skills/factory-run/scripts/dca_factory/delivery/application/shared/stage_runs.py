"""What a gate runs in a project — the mapped tests, the suites and commands, a test's break on a scratch copy — and
what it keeps of the runs: the red ledger, the rules' proofs, a re-proved test."""

from __future__ import annotations

from ...domain.model.story_state import Judged

import typing

from ....building_blocks import OutputPort
from ...domain.model.suite_run import CommandRun, FormatFix, RedLedger, SuiteCommands, SuiteRun, TestRun
from ...domain.model.test_identity import ProofKind

Mapping = typing.Mapping[str, typing.Sequence[str]]
Located = typing.Mapping[str, str]
#: {scenario key: its title} — what a test that proves the scenario may be reported under
Titles = typing.Mapping[str, str]
#: {command: (key, code, output, ran)} of a command run whole
WholeRuns = typing.Dict[str, typing.Tuple[str, int, str, typing.Dict[typing.Tuple[str, str], str]]]
Rows = typing.List[typing.Tuple[str, typing.List[int], str]]


class StageRuns(OutputPort, typing.Protocol):
    """The runs of one project tree — the working tree, or a scratch copy (`on`)."""

    def on(self, cwd: str) -> StageRuns:
        """The same runs over another tree: a scratch copy."""
        ...

    def tests(self, mapping: Mapping, located: Located, whole_for: typing.Iterable[str], titles: Titles
              ) -> typing.Tuple[TestRun, WholeRuns]:
        """The mapped tests run, each identified in the run's reports by its name or its scenario's title."""
        ...

    def ledger(self, story: typing.Optional[str], red: bool, located: Located) -> RedLedger:
        ...

    def prove(self, story: typing.Optional[str], proofs: typing.Iterable[typing.Tuple[str, ProofKind]],
              located: Located) -> None:
        """The red ledger's one write: each test's proof, bound to its file as it is now, appended — an earlier proof
        is never taken back."""
        ...

    def locate(self, mapping: Mapping) -> typing.Dict[str, str]:
        ...

    def command(self, command: str) -> CommandRun:
        ...

    def format_fix(self, command: str) -> FormatFix:
        """The profile's formatter run over the tree, with the files it changed."""
        ...

    def suite(self, key: str, command: str, story: typing.Optional[str], mapping: Mapping,
              already: typing.Optional[typing.Tuple[int, str, typing.Dict[typing.Tuple[str, str], str]]] = None,
              reused: str = "") -> SuiteRun:
        """A test command run whole for the story (`story` None: for nobody's change) — or the run already made."""
        ...

    def suite_commands(self) -> SuiteCommands:
        ...

    def test_keys(self) -> typing.List[str]:
        """Every command key of the profile that runs tests, most specific first."""
        ...

    def patch(self, story: str, selector: str) -> typing.Optional[str]:
        """The break a test has, None where it has none."""
        ...

    def patch_place(self, story: str, selector: str) -> str:
        """Where a test's break belongs, as the gate names it."""
        ...

    def scratch(self) -> typing.ContextManager[typing.Tuple[str, str]]:
        """One scratch copy of the project for the breaks of a gate run: (copy, scratch folder)."""
        ...

    def apply(self, copy: str, scratch: str, patch: str, reverse: bool = False) -> typing.Tuple[int, str]:
        ...

    def stopped(self, copy: str) -> typing.Optional[int]:
        """The limit in seconds a run on the scratch copy <copy> ran past since the last ask, else None."""
        ...

    def invariant_rows(self, story: str) -> typing.Optional[Rows]:
        """The tests' `gate:invariants` table — None where it has none."""
        ...

    def rule_proofs(self, story: str, rows: typing.Sequence[typing.Tuple[str, typing.List[int], str, str]],
                    located: typing.Optional[Located] = None) -> None:
        """How each rule's test was shown to guard it, kept in the evidence and the journal — each with the version
        of its test file (`located`) the proof was taken against."""
        ...

    def rules_seen_red(self, story: str, located: Located) -> typing.FrozenSet[str]:
        """The rules' tests an earlier run of the story's test gate saw red, in the version of their file there now."""
        ...

    def answered_tests(self, story: str) -> typing.List[str]:
        """The answered decisions about tests."""
        ...

    def tidy_moves(self, story: str, located: Located) -> typing.List[str]:
        ...

    def red_tree(self, story: str) -> typing.Optional[str]:
        ...

    def red_tree_copy(self, tree: str) -> typing.ContextManager[str]:
        ...

    def reproved(self, story: str, selector: str) -> None:
        ...

    def characterization(self, story: str, by_selector: typing.Mapping[str, str]) -> typing.List[str]:
        """The tests the adoption wrote itself, named as the reports name them."""
        ...

    def judge_verdict(self, story: str) -> Judged:
        ...
