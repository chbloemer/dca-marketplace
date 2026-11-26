"""Canned views for `factory.sh serve --fixture <name>` (WP-180): the real page against views that hold every state.

`all-states` holds each state a story, a wish, a request and a record can be in — draft, released, running, waiting for
an answer, waiting for acceptance, stopped, delivered, superseded, a failed request, a wish in each of its states —;
`empty` is a fresh project. The page reads them as it reads the factory's own views, so what it shows is drawn by the
code that runs; a person checks a theme against them, and the pattern library (`#components`) shows the components
beside. The words are a small lending library's, no project's. The rulebook and the parts of the cycle (`rules`,
`help`) are the factory's own and not canned: they do not depend on a project's state.
"""

import copy
import struct
import zlib

#: The views a fixture answers from the factory itself.
LIVE_VIEWS = ("help", "rules")


def _action(label, kind, primary=False, creates=False, text="", open_=None, draft=None, choices=None, note=None, **fields):
    request = dict(kind=kind, fields=fields)
    if open_:
        request["open"] = open_
    if draft:
        request["draft"] = draft
    if choices:
        request["choices"] = choices
    action = dict(label=label, primary=primary, creates=creates, text=text, request=request, skill=f"/factory {kind}")
    if note:
        action["note"] = note
    return action


def _row(story, title, epic, state, lane, mark="none", stage="—", delivered="", tokens="", cost="", seconds="", actions=()):
    return dict(story=story, title=title, epic=epic, state=state, lane=lane, mark=mark, stage=stage, delivered_text=delivered,
                tokens_text=tokens, cost_text=cost, seconds_text=seconds, actions=list(actions))


COURSE = [dict(stage="plan", state="done"), dict(stage="test", state="done"), dict(stage="build", state="now"),
          dict(stage="tidy", state=""), dict(stage="judge", state=""), dict(stage="document", state="")]
STOPPED_COURSE = [dict(stage="plan", state="done"), dict(stage="test", state="stopped"), dict(stage="build", state=""),
                  dict(stage="tidy", state=""), dict(stage="judge", state=""), dict(stage="document", state="")]

ROWS = [
    _row("a-reader-borrows-a-book", "A reader borrows a book", "lending", "delivered", "delivered", "done",
         delivered="2026-10-30T10:12:00Z", tokens="4.1 M", cost="$3.10", seconds="14 min"),
    _row("a-loan-has-a-due-date", "A loan has a due date", "lending", "delivered", "delivered", "done",
         delivered="2026-10-31T09:40:00Z", tokens="3.2 M", cost="$2.40", seconds="11 min"),
    _row("a-reader-returns-a-book", "A reader returns a book", "lending", "running", "running", "running", stage="build",
         tokens="2.0 M"),
    _row("a-late-return-is-fined", "A late return is fined", "lending", "waiting for your answer", "running", "question",
         stage="plan"),
    _row("a-reader-renews-a-loan", "A reader renews a loan", "lending", "ready", "approved",
         actions=[_action("run it", "run", primary=True, story="a-reader-renews-a-loan")]),
    _row("the-loan-list-is-paged", "The loan list is paged", "lending", "superseded", "superseded"),
    _row("a-reader-reserves-a-copy", "A reader reserves a copy", "reservations", "draft", "draft", "look",
         actions=[_action("release", "release", primary=True, story="a-reader-reserves-a-copy"),
                  _action("change this", "change", open_="words", text="what should change", draft="change:reserve",
                          story="a-reader-reserves-a-copy")]),
    _row("a-reservation-expires", "A reservation expires", "reservations", "stopped", "running", "stopped", stage="test"),
    _row("the-desk-sees-the-queue", "The desk sees the queue", "reservations", "waiting for your acceptance", "delivered",
         "look", delivered="2026-11-01T15:02:00Z", tokens="5.6 M", cost="$4.20", seconds="19 min"),
]

SIGNALS = dict(stories=6, answered=3, asked=4, assumptions_answered=5, assumptions_open=1, plan_open=2,
               domain={"domain-model": 2, "domain-language": 1}, corrections={"domain-model": 1},
               findings={"ddd": 4, "hexagonal": 2, "clean-code": 1}, killed=9, red=11, survived=1, **{"no-break": 1},
               classes={"test/duplication": 3, "code/naming": 2, "plan/checking": 1, "glossary/domain-term": 1},
               named=12, measured=5, not_measured=1, without_test=0, open=3,
               # the measures of WP-190, drawn since WP-206
               asked_acceptance=3, accepted=2, corrections_at_acceptance=1, waited=5400, rework=2,
               mutation_measured=2, mutation_skipped=1, mutation_median=76.5, contradictions=1, fresh=1, repeated=0)

