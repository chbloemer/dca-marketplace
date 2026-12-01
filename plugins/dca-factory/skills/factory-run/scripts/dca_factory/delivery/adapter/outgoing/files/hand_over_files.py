"""A stage's hand-over as the factory reads it — the one parser of what a hand-over says to the gate and the runner.

A hand-over begins with its block, front matter read by the one front-matter reader, and the stage table says which
fields a stage's block carries (`carries:` in its stage file):

    ---
    brief: 3f2a9c01d4e7
    needs_human:
    - S-1-01
    contradiction: the criterion says empty and the rule says one item at least
    applied:
    - S-1-02
    back: test-defect
    verdict: changes-requested
    causes:
    - two writers of the cart; one now, in CartRepository
    documents:
      README.md: read after the change, the build's test CartTest
      none: the tech description, nothing in it changed
    undocumented:
      Lieferzone: the glossary of shipping, which has none yet
    ---

    # Build — S-1
    …

A field absent is empty; a field the stage does not carry is never read (`undeclared`); an entry no field can take is
`malformed` — a word where this story's record id belongs, a refusal class the table does not know. The prose under
the block is the stage's account to a person: nothing the factory decides is read from it.

From `HAND_OVER_BLOCK_CONTRACT` on, this is all there is. A hand-over of a story held to an older contract (its plan came
about under one — `plan_origin`) is read by its block where it has one, else as it was written then: the `## needs-human`
section with its `decision:` lines, the `verdict:`, `back:`, `brief:` and `cause:` lines, the `## Documents updated`
table and the `## Not documented` section. Those older readings live here and nowhere else."""

from __future__ import annotations

import os
import re
import typing

from .....contract import CONTRACT
from .....sharedkernel.adapter.outgoing.markdown.front_matter import (
    FrontValue, GateError, MarkdownError, parse_front, read_text, split_front)
from .....sharedkernel.adapter.outgoing.markdown.sections import fields_of, section_of
from .....sharedkernel.adapter.outgoing.profile.profile_files import declared_contract
from ....application.shared.pipeline_workflow import workflow
from ....domain.model.decision_record import RecordId
from ....domain.model.hand_over import (
    DocumentClaim, HAND_OVER_BLOCK_CONTRACT, HandOverBlock, HandOverField, OpenTerm)
from ....domain.model.profile_facts import ContractNumber
from ....domain.model.stage import RefusalClass, StageName
from ....domain.model.story_words import Detail, Place
from ..pipeline.stage_rows import stage_files
from .delivery_files import proposal_words
from .kept_files import bare_path, row_cells
from .plan_stamp import plan_origin

#: The key a document entry names when nothing needed updating: its value says what was read to know it.
NOTHING_UPDATED = "none"


# --- the contract a story's hand-overs are read under ----------------------------------------------------------------

def profile_contract() -> ContractNumber:
    """The contract the project's profile declares, else the gate's own."""
    declared = declared_contract()
    return ContractNumber(int(declared) if declared.isdigit() else CONTRACT)


def hand_over_contract(runs: str, story_id: str, profile: typing.Optional[ContractNumber] = None) -> ContractNumber:
    """The contract the story's hand-overs are read under: the profile's (<profile>, else the one the places were read
    with), never a later one than the story's plan came about under."""
    held = profile if profile is not None else profile_contract()
    return plan_origin(runs, story_id).held_to(held)


def block_contract(contract: ContractNumber) -> bool:
    """Whether hand-overs under <contract> are their block alone."""
    return contract.value >= HAND_OVER_BLOCK_CONTRACT.value


# --- the parser ------------------------------------------------------------------------------------------------------

def carried(stage: StageName) -> typing.Tuple[HandOverField, ...]:
    """The fields the stage table says <stage>'s hand-over carries."""
    found = workflow().stage(stage)
    return found.carries if found is not None else ()


