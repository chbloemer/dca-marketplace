"""The test gate's red record keeps every earlier proof (WP-243 #23): the gate appends what this run proved — a test
red now, a break that bit — and a test this run could not judge, or did not see red again, keeps its entry; the
record has no write that takes one back."""

import unittest

from dca_factory.delivery.application.delivery.check_stage import Verdict
from dca_factory.delivery.application.delivery.process_checks import test_state
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Count, Place, ScenarioKey, Selector
from dca_factory.delivery.domain.model.suite_run import CommandKey, RedLedger, RunEnd, RunState, TestOutcome, TestRun
from dca_factory.delivery.domain.model.test_identity import ProofKind

UNIT, BROWSER = "a.WidgetTest#counts", "a.WidgetBrowserTest#shows"


def outcome(selector, state):
    return TestOutcome(ScenarioKey("k"), Selector(selector), Place("src/" + selector.split("#")[0] + ".java"),
                       CommandKey("test"), state, Detail(""), Detail("run"), None, Count(1),
                       Detail(""), Count(0), False)


class Runs:
    """The stage's runs: one test run with the outcomes given, the red record before it, and what was proved."""

    def __init__(self, states, earlier):
        self.states, self.earlier, self.proved = states, earlier, None

    def tests(self, mapping, located, whole_for, titles):
        items = tuple(outcome(s, state) for s, state in self.states.items()) + (RunEnd(Detail("run"), True, Count(len(self.states)), Count(0)),)
        return TestRun(True, items), {}

    def ledger(self, story, red, located):
        return RedLedger(True, Detail(".tests-red"), frozenset(Selector(s) for s in self.earlier), (), True,
                         frozenset())

    def prove(self, story, proofs, located):
        self.proved = dict(proofs)


class RedLedgerKept(unittest.TestCase):

    def run_red(self, states, earlier):
        runs = Runs(states, earlier)
        test_state(Verdict(), runs, {"test": "x"}, {"k": list(states)}, "red", {s: "f" for s in states}, "S-1")
        return runs.proved

    def test_only_what_this_run_proved_is_appended(self):
        self.assertEqual(self.run_red({UNIT: RunState.FAILED, BROWSER: RunState.NOT_REPORTED},
                                      {UNIT: "u1", BROWSER: "b1"}), {UNIT: ProofKind.RED})

    def test_a_skipped_test_appends_nothing_and_takes_nothing_back(self):
        self.assertEqual(self.run_red({BROWSER: RunState.SKIPPED}, {BROWSER: "b1"}), {})

    def test_a_test_never_seen_red_gains_no_entry_by_not_running(self):
        self.assertEqual(self.run_red({UNIT: RunState.FAILED, BROWSER: RunState.NOT_REPORTED}, {}),
                         {UNIT: ProofKind.RED})

    def test_a_test_that_ran_red_is_recorded_anew(self):
        self.assertEqual(self.run_red({BROWSER: RunState.FAILED}, {BROWSER: "b1"}), {BROWSER: ProofKind.RED})

    def test_the_port_has_no_write_that_takes_a_proof_back(self):
        from dca_factory.delivery.application.shared.stage_runs import StageRuns
        self.assertFalse(any(name in dir(StageRuns) for name in ("write_ledger", "digests")))


if __name__ == "__main__":
    unittest.main()
