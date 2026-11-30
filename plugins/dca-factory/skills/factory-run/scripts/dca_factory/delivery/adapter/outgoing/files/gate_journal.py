"""A gate run in the story's journal: its event (`gate` with exit, failed checks, who ran it), a delivery's last events
journaled before its commit, and the backlog's digest on a refused plan gate."""

from __future__ import annotations

from ....domain.model.stage import Role
from ..pipeline.stage_rows import stage_of

import contextlib
import os
import re
import typing

from ....application.delivery.check_stage import Verdict
from .journal_files import journal_append
from .run_marks import backlog_digest, checkout_digest, step_open
from .....sharedkernel.adapter.outgoing.profile.profile_files import factory_home
from .verdicts import verdict_fields


#: How many failing tests a refused gate's journal line names at most.
FAILING_TESTS_KEPT = 20
#: A rule id as a refused check's report names it in brackets — `[DCA-USE-021]`, `[GATE-RED-PROOF]`, a project's own.
RULE_ID = re.compile(r"\[([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)\]")


def close_record(run: typing.Any) -> None:
    """A delivery's last events, journaled before its commit: the gate's passing verdict and the end of the runner's
    integrate step it runs in, where that step is open. The commit then holds the story's record whole — a delivered
    story leaves no journal line behind in the checkout. A commit that fails after it is journaled as the refusal."""
    journal_append(run.runs, run.story_id, "gate", run.args.stage, *gate_fields(run.result, run.args, 0),
                   f"contract={run.contract.value}", *verdict_fields(run.cwd, run.runs, run.story_id, run.args.stage, run.story_path,
                                   before=bool(getattr(run.args, "before", False))))
    run.result.closed = True
    if step_open(run.runs, run.story_id, "integrate"):
        journal_append(run.runs, run.story_id, "step-end", "integrate", "exit=0")


def gate_fields(result: Verdict, args: typing.Any, code: int) -> typing.List[str]:
    """A gate run's event fields: `exit=<code> fail=<checks> by=<who>`, a refusal's kind (`stop=question|refusal`,
    and `asked=` the checks that only wait for a person's answer), a refusal's failing tests (`tests=`, at most
    twenty) — the runner's (`by=runner`, the one that
    signs suites), a stage's own under a runner (`by=<stage>`), a session's (`by=session`)."""
    failed = sorted({check for state, check, _ in result.entries if state == "fail"})
    by = "runner" if args.record_suites else (os.environ.get("FACTORY_STAGE") or "stage") \
        if os.environ.get("FACTORY_WORKER") else "session"
    fields = [f"exit={code}"] + ([f"fail={','.join(failed)}"] if failed else []) + [f"by={by}"]
    stop = result.stop
    if code != 0 and stop is not None:
        # the stop's kind where it is known: a person's question is no refusal of the work, and a reader counts
        # refusals by this kind, never by a check's name
        fields.append(f"stop={stop.value}")
        asked = sorted(set(failed) - set(result.refused_checks()))
        if asked:
            fields.append(f"asked={','.join(asked)}")
    if result.formatted:
        # what the profile's formatter changed before the checks: the factory's change, not the stage's
        fields.append(f"formatted={','.join(result.formatted[:FAILING_TESTS_KEPT])}")
    if result.flaky:
        fields.append(f"flaky={','.join(dict.fromkeys(result.flaky))}")
    refused_rules = list(dict.fromkeys(f"{check}/{rule}" for state, check, said in result.entries if state == "fail"
                                       for rule in RULE_ID.findall(str(said))))
    if refused_rules:
        # a refusal lesson counts by the rule that refused, not by the check that ran it: two rules are two places
        fields.append(f"rules={','.join(refused_rules[:FAILING_TESTS_KEPT])}")
    if failed and result.failing_tests:
        fields.append(f"tests={','.join(list(dict.fromkeys(result.failing_tests))[:FAILING_TESTS_KEPT])}")
    return fields


def fields_failed(fields: typing.Sequence[str]) -> typing.List[str]:
    """The checks a gate event's `fail=` field names."""
    return next((f[len("fail="):].split(",") for f in fields if f.startswith("fail=")), [])


def journal_gate(result: Verdict, args: typing.Any, story_id: typing.Optional[str],
                 story_path: typing.Optional[str], code: int, contract: typing.Optional[int] = None,
                 cwd: typing.Optional[str] = None) -> int:
    """Every gate run over a story is an event (`gate_fields`) with what it judged (`verdict_fields`: the inputs'
    digest and each hand-over it read) and the contract it held the story to; a delivery journaled its passing verdict
    before its commit (`close_record`). The plan gate's refusal carries the backlog's digest, so a repair is seen
    without a clock. The first passing gate of a plan pass that read the plan is the plan's stamp (`plan_stamp`)."""
    if not story_id or code == 0 and result.closed:
        return code
    fields = gate_fields(result, args, code)
    if args.stage == stage_of(Role.PLANS) and code == 1 and story_path:
        fields.append(f"backlog={backlog_digest(story_path)}")
    if code != 0 and "checkout" in fields_failed(fields):
        # what the main checkout refused is a verdict on it and the story as they stood: a change of either asks again
        fields.append(f"checkout={checkout_digest(story_path, factory_home() or os.getcwd())}")
    if contract is not None:
        fields.append(f"contract={contract}")
    fields.extend(verdict_fields(cwd or os.getcwd(), args.runs, story_id, args.stage, story_path,
                                 before=bool(getattr(args, "before", False))))
    with contextlib.suppress(OSError):
        journal_append(args.runs, story_id, "gate", args.stage, *fields)
    return code
