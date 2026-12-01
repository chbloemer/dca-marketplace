"""Which test a report's case is, and what proves a test was seen failing (WP-243 #23).

One identity per mapped test: its qualified name, as the tests table names it, and — for a test that proves a
scenario — the scenario's title, the one name a runner that reports a display name may report it under. It is matched
against the cases of a structured report alone — never an exit code, a process's output, a test's source, a file's time
or the membership of a class. The red record is keyed by that identity and the digest
of the test's file: append-only, an entry never taken back."""

from __future__ import annotations

import enum
import re
import typing

from ....building_blocks import Value
from .story_state import Detail
from .story_words import Selector

#: How a report names a case's container — a dotted name, a module path (`crate::module`), a file path — and how a
#: case's own name may carry a module path (`list::tests::refuses_it`). One rule for every format.
CONTAINER_SEPARATOR = re.compile(r"::|[./\\]")
NAME_SEPARATOR = re.compile(r"::")
#: A parametrised case: `shows[1]`, `counts(int)` — the mapped test is the name before it.
PARAMETERS = re.compile(r"[\[(].*$", re.S)
#: A word of a name or a title, read in lower case: `shows_version_line` and "Shows version line" read alike.
WORD = re.compile(r"[a-z0-9]+")


class NamePart(Value):
    """One part of a qualified name — a package, a class, a module, a method — as the code names it."""

    value: str


def parts_of(text: Detail) -> typing.Tuple[NamePart, ...]:
    """The parts of a qualified name or a container; a package's `-` is the `_` the code names it by."""
    return tuple(NamePart(part.replace("-", "_")) for part in CONTAINER_SEPARATOR.split(text.value) if part)


def in_words(text: Detail) -> typing.Tuple[NamePart, ...]:
    """A name or a title as its lower-case words."""
    return tuple(NamePart(word) for word in WORD.findall(text.value.lower()))


def name_parts(text: Detail) -> typing.Tuple[NamePart, ...]:
    """The parts of a case's own name — a module path where it carries one —, its parameters left out."""
    return tuple(NamePart(part) for part in NAME_SEPARATOR.split(PARAMETERS.sub("", text.value)) if part)


class Match(enum.Enum):
    """How a report's case was identified as the test."""

    NAME = "by name"
    TITLE = "by its scenario's title"


class ReportedCase(Value):
    """One case of a structured report, as the report names it: its container and its name."""

    container: Detail
    name: Detail

    def path(self) -> typing.Tuple[NamePart, ...]:
        """The case's qualified name: the container's parts, then the name's (its parameters left out)."""
        return self.within() + name_parts(self.name)

    def within(self) -> typing.Tuple[NamePart, ...]:
        """The container's parts."""
        return parts_of(self.container)


class TestIdentity(Value):
    """A mapped test: its qualified name (`<class or module path>#<method>`) and, where it proves a scenario, the
    scenario's title — what a runner that reports a display name reports it under. Neither is read from the test's
    source: the story says the title, the runner's report says the name."""

    name: Selector
    title: typing.Optional[Detail]

    def owner(self) -> typing.Tuple[NamePart, ...]:
        """The qualified parts above the method."""
        return parts_of(Detail(self.name.value.split("#", 1)[0]))

    def method(self) -> NamePart:
        """The test's own name."""
        return NamePart(self.name.value.split("#", 1)[-1])

    def owns(self, case: ReportedCase) -> bool:
        """Whether <case> sits in this test's class or module — a sibling, where it is not the test."""
        owner, container = self.owner(), case.within()
        return bool(owner) and len(container) >= len(owner) and container[len(container) - len(owner):] == owner

    def reported_as(self, case: ReportedCase) -> typing.Optional[Match]:
        """Whether <case> is this test: its qualified name ends with this one's — or its name is the scenario's
        title and its container ends with this test's owner (a runner that reports a display name). Nothing below
        that."""
        owner, path = self.owner(), case.path()
        own = owner + (self.method(),)
        if len(path) >= len(own) and path[len(path) - len(own):] == own:
            return Match.NAME
        if self.title is not None and case.name.value == self.title.value and (not owner or self.owns(case)):
            return Match.TITLE
        return None

    def titled(self, match: Match) -> bool:
        """Whether the report, matched this way, names the test by its scenario's title: under the title itself, or —
        where the runner reports the function by its name — under a name that reads as the title in words
        (`shows_version_line` for "Shows version line")."""
        if self.title is None:
            return False
        return match is Match.TITLE or (bool(in_words(self.title)) and
                                        in_words(Detail(self.method().value)) == in_words(self.title))

    def said(self, match: Match) -> Detail:
        """How the match reads in a verdict."""
        return Detail(match.value + (f" ({self.title.value!r})" if match is Match.TITLE and self.title else ""))


class ProofKind(enum.Enum):
    """Why an entry of the red record holds: the test failed in the gate's run, its break turned it red, a tidy's
    move was seen red again on the red tree — or an expectation carried over a decision or an earlier pass's build."""

    RED = "red"
    BREAK = "break"
    REPROVED = "reproved"
    CARRIED = "carried"


class RedEntry(Value):
    """One proof: the test, the digest of its file at the time (None in a record written before digests), and why."""

    test: Selector
    digest: typing.Optional[Detail]
    kind: ProofKind


class RedRecord(Value):
    """Every proof the story's gates recorded, in order. Append-only: what a later run did not see again stays."""

    entries: typing.Tuple[RedEntry, ...]

    def tests(self) -> typing.FrozenSet[Selector]:
        """Every test the record proves for some version."""
        return frozenset(entry.test for entry in self.entries)

    def versions(self, test: Selector) -> typing.FrozenSet[Detail]:
        """The digests of the test's file the record proves it for."""
        return frozenset(e.digest for e in self.entries if e.test == test and e.digest is not None)

    def undigested(self) -> typing.FrozenSet[Selector]:
        """The tests a record written before digests names without one: proved for whatever version is there."""
        return frozenset(e.test for e in self.entries if e.digest is None)

    def proves(self, test: Selector, digest: typing.Optional[Detail]) -> bool:
        """Whether the record proves <test> in the version with <digest>."""
        return test in self.undigested() or (digest is not None and digest in self.versions(test))

    def adding(self, proofs: typing.Iterable[RedEntry]) -> typing.Tuple[RedEntry, ...]:
        """The proofs not in the record yet, each once — what an append writes. Nothing it holds is touched."""
        have = set(self.entries)
        added: typing.List[RedEntry] = []
        for proof in proofs:
            if proof not in have:
                have.add(proof)
                added.append(proof)
        return tuple(added)
