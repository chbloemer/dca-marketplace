"""A story is released on the facts outside its text (WP-243 #6 #11 #42): a review made under contract 46 carries the
scout's code evidence — per criterion whether it holds today, which gate host proves it, which existing tests pin what
it changes — and what a criterion uses that the code lacks. The release refuses each fact no answer or dependency
settles; a review under an older contract reads as before."""

import os
import tempfile
import unittest

from dca_factory.delivery.adapter.outgoing.files.review_files import EVIDENCE_CONTRACT, review_facts
from dca_factory.delivery.adapter.outgoing.files.story_layout import review_digest

STORY = """---
id: S-1
status: draft
depends_on: [{deps}]
---

# S-1

## Acceptance criteria

#### order-placed (happy path)
- Then `OrderPlaced` is raised

## Changed expectations

{changed}
"""

CODE = {
    "src/order.py": "def place_order(order):\n    return 'placed'\n",
    "tests/test_order.py": "def test_places_an_order():\n    assert place_order(1) == 'placed'\n",
}

ROW_OK = "| order-placed | red: nothing is raised today | any | — | — |"


class ReleaseEvidence(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        for rel, text in CODE.items():
            self.write(rel, text)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def open_rows(self, criteria, uses="", deps="", changed="", records=(), contract=EVIDENCE_CONTRACT,
                  platforms="linux"):
        story = "product/epics/e/S-1/story.md"
        self.write(story, STORY.format(deps=deps, changed=changed))
        for number in records:
            self.write(f"product/epics/e/S-1/decisions/{number}.md", "---\nanswer: a\n---\n")
        path = os.path.join(self.root, story)
        review = (f"---\nstory: S-1\ndigest: {review_digest(path)}\nreaders:\n  comprehension: ran\n  critic: ran\n"
                  f"  scout: ran\n---\n\n## Findings\n\n| # | round | reader | line | source | cites | kind | proposed "
                  f"| became | record |\n|---|---|---|---|---|---|---|---|---|---|\n\n## Criteria\n\n| key | holds-today "
                  f"| proven-on | pinned-by | record |\n|---|---|---|---|---|\n{criteria}\n\n## Uses\n\n| criterion | uses "
                  f"| built-by | record |\n|---|---|---|---|\n{uses}\n")
        self.write("product/epics/e/S-1/review.md", review)
        facts = review_facts(self.root, path, {"contract": str(contract), "gate.platforms": platforms})
        return [row.value for row in facts.review.open_rows]

    def test_evidence_that_holds_leaves_nothing_open(self):
        self.assertEqual(self.open_rows(ROW_OK), [])

    def test_a_criterion_without_a_row_is_open(self):
        self.assertIn("order-placed has no row", " ".join(self.open_rows("")))

    def test_a_use_whose_builder_is_no_dependency_is_refused_until_named(self):
        uses = "| order-placed | the lesson path | LRN-04 | — |"
        self.assertIn("LRN-04 builds it, which `depends_on:` does not name",
                      " ".join(self.open_rows(ROW_OK, uses)))
        self.assertEqual(self.open_rows(ROW_OK, uses, deps="LRN-04"), [])

    def test_a_platform_no_gate_host_runs_is_refused_without_an_answer(self):
        row = "| order-placed | red: not yet | windows | — | {record} |"
        self.assertIn("proven on windows, which no gate host runs",
                      " ".join(self.open_rows(row.format(record="—"))))
        self.assertEqual(self.open_rows(row.format(record="01"), records=("01",)), [])
        self.assertEqual(self.open_rows(row.format(record="—"), platforms="linux, windows"), [])

    def test_a_criterion_holding_today_is_refused_without_an_answered_question(self):
        row = "| order-placed | src/order.py#place_order | any | — | {record} |"
        self.assertIn("holds today", " ".join(self.open_rows(row.format(record="—"))))
        self.assertEqual(self.open_rows(row.format(record="02"), records=("02",)), [])

    def test_a_holding_anchor_that_does_not_resolve_is_refused(self):
        row = "| order-placed | src/order.py#cancel_order | any | — | 02 |"
        self.assertIn("holds-today", " ".join(self.open_rows(row, records=("02",))))

    def test_a_pinned_test_not_under_changed_expectations_is_refused(self):
        row = "| order-placed | red: not yet | any | tests/test_order.py#test_places_an_order | — |"
        self.assertIn("not named under `## Changed expectations`", " ".join(self.open_rows(row)))
        self.assertEqual(self.open_rows(row, changed="- `test_places_an_order` now expects the event too"), [])

    def test_a_review_under_an_older_contract_reads_as_before(self):
        self.assertEqual(self.open_rows("", contract=EVIDENCE_CONTRACT - 1), [])


if __name__ == "__main__":
    unittest.main()
