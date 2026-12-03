"""A rule set's index: the rules a skill names for citation (`{#<skill>/<slug>}`), one line each — `<id> | <the rule>`
— with the skill's `applies_to:` at its top, so a review loads the rules it checks and not the skill's procedure,
examples and reasons. Generated from the skill's files and never edited: the marketplace ships it beside a skill's
`SKILL.md` as `rules.md` (`scripts/render-rule-index.py` writes it, `scripts/check-skills.py` refuses one that is
stale or missing), and the runner writes one per rule set into a story's brief folder before the review, from the
skill as the project installs it — a published rule set or the project's own, read alike. One function makes the
text in both places, so the two are the same bytes.

For a project's review the runner gives the index what the project's checks hold (`holder_tables.project_holding`):
a rule a check this project runs holds is left out — the check is its judge — and counted at the top with its id, and
a rule a check could hold is marked `(checkable: <how>)`, a candidate the review's report or a lesson may collect. The
shipped `rules.md` knows no project and leaves nothing out.

A rule is the declaration's line and its continuation lines — indented under it, up to the next item, table row,
heading, blank line or fence. A table row keeps its cells (a checklist's question and fix). Bold markup and a
parenthesis that quotes code (an example) are left out; the rule's words stay as the skill writes them."""

from __future__ import annotations

import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text, split_front
from .....sharedkernel.adapter.outgoing.platform.paths import posix
from ....domain.model.held_rule import Holding
from ....domain.model.story_words import Detail

#: The index's name beside a skill's `SKILL.md`.
INDEX_FILE = "rules.md"
#: The skill file every index begins with; its other Markdown files follow by path.
SKILL_FILE = "SKILL.md"
#: A rule a skill declares, first on its line after a list marker, a checkbox or a table's `|`: the indent, whether
#: it is a table row, the id and the rest of the line.
DECLARED = re.compile(r"^(\s*)(?:(\|)\s*|(?:[-*]|\d+\.)\s+(?:\[[ xX]\]\s+)?)"
                      r"\{#([a-z0-9]+(?:-[a-z0-9]+)*/[a-z0-9]+(?:-[a-z0-9]+)*)\}\s*(.*)$")
#: A line that ends a rule's text: another item, a table row, a heading, a fence, a blank line.
ENDS_RULE = re.compile(r"^\s*(?:(?:[-*]|\d+\.)\s|\||#|```|~~~|$)")
FENCE = re.compile(r"^\s*(?:```|~~~)")
APPLIES_TO = re.compile(r"^applies_to\s*:\s*(.*?)\s*$")


def declared_rules(text: str, skill: str) -> typing.List[typing.Tuple[str, str]]:
    """(id, the rule's words) for each rule <text> declares under the skill's own name <skill>, in their order; a
    declaration inside a fenced block is an example of the form, never a rule."""
    lines = text.splitlines()
    found: typing.List[typing.Tuple[str, str]] = []
    fenced = False
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if FENCE.match(line):
            fenced = not fenced
            continue
        declared = None if fenced else DECLARED.match(line)
        if not declared or declared.group(3).partition("/")[0] != skill:
            continue
        indent, row, rule, rest = declared.groups()
        if row:
            words = " | ".join(cell.strip() for cell in rest.strip().rstrip("|").split("|") if cell.strip())
        else:
            parts = [rest]
            while index < len(lines) and not ENDS_RULE.match(lines[index]) \
                    and len(lines[index]) - len(lines[index].lstrip()) > len(indent):
                parts.append(lines[index].strip())
                index += 1
            words = " ".join(parts)
        found.append((rule, rule_words(words)))
    return found


def rule_words(words: str) -> str:
    """A rule's words on one line: no bold markup, no parenthesis that quotes code — an example —, single spaces."""
    words = without_examples(words.replace("**", ""))
    words = re.sub(r"\s+", " ", words).strip()
    return re.sub(r" +([,.;:?!])", r"\1", words)


def without_examples(words: str) -> str:
    """<words> without each outermost parenthesis that holds a code span; a parenthesis inside a code span is code."""
    kept: typing.List[str] = []
    group: typing.List[str] = []
    depth, code = 0, False
    for char in words:
        if char == "`":
            code = not code
        if not code and char == "(":
            depth += 1
        if depth:
            group.append(char)
        else:
            kept.append(char)
        if not code and char == ")" and depth:
            depth -= 1
            if not depth:
                text = "".join(group)
                if "`" not in text:
                    kept.append(text)
                group = []
    return "".join(kept + group)


