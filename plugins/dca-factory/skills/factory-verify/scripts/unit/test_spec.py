"""The living spec (WP-98): a story's criteria as entries, the spec file read and written, the delta derived and
checked, the merge by key."""

import io
import contextlib
import os
import unittest

from support import project, write
from dca_factory.delivery.adapter.incoming.cli import cli_command as cli
from dca_factory.delivery.adapter.outgoing.files import migrations
from dca_factory.spec import api as spec
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles
from dca_factory.sharedkernel.adapter.outgoing.markdown import front_matter as markdown

STORY = """---
id: S-1
context: Widgets
status: approved
---
# S-1

## Acceptance criteria

### Rule: A widget is shown with its name

#### shows-the-name (happy path)
- Given a widget "Cog"
- When the page opens
- Then "Cog" is shown

- lists-in-order: the widgets are listed by name,
  the first one at the top.

## Assumptions
- open: none
"""


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class Entries(unittest.TestCase):

    def test_both_forms_are_read_with_their_rule_and_without_the_happy_path_mark(self):
        found = spec.story_entries(markdown.split_front(STORY)[1])
        self.assertEqual([(e["key"], e["rule"], e["form"]) for e in found],
                         [("shows-the-name", "A widget is shown with its name", "scenario"),
                          ("lists-in-order", "A widget is shown with its name", "line")])
        self.assertEqual(found[0]["lines"][0], "#### shows-the-name")
        self.assertEqual(found[1]["lines"], ["- lists-in-order: the widgets are listed by name,",
                                             "  the first one at the top."])

    def test_the_spec_file_reads_back_as_written(self):
        entries = spec.story_entries(markdown.split_front(STORY)[1])
        entries[0]["tests"] = ["a.WidgetTest#showsTheName"]
        text = spec.render_spec([], entries, "Widgets")
        preamble, back = spec.parse_spec(text)
        self.assertEqual(spec.render_spec(preamble, back, "ignored"), text)
        self.assertEqual(back[0]["tests"], ["a.WidgetTest#showsTheName"])
        self.assertIn("### Rule: A widget is shown with its name\n\n#### shows-the-name\n", text)

    def test_criteria_without_a_rule_stand_before_the_first_rule(self):
        lone = spec.entry("plain", None, "line", ["- plain: it holds"])
        ruled = spec.entry("ruled", "R", "line", ["- ruled: it holds"])
        text = spec.render_spec([], [ruled, lone], "C")
        self.assertLess(text.index("- plain:"), text.index("### Rule: R"))


