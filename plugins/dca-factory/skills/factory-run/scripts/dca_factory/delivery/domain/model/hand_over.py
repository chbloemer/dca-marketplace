"""What a stage's hand-over says to the factory: the facts of its block — the front matter the stage table declares
for the stage (`carries:`) — and nothing read from its prose."""

from __future__ import annotations

import typing

from ....building_blocks import Value
from .decision_record import RecordId
from .profile_facts import ContractNumber
from .stage import HandOverField as HandOverField, StageName
from .story_words import Detail, Place
from .verdict import CheckName, Findings, Said

#: The check a hand-over's block is held to: only the fields its stage carries, each entry in its field's form.
HAND_OVER = CheckName("hand-over")

#: From this contract on a hand-over's facts are its block's fields; a hand-over made under an older contract is read
#: as it was then (its sections and lines).
HAND_OVER_BLOCK_CONTRACT = ContractNumber(49)


class DocumentClaim(Value):
    """One document the hand-over says it updated, and how that was verified — <place> None where it says nothing
    needed updating (`none:`), and the verification then says what was read to know it."""

    place: typing.Optional[Place]
    verified_by: Detail


class OpenTerm(Value):
    """A term the hand-over leaves undocumented, and what it waits for."""

    term: Detail
    why: Detail


class HandOverBlock(Value):
    """The facts one hand-over gives the factory, read by one parser: a field the stage does not carry is never read,
    an absent field is empty. <stage> wrote it, at <place>.

    `asks` is None where it asks nobody, else the records it names — an older hand-over's question section that named
    none reads as the empty tuple. `malformed` names each entry no field can take (a word where a record id belongs, an
    unknown refusal class) and `undeclared` each key the stage does not carry: the gate refuses both, nothing reads
    them. `said` is set for a hand-over made under an older contract alone: its whole text, where it cited an answered
    record by naming its id anywhere."""

    stage: StageName
    place: Place
    brief: typing.Optional[Detail] = None
    asks: typing.Optional[typing.Tuple[RecordId, ...]] = None
    contradiction: typing.Optional[Detail] = None
    applied: typing.Tuple[RecordId, ...] = ()
    back: typing.Optional[Detail] = None
    verdict: Detail = Detail("")
    causes: typing.Tuple[Detail, ...] = ()
    documents: typing.Tuple[DocumentClaim, ...] = ()
    undocumented: typing.Tuple[OpenTerm, ...] = ()
    malformed: typing.Tuple[Detail, ...] = ()
    undeclared: typing.Tuple[Detail, ...] = ()
    said: typing.Optional[Detail] = None

    def cites(self, record: RecordId) -> bool:
        """Whether the hand-over applied the answered <record>: it lists the id under `applied:` — under an older
        contract, it named the id anywhere in its text."""
        if record in self.applied:
            return True
        return self.said is not None and record.value in self.said.value

    def form_findings(self) -> Findings:
        """The block holds only the fields the stage table gives its stage, and each entry in its field's form — a key
        nobody reads or an entry no field takes is refused, never guessed at."""
        problems = [f"`{key.value}:` is no field of the {self.stage.value} stage's block" for key in self.undeclared]
        problems += [entry.value for entry in self.malformed]
        if problems:
            return (HAND_OVER.fail(Said(f"{self.place.value}: " + "; ".join(problems))),)
        return (HAND_OVER.ok(Said(f"{self.place.value}: the block holds the {self.stage.value} stage's fields")),)

    def still_asks(self, record: RecordId) -> bool:
        """Whether the hand-over still names <record> as a question it asks."""
        return record in (self.asks or ())
