"""What a build left to read — the test reports and the tests they name, a command's outcome.

JUnit and TRX reports, taken from this run alone — the reports there before it are set aside while it runs, so what is
there afterwards is what it wrote, never a guess by time or content —; a mapped test identified in them by its
identity (`TestIdentity`) and nothing else; the scenarios a report names. Each reader says "unknown" where the format
says nothing, never a guess.
"""

from __future__ import annotations

import contextlib
import glob
import os
import re
import shutil
import tempfile
import typing
from xml.etree import ElementTree

from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_text
from .....sharedkernel.adapter.outgoing.platform.paths import posix
from ....domain.model.story_state import Detail
from ....domain.model.test_identity import Match, ReportedCase, TestIdentity


#: Where test runners leave a report of what they actually executed. These are file-format
#: conventions rather than knowledge about any one tool: JUnit XML (Gradle, Maven, most JVM
#: runners), the JUnit Platform's Open Test Reporting events where a build writes them below its test results, and TRX (the .NET test platform). A project whose reports live elsewhere says so with
#: `testReport: <glob>`.
REPORT_GLOBS = (
    "**/build/test-results/**/*.xml",
    "**/target/surefire-reports/*.xml",
    "**/target/failsafe-reports/*.xml",
    "**/test-results/**/*.xml",
    "**/TestResults/**/*.trx",
    "**/*.trx",
)


def fill(fmt: str, cls: str, method: str, test_path: typing.Optional[str] = None) -> str:
    """The runner's filter argument for one selector.

    `{class}` and `{method}` are the selector's two halves. `{file}` is the source file the selector
    was located in, relative to the project root and with forward slashes — the handle runners
    that select by path want (`pytest tests/test_x.py::test_y`), which no dotted name gives them.
    """
    text = fmt.replace("{class}", cls).replace("{method}", method)
    if test_path is not None:
        text = text.replace("{file}", posix(test_path))
    return text


def candidate_reports(cwd: str, profile: typing.Mapping[str, typing.Any]) -> typing.List[str]:
    """Every file where the profile (`testReport:`) or the formats' conventions say a runner leaves its report."""
    patterns = [profile["testReport"]] if profile.get("testReport") else list(REPORT_GLOBS)
    return sorted({path for pattern in patterns for path in glob.glob(os.path.join(cwd, pattern), recursive=True)
                   if os.path.isfile(path)})


@contextlib.contextmanager
def this_runs_reports(cwd: str, profile: typing.Mapping[str, typing.Any]
                      ) -> typing.Iterator[typing.Callable[[], typing.List[str]]]:
    """The reports one invocation writes, by construction: every report there before it is set aside for the run and
    put back afterwards where the run wrote none in its place — so what the yielded call finds was written by this run.
    No time, no digest decides it."""
    stash = tempfile.mkdtemp(prefix="dca-reports-")
    aside: typing.Dict[str, str] = {}
    try:
        for number, path in enumerate(candidate_reports(cwd, profile)):
            target = os.path.join(stash, str(number))
            shutil.move(path, target)
            aside[path] = target
        yield lambda: candidate_reports(cwd, profile)
    finally:
        for path, target in aside.items():
            if not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                shutil.move(target, path)
        shutil.rmtree(stash, ignore_errors=True)


OUTCOME_RANK = {"failed": 2, "passed": 1, "skipped": 0}


def case_outcome(case: ElementTree.Element) -> str:
    """A JUnit case's outcome: failed where it holds a failure or an error, skipped where it was skipped."""
    tags = {child.tag.rsplit("}", 1)[-1] for child in case}
    return "failed" if tags & {"failure", "error"} else "skipped" if "skipped" in tags else "passed"


def trx_outcome(raw: str) -> str:
    raw = raw.strip().lower()
    return "passed" if raw == "passed" else "skipped" if raw in ("notexecuted", "skipped") else "failed"


#: An Open Test Reporting result's status as a case's outcome.
OTR_OUTCOME = {"SUCCESSFUL": "passed", "SKIPPED": "skipped", "ABORTED": "skipped", "FAILED": "failed",
               "ERRORED": "failed"}


