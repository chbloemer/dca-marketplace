"""A task moves criteria from one context to another: `- moves <key>: <context>/<feature> → <context>/<feature>`, word
for word, into a feature that is there or that the delta brings in."""

import unittest

from dca_factory.spec import api as spec

HELD = {
    "delivery": ([dict(spec.entry("lists", "Listing", "line", ["- lists: L"], ["x.T#lists"]), feature="backlog"),
                  dict(spec.entry("asks", None, "line", ["- asks: A"]), feature="decisions"),
                  dict(spec.entry("runs", "Run", "line", ["- runs: R"]), feature="")],
                 {"backlog", "decisions"}),
    "backlog": ([dict(spec.entry("shows", "Listing", "line", ["- shows: S"]), feature="")], set()),
    "decisions": ([dict(spec.entry("asks", None, "line", ["- asks: other"]), feature="")], set()),
}


def contexts(name):
    return HELD.get(name, ([], set()))


class CrossContextMove(unittest.TestCase):

    def test_a_move_into_a_new_feature_of_another_context_holds(self):
        plan = ("## Spec delta\n- adds feature backlog/backlog\n- moves lists: delivery/backlog → backlog/backlog\n"
                "- moves runs: delivery/context → backlog/context\n")
        self.assertEqual(spec.task_delta_problems(plan, HELD["delivery"][0], {"backlog", "decisions"}), [])
        self.assertEqual(spec.cross_move_problems(plan, contexts), [])

    def test_a_move_names_where_it_stands_a_feature_that_is_there_and_no_key_twice(self):
        plan = ("## Spec delta\n- moves lists: delivery/decisions → backlog/backlog\n"
                "- moves asks: delivery/decisions → decisions/context\n- moves gone: delivery/backlog → backlog/context\n"
                "- moves runs: delivery/context → delivery/context\n- adds feature backlog/other\n")
        problems = " | ".join(spec.cross_move_problems(plan, contexts))
        for said in ("it stands under delivery/backlog", "`backlog` has no feature `backlog`: "
                     "`adds feature backlog/backlog`", "`decisions` holds a `asks` already",
                     "the spec of `delivery` has no `gone`", "it stays where it stands",
                     "`adds feature backlog/other` — no criterion moves there"):
            self.assertIn(said, problems)

    def test_the_moved_criterion_leaves_its_file_and_arrives_word_for_word_under_its_rule(self):
        plan = ("## Spec delta\n- adds feature backlog/backlog\n- moves lists: delivery/backlog → backlog/context\n"
                "- moves asks: delivery/decisions → backlog/backlog\n")
        moved = spec.move_across(plan, lambda name: contexts(name)[0])
        self.assertEqual(moved["delivery"]["backlog"], [])
        self.assertEqual(moved["delivery"]["decisions"], [])
        self.assertEqual([e["key"] for e in moved["delivery"][""]], ["runs"])
        self.assertEqual([(e["key"], e["rule"], e["lines"], e["tests"]) for e in moved["backlog"][""]],
                         [("shows", "Listing", ["- shows: S"], []), ("lists", "Listing", ["- lists: L"], ["x.T#lists"])])
        self.assertEqual([e["key"] for e in moved["backlog"]["backlog"]], ["asks"])
        self.assertNotIn("feature", moved["backlog"]["backlog"][0])


if __name__ == "__main__":
    unittest.main()
