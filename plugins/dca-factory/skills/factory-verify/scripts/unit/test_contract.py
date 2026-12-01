"""The files' contract: front matter, the profile, the story's fields, decision records, the stage table."""

import os
import tempfile
import unittest

from support import project, write
from dca_factory.delivery.adapter.outgoing.files import decision_record_files as records
from dca_factory.sharedkernel.adapter.outgoing.profile import profile_files as profiles
from dca_factory.delivery.adapter.outgoing.files import story_layout as layout
from dca_factory.delivery.adapter.outgoing.files import epic_files as epics_files
from dca_factory.sharedkernel.adapter.outgoing.markdown import front_matter as markdown
from dca_factory.delivery.domain.model import stage
from dca_factory.delivery.domain.model.workflow import NotInRoute
from dca_factory.delivery.adapter.outgoing.files import hand_over_patterns as patterns
from dca_factory.delivery.adapter.outgoing.pipeline import stage_rows as rows


class FrontMatter(unittest.TestCase):

    def read(self, text):
        with tempfile.TemporaryDirectory() as root:
            return markdown.read_front_matter(write(os.path.join(root, "f.md"), text))

    def test_flat_keys_and_dash_lists_are_read_with_the_body(self):
        front, body = self.read("---\nid: S-1\ncontext: Widgets\ndepends_on:\n  - A\n  - B\n---\n# Title\n")
        self.assertEqual(front, {"id": "S-1", "context": "Widgets", "depends_on": ["A", "B"]})
        self.assertEqual(body, "\n# Title\n")

    def test_a_quoted_empty_value_is_empty(self):
        front, _ = self.read('---\ngoal: ""\nmetric: \'\'\nname: "kept"\n---\n')
        self.assertEqual(front, {"goal": [], "metric": [], "name": "kept"})

    def test_comments_and_blank_lines_are_skipped(self):
        front, _ = self.read("---\n# a comment\n\nid: S-1\n---\n")
        self.assertEqual(front, {"id": "S-1"})

    def test_a_value_keeps_its_colons(self):
        front, _ = self.read("---\nurl: http://host:8080/x\n---\n")
        self.assertEqual(front["url"], "http://host:8080/x")

    def test_a_file_without_front_matter_is_refused(self):
        with self.assertRaisesRegex(markdown.GateError, "no front matter"):
            self.read("# Title\n")

    def test_front_matter_not_closed_is_refused(self):
        with self.assertRaisesRegex(markdown.GateError, "not closed"):
            self.read("---\nid: S-1\n")

    def test_a_line_without_a_colon_is_refused(self):
        with self.assertRaisesRegex(markdown.GateError, "cannot read front-matter line"):
            self.read("---\nid S-1\n---\n")


class Profile(unittest.TestCase):

    def test_a_missing_profile_is_empty(self):
        self.assertEqual(profiles.read_profile(None), {})
        self.assertEqual(profiles.read_profile("/no/such/profile.yaml"), {})

    def test_keys_are_flat_quotes_go_comments_are_skipped(self):
        with tempfile.TemporaryDirectory() as root:
            path = write(os.path.join(root, "p.yaml"),
                         "# profile\ncontract: 22\ntest: \"gradle test --tests '{class}' -q\"\nformat: 'spotless'\n"
                         "model.claude.build: opus\nnot a key\n")
            self.assertEqual(profiles.read_profile(path), {
                "contract": "22", "test": "gradle test --tests '{class}' -q", "format": "spotless",
                "model.claude.build": "opus"})

    def test_a_double_quoted_value_keeps_a_single_quote_at_its_end(self):
        with tempfile.TemporaryDirectory() as root:
            path = write(os.path.join(root, "p.yaml"), "test: \"gradle test --tests '{class}'\"\n")
            self.assertEqual(profiles.read_profile(path)["test"], "gradle test --tests '{class}'")

    def test_location_falls_back_to_the_default_place(self):
        self.assertEqual(profiles.location({}, "epics"), "product/epics")
        self.assertEqual(profiles.location({"epics": "docs\\epics"}, "epics"), "docs/epics")


