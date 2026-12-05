"""A decision record: a question a run may not answer itself, and the person's answer."""

from __future__ import annotations

import enum
import re
import typing

from ....building_blocks import AggregateRoot, DomainEvent, DomainException, Id, Value
from .moment import Moment
from .person import Person
from .question_tag import QuestionTag
from .stage import StageName
from .story import StoryId
from .story_words import Detail, Place, ScenarioKey


class RecordId(Id):
    """The name of one decision record: the `id:` of its front matter, else its file's name."""

    value: str


#: An option's key as a record lists it: one to three letters or digits.
KEY = re.compile(r"^[A-Za-z0-9]{1,3}$")


class OptionKey(Value):
    """One option of a record, by its key — `a`, `B`, `1`."""

    value: str

    def __post_init__(self) -> None:
        if not KEY.match(self.value):
            raise ValueError(f"{self.value!r} is no option key")


class OptionLine(Value):
    """An option as the record offers it: its key and its first line."""

    key: OptionKey
    line: Detail

    def removes_criterion(self) -> typing.Optional[ScenarioKey]:
        """The criterion key the option takes out of its story where it says so — `remove-criterion <key>` in its
        line —, else None: such an option is applied to the story by the verb that writes the answer."""
        named = REMOVES.search(self.line.value)
        return ScenarioKey(named.group(1)) if named else None


#: An option that changes its story names the change in its line: `remove-criterion <key>`.
REMOVES = re.compile(r"\bremove-criterion\s+`?([\w.-]+)`?")


#: An answer that names an option by its label: `a`, `B`, `option b`, `(c)`.
LABEL = re.compile(r"^(?:option\s+)?\(?([A-Za-z0-9]{1,3})[.):*\s]*$", re.I)


class DecisionState(enum.Enum):
    """Where a record stands: no answer, an answer section not yet complete, answered, applied by a stage."""

    OPEN = "open"
    DRAFT = "draft"
    ANSWERED = "answered"
    APPLIED = "applied"

    @classmethod
    def of(cls, sections: typing.AbstractSet[Section], given: typing.AbstractSet[AnswerField]) -> DecisionState:
        """`## Applied` makes a record applied, no `## Answer` leaves it open, an answer lacking one of its lines is a
        draft."""
        if Section.APPLIED in sections:
            return cls.APPLIED
        if Section.ANSWER not in sections:
            return cls.OPEN
        return cls.ANSWERED if all(field in given for field in ANSWER_FIELDS) else cls.DRAFT

    @property
    def waits(self) -> bool:
        """It waits for a person: no answer, or an incomplete one."""
        return self in WAITING

    @property
    def answered(self) -> bool:
        """It carries the person's answer: answered, or applied by a stage since."""
        return self in ANSWERED_STATES


class Section(enum.Enum):
    """The sections of a record its state follows from."""

    ANSWER = "answer"
    APPLIED = "applied"


class AnswerField(Value):
    """A line a confirmed answer carries: `answer:`, `by:`, `at:`."""

    value: str


#: The lines an answer carries before it counts: what was answered, by whom, when.
ANSWER_FIELDS = (AnswerField("answer"), AnswerField("by"), AnswerField("at"))


#: A record waits for a person while it has no answer or an incomplete one.
WAITING = frozenset((DecisionState.OPEN, DecisionState.DRAFT))
#: A record carries the person's answer once answered, and still after a stage applied it.
ANSWERED_STATES = frozenset((DecisionState.ANSWERED, DecisionState.APPLIED))


class Asker(enum.Enum):
    """Who asked: a stage of a story's run, or the skill a person's request ran (`request:` in the record)."""

    STAGE = "stage"
    REQUEST = "request"


class RecordKind(enum.Enum):
    """A question with options; an acceptance — a look at a delivered story, answered `accepted` or corrected; or a
    lesson — what repeats across the stories, answered with the place its correction goes. A lesson holds no story
    back."""

    QUESTION = "question"
    ACCEPTANCE = "acceptance"
    LESSON = "lesson"


