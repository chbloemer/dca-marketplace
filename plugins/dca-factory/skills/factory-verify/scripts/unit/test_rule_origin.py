"""Every told rule names its origin, and a told rule written against a judge's finding class names what holds the
class beside the sentence — a finding that repeats becomes a check or a lesson, never one more told sentence. A class
the judge confirms again after its told rule was first told is a rulebook problem: the sentence did not hold it."""

import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.workflow.rule_files import RuleFiles
from dca_factory.delivery.domain.model.jump import RuleId
from dca_factory.delivery.domain.model.stage import StageName
from dca_factory.delivery.domain.model.workflow_rule import RuleAnswers, RulePart, RuleText, WorkflowRule
from dca_factory.rulebook.domain.model.rule import (
    Enforcement, Judged, Moment, Outcome, OutcomeState, Part, Rule, RuleId as BookId, Source,
    Words)
from dca_factory.rulebook.domain.model.rulebook import ORIGIN, Rulebook


def told(rule_id="STAGE-PLAN-99", origin="1a2b3c4d", finding="", held_by="", since=""):
    return Rule(BookId(rule_id), Part.INSTRUCTION, (), (), Words("plan"), (), Words("a reason"),
                Words("Do it."), (), Source(f"workflow/rules/stage/{rule_id}.md"), origin=Words(origin),
                finding=Words(finding), held_by=Words(held_by), since=Moment(since))


GATE = Rule(BookId("GATE-SOMETHING"), Part.CHECK, (), (), Words("always"),
            (Outcome(OutcomeState.FAIL, Words("refused")),), Words("why"), Words(""), (Words("something"),),
            Source("workflow/rules/gate/GATE-SOMETHING.md"), bound=Source("code.py:1"), title=Words("Something holds"))


def problems(*rules):
    return [p.said.value for p in Rulebook(rules + (GATE,), (), ()).problems(())]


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
