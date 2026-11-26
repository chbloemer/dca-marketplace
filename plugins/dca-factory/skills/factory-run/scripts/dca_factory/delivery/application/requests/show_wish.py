"""Show one wish as a thread (WP-234): from the person's words through the draft, its readers and the questions they
left to the release — read from the request, the draft, `review.md` beside it and the records that name the request.
Every text, order and state is decided here; a page draws it."""

from __future__ import annotations

import dataclasses
import datetime
import typing

from ....building_blocks import UseCase
from ...domain.model.handed_file import FileRefused, HandedFileId
from ..decisions.list_decisions import inbox_record, record_waits
from ..shared.actions import make_action
from ..shared.decision_inbox import DecisionInbox
from ..shared.handed_file_store import HandedFileStore
from ..shared.requests import ID_WORD, PENDING, MadeItems, RequestFacts, RequestRefused, RequestStore
from ..shared.story_repository import StoryRepository
from ..shared.wish_sources import Facts, WishSources
from ..status.texts import parse_time, took_text

Model = typing.Dict[str, typing.Any]

#: The readers of a story in the order they read, each as its step names it, and the glyph it is drawn with.
READERS = (("comprehension", "explains it back", "read"), ("critic", "checks it against the sources", "critic"),
           ("scout", "reads the project's code the change reaches", "critic"))
#: What each reader is given, as its step says it.
GIVEN = {"comprehension": "a fresh context, the story alone",
         "critic": "the story, the glossary, the spec, the profile, the code files the story names, the rules",
         "scout": "the story, the designed domain and the project's own code as far as the change reaches"}
#: What a row ended in, as the thread names it: corrected from a source, or asked of the person.
OUTCOME = {"corrected": "corrected", "asked": "asked", "answered": "asked"}


class WishNotFound(RequestRefused):
    """No wish, pending or worked, with this id."""


@dataclasses.dataclass(frozen=True)
class ShowWishQuery:
    wish: str


class ShowWishInputPort(UseCase[ShowWishQuery, Model], typing.Protocol):
    """One wish as a thread."""


def file_href(wish: str, name: str) -> str:
    """Where the page reads a file of the wish's: the wish's own file route, by the name the factory kept it under."""
    return f"wish-file?wish={wish}&name={name}"


class ShowWishUseCase(ShowWishInputPort):
    """`factory.sh requests --wish <id>`, `/api/view/wish/<id>`."""

    def __init__(self, store: RequestStore, made: MadeItems, sources: WishSources, inbox: DecisionInbox,
                 stories: StoryRepository, files: HandedFileStore,
                 now: typing.Callable[[], datetime.datetime]) -> None:
        self._store, self._made, self._sources = store, made, sources
        self._inbox, self._stories, self._files, self._now = inbox, stories, files, now

    def execute(self, query: ShowWishQuery) -> Model:
        request = find_wish(self._store, query.wish)
        wish_id, state = request["id"], request["state"]
        records = self._records(wish_id)
        draft = self._draft(request, records)
        review = self._sources.review(draft["path"]) if draft else None
        handed = self._handed(request, draft)
        steps = wish_steps(request, draft, review, records, handed)
        waiting = [r["id"] for r in records if record_waits(r["state"])]
        released = draft is not None and draft["status"] not in ("", "draft")
        rounds = len({str(r.get("round") or "1") for r in (review or {}).get("readings", [])}
                     | {str(r.get("round") or "1") for r in (review or {}).get("rows", [])}) if review else 0
        actions = []
        if draft and not released and state in ("waiting", "done"):
            release = make_action(self._stories.names_story, text="the backlog runs it once released",
                                  skill=f"/factory-backlog release {draft['id']}", label="release", primary=True)
            actions.append(dict(release, waits_on=waiting))
        if state in ("running", "queued"):
            actions.append(dict(label="output", primary=False, creates=False, text="what the writing does now",
                                request=dict(kind="follow", fields=dict(request=wish_id)), skill=""))
        return dict(id=wish_id, kind="wish", state="released" if released else state,
                    state_text=state_text(state, released, waiting, draft, request),
                    words=str(request.get("words") or ""), by=str(request.get("by") or ""),
                    asked=str(request.get("asked") or ""), files=handed,
                    figures=dict(took=self._took(request), rounds=f"{rounds} of 2" if rounds else ""),
                    story=story_model(draft, records, wish_id) if draft else None,
                    steps=steps, records=records, actions=actions)

    def _records(self, wish_id: str) -> typing.List[Model]:
        pending = [r for r in self._store.all() if r["state"] in PENDING]
        found = [dict(inbox_record(facts, self._stories.names_story, pending), answer=answer_text(facts))
                 for facts in self._inbox.records()
                 if facts["error"] is None and str(facts.get("request") or "") == wish_id]
        return sorted(found, key=lambda r: r["path"])

    def _draft(self, request: RequestFacts, records: typing.Sequence[Model]) -> typing.Optional[Facts]:
        for path in str(request.get("wrote") or "").split():
            draft = self._sources.draft(path)
            if draft:
                return draft
        for story in (str(request.get("story") or ""),) + tuple(r["story"] for r in records):
            draft = self._sources.draft_of(story) if story and ID_WORD.match(story) else None
            if draft:
                return draft
        return None

    def _handed(self, request: RequestFacts, draft: typing.Optional[Facts]) -> typing.List[Model]:
        kept_by_story = set(draft["files"]) if draft else set()
        handed = []
        for word in str(request.get("files") or "").split():
            try:
                ref = self._files.find(HandedFileId(word))
            except FileRefused:
                continue
            if ref is None:
                continue
            name = ref.name.value
            handed.append(dict(name=name, kind="image" if ref.kind.picture else "file",
                               href=file_href(request["id"], name),
                               kept="story" if name in kept_by_story else "request"))
        known = {f["name"] for f in handed}
        for name in sorted(kept_by_story - known):
            handed.append(dict(name=name, kind=kind_by_name(name), href=file_href(request["id"], name), kept="story"))
        return handed

    def _took(self, request: RequestFacts) -> str:
        start = parse_time(str(request.get("started") or request.get("asked") or ""))
        end = parse_time(str(request.get("worked") or "")) or (self._now() if request["state"] == "running" else None)
        return took_text((end - start).total_seconds()) if start and end and end > start else ""