class Given(Value):
    """What a person answered: an option's key or their words, as written."""

    value: str

    def accepts(self) -> bool:
        """An answer that accepts a delivery: it begins with `accept` — `accepted`, `Accepted.`, `accept, thanks`."""
        return self.value.strip().lower().startswith("accept")


#: The answer an acceptance takes where the person accepts the delivery.
ACCEPTED = Given("accepted")



class AnswerKind(enum.Enum):
    """What an answer gives: an option the record offers (`option:`), or the person's words (`answer:`)."""

    OPTION = "option"
    WORDS = "answer"


class Answer(Value):
    """The person's answer, who gave it and when."""

    given: Given
    by: Person
    at: Moment
    #: why the person chose it, where they said
    why: typing.Optional[Detail] = None
    #: the stage the answer applies at, where the person named one — else the stage that asked
    applies: typing.Optional[StageName] = None
    #: an option the record offers, or the person's words — the line it is written under
    kind: AnswerKind = AnswerKind.WORDS


class QuestionAnswered(DomainEvent):
    """A person answered a question a run could not answer itself."""

    record: RecordId
    story: typing.Optional[StoryId]
    by: Person
    given: Given
    at: Moment


class DeliveryAccepted(DomainEvent):
    """A person looked at a delivered story and accepted it."""

    record: RecordId
    story: typing.Optional[StoryId]
    by: Person
    given: Given
    at: Moment


class CorrectionAsked(DomainEvent):
    """A person looked at a delivered story and asked for a correction."""

    record: RecordId
    story: typing.Optional[StoryId]
    by: Person
    given: Given
    at: Moment


#: A lesson's options that nobody writes — learning offers them last on every lesson; delivery files the answer alone.
SETTLES_ALONE = ("not-now", "never")


class LessonAnswered(DomainEvent):
    """A person decided where a lesson's correction goes — a place, `not now` or `never`."""

    record: RecordId
    by: Person
    given: Given
    at: Moment


class AcceptanceAsked(DomainEvent):
    """Every gate passed and the story waits for a person's look before it counts as delivered."""

    record: RecordId
    story: StoryId
    at: Moment


class AnswerApplied(DomainEvent):
    """A stage applied the person's answer: the record says by which, and when."""

    record: RecordId
    story: typing.Optional[StoryId]
    stage: StageName
    at: Moment


class Applied(Value):
    """Which stage applied the answer, and when."""

    stage: StageName
    at: Moment


class NotAnswered(DomainException):
    """Only an answered record is applied: one that waits has nothing to apply, one applied is applied once."""

    def __init__(self, record: RecordId, state: DecisionState) -> None:
        super().__init__(f"{record.value} is {state.value} — only an answered record is applied")
        self.record = record


class AlreadyAnswered(DomainException):
    """An answer is never overwritten — a change of mind is a new question."""

    def __init__(self, record: RecordId, state: DecisionState) -> None:
        super().__init__(f"{record.value} is {state.value} already — an answer is never overwritten; a change of "
                         "mind is a new question")


class NotOpen(DomainException):
    """An option is chosen on an open record only: one with an answer, complete or not, is not chosen on again."""

    def __init__(self, record: RecordId, state: DecisionState) -> None:
        super().__init__(f"{record.value} is {state.value} — an option is chosen on an open record")
        self.record = record


class OwnWordsEmpty(DomainException):
    """An answer in the person's own words has words."""

    def __init__(self, record: RecordId) -> None:
        super().__init__(f"{record.value} — own words are empty")
        self.record = record


class OwnWordsNotForAcceptance(DomainException):
    """An acceptance is accepted or corrected — `accept`, never own words."""

    def __init__(self, record: RecordId) -> None:
        super().__init__(f"{record.value} is an acceptance — `accept --correct` takes its words")
        self.record = record


