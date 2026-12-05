"""The report readers: which tests ran and how (JUnit XML, TRX), and what a stage cost (the tools' usage streams)."""

import json
import os
import tempfile
import unittest

from support import write
from dca_factory.delivery.application.status import texts
from dca_factory.delivery.adapter.outgoing.tools import streams
from dca_factory.delivery.adapter.outgoing.stack import test_reports
from dca_factory.delivery.adapter.outgoing.install import presets
from dca_factory.delivery.domain.model.story_state import Detail
from dca_factory.delivery.domain.model.story_words import Selector
from dca_factory.delivery.domain.model.test_identity import Match, TestIdentity


def identity(selector, title=None):
    return TestIdentity(Selector(selector), Detail(title) if title else None)

JUNIT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="com.example.WidgetTest" tests="5">
  <testcase classname="com.example.WidgetTest" name="showsIt" time="0.1"/>
  <testcase classname="com.example.WidgetTest" name="hidesIt"><failure message="no"/></testcase>
  <testcase classname="com.example.WidgetTest" name="breaks"><error message="boom"/></testcase>
  <testcase classname="com.example.WidgetTest" name="later"><skipped/></testcase>
  <testcase classname="com.example.WidgetTest" name="counts[1]"/>
  <testcase classname="com.example.WidgetTest" name="counts[2]"><failure/></testcase>
  <testcase classname="com.example.WidgetTest" name="counts(int)[3]"/>
  <testcase classname="com.example.WidgetTest" name="Widget is shown to a visitor"/>
</testsuite>
"""

TRX = """<?xml version="1.0" encoding="utf-8"?>
<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010">
  <Results>
    <UnitTestResult testName="Example.Widgets.WidgetTests.ShowsIt" outcome="Passed"/>
    <UnitTestResult testName="Example.Widgets.WidgetTests.HidesIt" outcome="Failed"/>
    <UnitTestResult testName="Example.Widgets.WidgetTests.Later" outcome="NotExecuted"/>
    <UnitTestResult testName="Example.Widgets.WidgetTests.Odd" outcome="Inconclusive"/>
  </Results>
</TestRun>
"""

#: Playwright's JUnit reporter: the spec file as the class, the title path as the name.
PLAYWRIGHT_JUNIT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites><testsuite name="widget.spec.ts">
  <testcase name="Widgets › shows the thing. Fast" classname="e2e/widget.spec.ts"/>
  <testcase name="Widgets › hides it" classname="e2e/widget.spec.ts"><failure/></testcase>
</testsuite></testsuites>
"""


#: cargo-nextest's JUnit: the crate and the test binary as the class, a test in a module named by its path.
NEXTEST_JUNIT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites name="nextest-run"><testsuite name="todo-bootstrap::http" tests="2">
  <testcase name="a_list_is_shown" classname="todo-bootstrap::http"/>
  <testcase name="a_blank_name_is_refused" classname="todo-bootstrap::http"><failure/></testcase>
</testsuite><testsuite name="todo-domain" tests="1">
  <testcase name="list::tests::refuses_a_second_title" classname="todo-domain"/>
