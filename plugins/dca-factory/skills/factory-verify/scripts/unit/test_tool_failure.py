"""A tool process that ends in an error names why, as the tool said it (WP-243 row 56): a login without access is a
stop the person settles, and the runner's stop says so instead of only "exited non-zero"."""

import json
import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.tools.streams import stream_failure

#: Recorded 2026-12-05: the last line of a builder's stream whose login had lost access.
DENIED = {"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error",
          "api_error_status": 403, "num_turns": 68, "total_cost_usd": 1.71, "session_id": "s",
          "result": "Your organization has disabled Claude subscription access for Claude Code · Use an Anthropic API "
                    "key instead, or ask your admin to enable access"}
DONE = {"type": "result", "subtype": "success", "is_error": False, "result": "done", "session_id": "s"}


def stream(*events):
    path = os.path.join(tempfile.mkdtemp(), "builder.out")
    with open(path, "w", encoding="utf-8") as out:
        out.write("".join(json.dumps({"type": "system", "subtype": "init", "session_id": "s"}) + "\n"
                          for _ in range(1)))
        out.write("".join(json.dumps(event) + "\n" for event in events))
    return path


class AToolFailureNamesItsCause(unittest.TestCase):
    def test_claude_names_the_status_and_its_sentence(self):
        failed = stream_failure(stream(DENIED), "claude-json")
        self.assertEqual(403, failed["status"])
        self.assertIn("disabled Claude subscription access", failed["text"])

    def test_a_process_that_ended_well_names_none(self):
        self.assertIsNone(stream_failure(stream(DONE), "claude-json"))

    def test_no_output_names_none(self):
        self.assertIsNone(stream_failure(os.path.join(tempfile.mkdtemp(), "missing.out"), "claude-json"))


if __name__ == "__main__":
    unittest.main()
