"""The decision verbs dcf shares (WP-237): `answer` and `accept` — written, committed alone, their event landed."""

from __future__ import annotations

import os
import typing

from .....sharedkernel.adapter.outgoing.profile.profile_files import place
from ....application.decisions.accept_or_correct import (AcceptanceAnswered, AcceptanceRefused,
                                                         AcceptOrCorrectCommand)
from ....application.decisions.answer_record import AnswerRecordCommand, AnswerRefused, RecordAnswered
from ....application.shared.backlog_changes import Committed
from ....domain.model.decision_record import OptionKey, RecordId
from ....domain.model.stage import StageName
from ....domain.model.story import StoryId
from ....domain.model.story_words import Detail
from . import root
from .verb_common import VerbUsage, committed_line, now, person, refused, split


def answer(args: typing.Sequence[str]) -> int:
    words, named = split("answer", args, ("--why", "--by", "--applies", "--own"))
    own = "--own" in named
    if len(words) != (1 if own else 2) or (own and "--why" in named):
        raise VerbUsage("answer")                 # an option and `--own` exclude each other; own words need no why
    record, option = words[0], ("" if own else words[1])
    why, applies = named.get("--why", "").strip(), named.get("--applies", "").strip()
    result = root.wiring.answer_record(os.getcwd(), place("epics"), place("runs")).execute(AnswerRecordCommand(
        RecordId(record), None if own else OptionKey(option), person(named.get("--by", "")), now(),
        Detail(why) if why else None, StageName(applies) if applies else None,
        Detail(named.get("--own", "")) if own else None))
    match result:
        case AnswerRefused():
            return refused(result.why)
        case RecordAnswered():
            print(f"answered: {result.record.value} — {'in own words' if own else option}")
            committed_line(Committed(result.commit, result.refusal))
            return 0
        case _:
            typing.assert_never(result)


def accept(args: typing.Sequence[str]) -> int:
    words, named = split("accept", args, ("--correct", "--by"))
    if len(words) != 1:
        raise VerbUsage("accept")
    correction = named.get("--correct", "").strip()
    if "--correct" in named and not correction:
        raise VerbUsage("accept")
    result = root.wiring.accept_or_correct(os.getcwd(), place("epics"), place("runs")).execute(AcceptOrCorrectCommand(
        StoryId(words[0]), person(named.get("--by", "")), now(), Detail(correction) if correction else None))
    match result:
        case AcceptanceRefused():
            return refused(result.why)
        case AcceptanceAnswered():
            print(f"corrected: {words[0]} — {result.record.value}; the next run starts it from plan" if correction
                  else f"accepted: {words[0]} — {result.record.value}; the next run delivers it")
            committed_line(Committed(result.commit, result.refusal))
            return 0
        case _:
            typing.assert_never(result)
