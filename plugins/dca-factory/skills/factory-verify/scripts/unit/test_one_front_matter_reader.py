"""One front-matter reader, one result type: a value's shape follows from how it is written — `key: value` a string,
`- item` lines a list, indented `name: value` lines a map — whichever caller reads it and whether it comes from a file
or from a git blob."""

import os
import tempfile
import unittest

from dca_factory.sharedkernel.adapter.outgoing.markdown.front_matter import (MarkdownError, parse_front,
                                                                             read_front_matter)
from dca_factory.delivery.adapter.outgoing.files.review_files import reader_states

TEXT = """---
digest: abc
readers:
  comprehension: ran
  critic: ran
closes:
- a#1
  - a#2
---
body
"""


class OneFrontMatterReader(unittest.TestCase):

    def test_an_indented_map_is_a_map_a_list_is_a_list(self):
        front, body = parse_front(TEXT, "review.md")
        self.assertEqual({"comprehension": "ran", "critic": "ran"}, front["readers"])
        self.assertEqual(["a#1", "a#2"], front["closes"])
        self.assertEqual("\nbody\n", body)

    def test_a_file_and_a_text_read_the_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "review.md")
            with open(path, "w", encoding="utf-8") as out:
                out.write(TEXT)
            self.assertEqual(parse_front(TEXT, path), read_front_matter(path))

    def test_the_review_takes_its_readers_from_the_map(self):
        self.assertEqual(["ran", "ran"], reader_states(parse_front(TEXT, "review.md")[0]["readers"]))

    def test_a_list_item_under_a_map_is_refused(self):
        with self.assertRaises(MarkdownError):
            parse_front("---\nreaders:\n  critic: ran\n  - scout\n---\n", "review.md")


if __name__ == "__main__":
    unittest.main()
