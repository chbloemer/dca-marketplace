"""The holder tables — which check holds which rule of a rule set (WP-235) — and whether this project runs that check.

A holder table is `holders.md`, kept where the holder lives: the factory's own beside its workflow (`GATE-*` checks,
which the gate runs on every story) and one beside a skill of the project that carries a rule suite (a skill folder's
`holders.md`, e.g. the method's rule suite). Its `## Rules` table has one row per rule — `rule:<id>`, the checks that
hold it in full (`held by`, empty where none does) and how a check could hold it —, and a table whose front matter names
`runs_with: <profile key>` gives each holder its set and maturity under `## Holders`: those holders are rules of the
suite that profile command runs, and they run in this project only where

- the profile names the command (`runs_with:`), and its rule selection is found: `ruleSets: <glob> :: <pattern>` (the
  first group the sets the selection runs; a file without the line runs every set) and `rulesOff: <glob> ::
  <pattern>` (each match's first group: rule ids or sets switched off or only warned) — a governance preset writes
  both;
- the holder's set is selected in every selection file the glob finds and it is not switched off;
- a released holder, or an experimental one the selection opts in to (`experimentalRules:`, as the plan's facts read
  it).

Where the suite's last run left its SARIF where `ruleRuns:` says (`rule_run_files`), that run decides instead: a
holder runs where the run lists it `enabled`, and the selection lines are not read.

Where the factory cannot tell — no command, no selection line in the profile, no selection file, a holder without its
row under `## Holders` — the holder does not run, and its rule stays in the review. A table without `runs_with:` holds
by the factory's gate: a holder runs where the gate has its rule. One reading for every project; the factory knows no
rule of a suite, only what the tables and the profile say."""

from __future__ import annotations

import glob
import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text, split_front
from .....sharedkernel.adapter.outgoing.profile.profile_files import factory_home
from ....domain.model.held_rule import HolderRow, Holding, holding_of
from ....domain.model.story_words import Detail
from ..workflow.rule_files import FOLDER as RULES_FOLDER, FOLDERS as RULE_FOLDERS
from .plan_fact_files import opted_in
from .rule_run_files import ENABLED, rule_states
from .skill_rules import SKILL_FOLDERS

#: A holder table's name, beside a skill's `SKILL.md` or the factory's workflow.
HOLDERS_FILE = "holders.md"
#: The factory's own table: the gate's checks.
FACTORY_HOLDERS = os.path.join(os.path.dirname(RULES_FOLDER), HOLDERS_FILE)
#: The profile lines that say where the rule selection of a suite sits and how it reads, `<glob> :: <pattern>`.
RULE_SETS, RULES_OFF = "ruleSets", "rulesOff"
CITED = re.compile(r"^`?rule:([a-z0-9]+(?:-[a-z0-9]+)*/[a-z0-9]+(?:-[a-z0-9]+)*)`?$")
HEADING = re.compile(r"^##\s+(.+?)\s*$")


class HolderTable(typing.NamedTuple):
    """One holder table as written: what runs its holders (`runs_with:`, "" for the gate), its rows, and each holder's
    set and maturity (`## Holders`)."""

    runs_with: str
    rows: typing.List[HolderRow]
    holders: typing.Dict[str, typing.Tuple[str, str]]


def table_rows(text: str, section: str) -> typing.List[typing.List[str]]:
    """The body rows of the first table under `## <section>` of <text>, each as its cells — header and rule left out."""
    rows: typing.List[typing.List[str]] = []
    inside = header = False
    for line in text.splitlines():
        heading = HEADING.match(line)
        if heading:
            if inside:
                break
            inside, header = heading.group(1).strip().lower() == section.lower(), False
            continue
        if not inside or not line.strip().startswith("|"):
            if inside and rows and not line.strip():
                break
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not header:
            header = True
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        rows.append(cells)
    return rows


def read_table(text: str) -> HolderTable:
    """A holder table's text, read: front matter (`runs_with:`), `## Rules` (rule, held by, how) and `## Holders`
    (holder, set, maturity). A row whose first cell cites no rule as `rule:<id>` is not read."""
    split = split_front(text)
    runs_with = ""
    for line in split[0] if split else ():
        key, _, value = line.partition(":")
        if key.strip() == "runs_with":
            runs_with = value.strip()
    rows = []
    for cells in table_rows(text, "Rules"):
        cited = CITED.match(cells[0]) if cells else None
        if not cited:
            continue
        held_by = tuple(Detail(h) for h in re.split(r"[,\s]+", cells[1] if len(cells) > 1 else "") if h)
        rows.append(HolderRow(Detail(cited.group(1)), held_by, Detail(cells[2] if len(cells) > 2 else "")))
    holders = {cells[0].strip("`"): (cells[1].strip("`").lower(), cells[2].strip("`").lower())
               for cells in table_rows(text, "Holders") if len(cells) >= 3 and cells[0]}
    return HolderTable(runs_with, rows, holders)


