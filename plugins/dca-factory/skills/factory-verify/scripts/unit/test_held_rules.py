"""The review checks only rules no machine checks (WP-235). A rule a check this project runs holds in full is left out of
its rule set's index — counted at the top — and a finding citing it is dropped as `held-by-check`; a rule a check could
hold, or one held by checks this project does not run, stays and is marked `(checkable: …)`. Which check holds a rule is
the holders' own data: the factory's `workflow/holders.md` (its gate checks, run on every story) and a `holders.md`
beside the skill that carries a rule suite (its rules run where the project's selection runs them — read where the
profile's `ruleSets:`, `rulesOff:` and `experimentalRules:` say). Where the factory cannot tell, the rule stays."""

import importlib.util
import os
import shutil
import tempfile
import unittest

import support  # noqa: F401  the package on the path, the workflow loaded

from dca_factory.delivery.adapter.outgoing.files.holder_tables import (
    FACTORY_HOLDERS, holder_tables, project_holding, read_table)
from dca_factory.delivery.adapter.outgoing.files.journal_files import journal_events
from dca_factory.delivery.adapter.outgoing.files.review_report_files import (
    KEPT_FILE, ProjectAnchors, ReviewReportFiles)
from dca_factory.delivery.adapter.outgoing.files.rule_index import rule_set_indexes, skill_index
from dca_factory.delivery.adapter.outgoing.files.signals import latest_signal
from dca_factory.delivery.adapter.outgoing.files.skill_rules import SKILL_FOLDERS
from dca_factory.delivery.application.delivery.sift_reviews import SiftReviewsCommand, SiftReviewsUseCase
from dca_factory.delivery.domain.model.held_rule import HolderRow, holding_of
from dca_factory.delivery.domain.model.review_report import AnchorStanding, Dropped
from dca_factory.delivery.domain.model.story_words import Detail

MARKETPLACE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[".."] * 6))
CHECK_SKILLS = os.path.join(MARKETPLACE, "scripts", "check-skills.py")

#: A rule set whose rules the factory's own table names: one held by gate checks, one a check could hold.
TESTING = """---
name: testing
applies_to: [tests]
description: x
---

- {#testing/seen-red} A test is seen red before the code exists.
- {#testing/no-sleep} No test sleeps.
- {#testing/existing-helper} A test reuses the helper that exists.
"""
#: A project's own rule set, and the table of the project's rule suite beside the skill that carries the suite.
TEAM = """---
name: team-rules
applies_to: [domain]
description: x
---

- {#team-rules/values-immutable} A value never changes.
- {#team-rules/typed-id} An id has its own type.
- {#team-rules/no-cross-import} A context imports no other context.
- {#team-rules/good-names} Names say what they hold.
"""
SUITE = """---
runs_with: architecture
---

# Review rules the suite holds

## Rules

| rule | held by | how a check could hold it |
|---|---|---|
| `rule:team-rules/values-immutable` | ARCH-VAL-001, ARCH-VAL-002 | |
| `rule:team-rules/typed-id` | ARCH-ID-001 | |
| `rule:team-rules/no-cross-import` | ARCH-CTX-001 | |
| `rule:team-rules/good-names` | | a name lint over the domain |

## Holders

| holder | set | maturity |
|---|---|---|
| ARCH-VAL-001 | tactical | released |
| ARCH-VAL-002 | tactical | released |
| ARCH-ID-001 | tactical | experimental |
| ARCH-CTX-001 | strategic | released |
"""
SELECTION = "sets = tactical, hexagonal\n# off = ARCH-VAL-002\n"
PROFILE = {
    "carrier.test": "testing", "carrier.build": "team-rules", "architecture": "./check-architecture",
    "ruleSets": "**/rules.properties :: ^\\s*sets\\s*=\\s*(.+?)\\s*$",
    "rulesOff": "**/rules.properties :: ^\\s*(?:off|warn)\\s*=\\s*(.+?)\\s*$",
    "experimentalRules": "**/rules.properties :: ^\\s*experimental\\s*=\\s*(\\S+)",
}
DIFF = """diff --git a/src/Order.java b/src/Order.java
new file mode 100644
--- /dev/null
+++ b/src/Order.java
@@ -0,0 +1,3 @@
+class Order {
+  int cents;
+}
"""


