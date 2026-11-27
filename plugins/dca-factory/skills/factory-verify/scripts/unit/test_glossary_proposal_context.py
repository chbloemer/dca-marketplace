"""A glossary proposal may name the context whose glossary takes it — `- <term> — <context>: <definition>` — and the
document gate looks for the term alone."""

import unittest

from dca_factory.delivery.adapter.outgoing.files.delivery_files import plan_proposal_parts, plan_proposals, proposal_words

PLAN = """## Glossary proposals
- Story withdrawn event (StoryWithdrawnEvent) — backlog: backlog's event that a release is withdrawn
- Pass (Pass) - delivery: one run of a story from one release
- Title (title): what a story is called
- A well-known term — with a dash inside: keeps it
- Status format (`status/1`), delivery: the JSON object
- Apples, pears: a list

## Open assumptions
"""


class GlossaryProposalContext(unittest.TestCase):

    def test_the_named_context_is_split_from_the_term(self):
        self.assertEqual(plan_proposal_parts(PLAN)[:3], [("Story withdrawn event (StoryWithdrawnEvent)", "backlog"),
                                                         ("Pass (Pass)", "delivery"), ("Title (title)", "")])

    def test_the_gate_looks_for_the_term_alone(self):
        words = proposal_words(plan_proposals(PLAN)[0])
        self.assertIn("storywithdrawnevent", words)
        self.assertIn("story withdrawn event", words)

    def test_a_comma_after_the_code_word_names_the_context_too(self):
        self.assertEqual(plan_proposal_parts(PLAN)[4], ("Status format (`status/1`)", "delivery"))
        self.assertIn("status format", proposal_words(plan_proposals(PLAN)[4]))
        self.assertEqual(plan_proposal_parts(PLAN)[5], ("Apples, pears", ""))

    def test_a_dash_followed_by_words_is_part_of_the_term(self):
        self.assertEqual(plan_proposal_parts(PLAN)[3], ("A well-known term — with a dash inside", ""))


if __name__ == "__main__":
    unittest.main()