class Delta(unittest.TestCase):

    def setUp(self):
        self.held = [spec.entry("a", "R", "line", ["- a: one"], ["x.T#a"]),
                     spec.entry("b", "R", "line", ["- b: two"], ["x.T#b"])]

    def test_new_held_and_changed_keys_are_derived(self):
        story = [spec.entry("a", "R", "line", ["- a: one"]), spec.entry("b", "R", "line", ["- b: TWO"]),
                 spec.entry("c", "R", "line", ["- c: three"])]
        self.assertEqual(spec.derived(story, self.held), {"a": "holds", "b": "changes", "c": "adds"})
        self.assertEqual(spec.touches(story, self.held, spec.read_delta("")), ["b"])

    def test_the_skeletons_placement_is_the_one_the_check_holds(self):
        held = [dict(self.held[0], feature="listing"), dict(self.held[1], feature=None)]
        story = [spec.entry("a", "R", "line", ["- a: one"]), spec.entry("c", "R", "line", ["- c: three"])]
        lines = spec.placement_lines(story, held, "detail", {"listing"})
        self.assertEqual(lines, ["- adds feature detail", "- moves a: listing → detail"])
        delta = spec.read_delta("## Spec delta\n" + "\n".join(lines) + "\n")
        self.assertEqual(spec.placement_problems(story, held, delta, "detail", {"listing"}), [])
        self.assertEqual(spec.placement_lines([], held, "detail", {"listing"}), [])

    def test_a_delta_that_disagrees_is_named(self):
        story = [spec.entry("a", "S", "line", ["- a: one"])]
        delta = spec.read_delta('## Spec delta\n- adds a\n- removes zzz\n- rule "Q" → "S"\n')
        problems = spec.delta_problems(story, self.held, delta)
        self.assertTrue(any("`adds a`" in p for p in problems), problems)
        self.assertTrue(any("removes zzz" in p for p in problems), problems)
        self.assertTrue(any('rule "Q" — the spec has no such rule' in p for p in problems), problems)
        fine = spec.read_delta('## Spec delta\n- changes a\n- removes b: gone\n- rule "R" -> "S"\n')
        self.assertEqual(spec.delta_problems(story, self.held, fine), [])

    def test_a_renamed_rule_takes_the_criteria_it_holds_along_without_the_story_carrying_them(self):
        # #164: a story that rewords a rule and adds one criterion under it — the held ones follow the new text
        story = [spec.entry("c", "S", "line", ["- c: three"])]
        delta = spec.read_delta('## Spec delta\n- adds c\n- holds a\n- holds b\n- rule "R" → "S"\n')
        self.assertEqual(spec.delta_problems(story, self.held, delta), [])
        merged = spec.merge(self.held, story, delta, {"c": ["x.T#c"]})
        self.assertEqual([(e["key"], e["rule"], e["tests"]) for e in merged],
                         [("a", "S", ["x.T#a"]), ("b", "S", ["x.T#b"]), ("c", "S", ["x.T#c"])])
        self.assertEqual(spec.renamed_rules(story, self.held, delta), {"R": ["a", "b"]})
        without = spec.read_delta('## Spec delta\n- adds c\n- holds a\n')
        self.assertTrue(any("`holds a` — the story has no criterion" in p
                            for p in spec.delta_problems(story, self.held, without)))

    def test_a_rule_the_changed_expectations_reword_needs_its_rename(self):
        # #164: the .NET plan of the same story left the rename out; the story's own words said it
        story = [spec.entry("c", "S", "line", ["- c: three"])]
        changed = ['- The rule "R" reads \u201cS\u201d.']
        bare = spec.read_delta('## Spec delta\n- adds c\n')
        problems = spec.rule_problems(changed, story, self.held, bare)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn('names the rule "R"', problems[0])
        self.assertIn("(a, b follow it)", problems[0])
        renamed = spec.read_delta('## Spec delta\n- adds c\n- rule "R" → "S"\n')
        self.assertEqual(spec.rule_problems(changed, story, self.held, renamed), [])
        emptied = spec.read_delta('## Spec delta\n- adds c\n- removes a: x\n- removes b: y\n')
        self.assertEqual(spec.rule_problems(changed, story, self.held, emptied), [])
        still = [spec.entry("c", "R", "line", ["- c: three"])]
        self.assertEqual(spec.rule_problems(changed, still, self.held, bare), [])

    def test_the_merge_replaces_moves_removes_and_renames_and_keeps_a_held_test(self):
        story = [spec.entry("a", "R2", "line", ["- a: one"]), spec.entry("c", None, "line", ["- c: new"])]
        delta = spec.read_delta('## Spec delta\n- removes b\n- rule "R" → "R2"\n')
        merged = spec.merge(self.held, story, delta, {"c": ["x.T#c"]})
        self.assertEqual([(e["key"], e["rule"], e["tests"]) for e in merged],
                         [("a", "R2", ["x.T#a"]), ("c", None, ["x.T#c"])])

    def test_a_rules_criteria_follow_the_order_the_delivering_story_lists_them_held_keys_included(self):
        # #136: one criterion delivered first, the rest by a later story — the spec holds the later story's order,
        # the same as where all came at once
        first = spec.merge([], [spec.entry("b", "R", "line", ["- b: two"])], spec.read_delta(""), {})
        story = [spec.entry("a", "R", "line", ["- a: one"]), spec.entry("b", "R", "line", ["- b: two"]),
                 spec.entry("c", "R", "line", ["- c: three"])]
        later = spec.merge(first, story, spec.read_delta(""), {})
        at_once = spec.merge([], story, spec.read_delta(""), {})
        self.assertEqual([e["key"] for e in later], ["a", "b", "c"])
        self.assertEqual(spec.render_spec([], later, "C"), spec.render_spec([], at_once, "C"))

    def test_the_storys_criteria_stand_together_where_the_first_of_them_stood(self):
        held = [spec.entry(k, "R", "line", [f"- {k}: {k}"]) for k in ("x", "b", "y")] \
            + [spec.entry("s", "S", "line", ["- s: s"])]
        story = [spec.entry("a", "R", "line", ["- a: a"]), spec.entry("b", "R", "line", ["- b: b"])]
        self.assertEqual([e["key"] for e in spec.merge(held, story, spec.read_delta(""), {})],
                         ["x", "a", "b", "y", "s"])
        alone = [spec.entry("y", "R", "line", ["- y: Y"])]          # one changed criterion keeps its place
        self.assertEqual([e["key"] for e in spec.merge(held, alone, spec.read_delta(""), {})], ["x", "b", "y", "s"])
        fresh = [spec.entry("n", "R", "line", ["- n: n"])]           # a new one goes to its rule's end
        self.assertEqual([e["key"] for e in spec.merge(held, fresh, spec.read_delta(""), {})],
                         ["x", "b", "y", "n", "s"])

    def test_a_context_names_its_folder(self):
        self.assertEqual(spec.context_folder("Product Catalog"), "product-catalog")