WISH_ENTRY = _action("wish", "wish", primary=True, creates=True, open_="words", text="What should exist? Your words.",
                     draft="wish")


def _status_all():
    lending = [r for r in ROWS if r["epic"] == "lending"]
    reservations = [r for r in ROWS if r["epic"] == "reservations"]
    stopped = dict(story="a-reservation-expires", mark="stopped", what="the tests did not turn red", place="decide",
                   course=STOPPED_COURSE, action=_action("run it again", "run", primary=True, text="the gate refused the test stage",
                                                         story="a-reservation-expires"))
    return dict(
        project="lending-library",
        worker=dict(alive=True, how="up", backlog=True, stopping=False, owner="Ann on desk-1", since_text="09:02",
                    log=".dca-factory/worker.log"),
        worker_text="the backlog is on", ended=None,
        rows=ROWS,
        now=[dict(column="backlog", count=1, line="released — 2 more blocked", title="A reader renews a loan",
                  story="a-reader-renews-a-loan", action=_action("run it", "run", primary=True)),
             dict(column="run", count=1, line="of 2 places", title="A reader returns a book", story="a-reader-returns-a-book",
                  sub="build · round 2", action=dict(label="■ stop the backlog", call="down")),
             dict(column="decide", count=3, line="waits for you", title="A late return is fined",
                  story="a-late-return-is-fined", hot=True, action=dict(label="answer", request=dict(kind="answer", open="record"))),
             dict(column="delivered", count=3, total=9, percent=33, line="33 %", last_text="2026-11-01T15:02:00Z")],
        waiting=[dict(story="a-late-return-is-fined", mark="question", what="a question", record="q-1", place="decide"),
                 dict(story="a-reader-sees-the-due-date", mark="question", what="an open question", record="w-q-1", place="wish"),
                 dict(story="a-reader-sees-the-due-date", mark="question", what="an open question", record="w-q-2", place="wish"),
                 dict(story="the-desk-sees-the-queue", mark="look", what="a result to look at", record="a-1", place="decide"),
                 dict(story="a-reader-reserves-a-copy", mark="look", what="a draft waits for your release", place="decide", draft=True,
                      action=_action("release", "release", primary=True, story="a-reader-reserves-a-copy")),
                 *[dict(story=s, mark="look", what="a draft waits for your release", place="decide", draft=True,
                        action=_action("release", "release", primary=True, story=s))
                   for s in ("a-reader-pays-a-fine-online", "the-desk-prints-a-receipt", "a-reader-sees-the-due-dates")],
                 stopped,
                 *[dict(story=s, mark="stopped", what=why, place="decide", course=STOPPED_COURSE,
                        action=_action("run it again", "run", primary=True, text=why, story=s))
                   for s, why in (("a-copy-is-marked-damaged", "the judge found the build does not converge in three rounds"),
                                  ("the-catalogue-lists-new-books", "the run reached the budget the person set"),
                                  ("a-reader-borrows-an-e-book", "a check refused three times: the e-book has no copy to lend"))]],
        running=[dict(story="a-reader-returns-a-book", stage="build", part="build", round=2, course=COURSE,
                      activity="writing the return's adapter", ago="3 min")],
        queue=dict(ready=["a-reader-renews-a-loan"], blocked=2),
        delivered_order=["the-desk-sees-the-queue", "a-loan-has-a-due-date", "a-reader-borrows-a-book"],
        delivered=3, total=9, cost_text="$9.70", seconds_text="44 min", tokens_text="12.9 M",
        findings=[dict(severity="minor", plain="The loan's due date is a bare string", row="F-1", where="lending/Loan",
                       action=_action("to the backlog", "finding", creates=True, row="F-1"))],
        entries=dict(wish=WISH_ENTRY,
                     describe=_action("change it", "describe", primary=True, creates=True, open_="words",
                                      text="<part>: <change>", draft="describe"),
                     discover=_action("discover", "discover", primary=True, creates=True, open_="words",
                                      text="a problem worth solving", draft="discover")),
        description=[dict(part="product", path="product/overview.md", mark="done", present=True,
                          sections=["what", "for whom", "surfaces"], missing=[], empty=[]),
                     dict(part="tech", path="product/tech.md", mark="look", present=True, sections=["stack", "runtime"],
                          missing=["integrations"], empty=["version policy"]),
                     dict(part="domain", path="product/domain.md", mark="none", present=False, sections=[], missing=[], empty=[])],
        epics=[dict(epic="lending", title="Lending", metric="BookLent", goal="A reader leaves with the book they came for.",
                    rows=lending, total=len(lending), delivered=2, signals=SIGNALS,
                    actions=[_action("add guard", "guard", creates=True, epic="lending")]),
               dict(epic="reservations", title="Reservations", metric="CopyReserved", goal="", rows=reservations,
                    total=len(reservations), delivered=1, signals=None, actions=[])],
        journeys=[dict(epic="lending", text="lending is unguarded — no journey test yet")],
        delivered_curve=[dict(at="2026-10-30T10:12:00Z", story="a-reader-borrows-a-book", title="A reader borrows a book",
                              cost_total=3.1, tokens_total=4.1e6, cost=3.1, tokens=4.1e6, priced_total=1),
                         dict(at="2026-10-31T09:40:00Z", story="a-loan-has-a-due-date", title="A loan has a due date",
                              cost_total=5.5, tokens_total=7.3e6, cost=2.4, tokens=3.2e6, priced_total=2),
                         dict(at="2026-11-01T15:02:00Z", story="the-desk-sees-the-queue", title="The desk sees the queue",
                              cost_total=9.7, tokens_total=12.9e6, cost=4.2, tokens=5.6e6, priced_total=3)],
        signals=SIGNALS,
    )


