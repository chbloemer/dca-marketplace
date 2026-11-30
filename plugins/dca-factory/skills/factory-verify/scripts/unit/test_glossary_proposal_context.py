"""A glossary proposal carries its term and its context in cells of its own (contract 45): the gate reads them from
the cells, never from the words, so a comma, a dash or a parenthesis in a term is a term's word. A plan held to an
older contract wrote list items and is read as it was then."""

import unittest

from dca_factory.delivery.adapter.outgoing.files.delivery_files import (GlossaryProposal, plan_proposals,
                                                                        proposal_words)

TABLE = """## Glossary proposals
| Term | Context | Definition |
|---|---|---|
| Story withdrawn event (StoryWithdrawnEvent) | backlog | a release is withdrawn, the story — backlog's |
| Status format (`status/1`), delivery | | the JSON object, as written |
| Apples, pears — fruit | delivery | a list - of two |
| Title (title) |  | what a story is called |

## Open assumptions
"""

LISTED = """## Glossary proposals
- Story withdrawn event (StoryWithdrawnEvent) — backlog: backlog's event that a release is withdrawn
- Status format (`status/1`), delivery: the JSON object
- Apples, pears: a list
"""


class GlossaryProposalFields(unittest.TestCase):

    def test_the_term_and_the_context_are_read_from_their_cells(self):
        read = plan_proposals(TABLE, 45)
        self.assertEqual((), read.unread)
        self.assertEqual([GlossaryProposal("Story withdrawn event (StoryWithdrawnEvent)", "backlog"),
                          GlossaryProposal("Status format (`status/1`), delivery", ""),
                          GlossaryProposal("Apples, pears — fruit", "delivery"),
                          GlossaryProposal("Title (title)", "")], list(read.proposals))

    def test_a_comma_or_a_suffix_in_a_term_is_part_of_the_term(self):
        terms = [p.term for p in plan_proposals(TABLE, 45).proposals]
        self.assertIn("status format (`status/1`), delivery", proposal_words(terms[1]))
        self.assertIn("apples, pears — fruit", proposal_words(terms[2]))

    def test_the_gate_looks_for_the_domain_word_and_the_code_word(self):
        words = proposal_words(plan_proposals(TABLE, 45).proposals[0].term)
        self.assertIn("storywithdrawnevent", words)
        self.assertIn("story withdrawn event", words)

    def test_a_listed_proposal_under_the_table_contract_is_never_dropped_quietly(self):
        read = plan_proposals(LISTED, 45)
        self.assertEqual((), read.proposals)
        self.assertEqual(3, len(read.unread))

    def test_a_plan_held_to_an_older_contract_reads_its_list_as_before(self):
        self.assertEqual([GlossaryProposal("Story withdrawn event (StoryWithdrawnEvent)", "backlog"),
                          GlossaryProposal("Status format (`status/1`)", "delivery"),
                          GlossaryProposal("Apples, pears", "")], list(plan_proposals(LISTED, 44).proposals))


if __name__ == "__main__":
    unittest.main()
