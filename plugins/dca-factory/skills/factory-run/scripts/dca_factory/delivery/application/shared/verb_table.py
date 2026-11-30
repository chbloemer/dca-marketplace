"""The one verb table (WP-243 #19): every command a person can give the factory, in its shell form (`factory.sh
<verb> [<sub-verb>] … --<flag>`) and its agent form (`/<skill> …`). The shell's parser takes its verbs and the flags
it reads from here, and every view that offers a next command builds it here — so an offer can never name a verb, a
sub-verb, a flag or a skill that does not exist: `shell(…)` and `agent(…)` refuse one."""

from __future__ import annotations

import dataclasses
import re
import typing

from ....building_blocks import UseCaseException

#: The runner as a terminal starts it in a project.
RUNNER = "bash .agents/factory/factory.sh"


class UnknownVerb(UseCaseException):
    """An offer or a command line names a verb, a sub-verb, a flag or a skill the table does not have."""


@dataclasses.dataclass(frozen=True)
class Verb:
    """One shell verb: its words (`backlog release` is two) and the flags it takes."""

    words: typing.Tuple[str, ...]
    flags: typing.FrozenSet[str] = frozenset()


def _verb(words: str, *flags: str) -> Verb:
    return Verb(tuple(words.split()), frozenset(flags))


#: Every shell verb, its flags — the grammar of `factory.sh`, its header and its parser alike.
SHELL: typing.Tuple[Verb, ...] = (
    _verb("setup", "--tool", "--copy", "--link", "--from", "--check", "--write", "--replace"),
    _verb("update", "--from", "--copy", "--link", "--adopt"),
    _verb("run", "--story", "--tool", "--from", "--watch", "--stay", "--lane", "--interval", "--max-stages",
          "--story-budget", "--shared-builder", "--shared-verifier", "--separate-stages", "--parallel", "--keep-going",
          "--dry-run"),
    _verb("up", "--serve", "--port", "--by", "--tool", "--parallel", "--interval", "--keep-going"),
    _verb("drain", "--down", "--by"),
    _verb("down", "--now", "--no-wait", "--by"),
    _verb("serve", "--port", "--open", "--background", "--stop", "--fixture"),
    _verb("request", "--by", "--option", "--from"),
    _verb("requests", "--format", "--drop", "--retry"),
    _verb("status", "--all", "--story", "--epic", "--usage", "--refusals", "--brief", "--session-start", "--format",
          "--color", "--live"),
    _verb("backlog", "--check", "--all", "--format"),
    _verb("backlog release"),
    _verb("backlog supersede", "--for"),
    _verb("backlog deliver-by-hand", "--by", "--force"),
    _verb("backlog free-id"),
    _verb("backlog prove"),
    _verb("backlog backfill-created"),
    _verb("decisions", "--story", "--format"),
    _verb("answer", "--why", "--own", "--by", "--applies"),
    _verb("accept", "--correct", "--by"),
    _verb("reopen"),
    _verb("confirm-owned"),
    _verb("lessons", "--write", "--cleanup", "--issue", "--format"),
    _verb("spec", "--context", "--format"),
    _verb("spec-delta", "--format"),
    _verb("rules", "--stage", "--kind", "--story", "--format", "--check"),
    _verb("brief", "--format"),
    _verb("release-claim", "--force"),
    _verb("release", "--force"),                     # release-claim's earlier name, kept one version
    _verb("integrate"),
    _verb("gate"),
    _verb("follow", "--story", "--process", "--once", "--lines", "--all", "--format"),
    _verb("discover", "--check", "--list", "--format"),
    _verb("help", "--format"),
    _verb("check", "--staged", "--checks", "--parity"),
    _verb("verify", "--story", "--fixtures", "--group", "--jobs"),
)

#: Every agent form: the skills a session runs, each by its name.
SKILLS: typing.FrozenSet[str] = frozenset((
    "/factory-run", "/factory-status", "/factory-backlog", "/factory-decisions", "/factory-discover", "/factory-help",
    "/factory-setup", "/factory-update", "/factory-verify", "/dca-describe", "/dca-new",
))

#: A flag as a command line or an offer writes it — also inside `[…]` or `[--a|--b]`.
FLAG = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]*)")


def verb_of(words: typing.Sequence[str]) -> typing.Optional[Verb]:
    """The table's verb the words begin with — the longest that fits (`backlog release` before `backlog`)."""
    fitting = [v for v in SHELL if tuple(words[:len(v.words)]) == v.words]
    return max(fitting, key=lambda v: len(v.words)) if fitting else None


def shell_verbs() -> typing.FrozenSet[str]:
    """The first words of every shell verb: what the parser dispatches on."""
    return frozenset(v.words[0] for v in SHELL)


def shell(line: str) -> str:
    """A shell command as an offer shows it: `<runner> <line>`, its verb and every flag held to the table."""
    words = line.split()
    verb = verb_of(words)
    if verb is None:
        raise UnknownVerb(f"`factory.sh {line}` names no verb of factory.sh")
    rest = words[len(verb.words):]
    if rest and not rest[0].startswith("--") and any(v.words[:len(verb.words)] == verb.words and v != verb
                                                     for v in SHELL):
        raise UnknownVerb(f"`factory.sh {line}`: {rest[0]!r} is no sub-verb of `{' '.join(verb.words)}`")
    unknown = sorted(set(FLAG.findall(" ".join(words[len(verb.words):]))) - verb.flags)
    if unknown:
        raise UnknownVerb(f"`factory.sh {line}`: {', '.join(unknown)} is no flag of `{' '.join(verb.words)}`")
    return f"{RUNNER} {line}"


def agent(line: str) -> str:
    """An agent command as an offer shows it: `/<skill> …`, the skill held to the table."""
    if line.split()[:1] and line.split()[0] in SKILLS:
        return line
    raise UnknownVerb(f"`{line}` names no skill of the factory")


def checked(skill: str, shell_line: str) -> None:
    """An offer's two forms as a view received them: each must parse against the table (empty: no such form)."""
    if skill:
        agent(skill)
    if shell_line:
        if not shell_line.startswith(RUNNER + " "):
            raise UnknownVerb(f"`{shell_line}` is no command of factory.sh — an offer names `{RUNNER} <verb>`")
        shell(shell_line[len(RUNNER) + 1:])


def forms(skill: str, line: str) -> None:
    """A command as the help lists it — the agent form and the shell form without the runner — held to the table."""
    if skill:
        agent(skill)
    if line:
        shell(line)


def said(line: str) -> str:
    """A shell command as a sentence names it — `factory.sh <line>` —, held to the table like an offer."""
    shell(line)
    return f"factory.sh {line}"
