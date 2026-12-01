"""A story's review record, `<story>/review.md` beside its `decisions/`: front matter with the digest it was made on
and each reader's state, and one table row per finding. A `source-decides` row is checked here, never believed: its
cited anchor must resolve in its file and its section hold the cited word (`citations.py`), or the row counts as open.
A review is held to the contract it was made under: the story's release stamp, else the profile's. A review made before
the anchors cites `<file>:<line>`; where the cited word has moved to another line of that file, the review was made on
an earlier text of its source and is stale like one made on an earlier text of the story — the readers read again."""

from __future__ import annotations

import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter, read_text
from ....domain.model.profile_facts import ContractNumber
from ....domain.model.story_review import ReviewFacts, ReviewStanding, StoryReview, StoryRisk
from ....domain.model.story_words import Detail
from .citations import line_moved, source_fails
from .story_layout import APPROVED_CONTRACT_KEY, review_digest, story_digest
from .....contract import CONTRACT
from .....sharedkernel.adapter.outgoing.platform.processes import host_platform

REVIEW_FILE = "review.md"
#: The contract from which a review carries what the code says, not only what the readers read (WP-243 #6 #11 #42):
#: per criterion whether it holds today, which gate host proves it and which existing tests pin what it changes
#: (`## Criteria`), and what a criterion uses that the code lacks with the story that builds it (`## Uses`). A review
#: made under an older contract is read as before.
EVIDENCE_CONTRACT = 46
#: What a `proven-on` cell may say for a criterion every gate host proves.
ANY_HOST = "any"
#: The states a row ends in that leave nothing to ask.
SETTLED = ("corrected", "answered")


def review_facts(cwd: str, story_path: str,
                 profile: typing.Optional[typing.Mapping[str, typing.Any]] = None) -> ReviewFacts:
    """The contract the story at <story_path> was released under and its review record, read under the contract it
    was made under — the release stamp, else the <profile>'s, else the gate's — with the profile's
    `symbolDefinition:` where it names how a code symbol is declared."""
    front = read_front_matter(story_path)[0]
    stamp = str(front.get(APPROVED_CONTRACT_KEY, "")).strip()
    approved = ContractNumber(int(stamp)) if stamp.isdigit() else None
    path = os.path.join(os.path.dirname(story_path), REVIEW_FILE)
    digest = review_digest(story_path)
    if not os.path.isfile(path):
        return ReviewFacts(approved, None, Detail(digest))
    declared = str((profile or {}).get("contract", "")).strip()
    held_to = approved.value if approved is not None else int(declared) if declared.isdigit() else CONTRACT
    definition = str((profile or {}).get("symbolDefinition", "") or "").strip()
    review = read_review(cwd, path, (digest, story_digest(story_path)), held_to, definition)
    if held_to >= EVIDENCE_CONTRACT:
        review = StoryReview(review.standing, review.open_rows + tuple(
            Detail(row) for row in evidence_rows(cwd, story_path, path, gate_platforms(profile or {}), definition)))
    return ReviewFacts(approved, review, Detail(digest))


def gate_platforms(profile: typing.Mapping[str, typing.Any]) -> typing.Tuple[str, ...]:
    """The platforms the factory's gate hosts run on: the profile's `gate.platforms:` (comma-separated), else the
    platform of the host reading it."""
    named = [word.strip().lower() for word in str(profile.get("gate.platforms", "") or "").split(",") if word.strip()]
    return tuple(named) or (host_platform(),)


def section_text(body: str, title: str) -> str:
    """The text under `## <title>` up to the next `## ` heading — empty where the story has none."""
    found = re.search(rf"^##\s+{re.escape(title)}\s*$(.*?)(?=^##\s|\Z)", body, re.M | re.S | re.I)
    return found.group(1) if found else ""


def criterion_keys(body: str) -> typing.List[str]:
    """The story's criterion keys — each `#### <key>` heading's first word."""
    return [m.group(1) for m in re.finditer(r"^####\s+`?([\w.-]+)", body, re.M)]


def listed(value: typing.Any) -> typing.List[str]:
    """A front-matter list, or a comma-separated line, as its words."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").strip("[]").split(",")
    return [str(item).strip().strip("'\"") for item in items if str(item).strip()]


def cells(cell: str) -> typing.List[str]:
    """A cell's comma-separated entries, `—`/`-`/empty for none."""
    return [part.strip().strip("`") for part in cell.split(",") if part.strip().strip("`") not in ("", "—", "-")]