def read_hand_over(text: str, stage: StageName, place: Place, story_id: str, contract: ContractNumber) -> HandOverBlock:
    """What the hand-over <text> of <stage> says to the factory, under <contract>: its block's fields the stage carries
    — and under an older contract, for a hand-over without a block, its sections and lines as they were read then."""
    split = split_front(text)
    if split is None and not block_contract(contract):
        return _older(text, stage, place)
    if split is None:
        return HandOverBlock(stage, place)
    try:
        front, _body = parse_front(text, place.value)
    except MarkdownError as error:
        return HandOverBlock(stage, place, malformed=(Detail(str(error)),))
    return _block(front, stage, place, story_id)


def hand_over_at(path: str, stage: StageName, story_id: str,
                 contract: typing.Optional[ContractNumber] = None) -> typing.Optional[HandOverBlock]:
    """The hand-over at <path> as <stage> wrote it for <story_id>, None where there is none — read under <contract>,
    else the one the story's hand-overs are read under (`hand_over_contract`)."""
    if not os.path.isfile(path):
        return None
    try:
        text = read_text(path)
    except GateError:
        return None
    runs = os.path.dirname(os.path.dirname(path))
    held = contract if contract is not None else hand_over_contract(runs, story_id)
    return read_hand_over(text, stage, Place(path), story_id, held)


def story_hand_over(runs: str, story_id: str, stage: str,
                    contract: typing.Optional[ContractNumber] = None) -> typing.Optional[HandOverBlock]:
    """<stage>'s hand-over of the story, None where the stage has none or wrote nothing yet."""
    name = stage_files().get(stage)
    if not name:
        return None
    return hand_over_at(os.path.join(runs, story_id, name), StageName(stage), story_id, contract)


def prose_of(text: str) -> str:
    """The hand-over's account to a person: the text after its block — an older hand-over's without its `brief:`
    line."""
    split = split_front(text)
    if split is not None:
        return split[1]
    return OLDER_BRIEF_LINE.sub("", text)


def _block(front: typing.Mapping[str, FrontValue], stage: StageName, place: Place, story_id: str) -> HandOverBlock:
    carries = set(carried(stage))
    fields = {f.value: f for f in HandOverField}
    undeclared = tuple(Detail(key) for key in front if fields.get(key) not in carries)
    malformed: typing.List[Detail] = []

    def value(field: HandOverField) -> FrontValue:
        return front.get(field.value, "") if field in carries else ""

    def ids(field: HandOverField) -> typing.Tuple[RecordId, ...]:
        found = []
        for item in _items(value(field)):
            if _record_of(item, story_id):
                found.append(RecordId(item))
            else:
                malformed.append(Detail(f"{field.value}: {item!r} is no record id of {story_id} "
                                        f"(`{story_id}-<nn>`) — the field lists ids, and is empty where there is none"))
        return tuple(found)

    asks = ids(HandOverField.NEEDS_HUMAN)
    back = _scalar(value(HandOverField.BACK))
    if back and back not in {r.value for r in RefusalClass}:
        malformed.append(Detail(f"back: {back!r} is no refusal class — one of "
                                f"{', '.join(r.value for r in RefusalClass)}"))
    return HandOverBlock(
        stage, place,
        brief=_detail(_scalar(value(HandOverField.BRIEF))),
        asks=asks or None,
        contradiction=_detail(_scalar(value(HandOverField.CONTRADICTION))),
        applied=ids(HandOverField.APPLIED),
        back=_detail(back) if back in {r.value for r in RefusalClass} else None,
        verdict=Detail(_scalar(value(HandOverField.VERDICT)).lower()),
        causes=tuple(Detail(item) for item in _items(value(HandOverField.CAUSES))),
        documents=tuple(DocumentClaim(None if name == NOTHING_UPDATED else Place(name), Detail(why))
                        for name, why in _entries(value(HandOverField.DOCUMENTS), "documents", malformed)),
        undocumented=tuple(OpenTerm(Detail(term), Detail(why))
                           for term, why in _entries(value(HandOverField.UNDOCUMENTED), "undocumented", malformed)),
        malformed=tuple(malformed), undeclared=undeclared)