class OptionNotOffered(DomainException):
    """An option is one the record offers."""

    def __init__(self, record: RecordId, option: OptionKey, offered: typing.Sequence[OptionKey]) -> None:
        super().__init__(f"{record.value} offers {', '.join(o.value for o in offered) or 'no option'}, "
                         f"not {option.value}")
        self.record = record
        self.option = option


class NoAcceptance(DomainException):
    """Only an acceptance is accepted."""

    def __init__(self, record: RecordId) -> None:
        super().__init__(f"{record.value} asks a question, not for an acceptance")


class RecordContent(Value):
    """What a record says, read-only: its question, the stage that asked it (while it waits) or applies its answer,
    the answer and who gave it as written, and the answer lines a draft lacks."""

    question: Detail
    stage: typing.Optional[StageName]
    written_answer: Detail
    written_by: Detail
    missing: typing.Tuple[AnswerField, ...]
    #: the options with their first lines, as the record's `## Options` offers them
    option_lines: typing.Tuple[OptionLine, ...] = ()
    #: the kind of question as the asking stage wrote it (`tag:`), "" where it wrote none
    tag: Detail = Detail("")
    #: the stage that asked it (`stage:`), None for a record no stage asked
    asked_by: typing.Optional[StageName] = None
    #: the stage whose run the answer reaches — the one it names (`applies:`), else the one that asked
    applies_at: typing.Optional[StageName] = None
    #: the record as written, front matter aside — what names the files an answer is about
    text: Detail = Detail("")

    def known_tag(self) -> typing.Optional[QuestionTag]:
        """The tag the record names, when it is one of the factory's list; None otherwise."""
        return QuestionTag.written(self.tag)


