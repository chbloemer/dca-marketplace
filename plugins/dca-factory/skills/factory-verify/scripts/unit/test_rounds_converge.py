"""Whether the rounds converge is judged by the judge's findings, not counted alone (WP-243 row 51): past MAX_ROUNDS a
story runs on while no finding of the verdict before comes again and fewer block — up to ROUND_CAP."""

import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.domain.model.story_state import JudgeProgress, MAX_ROUNDS, ROUND_CAP, Rounds
from dca_factory.delivery.domain.model.story_words import Count

def progress(repeated, blocking, before):
    return JudgeProgress(Count(repeated), Count(blocking), Count(before) if before is not None else None)


SHRINKING = progress(0, 1, 3)
REPEATING = progress(1, 1, 3)
SAME = progress(0, 2, 2)


class RoundsConverge(unittest.TestCase):
    def test_below_the_limit_another_round_always_runs(self):
        self.assertIsNone(Rounds(MAX_ROUNDS - 1).converged())

    def test_at_the_limit_a_shrinking_verdict_runs_on(self):
        self.assertIsNone(Rounds(MAX_ROUNDS).converged(SHRINKING))

    def test_at_the_limit_without_a_verdict_or_with_one_that_repeats_or_holds_it_stops(self):
        self.assertIsNotNone(Rounds(MAX_ROUNDS).converged())
        self.assertIsNotNone(Rounds(MAX_ROUNDS).converged(REPEATING))
        self.assertIsNotNone(Rounds(MAX_ROUNDS).converged(SAME))
        self.assertFalse(progress(0, 1, None).converging())   # a first verdict has nothing to shrink from

    def test_the_cap_stops_even_a_shrinking_verdict(self):
        self.assertIsNotNone(Rounds(ROUND_CAP).converged(SHRINKING))


if __name__ == "__main__":
    unittest.main()