def _requests_all():
    take_back = [dict(name="drop", label="take back")]
    return dict(
        requests=[dict(id="r-1", kind="release", target="a-reader-renews-a-loan", state="queued", by="Ann", operations=take_back),
                  dict(id="r-2", kind="wish", target="", state="running", by="Ben", operations=[]),
                  dict(id="r-3", kind="discover", target="empty-shelves", state="waiting", by="Ann", record="q-2", operations=[]),
                  dict(id="r-4", kind="guard", target="lending", state="failed", by="Ann", error="the agent ended without a test",
                       operations=[dict(name="retry", label="retry"), dict(name="drop", label="drop")])],
        wishes=[dict(id="w-1", words="readers may reserve a copy", state="running", tone="wait", text="writing",
                     started="2026-11-03T09:00:00Z", by="Ben", operations=[dict(name="drop", label="take back")]),
                dict(id="w-2", words="a reader who reserved a book sees when it is expected back", state="waiting", tone="ask",
                     text="asks you back — answer it in its thread", place="wish", by="Ann", files=1, operations=[]),
                dict(id="w-3", words="the desk sees who waits", state="done", tone="ok",
                     text="became the draft story the-desk-sees-the-queue", by="Ann",
                     made=[dict(kind="story", id="the-desk-sees-the-queue", title="The desk sees the queue")],
                     actions=[_action("release", "release", primary=True, story="the-desk-sees-the-queue")],
                     operations=[dict(name="hide", label="✕")]),
                dict(id="w-4", words="fines in another currency", state="failed", tone="bad", text="failed", by="Ben",
                     operations=[dict(name="retry", label="retry"), dict(name="drop", label="drop")])],
        counts=dict(failed=1), counts_text="4 requests")


_DRAFT = "a-reader-sees-the-due-date"
_SKETCH = "wish-file?wish=w-2&name=sketch.png"


def _wish_record(rid, number, text, why, a, a_note, b):
    return dict(id=rid, kind="question", story=_DRAFT, stage="backlog", place="wish", request="w-2", state="open",
                path=f"product/epics/reservations/{_DRAFT}/decisions/{number}.md", text=text,
                sections=[dict(heading="Why it asks", text=why)],
                actions=[_action("a", "answer", primary=True, text=a, note=a_note, record=rid, option="a"),
                         _action("b", "answer", text=b, record=rid, option="b"),
                         _action("answer", "answer", open_="words", text="in your words", draft=f"answer:{rid}", record=rid)])