def holder_tables(cwd: str) -> typing.List[typing.Tuple[str, HolderTable]]:
    """(path, table) of every holder table that reaches the project at <cwd>: the factory's, and each installed skill's
    `holders.md` — a skill read once, where the first tool's skill folder holds it."""
    paths = [FACTORY_HOLDERS] if os.path.isfile(FACTORY_HOLDERS) else []
    seen: typing.Set[str] = set()
    for folder in SKILL_FOLDERS:
        base = os.path.join(cwd, folder)
        for skill in sorted(os.listdir(base)) if os.path.isdir(base) else ():
            path = os.path.join(base, skill, HOLDERS_FILE)
            if skill not in seen and os.path.isfile(path):
                seen.add(skill)
                paths.append(path)
    return [(path, read_table(read_text(path))) for path in paths]


def gate_has(holder: str) -> bool:
    """Whether the factory's rulebook has the check <holder> — a rule of its gate."""
    part = RULE_FOLDERS.get(holder.split("-", 1)[0])
    return part == "gate" and os.path.isfile(os.path.join(RULES_FOLDER, part, f"{holder}.md"))


def selection_texts(root: str, spec: str) -> typing.Optional[typing.Tuple[re.Pattern[str], typing.List[str]]]:
    """(pattern, texts of the files the glob finds) of a `<glob> :: <pattern>` profile line; None where it names none or
    no file holds the selection."""
    globs, _, pattern = spec.strip().partition(" :: ")
    if not globs.strip() or not pattern.strip():
        return None
    paths = sorted({path for part in globs.split() for path in glob.glob(os.path.join(root, part), recursive=True)
                    if os.path.isfile(path)})
    if not paths:
        return None
    return re.compile(pattern, re.M), [read_text(path) for path in paths]


def values(match: re.Match[str]) -> typing.List[str]:
    """The words of a selection line's first group — a list in any of the stacks' forms."""
    value = match.group(1) if match.groups() else match.group(0)
    return [word.strip("\"'[]").lower() for word in re.split(r"[,\s]+", value) if word.strip("\"'[]")]


def suite_runs(cwd: str, profile: typing.Mapping[str, typing.Any],
               table: HolderTable) -> typing.Callable[[str], bool]:
    """Which holders of a suite's table <table> run in the project at <cwd> (module docstring)."""
    root = factory_home() or cwd
    command = str(profile.get(table.runs_with, "") or "").strip()
    states = rule_states(cwd, profile) if command else None
    if states is not None:
        return lambda holder: holder in table.holders and states.get(holder.upper()) == ENABLED
    sets = selection_texts(root, str(profile.get(RULE_SETS, "") or ""))
    off = selection_texts(root, str(profile.get(RULES_OFF, "") or ""))
    if not command or sets is None or off is None:
        return lambda _holder: False
    selected: typing.List[typing.Optional[typing.Set[str]]] = []
    for text in sets[1]:
        found = sets[0].search(text)
        selected.append(set(values(found)) if found else None)
    switched = {word for text in off[1] for found in off[0].finditer(text) for word in values(found)}
    every, ids = opted_in(cwd, profile)

    def runs(holder: str) -> bool:
        named = table.holders.get(holder)
        if named is None:
            return False
        rule_set, maturity = named
        if any(chosen is not None and rule_set not in chosen for chosen in selected):
            return False
        if holder.lower() in switched or rule_set in switched:
            return False
        return maturity == "released" or every or holder in ids
    return runs


def project_holding(cwd: str, profile: typing.Mapping[str, typing.Any]) -> Holding:
    """What the checks the project at <cwd> runs hold of the rule sets' rules — every holder table read, each holder
    asked of the check that runs it."""
    rows: typing.List[HolderRow] = []
    running: typing.Set[Detail] = set()
    for _path, table in holder_tables(cwd):
        runs = suite_runs(cwd, profile, table) if table.runs_with else gate_has
        for row in table.rows:
            rows.append(row)
            running |= {holder for holder in row.holders if runs(holder.value)}
    return holding_of(rows, running)

