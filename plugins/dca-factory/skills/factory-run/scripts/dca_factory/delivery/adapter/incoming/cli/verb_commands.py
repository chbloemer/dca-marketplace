"""The verbs the factory shares with dcf (WP-237): `answer`, `accept`, `reopen`, `confirm-owned` and `backlog release |
supersede | deliver-by-hand | free-id | prove` — the same arguments, exits and lines as dcf's scenarios say, so a skill
written against `factory.sh <verb>` runs unchanged on either. Each feature keeps its verbs (`decision_verbs`,
`backlog_verbs`, `delivery_verbs`); this module only hands a verb to its own. A verb writes and commits what it
changed, alone; a refusal is one `refused: …` line on stderr, exit 1, and nothing written; a usage error exits 2."""

from __future__ import annotations

import sys
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from .backlog_verbs import release, supersede
from .common import placed
from .decision_verbs import accept, answer
from .delivery_verbs import confirm_owned, deliver_by_hand, free_id, prove, reopen
from .verb_common import VerbUsage, refused

#: what each verb takes, as `factory.sh help` and a usage error say it
USAGE = {
    "answer": "answer <record> (<option> [--why <words>] | --own \"<words>\") [--by <who>] [--applies <stage>]",
    "accept": "accept <story> [--correct <words>] [--by <who>]",
    "reopen": "reopen <story>",
    "confirm-owned": "confirm-owned <story>",
    "release": "backlog release <story>…",
    "supersede": "backlog supersede <story> [--for <story>]",
    "deliver-by-hand": "deliver-by-hand <story> --by <who> [--force]",
    "free-id": "backlog free-id <prefix>",
    "prove": "backlog prove <story>",
}


VERBS: typing.Dict[str, typing.Callable[[typing.Sequence[str]], int]] = {
    "answer": answer, "accept": accept, "reopen": reopen, "confirm-owned": confirm_owned, "release": release,
    "supersede": supersede, "deliver-by-hand": deliver_by_hand, "free-id": free_id, "prove": prove,
}


def verb_main(argv: typing.Sequence[str]) -> int:
    """`factory-cli.py --verb <verb> <arguments>`: the verb, against the project in the working directory."""
    if not argv or argv[0] not in VERBS:
        sys.stderr.write("usage: factory.sh " + " | ".join(USAGE.values()) + "\n")
        return 2
    verb, args = argv[0], list(argv[1:])
    placed()
    try:
        return VERBS[verb](args)
    except VerbUsage:
        sys.stderr.write(f"usage: factory.sh {USAGE[verb]}\n")
        return 2
    except GateError as error:
        return refused(str(error))
