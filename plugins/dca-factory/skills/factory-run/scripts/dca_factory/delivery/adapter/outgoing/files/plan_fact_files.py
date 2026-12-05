"""The facts a plan stands on that the project's files already state, rendered once for the skeleton and read again by
the plan gate — never told to the stage in prose:

- the suffix the method's configuration (`dca.profile.yaml`, `<kind>_suffix:`) declares for a kind of element;
- the refusal style `product/tech.md` states for the story's context (`Refusals (<context>): …`, else `Refusals: …`);
- the bare types the rule suite refuses, where the project's rule selection switches the refusing rule on. Which rules
  refuse a bare type is the profile's family `refusedTypes.<rule id>: <maturity> :: <what the plan names instead>`,
  written by the rule library's governance preset — the factory knows no rule of it; where the selection sits and how
  it reads is the profile's `experimentalRules: <glob> :: <pattern>`, its first group the opt-in (`all`, `true`, or
  the rule ids). Where the suite's last run left its SARIF where `ruleRuns:` says, that run decides instead: a
  refusing rule counts where the run lists it `enabled`. A project without the family renders no refused type.
"""

from __future__ import annotations

import glob
import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.markdown.sections import section_of
from .....sharedkernel.adapter.outgoing.profile.profile_files import (
    factory_home, METHOD_PROFILE, place, read_flat, shown)
from .rule_run_files import ENABLED, rule_states

#: The profile family that names the rules refusing a bare type: `refusedTypes.<rule id>: <maturity> :: <what>`.
REFUSED_TYPES = "refusedTypes."
RULE_ID = re.compile(r"\b[A-Z]{2,}(?:-[A-Z]{2,})*-\d{3}\b")
SUFFIX_KEY = re.compile(r"^([a-z][a-z_]*)_suffix$")
STYLE = re.compile(r"^\s*(?:[-*]\s*)?Refusals(?:\s*\(([^)]*)\))?\s*:\s*\**\s*(thrown|returned)\b", re.I | re.M)


def declared_suffixes(cwd: str) -> typing.List[typing.Tuple[str, str]]:
    """(kind, suffix) for every `<kind>_suffix:` the method's configuration names — `use case`, `UseCase`."""
    method = read_flat(os.path.join(factory_home() or cwd, METHOD_PROFILE))
    found = []
    for key, value in sorted(method.items()):
        matched = SUFFIX_KEY.match(key)
        suffix = str(value).strip().strip("`\"'")
        if matched and suffix and "{{" not in suffix:
            found.append((matched.group(1).replace("_", " "), suffix))
    return found


def refusal_style(context: str) -> typing.Optional[str]:
    """The refusal style the technical description states for <context>, else for every context; None where none."""
    path = place("tech")
    text = read_text(path) if os.path.isfile(path) else ""
    general = None
    for match in STYLE.finditer(text):
        named, style = (match.group(1) or "").strip().lower(), match.group(2).lower()
        if named and named == context.lower():
            return style
        if not named and general is None:
            general = style
    return general


def opted_in(cwd: str, profile: typing.Mapping[str, typing.Any]) -> typing.Tuple[bool, typing.Set[str]]:
    """(all, ids): the experimental rules the project's selection switches on, read where the profile says."""
    spec = str(profile.get("experimentalRules", "") or "").strip()
    globs, _, pattern = spec.partition(" :: ")
    if not globs or not pattern:
        return False, set()
    wanted = re.compile(pattern, re.M)
    every, ids = False, set()
    root = factory_home() or cwd
    for part in globs.split():
        for path in sorted(glob.glob(os.path.join(root, part), recursive=True)):
            for match in wanted.finditer(read_text(path) if os.path.isfile(path) else ""):
                value = (match.group(1) if match.groups() else match.group(0)).strip().strip("\"'[]").lower()
                every = every or value in ("all", "true")
                ids |= set(RULE_ID.findall(match.group(0).upper()))
    return every, ids


def refusing_rules(profile: typing.Mapping[str, typing.Any]) -> typing.List[typing.Tuple[str, str, str]]:
    """(rule, maturity, what) for every `refusedTypes.<rule>:` line of the profile, in the order of the rule ids. An
    experimental rule refuses only where the project's selection opts in; a released one always."""
    found = []
    for key, value in sorted(profile.items()):
        if not key.startswith(REFUSED_TYPES) or not str(value or "").strip():
            continue
        maturity, _, what = str(value).partition("::")
        found.append((key[len(REFUSED_TYPES):].strip(), maturity.strip().lower() or "experimental", what.strip()))
    return found


def rendered_facts(cwd: str, profile: typing.Mapping[str, typing.Any], context: str) -> typing.List[str]:
    """The fact lines of a plan's `## Context`, in the words the plan gate looks for."""
    lines = []
    suffixes = declared_suffixes(cwd)
    if suffixes:
        lines.append("suffixes: " + ", ".join(f"{kind} `{suffix}`" for kind, suffix in suffixes)
                     + f" — {METHOD_PROFILE}")
    style = refusal_style(context)
    if style:
        lines.append(f"refusals: {style} — {shown(place('tech'))}")
    every, ids = opted_in(cwd, profile)
    states = rule_states(cwd, profile)
    for rule, maturity, what in refusing_rules(profile):
        runs = states.get(rule) == ENABLED if states is not None else maturity == "released" or every or rule in ids
        if runs:
            lines.append(f"refused by the rule suite: {what} ({rule})")
    return lines


def plan_context(plan_text: str) -> typing.List[str]:
    """The lines of the plan's `## Context`, each without its list mark."""
    return [re.sub(r"^\s*[-*]\s+", "", line).strip() for line in section_of(plan_text, "context") or [] if line.strip()]


def plan_changes(plan_text: str) -> typing.List[typing.Tuple[str, str]]:
    """(element, kind) of each row of the plan's `## Changes` table."""
    rows = []
    for line in section_of(plan_text, "changes") or []:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not line.strip().startswith("|") or set(cells[0]) <= set("-: ") \
                or cells[0].lower() == "element":
            continue
        rows.append((cells[0], cells[1]))
    return rows
