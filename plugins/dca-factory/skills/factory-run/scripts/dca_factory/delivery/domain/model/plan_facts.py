"""The plan as the gate reads it: its levels, its hand-over, the files it plans, what it adopts, its digest."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import Value
from .design_facts import ElementRules
from .profile_facts import ByteSize, ContractNumber
from .story_state import Detail
from .story_words import Place, ScenarioKey, Selector


class PlannedTest(Value):
    """The adapter test the plan names for a criterion's adapter shape — `<Class>#<method>`, named after the state it
    shows — or none, where the shape names no test."""

    key: ScenarioKey
    test: typing.Optional[Selector]

    def found_in(self, selectors: typing.Iterable[Selector]) -> bool:
        """Whether one of the criterion's mapped tests is this one: the same method, in a class of the same simple
        name — the plan may name the class without its package."""
        return self.test is not None and any(same_test(self.test, selector) for selector in selectors)


class TestRename(Value):
    """A planned test a later stage renamed, split or dropped, and why — `- `<old>` → `<new>`[, `<new>`] — <why>`, or
    `→ none`. The plan stays as its gate passed it; the rename is an amendment (`Amendments`)."""

    old: Selector
    new: typing.Tuple[Selector, ...]
    why: Detail


def same_test(one: Selector, other: Selector) -> bool:
    """The same test: the same method in a class of the same simple name — a row names the class with its package or
    without."""
    cls, _, method = one.value.partition("#")
    other_cls, _, other_method = other.value.partition("#")
    return method == other_method and cls.rsplit(".", 1)[-1] == other_cls.rsplit(".", 1)[-1]


class PlanLevels(Value):
    """The levels the plan gave: the keys its skeleton left without one, the keys it gave `browser-only`, the keys
    it gave `integration (adapter: …)` alone — an incoming adapter's translation, tested against a stubbed input
    port by design — and the keys it gave both shapes, the adapter's beside one through the real input port."""

    unfinished: typing.Tuple[ScenarioKey, ...]
    browser_only: typing.FrozenSet[ScenarioKey]
    adapter: typing.FrozenSet[ScenarioKey]
    both: typing.FrozenSet[ScenarioKey]
    named: typing.Tuple[PlannedTest, ...] = ()

    def held_names(self, renames: typing.Tuple[TestRename, ...]) -> typing.Tuple[PlannedTest, ...]:
        """The adapter tests a criterion is held to: the plan's, each one a later stage renamed or split (<renames>,
        the amendments') replaced by its new names, one it dropped gone."""
        held: typing.List[PlannedTest] = []
        for planned in self.named:
            rename = next((r for r in renames if planned.test is not None and same_test(planned.test, r.old)), None)
            if rename is None:
                held.append(planned)
            else:
                held.extend(PlannedTest(planned.key, new) for new in rename.new)
        return tuple(held)


class HandOverSize(Value):
    """A hand-over and the bytes of it the stage wrote."""

    name: HandOverName
    size: ByteSize


class HandOverName(Value):
    value: str


class FileChange(enum.Enum):
    NEW = "new"
    REMOVED = "removed"


class PlannedFile(Value):
    """A file the plan's `## Files` says becomes new or is removed, and whether it is there after the build."""

    place: Place
    change: FileChange
    _exists: bool

    @property
    def exists(self) -> bool:
        """Whether the file is there after the build."""
        return self._exists


#: The one file of a run where the stages after the plan amend it, and the contract from which it is that file — a plan
#: held to an earlier one keeps the homes its contract had (build.md's `## Invariants` and `## Plan changes`, tests.md's
#: `## Plan changes`).
AMENDMENTS_FILE = HandOverName("amendments.md")
AMENDMENTS_CONTRACT = ContractNumber(44)


class WithdrawnFile(Value):
    """A planned file a later stage took back, and why — `- `<path>` — <why>`."""

    place: Place
    why: Detail


class Amendments(Value):
    """What the stages after the plan amended of it: the plan stays as its gate passed it, and every later change of
    it stands in one file of the run (`amendments.md`) — a domain type's invariants the plan did not weigh, a planned
    file taken back, a planned test renamed, split or dropped. The one answer the checks of the plan's form read beside
    the plan (`plan-files`, `invariants-cover`, `tests-planned`)."""

    invariants: typing.Tuple[ElementRules, ...] = ()
    withdrawn: typing.Tuple[WithdrawnFile, ...] = ()
    renames: typing.Tuple[TestRename, ...] = ()

    def why_withdrawn(self, place: Place) -> typing.Optional[Detail]:
        """Why a later stage took the planned file back — None where none did."""
        return next((w.why for w in self.withdrawn if w.place == place), None)