class DecisionRecord(AggregateRoot[RecordId]):
    """A question beside its story, or the project's own: its options, who asked, its state and its answer, and what
    it says (`content`, read-only — what the gate reads)."""

    def __init__(self, record_id: RecordId, kind: RecordKind, asker: Asker, state: DecisionState,
                 options: typing.Sequence[OptionKey] = (), story: typing.Optional[StoryId] = None,
                 answer: typing.Optional[Answer] = None, *, content: RecordContent) -> None:
        super().__init__()
        self._content = content
        self._id = record_id
        self._kind = kind
        self._asker = asker
        self._state = state
        self._options = tuple(options)
        self._story = story
        self._answer = answer
        self._applied: typing.Optional[Applied] = None
        self._asked: typing.Optional[Moment] = None

    @classmethod
    def restore(cls, record_id: RecordId, kind: RecordKind, asker: Asker, state: DecisionState,
                options: typing.Sequence[OptionKey] = (), story: typing.Optional[StoryId] = None,
                answer: typing.Optional[Answer] = None, *, content: RecordContent) -> DecisionRecord:
        """The decision record as it was kept — the one way a repository builds it."""
        return cls(record_id, kind, asker, state, options, story, answer, content=content)

    @property
    def id(self) -> RecordId:
        return self._id

    @property
    def kind(self) -> RecordKind:
        return self._kind

    @property
    def asker(self) -> Asker:
        return self._asker

    @property
    def state(self) -> DecisionState:
        return self._state

    @property
    def options(self) -> typing.Tuple[OptionKey, ...]:
        return self._options

    @property
    def story(self) -> typing.Optional[StoryId]:
        return self._story

    @property
    def answer_given(self) -> typing.Optional[Answer]:
        return self._answer

    @classmethod
    def ask_acceptance(cls, record_id: RecordId, story: StoryId, delivering: StageName, at: Moment) -> DecisionRecord:
        """A new acceptance: open, asked at the stage that delivers, for a person's look at the story."""
        record = cls(record_id, RecordKind.ACCEPTANCE, Asker.STAGE, DecisionState.OPEN, (), story,
                     content=RecordContent(Detail(f"Accept {story.value}?"), delivering, Detail(""), Detail(""),
                                           ANSWER_FIELDS))
        record._asked = at
        record.register_event(AcceptanceAsked(record_id, story, at))
        return record

    @property
    def asked(self) -> typing.Optional[Moment]:
        """When a new record was asked in this life of it — None for one read as it was kept."""
        return self._asked

    @property
    def applied(self) -> typing.Optional[Applied]:
        """The stage that applied the answer in this life of the record, and when — None where none did."""
        return self._applied

    @property
    def content(self) -> RecordContent:
        """What the record says — its question, the stage, the answer as written."""
        return self._content

    def waits(self) -> bool:
        """Whether it still waits for a person: open, or a draft answer nobody signed."""
        return self._state in WAITING

    def answer_said(self) -> Detail:
        """The answer and who gave it, as a finding quotes them — the one it took, else the one written."""
        if self._answer is not None:
            return Detail(f"{self._answer.given.value!r} by {self._answer.by.value}")
        return Detail(f"{self._content.written_answer.value!r} by {self._content.written_by.value}")

    def given(self) -> typing.Optional[Given]:
        """What the person answered — None while it waits for one."""
        if self._answer is not None:
            return self._answer.given
        return Given(self._content.written_answer.value) if self._state.answered else None

    def answer_sentence(self) -> typing.Optional[Detail]:
        """The sentence the answer leaves in its story — deterministic: where the answer names an option by its label,
        that option's first line; else the answer itself. One line, emphasis and runs of white space taken out. None
        while the record waits."""
        given = self.given()
        if given is None:
            return None
        said = " ".join(given.value.replace("**", "").split())
        label = LABEL.match(said)
        if label:
            named = next((o.line for o in self._content.option_lines
                          if o.key.value.lower() == label.group(1).lower()), None)
            if named is not None:
                return named
        return Detail(said)

    def accepts(self) -> bool:
        """An acceptance the person answered with `accept…`: the delivery is what they wanted."""
        given = self.given()
        return self._kind is RecordKind.ACCEPTANCE and given is not None and given.accepts()

    def corrects(self) -> bool:
        """An acceptance answered with anything but `accept…`: the person asks for a correction."""
        return self._kind is RecordKind.ACCEPTANCE and self._state.answered and not self.accepts()

    def backs_change(self) -> bool:
        """An answer that backs a change of what holds: a question answered, or an acceptance's correction — never
        an acceptance that accepted."""
        if self._kind is RecordKind.ACCEPTANCE:
            return self.corrects()
        return self._kind is RecordKind.QUESTION and self._state.answered

    def reaches(self, stage: StageName, place: typing.Optional[Place] = None) -> bool:
        """The one point that decides whether this record's answer changes or waives a check (WP-243 #26): an answered
        record (or one applied) reaches the stage it applies at — the one its answer names (`applies:`), else the one
        that asked —, and a file only where it names it, by its path or by its file name standing as a word of its
        own. Every gate and every step asks here; none reads a record itself."""
        if not self._state.answered or self._content.applies_at != stage:
            return False
        return place is None or names_file(self._content.text, place)

    def answer(self, answer: Answer) -> None:
        """The person's answer, once: a record answered or applied takes no second one."""
        if self._state in ANSWERED_STATES:
            raise AlreadyAnswered(self._id, self._state)
        self._answer = answer
        self._state = DecisionState.ANSWERED
        if self._kind is RecordKind.QUESTION:
            self.register_event(QuestionAnswered(self._id, self._story, answer.by, answer.given, answer.at))
        elif self._kind is RecordKind.LESSON:
            self.register_event(LessonAnswered(self._id, answer.by, answer.given, answer.at))
        elif answer.given.accepts():
            self.register_event(DeliveryAccepted(self._id, self._story, answer.by, answer.given, answer.at))
        else:
            self.register_event(CorrectionAsked(self._id, self._story, answer.by, answer.given, answer.at))

    def apply(self, stage: StageName, at: Moment) -> None:
        """A stage applied the person's answer: the record is applied, by that stage."""
        if self._state is not DecisionState.ANSWERED:
            raise NotAnswered(self._id, self._state)
        self._state = DecisionState.APPLIED
        self._applied = Applied(stage, at)
        self.register_event(AnswerApplied(self._id, self._story, stage, at))

    def option_line(self, option: OptionKey) -> typing.Optional[Detail]:
        """The first line of the option the record offers under this key, None where it offers none."""
        return next((o.line for o in self._content.option_lines if o.key.value.lower() == option.value.lower()), None)

    def settles_alone(self, option: OptionKey) -> bool:
        """An option the factory writes as the answer without a skill: any of a request's own question — the request
        that asked applies it —, and a lesson's place that nobody writes (`not now`, `never`). A stage's question, an
        acceptance and a lesson's place a skill writes go through the decisions skill."""
        if self._asker is Asker.REQUEST and self._kind is RecordKind.QUESTION:
            return True
        line = self.option_line(option)
        if self._kind is not RecordKind.LESSON or line is None:
            return False
        first = line.value.strip().strip("`*").split()
        return bool(first) and first[0].strip("`*").lower() in SETTLES_ALONE

    def choose(self, option: OptionKey, by: Person, at: Moment, why: typing.Optional[Detail] = None,
               applies: typing.Optional[StageName] = None) -> None:
        """A person's choice among the options of an open record — the option is the whole answer, the reason and the
        stage it applies at kept beside it where the person gave them."""
        if self._state is not DecisionState.OPEN:
            raise NotOpen(self._id, self._state)
        if option not in self._options:
            raise OptionNotOffered(self._id, option, self._options)
        self.answer(Answer(Given(option.value), by, at, why, applies, AnswerKind.OPTION))

    def answer_in_own_words(self, words: Detail, by: Person, at: Moment,
                            applies: typing.Optional[StageName] = None) -> None:
        """A person's answer in their own words where no option says it — `answer: <words>`, no `option:`; the stage
        that asked reads them as its instruction."""
        if self._kind is RecordKind.ACCEPTANCE:
            raise OwnWordsNotForAcceptance(self._id)
        if self._state is not DecisionState.OPEN:
            raise NotOpen(self._id, self._state)
        said = " ".join(words.value.split())
        if not said:
            raise OwnWordsEmpty(self._id)
        self.answer(Answer(Given(said), by, at, None, applies))

    def correct(self, correction: Detail, by: Person, at: Moment) -> None:
        """An acceptance answered with the person's correction: the delivery is not yet what they wanted."""
        if self._kind is not RecordKind.ACCEPTANCE:
            raise NoAcceptance(self._id)
        if Given(correction.value).accepts():
            raise ValueError("a correction that begins with `accept` reads as an acceptance")
        self.answer(Answer(Given(correction.value), by, at))

    def accept(self, by: Person, at: Moment) -> None:
        """An acceptance answered `accepted`: the delivery is what the person wanted."""
        if self._kind is not RecordKind.ACCEPTANCE:
            raise NoAcceptance(self._id)
        self.answer(Answer(ACCEPTED, by, at))


class RoundQuestion(Value):
    """An open question a stage asked while the judge's verdict sent the story back: the record, and the places
    (`<file>:<line>`) its text cites, by file name and line."""

    record: RecordId
    cited: typing.Tuple[Detail, ...]


class JudgedDefect(Value):
    """A defect the judge confirmed: where (`<file>:<line>`, by file name and line) and how severe, as written."""

    where: Detail
    severity: Detail


def names_file(text: Detail, place: Place) -> bool:
    """The text names the file: its path anywhere, or its file name standing as a word of its own."""
    rel = place.value.replace("\\", "/")
    base = rel.rsplit("/", 1)[-1]
    return rel in text.value or re.search(rf"(?<![\w./-]){re.escape(base)}(?![\w.-])", text.value) is not None
