"""A wish as one thread (WP-234): its steps in each state, a step the files do not show yet standing `next`, a wish
that became a task without readers, its records placed `wish`, and the file route's refusals."""

import datetime
import os
import tempfile
import unittest

import support  # noqa: F401 — puts the package on the path

from dca_factory.delivery.adapter.outgoing.files.wish_files import WishFiles
from dca_factory.delivery.application.requests.show_wish import ShowWishQuery, ShowWishUseCase, WishNotFound
from dca_factory.delivery.application.requests.show_wish_file import ShowWishFileQuery, ShowWishFileUseCase
from dca_factory.delivery.application.shared.requests import place_of
from dca_factory.delivery.domain.model.handed_file import (ByteSize, FileKind, FileName, HandedFileId,
                                                           HandedFileRef)
from dca_factory.delivery.domain.model.project_path import ProjectPath
from dca_factory.delivery.domain.model.shown_file import FileNotShown, Refusal

WISH = "20261124T104200000Z-wish"
FILE_ID = "f0123456789abcdef"
STORY = "product/epics/reservations/sees-the-due-date/story.md"


class Store:
    def __init__(self, queue, notes=()):
        self.queue, self.notes = list(queue), list(notes)

    def all(self):
        return list(self.queue)

    def done(self):
        return list(self.notes)


class Made:
    def at(self, paths):
        return []


class Sources:
    def __init__(self, drafts=None, reviews=None):
        self.drafts, self.reviews = drafts or {}, reviews or {}

    def draft(self, path):
        return self.drafts.get(path)

    def draft_of(self, story_id):
        return next((d for d in self.drafts.values() if d["id"] == story_id), None)

    def review(self, path):
        return self.reviews.get(path)


class Inbox:
    def __init__(self, records=()):
        self._records = list(records)

    def records(self):
        return list(self._records)


class Stories:
    def names_story(self, word):
        return word == "sees-the-due-date"


class Files:
    def find(self, file_id):
        return HandedFileRef(file_id, FileName("sketch.png"), FileKind.PNG, ByteSize(10)) \
            if file_id.value == FILE_ID else None

    def readable(self, file_id):
        return ProjectPath(f".dca-factory/requests/files/{file_id.value}/sketch.png")


class Shown:
    def __init__(self):
        self.read_paths = []

    def factory_folder(self):
        return ProjectPath(".dca-factory")

    def read(self, path):
        self.read_paths.append(path.path.value)
        return b"\x89PNG\r\n\x1a\n" + b"0" * 8


def wish(state, **more):
    return dict(id=WISH, kind="wish", state=state, asked="2026-11-24T10:42:00Z", words="show the due date",
                by="Ann", files=FILE_ID, **more)


def draft(status="draft", kind="story"):
    return dict(id="sees-the-due-date", kind=kind, title="A reader sees the due date", epic="reservations",
                context="Reservations", status=status, path=STORY, files=["sketch.png"],
                criteria=[dict(key="due-date-shown", happy=True, text="Given … Then the due date shows")] if kind == "story" else [])


def review(rounds=1):
    rows = [dict(**{"#": "1", "kind": "source-decides", "source": "product/spec/lending/glossary.md:9", "cites": "due date",
                    "proposed": "„return date“ → due date", "became": "corrected"}),
            dict(**{"#": "2", "kind": "open", "source": "—", "cites": "—", "proposed": "Which date after an extension?",
                    "became": "asked", "record": "01"}),
            dict(**{"#": "3", "kind": "open", "reader": "scout", "proposed": "A date column may exist already",
                    "became": "asked", "record": "01"})]
    readings = [dict(round="1", reader="comprehension", paraphrase="A member sees the due date.", verdict="differs",
                     differs="member, not reader", record="01")]
    if rounds == 2:
        rows.append(dict(**{"#": "4", "kind": "open", "round": "2", "proposed": "nothing new", "became": "answered"}))
    return dict(readers=dict(comprehension="ran", critic="ran", scout="ran"), risk="danger-zone — taste of a date",
                rows=rows, readings=readings)


def write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def record(state="open"):
    return dict(error=None, id="sees-the-due-date-01", kind="question", state=state, story="sees-the-due-date",
                stage="backlog", asked="2026-11-24T10:46:00Z", answer={"answer": "a", "by": "Ann"} if state != "open" else {},
                title="Which due date?", options=[dict(key="a", text="the moved one")], recommended="a",
                path="product/epics/reservations/sees-the-due-date/decisions/01.md", sections=[], request=WISH)


