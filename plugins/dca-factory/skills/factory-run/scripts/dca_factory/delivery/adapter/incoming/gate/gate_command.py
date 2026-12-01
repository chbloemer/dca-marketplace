"""Story gate — the deterministic part of a factory run: what decides.

Reads the backlog (markdown with front matter) and the stack profile, then checks what a stage may
not decide for itself. Exit code 0 means the stage may proceed. What only *shows* the pipeline —
status, help, usage, session logs, the checkout claim, the schedule — is `factory-cli.py` beside this
file; a flag that moved there is handed over, so an older caller still gets its answer.

    story-gate.py --story <id> --stage <plan|test|build|tidy|document|adopt> [options]
    story-gate.py --change [--staged] [--checks <c>]   the profile's checks outside a story; --staged
                                                       checks what the commit contains (the hook, CI)
    story-gate.py --parity <config>                    every implementation's reports prove every
                                                       mandatory scenario of a scenario contract
    story-gate.py --check-backlog [--story <id>]       the plan gate's backlog checks over every story
                                                       that is not done; exit 1 when one is refused
    story-gate.py --project                            the project description (product and technical)
                                                       alone; exit 3 while a part is missing, 1 when
                                                       one is incomplete
    story-gate.py --check-contract                     the profile's contract and model keys alone
    story-gate.py --record-base | --record-changes <stage>   the tree a story's diff is taken against,
                                                       and what a stage changed (with --story)
    story-gate.py --reviews --story <id>               the review perspectives' reports: the findings that
                                                       cite an anchor the project holds on a line the story
                                                       wrote, kept in <runs>/<story>/reviews.md; exit 1 when a
                                                       report is not in the review skills' format

Options:
    --epics <dir>       where the epics and stories are (default: the profile's `epics:`, else product/epics)
    --runs <dir>        the run artefacts (default: the profile's `runs:`, else .dca-factory/runs)
    --root <dir>        the project's root (default: .)
    --profile <file>    stack profile (default: dca-factory.profile.yaml in the project root)
    --json              additionally print the result as one JSON object

Checks by stage:
    plan   epic completeness (intent, goal, metric, domain_contact), story well-formed and not
           left in draft, its bounded context present in the context map, the round limit not
           reached, and a note when the project instructions are too large for a tool to load
    test   epic + every acceptance criterion mapped to a test in <runs>/<story>/tests.md,
           the test exists in the sources, the test sources compile, every mapped test is red.
           Which selectors were red is recorded in <evidence>/<story>/.tests-red
    build  epic + mapping + every mapped test is green **and was recorded red by the test stage**,
           every test command the profile's `required:` names, run whole (the stories before this
           one still hold), plus every extra check the profile declares for this stage
           (architecture suite, formatter, …). Without the record the green run is skipped and named, never taken as
           evidence: a runner that matched no test at all exits 0 exactly like a passing one. Every file
           the plan's `## Files` says `new` is there, every one it says `removed` is gone (contract 22)
    tidy   the same as build: nothing the refactor touched may have changed what the code does
    document  every path, file and identifier the document stage claims actually exists, every
           row of its glossary table names where its definition came from, and every term the plan
           proposed has landed in a glossary
    change the profile's compile, test, architecture and format commands against the working tree
           (or, with --staged, the Git index — refused when the working tree differs from it). A test
           command passes only when its reports show executed cases. The profile's `required:` line
           makes checks mandatory: a required check that is not declared, not run or ran nothing fails
    test, build, tidy  a test file that existed before the story (recorded by the plan gate) still
           holds every line it had; a changed or removed one needs an answered decision of stage test
    every stage  the story's decision records in its folder (`<story>/decisions/`): a hand-over's
           `needs_human:` names one, an open one stops the story, an answered one is applied by the
           stage that asked and then stamped `## Applied` here

Where things are — one owner per place: `product/` is the people's (the description, the epics with
their stories, each story a folder with its decisions), `.agents/factory/` is the installed pipeline,
the profile at the root is the person's, and `.dca-factory/` is the run's protocol (hand-overs, marks,
the journal), disposable at any time: what is delivered stands in the story itself (`status:
delivered`, written by the gate alone), so deleting the run folder loses history, never state.

A command the profile does not declare is skipped and named, never failed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import typing

from .....contract import CONTRACT, VERSION
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from .....sharedkernel.adapter.outgoing.platform.processes import child_environment, inherited, run
from .....sharedkernel.adapter.outgoing.profile.profile_files import (
    location, place, PROFILE_FILE, read_profile, resolve_profile, set_places)
from ....application.delivery.check_stage import Verdict
from ....application.description.check_description import ADVICE
from ....application.delivery.pipeline_rules import decides
from ....domain.model.stage import Trait
from ....application.shared.pipeline_workflow import workflow

# What checks something is imported where it is used: the runner keeps its records through this command line many
# times per story (`--owned`, `--record-base`, `--record-changes`), and such a call loads none of the checks.
if typing.TYPE_CHECKING:
    from ....application.backlog.check_backlog import CheckBacklogInputPort
    from ....application.delivery.check_change import CheckChangeInputPort
    from ....application.delivery.check_parity import CheckParityInputPort
    from ....application.delivery.end_commit import EndCommitInputPort
    from ....application.description.check_description import CheckDescriptionInputPort
    from ....application.profile.check_profile import CheckProfileInputPort
    from ....application.delivery.sift_reviews import SiftReviewsInputPort

Profile = typing.Mapping[str, typing.Any]
Report = typing.Callable[[typing.Optional[str]], int]


class GateRoot(typing.Protocol):
    """What the gate's command line takes from the composition root: its use cases and the runs it records — given
    at start (`wire`), never imported."""

    def check_backlog(self, cwd: str, epics: str, profile: Profile) -> CheckBacklogInputPort: ...
    def check_change(self, cwd: str, profile: Profile) -> CheckChangeInputPort: ...
    def check_parity(self) -> CheckParityInputPort: ...
    def sift_reviews(self, cwd: str, runs: str, profile: Profile) -> SiftReviewsInputPort: ...
    def end_commit(self, cwd: str) -> EndCommitInputPort: ...
    def check_profile(self, profile: Profile) -> CheckProfileInputPort: ...
    def check_description(self, cwd: str, profile: typing.Mapping[str, str]) -> CheckDescriptionInputPort: ...
    def check_discovery(self, cwd: str, folder: str, topic: str) -> typing.Tuple[bool, str]: ...
    def gate_story(self, result: Verdict, args: typing.Any, cwd: str, profile: Profile, report: Report) -> int: ...
    def layout_note(self, cwd: str, profile: Profile) -> typing.Optional[str]: ...
    def missing_tools(self) -> typing.List[typing.Tuple[str, str]]: ...
    def stage_changes(self, cwd: str, runs: str, story_id: str, stage: str) -> None: ...
    def list_changed_files(self, cwd: str, runs: str, story_id: str, stage: str) -> None: ...
    def story_base(self, cwd: str, runs: str, story_id: str) -> None: ...
    def window_end(self, runs: str, story_id: str, window: str, ran: str) -> int: ...
    def window_start(self, runs: str, story_id: str) -> None: ...


#: the composition root, given by `wire` before `main` runs
wiring: GateRoot


def wire(root: GateRoot) -> None:
    """The composition root this command line builds its use cases from."""
    global wiring
    wiring = root


def check_contract(result: Verdict, profile: Profile) -> None:
    """The profile's contract and its unknown keys (`GateRelease.profile_findings`)."""
    from ....application.profile.check_profile import CheckProfileQuery
    result.take(wiring.check_profile(profile).execute(CheckProfileQuery()).contract)


