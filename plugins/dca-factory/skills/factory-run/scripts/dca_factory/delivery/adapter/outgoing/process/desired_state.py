"""What the factory is asked to be, one record on every OS (WP-243 #30): the runner reads it between stages and between
stories, the verbs write it — no signal carries a meaning, a signal at most wakes a waiting runner.

    backlog   while it is there the worker takes the backlog's stories; `up` lays it, `drain` and `down` take it away
    stop      the factory goes down: `down <by> at <time> for <owner>` after the running stage, `drain …` after the
              last running story (`drain --down`); a file without a mark — a hand `touch` — after the running story.
              A record addressed to another worker (`for <owner>`) is an earlier factory's and asks nothing of this one
"""

from __future__ import annotations

import contextlib
import enum
import os
import typing


class StopAsked(enum.Enum):
    STAGE = "down"          #: after the running stage
    STORIES = "drain"       #: after the last running story


#: The marks a verb writes; a record with one of them is a verb's and `up` takes it back.
MARKS = tuple(mode.value for mode in StopAsked)


def stop_record(path: str, owner: str = "") -> typing.Optional[StopAsked]:
    """What the stop record at <path> asks of the worker <owner>; None where there is none or it is another's."""
    try:
        with open(path, encoding="utf-8") as handle:
            words = handle.read().split()
    except OSError:
        return None
    if owner and "for" in words and words.index("for") + 1 < len(words) and words[words.index("for") + 1] != owner:
        return None
    if words and words[0] == StopAsked.STAGE.value:
        return StopAsked.STAGE
    return StopAsked.STORIES


def write_stop(path: str, asked: StopAsked, by: str, at: str, owner: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f"{asked.value} by {by} at {at}" + (f" for {owner}" if owner else "") + "\n")


def verbs_record(path: str) -> bool:
    """Whether the stop record is one a verb wrote — a hand's `touch` is the person's, and stays."""
    try:
        with open(path, encoding="utf-8") as handle:
            words = handle.read().split()
    except OSError:
        return False
    return bool(words) and words[0] in MARKS


def take_back_stop(path: str) -> bool:
    """A verb's stop record removed (`up`: the factory is wanted again); True when there was one."""
    if not verbs_record(path):
        return False
    with contextlib.suppress(OSError):
        os.remove(path)
    return True


def backlog_on(path: str) -> bool:
    return os.path.isfile(path)


def switch_backlog(path: str, on: bool, by: str = "", at: str = "") -> None:
    if on:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(f"on by {by} at {at}\n")
    else:
        with contextlib.suppress(OSError):
            os.remove(path)
