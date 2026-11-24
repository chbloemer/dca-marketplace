"""Open findings become cleanup candidates — counted, never judged (WP-232): one class in one context at the bound is
one candidate; a cleanup task that still stands stops another; a row a standing task names is not counted again; at
most `cleanup.open` drafts at a time, the largest first."""

import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.learning.adapter.outgoing.delivery.delivery_cleanup import FITTING, ONCE, instruction_items
from dca_factory.learning.domain.model.cleanup import (CleanupCandidate, CleanupState, CleanupTask, ContextName, Earlier,
                                                       FindingRow, OpenFinding, OpenFindings, SourceFile, Standing, earlier_tasks,
                                                       files_of, instruction_lines, placed_lesson, waits_for)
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

    def test_the_lesson_placed_for_the_class_itself_is_named_the_latest_answer_never_a_coarser_key(self):
        def lesson(key, place, at):
            return Decided(LessonKind.FINDING, SignalKey(key), place, Count(3), Detail(f"lesson-{at}"), Moment(at))
        decided = [lesson("code/duplication", LessonPlace.INSTRUCTIONS, "2026-11-05T00:00:00Z"),
                   lesson(DUPLICATION, LessonPlace.PROJECT_RULE, "2026-11-01T00:00:00Z"),
                   lesson(DUPLICATION, LessonPlace.FACTORY, "2026-11-02T00:00:00Z"),
                   lesson(DUPLICATION, LessonPlace.NEVER, "2026-11-03T00:00:00Z"),
                   lesson("code/interface", LessonPlace.INSTRUCTIONS, "2026-11-04T00:00:00Z")]
        self.assertEqual("lesson-2026-11-01T00:00:00Z", placed_lesson(decided, SignalKey(DUPLICATION)).record.value)
        self.assertIsNone(placed_lesson(decided, SignalKey("hexagonal/code/interface/incorrect")))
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

    def test_the_instruction_lines_that_say_a_thing_lives_once_go_with_duplication_always(self):
        text = ("# Rules\n\n- A name lives once; whoever needs it reads it from there — never a\n  second literal.\n"
                "- Parse once and keep the parsed value.\n- A helper is defined once, in one place.\n")
        lines = [Detail(i) for i in instruction_items(text) if ONCE.search(i)]
        self.assertEqual(["A name lives once; whoever needs it reads it from there — never a second literal.",
                          "A helper is defined once, in one place."], [line.value for line in lines])
        self.assertEqual(2, len(instruction_lines(SignalKey(DUPLICATION), None, lines)))
        self.assertEqual((), instruction_lines(SignalKey("clean-code/code/naming/incorrect"), None, lines))

    def test_a_class_whose_lesson_went_to_the_instructions_names_the_lines_that_fit_its_type(self):
        text = ("- A name says exactly what it holds; no abbreviation.\n"
                "- Values at a port or a verb carry their own types, never a bare string.\n"
                "- A domain decision is made by the domain object that holds the data.\n"
                "- A type is one concept; two meanings are two types.\n"
                "- Run the build before a commit.\n")
        items = instruction_items(text)
        fitting = {kind.value: [i for i in items if pattern.search(i)] for kind, pattern in FITTING.items()}
        self.assertEqual([items[0]], fitting["naming"])
        self.assertEqual([items[1]], fitting["interface"])
        self.assertEqual([items[2], items[3]], fitting["domain-concept"])
        self.assertEqual([], fitting["duplication"])

        def lesson(key, place):
            return Decided(LessonKind.FINDING, SignalKey(key), place, Count(3), Detail("lesson-1"),
                           Moment("2026-11-01T00:00:00Z"))
        interface = "hexagonal/code/interface/incorrect"
        lines = [Detail(i) for i in fitting["interface"]]
        self.assertEqual(1, len(instruction_lines(SignalKey(interface), lesson(interface, LessonPlace.INSTRUCTIONS),
                                                  lines)))
        self.assertEqual((), instruction_lines(SignalKey(interface), lesson(interface, LessonPlace.PROJECT_RULE), lines))
        self.assertEqual((), instruction_lines(SignalKey(interface), None, lines))

    def test_a_draft_whose_rows_files_overlap_an_earlier_undelivered_task_waits_for_the_latest(self):
        self.assertEqual({"src/a/gate.rs", "run_story/mod.rs"},
                         {f.value for f in files_of(Detail("./src/a/gate.rs:12-30, run_story/mod.rs:4"))})

        def rows(context, *wheres, start=0):
            return tuple(OpenFinding(FindingRow(f"s-1#{start + n}"), StoryId("s-1"), SignalKey(DUPLICATION),
                                     ContextName(context), Detail(w), Detail("x")) for n, w in enumerate(wheres))
        first, second = rows("w", "src/gate.rs:1"), rows("w", "src/gate.rs:9", "src/mod.rs:2", start=10)
        tasks = [CleanupState(StoryId("CLEANUP-10"), SignalKey(DUPLICATION), ContextName("w"), Standing.DRAFT,
                              tuple(r.row for r in second)),
                 CleanupState(StoryId("CLEANUP-2"), SignalKey(DUPLICATION), ContextName("w"), Standing.RELEASED,
                              tuple(r.row for r in first)),
                 CleanupState(StoryId("CLEANUP-11"), SignalKey(DUPLICATION), ContextName("w"), Standing.DONE,
                              tuple(r.row for r in first))]
        earlier = earlier_tasks(tasks, first + second)
        self.assertEqual(["CLEANUP-2", "CLEANUP-10"], [e.item.value for e in earlier])
        touching = CleanupCandidate(SignalKey("clean-code/code/naming/incorrect"), ContextName("w"),
                                    rows("w", "src/gate.rs:40", start=20))
        apart = CleanupCandidate(SignalKey("clean-code/code/naming/incorrect"), ContextName("w"),
                                 rows("w", "src/other.rs:40", start=30))
        self.assertEqual(StoryId("CLEANUP-10"), waits_for(touching, earlier))
        self.assertIsNone(waits_for(apart, earlier))
        self.assertEqual(StoryId("CLEANUP-12"), waits_for(apart, earlier + [Earlier(StoryId("CLEANUP-12"),
                                                                                       frozenset({SourceFile("src/other.rs")}))]))


if __name__ == "__main__":
    unittest.main()
