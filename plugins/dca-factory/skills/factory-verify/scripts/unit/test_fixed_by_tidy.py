"""Review before tidy: a finding tidy fixed in its own change is kept beside the story as `fixed-by-tidy` — counted for
the lessons, never open; the open ones reach the file through the judge's confirmed defects."""

import os
import tempfile
import unittest

from support import write

from dca_factory.delivery.adapter.outgoing.files.findings_files import (finding_records, findings_rows,
                                                                       record_findings)

JUDGE = """# Judge

## Verdict
verdict: pass

## Confirmed defects
| Perspective | File:line | Severity | In plain words | Defect | Fix |
|---|---|---|---|---|---|
| ddd | `src/A.java:3` | minor | a name says too little | vague name | rename |
"""

TIDY = """brief: 000000000000

# Tidy

## Moves

## Review findings
| Perspective | File:line | Severity | Defect | Status | Reason | Target | Type | Qualifier |
|---|---|---|---|---|---|---|---|---|
| clean-code | `src/B.java:9` | minor | a copied helper | fixed-by-tidy | extracted | test | duplication | extraneous |
| ddd | `src/A.java:3` | minor | vague name | open | the name is in a test the test stage wrote | | | |
"""


class FixedByTidyTest(unittest.TestCase):

    def test_a_row_tidy_fixed_is_kept_counted_and_never_open(self):
        with tempfile.TemporaryDirectory() as root:
            story = os.path.join(root, "product", "epics", "e", "S-1", "story.md")
            write(story, "---\nid: S-1\nepic: e\n---\n# S-1\n")
            runs = os.path.join(root, "runs")
            write(os.path.join(runs, "S-1", "judge.md"), JUDGE)
            write(os.path.join(runs, "S-1", "tidy.md"), TIDY)
            added, still_open = record_findings(story, "S-1", {"epic": "e"}, runs)
            rows = findings_rows(os.path.join(os.path.dirname(story), "findings.md"))
            records = finding_records(os.path.join(root, "product", "epics"))
        self.assertEqual((added, still_open), (2, 1))
        self.assertEqual([r.status for r in rows], ["open", "fixed-by-tidy"])
        self.assertEqual(("test", "duplication", "extraneous"), (rows[1].target, rows[1].kind, rows[1].qualifier))
        self.assertEqual(["S-1#1"], [r["row"] for r in records])


if __name__ == "__main__":
    unittest.main()