def check_models(result: Verdict, profile: Profile) -> None:
    """The profile's model keys, each bound to a tool (`ProfileChecks.models`)."""
    from ....application.profile.check_profile import CheckProfileQuery
    result.take(wiring.check_profile(profile).execute(CheckProfileQuery()).models)


#: Where the method keeps the project's conventions; `verify_command:` there is the architecture command the
#: profile's `architecture:` was copied from at setup. Two files, two owners — the method's and the factory's —
#: and nothing merges them, so the pair is compared and a difference is named.
def check_project(result: Verdict, cwd: str, profile: Profile) -> bool:
    """The two mandatory parts of the project description (`description_check`)."""
    from . import description_check
    return description_check.check_project(result, wiring.check_description(cwd, profile))


def check_backlog(cwd: str, epics: str, profile: Profile, only: typing.Optional[str] = None) -> int:
    """The plan gate's backlog checks (`backlog_check`)."""
    from . import backlog_check
    return backlog_check.check_backlog(wiring.check_backlog(cwd, epics, profile), wiring.layout_note(cwd, profile),
                                       epics, only)


class ReportedVerdict(Verdict):
    """A gate run's verdict, as the gate reports it."""

    def report(self, story_id: typing.Optional[str], stage: str, as_json: bool, brief: bool = False) -> int:
        missing = wiring.missing_tools()
        if missing and not any(check == "environment" for _s, check, _m in self.entries):
            tools = sorted({tool for tool, _c in missing})
            self.fail("environment", f"the shell running the gate found no {', '.join(f'`{t}`' for t in tools)} "
                                     f"(`{missing[0][1]}`) — the process that runs the gate lacks a tool on "
                                     f"its PATH. No stage can fix that: put it on the PATH, then run the story again")
        if brief:
            # A stage that runs its own gate reads the report into its context: what passed is one line
            # there, what did not stays verbatim — the fail line is the stage's next instruction. The
            # runner's own runs keep the long form, in the report it files for the observer.
            passed = [check for state, check, _ in self.entries if state == "pass"]
            if passed:
                names = sorted(set(passed))
                print(f"gate:pass {len(passed)} check(s) — {', '.join(names)}")
            for state, check, message in self.entries:
                if state != "pass":
                    print(f"gate:{state} {check} — {message}")
        else:
            for state, check, message in self.entries:
                print(f"gate:{state} {check} — {message}")
        skipped = [check for state, check, _ in self.entries if state == "skip"]
        if skipped:
            print(
                f"gate:note stage {stage} ran without {', '.join(sorted(set(skipped)))} — "
                f"a green run here does not cover them"
            )
        verdict = "fail" if self.failed else "wait" if self.waiting else "pass"
        print(f"gate:{verdict} {stage}" if story_id == stage else f"gate:{verdict} story {story_id} stage {stage}")
        if as_json:
            print(
                json.dumps(
                    {
                        "story": story_id,
                        "stage": stage,
                        "verdict": verdict,
                        "checks": [
                            {"state": s, "check": c, "message": m}
                            for s, c, m in self.entries
                        ],
                    },
                    indent=2,
                )
            )
        return 1 if self.failed else 3 if self.waiting else 0


