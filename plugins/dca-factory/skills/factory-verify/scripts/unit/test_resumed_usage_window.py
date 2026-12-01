"""A usage window is the stage's, not the session's (WP-243 #43): a stage that resumed a session began where the earlier
stages of that session ended. Its usage equals the session's usage minus the earlier stage's — read from the session
log after the stage's start where the log is here, else as the difference; the cost always as the difference. An old
journal line, written with the session's figures, is corrected on reading; a line the runner wrote as the stage's
share is counted once. Such lines stand only in journals a runner wrote while it resumed the builder's session for
tidy; every stage starts a session of its own now (WP-243 #48), and those journals are still read."""

import json
import os
import tempfile
import unittest
from unittest import mock

import support  # noqa: F401 — puts the package on the path
from dca_factory.delivery.adapter.outgoing.files import status_facts, usage_files

SESSION = "s-1"
BUILDER = ("2026-11-30T20:52:08Z\tstage-start\tbuilder\ttool=claude\tseq=1\n"
           "2026-11-30T21:03:32Z\tusage\tbuilder\ttool=claude\tmodel=m\tinput=100\tcache_read=9000\tcache_write=200"
           "\toutput=700\tcost=5.0000\tseconds=683\tseq=2\n")
REVIEW = ("2026-11-30T21:03:32Z\tstage-start\treview:ddd\ttool=claude\tseq=3\n"
          "2026-11-30T21:04:50Z\tusage\treview:ddd\ttool=claude\tmodel=m\tinput=5\tcache_read=50\tcache_write=5"
          "\toutput=8\tcost=0.5000\tseconds=78\tseq=4\n")
TIDY_START = f"2026-11-30T21:04:50Z\tstage-start\ttidy\ttool=claude\tresumed={SESSION}\tseq=5\n"
#: what the tool reported for tidy: the whole session from its start
TIDY_SESSION = ("2026-11-30T21:06:34Z\tusage\ttidy\ttool=claude\tmodel=m\tinput=110\tcache_read=11000\tcache_write=230"
                "\toutput=780\tcost=5.8000\tseconds=104\tseq=6\n")
TIDY_SHARE = {"input": 10, "cache_read": 2000, "cache_write": 30, "output": 80}


class ResumedUsageWindow(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.home = tempfile.mkdtemp()                       # a tool home with no session log in it
        self.evidence = os.path.join(self.root, "runs", "S-1")
        os.makedirs(self.evidence)
        with open(os.path.join(self.evidence, "builder.205208.out"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"type": "system", "subtype": "init", "session_id": SESSION}) + "\n")
        self.env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.home})
        self.env.start()
        self.addCleanup(self.env.stop)

    def journal(self, text):
        path = os.path.join(self.evidence, "journal.tsv")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def usage(self, text):
        path = self.journal(text)
        with mock.patch.object(usage_files, "journal_in", lambda folder: path), \
                mock.patch.object(usage_files, "evidence_dir", lambda runs, story: self.evidence):
            return usage_files.journal_usage("runs", "S-1")

    def facts(self, text):
        path = self.journal(text)
        with mock.patch.object(status_facts, "journal_in", lambda folder: path), \
                mock.patch.object(status_facts, "evidence_dir", lambda runs, story: self.evidence):
            return status_facts.story_facts(self.root, "runs", "S-1", front={})["stages"]

    def test_a_resumed_stage_counts_the_session_minus_the_earlier_stage(self):
        used = self.usage(BUILDER + REVIEW + TIDY_START + TIDY_SESSION)
        self.assertEqual(TIDY_SHARE, {k: used["tidy"][k] for k in TIDY_SHARE})
        self.assertAlmostEqual(0.8, used["tidy"]["cost"])
        # the session's usage is the sum of its stages' — nothing counted twice; a stage of another session untouched
        self.assertEqual(11000, used["builder"]["cache_read"] + used["tidy"]["cache_read"])
        self.assertEqual(50, used["review:ddd"]["cache_read"])

    def test_every_reader_reads_the_stage_share(self):
        stages = self.facts(BUILDER + REVIEW + TIDY_START + TIDY_SESSION)
        self.assertEqual(TIDY_SHARE, {k: stages["tidy"][k] for k in TIDY_SHARE})
        self.assertAlmostEqual(0.8, stages["tidy"]["cost"])

    def test_the_session_log_after_the_resume_point_is_the_share_where_it_is_here(self):
        folder = os.path.join(self.home, "projects", "p")
        os.makedirs(folder)
        entry = lambda at, key, read: json.dumps({"timestamp": at, "message": {
            "id": key, "model": "m", "usage": {"input_tokens": 1, "cache_read_input_tokens": read,
                                               "cache_creation_input_tokens": 0, "output_tokens": 2}}})
        with open(os.path.join(folder, f"{SESSION}.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(entry("2026-11-30T21:00:00Z", "a", 9000) + "\n" + entry("2026-11-30T21:05:00Z", "b", 1900) + "\n")
        used = self.usage(BUILDER + TIDY_START + TIDY_SESSION)
        self.assertEqual(1900, used["tidy"]["cache_read"])
        self.assertAlmostEqual(0.8, used["tidy"]["cost"])

    def test_a_line_written_as_the_stage_share_is_counted_once(self):
        written = usage_files.stage_usage_lines(self.evidence, (BUILDER + TIDY_START + TIDY_SESSION).splitlines())
        self.assertIn(usage_files.STAGE_SHARE, written[-1])
        again = usage_files.stage_usage_lines(self.evidence, written)
        self.assertEqual(written, again)

    def test_a_tool_that_reports_the_process_alone_is_left_as_it_reported(self):
        text = (BUILDER + TIDY_START + TIDY_SESSION).replace("tool=claude", "tool=opencode")
        self.assertEqual(11000, self.usage(text)["tidy"]["cache_read"])


if __name__ == "__main__":
    unittest.main()
