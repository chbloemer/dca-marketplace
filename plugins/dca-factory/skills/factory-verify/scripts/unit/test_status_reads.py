"""The status reads a backlog in time linear in its stories (WP-243 #52): every story file is opened a fixed number of
times however many stories there are — a story is found by its folder, its id, through one index per command, never
by reading every other story's front matter —, and a stage's cost is the journal's usage line, never re-derived from
its raw output. A backlog of 271 stories took 10.7 s for one status: 84,000 front-matter reads and 1.3 GB of streams."""

import os
import time
import unittest
from unittest import mock

from support import project, write
from dca_factory.delivery.adapter.incoming.cli import cli_command
from dca_factory.sharedkernel.adapter.outgoing.platform import files as platform_files
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles

FINDINGS = """| # | Perspective | Where | Severity | Origin | Outcome | In plain words | Defect | Fix | Status | Target | Type |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | ddd | a:1 | minor | introduced |  |  | d | f | open | test | Duplication |
"""


def journal(session):
    """A story's journal as a runner of 0.222–0.246 wrote it: tidy resumed the builder's session."""
    return (f"2026-11-30T20:52:08Z\tstage-start\tbuilder\ttool=claude\tseq=1\n"
            f"2026-11-30T21:03:32Z\tusage\tbuilder\ttool=claude\tmodel=m\tinput=100\tcache_read=9000\tcache_write=200"
            f"\toutput=700\tcost=5.0000\tseconds=683\tseq=2\n"
            f"2026-11-30T21:04:50Z\tstage-start\ttidy\ttool=claude\tresumed={session}\tseq=3\n"
            f"2026-11-30T21:06:34Z\tusage\ttidy\ttool=claude\tmodel=m\tinput=110\tcache_read=11000\tcache_write=230"
            f"\toutput=780\tcost=5.8000\tseconds=104\tseq=4\n")


def backlog(p, count):
    """<count> stories over a few epics, each with its findings, its journal and its builder's raw output."""
    for n in range(count):
        story_id = f"S-{n}"
        path = p.story(story_id, epic=f"e-{n % 7}", status="delivered" if n % 2 else "approved")
        write(os.path.join(os.path.dirname(path), "findings.md"), FINDINGS)
        evidence = profiles.evidence_dir(p.runs, story_id)
        write(os.path.join(evidence, "journal.tsv"), journal(f"s-{n}"))
        write(os.path.join(evidence, "builder.205208.out"), '{"type": "system", "session_id": "s-%d"}\n' % n)


def status(p):
    return cli_command.status_model(p.root, p.epics, p.runs)


class StatusReads(unittest.TestCase):

    def opened_by_status(self, count):
        """{path: times opened} through the platform boundary while one status is taken over <count> stories."""
        with project() as p:
            backlog(p, count)
            opened = {}
            real = open

            def watched(path, *args, **kwargs):
                key = os.path.realpath(str(path))
                opened[key] = opened.get(key, 0) + 1
                return real(path, *args, **kwargs)
            with mock.patch.object(platform_files, "open", watched, create=True):
                model = status(p)
            self.assertEqual(count, len(model["rows"]))
            stories = {os.path.realpath(os.path.join(p.epics, f"e-{n % 7}", f"S-{n}", "story.md")) for n in range(count)}
            return opened, stories

    def test_every_story_file_is_opened_a_fixed_number_of_times_however_many_stories(self):
        few, few_stories = self.opened_by_status(10)
        many, many_stories = self.opened_by_status(60)
        most_few = max(few.get(path, 0) for path in few_stories)
        most_many = max(many.get(path, 0) for path in many_stories)
        # the same few reads of a story (its backlog row, its kind, its records' story) at 10 stories as at 60
        self.assertEqual(most_few, most_many, f"{most_few} opens of a story file at 10 stories, {most_many} at 60")
        self.assertLessEqual(most_many, 8)

    def test_no_raw_output_is_read_for_a_stages_cost(self):
        opened, _stories = self.opened_by_status(12)
        self.assertEqual([], [path for path in opened if path.endswith(".out")])

    def test_a_status_over_400_stories_takes_well_under_three_seconds(self):
        """A generated backlog of 400 stories: about 0.4 s where a story is found by its folder and a cost read from the
        journal, 9 s where every lookup read every story and every cost its raw output."""
        with project() as p:
            backlog(p, 400)
            status(p)                                       # warm: the imports, the workflow, the caches of the OS
            start = time.perf_counter()
            status(p)
            spent = time.perf_counter() - start
        self.assertLess(spent, 3.0, f"{spent:.2f} s for one status over 400 stories")


if __name__ == "__main__":
    unittest.main()
