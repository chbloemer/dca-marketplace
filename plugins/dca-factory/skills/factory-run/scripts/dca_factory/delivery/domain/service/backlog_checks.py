"""Where a story stands in the backlog: its context on the map, its epic complete, its outcome event the epic's."""

from __future__ import annotations

import re
import typing

from ....building_blocks import DomainService
from ..gateway.stage_evidence import StageEvidence
from ..model.schedule import ContextName
from ..model.stage import StoryKind
from ..model.story import Story, StoryId
from ..model.profile_facts import ContractNumber
from ..model.story_review import ReviewStanding
from ..model.verdict import CheckName, Findings, Said

APPROVED = CheckName("approved")
CONTEXT_MAP = CheckName("context-map")
EPIC = CheckName("epic")
OUTCOME = CheckName("outcome")
#: A word the story names that its source does not know (GATE-STORY-WORDS).
WORDS = CheckName("story-words")
#: A released story's review by fresh readers (GATE-STORY-REVIEW).
REVIEW = CheckName("story-review")
#: The backlog read as one graph: a story's `depends_on:` on a cycle back to itself.
DEPENDS_ON = CheckName("depends-on")

#: The fields an epic states: why it exists, what changes for the user, which outcome event measures it, and who
#: answers domain questions.
EPIC_FIELDS = ("intent", "goal", "metric", "domain_contact")

#: The contract that holds a story's outcome event to its epic's metric.
OUTCOME_CONTRACT = ContractNumber(14)


def normal_name(name: ContextName) -> ContextName:
    """A context's name as the map is read: no markup, lower case, without a trailing `(bounded) context`."""
    text = name.value.strip().strip("`*_\"' ").lower()
    return ContextName(re.sub(r"\s+(bounded\s+)?context$", "", text).strip())


