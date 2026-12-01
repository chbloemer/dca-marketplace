"""A stage of the workflow: what it writes, which process may carry it, which stories run it, and what its gate holds it
to. Which stages there are, in which order, is the workflow's (`workflow.py`), loaded from its repository."""

from __future__ import annotations

import enum
import re
import typing

from ....building_blocks import Value
from .reach import ShellHead


#: A hand-over's file name — one word or a hyphenated phrase, `.md`, no folder.
HAND_OVER = re.compile(r"[a-z][a-z-]*\.md")

#: A key of the stack profile — `format`, `e2eTest`, `test.integration`.
PROFILE_KEY = re.compile(r"[a-z][A-Za-z0-9]*(\.[a-z][a-z0-9-]*)?")


class StageName(Value):
    """A stage by its name — `plan`, `build`, `integrate`. Read from a decision record as its author wrote it, so it is
    not held to a form: whether the pipeline knows the stage is the stage table's question."""

    value: str


class HandOver(Value):
    """A hand-over file a stage writes under the run folder — `plan.md`."""

    value: str

    def __post_init__(self) -> None:
        if not HAND_OVER.fullmatch(self.value):
            raise ValueError(f"{self.value!r} is no hand-over file name")


class StageCommandKey(Value):
    """The profile key of a command a stage's gate runs — `architecture`, `format`. Named a key, not a command: the
    command is what the profile says under it."""

    value: str

    def __post_init__(self) -> None:
        if not PROFILE_KEY.fullmatch(self.value):
            raise ValueError(f"{self.value!r} is no key of the stack profile")


class StageText(Value):
    """What a stage is for, in a person's words — the workflow carries it, the factory decides nothing on it."""

    value: str


class StoryKind(enum.Enum):
    """What a story is: a change an actor sees, a journey across delivered stories, behaviour adopted as it is, or a
    task that changes nothing an actor sees (a refactoring, a dependency, a finding without a change of behaviour)."""

    STORY = "story"
    JOURNEY = "journey"
    ADOPT = "adopt"
    TASK = "task"


class SpecHome(enum.Enum):
    """Where a story's criteria hold once it is delivered: a journey's among the project's journeys, with no feature;
    every other kind's in its context, under its feature or the context's own."""

    JOURNEYS = "journeys"
    CONTEXT = "context"

    @classmethod
    def of(cls, kind: StoryKind) -> SpecHome:
        return cls.JOURNEYS if kind is StoryKind.JOURNEY else cls.CONTEXT


class Window(enum.Enum):
    """The shared process that may carry several stages under one name."""

    BUILDER = "builder"
    VERIFIER = "verifier"


class Trait(enum.Enum):
    """What holds for a stage:

    - GATED       a gate runs for it (`--stage <name>`);
    - POST_GATED  that gate runs after its file is written, so a pass vouches for the file;
    - TESTED      its gate runs the mapped tests (red or green) and the checks before them;
    - RED         a story's mapped tests are red at its gate (a journey's and an adoption's green);
    - LISTS       its hand-over lists the files it changed, and its gate holds it to that list;
    - GUARDED     it writes production code, under the profile's guard skill;
    - WRITES      it decides or writes the change: the skills it carries that declare rule ids are the project's rule
                  sets — what the one review checks the change against and the only skills a finding's rule resolves in;
    - SUITE       its gate runs the policy's required suites whole;
    - IN_ORDER    a step of the story's run order (adopt and integrate are steps after it)."""

    GATED = "gated"
    POST_GATED = "post_gated"
    TESTED = "tested"
    RED = "red"
    LISTS = "lists"
    GUARDED = "guarded"
    WRITES = "writes"
    SUITE = "suite"
    IN_ORDER = "in_order"


class Role(enum.Enum):
    """What a stage is for in the run — what the factory's own steps ask the workflow for, never a stage's name:
    the first step, the stage that writes the tests, builds, tidies, judges, the one that delivers, the adoption and
    the integration after the run order."""

    PLANS = "plans"
    TESTS = "tests"
    BUILDS = "builds"
    TIDIES = "tidies"
    JUDGES = "judges"
    DELIVERS = "delivers"
    ADOPTS = "adopts"
    INTEGRATES = "integrates"


