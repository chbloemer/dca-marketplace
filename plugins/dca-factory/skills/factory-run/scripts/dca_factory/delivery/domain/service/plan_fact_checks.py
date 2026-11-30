"""The facts a plan is given, not told: the suffixes the method declares, the refusal style the technical description
states, the bare types the rule suite refuses — rendered into the skeleton and held by the plan gate."""

from __future__ import annotations

from ....building_blocks import DomainService
from ..gateway.stage_evidence import StageEvidence
from ..model.story import Story
from ..model.verdict import CheckName, Findings, Said

PLAN_FACTS = CheckName("plan-facts")


class PlanFactChecks(DomainService):

    @staticmethod
    def held(story: Story, evidence: StageEvidence) -> Findings:
        """Every fact line the skeleton rendered stands in `## Context`, and every `## Changes` element of a kind the
        method gives a suffix carries it — the architecture suite refuses any other name."""
        held = evidence.plan_facts(story)
        if held is None or not (held.facts or held.suffixes):
            return ()
        missing, unsuffixed = held.missing_facts(), held.unsuffixed()
        if missing or unsuffixed:
            said = []
            if missing:
                said.append("`## Context` lost what the project states — put back: "
                            + "; ".join(f"`{fact.value}`" for fact in missing))
            if unsuffixed:
                said.append("these elements lack the suffix declared for their kind: " + ", ".join(
                    f"{row.element.value} ({row.kind.value})" for row in unsuffixed))
            return (PLAN_FACTS.fail(Said("; ".join(said))),)
        return (PLAN_FACTS.ok(Said(f"the plan holds the project's facts ({len(held.facts)}) and the declared "
                                   f"suffixes ({len(held.changes)} element(s))")),)
