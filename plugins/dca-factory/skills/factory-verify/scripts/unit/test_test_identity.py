"""Test evidence is identified, never inferred (WP-243 #23): one identity per test — its qualified name and, for a
scenario's test, the scenario's title — matched against a structured report this run wrote, in whatever format, never
read from the test's source; the red ledger is append-only, keyed by (test identity, file digest), with one writer."""

import os
import shutil
import sys
import tempfile
import unittest

from support import SCRIPTS, write
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import architecture  # noqa: E402
from dca_factory.delivery.adapter.outgoing.files import red_ledger_files
from dca_factory.delivery.adapter.outgoing.stack import commands, test_reports
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Selector
from dca_factory.delivery.domain.model.test_identity import Match, ProofKind, TestIdentity

#: Gradle's JUnit XML: the display name in `name`, the method name nowhere.
GRADLE_JUNIT = ('<testsuite><testcase classname="com.example.WidgetTest" name="shows the widget to a visitor">'
                '<failure message="expected visible"/></testcase>'
                '<testcase classname="com.example.WidgetTest" name="hidesWidget()"/></testsuite>')
#: TRX: the result named by its display name, the method in the run's test definitions.
TRX = ('<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><TestDefinitions>'
       '<UnitTest name="shows the widget to a visitor" id="u1">'
       '<TestMethod className="Com.Example.WidgetTest" name="ShowsWidget"/></UnitTest></TestDefinitions>'
       '<Results><UnitTestResult testId="u1" testName="shows the widget to a visitor" outcome="Failed"/>'
       '</Results></TestRun>')
