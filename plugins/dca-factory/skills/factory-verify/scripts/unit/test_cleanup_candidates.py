"""Open findings become cleanup candidates — counted, never judged (WP-232): one class in one context at the bound is
one candidate; a cleanup task that still stands stops another; a row a standing task names is not counted again; at
most `cleanup.open` drafts at a time, the largest first."""

import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.learning.adapter.outgoing.delivery.delivery_cleanup import ONCE, instruction_items
from dca_factory.learning.domain.model.cleanup import (CleanupCandidate, CleanupState, CleanupTask, ContextName, FindingRow, OpenFinding,
                                                       OpenFindings, Standing, instruction_lines, placed_lesson)
from dca_factory.learning.domain.model.lesson import Decided, LessonKind, LessonPlace, SignalKey
from dca_factory.learning.domain.model.words import Count, Detail, Moment, StoryId

DUPLICATION = "clean-code/code/duplication/extraneous"


def found(count, key=DUPLICATION, context="widgets", start=0):
    return [OpenFinding(FindingRow(f"s-{n % 3}#{n}"), StoryId(f"s-{n % 3}"), SignalKey(key), ContextName(context),
                        Detail(f"src/A{n}.java:1"), Detail("repeats a helper")) for n in range(start, start + count)]


def task(status, key=DUPLICATION, context="widgets"):
    return CleanupState(StoryId("CLEANUP-1"), SignalKey(key), ContextName(context), Standing.of(Detail(status)))


class CleanupCandidatesTest(unittest.TestCase):

    def test_below_the_bound_nothing_at_it_one_candidate_per_class_and_context(self):
        self.assertEqual((), OpenFindings(tuple(found(9))).candidates((), frozenset()))
        drawn = OpenFindings(tuple(found(10) + found(10, context="billing"))).candidates((), frozenset())
        self.assertEqual([("widgets", 10, 3), ("billing", 10, 3)][::-1],
                         sorted((c.context.value, c.findings.value, c.stories.value) for c in drawn))

    def test_a_standing_cleanup_task_stops_another_a_done_one_does_not(self):
        items = OpenFindings(tuple(found(10)))
        for status in ("draft", "approved", "running"):
            with self.subTest(status=status):
                self.assertEqual((), items.candidates((task(status),), frozenset()))
        for status in ("delivered", "superseded"):
            with self.subTest(status=status):
                self.assertEqual(1, len(items.candidates((task(status),), frozenset())))
        self.assertEqual(1, len(items.candidates((task("draft", context="billing"),), frozenset())))

    def test_a_row_a_standing_task_closes_is_not_counted_again(self):
        items = OpenFindings(tuple(found(10)))
        self.assertEqual((), items.candidates((), frozenset({FindingRow("s-0#0")})))

    def test_at_most_the_open_drafts_the_largest_first(self):
        drawn = OpenFindings(tuple(found(10) + found(12, "clean-code/code/naming/incorrect", start=20)
                                   + found(11, "clean-code/code/dead-code/extraneous", start=40))).candidates((), frozenset())
        self.assertEqual([12, 11, 10], [c.findings.value for c in drawn])
        self.assertEqual([12, 11], [c.findings.value for c in OpenFindings.bounded(drawn, (), Count(2))])
        self.assertEqual([12], [c.findings.value for c in OpenFindings.bounded(drawn, (task("draft", "other"),), Count(2))])
        self.assertEqual([12, 11], [c.findings.value
                                    for c in OpenFindings.bounded(drawn, (task("approved", "other"),), Count(2))])

    def test_the_lesson_placed_for_the_class_or_its_coarser_key_is_named_the_latest_answer(self):
        def lesson(key, place, at):
            return Decided(LessonKind.FINDING, SignalKey(key), place, Count(3), Detail(f"lesson-{at}"), Moment(at))
        decided = [lesson("code/duplication", LessonPlace.INSTRUCTIONS, "2026-11-01T00:00:00Z"),
                   lesson(DUPLICATION, LessonPlace.FACTORY, "2026-11-02T00:00:00Z"),
                   lesson(DUPLICATION, LessonPlace.NEVER, "2026-11-03T00:00:00Z"),
                   lesson("code/naming", LessonPlace.INSTRUCTIONS, "2026-11-04T00:00:00Z")]
        self.assertEqual("lesson-2026-11-01T00:00:00Z", placed_lesson(decided, SignalKey(DUPLICATION)).record.value)
        self.assertIsNone(placed_lesson(decided, SignalKey("clean-code/code/dead-code/extraneous")))

    def test_a_lesson_placed_with_the_maintainers_not_now_or_never_gives_the_code_nothing_to_follow(self):
        def lesson(place, at):
            return Decided(LessonKind.FINDING, SignalKey(DUPLICATION), place, Count(3), Detail(f"lesson-{at}"), Moment(at))
        for place in (LessonPlace.FACTORY, LessonPlace.RULE_LIBRARY, LessonPlace.KNOWLEDGE_CATALOG,
                      LessonPlace.NOT_NOW, LessonPlace.NEVER):
            with self.subTest(place=place):
                self.assertIsNone(placed_lesson([lesson(place, "2026-11-02T00:00:00Z")], SignalKey(DUPLICATION)))
        for place in (LessonPlace.INSTRUCTIONS, LessonPlace.PROFILE_CHECK):
            with self.subTest(place=place):
                self.assertIs(place, placed_lesson([lesson(place, "2026-11-02T00:00:00Z")],
                                                   SignalKey(DUPLICATION)).place)

    def test_a_class_that_lies_in_the_tests_is_told_what_it_may_do_to_them(self):
        def task_of(key):
            candidate = CleanupCandidate(SignalKey(key), ContextName("widgets"), tuple(found(10, key)))
            return CleanupTask(StoryId("CLEANUP-1"), candidate, None, ())
        self.assertTrue(task_of("clean-code/test/duplication/extraneous").cleans_tests)
        self.assertFalse(task_of(DUPLICATION).cleans_tests)

    def test_the_instruction_lines_that_say_a_thing_lives_once_go_with_duplication_alone(self):
        text = ("# Rules\n\n- A name lives once; whoever needs it reads it from there — never a\n  second literal.\n"
                "- Parse once and keep the parsed value.\n- A helper is defined once, in one place.\n")
        lines = [Detail(i) for i in instruction_items(text) if ONCE.search(i)]
        self.assertEqual(["A name lives once; whoever needs it reads it from there — never a second literal.",
                          "A helper is defined once, in one place."], [line.value for line in lines])
        self.assertEqual(2, len(instruction_lines(SignalKey(DUPLICATION), lines)))
        self.assertEqual((), instruction_lines(SignalKey("clean-code/code/naming/incorrect"), lines))


if __name__ == "__main__":
    unittest.main()