#: The flags that moved to the CLI beside this file. An older caller — a hook, an instruction file, a
#: skill of an earlier release — is handed over rather than refused; the gate itself does no showing.
MOVED_TO_CLI = frozenset((
    "--list-decisions", "--claim", "--release", "--listening", "--status", "--brief", "--part", "--live",
    "--session-start", "--help-view", "--usage", "--total", "--usage-from", "--usage-model",
    "--window-start", "--window-end", "--stage-start", "--stage-end", "--session-log", "--reopen",
    "--kind", "--resolve", "--start", "--schedule",
))


#: The folder of the entry scripts — `story-gate.py` and `factory-cli.py` beside the package.
SCRIPTS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))))


def hand_over_to_cli(argv: typing.Sequence[str]) -> int:
    """Run the CLI beside this file with the same arguments, where a moved flag is asked of the gate."""
    cli = os.path.join(SCRIPTS, "factory-cli.py")
    if not os.path.isfile(cli):
        print(f"gate:fail cli — {' '.join(a for a in argv if a in MOVED_TO_CLI)} moved to factory-cli.py, "
              f"which is not beside this gate; 'factory.sh update' puts it there", file=sys.stderr)
        return 2
    # the same call in another process: inside a commit hook it reads the commit's index as this one does
    return run([sys.executable, cli, *argv], env=child_environment(inherited("GIT_INDEX_FILE")), stdout="inherit",
               stderr="inherit").code


