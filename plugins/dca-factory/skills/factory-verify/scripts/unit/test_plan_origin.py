"""A plan keeps the rules it came about under: the contract a check of the plan's form holds it to (`PlanOrigin`)."""

import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.files.plan_stamp import plan_digest, plan_origin
from dca_factory.delivery.domain.model.plan_facts import PlanOrigin, PlanStamp, UNSTAMPED_PLAN_CONTRACT
from dca_factory.delivery.domain.model.profile_facts import ContractNumber


class HeldToTest(unittest.TestCase):

    def test_a_stamped_plan_is_held_to_its_contract_never_a_later_one(self):
        self.assertEqual(33, PlanOrigin(PlanStamp.STAMPED, ContractNumber(33)).held_to(ContractNumber(35)).value)

    def test_the_profile_still_caps_a_stamped_plan(self):
        self.assertEqual(27, PlanOrigin(PlanStamp.STAMPED, ContractNumber(35)).held_to(ContractNumber(27)).value)

    def test_a_plan_from_before_the_stamps_is_held_to_the_contract_before_the_plan_checks(self):
        self.assertEqual(UNSTAMPED_PLAN_CONTRACT.value,
                         PlanOrigin(PlanStamp.BEFORE_STAMPS).held_to(ContractNumber(35)).value)

    def test_a_new_plan_is_held_to_the_profile(self):
        self.assertEqual(35, PlanOrigin(PlanStamp.NEW).held_to(ContractNumber(35)).value)


class PlanOriginTest(unittest.TestCase):

    def origin(self, plan, journal):
        with tempfile.TemporaryDirectory() as root:
            runs = os.path.join(root, ".dca-factory", "runs")
            os.makedirs(os.path.join(runs, "S-1"))
            with open(os.path.join(runs, "S-1", "plan.md"), "w", encoding="utf-8") as handle:
                handle.write(plan)
            evidence = os.path.join(root, ".dca-factory", "evidence", "S-1")
            os.makedirs(evidence)
            with open(os.path.join(evidence, "journal.tsv"), "w", encoding="utf-8") as handle:
                handle.write(journal(plan_digest(runs, "S-1")))
            return plan_origin(runs, "S-1")

    # The invariant (WP-243 #33): the plan stays as the first passing gate of its plan pass that read it judged it —
    # whoever wrote it afterwards, in whatever order; only a new plan pass, opened by the gate before the plan stage,
    # makes a new plan.

    def test_the_first_gate_of_the_pass_that_read_the_plan_stamps_it_with_its_contract(self):
        found = self.origin("# Plan\n", lambda d: "t\tgate\tplan\texit=0\tbefore=1\tread=\tseq=1\n"
                            f"t\tgate\tplan\texit=0\tcontract=44\tread=plan.md@{d}\tseq=2\n")
        self.assertEqual((PlanStamp.STAMPED, 44), (found.stamp, found.contract.value))

    def test_a_refused_gate_stamps_nothing(self):
        found = self.origin("# Plan\n", lambda d: f"t\tgate\tplan\texit=1\tcontract=44\tread=plan.md@{d}\tseq=1\n")
        self.assertIs(PlanStamp.NEW, found.stamp)

    def test_without_a_plan_gate_of_its_own_the_first_later_gate_that_read_it_stamps_it(self):
        found = self.origin("# Plan\n", lambda d: "t\tgate\tplan\texit=0\tbefore=1\tread=\tseq=1\n"
                            f"t\tgate\ttest\texit=0\tcontract=44\tread=plan.md@{d},tests.md@abc\tseq=2\n")
        self.assertEqual((PlanStamp.STAMPED, 44), (found.stamp, found.contract.value))

    def test_a_plan_other_than_the_one_its_first_gate_read_is_changed_whoever_wrote_it(self):
        for later in ("", "t\tgate\tbuild\texit=0\tcontract=44\tread=plan.md@{d}\tseq=3\n",
                      "t\tgate\tplan\texit=0\tcontract=44\tread=plan.md@{d}\tseq=3\n"):
            found = self.origin("# Plan\n", lambda d, later=later: "t\tgate\tplan\texit=0\tbefore=1\tread=\tseq=1\n"
                                "t\tgate\tplan\texit=0\tcontract=44\tread=plan.md@0000000000000000\tseq=2\n"
                                + later.format(d=d))
            self.assertIs(PlanStamp.CHANGED, found.stamp, later)

    def test_a_new_plan_pass_lets_the_plan_stage_plan_again(self):
        stamped = "t\tgate\tplan\texit=0\tcontract=44\tread=plan.md@0000000000000000\tseq=1\n" \
                  "t\tgate\tplan\texit=0\tbefore=1\tread=\tseq=2\n"
        self.assertIs(PlanStamp.NEW, self.origin("# Plan\n", lambda d: stamped).stamp)
        found = self.origin("# Plan\n", lambda d: stamped + f"t\tgate\tplan\texit=0\tcontract=44\tread=plan.md@{d}\tseq=3\n")
        self.assertIs(PlanStamp.STAMPED, found.stamp)

    def test_older_journals_keep_their_stamps(self):
        found = self.origin("# Plan\n", lambda d: f"t\tgate\tplan\texit=0\tplan={d}\tcontract=34\tseq=1\n")
        self.assertEqual((PlanStamp.STAMPED, 34), (found.stamp, found.contract.value))
        found = self.origin("# Plan\n", lambda d: "t\tgate\tplan\texit=0\tby=runner\tseq=1\n")
        self.assertIs(PlanStamp.BEFORE_STAMPS, found.stamp)
        # an older gate before the plan stage read no plan: it opened a pass, so the stamp before it is the last pass's
        found = self.origin("# Plan\n", lambda d: "t\tgate\tplan\texit=0\tplan=000000000000\tcontract=38\tseq=1\n"
                            "t\tgate\tplan\texit=0\tby=runner\tseq=2\n")
        self.assertIs(PlanStamp.NEW, found.stamp)
        found = self.origin("# Plan\n", lambda d: "t\tgate\tplan\texit=0\tplan=000000000000\tcontract=38\tseq=1\n")
        self.assertIs(PlanStamp.CHANGED, found.stamp)


if __name__ == "__main__":
    unittest.main()