</testsuite></testsuites>
"""


#: The shape the JUnit Platform writes (`junit-platform-reporting`, events 0.2.0), the host lines left out.
OPEN_TEST_REPORT = """<?xml version="1.0" ?>
<e:events xmlns="https://schemas.opentest4j.org/reporting/core/0.2.0" xmlns:e="https://schemas.opentest4j.org/reporting/events/0.2.0" xmlns:java="https://schemas.opentest4j.org/reporting/java/0.2.0" xmlns:junit="https://schemas.junit.org/open-test-reporting">
<e:started id="1" name="JUnit Jupiter" time="2026-12-05T15:51:53Z"><metadata><junit:uniqueId>[engine:junit-jupiter]</junit:uniqueId><junit:type>CONTAINER</junit:type></metadata></e:started>
<e:started id="2" name="ShopTest" parentId="1" time="2026-12-05T15:51:53Z"><metadata><junit:type>CONTAINER</junit:type></metadata><sources><java:classSource className="dev.example.ShopTest"/></sources></e:started>
<e:started id="3" name="Shows the price (with tax)" parentId="2" time="2026-12-05T15:51:53Z"><metadata><junit:type>TEST</junit:type></metadata><sources><java:methodSource className="dev.example.ShopTest" methodName="showsPrice" methodParameterTypes=""/></sources></e:started>
<e:finished id="3" time="2026-12-05T15:51:53Z"><result status="SUCCESSFUL"/></e:finished>
<e:started id="4" name="[1] 3" parentId="2" time="2026-12-05T15:51:53Z"><metadata><junit:type>TEST</junit:type></metadata><sources><java:methodSource className="dev.example.ShopTest" methodName="counts" methodParameterTypes="int"/></sources></e:started>
<e:finished id="4" time="2026-12-05T15:51:53Z"><result status="FAILED"><java:throwable type="org.opentest4j.AssertionFailedError">expected 3</java:throwable></result></e:finished>
<e:finished id="2" time="2026-12-05T15:51:53Z"><result status="SUCCESSFUL"/></e:finished>
</e:events>
"""


class Reports(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def file(self, name, text):
        return write(os.path.join(self.folder.name, name), text)


class ExecutedTests(Reports):

    def test_nextest_module_paths_identify_the_test_by_its_qualified_name(self):
        ran = test_reports.executed_tests([self.file("junit.xml", NEXTEST_JUNIT)])
        self.assertEqual(ran[("todo-bootstrap::http", "a_list_is_shown")], "passed")
        self.assertEqual(ran[("todo-bootstrap::http", "a_blank_name_is_refused")], "failed")
        self.assertEqual(ran[("todo-domain", "list::tests::refuses_a_second_title")], "passed")
        self.assertEqual(test_reports.outcome_for(ran, identity("http#a_list_is_shown")),
                         ("passed", "by name", Match.NAME))
        self.assertEqual(test_reports.outcome_for(ran, identity("list.tests#refuses_a_second_title")),
                         ("passed", "by name", Match.NAME))
        self.assertEqual(test_reports.outcome_for(ran, identity("list#refuses_a_second_title"))[0], None,
                         "a module the case sits beside is no part of its name")

    def test_junit_cases_read_as_passed_failed_and_skipped(self):
        ran = test_reports.executed_tests([self.file("TEST-widget.xml", JUNIT)])
        cls = "com.example.WidgetTest"
        self.assertEqual({m: ran[(cls, m)] for m in ("showsIt", "hidesIt", "breaks", "later")},
                         {"showsIt": "passed", "hidesIt": "failed", "breaks": "failed", "later": "skipped"})

    def test_the_cases_of_one_parametrised_test_merge_and_failed_wins(self):
        ran = test_reports.executed_tests([self.file("TEST-widget.xml", JUNIT)])
        self.assertEqual(ran[("com.example.WidgetTest", "counts")], "failed")
        self.assertNotIn(("com.example.WidgetTest", "counts[1]"), ran)

    def test_a_title_holding_a_bracket_is_the_whole_name_an_invocation_folds_into_its_method(self):
        xml = ('<testsuite><testcase classname="Shop" name="shows the price (with tax)"/>'
               '<testcase classname="Shop" name="lists [newest first]"/>'
               '<testcase classname="Shop" name="counts(int)"/><testcase classname="Shop" name="counts[2]"/></testsuite>')
        ran = test_reports.executed_tests([self.file("TEST-shop.xml", xml)])
        self.assertEqual({("Shop", "shows the price (with tax)"), ("Shop", "lists [newest first]"), ("Shop", "counts")},
                         set(ran))

    def test_open_test_reporting_names_a_test_by_its_method_and_its_display_name(self):
        ran = test_reports.executed_tests([self.file("open-test-report.xml", OPEN_TEST_REPORT)])
        self.assertEqual("passed", ran[("dev.example.ShopTest", "showsPrice")])
        self.assertEqual("passed", ran[("dev.example.ShopTest", "Shows the price (with tax)")])
        self.assertEqual("failed", ran[("dev.example.ShopTest", "counts")])
        self.assertNotIn(("dev.example.ShopTest", "ShopTest"), ran)          # a container is no test

    def test_setup_names_a_jvm_build_that_writes_no_test_events(self):
        self.file("build.gradle", "test { useJUnitPlatform() }")
        self.assertTrue(presets.lacks_open_test_reporting(self.folder.name, ["gradle"]))
        self.assertFalse(presets.lacks_open_test_reporting(self.folder.name, ["dotnet"]))
        self.file("build.gradle", 'test { systemProperty("junit.platform.reporting.open.xml.enabled", "true") }')
        self.assertFalse(presets.lacks_open_test_reporting(self.folder.name, ["gradle"]))

    def test_trx_names_split_into_class_and_method(self):
        ran = test_reports.executed_tests([self.file("run.trx", TRX)])
        self.assertEqual(ran, {("Example.Widgets.WidgetTests", "ShowsIt"): "passed",
                               ("Example.Widgets.WidgetTests", "HidesIt"): "failed",
                               ("Example.Widgets.WidgetTests", "Later"): "skipped",
                               ("Example.Widgets.WidgetTests", "Odd"): "failed"})

    def test_a_file_that_is_no_xml_report_is_skipped(self):
        broken = self.file("broken.xml", "<testsuite><testcase name='x'>")
        playwright_json = self.file("results.json", json.dumps({"suites": [{"specs": [{"title": "shows it"}]}]}))
        self.assertEqual(test_reports.executed_tests([broken, playwright_json, "/no/such/report.xml"]), {})

    def test_reported_names_keep_a_title_whole(self):
        names = test_reports.reported_names([self.file("playwright.xml", PLAYWRIGHT_JUNIT), self.file("run.trx", TRX)])
        self.assertEqual(names["Widgets › shows the thing. Fast"], "passed")
        self.assertEqual(names["Widgets › hides it"], "failed")
        self.assertEqual(names["Example.Widgets.WidgetTests.Odd"], "skipped")


class OutcomeFor(Reports):

    def ran(self):
        return test_reports.executed_tests([self.file("TEST-widget.xml", JUNIT)])

    def test_a_selector_is_found_by_its_method_name(self):
        self.assertEqual(test_reports.outcome_for(self.ran(), identity("com.example.WidgetTest#hidesIt")),
                         ("failed", "by name", Match.NAME))

    def test_a_display_name_is_found_as_the_scenarios_title(self):
        outcome, how, match = test_reports.outcome_for(self.ran(), identity("com.example.WidgetTest#showsWidget",
                                                                            "Widget is shown to a visitor"))
        self.assertEqual((outcome, match), ("passed", Match.TITLE))
        self.assertIn("by its scenario's title", how)

    def test_a_sibling_of_the_class_never_stands_in_for_the_test(self):
        outcome, how, match = test_reports.outcome_for(self.ran(), identity("com.example.WidgetTest#missing"))
        self.assertEqual((outcome, match), (None, None))
        self.assertIn("none is named 'missing'", how)

    def test_a_display_name_that_is_no_scenario_title_names_its_cause_and_the_runners_remedy(self):
        # the report carries a display name the gate cannot tie to the test: refused with why and what helps, never a
        # bare "not reported" — and never by reading the test's source
        _outcome, how, _match = test_reports.outcome_for(self.ran(), identity("com.example.WidgetTest#showsAWidget",
                                                                              "A widget appears"))
        self.assertIn("or by its scenario's title 'A widget appears'", how)
        self.assertIn("display name", how)
        self.assertIn("a report that carries the test's own name", how)

    def test_a_class_of_the_same_name_in_another_package_is_not_this_one(self):
        self.assertEqual(test_reports.outcome_for(self.ran(), identity("org.other.WidgetTest#showsIt")),
                         (None, "", None))


class Titled(unittest.TestCase):
    """Whether the report names a test by its scenario's title — read from how the report matched it, never from the
    test's source; one rule for every language."""

    def test_a_case_found_by_the_title_carries_it(self):
        self.assertTrue(identity("a.WidgetTest#appendsTask", "Eine neue Aufgabe erscheint").titled(Match.TITLE))

    def test_a_function_reported_by_its_name_carries_the_title_it_reads_as(self):
        self.assertTrue(identity("cli::version#shows_version_line", "Shows version line").titled(Match.NAME))
        self.assertTrue(identity("cli#shows_json_view", "Shows JSON view").titled(Match.NAME))
        self.assertFalse(identity("cli#prints_version", "Shows version line").titled(Match.NAME))
        self.assertFalse(identity("a.WidgetTest#showsVersion", "Shows version line").titled(Match.NAME))

    def test_no_title_is_carried_by_a_test_without_one(self):
        self.assertFalse(identity("cli#shows_version_line").titled(Match.NAME))

    def test_no_title_is_read_from_a_test_source(self):
        import inspect
        from dca_factory.delivery.adapter.outgoing.files import test_files
        from dca_factory.delivery.adapter.outgoing.stack import test_runs
        for gone in ("read_title", "title_extractor", "carries_title"):
            self.assertFalse(hasattr(test_files, gone), gone)
        self.assertNotIn("title.", inspect.getsource(test_runs))


