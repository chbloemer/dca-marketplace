"""What the verbs dcf shares have in common (WP-237): the moment, who acts, a refusal's line, a commit's line, the
words and named values of a verb's arguments."""

from __future__ import annotations

import os
import sys
import time
import typing

from .....sharedkernel.adapter.outgoing.platform.processes import run
from ....application.shared.backlog_changes import Committed
from ....domain.model.moment import Moment
from ....domain.model.person import Person


class VerbUsage(Exception):
    """The verb's arguments are not ones it takes: its usage on stderr, exit 2."""


def now() -> Moment:
    return Moment(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))


def refused(why: str) -> int:
    sys.stdout.flush()
    sys.stderr.write(f"refused: {why}\n")
    return 1


def person(named: str) -> Person:
    """Who acts: the name given, else git's `user.name`, else the login."""
    who = " ".join(named.split())
    if not who:
        done = run(["git", "config", "user.name"])
        who = done.out.strip() if done.code == 0 else ""
    return Person(who or os.environ.get("USER") or os.environ.get("USERNAME") or "unknown")


def committed_line(committed: Committed) -> None:
    if committed.head:
        print(f"committed: {committed.head}")
    if committed.refusal:
        print(f"left: {committed.refusal}")


def split(verb: str, args: typing.Sequence[str], valued: typing.Sequence[str],
          flags: typing.Sequence[str] = ()) -> typing.Tuple[typing.List[str], typing.Dict[str, str]]:
    """The positional words and the named values of a verb's arguments; an unknown or empty option is a usage error."""
    words: typing.List[str] = []
    named: typing.Dict[str, str] = {}
    rest = list(args)
    while rest:
        word = rest.pop(0)
        if word in valued:
            if not rest:
                raise VerbUsage(verb)
            named[word] = rest.pop(0)
        elif word in flags:
            named[word] = "yes"
        elif word.startswith("--"):
            raise VerbUsage(verb)
        else:
            words.append(word)
    return words, named
