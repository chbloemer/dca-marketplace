"""Where a cited source stands: `<file>#<anchor>` names an identity in the file — a heading (a glossary term, a story's
criterion key, any markdown heading), a table row by its first cell (a glossary row), or a code symbol by its
definition — and the section it heads holds the cited word. An identity does not drift when the lines around it move.
`<file>:<line>` names a location; it is read only for a review made under a contract before the anchors. Such a line
drifts with every edit of its file: a cited word that stands on another line of the file now has moved
(`line_moved`), and the review that cites it was made on an earlier text of its source — stale, never an open row; a
word the file no longer holds at all is a source that no longer says it."""

from __future__ import annotations

import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text

#: The contract from which a cited source is an anchor: a review made under an older one keeps its line citations.
ANCHORED_CONTRACT = 43
#: `<file>:<line>` — the citation of a review made before the anchors.
CITED_LINE = re.compile(r"^`?([^`:#\s]+):(\d+)`?$")
#: `<file>#<anchor>` — the anchor is the heading's text, the row's first cell or the symbol's name.
CITED_ANCHOR = re.compile(r"^`?([^`#\s]+)#([^`]+?)`?$")
#: Where a code symbol is defined, when the profile's `symbolDefinition:` names no other form: the name as a whole word
#: after a word that declares it. `{name}` stands for the escaped symbol. Data, never a branch per language — a stack
#: whose declarations read otherwise names its own pattern in the profile.
DEFINITION = (r"\b(?:class|interface|enum|record|struct|trait|type|object|protocol|module|namespace|impl|fn|fun|func"
              r"|function|def|sub|let|const|val|var)\s+{name}\b")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def identity(text: str) -> str:
    """A heading's or a cell's text as an anchor compares it: without backticks and emphasis, trimmed."""
    return text.replace("`", "").replace("**", "").strip()


def heads(text: str, anchor: str) -> bool:
    """Whether a heading's or a cell's text is the anchor — the whole text, or the text up to a following word that
    is no part of the name (`### Backlog (backlog)`, `#### claimed-before-run (happy path)`)."""
    text, anchor = identity(text), identity(anchor)
    return text == anchor or text.startswith(anchor) and not re.match(r"[\w-]", text[len(anchor)])


def section(lines: typing.Sequence[str], anchor: str, definition: str = "") -> typing.Optional[typing.Tuple[int, int]]:
    """(first, end) of the lines the anchor heads, end exclusive — a heading to the next heading of its level or
    above, a table row alone, a definition to the first line indented no deeper that is no closing bracket; None
    where the file names no such identity."""
    fenced = False
    for number, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
            continue
        found = None if fenced else HEADING.match(line)
        if found and heads(found.group(2), anchor):
            level, end, inner = len(found.group(1)), len(lines), False
            for later in range(number + 1, len(lines)):
                if FENCE.match(lines[later]):
                    inner = not inner
                    continue
                deeper = None if inner else HEADING.match(lines[later])
                if deeper and len(deeper.group(1)) <= level:
                    end = later
                    break
            return number, end
    for number, line in enumerate(lines):
        cells = line.strip().strip("|").split("|") if line.strip().startswith("|") else []
        if cells and heads(cells[0], anchor):
            return number, number + 1
    pattern = re.compile((definition or DEFINITION).replace("{name}", re.escape(identity(anchor))))
    for number, line in enumerate(lines):
        if pattern.search(line):
            indent = len(line) - len(line.lstrip())
            end = number + 1
            while end < len(lines):
                below = lines[end]
                if below.strip() and len(below) - len(below.lstrip()) <= indent:
                    if below.strip()[0] in ")]}":
                        end += 1
                    break
                end += 1
            return number, end
    return None


def line_moved(cwd: str, source: str, cites: str, contract: int) -> int:
    """Where the cited word stands now, 1-based, when a review made under <contract> below `ANCHORED_CONTRACT` cites
    it as `<file>:<line>` and the line no longer says it but another line of the file does — the file grew or shrank
    around it since the review; 0 where the line still says it, the citation is an anchor, or the word is gone. The
    word stands elsewhere only as a word of its own: `Widget` inside `Widgets` is another word, not the cited one."""
    word = cites.strip().strip("`")
    located = CITED_LINE.match(source.strip())
    if contract >= ANCHORED_CONTRACT or not located or not word:
        return 0
    path = os.path.join(cwd, located.group(1))
    if not os.path.isfile(path):
        return 0
    lines, line = read_text(path).splitlines(), int(located.group(2))
    if 1 <= line <= len(lines) and word in lines[line - 1]:
        return 0
    alone = re.compile(rf"(?<![\w-]){re.escape(word)}(?![\w-])")
    return next((number + 1 for number, text in enumerate(lines) if alone.search(text)), 0)


def source_fails(cwd: str, source: str, cites: str, contract: int, definition: str = "") -> str:
    """Why a cited source does not hold — "" where its anchor resolves and the cited word stands in its section. A
    review made under <contract> below `ANCHORED_CONTRACT` may cite `<file>:<line>` instead, read as it was then."""
    word = cites.strip().strip("`")
    anchored = CITED_ANCHOR.match(source.strip())
    if anchored:
        rel, anchor = anchored.group(1), anchored.group(2).strip()
        path = os.path.join(cwd, rel)
        if not os.path.isfile(path):
            return f"cites {rel}, which does not exist"
        lines = read_text(path).splitlines()
        span = section(lines, anchor, definition)
        if span is None:
            return f"cites `{anchor}` in {rel}, which names no such heading, row or definition"
        if not word or not any(word in line for line in lines[span[0]:span[1]]):
            return f"cites `{word}` under {rel}#{anchor}, whose section does not say it"
        return ""
    located = CITED_LINE.match(source.strip())
    if contract >= ANCHORED_CONTRACT or not located:
        return f"cites no `<file>#<anchor>` ({source or 'empty'}) — a heading, a table row or a symbol, never a line"
    rel, line = located.group(1), int(located.group(2))
    path = os.path.join(cwd, rel)
    if not os.path.isfile(path):
        return f"cites {rel}, which does not exist"
    lines = read_text(path).splitlines()
    if not 1 <= line <= len(lines):
        return f"cites line {line} of {rel}, which has {len(lines)}"
    if not word or word not in lines[line - 1]:
        return f"cites `{word}` on {rel}:{line}, which does not say it"
    return ""
