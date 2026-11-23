"""A story's structured words read against its context's glossary and the profile's schema — only `publishes:` and the
backticked code words of its criteria, never free prose."""

from __future__ import annotations

import difflib
import os
import re
import typing

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter, read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import (
    PROFILE_FAMILIES, PROFILE_KEYS, unknown_profile_keys)
from .....spec.api import story_entries
from ....domain.model.strange_word import StrangeWord, WordSource
from ....domain.model.story_words import Detail
from ....domain.service.profile_checks import MODEL_TOOLS
from .story_spec_files import glossary_place

#: A code word in backticks.
CODE = re.compile(r"`([^`\n]+)`")
#: An event as a story writes it: two or more capitalised parts, nothing else (`StoryReleased`).
EVENT = re.compile(r"^[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+$")
#: A profile key as a story writes it, alone or with its value (`model.claude.judge`, `parallel: 2`).
KEY = re.compile(r"^([a-z][A-Za-z]*(?:\.[A-Za-z0-9_-]+)*)(:\s.*)?$")
#: The heads a dotted word must start with to be taken for a key without a value (`model.judge`, not `a.b`).
HEADS = frozenset(k.split(".")[0] for k in PROFILE_KEYS) | frozenset(f.rstrip(".") for f in PROFILE_FAMILIES)


def strange_words(cwd: str, story_path: str) -> typing.Tuple[StrangeWord, ...]:
    """The words of the story at <story_path> its sources under <cwd> do not know."""
    front, body = read_front_matter(story_path)
    words = code_words(body)
    glossary = os.path.join(cwd, glossary_place(front)) if glossary_place(front) else ""
    return tuple(strange_events(published(front) + [w for w, _p in words if EVENT.match(w)], glossary)
                 + strange_keys(words))


def published(front: typing.Mapping[str, typing.Any]) -> typing.List[str]:
    """The events of `publishes:`, as a list or one word."""
    value = front.get("publishes")
    items = value if isinstance(value, list) else [value] if value else []
    return [str(item).strip() for item in items if str(item).strip()]


def code_words(body: str) -> typing.List[typing.Tuple[str, bool]]:
    """The backticked words of the story's criteria, in their order, each once — with whether its line speaks of the
    profile (only there is `name: value` taken for a profile key, never a hand-over's or a story's field)."""
    seen: typing.Dict[str, bool] = {}
    for item in story_entries(body):
        for line in item.get("lines") or ():
            for word in CODE.findall(str(line)):
                seen[word.strip()] = seen.get(word.strip(), False) or "profile" in str(line).lower()
    return list(seen.items())


def strange_events(events: typing.Sequence[str], glossary: str) -> typing.List[StrangeWord]:
    """The events the glossary does not carry as a whole word — its designed words count as known."""
    if not glossary or not os.path.isfile(glossary):
        return []
    text = read_text(glossary)
    known = sorted(set(re.findall(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+\b", text)))
    found: typing.List[StrangeWord] = []
    for event in dict.fromkeys(events):
        if not re.search(rf"\b{re.escape(event)}\b", text):
            near = difflib.get_close_matches(event, known, n=1, cutoff=0.6)
            found.append(StrangeWord(Detail(event), WordSource.GLOSSARY, Detail(near[0] if near else "")))
    return found


def strange_keys(words: typing.Sequence[typing.Tuple[str, bool]]) -> typing.List[StrangeWord]:
    """The profile keys the schema does not know, each with the key the profile has nearest — a `model.` key also
    when it names no tool (`model.judge` for `model.<tool>.judge`)."""
    found: typing.List[StrangeWord] = []
    for word, of_profile in words:
        match = KEY.match(word)
        if not match:
            continue
        key = match.group(1)
        if match.group(2) is not None and not of_profile:
            continue                                    # `back: build` is a field, unless its line names the profile
        if match.group(2) is None and ("." not in key or key.split(".")[0] not in HEADS):
            continue                                    # a dotted word alone is a key only under a known head
        if any(w.word.value == key for w in found):
            continue
        unknown = unknown_profile_keys({key: ""})
        if unknown:
            found.append(StrangeWord(Detail(key), WordSource.PROFILE, Detail(unknown[0][1] or "")))
        elif key == "model":
            found.append(StrangeWord(Detail(key), WordSource.PROFILE, Detail(f"model.{MODEL_TOOLS[0]}")))
        elif key.startswith("model.") and key.split(".")[1] not in MODEL_TOOLS:
            rest = key.split(".")[1:]
            near = f"model.{MODEL_TOOLS[0]}.{rest[0]}" if len(rest) == 1 else ""
            found.append(StrangeWord(Detail(key), WordSource.PROFILE, Detail(near)))
    return found