class HeldRulesCase(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.runs = os.path.join(self.root, ".dca-factory", "runs")
        self.write(".claude/skills/testing/SKILL.md", TESTING)
        self.write(".claude/skills/team-rules/SKILL.md", TEAM)
        self.write(".claude/skills/team-suite/SKILL.md", "---\nname: team-suite\ndescription: x\n---\n\nThe suite.\n")
        self.write(".claude/skills/team-suite/holders.md", SUITE)
        self.write("config/rules.properties", SELECTION)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def read(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def index(self, skill, profile=None):
        holding = project_holding(self.root, PROFILE if profile is None else profile)
        return rule_set_indexes(self.root, [skill], SKILL_FOLDERS, holding)[0][2]

    def test_a_rule_a_check_this_project_runs_holds_is_left_out_of_the_index_and_counted(self):
        testing = self.index("testing")
        self.assertNotIn("testing/seen-red |", testing)
        self.assertIn("1 rules held by checks this project runs — not reviewed: testing/seen-red", testing)
        team = self.index("team-rules")
        self.assertNotIn("team-rules/values-immutable |", team)
        self.assertIn("not reviewed: team-rules/values-immutable", team)
        # the shipped index knows no project and leaves nothing out
        shipped = skill_index(os.path.join(self.root, ".claude/skills/testing"), "testing")
        self.assertIn("testing/seen-red | ", shipped)
        self.assertNotIn("not reviewed", shipped)

    def test_a_rule_held_by_a_check_the_project_does_not_run_stays_and_is_marked(self):
        team = self.index("team-rules")
        # experimental without the project's opt-in: the suite does not run it
        self.assertIn("team-rules/typed-id | An id has its own type. (checkable: held by ARCH-ID-001 — ARCH-ID-001 "
                      "not run in this project)", team)
        # its set is not selected
        self.assertIn("team-rules/no-cross-import | ", team)
        self.write("config/rules.properties", SELECTION + "experimental = true\nsets = tactical, strategic\n")
        team = self.index("team-rules")
        self.assertNotIn("team-rules/typed-id |", team)
        self.assertIn("team-rules/no-cross-import | ", team)      # the first `sets` line is the selection
        self.write("config/rules.properties", "experimental = true\noff = ARCH-VAL-002\n")
        team = self.index("team-rules")                              # every set, one holder switched off
        self.assertIn("team-rules/values-immutable | ", team)
        self.assertNotIn("team-rules/no-cross-import |", team)
        self.assertIn("2 rules held by checks this project runs — not reviewed: team-rules/typed-id, "
                      "team-rules/no-cross-import", team)

    def test_where_the_factory_cannot_tell_the_rule_stays(self):
        for missing in ("architecture", "ruleSets", "rulesOff"):
            profile = {key: value for key, value in PROFILE.items() if key != missing}
            self.assertIn("team-rules/values-immutable | ", self.index("team-rules", profile), missing)
        os.remove(os.path.join(self.root, "config/rules.properties"))
        self.assertIn("team-rules/values-immutable | ", self.index("team-rules"))
        # the gate's checks hold on every project
        self.assertNotIn("testing/seen-red |", self.index("testing", {"carrier.test": "testing"}))

    def test_a_rule_a_check_could_hold_is_marked_with_how_and_judgement_is_plain(self):
        testing = self.index("testing")
        self.assertRegex(testing, r"testing/no-sleep \| No test sleeps\. \(checkable: [^)]+\)")
        self.assertIn("testing/existing-helper | A test reuses the helper that exists.\n", testing)
        self.assertIn("team-rules/good-names | Names say what they hold. (checkable: a name lint over the domain)",
                      self.index("team-rules"))

    def test_a_finding_citing_a_held_rule_is_dropped_as_held_by_check(self):
        anchors = ProjectAnchors(self.root, PROFILE)
        standing, why = anchors.resolve("rule:team-rules/values-immutable")
        self.assertIs(standing, AnchorStanding.HELD)
        self.assertIn("ARCH-VAL-001, ARCH-VAL-002", why)
        self.assertIs(anchors.resolve("rule:team-rules/typed-id")[0], AnchorStanding.RESOLVES)
        self.write(".dca-factory/evidence/S-1/story.diff", DIFF)
        self.write("src/Order.java", "class Order {\n  int cents;\n}\n")
        block = "- place: src/Order.java:{line}\n  anchor: {anchor}\n  severity: must-fix\n  defect: a mutable value\n"
        self.write(".dca-factory/runs/S-1/reviews/review.md", "## Findings\n\n"
                   + block.format(line=1, anchor="rule:team-rules/values-immutable")
                   + block.format(line=2, anchor="rule:team-rules/typed-id")
                   + block.format(line=3, anchor="rule:testing/seen-red"))
        findings = SiftReviewsUseCase(ReviewReportFiles(self.root, self.runs, PROFILE)).execute(
            SiftReviewsCommand("S-1"))
        kept = self.read(os.path.join(self.runs, "S-1", KEPT_FILE))
        self.assertIn("rule:team-rules/typed-id", kept)
        self.assertNotIn("values-immutable", kept)
        _head, items = latest_signal(journal_events(self.runs, "S-1"), "reviews", "review")
        self.assertEqual({fields["place"]: fields.get("dropped", "kept") for _n, fields in items},
                         {"src/Order.java:1": Dropped.HELD_BY_CHECK.value, "src/Order.java:2": "kept",
                          "src/Order.java:3": Dropped.HELD_BY_CHECK.value})
        said = " ".join(str(f) for f in findings)
        self.assertIn("the check is its judge (held by ARCH-VAL-001, ARCH-VAL-002)", said)

    def test_the_holding_of_rows_held_needs_every_holder_and_a_held_row_wins(self):
        rows = [HolderRow(Detail("a/one"), (Detail("X-1"), Detail("X-2"))),
                HolderRow(Detail("a/two"), (), Detail("a lint")),
                HolderRow(Detail("a/two"), (Detail("X-1"),)),
                HolderRow(Detail("a/three"), ())]
        holding = holding_of(rows, {Detail("X-1")})
        self.assertEqual(holding.holders_of(Detail("a/one")), ())
        self.assertIn("X-2 not run in this project", holding.how_of(Detail("a/one")).value)
        self.assertEqual(holding.holders_of(Detail("a/two")), (Detail("X-1"),))
        self.assertEqual(holding.how_of(Detail("a/two")), Detail(""))
        self.assertEqual((holding.holders_of(Detail("a/three")), holding.how_of(Detail("a/three"))), ((), Detail("")))

    def test_the_tables_reach_the_project_the_factorys_and_each_installed_skills(self):
        paths = [path for path, _table in holder_tables(self.root)]
        self.assertEqual(paths[0], FACTORY_HOLDERS)
        self.assertTrue(paths[1].endswith(os.path.join("team-suite", "holders.md")))
        table = read_table(SUITE)
        self.assertEqual(table.runs_with, "architecture")
        self.assertEqual(len(table.rows), 4)
        self.assertEqual(table.holders["ARCH-ID-001"], ("tactical", "experimental"))

    @unittest.skipUnless(os.path.isfile(CHECK_SKILLS), "the marketplace's check-skills sits beside the pipeline")
    def test_check_skills_names_a_holder_or_a_rule_that_does_not_exist(self):
        spec = importlib.util.spec_from_file_location("check_skills", CHECK_SKILLS)
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        self.assertEqual(check.holder_self_test(), [])
        problems, _notes = check.check_holder_tables(MARKETPLACE)
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