_WISH_RECORDS = [
    _wish_record("w-q-1", "01", "A loan was **extended** — which due date does the reader see?",
                 "Lending's glossary: an extension moves a loan's `due date`. The story does not say which one shows.",
                 "the moved date — what the library expects now", "the critic's recommendation",
                 "the first date, and „extended“ beside it"),
    _wish_record("w-q-2", "02", "Who is the **reader** here — every reader, or a member who signed in?",
                 "Reader 1 read „member“. Only a member has a reservations page; a walk-in reserves at the desk.",
                 "a member, on their reservations page", "what the description's surfaces say",
                 "every reader — the desk tells a walk-in the date too")]

_CRITERIA = [dict(key="due-date-shown", happy=True, open="",
                  text="Given a reservation that waits for a lent copy, When the reader opens their reservations, Then the "
                       "loan's **due date** shows beside it"),
             dict(key="no-loan-no-date", happy=False, open="",
                  text="Given a copy on the shelf, When the reader opens their reservations, Then no date shows")]


def _wish(state, state_text, figures, steps, story, records=(), actions=()):
    return dict(id="w-2", kind="wish", state=state, state_text=state_text,
                words="A reader who reserved a book should see when it is expected back — like in my sketch.", by="Ann",
                asked="2026-11-24T10:42:00Z",
                files=[dict(name="sketch.png", kind="image", href=_SKETCH, kept="story")], figures=figures,
                story=story, steps=steps, records=list(records), actions=list(actions))


def _wish_all():
    words = dict(kind="words", icon="words", state="done", title="Your wish", said="Ann · 10:42 · 1 file beside the words")
    story = dict(id=_DRAFT, kind="story", title="A reader sees when a reserved book comes back", epic="reservations",
                 context="Reservations", status="draft", path=f"product/epics/reservations/{_DRAFT}/story.md",
                 criteria=_CRITERIA, files=[dict(name="sketch.png", href=_SKETCH)])
    written = dict(kind="written", icon="write", state="done", title="Written as a draft story",
                   said="in Reservations · under the epic reservations", lines=["2 criteria"])
    reader1 = dict(kind="reader", reader="comprehension", icon="read", state="ran", title="Reader 1 explains it back",
                   said="a fresh context, the story alone",
                   paraphrase="A **member** with a reservation sees, on their reservations page, the date the reserved "
                              "book is due back.", verdict="differs",
                   differs="It says „member“ — the story says „reader“. A walk-in has no reservations page.", became="w-q-2")
    critic = dict(kind="reader", reader="critic", icon="critic", state="ran", title="Reader 2 checks it against the sources",
                  said="the story, the glossary, the spec, the profile, the code files the story names, the rules",
                  rows=[dict(kind="source-decides", outcome="corrected", text="„return date“ → **due date**",
                             source="product/spec/lending/glossary.md:9", word="due date", became=""),
                        dict(kind="open", outcome="asked", text="An extended loan has a new due date — which one shows?",
                             source="", word="", became="w-q-1")],
                  risk=dict(place="danger-zone", why="how a date reads to a reader is taste — „14 Dec“ or „in 3 days“"))
    scout = dict(kind="reader", reader="scout", icon="critic", state="ran",
                 title="Reader 3 reads the project's code the change reaches",
                 said="the story, the designed domain and the project's own code as far as the change reaches",
                 rows=[dict(kind="source-decides", outcome="corrected", text="„BookReserved“ → **ReservationPlaced**",
                            source="product/spec/reservations/glossary.md:22", word="ReservationPlaced", became="")])
    release_next = dict(kind="release", icon="release", state="next", title="Release",
                        said="the backlog runs it once released")
    writing = _wish("running", "writing", dict(took="1 min", rounds=""), [
        words, dict(kind="written", icon="write", state="running", title="Written as a draft",
                    said="the backlog skill reads the description and the glossaries",
                    lines=["read product/overview.md, the glossary of Reservations"]),
        *[dict(kind="reader", reader=r, icon=i, state="next", title=t, said=g) for r, i, t, g in (
            ("comprehension", "read", "Reader 1 explains it back", "a fresh context, the story alone"),
            ("critic", "critic", "Reader 2 checks it against the sources", "the story, the glossary, the spec, the rules"),
            ("scout", "critic", "Reader 3 reads the project's code the change reaches", "the project's own code"))],
        release_next], None, actions=[dict(label="output", primary=False, creates=False, text="what the writing does now",
                                          request=dict(kind="follow", fields=dict(request="w-2")), skill="")])
    asks = _wish("waiting", "asks you — 2 questions", dict(took="4 min", rounds="1 of 2"), [
        words, written, reader1, critic, scout,
        dict(kind="questions", icon="ask", state="waiting", round=1, title="Two questions for you",
             said="the readers could not settle these from the sources — answer them, then they read again",
             records=["w-q-1", "w-q-2"], answers=[]),
        dict(kind="reread", icon="read", state="next", title="The readers read again",
             said="on the story with your answers — at most one more round; an unchanged story is never read twice", rows=[]),
        release_next], dict(story, criteria=_CRITERIA + [dict(key="date-follows-extension", happy=False, open="w-q-1",
                                                               text="Given the loan is extended, the date shown … (waits for your answer)")]),
        _WISH_RECORDS,
        [dict(_action("release", "release", primary=True, text="the backlog runs it once released", story=_DRAFT),
              waits_on=["w-q-1", "w-q-2"])])
    answered = [dict(r, state="answered", actions=[], text=r["text"] + " → a (Ann)") for r in _WISH_RECORDS]
    ready = _wish("done", "ready to release — a draft story", dict(took="6 min", rounds="2 of 2"), [
        words, written, reader1, critic, scout,
        dict(kind="questions", icon="ask", state="done", round=1, title="Two questions for you",
             said="answered — the answers stand in the story", records=["w-q-1", "w-q-2"],
             answers=[dict(record=r["id"], question=q["text"], answer=f"a — {q['actions'][0]['text']}")
                      for r, q in zip(answered, _WISH_RECORDS)]),
        dict(kind="reread", icon="read", state="ran", title="The readers read again",
             said="on the story with your answers — nothing left open",
             rows=[dict(kind="source-decides", outcome="corrected", text="„reader“ → **member** in every criterion",
                        source="product/overview.md:31", word="member", became="")]),
        dict(kind="release", icon="release", state="now", title="Release",
             said="yours to release — the backlog runs it then")], story, answered,
        [dict(_action("release", "release", primary=True, text="the backlog runs it once released", story=_DRAFT),
              waits_on=[])])
    writing["steps"][0] = dict(words, said="Ben · 09:00")
    return {"w-1": dict(writing, id="w-1", words="readers may reserve a copy", by="Ben", files=[]), "w-2": asks,
            "w-3": dict(ready, id="w-3")}


