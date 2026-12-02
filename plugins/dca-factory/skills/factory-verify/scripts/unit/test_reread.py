"""A released story whose review is stale is read again by the fresh readers (WP-243 #50): the runner asks it once per
text of the story as a `reread` request, the plan refusal it answers is void once the review changed, and a question
the readers leave puts the story back to draft — the release after it is the person's."""

import unittest

from support import project, write
from dca_factory.delivery.adapter.outgoing.files import journal_files as journal
from dca_factory.delivery.adapter.outgoing.files import run_marks
from dca_factory.delivery.adapter.outgoing.files.reread_journal_files import RereadJournalFiles
from dca_factory.delivery.application.backlog.ask_reread import AskRereadCommand, AskRereadUseCase
from dca_factory.delivery.application.shared.reread_journal import Reread
from dca_factory.delivery.domain.model.moment import Moment
from dca_factory.delivery.domain.model.story import (NotApproved, Story, StoryBackToDraft, StoryContent, StoryId,
                                                     StoryStatus)
from dca_factory.delivery.domain.model.epic import EpicId
from dca_factory.delivery.domain.model.story_words import ContextName, Detail, StatusWord


class Requests:
    """The request store: what the use case reads and adds."""

    def __init__(self):
        self.requests = []

    def all(self):
        return [dict(r) for r in self.requests]

    def add(self, kind, fields, words, by):
        request = dict(fields, id=f"2026120{len(self.requests) + 1}T000000000Z-{kind}", kind=kind, words=words, by=by,
                       state="queued")
        self.requests.append(request)
        return request["id"], f".dca-factory/requests/{request['id']}.md"


class Journal:
    def __init__(self):
        self.lines = []

    def asked(self, story):
        return tuple((digest, request) for s, digest, request in self.lines if s == story)

    def record(self, story, digest, request):
        self.lines.append((story, digest, request))


class Events:
    def __init__(self):
        self.published = []

    def publish_and_clear_events(self, aggregate):
        self.published.append(aggregate)


class Transactions:
    def in_transaction(self, work):
        return work()


def asking(requests, journal):
    return AskRereadUseCase(requests, journal, Events(), Transactions(), lambda: "2026-12-02T01:00:00Z")


class OncePerText(unittest.TestCase):

    def test_a_stale_review_is_asked_once_waited_for_while_queued_and_a_persons_once_read(self):
        requests, journal_ = Requests(), Journal()
        ask = asking(requests, journal_)
        first = ask.execute(AskRereadCommand(StoryId("S-1"), Detail("d1")))
        self.assertEqual(first.state, Reread.ASKED)
        self.assertEqual([(r["kind"], r["story"], r["by"]) for r in requests.requests], [("reread", "S-1", "factory")])
        self.assertEqual(journal_.lines, [(StoryId("S-1"), Detail("d1"), first.request)])
        # the run stops again before the request was worked: it waits for the same request, no second one
        again = ask.execute(AskRereadCommand(StoryId("S-1"), Detail("d1")))
        self.assertEqual((again.state, again.request, len(requests.requests)), (Reread.QUEUED, first.request, 1))
        # the request ended and the review is still stale on this text: a person's, never asked a third time
        requests.requests.clear()
        read = ask.execute(AskRereadCommand(StoryId("S-1"), Detail("d1")))
        self.assertEqual((read.state, read.request, len(requests.requests)), (Reread.READ, first.request, 0))
        # the story changed: a new text, read again
        changed = ask.execute(AskRereadCommand(StoryId("S-1"), Detail("d2")))
        self.assertEqual((changed.state, len(requests.requests)), (Reread.ASKED, 1))

    def test_a_reread_queued_on_an_earlier_text_is_the_one_waited_for(self):
        requests, journal_ = Requests(), Journal()
        ask = asking(requests, journal_)
        first = ask.execute(AskRereadCommand(StoryId("S-1"), Detail("d1")))
        later = ask.execute(AskRereadCommand(StoryId("S-1"), Detail("d2")))
        self.assertEqual((later.state, later.request, len(requests.requests)), (Reread.QUEUED, first.request, 1))

    def test_the_journal_keeps_each_reread_with_its_digest_and_request(self):
        with project() as p:
            p.story("S-1")
            kept = RereadJournalFiles(p.runs)
            kept.record(StoryId("S-1"), Detail("d1"), "R-1")
            self.assertEqual(kept.asked(StoryId("S-1")), ((Detail("d1"), "R-1"),))
            self.assertEqual(kept.asked(StoryId("S-2")), ())


class PlanRefusalOnTheReview(unittest.TestCase):

    def refuse_plan(self, p, path):
        p.run_file("S-1", ".gate-plan.txt", "gate:fail story-review — made on an earlier text\n")
        journal.journal_append(p.runs, "S-1", "gate", "plan", "exit=1", f"backlog={run_marks.backlog_digest(path)}")

    def test_a_review_the_readers_wrote_again_voids_the_plan_refusal(self):
        with project() as p:
            path = p.story("S-1")
            review = write(path.replace("story.md", "review.md"), "---\nstory: S-1\ndigest: old\n---\n")
            self.refuse_plan(p, path)
            self.assertEqual(p.state_of("S-1")[:2], ("stopped", None))
            write(review, "---\nstory: S-1\ndigest: new\n---\n")
            self.assertEqual(p.state_of("S-1")[:2], ("in-progress", "plan"))

    def test_a_reread_asked_is_said_while_the_refusal_holds(self):
        with project() as p:
            path = p.story("S-1")
            self.refuse_plan(p, path)
            self.assertIn("the backlog needs a fix", p.state_of("S-1")[2])
            RereadJournalFiles(p.runs).record(StoryId("S-1"), Detail("d1"), "R-1")
            state, start, detail = p.state_of("S-1")
            self.assertEqual((state, start), ("stopped", None))
            self.assertIn("the fresh readers read it again", detail)
            # a later refusal the reread does not follow is the backlog's again
            self.refuse_plan(p, path)
            self.assertIn("the backlog needs a fix", p.state_of("S-1")[2])


class BackToDraft(unittest.TestCase):

    def story(self, status):
        return Story.restore(StoryId("S-1"), EpicId("sample"), status,
                             content=StoryContent(ContextName("shop"), StatusWord(status.value), (), (), (), (), ()))

    def test_a_released_story_goes_back_to_draft_with_its_reason(self):
        story = self.story(StoryStatus.APPROVED)
        story.back_to_draft(Detail("request R-1 left a question for a person"), Moment("2026-12-02T01:00:00Z"))
        self.assertIs(story.status, StoryStatus.DRAFT)
        events = story.domain_events()
        self.assertEqual([type(e) for e in events], [StoryBackToDraft])
        self.assertEqual(events[0].why.value, "request R-1 left a question for a person")

    def test_only_a_released_story_goes_back(self):
        for status in (StoryStatus.DRAFT, StoryStatus.DELIVERED):
            with self.assertRaises(NotApproved):
                self.story(status).back_to_draft(Detail("x"), Moment("2026-12-02T01:00:00Z"))


if __name__ == "__main__":
    unittest.main()
