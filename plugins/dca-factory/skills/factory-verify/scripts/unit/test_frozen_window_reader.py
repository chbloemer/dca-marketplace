"""A session window frozen into the journal is keyed by the window and the reading that read it (WP-243 #29): a newer
reading reads it again while its log is here and is the one counted; the same reading leaves it alone; a window whose
log is gone keeps the numbers it was frozen with."""

import os
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.files import usage_files, windows

WINDOW = "2026-11-01T10:00:00.000Z/2026-11-01T10:05:00Z"
PENDING = f"2026-11-01T10:05:00Z\tusage\tbuild\ttool=claude\twindow={WINDOW}\tsession=claude:abc\tseq=1\n"
FROZEN = (f"2026-11-01T10:05:00Z\tusage\tbuild\ttool=claude\tmodel=m\tinput=10\tcache_read=0\tcache_write=0\toutput=1"
          f"\twindow={WINDOW}\tseq=2\n")


class FrozenWindowReader(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.journal = os.path.join(self.folder, "windows.tsv")   # not a story journal: appended in place
        with open(self.journal, "w", encoding="utf-8") as handle:
            handle.write(PENDING + FROZEN)

    def freeze(self, reader, read):
        with mock.patch.object(windows, "USAGE_READER", reader), \
                mock.patch.object(windows, "resolve_window", lambda fields: read), \
                mock.patch.object(windows, "window_logs", lambda fields: ["log"] if read else []):
            windows.freeze_windows(self.journal)
        with open(self.journal, encoding="utf-8") as handle:
            return handle.read().splitlines()

    def counted(self, reader):
        with mock.patch.object(usage_files, "journal_in", lambda folder: self.journal), \
                mock.patch.object(usage_files, "USAGE_READER", reader):
            return usage_files.journal_usage("runs", "S-1", resolve=False)["build"]["input"]

    def test_the_same_reading_leaves_a_frozen_window_alone(self):
        self.assertEqual(2, len(self.freeze(1, {"model": "m", "input": 99, "cache_read": 0, "cache_write": 0,
                                                "output": 1})))

    def test_a_newer_reading_reads_the_window_again_and_is_counted(self):
        lines = self.freeze(2, {"model": "m", "input": 99, "cache_read": 0, "cache_write": 0, "output": 1})
        self.assertEqual(3, len(lines))
        self.assertIn("reader=2", lines[-1])
        self.assertEqual(99, self.counted(2))

    def test_a_window_whose_log_is_gone_keeps_its_frozen_numbers(self):
        self.assertEqual(2, len(self.freeze(2, None)))
        self.assertEqual(10, self.counted(2))


if __name__ == "__main__":
    unittest.main()
