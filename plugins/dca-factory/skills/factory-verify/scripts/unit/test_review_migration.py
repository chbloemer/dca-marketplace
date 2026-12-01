"""The profile's review lines from before become the one list of the project's rule sets, `rule_sets:` (`factory.sh
update`, `migrated_reviews`): the judge's three perspectives always ran and `reviews:` added more, each carried by the
skill `review.<perspective>:` named; then `reviews:` named the rule sets of the one review. Now `rule_sets:` names them
— what plan, build and tidy load, what the review checks against and what a finding's anchor resolves in. The table of
old perspectives is the only list of names; the migration runs once and leaves the new form alone."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.files.migrations import migrated_reviews
from dca_factory.delivery.application.profile.profile_rules import rule_sets_of
from dca_factory.sharedkernel.adapter.outgoing.profile.profile_files import retired_profile_key


def profile_of(text):
    return dict(line.split(":", 1) for line in text.splitlines() if ":" in line and not line.startswith("#"))


class ReviewMigrationTest(unittest.TestCase):

    def assert_migrates(self, before, after):
        text, said = migrated_reviews(before)
        self.assertEqual(text, after)
        self.assertTrue(said)
        self.assertEqual(migrated_reviews(text), (text, []))     # idempotent: an update run again changes nothing

    def test_old_perspective_names_in_reviews_become_rule_sets(self):
        self.assert_migrates("contract: 50\nreviews: [ddd, hexagonal, clean-code]\n",
                             "contract: 50\nrule_sets: review-ddd, review-hexagonal, clean-code\n")
        self.assert_migrates("reviews: ddd\n", "rule_sets: review-ddd, review-hexagonal, clean-code\n")

    def test_the_review_lines_setup_wrote_become_one_rule_sets_line(self):
        self.assert_migrates("contract: 39\nreview.ddd: review-ddd\nreview.hexagonal: review-hexagonal\n"
                             "review.clean-code: review-clean-code\ntest: ./gradlew test\n",
                             "contract: 39\nrule_sets: review-ddd, review-hexagonal, clean-code\ntest: ./gradlew test\n")

    def test_an_added_perspective_keeps_the_built_ins_and_becomes_the_skill_its_line_named(self):
        self.assert_migrates("reviews: dca\nreview.dca: dca-craft:security-review\ntool.review.ddd: codex\n",
                             "rule_sets: review-ddd, review-hexagonal, clean-code, dca-craft:security-review\n"
                             "tool.review: codex\n")

    def test_reviews_naming_rule_sets_is_renamed_to_rule_sets_once(self):
        # the form of 0.256.0: `reviews:` named the rule sets already — only the key changes, the names stay as written
        self.assert_migrates("contract: 51\nreviews: dca-craft:review-ddd, clean-code, team-conventions\ntest: x\n",
                             "contract: 51\nrule_sets: dca-craft:review-ddd, clean-code, team-conventions\ntest: x\n")
        # a profile that has both keeps one line, its own names first
        self.assert_migrates("rule_sets: clean-code\nreviews: review-ddd, clean-code\n",
                             "rule_sets: clean-code, review-ddd\n")

    def test_the_new_form_and_a_projects_own_rule_set_stay_as_written(self):
        for text in ("rule_sets: review-ddd, clean-code, team-conventions\n", "rule_sets: clean-code\n", "test: x\n"):
            self.assertEqual(migrated_reviews(text), (text, []))
        self.assertEqual(rule_sets_of(profile_of("rule_sets: clean-code, team-conventions\n")),
                         ["clean-code", "team-conventions"])
        self.assertEqual(rule_sets_of(profile_of("reviews: clean-code, team-conventions\n")), [])

    def test_a_review_line_left_by_hand_is_named_as_read_no_more(self):
        self.assertIn("factory.sh update", retired_profile_key("review.ddd") or "")
        self.assertIn("rule_sets:", retired_profile_key("reviews") or "")
        self.assertIsNone(retired_profile_key("rule_sets"))


if __name__ == "__main__":
    unittest.main()
