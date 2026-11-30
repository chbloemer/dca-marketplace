"""A markdown file's text and its front matter — the flat subset every file of the project writes."""

from __future__ import annotations

import os
import typing

#: A front-matter value, its shape decided by how it is written and by nothing else: a string (`key: value`), the
#: list of a `key:` followed by `- item` lines, or the map of a `key:` followed by indented `name: value` lines.
#: Every caller takes a key's value from this one reader (`read_front_matter`, `parse_front`) and never re-parses.
FrontValue = typing.Union[str, typing.List[str], typing.Dict[str, str]]
Front = typing.Dict[str, FrontValue]


class MarkdownError(Exception):
    """A project file that cannot be read as the markdown it should be: missing, no front matter, a front-matter line
    that is no `key: value`. The message names the file and says what is wrong."""


#: What the gate calls a project file it cannot read as it should.
GateError = MarkdownError


def read_text(path: str) -> str:
    if not os.path.isfile(path):
        raise MarkdownError(f"{path}: file not found")
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def split_front(text: str) -> typing.Optional[typing.Tuple[typing.List[str], str]]:
    """(front lines, body) by lines: the front matter is the lines between a first line `---` and the next line
    `---` — a `---` inside a line is text. None where the text has no closed front matter. The body is everything
    after the closing `---`, its line ending first, as written."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return None
    for index in range(1, len(lines)):
        if lines[index].rstrip("\r\n") == "---":
            return [line.rstrip("\r\n") for line in lines[1:index]], "".join([lines[index][3:]] + lines[index + 1:])
    return None


def read_front_matter(path: str) -> typing.Tuple[Front, str]:
    """Return (front_matter_dict, body) of the file at <path> — `parse_front` over its text."""
    return parse_front(read_text(path), path)


def parse_front(text: str, name: str) -> typing.Tuple[Front, str]:
    """(front matter, body) of a markdown text, <name> what an error calls it. The flat subset the backlog contract
    prescribes: `key: value`; `key:` followed by `- item` lines (a list); `key:` followed by indented `name: value`
    lines (a map). Nothing else is interpreted; a `key:` whose lines mix both forms is refused."""
    if not text.startswith("---"):
        raise MarkdownError(f"{name}: no front matter (the file must start with ---)")
    split = split_front(text)
    if split is None:
        raise MarkdownError(f"{name}: front matter is not closed by ---")
    front_lines, body = split
    data: Front = {}
    key: typing.Optional[str] = None
    for raw in front_lines:
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith(("-", " ", "\t")) and key:
            data[key] = _nested(name, data[key], line.strip())
            continue
        if ":" not in line:
            raise MarkdownError(f"{name}: cannot read front-matter line {line!r}")
        key, value = line.split(":", 1)
        key, value = key.strip(), _unquoted(value.strip())
        data[key] = value if value else []
    return data, body


def _unquoted(value: str) -> str:
    # `key: ""` is YAML for an empty string: read quoted, it would count as a filled field.
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].strip()
    return value


def _nested(name: str, have: FrontValue, line: str) -> FrontValue:
    """<have> with one more nested <line>: `- item` extends a list, and so does any line under a list already begun;
    an indented `name: value` under nothing yet begins a map, and extends one."""
    if isinstance(have, dict) and have:
        if line.startswith("-") or ":" not in line:
            raise MarkdownError(f"{name}: front-matter line {line!r} is no `name: value` of the map above it")
        entry, value = line.split(":", 1)
        return {**have, entry.strip(): _unquoted(value.strip())}
    if line.startswith("-") or (isinstance(have, list) and have) or ":" not in line:
        item = line[1:].strip() if line.startswith("-") else line
        return (have if isinstance(have, list) else []) + [item]
    entry, value = line.split(":", 1)
    return {entry.strip(): _unquoted(value.strip())}