def local(element: ElementTree.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def open_test_cases(root: ElementTree.Element) -> typing.List[typing.Tuple[str, str, str, str]]:
    """The tests of an Open Test Reporting event file (the JUnit Platform's `open-test-report.xml`) — each under both
    identities it carries: its method (`java:methodSource`'s class and method) and its display name (`name`)."""
    started: typing.Dict[str, typing.Tuple[str, str, str]] = {}
    found: typing.List[typing.Tuple[str, str, str, str]] = []
    for event in root:
        kind = local(event)
        if kind == "started":
            test = any(local(e) == "type" and (e.text or "").strip() == "TEST" for e in event.iter())
            source = next((e for e in event.iter() if local(e) == "methodSource"), None)
            if test and source is not None:
                started[event.get("id") or ""] = ((source.get("className") or "").strip(),
                                                  (source.get("methodName") or "").strip(),
                                                  (event.get("name") or "").strip())
        elif kind == "finished" and (event.get("id") or "") in started:
            container, method, shown = started[event.get("id") or ""]
            result = next((e for e in event.iter() if local(e) == "result"), None)
            outcome = OTR_OUTCOME.get((result.get("status") or "") if result is not None else "", "failed")
            failure = " ".join(e.text or "" for e in event.iter() if local(e) == "throwable")
            found.append((container, method, outcome, failure))
            if shown and shown != method:
                found.append((container, shown, outcome, failure))
    return found


def report_cases(paths: typing.Iterable[str]) -> typing.List[typing.Tuple[str, str, str, str]]:
    """(container, name, outcome, failure text) of every case the reports hold, as the format names it: a JUnit case's
    `classname` and `name`; an Open Test Reporting test under its method and its display name; a TRX result's test method — its class and name from the run's test definitions, the
    result's `testName` as a dotted path where a run carries none."""
    found: typing.List[typing.Tuple[str, str, str, str]] = []
    for path in paths:
        try:
            root = ElementTree.parse(path).getroot()
        except (ElementTree.ParseError, OSError):
            continue
        if local(root) == "events":
            found.extend(open_test_cases(root))
            continue
        methods: typing.Dict[str, typing.Tuple[str, str]] = {}
        for element in root.iter():
            if element.tag.rsplit("}", 1)[-1] == "UnitTest":
                method = next((c for c in element if c.tag.rsplit("}", 1)[-1] == "TestMethod"), None)
                if method is not None and element.get("id"):
                    methods[element.get("id") or ""] = ((method.get("className") or "").strip(),
                                                        (method.get("name") or "").strip())
        for case in root.iter():
            tag = case.tag.rsplit("}", 1)[-1]
            if tag == "testcase":
                failure = " ".join(f"{c.get('type') or ''} {c.get('message') or ''} {c.text or ''}" for c in case
                                   if c.tag.rsplit("}", 1)[-1] in ("failure", "error"))
                found.append(((case.get("classname") or "").strip(), (case.get("name") or "").strip(),
                              case_outcome(case), failure))
            elif tag == "UnitTestResult":
                defined = methods.get(case.get("testId") or "")
                container, name = defined if defined and defined[1] else \
                    tuple((case.get("testName") or "").strip().rpartition(".")[::2])
                message = " ".join(e.text or "" for e in case.iter() if e.tag.rsplit("}", 1)[-1] in ("Message",
                                                                                                    "StackTrace"))
                found.append((container, name, trx_outcome(case.get("outcome") or ""), message))
    return [case for case in found if case[1]]


#: A method's reported name with what a runner appends to it: its parameter types (`counts(int)`) or an invocation's
#: index (`counts[1]`) — an identifier directly followed by `(` or `[`. A name with anything else before them (a
#: display name, a scenario's title with a space) is the test's whole name.
INVOCATION = re.compile(r"^([A-Za-z_$][\w$]*)[(\[]")


def test_name(reported: str) -> str:
    """The test a reported case belongs to: a method's invocation folded into the method, every other name as it is."""
    method = INVOCATION.match(reported)
    return method.group(1) if method else reported


def executed_tests(paths: typing.Iterable[str]) -> typing.Dict[typing.Tuple[str, str], str]:
    """{(container, name): outcome} for every case a report says ran — the report's own names, a parametrised case
    folded into its test (`counts[1]`, `counts(int)`), failed winning. A report is the only artefact that states what
    was *executed*: an exit code says how a process ended, and a message says what a process printed."""
    ran: typing.Dict[typing.Tuple[str, str], str] = {}
    for container, name, outcome, _failure in report_cases(paths):
        key = (container, test_name(name))
        if OUTCOME_RANK[outcome] >= OUTCOME_RANK.get(ran.get(key, ""), -1):
            ran[key] = outcome
    return ran


#: What a failure's own report text says where an action, not an expectation, ran out of time.
TIMEOUT_RED = re.compile(r"TimeoutError|Timeout \d+ms exceeded|TimeoutException")
ASSERTION_RED = re.compile(r"expect\(|AssertionError|AssertionFailedError|Expected\b|assert", re.IGNORECASE)


def timed_out_cases(paths: typing.Iterable[str]) -> typing.FrozenSet[typing.Tuple[str, str]]:
    """The failed cases whose own failure in the report is a timeout with no expectation in sight — read from that
    case's failure, never from a run's output that holds every test's."""
    return frozenset((container, test_name(name))
                     for container, name, outcome, failure in report_cases(paths)
                     if outcome == "failed" and TIMEOUT_RED.search(failure) and not ASSERTION_RED.search(failure))


def failing_cases(paths: typing.Iterable[str]) -> typing.List[str]:
    """The whole reported name of every case the reports say failed — a JUnit case's class and name, a TRX
    `testName` with its arguments (`DcaRule(qualifiedRuleId: "advanced / DCA-ADV-001")`), which `executed_tests`
    folds into the method."""
    failed: typing.List[str] = []
    for path in paths:
        try:
            root = ElementTree.parse(path).getroot()
        except (ElementTree.ParseError, OSError):
            continue
        for case in root.iter():
            tag = case.tag.rsplit("}", 1)[-1]
            if tag == "testcase" and any(child.tag.rsplit("}", 1)[-1] in ("failure", "error") for child in case):
                failed.append(f"{(case.get('classname') or '').strip()} {(case.get('name') or '').strip()}".strip())
            elif tag == "UnitTestResult" and (case.get("outcome") or "").strip().lower() in ("failed", "error",
                                                                                              "timeout", "aborted"):
                failed.append((case.get("testName") or "").strip())
    return [name for name in failed if name]


def outcome_for(ran: typing.Mapping[typing.Tuple[str, str], str], identity: TestIdentity
                ) -> typing.Tuple[typing.Optional[str], str, typing.Optional[Match]]:
    """What a report says about this test: (outcome, how it was identified, the match) or (None, why not, None). A case
    is the test only where its identity says so (`TestIdentity.reported_as`); a case of the same class under another
    name is a sibling, and the answer names the ones it saw rather than letting one stand in — and what finds the test
    where its runner reports a display name."""
    for (container, name), outcome in ran.items():
        match = identity.reported_as(ReportedCase(Detail(container), Detail(name)))
        if match is not None:
            return outcome, identity.said(match).value, match
    in_class = sorted(name for (container, name) in ran
                      if identity.owns(ReportedCase(Detail(container), Detail(name))))
    if not in_class:
        return None, "", None
    title = identity.title.value if identity.title else None
    return None, (f"the report holds {len(in_class)} case(s) for that class ({', '.join(in_class[:4])}) and none is "
                  f"named {identity.method().value!r}" + (f" or by its scenario's title {title!r}" if title else "")
                  + " — where the runner reports a test by a display name, the report alone names it: "
                  + ("write the scenario's title as its display name, or " if title else "")
                  + "give the test no display name, or let the runner write a report that carries the test's own "
                    "name beside it (JUnit's Open Test Reporting, a TRX that names the method)"), None


# Several implementations of one behaviour, each proving the same scenarios. The scenario contract is
# markdown: `## <id>`, then `Title:` and `Runs:` lines. A report names a scenario by carrying its
# title as the test's name. Each implementation is checked against the contract — never against the
# other one, because two implementations agreeing on a wrong result is not parity.
SCENARIO_HEADING = re.compile(r"^##\s+(\S+)\s*$")


def read_scenarios(path: str) -> typing.List[typing.Dict[str, str]]:
    scenarios: typing.List[typing.Dict[str, str]] = []
    current: typing.Optional[typing.Dict[str, str]] = None
    for line in read_text(path).splitlines():
        match = SCENARIO_HEADING.match(line)
        if match:
            current = {"id": match.group(1), "title": "", "runs": "always"}
            scenarios.append(current)
        elif current is not None and ":" in line and line.split(":", 1)[0].strip().lower() in ("title", "runs"):
            key, value = line.split(":", 1)
            current[key.strip().lower()] = value.strip()
    return scenarios


def reported_names(paths: typing.Iterable[str]) -> typing.Dict[str, str]:
    """{test name: outcome} as the report states the name — whole, because a title may hold dots."""
    names: typing.Dict[str, str] = {}
    for path in paths:
        try:
            root = ElementTree.parse(path).getroot()
        except (ElementTree.ParseError, OSError):
            continue
        for case in root.iter():
            tag = case.tag.rsplit("}", 1)[-1]
            if tag == "testcase":
                name, outcome = (case.get("name") or "").strip(), "passed"
                for child in case:
                    child_tag = child.tag.rsplit("}", 1)[-1]
                    if child_tag in ("failure", "error"):
                        outcome = "failed"
                    elif child_tag == "skipped" and outcome != "failed":
                        outcome = "skipped"
            elif tag == "UnitTestResult":
                name = (case.get("testName") or "").strip()
                raw = (case.get("outcome") or "").strip().lower()
                outcome = "passed" if raw == "passed" else \
                    "skipped" if raw in ("notexecuted", "skipped", "inconclusive") else "failed"
            else:
                continue
            if name and OUTCOME_RANK[outcome] >= OUTCOME_RANK.get(names.get(name, ""), -1):
                names[name] = outcome
    return names
