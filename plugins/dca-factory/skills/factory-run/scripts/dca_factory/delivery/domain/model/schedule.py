"""The schedule: every story in its order, what each waits for, and which may start now."""

from __future__ import annotations

import enum
import typing

from ....building_blocks import Value
from .story_words import ContextName as ContextName
from .epic import EpicId
from .stage import StageName
from .story import StoryId
from .story_state import Detail, Standing


class Liveness(enum.Enum):
    """A stage begun and not ended, by the fact that decides it: its holder's process seen running (`alive`) or seen
    gone (`ended`); where no process can be observed — held on another host, or no holder recorded — its age stands
    in, and says so: within the time a stage may take (`recent`) or silent past it (`silent`). Age never calls a
    process dead that is seen running."""

    ALIVE = "alive"
    ENDED = "ended"
    RECENT = "recent"
    SILENT = "silent"

    @property
    def running(self) -> bool:
        return self in (Liveness.ALIVE, Liveness.RECENT)

    @property
    def by_age(self) -> bool:
        return self in (Liveness.RECENT, Liveness.SILENT)


class Running(Value):
    """A stage — or the runner's own step — begun and not ended, since when, and whether it still counts as
    running."""

    stage: StageName
    since: Detail
    liveness: Liveness


class Holding(enum.Enum):
    """What a story holds: unfinished code in the checkout, or its worktree."""

    CHECKOUT = "checkout"
    WORKTREE = "worktree"


class Entry(Value):
    """What the schedule reads of one story's run beside the story: where it stands, what it holds, its open stage."""

    standing: Standing
    holds: typing.FrozenSet[Holding]
    running: typing.Optional[Running]
    #: the story and its epic as they read now — a stop taken on another digest is no verdict on this one
    digest: Detail = Detail("")


class EpicGraph(Value):
    """The epics' `depends_on:`, their order, and those on a cycle."""

    needs: typing.Mapping[EpicId, typing.Tuple[EpicId, ...]]
    ranked: typing.Tuple[EpicId, ...]
    cycle: typing.FrozenSet[EpicId]

    @classmethod
    def of(cls, needs: typing.Mapping[EpicId, typing.Tuple[EpicId, ...]]) -> EpicGraph:
        """The epics in dependency order, ties by id; the ones on a cycle last, in id order. An epic named as a
        dependency that does not exist is no node and holds nothing up — `problem_of` names it."""
        order: typing.List[EpicId] = []
        placed: typing.Set[EpicId] = set()
        remaining = sorted(needs, key=lambda epic: epic.value)
        while remaining:
            free = [e for e in remaining if all(d in placed or d not in needs for d in needs[e])]
            if not free:
                break
            order.append(free[0])
            placed.add(free[0])
            remaining.remove(free[0])
        return cls(dict(needs), tuple(order + remaining), frozenset(remaining))

    def problem_of(self, epic: EpicId) -> typing.Optional[Detail]:
        """Why an epic's `depends_on:` cannot hold — an unknown epic, itself, a cycle — or None."""
        deps = self.needs.get(epic, ())
        unknown = [d for d in deps if d not in self.needs]
        if unknown:
            return Detail(f"epic {epic.value!r} depends on {', '.join(repr(d.value) for d in unknown)}, "
                          f"which is no epic")
        if epic in deps:
            return Detail(f"epic {epic.value!r} depends on itself")
        if epic in self.cycle:
            return Detail(f"epic {epic.value!r} is on a dependency cycle between epics: "
                          f"{', '.join(sorted(e.value for e in self.cycle))}")
        return None


class Slots(Value):
    """How many stories a runner runs at once, each in its worktree."""

    value: int


class Schedule(Value):
    """Every story's standing in the order, the stories that start now, and why none does where none does."""

    order: typing.Tuple[StoryId, ...]
    standings: typing.Mapping[StoryId, Standing]
    starts: typing.Tuple[StoryId, ...]
    reason: Detail
    _waits: bool

    @property
    def waits(self) -> bool:
        """Whether something waits that a later look may change."""
        return self._waits