class RefusalClass(enum.Enum):
    """Why a stage cannot let the story on by its own work: named by the stage that found it — `back: <class>` in its
    hand-over, a decision record for a decision —, sent where the stage table routes it for the story's kind, never
    where the finding stage says. What each one means, in the words a stage reads, is the table's too."""

    TEST_DEFECT = "test-defect"     # a test cannot pass for a reason in its own code; what it asserts is right
    WEAK_TEST = "weak-test"         # a test asserts less than its criterion says
    CODE_DEFECT = "code-defect"     # the production code does not meet a criterion or a rule
    DECISION = "decision"           # a choice only a person may make


class HandOverField(enum.Enum):
    """A field of a hand-over's block — what a stage file declares its hand-over carries."""

    BRIEF = "brief"                 # the digest of the brief the stage worked from
    NEEDS_HUMAN = "needs_human"     # the ids of the decision records the stage asks — the stage has stopped
    CONTRADICTION = "contradiction"  # what in the specification cannot all hold, where that is why it asks
    APPLIED = "applied"             # the ids of the answered records the stage applied
    BACK = "back"                   # the refusal class of what the stage found, routed by the stage table
    VERDICT = "verdict"             # the judge's verdict word
    CAUSES = "causes"               # why each fixed failure could happen, and where it is fixed
    DOCUMENTS = "documents"         # the documents updated, each with how it was verified
    UNDOCUMENTED = "undocumented"   # the terms left open, each with what it waits for


class Elsewhere(enum.Enum):
    """A route that is no stage: a person decides, or the round stays at the stage that found it."""

    PERSON = "person"
    ROUND = "round"


class Taken(Value):
    """A refusal class a stage takes — the stage a story of one of <kinds> goes to when a stage names it."""

    refusal: RefusalClass
    kinds: typing.FrozenSet[StoryKind]


ALL_KINDS = frozenset(StoryKind)

#: The kinds whose criteria are proven by tests: a task has none — the existing suite, run whole, is its evidence.
TESTED_KINDS = frozenset((StoryKind.STORY, StoryKind.JOURNEY, StoryKind.ADOPT))


class Stage(Value):
    """One stage of the workflow."""

    name: StageName
    hand_over: typing.Optional[HandOver] = None
    window: typing.Optional[Window] = None
    kinds: typing.FrozenSet[StoryKind] = frozenset((StoryKind.STORY,))
    traits: typing.FrozenSet[Trait] = frozenset((Trait.GATED, Trait.IN_ORDER))
    #: the profile's extra commands its gate runs, in this order; a key not declared is skipped and named — a gate
    #: failing on a command nobody configured gets switched off
    commands: typing.Tuple[StageCommandKey, ...] = ()
    #: the hand-overs whose size its gate weighs against the criteria
    sizes: typing.Tuple[HandOver, ...] = ()
    #: what it is for, as a person reads it
    about: typing.Optional[StageText] = None
    #: what it is told, around its told rules: the text, each rule a `<!-- rule: <id> -->` line where its words go
    frame: typing.Optional[StageText] = None
    #: what it is for in the run
    role: typing.Optional[Role] = None
    #: the refusal classes it takes, per kind — where the run sends a story whose stage named one of them
    takes: typing.Tuple[Taken, ...] = ()
    #: the refusal classes it may name in its hand-over (`back: <class>`) — a decision every stage may ask
    raises: typing.Tuple[RefusalClass, ...] = ()
    #: the commands its shell has beyond what every stage's has — offered in its prompt and brief, allowed to its tool
    shell: typing.Tuple[ShellHead, ...] = ()
    #: the fields its hand-over's block carries — what the factory reads of the hand-over, and nothing else
    carries: typing.Tuple[HandOverField, ...] = ()

    def taking(self, refusal: RefusalClass, kind: StoryKind) -> bool:
        """Whether a story of <kind> goes to this stage when a stage names <refusal>."""
        return any(taken.refusal is refusal and kind in taken.kinds for taken in self.takes)
