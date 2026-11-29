"""A story's review record, `<story>/review.md` beside its `decisions/`: front matter with the digest it was made on
and each reader's state, and one table row per finding. A `source-decides` row is checked here, never believed: its
cited anchor must resolve in its file and its section hold the cited word (`citations.py`), or the row counts as open.
A review is held to the contract it was made under: the story's release stamp, else the profile's."""

from __future__ import annotations

import os
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter, read_text
from ....domain.model.profile_facts import ContractNumber
from ....domain.model.story_review import ReviewFacts, ReviewStanding, StoryReview, StoryRisk
from ....domain.model.story_words import Detail
from .citations import source_fails
from .story_layout import APPROVED_CONTRACT_KEY, review_digest, story_digest
from .....contract import CONTRACT

REVIEW_FILE = "review.md"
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
    return ReviewFacts(approved, read_review(cwd, path, (digest, story_digest(story_path)), held_to, definition),
                       Detail(digest))


def read_review(cwd: str, path: str, digests: typing.Tuple[str, ...], held_to: int = CONTRACT,
                definition: str = "") -> StoryReview:
    """The review at <path> against the story now — made on any of <digests>: the review digest, which leaves the
    applied answers out, or the whole story's, which a review written before that names."""
    front, body = read_front_matter(path)
    states = reader_states(front.get("readers"))
    standing = ReviewStanding.STALE if str(front.get("digest", "")).strip() not in digests \
        else ReviewStanding.NOT_RUN if not states or any(state != "ran" for state in states) else ReviewStanding.READ
    return StoryReview(standing, tuple(Detail(row) for row in open_rows(cwd, body, held_to, definition)))


def reader_states(readers: typing.Any) -> typing.List[str]:
    """Each reader's state as written under `readers:` — a map, or the `name: state` lines the front-matter reader
    hands back as a list."""
    if isinstance(readers, dict):
        return [str(v).strip().lower() for v in readers.values()]
    if isinstance(readers, list):
        return [str(item).partition(":")[2].strip().lower() for item in readers if ":" in str(item)]
    return []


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


def open_rows(cwd: str, body: str, held_to: int = CONTRACT, definition: str = "") -> typing.List[str]:
    """Each row that leaves something to ask, as `<n>: <why>` — and a row whose round, reader or verdict the thread
    could not read."""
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