class StoryFields(unittest.TestCase):

    def test_depends_on_reads_three_shapes(self):
        self.assertEqual(layout.depends_on({"depends_on": "[A, 'B', \"C\"]"}), ["A", "B", "C"])
        self.assertEqual(layout.depends_on({"depends_on": ["A", "B"]}), ["A", "B"])
        self.assertEqual(layout.depends_on({"depends_on": "[]"}), [])
        self.assertEqual(layout.depends_on({"depends_on": []}), [])
        self.assertEqual(layout.depends_on({}), [])

    def test_story_kind_from_kind_and_status(self):
        self.assertEqual(layout.story_kind({"kind": "Journey"}), "journey")
        self.assertEqual(layout.story_kind({"status": "adopted"}), "adopt")
        self.assertEqual(layout.story_kind({"status": "approved"}), "story")
        self.assertEqual(layout.story_kind({}), "story")

    def test_delivered_is_the_status_alone(self):
        self.assertTrue(layout.is_delivered({"status": "Delivered"}))
        self.assertTrue(layout.is_delivered({"status": "delivered", "delivered_by": "hand:ana"}))
        self.assertFalse(layout.is_delivered({"status": "adopted", "delivered": "2026-10-10"}))
        self.assertFalse(layout.is_delivered({"status": "approved"}))

    def test_front_matter_is_read_by_lines(self):
        with project() as p:
            front, body = markdown.read_front_matter(p.story("S-1", text="---\ntitle: a --- b\nid: S-1\n---\n# T\n"))
        self.assertEqual(front, {"title": "a --- b", "id": "S-1"})
        self.assertEqual(body, "\n# T\n")

    def test_the_story_digest_reads_by_lines_and_ignores_the_state_lines(self):
        with project() as p:
            plain = p.story("S-1", text="---\nid: S-1\ntitle: a --- b\nstatus: approved\nnotes:\n  status: kept\n---\nbody\n")
            before = layout.story_digest(plain)
            with open(plain, "w", encoding="utf-8", newline="") as handle:
                handle.write("---\r\nid: S-1\r\ntitle: a --- b\r\nstatus: delivered\r\ndelivered: 2026-10-11T00:00:00Z\r\n"
                             "delivered_by: hand:ana\r\nnotes:\r\n  status: kept\r\n---\r\nbody\r\n")
            self.assertEqual(layout.story_digest(plain), before)
            with open(plain, "w", encoding="utf-8") as handle:
                handle.write("---\nid: S-1\ntitle: a --- b\nstatus: approved\nnotes:\n  status: changed\n---\nbody\n")
            self.assertNotEqual(layout.story_digest(plain), before)

    def test_a_story_id_is_its_id_else_its_folder(self):
        with project() as p:
            named = p.story("S-1")
            unnamed = p.story("folder-name", text="---\nstatus: approved\n---\n")
            self.assertEqual(layout.story_id_of(named), "S-1")
            self.assertEqual(layout.story_id_of(unnamed), "folder-name")

    def test_the_story_digest_ignores_status_and_delivered(self):
        with project() as p:
            path = p.story("S-1")
            before = layout.story_digest(path)
            p.story("S-1", status="delivered")
            self.assertEqual(layout.story_digest(path), before)
            p.story("S-1", text=markdown.read_text(path) + "more\n")
            self.assertNotEqual(layout.story_digest(path), before)

    def test_find_story_refuses_a_second_story_with_the_same_id(self):
        with project() as p:
            p.story("S-1", epic="one")
            p.story("S-1", epic="two")
            with self.assertRaisesRegex(markdown.GateError, "is not unique"):
                layout.find_story(p.epics, "S-1")
            self.assertEqual(list(layout.duplicate_ids(p.epics)), ["s-1"])

    def test_find_story_names_the_flat_layout(self):
        with project() as p:
            p.epic("sample")
            write(os.path.join(p.epics, "sample", "S-9.md"), "---\nid: S-9\n---\n")
            with self.assertRaisesRegex(markdown.GateError, "older flat layout"):
                layout.find_story(p.epics, "S-9")


