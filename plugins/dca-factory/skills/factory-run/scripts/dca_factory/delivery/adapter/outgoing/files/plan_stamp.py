"""The plan's stamp in the journal: the first passing gate of the current plan pass that read the plan — the plan gate
the plan stage runs over what it wrote, else the first gate after it — records the plan's digest among what it read
(`read=plan.md@<digest>`) and the contract it held the story to (`contract=`). A plan pass begins with the gate
before the plan stage (`before=1`), which reads no plan; the plan stays as its stamp says until the next one begins, so
a later stage cannot change it (`PlanOrigin`). No write order decides: only what the gates recorded they judged."""

from __future__ import annotations

import hashlib
import os
import typing

from .....sharedkernel.adapter.outgoing.platform.files import read_raw
from .journal_files import journal_events
from .verdicts import GONE, digest_of, recorded_reads, same_digest
from ..pipeline.stage_rows import stage_files, stage_of
from ....domain.model.plan_facts import PlanOrigin, PlanStamp
from ....domain.model.profile_facts import ContractNumber
from ....domain.model.stage import Role


def plan_digest(runs: str, story_id: str) -> str:
    """The digest of the story's plan as it stands — empty where it has none."""
    path = os.path.join(runs, story_id, "plan.md")
    if not os.path.isfile(path):
        return ""
    return hashlib.sha256(read_raw(path)).hexdigest()[:12]


def opens_plan_pass(event: typing.Mapping[str, typing.Any]) -> bool:
    """A passing gate before the plan stage — the start of a plan pass: `before=1`; a plan gate of an older gate that
    recorded no plan it read (no `read=`, its stamp or own hand-over none) was one too."""
    fields = event["fields"]
    if event["kind"] != "gate" or event["name"] != stage_of(Role.PLANS) or fields.get("exit") != "0":
        return False
    if fields.get("before") == "1":
        return True
    return "read" not in fields and recorded_reads(event).get(stage_files()[stage_of(Role.PLANS)], GONE) == GONE


def plan_origin(runs: str, story_id: str) -> PlanOrigin:
    """The plan as the journal's verdicts know it: in the current plan pass — since the newest gate before the plan
    stage —, the first passing gate that read a plan stamped it; the plan as it stands is that one (stamped, with the
    contract that gate held the story to) or another (changed after its gate). No gate of the pass read a plan yet: a
    new plan; plan gates passed, but none ever stamped a plan: a plan from before the stamps."""
    name = stage_files()[stage_of(Role.PLANS)]
    now = digest_of(os.path.join(runs, story_id, name))
    if now == GONE:
        return PlanOrigin(PlanStamp.NEW)
    events = journal_events(runs, story_id)
    passed = [e for e in events if e["kind"] == "gate" and e["fields"].get("exit") == "0"]
    plan_gates = [e for e in passed if e["name"] == stage_of(Role.PLANS)]
    if plan_gates and not any(recorded_reads(e).get(name, GONE) != GONE for e in passed):
        if not any("before" in e["fields"] or "read" in e["fields"] for e in plan_gates):
            return PlanOrigin(PlanStamp.BEFORE_STAMPS)
    opened = max((i for i, e in enumerate(passed) if opens_plan_pass(e)), default=-1)
    for event in passed[opened + 1:]:
        stamp = recorded_reads(event).get(name, GONE)
        if stamp == GONE:
            continue
        contract = event["fields"].get("contract", "")
        held = ContractNumber(int(contract)) if contract.isdigit() else None
        if same_digest(stamp, now):
            return PlanOrigin(PlanStamp.STAMPED, held)
        return PlanOrigin(PlanStamp.CHANGED, held)
    return PlanOrigin(PlanStamp.NEW)