def thread(queue, notes=(), drafts=None, reviews=None, records=()):
    now = lambda: datetime.datetime(2026, 11, 24, 10, 50, tzinfo=datetime.timezone.utc)
    return ShowWishUseCase(Store(queue, notes), Made(), Sources(drafts, reviews), Inbox(records), Stories(), Files(),
                           now).execute(ShowWishQuery(WISH))


class WishThreadTest(unittest.TestCase):

    def kinds(self, view):
        return [(s["kind"], s.get("reader", ""), s["state"]) for s in view["steps"]]

    def test_writing_stands_running_and_what_follows_next(self):
        view = thread([wish("running", started="2026-11-24T10:43:00Z")])
        self.assertEqual(("running", "writing"), (view["state"], view["state_text"]))
        self.assertIsNone(view["story"])
        self.assertEqual(("words", "", "done"), self.kinds(view)[0])
        self.assertEqual(("written", "", "running"), self.kinds(view)[1])
        self.assertTrue(all(s[2] == "next" for s in self.kinds(view)[2:]), self.kinds(view))
        self.assertEqual(["output"], [a["label"] for a in view["actions"]])
        self.assertEqual("7 min", view["figures"]["took"])

    def test_asking_shows_readers_rows_and_the_questions_waiting(self):
        view = thread([wish("waiting")], drafts={STORY: draft()}, reviews={STORY: review()}, records=[record()])
        self.assertEqual("asks you — 1 question", view["state_text"])
        steps = {(s["kind"], s.get("reader", "")): s for s in view["steps"]}
        reader1 = steps[("reader", "comprehension")]
        self.assertEqual(("differs", "sees-the-due-date-01"), (reader1["verdict"], reader1["became"]))
        critic = steps[("reader", "critic")]
        self.assertEqual(["corrected", "asked"], [r["outcome"] for r in critic["rows"]])
        self.assertEqual(("product/spec/lending/glossary.md:9", "due date"), (critic["rows"][0]["source"], critic["rows"][0]["word"]))
        self.assertEqual("danger-zone", critic["risk"]["place"])
        self.assertEqual(1, len(steps[("reader", "scout")]["rows"]))
        self.assertEqual("waiting", steps[("questions", "")]["state"])
        self.assertEqual(["next", "next"], [steps[("reread", "")]["state"], steps[("release", "")]["state"]])
        self.assertEqual(["sees-the-due-date-01"], view["actions"][0]["waits_on"])
        self.assertEqual(("wish", WISH), (view["records"][0]["place"], view["records"][0]["request"]))
        self.assertEqual([("sketch.png", "story")], [(f["name"], f["kept"]) for f in view["files"]])
        self.assertTrue(view["files"][0]["href"].startswith("wish-file?wish="))

    def test_ready_after_the_second_round_is_yours_to_release(self):
        view = thread([], notes=[wish("done", wrote=STORY)], drafts={STORY: draft()}, reviews={STORY: review(2)},
                      records=[record("answered")])
        self.assertEqual("ready to release — a draft story", view["state_text"])
        steps = {s["kind"]: s for s in view["steps"]}
        self.assertEqual(("done", "ran", "now"), (steps["questions"]["state"], steps["reread"]["state"],
                                                  steps["release"]["state"]))
        self.assertEqual([], view["actions"][0]["waits_on"])
        self.assertEqual("2 of 2", view["figures"]["rounds"])
        self.assertEqual([dict(record="sees-the-due-date-01", question="Which due date?", answer="a — the moved one")],
                         steps["questions"]["answers"])

    def test_released_stands_done(self):
        view = thread([], notes=[wish("done", wrote=STORY)], drafts={STORY: draft("approved")},
                      reviews={STORY: review()}, records=[record("answered")])
        self.assertEqual("released", view["state"])
        self.assertEqual("done", view["steps"][-1]["state"])
        self.assertEqual([], view["actions"])

    def test_a_task_is_a_thread_without_readers(self):
        view = thread([], notes=[wish("done", wrote=STORY)], drafts={STORY: draft(kind="task")})
        self.assertEqual(["words", "written", "release"], [s["kind"] for s in view["steps"]])

    def test_a_draft_without_its_review_shows_the_readers_next(self):
        view = thread([], notes=[wish("done", wrote=STORY)], drafts={STORY: draft()})
        self.assertEqual(["next"] * 3, [s["state"] for s in view["steps"] if s["kind"] == "reader"])

    def test_no_such_wish_and_another_kind_are_refused(self):
        with self.assertRaises(WishNotFound):
            thread([])
        with self.assertRaises(WishNotFound):
            ShowWishUseCase(Store([dict(id=WISH, kind="answer", state="queued")]), Made(), Sources(), Inbox(),
                            Stories(), Files(), lambda: None).execute(ShowWishQuery(WISH))

    def test_a_wish_record_is_answered_in_its_thread(self):
        self.assertEqual("wish", place_of(WISH))
        self.assertEqual("decide", place_of("20261124T104200000Z-run"))