def _record_of(item: str, story_id: str) -> bool:
    """Whether <item> is the id of a record of <story_id> — `<story>-<nn>`, `<story>-accept-<n>`."""
    return bool(story_id) and item.startswith(story_id + "-") and " " not in item and len(item) > len(story_id) + 1


def _scalar(value: FrontValue) -> str:
    """A one-word or one-line field's value — "" for none, the list form a key with nothing after it reads as."""
    if isinstance(value, str):
        return "" if value.strip() == "[]" else value.strip().strip("`")
    return ""


def _detail(word: str) -> typing.Optional[Detail]:
    return Detail(word) if word else None


def _items(value: FrontValue) -> typing.List[str]:
    """A list field's items: `- item` lines, the flow form `[a, b]`, or one item on the key's line."""
    if isinstance(value, list):
        return [item.strip().strip("`") for item in value if item.strip()]
    if isinstance(value, dict):
        return [f"{key}: {said}" for key, said in value.items()]
    text = value.strip()
    if text.startswith("[") and text.endswith("]"):
        return [part.strip().strip("`\"'") for part in text[1:-1].split(",") if part.strip()]
    return [text.strip("`")] if text else []


def _entries(value: FrontValue, key: str, malformed: typing.List[Detail]) -> typing.List[typing.Tuple[str, str]]:
    """A map field's entries (`name: value` lines indented under the key), or a list of `name: value` items."""
    if isinstance(value, dict):
        return [(name.strip().strip("`"), said.strip()) for name, said in value.items()]
    found = []
    for item in _items(value):
        if ":" not in item:
            malformed.append(Detail(f"{key}: {item!r} is no `<name>: <value>` entry"))
            continue
        name, said = item.split(":", 1)
        found.append((name.strip().strip("`"), said.strip()))
    return found


def leaves_open(block: HandOverBlock, term: str) -> bool:
    """Whether the hand-over names the proposed <term> as left open under `undocumented:`, by one of its words (the
    term, the word before a parenthesis or inside it) — an older one, by a word of it anywhere in its section."""
    words = proposal_words(term)
    if block.said is not None:
        said = " ".join(t.term.value for t in block.undocumented).lower()
        return any(word in said for word in words)
    return any(words & proposal_words(t.term.value) for t in block.undocumented)


# --- writing the block ------------------------------------------------------------------------------------------------

def skeleton_block(stage: StageName, brief: str = "") -> str:
    """The block a skeleton of <stage>'s hand-over begins with: every field the stage carries, empty — the brief the
    runner gave it filled in, where it gave one."""
    lines = ["---"]
    for field in carried(stage):
        lines.append(f"{field.value}: {brief}" if field is HandOverField.BRIEF and brief else f"{field.value}:")
    return "\n".join(lines + ["---", ""]) + "\n"


def with_field(text: str, stage: StageName, field: HandOverField, value: str) -> str:
    """<text> whose block says `<field>: <value>` — the line replaced where the block has one, added where it has none,
    the block written where the text has none (an older hand-over's `brief:` line taken out with it)."""
    split = split_front(text)
    if split is None:
        return skeleton_block(stage).replace(f"\n{field.value}:\n", f"\n{field.value}: {value}\n", 1) \
            + OLDER_BRIEF_LINE.sub("", text).lstrip("\n")
    lines, body = split
    kept: typing.List[str] = []
    skipping = False
    for line in lines:
        if line.split(":", 1)[0].strip() == field.value and not line.startswith((" ", "\t", "-")):
            kept.append(f"{field.value}: {value}")
            skipping = True
            continue
        if skipping and line.startswith((" ", "\t", "-")):
            continue
        skipping = False
        kept.append(line)
    if not any(line.startswith(f"{field.value}:") for line in kept):
        kept.insert(0, f"{field.value}: {value}")
    return "---\n" + "\n".join(kept) + "\n---" + body