class Usage(Reports):

    RESULT = {"type": "result", "result": "done", "total_cost_usd": 0.12345,
              "modelUsage": {"claude-a": {"inputTokens": 10, "cacheReadInputTokens": 100,
                                          "cacheCreationInputTokens": 20, "outputTokens": 5},
                             "claude-b": {"inputTokens": 1, "outputTokens": 2}}}

    def test_a_claude_result_sums_its_models(self):
        usage, text = streams.parse_usage("claude-json", self.file("out.json", json.dumps(self.RESULT)))
        self.assertEqual(usage, {"model": "claude-a,claude-b", "input": 11, "cache_read": 100, "cache_write": 20,
                                 "output": 7, "cost": "0.1235"})
        self.assertEqual(text, "done")

    def test_a_claude_stream_is_read_from_its_result_event(self):
        stream = "\n".join(json.dumps(e) for e in (
            {"type": "system"}, {"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}},
            self.RESULT))
        usage, text = streams.parse_usage("claude-json", self.file("out.jsonl", stream))
        self.assertEqual((usage["input"], text), (11, "done"))

    def test_a_stream_cut_off_before_its_result_has_no_usage_and_its_last_answer(self):
        stream = "\n".join(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}})
                           for t in ("first", "last"))
        self.assertEqual(streams.parse_usage("claude-json", self.file("out.jsonl", stream)), (None, "last"))
        self.assertEqual(streams.parse_usage("claude-json", self.file("raw.txt", "command not found")),
                         (None, "command not found"))

    def test_codex_counts_the_cached_part_of_its_input_apart(self):
        stream = "\n".join(json.dumps(e) for e in (
            {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 7}},
            {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 3}},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "done"}}))
        self.assertEqual(streams.parse_usage("codex-jsonl", self.file("codex.jsonl", stream)),
                         ({"input": 50, "cache_read": 60, "cache_write": 0, "output": 10}, "done"))

    def test_opencode_sums_its_steps_and_a_zero_cost_is_no_price(self):
        step = {"type": "step_finish", "part": {"tokens": {"input": 5, "output": 2, "reasoning": 1,
                                                           "cache": {"read": 3, "write": 4}}, "cost": 0}}
        stream = "\n".join(json.dumps(e) for e in (
            {"type": "text", "part": {"text": "do"}}, step, {"type": "text", "part": {"text": "ne"}}, step))
        self.assertEqual(streams.parse_usage("opencode-json", self.file("oc.jsonl", stream)),
                         ({"input": 10, "cache_read": 6, "cache_write": 8, "output": 6}, "done"))

    def test_an_unknown_format_reports_nothing(self):
        self.assertEqual(streams.parse_usage("other", self.file("x.txt", "raw")), (None, "raw"))
        self.assertEqual(streams.parse_usage("claude-json", "/no/such/file"), (None, ""))

    def test_a_time_without_a_zone_is_utc(self):
        self.assertEqual(texts.parse_time("2026-10-10T10:00:00Z"), texts.parse_time("2026-10-10T10:00:00"))
        self.assertIsNone(texts.parse_time("yesterday"))
        self.assertIsNone(texts.parse_time(""))