class TaskMoves(unittest.TestCase):
    """A task's delta only moves criteria between its context's features, word for word."""

    def setUp(self):
        self.held = [dict(spec.entry("a", "R", "line", ["- a: one"], ["x.T#a"]), feature=""),
                     dict(spec.entry("b", "R", "line", ["- b: two"], ["x.T#b"]), feature="listing"),
                     dict(spec.entry("c", "S", "line", ["- c: three"]), feature="listing")]

    def test_moves_and_a_new_feature_hold(self):
        plan = "## Spec delta\n- adds feature detail\n- moves a: context → listing\n- moves b: listing → detail\n"
        self.assertEqual(spec.task_delta_problems(plan, self.held, {"listing"}), [])
        self.assertEqual(spec.task_delta_lines("## Spec delta\n\n## Files\n"), [])

    def test_anything_but_a_move_is_refused(self):
        plan = ('## Spec delta\n- adds z\n- changes a\n- removes c: gone\n- rule "R" → "Q"\n'
                '- regroups everything\n')
        problems = spec.task_delta_problems(plan, self.held, {"listing"})
        for said in ("`adds z` — a task only moves", "`changes a` — a task only moves", "`removes c` — a task only",
                     'rule "R" — a task only moves', "`- regroups everything` — a task's delta only moves"):
            self.assertTrue(any(said in p for p in problems), (said, problems))

    def test_a_move_names_where_the_criterion_stands_and_a_feature_that_is_there(self):
        plan = ("## Spec delta\n- moves a: listing → context\n- moves b: listing → detail\n- moves q: context → listing\n"
                "- moves c: listing → listing\n- adds feature listing\n- adds feature other\n")
        problems = " | ".join(spec.task_delta_problems(plan, self.held, {"listing"}))
        for said in ("`moves a: listing → context` — it stands under context",
                     "the context has no feature `detail`: `adds feature detail`", "the spec has no `q`",
                     "it stays where it stands", "`adds feature listing` — the context has it already",
                     "`adds feature other` — no criterion moves there"):
            self.assertIn(said, problems)

    def test_the_regrouped_context_carries_each_criterion_word_for_word_with_its_test(self):
        delta = spec.read_delta("## Spec delta\n- adds feature detail\n- moves b: listing → detail\n"
                                "- moves c: listing → context\n")
        merged = spec.regroup_context(self.held, delta)
        self.assertEqual(merged["listing"], [])
        self.assertEqual([(e["key"], e["rule"], e["lines"], e["tests"]) for e in merged["detail"]],
                         [("b", "R", ["- b: two"], ["x.T#b"])])
        self.assertEqual([(e["key"], e["rule"]) for e in merged[""]], [("a", "R"), ("c", "S")])