class BacklogChecks(DomainService):
    """The checks over the backlog around a story."""

    @staticmethod
    def context_map(story: Story, evidence: StageEvidence) -> Findings:
        """A story names the context it changes; that context must be on the map. A project without a map is not
        blocked — it has nothing to contradict yet."""
        found = evidence.context_map()
        if found.domain_missing is not None:
            return (CONTEXT_MAP.fail(Said(f"the profile's `domain: {found.domain_missing.value}` names no file")),)
        if found.map is None:
            return (CONTEXT_MAP.skip(Said("the project keeps no context map")),)
        context, where = story.content.context.value, found.map.value
        if normal_name(story.content.context) in found.names:
            return (CONTEXT_MAP.ok(Said(f"context {context!r} is on {where}")),)
        return (CONTEXT_MAP.fail(Said(
            f"{where}: context {context!r} does not appear — a story either changes a context that exists on the map, "
            f"or it is a scoping question, not a story")),)

    @staticmethod
    def epic(story: Story, evidence: StageEvidence) -> Findings:
        epic = evidence.epic(story)
        if epic.unreadable is not None:
            return (EPIC.fail(Said(epic.unreadable.value)),)
        where, name = epic.place.value, epic.name.value
        found = []
        if epic.missing:
            found.append(EPIC.fail(Said(
                f"{where}: epic {name!r} is incomplete — missing {', '.join(f.value for f in epic.missing)}. An epic "
                f"states why it exists (intent), what changes for the user (goal), which outcome event measures it "
                f"(metric) and who answers domain questions (domain_contact).")))
        elif epic.discovery_missing is not None:
            found.append(EPIC.fail(Said(
                f"{where}: `discovery: {epic.discovery_missing.value}` names a report that is not there — the epic links "
                f"the discovery it came from, or no `discovery:` line")))
        else:
            found.append(EPIC.ok(Said(f"epic {name!r} complete ({', '.join(EPIC_FIELDS)})")))
        if epic.dependency_problem is not None:
            found.append(EPIC.fail(Said(f"{where}: {epic.dependency_problem.value}")))
        return tuple(found)

    @staticmethod
    def cycle(story: Story, graph: typing.Mapping[StoryId, typing.Sequence[StoryId]]) -> Findings:
        """A story whose `depends_on:` leads back to itself can never start: the backlog is one graph, and a cycle
        is refused when it is written — never found by the plan stage after an answer closed it."""
        path = BacklogChecks._path_back(story.id, graph)
        if not path:
            return ()
        return (DEPENDS_ON.fail(Said(
            f"`depends_on:` closes a cycle: {' → '.join(s.value for s in (story.id, *path))} — one of them builds "
            f"what the other uses; split the shared part into a story both depend on")),)

    @staticmethod
    def _path_back(start: StoryId, graph: typing.Mapping[StoryId, typing.Sequence[StoryId]]) -> typing.List[StoryId]:
        """The dependencies from <start> that lead back to it, or none."""
        seen: typing.Set[StoryId] = set()
        stack: typing.List[typing.Tuple[StoryId, typing.List[StoryId]]] = [(d, [d]) for d in graph.get(start, ())]
        while stack:
            node, path = stack.pop()
            if node == start:
                return path
            if node in seen:
                continue
            seen.add(node)
            stack.extend((d, path + [d]) for d in graph.get(node, ()))
        return []

    @staticmethod
    def words(story: Story, evidence: StageEvidence) -> Findings:
        """An event or a profile key the story names that its source does not know: the plan stage would stop for it
        hours later, so it is said while the story is written, with the word the source has nearest — a note, never a
        refusal: the plan may add the word on purpose."""
        return tuple(WORDS.note(word.said()) for word in evidence.strange_words(story))

    @staticmethod
    def review(story: Story, evidence: StageEvidence) -> Findings:
        """A story released under the contract that brings the review waits for one: `review.md` made on the story as
        it stands and on its sources as they stand (a cited line the word has moved from is an earlier text too), with
        no row left open — or one that records the readers could not run, said to the person. A
        story released before that contract passes as it is."""
        facts = evidence.review_facts(story)
        if not facts.needs_review():
            return ()
        review = facts.review
        if review is None:
            return (REVIEW.fail(Said("released without a review — `/factory-backlog release` runs the fresh readers "
                                     f"first and writes `review.md` beside the story, `digest: {facts.digest.value}`")),)
        if review.standing is ReviewStanding.STALE:
            return (REVIEW.fail(Said(f"`review.md` {review.why_stale().value} (`reread {story.id.value}`, which the "
                                     f"runner asks itself before the plan) — the story's digest now is "
                                     f"{facts.digest.value}")),)
        if review.open_rows:
            return (REVIEW.fail(Said("`review.md` leaves rows open — "
                                     + "; ".join(row.value for row in review.open_rows)
                                     + " — ask them, or correct the story where the source decides")),)
        if review.standing is ReviewStanding.NOT_RUN:
            return (REVIEW.note(Said("the readers did not run — released without a fresh review")),)
        return (REVIEW.ok(Said("reviewed by fresh readers on the story as it stands, nothing open")),)

    @staticmethod
    def draft_review(story: Story, evidence: StageEvidence) -> Findings:
        """Where a draft's review stands, so the writer knows the digest its record names: none yet, made on an
        earlier text, or rows still open — a note, never a refusal: a draft is still being written."""
        facts = evidence.review_facts(story)
        review = facts.review
        if review is None:
            return (REVIEW.note(Said(f"no review yet — its record names `digest: {facts.digest.value}`")),)
        if review.standing is ReviewStanding.STALE:
            return (REVIEW.note(Said(f"`review.md` {review.why_stale().value} — the story's digest now is "
                                     f"{facts.digest.value}")),)
        if review.open_rows:
            return (REVIEW.note(Said("`review.md` leaves rows open — " + "; ".join(r.value for r in review.open_rows))),)
        if review.standing is ReviewStanding.NOT_RUN:
            return (REVIEW.note(Said("the readers did not run — the review records it; say so before releasing")),)
        return (REVIEW.note(Said("reviewed on the story as it stands, nothing open — ready to release")),)

    @staticmethod
    def outcome(story: Story, contract: ContractNumber, evidence: StageEvidence) -> Findings:
        """The event a story declares under `publishes:` is the epic's outcome event — a word of its `metric:`. Two
        names for one outcome are found here, before a line of code is written."""
        if story.kind is not StoryKind.STORY or contract.value < OUTCOME_CONTRACT.value or not story.content.publishes:
            return ()
        epic = evidence.epic(story)
        if epic.unreadable is not None:
            return ()                                   # `epic` refuses the story already
        metric, name = epic.metric.value, epic.name.value
        events = [e.value for e in story.content.publishes]
        foreign = [e for e in events if not re.search(rf"(?<!\w){re.escape(e)}(?!\w)", metric)]
        if foreign:
            return (OUTCOME.fail(Said(
                f"the story publishes {', '.join(foreign)}, which epic {name!r}'s `metric:` does not name "
                f"({metric.strip() or 'empty'}) — the story names the epic's outcome event as the epic does, or the "
                f"epic's metric is corrected first")),)
        return (OUTCOME.ok(Said(f"the story publishes {', '.join(events)}, the outcome event epic {name!r} is "
                                f"measured by")),)