@decides(
    "GATE-LAYOUT",
    "GATE-ENVIRONMENT",
    "GATE-READABLE",
    "GATE-DISCOVERY",
)
def main(argv: typing.Sequence[str]) -> int:
    # `--brief` is the gate's own beside `--stage` (a stage's compact report); alone it is the status's, moved.
    moved = MOVED_TO_CLI - ({"--brief"} if "--stage" in argv else set())
    if any(token.split("=", 1)[0] in moved for token in argv):
        return hand_over_to_cli(argv)
    parser = argparse.ArgumentParser(add_help=True, description="story gate")
    parser.add_argument(
        "--version", action="version",
        version=f"story-gate {VERSION} (file contract {CONTRACT})",
    )
    parser.add_argument("--story")
    parser.add_argument(
        "--stage",
        choices=tuple(s.name.value for s in workflow().having(Trait.GATED)),
    )
    parser.add_argument("--before", action="store_true",
                        help="with --story --stage: the gate before the stage — over the stage's inputs alone, never "
                             "its own hand-over (the runner, before a stage gated before it)")
    parser.add_argument("--change", action="store_true",
                        help="run the profile's checks outside a story and exit")
    parser.add_argument("--staged", action="store_true",
                        help="with --change: check the Git index, refuse when the working tree differs")
    parser.add_argument("--commit-ended", action="store_true",
                        help="with --change: the commit's ref update ended (its reference-transaction hook) — the main "
                             "line's lock its pre-commit hook took is given back")
    parser.add_argument("--checks", help="with --change: only these checks (compile test architecture format)")
    parser.add_argument("--record-suites", action="store_true",
                        help="the runner's gates: record every passing suite run in the evidence folder's suites.tsv, signed "
                             "with FACTORY_SUITES_KEY, and reuse the runner's own record on an unchanged tree")
    parser.add_argument("--parity", metavar="CONFIG",
                        help="check every implementation's reports against a scenario contract and exit")
    parser.add_argument("--check-contract", action="store_true",
                        help="check the profile's contract and model keys alone (the runner, before its first stage)")
    parser.add_argument("--record-base", action="store_true",
                        help="with --story: record the tree the story's diff is taken against (the first stage)")
    parser.add_argument("--owned", nargs="+", metavar="start|end WINDOW [EXIT]",
                        help="with --story: a stage window's start and end — the person's parts recorded and compared, "
                             "the hand-overs it wrote journaled; EXIT is the window's tool exit (0 by default)")
    parser.add_argument("--record-changes", metavar="STAGE",
                        help="with --story: write changed-<stage>.txt, changed.txt and story.diff from the snapshots")
    parser.add_argument("--project", action="store_true",
                        help="check the project description — product and technical — alone, and exit")
    parser.add_argument("--check-discovery", metavar="TOPIC",
                        help="check the discovery report of one topic (product/discovery/<topic>/) and exit")
    parser.add_argument("--check-backlog", action="store_true",
                        help="the plan gate's backlog checks over every story that is not done (or --story), "
                             "writing nothing, and exit")
    parser.add_argument("--epics", help="where the epics and stories are (default: the profile's `epics:`, else product/epics)")
    parser.add_argument("--runs", help="the run artefacts (default: the profile's `runs:`, else .dca-factory/runs)")
    parser.add_argument("--profile", help=f"the stack profile (default: {PROFILE_FILE} at the project root)")
    parser.add_argument("--root", default=".", help="the project's root directory")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--reviews", action="store_true",
                        help="with --story: keep the review findings that hold in <runs>/<story>/reviews.md")
    parser.add_argument("--brief", action="store_true",
                        help="with --story --stage: the checks that passed as one line, the rest verbatim "
                             "(for a stage that runs its own gate and reads the report)")
    args = parser.parse_args(argv)

    cwd = os.path.abspath(args.root)
    os.chdir(cwd)
    # Every place once: the flag, else the profile's key, else the default. None reads an older layout —
    # the gate names the move instead.
    set_places(read_profile(resolve_profile(args.profile, cwd)), epics=args.epics, runs=args.runs)
    args.epics, args.runs = place("epics"), place("runs")
    if args.check_backlog:
        return check_backlog(cwd, args.epics, read_profile(resolve_profile(args.profile, cwd)), args.story)
    if args.check_contract:
        result = ReportedVerdict()
        profile = read_profile(resolve_profile(args.profile, cwd))
        check_contract(result, profile)
        check_models(result, profile)
        for state, check, message in result.entries:
            if state != "pass":
                print(f"gate:{state} {check} — {message}")
        return 1 if result.failed else 0
    if args.owned:
        if not args.story:
            parser.error("--owned needs --story")
        if args.owned[0] == "start":
            wiring.window_start(args.runs, args.story)
            return 0
        if len(args.owned) < 2:
            parser.error("--owned takes start|end and the window's name")
        return wiring.window_end(args.runs, args.story, args.owned[1], args.owned[2] if len(args.owned) > 2 else "0")
    if args.record_base or args.record_changes:
        if not args.story:
            parser.error("--record-base/--record-changes need --story")
        if args.record_base:
            wiring.story_base(cwd, args.runs, args.story)
        if args.record_changes:
            wiring.stage_changes(cwd, args.runs, args.story, args.record_changes)
        return 0
    if args.reviews:
        if not args.story:
            parser.error("--reviews needs --story")
        result = ReportedVerdict()
        try:
            from ....application.delivery.sift_reviews import SiftReviewsCommand
            sift = wiring.sift_reviews(cwd, args.runs, read_profile(resolve_profile(args.profile, cwd)))
            result.take(sift.execute(SiftReviewsCommand(args.story)))
        except GateError as error:
            result.fail("review-anchors", str(error))
        for state, check, message in result.entries:
            print(f"gate:{state} {check} — {message}")
        return 1 if result.failed else 0
    if args.check_discovery:
        result = ReportedVerdict()
        try:
            folder = location(read_profile(resolve_profile(args.profile, cwd)), "discovery")
            passed, said = wiring.check_discovery(cwd, folder, args.check_discovery)
            (result.ok if passed else result.fail)("discovery", said)
        except GateError as error:
            result.fail("discovery", str(error))
        for state, check, message in result.entries:
            print(f"gate:{state} {check} — {message}")
        return 1 if result.failed else 0
    if args.project:
        result = ReportedVerdict()
        try:
            profile = read_profile(resolve_profile(args.profile, cwd))
            check_project(result, cwd, profile)
            hint = wiring.layout_note(cwd, profile)
            if hint:
                result.note("layout", hint)
        except GateError as error:
            result.fail("project", str(error))
        for state, check, message in result.entries:
            print(f"gate:{state} {check} — {message}")
        return 1 if result.failed else (3 if any(e[0] == "note" and e[1] not in ADVICE for e in result.entries) else 0)
    if args.change and args.commit_ended:
        from ....application.delivery.end_commit import EndCommitCommand
        try:
            read_profile(resolve_profile(args.profile, cwd))
        except GateError:
            pass   # no profile: the places stand as their defaults
        wiring.end_commit(cwd).execute(EndCommitCommand())
        return 0
    if args.change or args.parity:
        result, label = ReportedVerdict(), "change" if args.change else "parity"
        try:
            if args.change:
                profile = read_profile(resolve_profile(args.profile, cwd))
                hint = wiring.layout_note(cwd, profile)
                if hint:
                    result.fail("layout", hint)
                check_contract(result, profile)
                from ....application.delivery.check_change import CheckChangeCommand
                changed = wiring.check_change(cwd, profile).execute(CheckChangeCommand(args.staged, args.checks))
                result.entries += changed.entries
                result.flaky += changed.flaky
            else:
                from ....application.delivery.check_parity import CheckParityCommand
                result.take(wiring.check_parity().execute(CheckParityCommand(args.parity)))
        except GateError as error:
            result.fail("gate", str(error))
        return result.report(label, label, args.json)
    if not args.story or not args.stage:
        parser.error("--story and --stage are required (or --change, --parity, --check-backlog, --project; "
                     "status, schedule, usage and the inbox are factory-cli.py's)")
    result = ReportedVerdict()
    profile = read_profile(resolve_profile(args.profile, cwd))
    hint = wiring.layout_note(cwd, profile)
    if hint:
        # Not a note: a profile or a story the gate does not read would leave every check skipped and named,
        # and a green run that covers nothing.
        result.fail("layout", hint)
    # what a listing stage changed is the factory's to know: every changed file its hand-over does not name is added
    # to the hand-over's list here, before `files-listed` reads it
    wiring.list_changed_files(cwd, args.runs, args.story, args.stage)
    return wiring.gate_story(result, args, cwd, profile,
                             lambda said: result.report(said, args.stage, args.json, args.brief))