class Scratch(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def file(self, rel, text):
        return write(os.path.join(self.root, rel), text)


class OneIdentityAcrossReportFormats(Scratch):

    def identified(self, report, selector, title=None):
        identity = TestIdentity(Selector(selector), Detail(title) if title else None)
        return test_reports.outcome_for(test_reports.executed_tests([self.file(report[0], report[1])]), identity)

    def test_the_same_test_is_identified_in_junit_and_trx_by_the_report_and_the_story_alone(self):
        title = "shows the widget to a visitor"
        junit = self.identified(("TEST-widget.xml", GRADLE_JUNIT), "com.example.WidgetTest#showsWidget", title)
        trx = self.identified(("run.trx", TRX), "Com.Example.WidgetTest#ShowsWidget", title)
        self.assertEqual(junit, ("failed", f"by its scenario's title ({title!r})", Match.TITLE))
        self.assertEqual(trx, ("failed", "by name", Match.NAME))

    def test_a_display_name_that_is_no_scenario_title_is_not_guessed(self):
        found = self.identified(("TEST-widget.xml", GRADLE_JUNIT), "com.example.WidgetTest#showsWidget",
                                "the widget is visible")
        self.assertIsNone(found[0], "a display name is no evidence the gate may infer")
        self.assertIn("a report that carries the test's own name", found[1])

    def test_a_sibling_in_the_class_never_stands_in(self):
        ran = test_reports.executed_tests([self.file("TEST-widget.xml", GRADLE_JUNIT)])
        for selector in ("com.example.WidgetTest#somethingElse", "WidgetTest#somethingElse"):
            outcome, how, _match = test_reports.outcome_for(ran, TestIdentity(Selector(selector), None))
            self.assertIsNone(outcome)
            self.assertIn("case(s) for that class", how)

    def test_a_qualified_name_matches_at_part_boundaries_only(self):
        ran = test_reports.executed_tests([self.file("TEST-widget.xml", GRADLE_JUNIT)])
        self.assertEqual(test_reports.outcome_for(ran, TestIdentity(Selector("WidgetTest#hidesWidget"), None))[0],
                         "passed")
        self.assertIsNone(test_reports.outcome_for(ran, TestIdentity(Selector("dgetTest#hidesWidget"), None))[0])
        self.assertIsNone(test_reports.outcome_for(ran, TestIdentity(Selector("org.other.WidgetTest#hidesWidget"),
                                                                     None))[0])


class OnlyThisRunsReports(Scratch):

    def test_a_report_from_before_the_run_is_never_this_runs_and_is_put_back(self):
        stale = self.file("build/test-results/old/TEST-widget.xml", GRADLE_JUNIT)
        with test_reports.this_runs_reports(self.root, {}) as written:
            self.assertEqual(written(), [])
        self.assertTrue(os.path.isfile(stale), "the report there before the run is put back")

    def test_a_runner_that_writes_the_same_bytes_again_is_this_runs(self):
        self.file("build/test-results/run/TEST-widget.xml", GRADLE_JUNIT)
        with test_reports.this_runs_reports(self.root, {}) as written:
            self.file("build/test-results/run/TEST-widget.xml", GRADLE_JUNIT)
            self.assertEqual(len(written()), 1, "identified by construction, not by content or time")

    def test_no_time_digest_or_output_decides_which_report_is_this_runs(self):
        import inspect
        source = inspect.getsource(test_reports) + inspect.getsource(commands)
        for inference in ("getmtime", "clock_marker", "reports_from_this_run", "discriminates", "normalise(",
                          "testEvidence", "same_class", "display_name_of", "path_named"):
            self.assertNotIn(inference, source)


class TheLedgerNeverLosesAProof(Scratch):

    RUNS = ".dca-factory/runs"

    def runs(self):
        return os.path.join(self.root, self.RUNS)

    def ledger(self):
        with open(red_ledger_files.ledger_path(self.runs(), "S-1"), encoding="utf-8") as handle:
            return handle.read()

    def prove(self, *tests, kind=ProofKind.RED):
        located = {t: f"src/{t.split('#')[0]}.java" for t in tests}
        red_ledger_files.append_proofs(self.runs(), "S-1", red_ledger_files.proofs_of(
            self.root, [(t, kind) for t in tests], located))

    def test_a_later_run_that_proves_a_subset_takes_nothing_back(self):
        self.file("src/A.java", "class A { void a() {} }\n")
        self.file("src/B.java", "class B { void b() {} }\n")
        self.prove("A#a", "B#b")
        before = self.ledger()
        self.file("src/A.java", "class A { void a() { assert true; } }\n")       # strengthened
        self.prove("A#a", kind=ProofKind.BREAK)                                  # only A proved again
        after = self.ledger()
        self.assertTrue(after.startswith(before), "append-only: every earlier line stays as it was")
        record = red_ledger_files.red_record(self.runs(), "S-1")
        self.assertEqual({t.value for t in record.tests()}, {"A#a", "B#b"})
        self.assertEqual(len(record.versions(Selector("A#a"))), 2, "both versions of A stay proved")

    def test_a_test_put_back_to_a_proved_version_is_proved_again(self):
        self.file("src/A.java", "class A { void a() {} }\n")
        self.prove("A#a")
        self.file("src/A.java", "class A { void a() { weaker(); } }\n")
        located = {"A#a": "src/A.java"}
        record = red_ledger_files.red_record(self.runs(), "S-1")
        self.assertEqual(red_ledger_files.moved_tests(self.root, record, located), ["A#a"])
        self.file("src/A.java", "class A { void a() {} }\n")
        self.assertEqual(red_ledger_files.moved_tests(self.root, record, located), [])

    def test_the_same_proof_twice_is_one_line(self):
        self.file("src/A.java", "class A {}\n")
        self.prove("A#a")
        self.prove("A#a")
        self.assertEqual(len(red_ledger_files.red_record(self.runs(), "S-1").entries), 1)

    def test_an_older_ledger_reads_as_before(self):
        path = red_ledger_files.ledger_path(self.runs(), "S-1")
        write(path, "A#a\tabc\nB#b\n")
        record = red_ledger_files.red_record(self.runs(), "S-1")
        self.assertTrue(record.proves(Selector("A#a"), Detail("abc")))
        self.assertFalse(record.proves(Selector("A#a"), Detail("other")))
        self.assertTrue(record.proves(Selector("B#b"), Detail("anything")), "no digest: any version, as before")


class OneWriter(unittest.TestCase):

    def test_the_factory_names_the_ledger_in_its_one_writer_only(self):
        self.assertEqual([], architecture.writer_findings(os.path.join(SCRIPTS, "dca_factory")))

    def test_a_second_writer_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "delivery", "adapter", "outgoing", "files"))
            for rel, text in (("__init__.py", ""),
                              ("delivery/adapter/outgoing/files/red_ledger_files.py", 'RED_LEDGER = ".tests-red"\n'),
                              ("delivery/adapter/outgoing/files/other.py",
                               '"""Reads `.tests-red` — prose."""\nopen("x/.tests-red", "w").write("")\n')):
                write(os.path.join(root, rel), text)
            found = architecture.writer_findings(root)
        self.assertEqual(1, len(found), found)
        self.assertIn("other.py:2", found[0])


if __name__ == "__main__":
    unittest.main()