class Selectors(unittest.TestCase):

    def test_a_selector_is_a_qualified_class_and_a_method(self):
        self.assertEqual(patterns.SELECTOR.match("com.example.WidgetTest#showsIt").groups(),
                         ("com.example.WidgetTest", "showsIt"))
        self.assertIsNone(patterns.SELECTOR.match("com.example.WidgetTest.showsIt"))
        self.assertIsNone(patterns.SELECTOR.match("WidgetTest#shows it"))

    def test_a_mapping_row_is_key_and_first_cell(self):
        row = patterns.MAPPING_ROW.match("| shows-the-thing | com.example.WidgetTest#showsIt | end-to-end |")
        self.assertEqual(row.groups(), ("shows-the-thing", "com.example.WidgetTest#showsIt"))
        self.assertIsNone(patterns.MAPPING_ROW.match("| Shows-The-Thing | x#y |"))


class Decisions(unittest.TestCase):

    def test_a_record_without_an_answer_is_open(self):
        self.assertEqual(records.decision_state("## Question\nwhich?\n")[0], "open")

    def test_an_answer_missing_a_field_is_a_draft(self):
        self.assertEqual(records.decision_state("## Answer\nanswer: a\nby: someone\n")[0], "draft")

    def test_an_answer_with_answer_by_and_at_is_answered(self):
        status, answer = records.decision_state("## Answer\n- answer: a\n- by: someone\n- at: 2026-10-10\n")
        self.assertEqual(status, "answered")
        self.assertEqual(answer, {"answer": "a", "by": "someone", "at": "2026-10-10"})

    def test_an_applied_section_wins(self):
        self.assertEqual(records.decision_state("## Answer\nanswer: a\n\n## Applied\nstage: plan\n")[0], "applied")

    def test_an_older_needs_human_section_names_the_ids_and_nothing_for_an_empty_section(self):
        from dca_factory.delivery.adapter.outgoing.files.hand_over_files import read_hand_over
        from dca_factory.delivery.domain.model.profile_facts import ContractNumber
        from dca_factory.delivery.domain.model.stage import StageName
        from dca_factory.delivery.domain.model.story_words import Place

        def asks(text):
            found = read_hand_over(text, StageName("plan"), Place("plan.md"), "S-1", ContractNumber(48)).asks
            return None if found is None else [a.value for a in found]
        self.assertIsNone(asks("# plan\n"))
        self.assertIsNone(asks("## needs-human\n(none)\n"))
        self.assertIsNone(asks("## needs-human\n- None.\n"))
        self.assertEqual(asks("## needs-human\ndecision: `S-1-01`. The browser …\n"), ["S-1-01"])
        self.assertEqual(asks("## needs-human\nwhy: nobody can say\n"), [])

    def test_a_record_lies_beside_its_own_story_under_its_own_name(self):
        with project() as p:
            path = p.story("S-1")
            store = records.decisions_store(path)
            write(os.path.join(store, "01.md"), "---\nid: S-1-01\nstory: S-1\nstage: plan\n---\n## Question\n")
            found = records.read_decisions(store, "S-1")
            self.assertEqual([(r.id, r.state) for r in found], [("S-1-01", "open")])
            write(os.path.join(store, "02.md"), "---\nid: S-1-03\nstory: S-1\n---\n")
            with self.assertRaisesRegex(markdown.GateError, "is named '02'"):
                records.read_decisions(store, "S-1")

    def test_a_record_naming_another_story_is_refused(self):
        with project() as p:
            store = records.decisions_store(p.story("S-1"))
            write(os.path.join(store, "01.md"), "---\nid: S-1-01\nstory: S-2\n---\n")
            with self.assertRaisesRegex(markdown.GateError, "names story 'S-2'"):
                records.read_decisions(store, "S-1")

    def test_an_answer_resumes_at_the_earlier_of_the_asking_and_the_named_stage(self):
        self.assertEqual(records.applying_stage({"stage": "plan"}, {"applies": "test"}), "test")
        # a name the story's route has no stage of is mapped onto none: the record resumes nowhere, the gate names it
        with self.assertRaises(NotInRoute):
            records.applying_stage({"stage": "plan"}, {"applies": "nowhere"})
        self.assertIsNone(records.resume_stage({"stage": "plan"}, {"applies": "nowhere"}))
        self.assertEqual(records.resume_stage({"stage": "plan"}, {"applies": "test"}), "plan")
        self.assertEqual(records.resume_stage({"stage": "build"}, {"applies": "test"}), "test")
        self.assertEqual(records.resume_stage({"stage": "build"}, {}), "build")