def answer(message_id, at, usage, skill=None, text=""):
    content = [{"type": "text", "text": text}] if text else []
    if skill:
        content.append({"type": "tool_use", "name": "Skill", "input": {"skill": skill}})
    return {"type": "assistant", "timestamp": at, "message": {"id": message_id, "content": content, "usage": usage}}


class StreamParts(Reports):

    def stream(self, *events):
        return self.file("builder.jsonl", "\n".join(json.dumps(e) for e in events) + "\n")

    def test_a_shared_window_splits_into_the_stages_it_loaded(self):
        path = self.stream(
            answer("m1", "2026-10-10T10:00:00Z", {"input_tokens": 10, "output_tokens": 1}, skill="dca-factory:stage-plan"),
            answer("m1", "2026-10-10T10:00:01Z", {"input_tokens": 10, "cache_read_input_tokens": 50, "output_tokens": 1},
                   text="aaaa"),
            answer("m2", "2026-10-10T10:01:00Z", {"input_tokens": 20, "output_tokens": 1}, skill="stage-test"),
            answer("m3", "2026-10-10T10:02:00Z", {"input_tokens": 5, "cache_creation_input_tokens": 8,
                                                  "cache_creation": {"ephemeral_1h_input_tokens": 8}}, text="bbbb"),
            {"type": "result", "total_cost_usd": 1.5, "modelUsage": {"m": {"outputTokens": 100}}})
        parts, cost = streams.stream_parts(path)
        self.assertEqual(cost, 1.5)
        self.assertEqual([p["stage"] for p in parts], ["plan", "test"])
        plan, test = parts
        self.assertEqual((plan["input"], plan["cache_read"], test["input"], test["cache_write"]), (10, 50, 25, 8))
        self.assertEqual(plan["end"], test["start"])
        self.assertEqual(plan["output"] + test["output"], 100)

    def test_a_stage_whose_skill_file_is_read_begins_as_well(self):
        call = lambda name, given: {"type": "assistant", "timestamp": "2026-10-10T10:00:00Z", "message": {
            "id": name, "content": [{"type": "tool_use", "name": name, "input": given}], "usage": {"input_tokens": 1}}}
        path = self.stream(call("Bash", {"command": "cat .claude/skills/stage-plan/SKILL.md; python3 x.py"}),
                           call("Read", {"file_path": "/p/.claude/skills/stage-test/SKILL.md"}),
                           call("Read", {"file_path": "/p/.claude/skills/stage-test/reference/more.md"}),
                           call("Bash", {"command": "grep stage-build src/"}))
        self.assertEqual([p["stage"] for p in streams.stream_parts(path)[0]], ["plan", "test"])

    def test_a_stream_that_loads_no_stage_has_no_parts(self):
        path = self.stream(answer("m1", "2026-10-10T10:00:00Z", {"input_tokens": 1}, text="hi"),
                           {"type": "result", "total_cost_usd": 0.5})
        self.assertEqual(streams.stream_parts(path), ([], 0.5))

    def test_a_stream_that_is_gone_has_no_parts(self):
        self.assertEqual(streams.stream_parts("/no/such/stream"), ([], None))


if __name__ == "__main__":
    unittest.main()