def _decisions_all():
    return dict(records=[
        dict(id="q-1", kind="question", story="a-late-return-is-fined", stage="plan", path="product/epics/lending/q-1.md",
             place="decide", text="Is a fine charged **per day** or once per late return?",
             sections=[dict(heading="Why it asks", text="The story says *fined*, the glossary knows no `Fine` yet.")],
             actions=[_action("a", "answer", primary=True, text="per day, from the first day late", note="the desk's practice", option="a"),
                      _action("b", "answer", text="once per late return", option="b"),
                      _action("answer", "answer", open_="words", text="in your words", draft="answer:q-1",
                              choices=["neither", "it depends"])]),
        dict(id="a-1", kind="acceptance", story="the-desk-sees-the-queue", stage="document", place="decide",
             path="product/epics/reservations/a-1.md", text="Look at the desk's queue page.",
             sections=[dict(heading="What to look at", text="- the queue, oldest first\n- a reservation that expired")],
             actions=[_action("accept", "accept", primary=True), _action("correct it", "correct", open_="words",
                                                                         text="what is wrong", draft="correct:a-1")]),
        dict(id="q-2", kind="question", place="discover", path=".dca-factory/discovery/empty-shelves/q-2.md",
             text="Which readers find the shelves empty?",
             sections=[dict(heading="Why it asks", text="Your words say readers find no copy. Members, walk-ins and the school classes borrow differently — the report names one group's problem, and the epics it proposes follow from that.")],
             actions=[_action("answer", "answer", open_="words", text="in your words", draft="answer:q-2")]),
        *_WISH_RECORDS])


