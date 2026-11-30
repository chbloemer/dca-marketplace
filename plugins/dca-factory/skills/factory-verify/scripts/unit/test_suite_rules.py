"""A refused `architecture` names the rules of the failing cases in the test reports its run wrote — one pattern for
every stack, `dca[-_][a-z]+[-_]\\d{3}` read as `DCA-XXX-NNN` — and the journal line counts the refusal by them; a
refused `lint` names its command and nothing a linter calls a rule."""

import os
import shutil
import sys
import tempfile
import types
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.files.gate_journal import gate_fields
from dca_factory.delivery.adapter.outgoing.stack.suite_runs import command_run
from dca_factory.delivery.adapter.outgoing.stack.test_reports import failing_cases
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Count
from dca_factory.delivery.domain.model.suite_run import CommandRun, SuiteRule
from dca_factory.delivery.domain.model.verdict import CheckName

NEXTEST = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites name="ci" tests="3" failures="1">
  <testsuite name="shop-architecture" tests="3" failures="1">
    <testcase name="dca_tac_025" classname="shop-architecture::architecture"><failure message="a bare str"/></testcase>
    <testcase name="dca_cyc_001" classname="shop-architecture::architecture"/>
    <testcase name="dca_use_021" classname="shop-architecture::architecture"><error message="state"/></testcase>
  </testsuite>
</testsuites>
"""

TRX = """<?xml version="1.0" encoding="utf-8"?>
<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010">
  <Results>
    <UnitTestResult testName="DcaShop.ArchitectureTests.ArchitectureRulesTest.DcaRule(qualifiedRuleId: &quot;advanced / DCA-ADV-001&quot;)" outcome="Failed" />
    <UnitTestResult testName="DcaShop.ArchitectureTests.ArchitectureRulesTest.DcaRule(qualifiedRuleId: &quot;tactical / DCA-TAC-003&quot;)" outcome="Passed" />
  </Results>
</TestRun>
"""


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def verdict(entries):
    """A gate's verdict holding <entries> as its checks reported them."""
    from dca_factory.delivery.application.delivery.check_stage import Verdict
    found = Verdict()
    found.entries.extend(entries)
    return found


class SuiteRuleTest(unittest.TestCase):

    def test_one_pattern_reads_every_stack_s_form(self):
        cases = (Detail("shop-architecture::architecture dca_tac_025"),
                 Detail('DcaShop.ArchitectureTests.ArchitectureRulesTest.DcaRule(qualifiedRuleId: "advanced / DCA-ADV-001")'),
                 Detail("com.example.ArchitectureTest DCA-CYC-001 holds"), Detail("tests.test_rules test_dca_hex_010"),
                 Detail("again dca_tac_025"), Detail("dca_tac_25 is no rule"))
        self.assertEqual(("DCA-TAC-025", "DCA-ADV-001", "DCA-CYC-001", "DCA-HEX-010"),
                         tuple(r.value for r in SuiteRule.named_in(cases)))

    def test_the_failing_cases_of_a_junit_and_a_trx_report(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        names = failing_cases([write(root, "junit.xml", NEXTEST), write(root, "r.trx", TRX)])
        self.assertEqual(3, len(names))
        self.assertEqual(("DCA-TAC-025", "DCA-USE-021", "DCA-ADV-001"),
                         tuple(r.value for r in SuiteRule.named_in(Detail(n) for n in names)))

    def test_a_refusal_names_its_rules_in_brackets_and_the_journal_counts_by_them(self):
        run = CommandRun(Detail("cargo nextest run"), Count(1), Detail("error: 2 tests failed"), Detail(""),
                         (SuiteRule("DCA-TAC-025"), SuiteRule("DCA-ADV-001")))
        finding = run.finding(CheckName("architecture"))
        self.assertIn("[DCA-TAC-025] [DCA-ADV-001]", run.failed().value)
        self.assertEqual(("fail", "architecture"), (finding.state.value, finding.check.value))
        result = verdict([("fail", "architecture", run.failed().value)])
        fields = gate_fields(result, types.SimpleNamespace(record_suites=False), 1)
        self.assertIn("rules=architecture/DCA-TAC-025,architecture/DCA-ADV-001", fields)

    def test_a_run_whose_reports_name_no_rule_says_what_it_said_before(self):
        run = CommandRun(Detail("cargo clippy"), Count(1), Detail("warning: too_many_lines"), Detail(""))
        self.assertEqual("`cargo clippy` failed:\nwarning: too_many_lines", run.failed().value)

    def test_the_command_run_reads_the_reports_its_own_run_wrote(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        write(root, "target/nextest/ci/junit.xml", NEXTEST.replace("dca_tac_025", "dca_old_999"))   # an older run's
        script = write(root, "arch.py", "import sys\n"
                                        "open('target/nextest/ci/junit.xml', 'w').write(open('report.xml').read())\n"
                                        "sys.exit(1)\n")
        write(root, "report.xml", NEXTEST)
        profile = {"testReport": "target/nextest/ci/junit.xml"}
        run = command_run(root, f'"{sys.executable}" "{script}"', profile)
        self.assertEqual(1, run.code.value)
        self.assertEqual(("DCA-TAC-025", "DCA-USE-021"), tuple(r.value for r in run.rules))
        green = command_run(root, f'"{sys.executable}" -c "pass"', profile)
        self.assertEqual((), green.rules)


if __name__ == "__main__":
    unittest.main()