class AdoptRow(Value):
    """A scenario the plan found holding on today's code alone, with the test that shows it."""

    key: ScenarioKey
    test: Selector
    _present: bool

    @property
    def present(self) -> bool:
        """Whether the test is there."""
        return self._present


class PlanAdoption(Value):
    """The plan's `## Adopt`: the scenarios of the story that hold already and no delivered story carries."""

    rows: typing.Tuple[AdoptRow, ...]

    def whole(self) -> Detail:
        """Why the whole story is adopted, as its answered line says it: every scenario holds, with the test that
        shows it."""
        return Detail("every scenario holds on today's code, and no delivered story carries it — the plan adopted the "
                      "story: " + self.held().value)

    def held(self) -> Detail:
        """The scenarios that hold, each with the test that shows it: `key (test), …`."""
        return Detail(", ".join(f"{row.key.value} ({row.test.value})" for row in self.rows))

    def keys(self) -> typing.Tuple[ScenarioKey, ...]:
        """The scenarios that hold."""
        return tuple(row.key for row in self.rows)


class PlannedDigest(enum.Enum):
    """The story against the digest its plan gate recorded: no digest, the story changed since, or the same."""

    MISSING = "missing"
    CHANGED = "changed"
    SAME = "same"


class PlanStamp(enum.Enum):
    """What the journal knows of the plan as it stands: the first gate of the current plan pass that read it passed it,
    with its contract; plan gates passed before stamps existed and none stamped it; no gate of this plan pass has read
    it yet — a new plan; or a gate of this plan pass passed another plan — it was changed after its gate. A plan pass
    begins with the gate before the plan stage, which reads no plan."""

    STAMPED = "stamped"
    BEFORE_STAMPS = "before stamps"
    NEW = "new"
    CHANGED = "changed since its gate"


#: The contract a plan from before the stamps is held to: the one before the first check of the plan's form
#: (`tests-planned`, contract 34). A plan keeps the rules it was written under.
UNSTAMPED_PLAN_CONTRACT = ContractNumber(33)


class PlanOrigin(Value):
    """Under which contract the story's plan came about, as the journal records it."""

    stamp: PlanStamp
    contract: typing.Optional[ContractNumber] = None

    def held_to(self, profile: ContractNumber) -> ContractNumber:
        """The contract a check of the plan's form holds this plan to: the profile's, but never a later one than the
        plan was written under — a check introduced after the plan came about does not reach back to it."""
        if self.stamp is PlanStamp.STAMPED and self.contract is not None:
            return ContractNumber(min(profile.value, self.contract.value))
        if self.stamp is PlanStamp.BEFORE_STAMPS:
            return ContractNumber(min(profile.value, UNSTAMPED_PLAN_CONTRACT.value))
        return profile


class DeclaredSuffix(Value):
    """A suffix the method's configuration declares for one kind of element — `use case` → `UseCase`."""

    kind: Detail
    suffix: Detail

    def misses(self, row: ChangeRow) -> bool:
        """Whether a `## Changes` row of this kind names its element without the suffix."""
        same = [" ".join(text.lower().replace("_", " ").replace("-", " ").split())
                for text in (row.kind.value, self.kind.value)]
        return same[0] == same[1] and not row.element.value.strip("` ").endswith(self.suffix.value)


class ChangeRow(Value):
    """A row of the plan's `## Changes`: the element and its kind."""

    element: Detail
    kind: Detail


class PlanFactsHeld(Value):
    """What the plan skeleton rendered from the profile, the rule selection and the technical description, against
    what the plan holds: each fact line still in `## Context`, each changed element with its kind's suffix."""

    facts: typing.Tuple[Detail, ...]
    suffixes: typing.Tuple[DeclaredSuffix, ...]
    context: typing.Tuple[Detail, ...]
    changes: typing.Tuple[ChangeRow, ...]

    def missing_facts(self) -> typing.Tuple[Detail, ...]:
        held = {" ".join(line.value.split()) for line in self.context}
        return tuple(fact for fact in self.facts if " ".join(fact.value.split()) not in held)

    def unsuffixed(self) -> typing.Tuple[ChangeRow, ...]:
        return tuple(row for row in self.changes
                     if any(s.misses(row) for s in self.suffixes))
