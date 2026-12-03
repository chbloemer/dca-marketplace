"""A rule set's index (WP-235): one line per rule id a skill declares, `<id> | <the rule>`, the skill's `applies_to:` at
its top — what the one review loads instead of the skill. The runner writes one per rule set into the story's brief
folder from the skill as the project installs it, a project's own skill as much as a published one; the marketplace
ships the same text beside each skill as `rules.md`, and `check-skills.py` refuses one that is stale or missing. A
finding cites a rule by the id the index lists and is kept; one citing a line of the index, the factory's own file, is
dropped."""

import importlib.util
import os
import shutil
import tempfile
import unittest

import support  # noqa: F401  the package on the path, the workflow loaded

from dca_factory.delivery.adapter.outgoing.files.journal_files import journal_events
from dca_factory.delivery.adapter.outgoing.files.review_report_files import (
    KEPT_FILE, ProjectAnchors, ReviewReportFiles)
from dca_factory.delivery.adapter.outgoing.files.rule_index import (
    INDEX_FILE, declared_rules, index_text, rule_set_indexes, skill_index)
from dca_factory.delivery.adapter.outgoing.files.signals import latest_signal
from dca_factory.delivery.adapter.outgoing.files.skill_rules import SKILL_FOLDERS
from dca_factory.delivery.application.delivery.sift_reviews import SiftReviewsCommand, SiftReviewsUseCase
from dca_factory.delivery.domain.model.review_report import AnchorStanding, Dropped

#: The marketplace root, where the pipeline sits in it — absent where the pipeline is installed alone.
MARKETPLACE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[".."] * 6))
CHECK_SKILLS = os.path.join(MARKETPLACE, "scripts", "check-skills.py")

TEAM = """---
name: team-conventions
applies_to: [domain, application]
description: x
---

# Team conventions

Why we write these down: a paragraph no review needs.

- {#team-conventions/money-is-a-value} **An amount is a `Money`**, never a number (`int cents` → finding), and
  carries its currency (the one the order names).
- Advice without an id — taste, never a finding.

| Check | Question | Fix |
|---|---|---|
| {#team-conventions/no-clock} T1 | Does code call the clock (`now()`) itself? | Inject the time. |

1. {#team-conventions/numbered} A numbered rule
   over two lines.
- [ ] {#team-conventions/checked} A checklist rule.
- {#clean-code/borrowed} Declared under another skill's name.

```
- {#team-conventions/example} inside a fence: an example of the form
```
"""
DIFF = """diff --git a/src/Order.java b/src/Order.java
new file mode 100644
--- /dev/null
+++ b/src/Order.java
@@ -0,0 +1,3 @@
+class Order {
+  int cents;
+}
"""


