"""The facts a plan stands on that the project's files already state, rendered once for the skeleton and read again by
the plan gate — never told to the stage in prose:

- the suffix the method's configuration (`dca.profile.yaml`, `<kind>_suffix:`) declares for a kind of element;
- the refusal style `product/tech.md` states for the story's context (`Refusals (<context>): …`, else `Refusals: …`);
- the bare types the rule suite refuses, where the project's rule selection switches the refusing rule on. Where the
  selection sits and how it reads is the profile's `experimentalRules: <glob> :: <pattern>` — data a preset carries
  per rule library, its first group the opt-in (`all`, `true`, or the rule ids).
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

#: The rules that refuse a bare type, the same id in every library, with their maturity there and what the plan
#: names instead. An experimental one runs only where the project's selection opts in; a released one always.
REFUSING_RULES = (
    ("DCA-TAC-025", "experimental",
     "a bare primitive, text or point in time in a domain type — each such field gets a value type"),
    ("DCA-USE-022", "experimental", "a bare primitive or text as a use case's result"),
)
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
    for rule, maturity, what in REFUSING_RULES:
        if maturity == "released" or every or rule in ids:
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
