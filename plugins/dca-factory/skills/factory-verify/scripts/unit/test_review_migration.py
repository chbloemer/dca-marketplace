"""The profile's review lines from before dissolve into the stage carriers (`factory.sh update`, `migrated_reviews`):
the judge's three perspectives always ran and `reviews:` added more, each carried by the skill `review.<perspective>:`
named; then `reviews:`, then `rule_sets:` named the rule sets of the one review. Now there is no list: the rule sets
are the skills with rule ids the stages that write the change carry, so each skill an old line named becomes a carrier
of the stage it belongs to — testing and e2e-testing test, clean-code build and tidy, the DDD and hexagonal rule sets
and any other build, a skill of a stage that writes no code its own role — unless a carrier line names it already. The
migration runs once and leaves the new form alone."""

import unittest

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.files.migrations import migrated_reviews
from dca_factory.delivery.adapter.outgoing.install.presets import carrier_keys_of
from dca_factory.sharedkernel.adapter.outgoing.profile.profile_files import retired_profile_key


class ReviewMigrationTest(unittest.TestCase):

    def assert_migrates(self, before, after):
        text, said = migrated_reviews(before)
        self.assertEqual(text, after)
        self.assertTrue(said)
        self.assertEqual(migrated_reviews(text), (text, []))     # idempotent: an update run again changes nothing
        return said

    def test_each_skill_has_the_stage_its_role_says(self):
        self.assertEqual(["carrier.test"], carrier_keys_of("testing"))
        self.assertEqual(["carrier.test"], carrier_keys_of("dca-craft:e2e-testing"))
        self.assertEqual(["carrier.build", "carrier.tidy"], carrier_keys_of("clean-code"))
        for skill in ("review-ddd", "review-hexagonal", "frontend", "team-conventions", "adr"):
            self.assertEqual(["carrier.build"], carrier_keys_of(skill), skill)
        self.assertEqual(["carrier.discover"], carrier_keys_of("product-discovery"))
        self.assertEqual(["carrier.guard"], carrier_keys_of("dca-core:dca-discipline"))
        self.assertEqual([], carrier_keys_of("dca-audit"))     # a person runs it; no stage carries it
        for skill in ("dca-init", "dca-new", "dca-add", "dca-describe"):   # a person runs them, too
            self.assertEqual([], carrier_keys_of(skill))

    def test_old_perspective_names_in_reviews_become_carriers(self):
        self.assert_migrates("contract: 50\nreviews: [ddd, hexagonal, clean-code]\n",
                             "contract: 50\ncarrier.build: review-ddd, review-hexagonal, clean-code\n"
                             "carrier.tidy: clean-code\n")
        self.assert_migrates("reviews: ddd\n", "carrier.build: review-ddd, review-hexagonal, clean-code\n"
                                               "carrier.tidy: clean-code\n")

    def test_the_review_lines_setup_wrote_join_the_carrier_lines_there(self):
        self.assert_migrates("contract: 39\ncarrier.build: dca-modelling\nreview.ddd: review-ddd\n"
                             "review.hexagonal: review-hexagonal\nreview.clean-code: review-clean-code\n"
                             "test: ./gradlew test\n",
                             "contract: 39\ncarrier.build: dca-modelling, review-ddd, review-hexagonal, clean-code\n"
                             "carrier.tidy: clean-code\ntest: ./gradlew test\n")

    def test_an_added_perspective_keeps_the_built_ins_and_becomes_the_skill_its_line_named(self):
        self.assert_migrates("reviews: dca\nreview.dca: dca-craft:security-review\ntool.review.ddd: codex\n",
                             "carrier.build: review-ddd, review-hexagonal, clean-code, dca-craft:security-review\n"
                             "carrier.tidy: clean-code\ntool.review: codex\n")

    def test_rule_sets_and_reviews_naming_rule_sets_dissolve_once_and_a_carried_skill_stays_where_it_is(self):
        # the bench bases' form: a first setup of 0.258.0 named every selected skill with rule ids in `rule_sets:`
        said = self.assert_migrates(
            "contract: 51\nknowledge: dca-knowledge\ncarrier.plan: dca-modelling\ncarrier.build: dca-modelling\n"
            "rule_sets: review-ddd, review-hexagonal, clean-code, ubiquitous-language, context-map, testing, "
            "product-discovery, e2e-testing, frontend\n"
            "carrier.glossary: ubiquitous-language\ncarrier.domain: context-map\ncarrier.test: testing\n"
            "carrier.discover: product-discovery\ncarrier.frontend: frontend\ntest: x\n",
            "contract: 51\nknowledge: dca-knowledge\ncarrier.plan: dca-modelling\n"
            "carrier.build: dca-modelling, review-ddd, review-hexagonal, clean-code\ncarrier.tidy: clean-code\n"
            "carrier.glossary: ubiquitous-language\ncarrier.domain: context-map\ncarrier.test: testing, e2e-testing\n"
            "carrier.discover: product-discovery\ncarrier.frontend: frontend\ntest: x\n")
        self.assertTrue(any("→ `carrier.test: testing, e2e-testing`" in line for line in said), said)
        # the form of 0.256.0: `reviews:` named the rule sets already; the project's own goes to build
        self.assert_migrates("contract: 51\nreviews: dca-craft:review-ddd, clean-code, team-conventions\ntest: x\n",
                             "contract: 51\ncarrier.build: dca-craft:review-ddd, clean-code, team-conventions\n"
                             "carrier.tidy: clean-code\ntest: x\n")
        # both lists at once: one dissolving, every skill once — clean-code carried in tidy already stays there alone
        self.assert_migrates("rule_sets: clean-code\nreviews: review-ddd, clean-code\ncarrier.tidy: clean-code\n",
                             "carrier.build: review-ddd\ncarrier.tidy: clean-code\n")

    def test_a_list_whose_skills_are_all_carried_goes_without_a_new_line(self):
        said = self.assert_migrates("carrier.test: testing\nrule_sets: testing\n", "carrier.test: testing\n")
        self.assertIn("removed", said[0])

    def test_the_new_form_stays_as_written(self):
        for text in ("carrier.build: dca-modelling, clean-code, team-conventions\n", "test: x\n"):
            self.assertEqual(migrated_reviews(text), (text, []))

    def test_a_retired_line_left_by_hand_is_named_as_read_no_more(self):
        for key in ("review.ddd", "reviews", "rule_sets"):
            self.assertIn("factory.sh update", retired_profile_key(key) or "", key)
            self.assertIn("carrier", retired_profile_key(key) or "", key)
        self.assertIsNone(retired_profile_key("carrier.build"))


if __name__ == "__main__":
    unittest.main()