def _discover_all():
    return dict(store="product/discovery", working=[dict(id="r-3", topic="empty-shelves", state="waiting", words="readers find no copy", record=".dca-factory/discovery/empty-shelves/q-2.md"),
                         dict(id="r-6", topic="", state="running", words="the desk wants fewer phone calls", record="")],
                topics=[dict(topic="empty-shelves", title="Readers find the shelves empty", report="product/discovery/empty-shelves.md",
                             sections=[dict(heading="The problem", text="A reader comes for a book and finds **no copy**.")],
                             proposals=[dict(id="p-1", goal="Readers find a free copy", intent="fewer empty shelves",
                                             metric="CopyFound", domain_contact="the desk", epic=None,
                                             actions=[_action("make it an epic", "epic", creates=True, proposal="p-1")]),
                                        dict(id="p-2", goal="Readers reserve a copy", metric="CopyReserved", epic="reservations")],
                             description_changes=[dict(target="product", change="a reservation is a surface", why="the report's second finding",
                                                       actions=[_action("apply", "describe", primary=True)])],
                             actions=[_action("continue", "discover", open_="words", text="a question, a document, a wish",
                                              draft="discover:empty-shelves")])])


def _spec_all():
    criterion = dict(key="a-reader-borrows-a-free-copy", form="scenario", tests=["LendingTest.borrows"],
                     lines=["- a-reader-borrows-a-free-copy:", "- Given a free copy", "- When a reader borrows it", "- Then it is lent to them"],
                     changed_by=[], health=dict(proof="tested", missing=[], delivered_by=dict(story="a-reader-borrows-a-book")))
    changed = dict(key="a-loan-is-due-in-three-weeks", form="line", tests=[], lines=["- a-loan-is-due-in-three-weeks: a loan is due in three weeks"],
                   changed_by=[dict(verdict="changes", story="a-reader-renews-a-loan", title="A reader renews a loan", status="ready")],
                   health=dict(proof="untested", missing=[], delivered_by=None))
    return dict(shared_kernel=dict(model=[dict(kind="value object", terms=[dict(name="Money", shared=True, meaning="an amount in a currency", used_by=["lending"])])]),
                contexts=[dict(context="lending", subdomain="Core", purpose="who has which book until when", criteria=2,
                               model=[dict(kind="aggregate", terms=[dict(name="Loan", meaning="a book lent to a reader")]),
                                      dict(kind="value object", terms=[dict(name="Due date"), dict(name="Money", shared=True)]),
                                      dict(kind="concept", terms=[dict(name="Shelf")])],
                               features=[dict(feature="borrowing", rules=[dict(rule="A reader holds three loans at most.", criteria=[criterion, changed])],
                                              add=_action("add a criterion", "describe", open_="words", text="the criterion", draft="add:borrowing"))],
                               coming=[dict(status="ready", story="a-reader-renews-a-loan", keys=[dict(key="a-loan-renews-once")])],
                               health=dict(orphaned=0, untested=1, undelivered=1),
                               add=_action("add a feature", "describe", open_="words", text="the feature", draft="add:lending")),
                          dict(context="catalogue", subdomain="Supporting", purpose="which books the library has", criteria=0,
                               model=[], features=[], coming=[], health=None, add=None)])


def _story_all():
    return dict(epic="lending", title="A reader returns a book", row=ROWS[2], context="lending",
                signals=dict(acceptance=dict(waited=3000, outcome="correction", corrections=1), rework=1, mutation="71",
                             contradictions=1, fresh=1, repeated=0, findings={"ddd": 1}),
                path="product/epics/lending/a-reader-returns-a-book/story.md",
                actions=[_action("change this", "change", open_="words", text="what should change", draft="change:return")],
                sections=[dict(heading="Intent", text="A reader brings a book back and **owes nothing** more."),
                          dict(heading="Why it is not built yet", kind="blocked", text="It waits for `a-loan-has-a-due-date`.")],
                criteria_at=1,
                scenarios=[dict(key="a-returned-book-is-free", title="A returned book is free again", rule="A copy is lent or free.",
                                steps=[dict(word="Given", text="a lent copy"), dict(word="When", text="the reader returns it"),
                                       dict(word="Then", text="the copy is free")])],
                # the numbers as the factory keeps them: raw per stage, and each pass the story went through
                stages=dict(plan=dict(runs=1, seconds=190, tokens=800_000, cost=0.60, input=92, output=21_400, cache_write=88_000, cache_read=690_508,
                                      seconds_text="3 min", tokens_text="0.8 M", cost_text="$0.60", why=""),
                            test=dict(runs=1, seconds=242, tokens=1_200_000, cost=0.90, input=120, output=36_200, cache_write=101_500, cache_read=1_062_180,
                                      seconds_text="4 min", tokens_text="1.2 M", cost_text="$0.90", why=""),
                            build=dict(runs=2, seconds=400, tokens=2_000_000, cost=1.50, input=240, output=64_800, cache_write=190_300, cache_read=1_744_660,
                                       seconds_text="6 min", tokens_text="2.0 M", cost_text="$1.50", why="the gate refused once")),
                passes=[dict(label="first", start="2026-11-03T09:02:00Z", seconds=660, tokens=3_600_000, stages=["plan", "test", "build"]),
                        dict(label="again", start="2026-11-03T09:21:00Z", seconds=125, tokens=400_000, stages=["build"])],
                models=["the profile's model"])


