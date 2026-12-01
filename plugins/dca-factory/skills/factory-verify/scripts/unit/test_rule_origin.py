"""Every told rule names its origin and what holds it beside the sentence — the gate checks or runner rules that refuse
a breach, a lesson, or why only the stage can do it —, so whether a sentence repeats a check is read, not judged by
eye. A told rule written against a judge's finding class names the check or lesson that holds the class — a finding
that repeats becomes a check or a lesson, never one more told sentence. A class the judge confirms again after its
told rule was first told is a rulebook problem: the sentence did not hold it."""

import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.workflow.rule_files import RuleFiles
from dca_factory.delivery.domain.model.jump import RuleId
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.domain.model.workflow_rule import RuleAnswers, RulePart, RuleText, WorkflowRule
from dca_factory.rulebook.domain.model.rule import (
    Enforcement, Judged, Moment, Outcome, OutcomeState, Part, Rule, RuleId as BookId, RuleState, Source,
    Words)
from dca_factory.rulebook.domain.model.rulebook import ORIGIN, Rulebook


def told(rule_id="STAGE-PLAN-99", origin="1a2b3c4d", finding="", held_by="none: only the stage sees it", since=""):
    return Rule(BookId(rule_id), Part.INSTRUCTION, (), (), Words("plan"), (), Words("a reason"),
                Words("Do it."), (), Source(f"workflow/rules/stage/{rule_id}.md"), origin=Words(origin),
                finding=Words(finding), held_by=Words(held_by), since=Moment(since))


GATE = Rule(BookId("GATE-SOMETHING"), Part.CHECK, (), (), Words("always"),
            (Outcome(OutcomeState.FAIL, Words("refused")),), Words("why"), Words(""), (Words("something"),),
            Source("workflow/rules/gate/GATE-SOMETHING.md"), bound=Source("code.py:1"), title=Words("Something holds"))
RUN = Rule(BookId("RUN-SOMETHING-1"), Part.DECISION, (), (), Words("always"),
           (Outcome(OutcomeState.FAIL, Words("stopped")),), Words("why"), Words(""), (),
           Source("workflow/rules/run/RUN-SOMETHING-1.md"), bound=Source("code.py:2"), title=Words("Something stops"))
RETIRED = Rule(BookId("GATE-GONE"), Part.CHECK, (), (), Words("always"), (), Words("why"), Words(""), (),
               Source("workflow/rules/gate/GATE-GONE.md"), state=RuleState.RETIRED, title=Words("Gone"))


def problems(*rules):
    return [p.said.value for p in Rulebook(rules + (GATE, RUN, RETIRED), (), ()).problems(())]


class OriginTest(unittest.TestCase):

    def test_every_told_rule_of_the_pipeline_names_an_origin_of_the_known_shape(self):
        rules = [r for r in RuleFiles().all() if r.part is RulePart.TOLD and r.retired is None]
        self.assertTrue(rules)
        self.assertEqual([r.id.value for r in rules if r.origin is None or not ORIGIN.match(r.origin.value)], [])

    def test_a_told_rule_without_origin_or_with_a_paraphrase_is_a_problem_unknown_is_information(self):
        self.assertTrue(any("names no `origin:`" in p for p in problems(told(origin=""))))
        self.assertTrue(any("names `origin: the judge kept finding it`" in p
                            for p in problems(told(origin="the judge kept finding it"))))
        for fine in ("1a2b3c4d", "WP-243", "unknown"):
            self.assertEqual(problems(told(origin=fine)), [], fine)
        book = Rulebook((told(origin="unknown"), told("STAGE-PLAN-98")), (), ())
        self.assertEqual([r.id.value for r in book.unoriginated()], ["STAGE-PLAN-99"])

    def test_an_origin_and_the_finding_it_answers_read_back_as_written(self):
        with tempfile.TemporaryDirectory() as folder:
            files = RuleFiles(folder)
            rule = WorkflowRule.restore(
                RuleId("STAGE-PLAN-99"), RulePart.TOLD, RuleText(""), RuleText("a reason"), stages=[StageName("plan")],
                told=RuleText("99. **Do it.**"), section=RuleText("Do"), origin=RuleText("WP-243"),
                answers=RuleAnswers(RuleText("test/checking"), RuleText("GATE-SOMETHING"), RuleText("2026-11-30")))
            saved = files.save(rule)
            self.assertEqual(saved.origin, RuleText("WP-243"))
            self.assertEqual(saved.answers, rule.answers)
            self.assertIn("\norigin: WP-243\n", open(os.path.join(folder, "stage", "STAGE-PLAN-99.md")).read())