class HandAndMigration(unittest.TestCase):

    def quiet(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            return args[0](*args[1:]), out.getvalue()

    def test_a_hand_delivery_merges_its_new_criteria_without_a_test_line_and_refuses_a_change(self):
        with project() as p:
            profiles.set_places({})
            p.story("S-1", text=STORY)
            code, said = self.quiet(cli.deliver_by_hand, p.root, p.runs, p.epics, "S-1", "ana")
            self.assertEqual(code, 0, said)
            target = os.path.join(p.root, "product", "spec", "widgets", "scenarios.md")
            text = read(target)
            self.assertIn("#### shows-the-name", text)
            self.assertNotIn("Test:", text)
            p.story("S-2", text=STORY.replace("S-1", "S-2").replace('"Cog" is shown', '"Cog" is shown in bold'))
            self.assertEqual(self.quiet(cli.deliver_by_hand, p.root, p.runs, p.epics, "S-2", "ana")[0], 1)

    def test_the_migration_merges_delivered_stories_in_order_and_moves_a_glossary_out_of_the_code(self):
        with project() as p:
            profiles.set_places({})
            p.story("S-1", text=STORY.replace("status: approved", "status: delivered\ndelivered: 2026-10-01T00:00:00Z"))
            p.run_file("S-1", "tests.md", "<!-- gate:tests -->\n| criterion | test |\n|---|---|\n"
                                          "| shows-the-name | a.WidgetTest#showsTheName |\n"
                                          "| lists-in-order | a.WidgetTest#listsInOrder |\n")
            write(os.path.join(p.root, "src", "main", "java", "a", "widgets", "domain", "glossary.md"), "# Widgets\n")
            said = []
            migrations.migrate_glossaries(p.root, said.append)
            migrations.migrate_spec(p.root, p.epics, p.runs, said.append)
            text = read(os.path.join(p.root, "product", "spec", "widgets", "scenarios.md"))
            self.assertIn("Test: a.WidgetTest#showsTheName", text)
            self.assertTrue(os.path.isfile(os.path.join(p.root, "product", "spec", "widgets", "glossary.md")))
            again = []
            migrations.migrate_spec(p.root, p.epics, p.runs, again.append)
            self.assertEqual(again, [])


    def test_the_migration_leaves_a_delivered_story_whose_criteria_stand_in_feature_folders(self):
        """WP-105: a criterion moved into a feature folder is held there — the update does not merge it back."""
        with project() as p:
            profiles.set_places({})
            p.story("S-1", text=STORY.replace("status: approved", "status: delivered\ndelivered: 2026-10-01T00:00:00Z"))
            migrations.migrate_spec(p.root, p.epics, p.runs, lambda _: None)
            root_file = os.path.join(p.root, "product", "spec", "widgets", "scenarios.md")
            preamble, entries = spec.read_spec(root_file)
            write(os.path.join(p.root, "product", "spec", "widgets", "naming", "scenarios.md"),
                  spec.render_spec([], entries, "widgets — naming"))
            os.remove(root_file)
            said = []
            migrations.migrate_spec(p.root, p.epics, p.runs, said.append)
            self.assertEqual(said, [])
            self.assertFalse(os.path.isfile(root_file))

    def spec_tree(self, root):
        """Every file under the spec folder with its text."""
        found = {}
        for folder, _dirs, files in os.walk(os.path.join(root, "product", "spec")):
            for name in files:
                path = os.path.join(folder, name)
                found[os.path.relpath(path, root)] = read(path)
        return found

    def test_after_the_migration_no_update_writes_the_spec_a_story_changed_and_a_task_moved(self):
        """WP-243 #14, the dcf case: a delivered story's scenario was changed by a later story and then moved into
        another context by a task; the next update derived the old scenario back into the context the first story
        named. The spec has one writer once the migration ran: an update leaves it as it stands."""
        with project() as p:
            profiles.set_places({})
            old = STORY.replace("S-1", "DEC-01").replace("Widgets", "Delivery").replace(
                "status: approved", "status: delivered\ndelivered: 2026-10-01T00:00:00Z").replace(
                '"Cog" is shown', 'answer: a')
            p.story("DEC-01", text=old)
            migrations.migrate_spec(p.root, p.epics, p.runs, lambda _: None)
            delivery = os.path.join(p.root, "product", "spec", "delivery", "scenarios.md")
            self.assertIn("answer: a", read(delivery))
            p.story("DEC-07", text=old.replace("DEC-01", "DEC-07").replace("2026-10-01", "2026-10-07").replace(
                "answer: a", "option: a"))
            preamble, entries = spec.read_spec(delivery)
            changed = [dict(e, lines=[line.replace("answer: a", "option: a") for line in e["lines"]]) for e in entries]
            write(os.path.join(p.root, "product", "spec", "decisions", "decisions", "scenarios.md"),
                  spec.render_spec([], changed, "decisions — decisions"))
            os.remove(delivery)
            before = self.spec_tree(p.root)
            said = []
            migrations.migrate_spec(p.root, p.epics, p.runs, said.append)
            self.assertEqual(said, [])
            self.assertEqual(self.spec_tree(p.root), before)

    def test_a_spec_that_stands_without_a_record_is_recorded_as_migrated_and_left_as_it_is(self):
        """A spec an update derived before the record existed: recorded once, never derived again — a criterion of a
        delivered story the spec holds in other words, or lacks, stays so."""
        with project() as p:
            profiles.set_places({})
            p.story("S-1", text=STORY.replace("status: approved", "status: delivered\ndelivered: 2026-10-01T00:00:00Z"))
            changed = STORY.replace('"Cog" is shown', '"Cog" is shown in bold')
            later = spec.story_entries(changed.split("---", 2)[2])
            feature = os.path.join(p.root, "product", "spec", "widgets", "naming", "scenarios.md")
            write(feature, spec.render_spec([], [item for item in later if item["key"] == "shows-the-name"],
                                            "widgets — naming"))
            before = self.spec_tree(p.root)
            said = []
            migrations.migrate_spec(p.root, p.epics, p.runs, said.append)
            self.assertEqual(len(said), 1, said)
            after = self.spec_tree(p.root)
            record = os.path.join("product", "spec", migrations.MIGRATIONS_FILE)
            self.assertEqual(after.pop(record), migrations.SPEC_FROM_STORIES + "\n")
            self.assertEqual(after, before)

    def test_a_project_never_migrated_is_migrated_once(self):
        with project() as p:
            profiles.set_places({})
            p.story("S-1", text=STORY.replace("status: approved", "status: delivered\ndelivered: 2026-10-01T00:00:00Z"))
            said = []
            migrations.migrate_spec(p.root, p.epics, p.runs, said.append)
            self.assertEqual(len(said), 1, said)
            self.assertIn(migrations.SPEC_FROM_STORIES,
                          migrations.migrations_ran(os.path.join(p.root, "product", "spec")))
            root_file = os.path.join(p.root, "product", "spec", "widgets", "scenarios.md")
            os.remove(root_file)
            again = []
            migrations.migrate_spec(p.root, p.epics, p.runs, again.append)
            self.assertEqual(again, [])
            self.assertFalse(os.path.isfile(root_file))

    def test_the_migration_leaves_out_a_criterion_a_later_story_removed(self):
        with project() as p:
            profiles.set_places({})
            p.story("S-1", text=STORY.replace("status: approved", "status: delivered\ndelivered: 2026-10-01T00:00:00Z"))
            p.story("S-2", text=STORY.replace("S-1", "S-2").replace("status: approved",
                                                                    "status: delivered\ndelivered: 2026-10-02T00:00:00Z"))
            p.run_file("S-2", "plan.md", "# Plan\n\n## Spec delta\n- holds shows-the-name\n"
                                         "- removes lists-in-order: no longer wanted\n")
            migrations.migrate_spec(p.root, p.epics, p.runs, lambda _: None)
            text = read(os.path.join(p.root, "product", "spec", "widgets", "scenarios.md"))
            self.assertIn("shows-the-name", text)
            self.assertNotIn("lists-in-order", text)

    def test_the_spec_check_names_a_delivered_criterion_the_spec_lacks(self):
        with project() as p:
            profiles.set_places({})
            p.story("S-1", text=STORY.replace("status: approved", "status: delivered\ndelivered: 2026-10-01T00:00:00Z"))
            self.assertEqual(self.quiet(cli.spec_check, p.root, p.runs, p.epics)[0], 1)
            migrations.migrate_spec(p.root, p.epics, p.runs, lambda _: None)
            self.assertEqual(self.quiet(cli.spec_check, p.root, p.runs, p.epics)[0], 0)


class Layout(unittest.TestCase):

    def test_the_description_section_of_agents_md_follows_the_move_to_product(self):
        with project() as p:
            os.rename(os.path.join(p.root, "product"), os.path.join(p.root, "project"))
            write(os.path.join(p.root, "project", "product.md"), "# P\n")
            write(os.path.join(p.root, "AGENTS.md"), "<!-- dca-describe: start -->\n- product: `project/product.md` — x\n"
                                                     "- tech: `project/tech.md` — y\n<!-- dca-describe: end -->\n")
            with contextlib.redirect_stdout(io.StringIO()):
                migrations.migrate_layout(p.root)
            text = read(os.path.join(p.root, "AGENTS.md"))
            self.assertIn("`product/overview.md`", text)
            self.assertIn("`product/tech.md`", text)
            self.assertTrue(os.path.isfile(os.path.join(p.root, "product", "overview.md")))


DESIGNED = """# Shop — the designed domain

## Bounded contexts

| Context | Responsibility | Subdomain |
|---|---|---|
| Widgets | the widgets | Core |

## Glossary

The product speaks German; the code speaks English.

### Widgets

| Word | In the code | Kind | Meaning |
|---|---|---|---|
| Teil | `Widget` | aggregate | a thing on the shelf |
| anlegen | `create` | operation | a new widget comes into existence |
| Teil angelegt | `WidgetCreated` | event | raised by anlegen |

## Diagram

none
"""


class DesignedGlossary(unittest.TestCase):
    """A designed context's words live in its own glossary only: a `## Glossary` left in the designed domain is
    named by the description check and moved by the update — moved, not copied."""

    def test_the_update_moves_each_contexts_words_into_its_glossary_and_out_of_the_designed_domain(self):
        with project() as p:
            profiles.set_places({})
            write(os.path.join(p.root, "product", "domain.md"), DESIGNED)
            said = []
            migrations.migrate_designed_glossaries(p.root, said.append)
            glossary = read(os.path.join(p.root, "product", "spec", "widgets", "glossary.md"))
            domain = read(os.path.join(p.root, "product", "domain.md"))
            self.assertIn("## Words not yet confirmed by a story", glossary)
            self.assertIn("| Teil | `Widget` | aggregate | a thing on the shelf |", glossary)
            self.assertIn("| anlegen | `create` | operation | a new widget comes into existence |", glossary)
            self.assertIn("| Teil angelegt | `WidgetCreated` | event | raised by anlegen |", glossary)
            self.assertNotIn("## Glossary", domain)
            self.assertNotIn("| Teil |", domain)
            self.assertIn("## Language\n\nThe product speaks German; the code speaks English.\n\n## Diagram", domain)
            self.assertIn("## Bounded contexts", domain)
            self.assertEqual(2, len(said), said)
            again = []
            migrations.migrate_designed_glossaries(p.root, again.append)
            self.assertEqual([], again)

    def test_a_word_its_glossary_names_goes_one_under_another_code_stays_for_a_person_the_others_move(self):
        with project() as p:
            profiles.set_places({})
            write(os.path.join(p.root, "product", "domain.md"), DESIGNED)
            write(os.path.join(p.root, "product", "spec", "widgets", "glossary.md"),
                  "# Widgets\n\n### Teil (Part)\n\n**Definition:** a part\n\n**Type:** Entity\n\n"
                  "### Teil angelegt (WidgetCreated)\n\n**Definition:** raised\n\n**Type:** Domain Event\n")
            said = []
            migrations.migrate_designed_glossaries(p.root, said.append)
            glossary = read(os.path.join(p.root, "product", "spec", "widgets", "glossary.md"))
            domain = read(os.path.join(p.root, "product", "domain.md"))
            self.assertEqual(1, glossary.count("WidgetCreated"))
            self.assertIn("| anlegen | `create` | operation | a new widget comes into existence |", glossary)
            self.assertNotIn("| Teil |", glossary)
            self.assertIn("## Glossary", domain)
            self.assertIn("| Teil | `Widget` | aggregate | a thing on the shelf |", domain)
            self.assertNotIn("| anlegen |", domain)
            self.assertNotIn("WidgetCreated", domain)
            self.assertIn("kept 1 row(s)", said[0])

    def test_a_section_that_only_names_the_file_goes(self):
        with project() as p:
            profiles.set_places({})
            write(os.path.join(p.root, "product", "domain.md"),
                  "# D\n\n## Glossary\n\n### Widgets\n\nSee `product/spec/widgets/glossary.md`.\n\n## Diagram\n\nnone\n")
            said = []
            migrations.migrate_designed_glossaries(p.root, said.append)
            self.assertEqual("# D\n\n## Diagram\n\nnone\n", read(os.path.join(p.root, "product", "domain.md")))
            self.assertFalse(os.path.exists(os.path.join(p.root, "product", "spec", "widgets", "glossary.md")))

    def test_the_description_check_notes_a_glossary_left_in_the_designed_domain_and_blocks_nothing(self):
        from dca_factory.delivery.adapter.outgoing.files.description_files import DescriptionFiles
        from dca_factory.delivery.application.description.check_description import (
            ADVICE, CheckDescriptionCommand, CheckDescriptionUseCase)
        from dca_factory.sharedkernel.application.profile import Profile
        with project() as p:
            write(os.path.join(p.root, "product", "domain.md"), DESIGNED)
            checked = CheckDescriptionUseCase(DescriptionFiles(p.root, Profile({}))).execute(CheckDescriptionCommand())
            left = [v for v in checked.verdicts if v.part == "domain"]
            self.assertEqual(["note"], [v.state for v in left])
            self.assertIn("`Widgets`", left[0].said)
            self.assertIn("factory.sh update", left[0].said)
            self.assertIn("domain", ADVICE)
            write(os.path.join(p.root, "product", "domain.md"), DESIGNED.split("## Glossary")[0])
            checked = CheckDescriptionUseCase(DescriptionFiles(p.root, Profile({}))).execute(CheckDescriptionCommand())
            self.assertEqual([], [v for v in checked.verdicts if v.part == "domain"])


if __name__ == "__main__":
    unittest.main()
