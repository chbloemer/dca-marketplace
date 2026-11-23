"""Check the project description: the product and the technical decisions complete."""

from __future__ import annotations

import dataclasses
import typing

from ....building_blocks import UseCase
from ...domain.model.description import Part, REQUIRED
from ..shared.description_store import DescriptionStore
from .parts import part_as_it_stands

#: How each mandatory part is called in what the check says.
WHAT = {Part.PRODUCT: "product description", Part.TECH: "technical description"}

#: The verdicts that block nothing: a glossary left in the designed domain is read by no stage and moved by
#: `factory.sh update` — a fact worth reading, never a missing description.
ADVICE = frozenset({Part.DOMAIN.value})


@dataclasses.dataclass(frozen=True)
class CheckDescriptionCommand:
    pass


@dataclasses.dataclass(frozen=True)
class Verdict:
    """One part's verdict: `ok`, `fail` or `note`, and what the gate says."""

    part: str
    state: str
    said: str


@dataclasses.dataclass(frozen=True)
class DescriptionChecked:
    verdicts: typing.Tuple[Verdict, ...]
    complete: bool


class CheckDescriptionInputPort(UseCase[CheckDescriptionCommand, DescriptionChecked], typing.Protocol):
    """Check the project description."""


class CheckDescriptionUseCase(CheckDescriptionInputPort):
    """The two mandatory parts: the product and the technical decisions — the designed domain is read by the context
    check and stays optional here. Absent is a note: the gate does not block a project that has none, the backlog
    skill does. A key that names a missing file is a broken reference, and a heading missing or empty is a
    description nobody finished: both fail. A `## Glossary` left in the designed domain is a note of its own: a
    context's words are in its glossary file only, so no stage reads them there."""

    def __init__(self, store: DescriptionStore) -> None:
        self._store = store

    def execute(self, command: CheckDescriptionCommand) -> DescriptionChecked:
        verdicts, complete = [], True
        for part in (Part.PRODUCT, Part.TECH):
            verdict = self._verdict(part)
            verdicts.append(verdict)
            complete = complete and verdict.state == "ok"
        left = self._glossary_left()
        if left is not None:
            verdicts.append(left)
        return DescriptionChecked(tuple(verdicts), complete)

    def _glossary_left(self) -> typing.Optional[Verdict]:
        found = [s for s in self._store.sections(Part.DOMAIN) or () if s.holds_words()]
        if not found:
            return None
        contexts = [h.value for s in found for h in s.subheadings()]
        words = f"the words of {', '.join(f'`{c}`' for c in contexts)}" if contexts else "words"
        return Verdict(Part.DOMAIN.value, "note",
                       f"{self._store.path(Part.DOMAIN)}: `## Glossary` still holds {words} — a context's terms, "
                       f"operations and events are in its own glossary, `<spec>/<context>/glossary.md`, and no stage "
                       f"reads them here; `factory.sh update` moves them (moved, not copied)")

    def _verdict(self, part: Part) -> Verdict:
        key, what, named = part.value, WHAT[part], self._store.named(part)
        model = part_as_it_stands(self._store, part)
        path, missing, empty = model["path"], model["missing"], model["empty"]
        if not model["present"]:
            if named:
                return Verdict(key, "fail", f"the profile's `{key}: {named}` names no file")
            return Verdict(key, "note", f"no {what} at {path} — `/factory-setup` writes it before the first story")
        if missing or empty:
            detail = "; ".join(filter(None, [
                f"missing `## {'`, `## '.join(missing)}`" if missing else "",
                f"empty `## {'`, `## '.join(empty)}`" if empty else "",
            ]))
            return Verdict(key, "fail", f"{path}: {detail} — every heading gets one honest line, never a placeholder")
        return Verdict(key, "ok", f"{path} fills all {len(REQUIRED[part])} headings of the {what}")