def applies_to(text: str) -> str:
    """The `applies_to:` a skill's front matter names, as written — "" where it names none."""
    split = split_front(text)
    for line in split[0] if split else ():
        named = APPLIES_TO.match(line.rstrip("\r\n"))
        if named:
            return named.group(1)
    return ""


def index_text(skill: str, sources: typing.Sequence[typing.Tuple[str, str]],
               holding: typing.Optional[Holding] = None) -> typing.Optional[str]:
    """The index of the skill <skill> from its Markdown files <sources> — (path in the skill folder, text), `SKILL.md`
    first —, or None where it declares no rule. With a project's <holding>, a rule its checks hold is left out and
    counted at the top, and a rule a check could hold is marked."""
    sections = [(path, declared_rules(text, skill)) for path, text in sources]
    sections = [(path, rules) for path, rules in sections if rules]
    if not sections:
        return None
    left_out = [rule for _path, rules in sections for rule, _words in rules
                if holding is not None and holding.holders_of(Detail(rule))]
    sections = [(path, [(rule, marked(words, rule, holding)) for rule, words in rules if rule not in left_out])
                for path, rules in sections]
    sections = [(path, rules) for path, rules in sections if rules]
    skill_text = next((text for path, text in sources if path == SKILL_FILE), "")
    named = applies_to(skill_text)
    head = [
        f"# {skill} — rule index",
        "",
        f"Generated from the skill's rule ids ({', '.join(path for path, _rules in sections)}) — never edit it: change "
        f"the skill and generate it again.",
        "",
        f"applies_to: {named}" if named else "applies_to: every part of a change (the skill names none)",
        "",
        *([f"{len(left_out)} rules held by checks this project runs — not reviewed: {', '.join(left_out)}", ""]
          if left_out else []),
        "One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the "
        "skill's file a section is headed with only to understand one of its rules.",
    ]
    body: typing.List[str] = []
    for path, rules in sections:
        body += ["", f"## {path}", ""]
        body += [f"{rule} | {words}" for rule, words in rules]
    return "\n".join(head + body) + "\n"


def marked(words: str, rule: str, holding: typing.Optional[Holding]) -> str:
    """A rule's words, with how a check could hold it where the project's <holding> names a way."""
    how = holding.how_of(Detail(rule)).value if holding is not None else ""
    return f"{words} (checkable: {how})" if how else words


def skill_sources(folder: str) -> typing.List[typing.Tuple[str, str]]:
    """The Markdown files of the skill folder <folder> — (path in it, `/`-separated; text) —, `SKILL.md` first, the rest
    by path; its index is none of them."""
    found: typing.List[typing.Tuple[str, str]] = []
    for root, dirs, files in os.walk(folder, followlinks=True):
        dirs.sort()
        for name in sorted(files):
            path = posix(os.path.relpath(os.path.join(root, name), folder))
            if not name.endswith(".md") or path == INDEX_FILE:
                continue
            try:
                found.append((path, read_text(os.path.join(root, name))))
            except UnicodeDecodeError:
                continue
    return sorted(found, key=lambda source: (source[0] != SKILL_FILE, source[0]))


def rule_set_indexes(cwd: str, sets: typing.Sequence[str], folders: typing.Sequence[str],
                     holding: typing.Optional[Holding] = None) -> typing.List[typing.Tuple[str, str, str]]:
    """(rule set, its folder from the project root, its index) for each of the rule sets <sets> of the project at <cwd>,
    read where the first of the tools' skill folders <folders> holds it with rule ids — a published rule set or the
    project's own alike; one that declares no rule there is left out. With the project's <holding>, each index leaves
    out what the project's checks hold and marks what a check could."""
    found: typing.List[typing.Tuple[str, str, str]] = []
    for skill in sets:
        for folder in folders:
            text = skill_index(os.path.join(cwd, folder, skill), skill, holding)
            if text is not None:
                found.append((skill, f"{folder}/{skill}", text))
                break
    return found


def skill_index(folder: str, skill: typing.Optional[str] = None,
                holding: typing.Optional[Holding] = None) -> typing.Optional[str]:
    """The index of the skill in <folder> — named <skill>, else after the folder —, or None where it declares no rule;
    with a project's <holding> as `index_text` renders it."""
    name = skill or os.path.basename(os.path.normpath(folder))
    return index_text(name, skill_sources(folder), holding)