class StageTable(unittest.TestCase):

    def test_the_run_order_of_each_kind(self):
        self.assertEqual(rows.stage_order("story"), ("plan", "test", "build", "tidy", "judge", "document"))
        self.assertEqual(rows.stage_order("journey"), ("plan", "test", "judge", "document"))
        self.assertEqual(rows.stage_order("adopt"), ("plan", "test", "judge"))
        self.assertEqual(rows.stage_order(), rows.stage_order())

    def test_adopt_and_integrate_are_rows_outside_the_run_order(self):
        self.assertEqual([s.name for s in rows.all_stages() if not s.in_order], ["adopt", "integrate"])
        self.assertNotIn("integrate", rows.stage_files())
        self.assertEqual(rows.stage_named()["integrate"].file, "integrate.md")

    def test_each_stage_writes_its_own_file(self):
        self.assertEqual(rows.stage_files(), {"plan": "plan.md", "test": "tests.md", "build": "build.md",
                                                "tidy": "tidy.md", "judge": "judge.md", "document": "document.md"})

    def test_the_shared_windows_carry_their_stages(self):
        self.assertEqual(rows.stage_windows(), {"builder": ("plan", "test", "build", "tidy"),
                                                  "verifier": ("judge", "document")})

    def test_the_gated_stages_and_their_commands(self):
        self.assertNotIn("judge", rows.stage_commands())
        self.assertEqual(rows.stage_commands()["build"], ("architecture", "lint", "format"))
        self.assertEqual(rows.stage_commands()["document"], ("architecture",))
        self.assertEqual(rows.post_gated_stages(), ("test", "build", "tidy", "document"))

    def test_a_hand_over_and_a_profile_command_hold_their_form(self):
        for name in ("plan.md", "tests.md", "integrate.md"):
            self.assertEqual(name, stage.HandOver(name).value)
        for name in ("../plan.md", "plan", "Plan.md", ""):
            with self.assertRaises(ValueError, msg=name):
                stage.HandOver(name)
        for key in ("architecture", "format", "e2eTest", "test.integration"):
            self.assertEqual(key, stage.StageCommandKey(key).value)
        for key in ("", "Format", "test.", "a b"):
            with self.assertRaises(ValueError, msg=key):
                stage.StageCommandKey(key)


class Epics(unittest.TestCase):

    def test_epics_in_dependency_order_with_a_cycle_last(self):
        order, cycle = epics_files.epic_order({"a": ["b"], "b": [], "c": ["d"], "d": ["c"], "e": ["unknown"]})
        self.assertEqual(order, ["b", "a", "e", "c", "d"])
        self.assertEqual(cycle, {"c", "d"})

    def test_an_epic_dependency_that_cannot_hold_is_named(self):
        with project() as p:
            p.epic("a", deps=("b",))
            p.epic("b", deps=("a",))
            p.epic("c", deps=("c",))
            p.epic("d", deps=("nowhere",))
            p.epic("e")
            self.assertIn("dependency cycle", epics_files.epic_dependency_problem(p.epics, "a"))
            self.assertIn("depends on itself", epics_files.epic_dependency_problem(p.epics, "c"))
            self.assertIn("'nowhere', which is no epic", epics_files.epic_dependency_problem(p.epics, "d"))
            self.assertIsNone(epics_files.epic_dependency_problem(p.epics, "e"))


if __name__ == "__main__":
    unittest.main()
