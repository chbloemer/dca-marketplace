"""A test that replaces what produces its scenario's observation with a double asserts its own stub (WP-243 row 44)."""

from __future__ import annotations

import typing

from ....building_blocks import DomainService
from ..gateway.stage_evidence import StageEvidence
from ..model.stage import StoryKind
from ..model.story import Story
from ..model.story_words import Place
from ..model.test_facts import MappedTest, TestSource
from ..model.verdict import CheckName, Findings, Said

STUB_READ_BACK = CheckName("stub-read-back")


class DoubleChecks(DomainService):
    """Read from the plan's `produced by:` and the tests' source, with the profile's patterns for a double."""

    @staticmethod
    def read_back(story: Story, tests: typing.Tuple[MappedTest, ...], evidence: StageEvidence) -> Findings:
        """No test of a scenario makes a double of a type the plan names as producing what the scenario observes: its
        assertion would then read back the value the test itself gave the double. Silent where the plan names no
        producer or the profile no pattern."""
        if story.kind is not StoryKind.STORY or not tests:
            return ()
        producers = evidence.produced_by(story.id)
        patterns = evidence.test_doubles()
        if not producers or not patterns:
            return ()
        sources: typing.Dict[Place, typing.Optional[TestSource]] = {}
        doubled, held = [], 0
        for produced in producers:
            for test in (t for t in tests if t.key == produced.key and t.place is not None):
                assert test.place is not None
                if test.place not in sources:
                    sources[test.place] = evidence.test_source(test.place)
                source = sources[test.place]
                if source is None:
                    continue
                hits = [t.value for t in produced.types if any(p.doubles(t, source) for p in patterns)]
                if hits:
                    doubled.append(f"{produced.key.value}: {test.selector.value} doubles {', '.join(hits)}")
                else:
                    held += 1
        if doubled:
            return (STUB_READ_BACK.fail(Said(
                "a test replaces what the plan says produces its scenario's observation with a double, so it asserts "
                "the value it gave the double itself — use the real type and double what lies below it: "
                + "; ".join(doubled[:8]) + (" …" if len(doubled) > 8 else ""))),)
        return (STUB_READ_BACK.ok(Said(f"no test doubles its scenario's producer ({held} test(s))")),) if held else ()
