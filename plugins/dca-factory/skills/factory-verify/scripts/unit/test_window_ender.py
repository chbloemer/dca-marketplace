"""A session window is recorded by whoever ends it (WP-243 #31): the mark that ends it writes its numbers into the
journal at that moment, one window and no other; the story's record — its own ender — writes every window still
pointing at a log whose log is here, a window with no answer inside it as zero; a window whose log is on no machine
here stays as written. No other command settles a window."""

import json
import os
import tempfile
import time
import unittest
from unittest import mock

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.files import windows

SESSION = "0e0e0e0e-aaaa-bbbb-cccc-343434343434"


def stamp(ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - ago))


class WindowEnderTest(unittest.TestCase):

    def setUp(self):
        self.home = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.home, "projects", "-any-project"))
        with open(os.path.join(self.home, "projects", "-any-project", f"{SESSION}.jsonl"), "w", encoding="utf-8") as h:
            h.write("".join(json.dumps({"timestamp": stamp(ago), "message": {"id": f"m{ago}", "model": "model-x",
                    "usage": {"input_tokens": 7, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10,
                              "output_tokens": 5}}}) + "\n" for ago in (1000, 90)))
        self.journal = os.path.join(tempfile.mkdtemp(), "windows.tsv")
        with open(self.journal, "w", encoding="utf-8") as h:
            h.write(f"{stamp(900)}\tusage\tdocument\ttool=claude-session\twindow={stamp(1200)}/{stamp(900)}"
                    f"\tsession=claude:{SESSION}\n"
                    f"{stamp(60)}\tusage\tjudge\ttool=claude-session\twindow={stamp(120)}/{stamp(60)}"
                    f"\tsession=claude:{SESSION}\n"
                    f"{stamp(650)}\tusage\tdecisions\ttool=claude-session\twindow={stamp(700)}/{stamp(650)}"
                    f"\tsession=claude:{SESSION}\n"
                    f"{stamp(650)}\tusage\tbacklog\ttool=claude-session\twindow={stamp(700)}/{stamp(650)}"
                    f"\tsession=claude:0e0e0e0e-aaaa-bbbb-cccc-000000000000\n")

    def frozen(self, only=None):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.home}):
            windows.freeze_windows(self.journal, only)
        with open(self.journal, encoding="utf-8") as h:
            return [l for l in h.read().splitlines() if "session=" not in l]

    def test_the_mark_that_ends_a_window_records_that_window_alone_at_once(self):
        with open(self.journal, encoding="utf-8") as h:
            judge = next(l for l in h.read().splitlines() if "\tjudge\t" in l)
        window = next(f[len("window="):] for f in judge.split("\t") if f.startswith("window="))
        lines = self.frozen(("judge", window))
        self.assertEqual(1, len(lines), lines)
        self.assertIn("\tjudge\t", lines[0])
        self.assertIn("input=7", lines[0])                   # a window a minute old is recorded, never waited for

    def test_the_story_ender_records_every_window_whose_log_is_here_and_leaves_one_whose_log_is_not(self):
        lines = self.frozen()
        names = sorted(l.split("\t")[2] for l in lines)
        self.assertEqual(["decisions", "document", "judge"], names)
        decisions = next(l for l in lines if "\tdecisions\t" in l)
        self.assertIn("input=0\t", decisions)
        self.assertEqual(lines, self.frozen())               # recorded once: a second call writes nothing


if __name__ == "__main__":
    unittest.main()