class HeldByTest(unittest.TestCase):

    def test_every_told_rule_of_the_pipeline_names_what_holds_it(self):
        rules = [r for r in RuleFiles().all() if r.part is RulePart.TOLD and r.retired is None and r.disabled is None]
        self.assertEqual([r.id.value for r in rules if r.answers is None or not r.answers.held_by.value], [])

    def test_a_told_rule_without_held_by_is_a_problem(self):
        said = problems(told(held_by=""))
        self.assertTrue(any("names no `held_by:`" in p for p in said), said)

    def test_a_held_by_naming_a_rule_not_in_force_is_a_problem(self):
        for wrong in ("GATE-NOBODY", "GATE-SOMETHING, RUN-NOBODY-1", "GATE-GONE", "STAGE-PLAN-98", "somebody"):
            said = problems(told(held_by=wrong))
            self.assertTrue(any(f"says `held_by: {wrong}`" in p for p in said), (wrong, said))

    def test_none_says_why_and_a_lesson_names_its_finding_class(self):
        self.assertTrue(any("and not why" in p for p in problems(told(held_by="none:"))))
        self.assertTrue(any("names no `finding:`" in p for p in problems(told(held_by="lesson"))))

    def test_a_held_by_of_checks_and_runner_rules_in_force_a_lesson_or_a_reason_is_fine(self):
        for fine in ("GATE-SOMETHING", "GATE-SOMETHING, RUN-SOMETHING-1", "RUN-SOMETHING-1",
                     "none: only the stage sees what it reads"):
            self.assertEqual(problems(told(held_by=fine)), [], fine)
        self.assertEqual(problems(told(finding="test/checking", held_by="lesson", since="2026-11-30")), [])

    def test_held_by_reads_back_as_written_without_a_finding_class(self):
        with tempfile.TemporaryDirectory() as folder:
            files = RuleFiles(folder)
            rule = WorkflowRule.restore(
                RuleId("STAGE-PLAN-99"), RulePart.TOLD, RuleText(""), RuleText("a reason"), stages=[StageName("plan")],
                told=RuleText("99. **Do it.**"), origin=RuleText("WP-243"),
                answers=RuleAnswers(RuleText(""), RuleText("GATE-SOMETHING, RUN-SOMETHING-1"), RuleText("")))
            saved = files.save(rule)
            self.assertEqual(saved.answers, rule.answers)
            with open(os.path.join(folder, "stage", "STAGE-PLAN-99.md"), encoding="utf-8") as written:
                self.assertIn("\nheld_by: GATE-SOMETHING, RUN-SOMETHING-1\n", written.read())


class FindingClassTest(unittest.TestCase):

    def test_a_told_rule_against_a_finding_class_names_the_gate_check_or_lesson_that_holds_it(self):
        bare = problems(told(finding="test/checking", since="2026-11-30"))
        self.assertTrue(any("names no gate check or lesson" in p for p in bare), bare)
        self.assertTrue(any("names no gate check or lesson" in p
                            for p in problems(told(finding="test/checking", held_by="GATE-NOBODY", since="2026-11-30"))))
        self.assertTrue(any("since: YYYY-MM-DD" in p
                            for p in problems(told(finding="test/checking", held_by="lesson"))))
        self.assertEqual(problems(told(finding="test/checking", held_by="GATE-SOMETHING", since="2026-11-30")), [])
        self.assertEqual(problems(told(finding="test/checking", held_by="lesson", since="2026-11-30")), [])

    def test_a_class_the_judge_confirms_again_after_its_told_rule_was_first_told_is_a_problem(self):
        rule = told(finding="test/checking", held_by="lesson", since="2026-11-30")
        book = Rulebook((rule, GATE), (), ())
        before = Judged(Words("S-1"), Words("test/checking"), Moment("2026-11-29T10:00:00.000Z"))
        other = Judged(Words("S-2"), Words("code/naming"), Moment("2026-12-01T10:00:00.000Z"))
        again = Judged(Words("S-3"), Words("test/checking"), Moment("2026-11-30T08:00:00.000Z"))
        self.assertEqual(book.recurred((before, other)), ())
        said = [p.said.value for p in book.recurred((before, other, again))]
        self.assertEqual(len(said), 1)
        self.assertIn("S-3", said[0])
        self.assertNotIn("S-1", said[0])
        self.assertIn("make it a gate check", said[0])

    def test_the_enforcement_of_a_told_rule_is_instructed(self):
        self.assertIs(told().enforcement, Enforcement.INSTRUCTED)


if __name__ == "__main__":
    unittest.main()
