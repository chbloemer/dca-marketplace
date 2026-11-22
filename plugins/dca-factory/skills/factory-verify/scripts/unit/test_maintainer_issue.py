"""What goes up to the maintainers names none of the project (WP-185, point 4): only the pipeline's own words."""

import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.learning.domain.model.lesson import LessonKind, LessonPlace, SignalKey
from dca_factory.learning.domain.model.maintainer_issue import IssueTarget, MaintainerIssue
from dca_factory.learning.domain.model.words import Count, Detail


def issue(kind, key, place=LessonPlace.FACTORY):
    return MaintainerIssue(IssueTarget(place), kind, SignalKey(key), Count(4), Detail("dca-factory 9.9.9, contract 99"))


class MaintainerIssueTest(unittest.TestCase):

    def test_a_question_says_its_tag_and_never_its_context(self):
        text = issue(LessonKind.QUESTION, "lending/test-level").text().value
        self.assertIn("question tag: `test-level`", text)
        self.assertNotIn("lending", text)
        self.assertIn("target: factory", text)
        self.assertIn("stories: 4", text)

    def test_a_finding_names_a_rule_of_the_method_but_neither_a_project_rule_nor_a_project_perspective(self):
        method = issue(LessonKind.FINDING, "hexagonal/dca-hex-014", LessonPlace.RULE_LIBRARY).text().value
        self.assertIn("rule: `DCA-HEX-014`", method)
        own = issue(LessonKind.FINDING, "billing-review/acme-pay-3", LessonPlace.RULE_LIBRARY).text().value
        self.assertNotIn("acme", own.lower())
        self.assertNotIn("billing", own)
        self.assertIn("perspective: one of the project's own", own)

    def test_an_assumption_and_a_term_carry_nothing_of_their_words(self):
        for kind, key in ((LessonKind.ASSUMPTION, "loans are renewed twice → yes"), (LessonKind.TERM, "borrower")):
            with self.subTest(kind=kind):
                text = issue(kind, key, LessonPlace.KNOWLEDGE_CATALOG).text().value
                self.assertNotIn(key.split()[0], text)
                self.assertIn("nothing beyond the kind of signal and its count", text)

    def test_a_finding_by_its_class_names_the_perspective_and_the_class(self):
        text = issue(LessonKind.FINDING, "clean-code/test/comment/extraneous").text().value
        self.assertIn("perspective: `clean-code`", text)
        self.assertIn("class: `test/comment/extraneous`", text)

    def test_a_refusal_names_a_check_of_the_template_and_never_one_of_the_project(self):
        self.assertIn("check: `architecture`", issue(LessonKind.REFUSAL, "architecture").text().value)
        own = issue(LessonKind.REFUSAL, "acme-licences").text().value
        self.assertNotIn("acme", own)
        self.assertIn("check: one of the project's own", own)

    def test_a_refusal_of_a_gate_check_names_it(self):
        named = MaintainerIssue(IssueTarget(LessonPlace.FACTORY), LessonKind.REFUSAL, SignalKey("brief"), Count(5),
                                Detail("dca-factory 9.9.9, contract 99"), (Detail("brief"), Detail("files-listed")))
        self.assertIn("check: `brief`", named.text().value)

    def test_a_refusal_by_a_rule_names_the_check_and_a_method_rule_but_never_a_project_rule(self):
        text = issue(LessonKind.REFUSAL, "architecture/dca-use-021").text().value
        self.assertIn("check: `architecture`", text)
        self.assertIn("rule: `DCA-USE-021`", text)
        own = issue(LessonKind.REFUSAL, "architecture/acme-7").text().value
        self.assertNotIn("acme", own.lower())
        self.assertIn("rule: one of the project's own", own)

    def test_only_a_place_of_the_maintainers_is_a_target(self):
        with self.assertRaises(ValueError):
            IssueTarget(LessonPlace.DESCRIPTION)
