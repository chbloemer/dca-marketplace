"""`factory-cli.py --lessons [--format text|json] [--write] [--cleanup] [--effect] [--issue <lesson>] [--epics <folder>]`
— what repeats across the stories: the candidates with their evidence; `--write` asks each one nobody was asked yet as
a lesson record in decide and drafts a cleanup task for each class of open findings in a context at the bound;
`--cleanup` lists those cleanup candidates without writing; `--issue` writes the anonymised issue text of a lesson that
goes up — a person sends it."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import typing

from .....building_blocks import UseCaseException
from ....application.show_cleanup import ShowCleanupInputPort, ShowCleanupQuery
from ....application.show_effect import ShowEffectInputPort, ShowEffectQuery
from ....application.show_lessons import ShowLessonsInputPort, ShowLessonsQuery
from ....application.write_cleanup import WriteCleanupCommand, WriteCleanupInputPort
from ....application.write_issue import IssueWritten, WriteIssueCommand, WriteIssueInputPort
from ....application.write_lessons import WriteLessonsCommand, WriteLessonsInputPort
from ....domain.model.words import Moment, RecordId


class LessonsRoot(typing.Protocol):
    """What this command line takes from the composition root — given at start (`wire`), never imported."""

    def show_lessons(self, cwd: str, epics: typing.Optional[str]) -> ShowLessonsInputPort: ...

    def show_effect(self, cwd: str, epics: typing.Optional[str]) -> ShowEffectInputPort: ...

    def write_lessons(self, cwd: str) -> WriteLessonsInputPort: ...

    def show_cleanup(self, cwd: str, epics: typing.Optional[str]) -> ShowCleanupInputPort: ...

    def write_cleanup(self, cwd: str) -> WriteCleanupInputPort: ...

    def write_issue(self, cwd: str) -> WriteIssueInputPort: ...


#: the composition root, given by `wire` before the command line runs
wiring: LessonsRoot


def wire(root: LessonsRoot) -> None:
    """The composition root this command line builds its use cases from."""
    global wiring
    wiring = root


def render(model: typing.Dict[str, typing.Any], form: str) -> int:
    """The lesson candidates: one block per candidate — its kind, key and stories, the evidence, the places offered."""
    if form == "json":
        print(json.dumps(model, ensure_ascii=False, indent=2))
        return 0
    counted = ", ".join(f"{n} {kind}" for kind, n in model["signals"].items())
    limits = ", ".join(f"{kind} {n}" for kind, n in model["thresholds"].items())
    print(f"factory: signals counted — {counted}; a candidate from its kind's count of stories — {limits}")
    for c in model["candidates"]:
        print(f"\n{c['id']}\t{c['kind']}\t{c['key']}\t{c['stories']} stories")
        print("  evidence: " + ", ".join(e["source"] for e in c["evidence"]))
        if c.get("fixed_by_tidy"):
            fixed, findings = c["fixed_by_tidy"]["fixed"], c["fixed_by_tidy"]["findings"]
            print(f"  tidy fixed: {fixed} of {findings} finding(s) ({round(100 * fixed / findings)} %) in its own change")
        print("  places: " + ", ".join(p["place"] + (" (recommended)" if p["place"] == c["recommended"] else "")
                                       for p in c["places"]))
    print(f"\nfactory: {len(model['candidates'])} lesson candidate(s) not yet asked")
    return 0


def shown_rate(r: typing.Mapping[str, typing.Any]) -> str:
    per = r["per_thousand"]
    return f"{r['stories']:>3} stories {r['findings']:>4} findings {r['lines']:>7} lines " + \
        (f"{per:>6.2f}/1000" if per is not None else "     —/1000")


def render_effect(model: typing.Dict[str, typing.Any], form: str) -> int:
    """What each answer changed: its key's findings per thousand changed lines before and after, then the run of all
    findings over the stories."""
    if form == "json":
        print(json.dumps(model, ensure_ascii=False, indent=2))
        return 0
    print("Lessons — findings of their key per 1000 changed lines of code, before the answer and in the stories begun "
          "after it")
    for e in model["lessons"]:
        print(f"\n{e['record']}  ({e['place']}, {e['answered'][:16]})")
        print(f"  before  {shown_rate(e['before'])}")
        print(f"  after   {shown_rate(e['after'])}")
    print("\nAll findings with a class per 1000 changed lines, five stories at a time, in the order they began")
    for w in model["trend"]:
        print(f"  {w['ids'][0]:>8} … {w['ids'][-1]:<8} {shown_rate(w)}")
    return 0


def render_cleanup(model: typing.Dict[str, typing.Any], form: str) -> int:
    """The cleanup candidates: one block per class and context — its open findings, what the code follows, its rows —
    and whether a write drafts it now or it waits for room under `cleanup.open`."""
    if form == "json":
        print(json.dumps(model, ensure_ascii=False, indent=2))
        return 0
    print(f"factory: a cleanup task from {model['after']} open findings of one class in one context, at most "
          f"{model['open_at_once']} drafts at a time")
    for c in model["candidates"]:
        print(f"\n{c['key']}\t{c['context']}\t{c['findings']} open findings in {c['stories']} stories"
              + ("" if c["writes"] else "\t(waits for room)"))
        if c["lesson"]:
            print(f"  follows: the lesson {c['lesson']['record']} ({c['lesson']['place']})")
        for line in c["lines"]:
            print(f"  follows: {line}")
        for r in c["rows"]:
            print(f"  {r['row']}\t{r['where']}\t{r['words']}")
    print(f"\nfactory: {len(model['candidates'])} cleanup candidate(s), {model['wait']} waiting for room — "
          "`factory.sh lessons --write` drafts the others")
    return 0


def write_both(cwd: str) -> int:
    """The lesson records and the cleanup drafts written and committed; what each wrote, a line per record."""
    written = wiring.write_lessons(cwd).execute(
        WriteLessonsCommand(Moment(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))))["written"]
    for one in written:
        print(f"{one['id']}\t{one['kind']}\t{one['path']}")
    print(f"factory: {len(written)} lesson record(s) written — they wait in decide beside the stories; none holds "
          "a story back")
    drafted = wiring.write_cleanup(cwd).execute(
        WriteCleanupCommand(Moment(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))))["written"]
    for one in drafted:
        print(f"{one['id']}\tcleanup\t{one['key']}\t{one['context']}\t{len(one['closes'])} rows\t{one['path']}"
              + "".join(f"\tafter {d}" for d in one["depends_on"]))
    print(f"factory: {len(drafted)} cleanup task(s) drafted — a person releases each like any task")
    return 0


def main(argv: typing.Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="factory-cli.py --lessons", description="what repeats across the stories")
    parser.add_argument("--lessons", action="store_true", required=True)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--issue", metavar="LESSON",
                        help="the anonymised issue text of a lesson answered factory, rule-library or "
                             "knowledge-catalog, under the factory's folder — a person sends it, nothing leaves by itself")
    parser.add_argument("--write", action="store_true",
                        help="write each candidate nobody was asked yet as an open lesson record, and a draft cleanup "
                             "task for each class of open findings in a context at `cleanup.after`")
    parser.add_argument("--cleanup", action="store_true",
                        help="the classes of open findings per context at `cleanup.after` — what --write drafts")
    parser.add_argument("--effect", action="store_true",
                        help="what each answered lesson did: its findings per 1000 changed lines before and after")
    parser.add_argument("--epics", help="where the epics and stories are (default: the profile's `epics:`)")
    args, _rest = parser.parse_known_args(list(argv))
    cwd = os.getcwd()
    if args.issue:
        issued = wiring.write_issue(cwd).execute(WriteIssueCommand(RecordId(args.issue)))
        if not isinstance(issued, IssueWritten):
            print(f"factory: {issued.why}", file=sys.stderr)
            return 1
        print(issued.text)
        print(f"factory: the issue text is {issued.path} — it names no project, no story and no file; send it to the "
              "maintainers yourself, the factory sends nothing")
        return 0
    if args.write:
        try:
            return write_both(cwd)
        except UseCaseException as refused:
            print(f"factory: {refused}", file=sys.stderr)
            return 1
    if args.cleanup:
        return render_cleanup(wiring.show_cleanup(cwd, args.epics).execute(ShowCleanupQuery()), args.format)
    if args.effect:
        return render_effect(wiring.show_effect(cwd, args.epics).execute(ShowEffectQuery()), args.format)
    return render(wiring.show_lessons(cwd, args.epics).execute(ShowLessonsQuery()), args.format)