def _part_all():
    # seven sections, some long — a part is read as a document beside its sections (WP-183)
    long = ("The desk lends books to readers and takes them back. A reader holds three loans at most; a loan runs three "
            "weeks and renews once. What the desk sees first is what waits: a return to book in, a reservation to hand "
            "out, a fine to settle. ")
    return dict(path="product/overview.md", sections=[
        dict(heading="What and for whom", text=long * 2 + "\n\n- the desk\n- the readers"),
        dict(heading="Surfaces", text="- the desk's screen, in the library\n- a reader's page, on a phone"),
        dict(heading="How it works", text=long * 3),
        dict(heading="Look and feel", text="Quiet, legible at arm's length; the desk's actions one press away."),
        dict(heading="Qualities", text="- a return books in within a second\n- nothing is lost when the network drops"),
        dict(heading="Not part of the product", text="Buying books, a catalogue search across libraries."),
        dict(heading="Open questions", text=long)])


def _empty():
    return dict(
        status=dict(project="a-new-project", worker=None, worker_text="nobody holds the checkout", ended=None, rows=[],
                    now=[dict(column="backlog", count=0, line="nothing released"), dict(column="run", count=0, line="of 1 place"),
                         dict(column="decide", count=0, line="nothing waits"), dict(column="delivered", count=0, total=0, percent=0, line="0 %")],
                    waiting=[], running=[], queue=dict(ready=[], blocked=0), delivered_order=[], delivered=0, total=0,
                    findings=[], entries=dict(wish=WISH_ENTRY), description=[], epics=[], journeys=[], delivered_curve=[], signals=None),
        requests=dict(requests=[], wishes=[], counts={}, counts_text=""),
        decisions=dict(records=[]),
        discover=dict(topics=[], working=[], store="product/discovery"),
        spec=dict(contexts=[], shared_kernel=None),
        story=dict(epic="", title="", row={}, path="", actions=[], sections=[], scenarios=[], stages={}),
        part=dict(path="product/overview.md", sections=[]))


FIXTURES = {
    "all-states": dict(status=_status_all(), requests=_requests_all(), decisions=_decisions_all(), discover=_discover_all(),
                       spec=_spec_all(), story=_story_all(), wish=_wish_all(), epic={}, part=_part_all(), output={}, **{"spec-delta": {}}),
    "empty": _empty(),
}


#: The views a fixture holds per id: one canned view for each id it knows.
BY_ID = ("wish",)


def view(fixture, name, view_id=""):
    """The canned view, a copy — or None where the fixture has none; a view held per id, the one of that id."""
    views = FIXTURES.get(fixture) or {}
    found = views.get(name)
    if name in BY_ID:
        found = (found or {}).get(view_id)
    return copy.deepcopy(found) if found is not None else None


def sketch_png(width=360, height=240):
    """The picture a fixture's wish was handed: a plain sheet with three rows, drawn here so a fixture keeps no file."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    rows = []
    for y in range(height):
        line = bytearray([0])
        for x in range(width):
            edge = 20 <= x < width - 20 and any(top <= y < top + 52 for top in (24, 92, 160))
            border = edge and (x in (20, width - 21) or y in (24, 75, 92, 143, 160, 211))
            cover = edge and 32 <= x < 58 and any(top + 10 <= y < top + 42 for top in (24, 92, 160))
            line += bytes((28, 36, 51) if border else (231, 217, 184) if cover else (251, 250, 246))
        rows.append(bytes(line))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")
