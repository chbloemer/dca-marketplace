"""A review row cites an identity, never a location (WP-243 #1): `<file>#<anchor>` resolves to a heading, a table row
or a code symbol's definition wherever it stands, and the cited word is looked for in its section. A review made under
a contract before the anchors keeps its `<file>:<line>`."""

import os
import tempfile
import unittest

from dca_factory.delivery.adapter.outgoing.files.citations import ANCHORED_CONTRACT, section, source_fails
from dca_factory.delivery.adapter.outgoing.files.review_files import read_review

GLOSSARY = """# shop — glossary

### Order (order)

**Definition:** what a customer bought.

**Operations:** place order (`place_order`) — places it.

### Invoice

**Definition:** what is owed.

| Term | Code | Kind | Definition |
|---|---|---|---|
| Shipment | Shipment | term | what leaves the store |
"""

CODE = {
    "src/Order.java": "package shop;\n\npublic final class Order {\n    void place() {\n        raise(OrderPlaced);\n"
                      "    }\n}\n\nclass Other {\n    String reason;\n}\n",
    "src/order.rs": "use crate::x;\n\npub struct Order {\n    pub placed: bool,\n}\n\nfn other() {}\n",
    "src/order.py": "import x\n\n\ndef place_order(order):\n    return 'placed'\n\n\ndef other():\n    pass\n",
}

STORY_CRITERIA = "## Acceptance criteria\n\n#### order-placed (happy path)\n- Given a cart\n- Then `OrderPlaced` is raised\n\n" \
                 "#### order-refused\n- Then it is refused\n"


class CitedAnchor(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.write("product/spec/shop/glossary.md", GLOSSARY)
        self.write("product/epics/e/S-1/story.md", STORY_CRITERIA)
        for rel, text in CODE.items():
            self.write(rel, text)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def holds(self, source, cites, contract=ANCHORED_CONTRACT, definition=""):
        return source_fails(self.root, source, cites, contract, definition)

    def test_each_identity_kind_resolves_with_the_word_in_its_section(self):
        for source, word in (("product/spec/shop/glossary.md#Order", "place_order"),
                             ("product/spec/shop/glossary.md#Shipment", "leaves"),
                             ("product/epics/e/S-1/story.md#order-placed", "OrderPlaced"),
                             ("src/Order.java#Order", "OrderPlaced"),
                             ("src/order.rs#Order", "placed"),
                             ("src/order.py#place_order", "placed")):
            with self.subTest(source=source):
                self.assertEqual(self.holds(source, word), "")

    def test_the_word_outside_the_section_does_not_hold(self):
        self.assertIn("section does not say it", self.holds("product/spec/shop/glossary.md#Invoice", "place_order"))
        self.assertIn("section does not say it", self.holds("src/Order.java#Other", "OrderPlaced"))
        self.assertIn("section does not say it", self.holds("product/epics/e/S-1/story.md#order-refused",
                                                            "OrderPlaced"))

    def test_lines_moved_around_the_anchor_keep_it(self):
        before = self.holds("product/spec/shop/glossary.md#Order", "place_order")
        self.write("product/spec/shop/glossary.md", GLOSSARY.replace(
            "### Order (order)", "### Cart\n\n**Definition:** a basket.\n\nMore lines.\n\n### Order (order)"))
        self.assertEqual((before, self.holds("product/spec/shop/glossary.md#Order", "place_order")), ("", ""))

    def test_an_anchor_that_no_longer_stands_refuses(self):
        self.write("product/spec/shop/glossary.md", GLOSSARY.replace("### Order (order)", "### Purchase"))
        self.assertIn("names no such heading", self.holds("product/spec/shop/glossary.md#Order", "place_order"))
        self.assertIn("does not exist", self.holds("product/spec/shop/gone.md#Order", "Order"))

    def test_a_prefix_of_a_longer_name_is_no_anchor(self):
        self.assertIsNone(section(["### Ordering", "text"], "Order"))
        self.assertEqual(section(["### Order (order)", "text", "### Next"], "Order"), (0, 2))

    def test_the_profile_tunes_how_a_symbol_is_declared(self):
        self.write("src/order.ex", "defmodule Shop do\n  defp settle(order) do\n    :settled\n  end\nend\n")
        self.assertIn("names no such", self.holds("src/order.ex#settle", "settled"))
        self.assertEqual(self.holds("src/order.ex#settle", "settled", definition=r"\bdefp?\s+{name}\b"), "")

    def test_a_line_citation_is_read_only_under_the_contract_it_was_made_under(self):
        older = ANCHORED_CONTRACT - 1
        self.assertEqual(self.holds("src/Order.java:5", "OrderPlaced", contract=older), "")
        self.assertIn("does not say it", self.holds("src/Order.java:4", "OrderPlaced", contract=older))
        self.assertIn("cites no `<file>#<anchor>`", self.holds("src/Order.java:5", "OrderPlaced"))

    def test_the_review_holds_its_rows_to_the_contract_it_was_made_under(self):
        rows = "| # | line | source | cites | kind | proposed | became |\n|---|---|---|---|---|---|---|\n" \
               "| 1 | 3 | src/Order.java:5 | OrderPlaced | source-decides | x | corrected |\n"
        self.write("review.md", "---\nstory: S-1\ndigest: d\nreaders:\n  critic: ran\n---\n\n## Findings\n\n" + rows)
        path = os.path.join(self.root, "review.md")
        self.assertEqual(read_review(self.root, path, ("d",), ANCHORED_CONTRACT - 1).open_rows, ())
        self.assertEqual(len(read_review(self.root, path, ("d",), ANCHORED_CONTRACT).open_rows), 1)


if __name__ == "__main__":
    unittest.main()