def evidence_rows(cwd: str, story_path: str, review_path: str, platforms: typing.Sequence[str],
                  definition: str = "") -> typing.List[str]:
    """What the review's code evidence leaves to ask, as `<where>: <why>` — the scout's `## Criteria` table must name
    every criterion; a criterion holding today, a criterion no gate host proves and a use the code lacks each need a
    decision record the person answered (`record`) — a dependency named under `depends_on:` settles a use too —; a
    test that pins a changed output must stand under the story's `## Changed expectations`; and each code anchor must
    resolve. Read only where the scout ran: a review whose scout did not run says so already."""
    front, body = read_front_matter(review_path)
    readers = front.get("readers")
    if not isinstance(readers, dict) or str(readers.get("scout", "")).strip().lower() != "ran":
        return []
    story_front, story_body = read_front_matter(story_path)
    records = os.path.join(os.path.dirname(story_path), "decisions")

    def answered(row: typing.Dict[str, str]) -> bool:
        number = row.get("record", "").strip().strip("`")
        return number not in ("", "—", "-") and os.path.isfile(os.path.join(records, f"{number}.md"))

    found: typing.List[str] = []
    if "## criteria" not in body.lower():
        return ["criteria: the scout's `## Criteria` table is missing — per criterion holds-today, proven-on, "
                "pinned-by"]
    rows = rows_of(body, "criteria")
    named = {row.get("key", "").strip("` ") for row in rows}
    found += [f"criteria: {key} has no row — the scout says whether it holds today, which host proves it and which "
              f"tests pin it" for key in criterion_keys(story_body) if key not in named]
    changed = section_text(story_body, "Changed expectations")
    for row in rows:
        key, holds = row.get("key", "?").strip("` "), row.get("holds-today", "").strip()
        if not holds.lower().startswith("red"):
            why = source_fails(cwd, holds.strip("`"), holds.strip("`").rpartition("#")[2], EVIDENCE_CONTRACT,
                               definition) if "#" in holds else "names neither `red: <why>` nor a code anchor"
            if why:
                found.append(f"criteria {key}: holds-today {why}")
            elif not answered(row):
                found.append(f"criteria {key}: holds today ({holds}) — a question for the person: drop it, make it "
                             f"show what is new, or turn the item into a task; its answered record under `record`")
        host = row.get("proven-on", "").strip().strip("`").lower()
        if host not in (ANY_HOST, *platforms) and not answered(row):
            found.append(f"criteria {key}: proven on {host or 'no host named'}, which no gate host runs "
                         f"({', '.join(platforms)}) — ask how it is proven (by hand, in CI) and name the answered "
                         f"record under `record`")
        for test in cells(row.get("pinned-by", "")):
            symbol = test.rpartition("#")[2]
            why = source_fails(cwd, test, symbol, EVIDENCE_CONTRACT, definition) if "#" in test \
                else "is no code anchor `<file>#<test>`"
            if why:
                found.append(f"criteria {key}: pinned-by {test} {why}")
            elif not re.search(rf"(?<![\w-]){re.escape(symbol)}(?![\w-])", changed):
                found.append(f"criteria {key}: {test} asserts an output the story changes and is not named under "
                             f"`## Changed expectations`")
    depends = {d.lower() for d in listed(story_front.get("depends_on"))}
    for row in rows_of(body, "uses"):
        uses, builder = row.get("uses", "?"), row.get("built-by", "").strip().strip("`")
        if builder.lower() in depends or answered(row):
            continue
        found.append(f"uses {uses}: the code lacks it and "
                     + (f"{builder} builds it, which `depends_on:` does not name" if builder not in ("", "—", "-")
                        else "no story is named to build it") + " — name the dependency or answer the question")
    return found


def read_review(cwd: str, path: str, digests: typing.Tuple[str, ...], held_to: int = CONTRACT,
                definition: str = "") -> StoryReview:
    """The review at <path> against the story now — made on any of <digests>: the review digest, which leaves the
    applied answers out, or the whole story's, which a review written before that names."""
    front, body = read_front_matter(path)
    states = reader_states(front.get("readers"))
    moved = moved_rows(cwd, body, held_to)
    standing = ReviewStanding.STALE if str(front.get("digest", "")).strip() not in digests or moved \
        else ReviewStanding.NOT_RUN if not states or any(state != "ran" for state in states) else ReviewStanding.READ
    return StoryReview(standing, tuple(Detail(row) for row in open_rows(cwd, body, held_to, definition)),
                       tuple(Detail(row) for row in moved))