# --- older contracts: the sections and lines a hand-over was read by -------------------------------------------------

#: A table cell or section line an older hand-over wrote for nothing to list.
OLDER_NOTHING = {"", "—", "–", "-", "none", "n/a", "nothing"}
#: An older hand-over's `brief:` line, its line break with it.
OLDER_BRIEF_LINE = re.compile(r"^brief:[ \t]*`?[0-9a-f]+`?[ \t]*(?:\r?\n|$)", re.M)
OLDER_BRIEF = re.compile(r"^brief:\s*`?([0-9a-f]+)`?\s*$", re.M)
OLDER_CAUSE = re.compile(r"^\s*(?:[-*]\s+)?cause:\s*\S", re.IGNORECASE)


def _older(text: str, stage: StageName, place: Place) -> HandOverBlock:
    """A hand-over without a block, of a story held to an older contract: read as it was then."""
    briefs = OLDER_BRIEF.findall(text)
    documents, undocumented = _older_documents(text)
    contradiction = None
    for line in section_of(text, "needs-human") or []:
        if line.strip().lower().startswith("contradiction:"):
            contradiction = Detail(line.strip().split(":", 1)[1].strip() or "named, not said")
            break
    return HandOverBlock(
        stage, place, brief=Detail(briefs[-1]) if briefs else None, asks=_older_asks(text),
        contradiction=contradiction, back=_detail(_older_line(text, "back")),
        verdict=Detail(_older_line(text, "verdict")),
        causes=tuple(Detail(line.strip()) for line in text.splitlines() if OLDER_CAUSE.match(line)),
        documents=documents, undocumented=undocumented, said=Detail(text))


def _older_line(text: str, key: str) -> str:
    for line in text.splitlines():
        if line.strip().lower().startswith(f"{key}:"):
            return line.split(":", 1)[1].strip().strip("`\"' ").lower()
    return ""


def _nothing_line(line: str) -> bool:
    text = line.strip().lstrip("-*").strip().strip("_*()").strip().rstrip(".").strip()
    return text.lower() in OLDER_NOTHING


def _older_asks(text: str) -> typing.Optional[typing.Tuple[RecordId, ...]]:
    section = section_of(text, "needs-human")
    if section is None or all(_nothing_line(line) for line in section):
        return None
    ids = []
    for key, value in fields_of(section).items():
        match = re.match(r"`?([A-Za-z0-9][\w-]*)", value) if key == "decision" and value else None
        if match:
            ids.append(RecordId(match.group(1)))
    return tuple(ids)


def _older_documents(text: str) -> typing.Tuple[typing.Tuple[DocumentClaim, ...], typing.Tuple[OpenTerm, ...]]:
    documents: typing.List[DocumentClaim] = []
    section: typing.Optional[str] = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            section = stripped[3:].strip().lower()
            continue
        cells = row_cells(stripped)
        if section != "documents updated" or len(cells) < 3 or cells[0].lower() == "file" \
                or set(cells[0]) <= {"-", " "}:
            continue
        name = cells[0].strip("`")
        documents.append(DocumentClaim(None if name.strip().lower() in OLDER_NOTHING else Place(name),
                                       Detail(cells[-1])))
    open_text = "\n".join(section_of(text, "not documented") or [])
    return tuple(documents), ((OpenTerm(Detail(open_text), Detail("")),) if open_text.strip() else ())


def older_document_citations(text: str) -> typing.List[str]:
    """Every backticked path an older document hand-over wrote anywhere in it — each had to resolve."""
    return [name for name in OLDER_PATHLIKE.findall(text)
            if "/" in bare_path(name) or bare_path(name) != name]


OLDER_PATHLIKE = re.compile(r"`([\w./-]+\.[A-Za-z0-9]{1,6}(?::L?\d+(?:[-–:]\d+)?|#[\w.-]+)?)`")