class RuleIndexCase(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.runs = os.path.join(self.root, ".dca-factory", "runs")

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def read(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def test_one_line_per_rule_its_words_without_examples_the_skills_parts_at_the_top(self):
        self.assertEqual(declared_rules(TEAM, "team-conventions"), [
            ("team-conventions/money-is-a-value", "An amount is a `Money`, never a number, and carries its currency "
                                                  "(the one the order names)."),
            ("team-conventions/no-clock", "T1 | Does code call the clock itself? | Inject the time."),
            ("team-conventions/numbered", "A numbered rule over two lines."),
            ("team-conventions/checked", "A checklist rule."),
        ])
        text = index_text("team-conventions", [("SKILL.md", TEAM), ("reference/more.md", "- {#team-conventions/more} "
                                                                                         "More.\n")])
        lines = text.splitlines()
        self.assertEqual(lines[0], "# team-conventions — rule index")
        self.assertIn("applies_to: [domain, application]", lines)
        self.assertIn("never edit it", text)
        self.assertLess(lines.index("## SKILL.md"), lines.index("## reference/more.md"))
        self.assertIn("team-conventions/more | More.", lines)
        self.assertNotIn("a paragraph no review needs", text)
        self.assertNotIn("Advice without an id", text)
        self.assertNotIn("{#", text)                    # the index declares nothing: the skill stays the one source
        self.assertIsNone(index_text("plain", [("SKILL.md", "---\nname: plain\n---\n\n- A rule without an id.\n")]))
        self.assertIn("applies_to: every part", index_text("x", [("SKILL.md", "- {#x/y} Z.\n")]))

    def test_a_projects_own_skill_gets_its_index_from_the_skill_as_installed(self):
        self.write(".claude/skills/team-conventions/SKILL.md", TEAM)
        self.write(".claude/skills/team-conventions/rules.md", "a stale copy is never read\n")
        self.write(".claude/skills/plain/SKILL.md", "---\nname: plain\n---\n\nNo rule ids.\n")
        found = rule_set_indexes(self.root, ["team-conventions", "plain", "absent"], SKILL_FOLDERS)
        self.assertEqual([(skill, folder) for skill, folder, _text in found],
                         [("team-conventions", ".claude/skills/team-conventions")])
        self.assertEqual(found[0][2], skill_index(os.path.join(self.root, ".claude/skills/team-conventions")))
        self.assertIn("team-conventions/money-is-a-value | ", found[0][2])

    def test_a_finding_citing_an_id_from_the_index_is_kept_and_one_citing_the_index_by_line_dropped(self):
        self.write(".claude/skills/team-conventions/SKILL.md", TEAM)
        self.write(".dca-factory/evidence/S-1/story.diff", DIFF)
        self.write("src/Order.java", "class Order {\n  int cents;\n}\n")
        profile = {"carrier.build": "team-conventions"}
        index = rule_set_indexes(self.root, ["team-conventions"], SKILL_FOLDERS)[0][2]
        path = ".dca-factory/evidence/S-1/brief/rules/team-conventions.md"
        self.write(path, index)
        number = next(n for n, line in enumerate(index.splitlines(), 1) if line.startswith("team-conventions/"))
        cited = index.splitlines()[number - 1].split(" | ", 1)[0]
        anchors = ProjectAnchors(self.root, profile)
        self.assertIs(anchors.resolve(f"rule:{cited}")[0], AnchorStanding.RESOLVES)
        standing, why = anchors.resolve(f"{path}:{number}")
        self.assertIs(standing, AnchorStanding.UNRESOLVED)
        self.assertIn("the factory's own file", why)
        block = "- place: src/Order.java:2\n  anchor: {anchor}\n  severity: must-fix\n  defect: an amount as a number\n"
        self.write(".dca-factory/runs/S-1/reviews/review.md", "## Findings\n\n" + block.format(anchor=f"rule:{cited}")
                   + block.replace("2\n", "1\n", 1).format(anchor=f"{path}:{number}"))
        SiftReviewsUseCase(ReviewReportFiles(self.root, self.runs, profile)).execute(SiftReviewsCommand("S-1"))
        kept = self.read(os.path.join(self.runs, "S-1", KEPT_FILE))
        self.assertIn(f"| team-conventions | src/Order.java:2 | must-fix | rule:{cited} |", kept)
        _head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual({fields["place"]: fields.get("dropped", "kept") for _n, fields in items},
                         {"src/Order.java:2": "kept", "src/Order.java:1": Dropped.UNRESOLVED.value})

    @unittest.skipUnless(os.path.isfile(CHECK_SKILLS), "the marketplace's check-skills sits beside the pipeline")
    def test_check_skills_refuses_a_stale_or_missing_index_and_every_shipped_one_is_as_generated(self):
        spec = importlib.util.spec_from_file_location("check_skills", CHECK_SKILLS)
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        folder = os.path.join(self.root, "plugins", "team", "skills", "team-conventions")
        self.write("plugins/team/skills/team-conventions/SKILL.md", TEAM)
        self.assertTrue(any("missing" in p for p in check.check_rule_indexes(self.root)))
        self.write(f"plugins/team/skills/team-conventions/{INDEX_FILE}", skill_index(folder))
        self.assertEqual(check.check_rule_indexes(self.root), [])
        self.write("plugins/team/skills/team-conventions/SKILL.md", TEAM.replace("never a number", "never a float"))
        self.assertTrue(any("stale" in p for p in check.check_rule_indexes(self.root)))
        self.assertEqual(check.check_rule_indexes(MARKETPLACE), [])


if __name__ == "__main__":
    unittest.main()