def reader_states(readers: typing.Any) -> typing.List[str]:
    """Each reader's state as written under `readers:` — the map of indented `name: state` lines."""
    return [str(v).strip().lower() for v in readers.values()] if isinstance(readers, dict) else []


def rows_of(body: str, section: str = "findings") -> typing.List[typing.Dict[str, str]]:
    """The table under `## <section>` (`## Findings` by default), one dict per row by its lowercased header."""
    rows: typing.List[typing.Dict[str, str]] = []
    header: typing.List[str] = []
    inside = False
    for line in body.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower() == section
            continue
        if not inside or not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not header:
            header = [cell.lower() for cell in cells]
        elif not set("".join(cells)) <= set("-: "):
            rows.append(dict(zip(header, cells)))
    return rows


#: What a row's round, reader and a reading's verdict may say — the wish's thread reads them as written.
ROUNDS = ("", "1", "2")
READER_NAMES = ("", "comprehension", "critic", "scout")
VERDICTS = ("same", "differs")


def checked_rows(body: str) -> typing.List[typing.Dict[str, str]]:
    """The `source-decides` rows whose source the gate checks: every one not answered by the person."""
    return [row for row in rows_of(body) if row.get("kind", "").lower() == "source-decides"
            and row.get("became", "").lower() != "answered"]


def moved_rows(cwd: str, body: str, held_to: int = CONTRACT) -> typing.List[str]:
    """Each checked row of a review made before the anchors whose cited word has left its `<file>:<line>` for another
    line of that file, as `<n>: <where it stands now>` — the review was made on an earlier text of that source."""
    found = []
    for row in checked_rows(body):
        source, word = row.get("source", "").strip().strip("`"), row.get("cites", "").strip().strip("`")
        now = line_moved(cwd, source, word, held_to)
        if now:
            found.append(f"{row.get('#', '?')}: cites `{word}` on {source}, which stands on line {now} now")
    return found


def open_rows(cwd: str, body: str, held_to: int = CONTRACT, definition: str = "") -> typing.List[str]:
    """Each row that leaves something to ask, as `<n>: <why>` — and a row whose round, reader or verdict the thread
    could not read. A row whose cited line moved is none of them: it makes the review stale (`moved_rows`)."""
    found = []
    for reading in rows_of(body, "readings"):
        if reading.get("round", "") not in ROUNDS[1:] or reading.get("verdict", "").lower() not in VERDICTS:
            found.append(f"reading {reading.get('round', '?')}: round 1 or 2, verdict same or differs")
    for row in rows_of(body):
        if row.get("round", "") not in ROUNDS or row.get("reader", "").lower() not in READER_NAMES:
            found.append(f"{row.get('#', '?')}: round 1 or 2, reader comprehension, critic or scout")
        number, kind, became = row.get("#", "?"), row.get("kind", "").lower(), row.get("became", "").lower()
        if became == "answered":
            continue
        if kind == "source-decides":
            if line_moved(cwd, row.get("source", "").strip().strip("`"), row.get("cites", ""), held_to):
                continue
            why = source_fails(cwd, row.get("source", ""), row.get("cites", ""), held_to, definition)
            if why:
                found.append(f"{number}: {why}")
            elif became not in SETTLED:
                found.append(f"{number}: the source decides, the story is not corrected yet")
        elif became not in SETTLED:
            found.append(f"{number}: open — {row.get('proposed', '') or 'a question for the person'}")
    return found


def review_risk(story_path: str) -> StoryRisk:
    """The placement `review.md` beside the story names in its `risk:` line — unplaced without one."""
    path = os.path.join(os.path.dirname(story_path), REVIEW_FILE)
    if not os.path.isfile(path):
        return StoryRisk.UNPLACED
    word = str(read_front_matter(path)[0].get("risk", "")).strip().lower().split(" ")[0]
    return next((risk for risk in StoryRisk if risk.value and risk.value == word), StoryRisk.UNPLACED)
