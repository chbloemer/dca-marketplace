"""A word a story names in a structured place that its source does not know."""

from __future__ import annotations

import enum

from ....building_blocks import Value
from .story_words import Detail
from .verdict import Said


class WordSource(enum.Enum):
    """Where a word should have stood: the context's glossary (an event) or the profile's schema (a key)."""

    GLOSSARY = "event"
    PROFILE = "profile key"


class StrangeWord(Value):
    """The word as the story writes it, the source that lacks it and the nearest word that source has — "" where none
    is close."""

    word: Detail
    source: WordSource
    nearest: Detail

    def said(self) -> Said:
        where = "the context's glossary" if self.source is WordSource.GLOSSARY else "the profile schema"
        near = f" — did you mean `{self.nearest.value}`?" if self.nearest.value else ""
        return Said(f"{self.source.value} `{self.word.value}` is not in {where}{near}")
