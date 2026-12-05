"""What ran and what failed is read from the rule suites' SARIF where `ruleRuns:` finds it (WP-252): a rule's state,
the holders that run, the refused types the plan names, the rules a red run failed — and without a SARIF the
selection lines still decide."""

import json
import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.files import rule_run_files
from dca_factory.delivery.adapter.outgoing.files.holder_tables import HolderTable, suite_runs
from dca_factory.delivery.adapter.outgoing.files.plan_fact_files import rendered_facts

PROFILE = {"ruleRuns": "**/dca/rules.sarif", "architecture": "run the suite"}


def sarif(rules, results=()):
    descriptors = [{"id": rule_id, "properties": {"state": state}} for rule_id, state in rules]
    found = [{"ruleId": rule_id, "level": level} for rule_id, level in results]
    return {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "suite", "rules": descriptors}},
                                         "results": found}]}


class RuleRuns(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def write(self, log, folder="build"):
        path = os.path.join(self.root, folder, "dca", "rules.sarif")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as out:
            json.dump(log, out)
        return path

    def test_no_file_is_no_reading(self):
        self.assertIsNone(rule_run_files.rule_states(self.root, PROFILE))
        self.assertIsNone(rule_run_files.rule_states(self.root, {}))

    def test_a_rule_runs_only_where_every_file_lists_it_enabled(self):
        self.write(sarif([("DCA-TAC-001", "enabled"), ("DCA-TAC-002", "enabled")]), "a")
        self.write(sarif([("DCA-TAC-001", "disabled"), ("DCA-TAC-002", "enabled")]), "b")
        states = rule_run_files.rule_states(self.root, PROFILE)
        self.assertEqual({"DCA-TAC-001": "disabled", "DCA-TAC-002": "enabled"}, states)

    def test_a_file_that_is_no_sarif_is_no_reading(self):
        path = os.path.join(self.root, "build", "dca", "rules.sarif")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as out:
            out.write("not json")
        self.assertIsNone(rule_run_files.rule_states(self.root, PROFILE))

    def test_the_failing_rules_are_the_error_results_of_this_run(self):
        path = self.write(sarif([("DCA-TAC-001", "enabled")],
                                [("DCA-TAC-001", "error"), ("DCA-TAC-002", "warning"), ("DCA-TAC-001", "error")]))
        written = os.path.getmtime(path)
        self.assertEqual(("DCA-TAC-001",), rule_run_files.failing_rules(self.root, PROFILE, written))
        self.assertIsNone(rule_run_files.failing_rules(self.root, PROFILE, written + 60))   # an earlier run's file

    def test_a_holder_runs_where_the_run_lists_it_enabled_not_where_the_lines_say(self):
        self.write(sarif([("DCA-ADV-004", "enabled"), ("DCA-ADV-005", "experimental-off")]))
        table = HolderTable("architecture", [], {"DCA-ADV-004": ("advanced", "released"),
                                                 "DCA-ADV-005": ("advanced", "experimental")})
        runs = suite_runs(self.root, PROFILE, table)   # no ruleSets/rulesOff line: the selection would say none runs
        self.assertTrue(runs("DCA-ADV-004"))
        self.assertFalse(runs("DCA-ADV-005"))
        self.assertFalse(runs("DCA-ADV-006"))          # not in the table

    def test_without_a_run_the_selection_lines_decide(self):
        table = HolderTable("architecture", [], {"DCA-ADV-004": ("advanced", "released")})
        self.assertFalse(suite_runs(self.root, PROFILE, table)("DCA-ADV-004"))   # no selection line: cannot tell

    def test_a_refused_type_is_named_where_the_run_has_its_rule_enabled(self):
        self.write(sarif([("DCA-TAC-025", "enabled"), ("DCA-USE-022", "experimental-off")]))
        profile = dict(PROFILE, **{"refusedTypes.DCA-TAC-025": "experimental :: a bare value",
                                   "refusedTypes.DCA-USE-022": "experimental :: a bare result"})
        facts = rendered_facts(self.root, profile, "alpha")
        self.assertIn("refused by the rule suite: a bare value (DCA-TAC-025)", facts)
        self.assertFalse(any("DCA-USE-022" in fact for fact in facts))


if __name__ == "__main__":
    unittest.main()