def find_wish(store: RequestStore, wish_id: str) -> RequestFacts:
    """The wish with this id — pending, or the note of one worked —; WishNotFound otherwise."""
    if not ID_WORD.match(wish_id or ""):
        raise WishNotFound(f"{wish_id!r} is no request's id")
    for request in list(store.all()) + list(store.done()):
        if request["id"] == wish_id:
            if request.get("kind") != "wish":
                raise WishNotFound(f"{wish_id} is a {request.get('kind', '?')} request, no wish")
            return request
    raise WishNotFound(f"no wish {wish_id} — waiting, writing or worked")


def answer_text(facts: Facts) -> str:
    """What a person answered, in words: the option they took with its text, or their own words — '' while open."""
    given = str((facts.get("answer") or {}).get("answer") or "").strip()
    if not given:
        return ""
    option = next((o for o in facts.get("options") or [] if str(o["key"]).lower() == given.lower()), None)
    return f"{option['key']} — {option['text']}" if option else given


def kind_by_name(name: str) -> str:
    return "image" if name.lower().rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "gif", "webp") else "file"


def state_text(state: str, released: bool, waiting: typing.Sequence[str], draft: typing.Optional[Facts],
               request: RequestFacts) -> str:
    if released:
        return "released — the backlog runs it"
    if state == "waiting" or waiting:
        return f"asks you — {len(waiting)} question{'s' if len(waiting) != 1 else ''}" if waiting else "asks you back"
    if state == "done":
        return f"ready to release — a draft {draft['kind']}" if draft else "wrote nothing new"
    if state == "failed":
        return " ".join(str(request.get("error") or "failed").split())[:160]
    return {"queued": "waits its turn", "running": "writing"}.get(state, state)


def story_model(draft: Facts, records: typing.Sequence[Model], wish_id: str) -> Model:
    """The draft as the thread shows it beside the steps."""
    return dict(id=draft["id"], kind=draft["kind"], title=draft["title"], epic=draft["epic"], context=draft["context"],
                status=draft["status"], path=draft["path"],
                criteria=[dict(c, open="") for c in draft["criteria"]],
                files=[dict(name=n, href=file_href(wish_id, n)) for n in draft["files"]])


def record_of(row: Facts, records: typing.Sequence[Model]) -> str:
    """The record a row became, by the number the row names (`record: 01`) — '' where it names none."""
    number = str(row.get("record") or "").strip().strip("`")
    if not number:
        return ""
    return next((r["id"] for r in records if r["path"].rstrip("/").endswith(f"/decisions/{number}.md")
                 or r["id"] == number), "")


def row_model(row: Facts, records: typing.Sequence[Model]) -> Model:
    kind = str(row.get("kind") or "").lower()
    source = str(row.get("source") or "").strip("` ")
    return dict(kind="source-decides" if kind == "source-decides" else "open",
                outcome=OUTCOME.get(str(row.get("became") or "").lower(), "asked"),
                text=str(row.get("proposed") or ""), source="" if source in ("", "—", "-") else source,
                word="" if str(row.get("cites") or "").strip("` ") in ("", "—", "-") else str(row.get("cites")).strip("` "),
                became=record_of(row, records))