class WishFileTest(unittest.TestCase):

    def show(self, name, queue=None, drafts=None):
        shown = Shown()
        result = ShowWishFileUseCase(Store(queue if queue is not None else [wish("waiting")]), Sources(drafts),
                                     Inbox([record()]), Files(), shown).execute(ShowWishFileQuery(WISH, name))
        return result, shown.read_paths

    def test_a_handed_file_by_its_kept_name(self):
        _, paths = self.show("sketch.png")
        self.assertEqual([f".dca-factory/requests/files/{FILE_ID}/sketch.png"], paths)

    def test_a_story_file_from_the_drafts_files_folder(self):
        queue = [dict(wish("waiting"), files="")]
        _, paths = self.show("sketch.png", queue, {STORY: draft()})
        self.assertEqual(["product/epics/reservations/sees-the-due-date/files/sketch.png"], paths)

    def test_a_path_or_an_unreduced_name_is_refused(self):
        for name in ("../story.md", "files/sketch.png", "my sketch.png", "", ".hidden.png", "x/../../etc.png"):
            with self.assertRaises(FileNotShown) as refused:
                self.show(name)
            self.assertIs(Refusal.FORM, refused.exception.refusal, name)

    def test_a_name_the_wish_does_not_have_is_nothing(self):
        with self.assertRaises(FileNotShown) as refused:
            self.show("other.png")
        self.assertIs(Refusal.NOTHING, refused.exception.refusal)
        with self.assertRaises(FileNotShown) as refused:
            self.show("sketch.png", queue=[])
        self.assertIs(Refusal.NOTHING, refused.exception.refusal)


class ReviewFormTest(unittest.TestCase):

    def test_a_round_reader_or_verdict_the_thread_cannot_read_is_open(self):
        from dca_factory.delivery.adapter.outgoing.files.review_files import open_rows
        good = ("## Readings\n\n| round | reader | paraphrase | verdict | differs | record |\n|---|---|---|---|---|---|\n"
                "| 1 | comprehension | p | same | — | — |\n\n## Findings\n\n"
                "| # | round | reader | kind | proposed | became |\n|---|---|---|---|---|---|\n| 1 | 2 | scout | open | q | answered |\n")
        self.assertEqual([], open_rows(".", good))
        self.assertEqual([], open_rows(".", "## Findings\n\n| # | kind | proposed | became |\n|---|---|---|---|\n| 1 | open | q | answered |\n"))
        bad = good.replace("| 1 | comprehension | p | same", "| 3 | comprehension | p | maybe").replace("| 2 | scout |", "| 2 | judge |")
        self.assertEqual(2, len(open_rows(".", bad)), open_rows(".", bad))


class WishFilesTest(unittest.TestCase):

    def test_draft_and_review_read_from_files(self):
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, os.path.dirname(STORY))
            os.makedirs(os.path.join(folder, "files"))
            write(os.path.join(folder, "files", "sketch.png"), "x")
            write(os.path.join(root, STORY),
                "---\nid: sees-the-due-date\nepic: reservations\nstatus: draft\ncontext: Reservations\n"
                "title: A reader sees the due date\n---\n\n# T\n\n## Acceptance criteria\n\n"
                "- due-date-shown (happy path): the due date shows\n")
            write(os.path.join(folder, "review.md"),
                "---\nstory: sees-the-due-date\ndigest: x\nreaders:\n  comprehension: ran\n  critic: ran\n  scout: not run\n"
                "risk: sweet-spot — one right answer\n---\n\n# Review\n\n## Readings\n\n"
                "| round | reader | paraphrase | verdict | differs | record |\n|---|---|---|---|---|---|\n"
                "| 1 | comprehension | A reader sees it. | same | — | — |\n\n## Findings\n\n"
                "| # | round | reader | line | source | cites | kind | proposed | became | record |\n"
                "|---|---|---|---|---|---|---|---|---|---|\n"
                "| 1 | 1 | critic | 12 | — | — | open | Which date? | asked | 01 |\n")
            files = WishFiles(root)
            made = files.draft(STORY)
            self.assertEqual((["sketch.png"], "due-date-shown", True),
                             (made["files"], made["criteria"][0]["key"], made["criteria"][0]["happy"]))
            seen = files.review(STORY)
            self.assertEqual({"comprehension": "ran", "critic": "ran", "scout": "not run"}, seen["readers"])
            self.assertEqual(("A reader sees it.", "01"), (seen["readings"][0]["paraphrase"], seen["rows"][0]["record"]))


if __name__ == "__main__":
    unittest.main()