def wish_steps(request: RequestFacts, draft: typing.Optional[Facts], review: typing.Optional[Facts],
               records: typing.Sequence[Model], handed: typing.Sequence[Model]) -> typing.List[Model]:
    """The moments of a wish, one step each — a moment the files do not show yet stands `next`."""
    state = request["state"]
    at = str(request.get("asked") or "")
    pictures = len(handed)
    steps: typing.List[Model] = [dict(
        kind="words", icon="words", state="done", title="Your wish",
        said=" · ".join(p for p in (str(request.get("by") or ""), at.replace("T", " ")[11:16],
                                    f"{pictures} file{'s' if pictures != 1 else ''} beside the words" if pictures else "")
                        if p))]
    if draft is None:
        steps.append(dict(kind="written", icon="write", state={"running": "running", "failed": "waiting"}.get(state, "next"),
                          title="Written as a draft", said="the backlog skill reads the description and the glossaries",
                          lines=[]))
    else:
        where = " · ".join(p for p in (f"in {draft['context']}" if draft["context"] else "",
                                       f"under the epic {draft['epic']}" if draft["epic"] else "") if p)
        steps.append(dict(kind="written", icon="write", state="done", title=f"Written as a draft {draft['kind']}",
                          said=where, lines=[f"{len(draft['criteria'])} criteria"] if draft["criteria"] else []))
    if draft is not None and draft["kind"] != "story":
        steps.append(release_step(draft, records, state))
        return steps
    readings = (review or {}).get("readings", [])
    rows = (review or {}).get("rows", [])
    states = (review or {}).get("readers", {})
    running = state == "running"
    for name, does, icon in READERS:
        if review is not None and name not in states:
            continue
        step: Model = dict(kind="reader", reader=name, icon=icon, title=f"{reader_title(name)} {does}",
                           said=GIVEN[name])
        if review is None:
            step["state"] = "running" if running and draft is not None else "next"
        elif states.get(name) != "ran":
            step.update(state="waiting", said=f"{GIVEN[name]} · did not run — the review names it `not run`")
        else:
            step["state"] = "ran"
            reading = next((r for r in readings if str(r.get("round") or "1") == "1"
                            and str(r.get("reader") or "").lower() == name), None)
            if reading:
                verdict = str(reading.get("verdict") or "same").lower()
                step.update(paraphrase=str(reading.get("paraphrase") or ""),
                            verdict="differs" if verdict.startswith("differ") else "same",
                            differs=str(reading.get("differs") or "").strip("— -"),
                            became=record_of(reading, records))
            mine = [row_model(r, records) for r in rows if str(r.get("round") or "1") == "1"
                    and (str(r.get("reader") or "critic").lower() == name)]
            if name != "comprehension" or mine:
                step["rows"] = mine
            if name == "critic":
                place, _, why = str(review.get("risk") or "").partition("—")
                if place.strip():
                    step["risk"] = dict(place=place.strip(), why=why.strip())
        steps.append(step)
    asked = [r for r in records]
    if asked or review is not None:
        waiting = [r["id"] for r in asked if record_waits(r["state"])]
        count = len(asked)
        steps.append(dict(kind="questions", icon="ask", round=1,
                          state="waiting" if waiting else "done" if asked else "done",
                          title=f"{count_word(count)} question{'s' if count != 1 else ''} for you" if count
                          else "No question for you",
                          said="the readers could not settle these from the sources — answer them, then they read "
                               "again" if waiting else "answered — the answers stand in the story" if asked
                               else "the sources settled every row",
                          records=[r["id"] for r in asked],
                          answers=[dict(record=r["id"], question=r["text"].split(" → ")[0], answer=r["answer"])
                                   for r in asked if not record_waits(r["state"])]))
    second = [row_model(r, records) for r in rows if str(r.get("round") or "1") == "2"]
    reread = any(str(r.get("round") or "1") == "2" for r in readings) or bool(second)
    if asked or reread:
        steps.append(dict(kind="reread", icon="read", state="ran" if reread else "running" if running and not
                          any(record_waits(r["state"]) for r in records) else "next",
                          title="The readers read again",
                          said="on the story with your answers — at most one more round; an unchanged story is never "
                               "read twice", rows=second))
    if draft is not None:
        steps.append(release_step(draft, records, state))
    else:
        steps.append(dict(kind="release", icon="release", state="next", title="Release",
                          said="the backlog runs it once released"))
    return steps


def release_step(draft: Facts, records: typing.Sequence[Model], state: str) -> Model:
    released = draft["status"] not in ("", "draft")
    open_ = any(record_waits(r["state"]) for r in records)
    return dict(kind="release", icon="release",
                state="done" if released else "now" if state == "done" and not open_ else "next",
                title="Released" if released else "Release",
                said=f"status: {draft['status']} — the backlog runs it" if released
                else "yours to release — the backlog runs it then" if state == "done" and not open_
                else "the backlog runs it once released")


def reader_title(name: str) -> str:
    return {"comprehension": "Reader 1", "critic": "Reader 2", "scout": "Reader 3"}[name]


def count_word(n: int) -> str:
    return ("One", "Two", "Three", "Four", "Five")[n - 1] if 1 <= n <= 5 else str(n)
