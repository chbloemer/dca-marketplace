#!/usr/bin/env python3
"""Verify the factory itself — the gate's checks and the runner's shape.

The gate is the correctness argument for every stage, so it needs an argument of its own that is
not "an agent said it worked". This builds a throwaway project per case, calls the real
`story-gate.py` command line, and asserts on the check names it reports.

    verify.py [--gate <path>] [--runner <path>] [-v]

Exit code 0 means every case behaved as specified. Dependency-free: standard library only, and the
fixture's "test runner" is a marker file, so red and green cost milliseconds instead of a build.
"""

import argparse
import ast
import base64
import contextlib
import glob
import hashlib
import importlib.util
import json
import os
import re
import shlex
import signal
import socket
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

import architecture

# The reports use `—` and `→`. A Windows console decodes stdout as cp1252 and a Python that
# inherits that raises on the first arrow; the files this writes are UTF-8 in every other respect,
# so the streams are too.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))



def live_journal(path):
    """A story's journal as the factory reads it: the running one beside it while the story is not delivered."""
    running = os.path.join(os.path.dirname(path), "journal.running.tsv")
    return running if os.path.basename(path) == "journal.tsv" and os.path.isfile(running) else path

def can_symlink():
    """Whether a link made here is a link — asked the way the installer asks it, through `os.symlink`
    in Python, not through `ln -s`: on Windows an administrator's Python can link while MSYS's `ln -s`
    still copies, and the two answers would send the install and these cases different ways.
    Where Python cannot link, `setup` copies, and the link cases here have no subject."""
    with tempfile.TemporaryDirectory() as probe:
        with open(os.path.join(probe, "a"), "w", encoding="utf-8") as handle:
            handle.write("")
        try:
            os.symlink(os.path.join(probe, "a"), os.path.join(probe, "b"))
        except OSError:
            return False
        return os.path.islink(os.path.join(probe, "b"))


def real_path(path):
    """Where a link leads, joined with `/` on every platform, so a case can look for a folder in it — Windows's
    `realpath` answers with `\\`."""
    return os.path.realpath(path).replace(os.sep, "/")


def tmpdir():
    """A throwaway project directory. `ignore_cleanup_errors`: a fixture that ran `git init` leaves
    read-only objects behind, and on Windows removing those raises — which is nothing about the
    case that ran in it."""
    return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


#: This process's shard of the fixtures: index and count (`--shard i/n`). `--jobs n` runs n shards per group
#: side by side, each a process of its own; the fixture blocks are independent, so block k goes to shard k mod n.
SHARD = [0, 1]
FIXTURES_SEEN = [0]


def drain(rows):
    """The rows noted since the last look, and the list empty again — so a section shows its own rows only,
    whichever blocks before it this shard ran."""
    taken = list(rows)
    rows.clear()
    return taken


def one_shard():
    """One unit of fixtures without a directory of its own — a helper that makes one per call, and the calls
    with their checks: `for _ in one_shard():` runs them in one shard."""
    yield from throwaway(0)


def throwaway(count=1):
    """One fixture block: `for root in throwaway():` runs its body in a throwaway directory — and skips it when
    the block falls to another shard. `throwaway(2)` yields two directories. A block the body never enters
    leaves nothing behind; the directories go when the body is done."""
    index = FIXTURES_SEEN[0]
    FIXTURES_SEEN[0] += 1
    if index % SHARD[1] != SHARD[0]:
        return
    import contextlib
    with contextlib.ExitStack() as stack:
        dirs = [stack.enter_context(tmpdir()) for _ in range(count)]
        yield dirs[0] if count == 1 else tuple(dirs) if count else None


def shell_path(path):
    """A path as bash reads it on every platform — forward slashes, `C:/…` on Windows."""
    return path.replace("\\", "/")


def posix_shell():
    """On Windows, the bash that runs profile commands; None elsewhere (the system shell does).

    Not `shutil.which("bash")`: on a stock Windows that is `System32\\bash.exe`, the WSL launcher,
    which starts a Linux distribution or fails without one — either way not a shell over this
    tree. Order: `FACTORY_BASH`; the bash of the Git installation that `git` on PATH belongs to
    (Git Bash, the supported route); any other `bash.exe` on PATH outside System32.
    """
    if os.name != "nt":
        return None
    named = os.environ.get("FACTORY_BASH", "").strip()
    if named:
        return named
    git = shutil.which("git")
    if git:
        install = os.path.dirname(os.path.dirname(os.path.realpath(git)))     # <Git>/cmd/git.exe
        for relative in ("bin/bash.exe", "usr/bin/bash.exe", "../bin/bash.exe"):
            candidate = os.path.normpath(os.path.join(install, relative))
            if os.path.isfile(candidate):
                return candidate
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(entry, "bash.exe")
        if os.path.isfile(candidate) and "system32" not in candidate.lower():
            return candidate
    return None


#: The bash the runner cases call. The same resolution the gate uses, because the same wrong
#: answer — the WSL launcher — would make every runner case fail with an empty transcript.
BASH = posix_shell() or "bash"
DEFAULT_JOBS = max(1, min(6, os.cpu_count() or 1))
SYMLINKS = can_symlink()
if os.name == "nt":
    print(f"verify: bash → {BASH}; symlinks {'available' if SYMLINKS else 'unavailable, install copies'}")
DEFAULT_GATE = os.path.normpath(os.path.join(HERE, "..", "..", "factory-run", "scripts", "story-gate.py"))
DEFAULT_CLI = os.path.normpath(os.path.join(HERE, "..", "..", "factory-run", "scripts", "factory-cli.py"))

# Every case's verdict, in the order it ran, for the JUnit report `--junit` writes: (group, name, ok, detail).
RESULTS = []
CURRENT_GROUP = ["checks"]
#: How long each case took, in seconds, by (group, name): the time since the result before it in this process — the
#: work a case does lies before its verdict. Written into the JUnit report, so a slow platform shows where it spends it.
TIMES = {}
LAST_RESULT = [time.monotonic()]


def note_result(name, ok, detail=""):
    now = time.monotonic()
    TIMES.setdefault((CURRENT_GROUP[0], name), now - LAST_RESULT[0])
    LAST_RESULT[0] = now
    RESULTS.append((CURRENT_GROUP[0], name, ok, detail))


def cli_of(gate):
    """The CLI beside a gate — the file that shows and coordinates; the gate only decides."""
    return os.path.join(os.path.dirname(gate), "factory-cli.py")


def cli_in(root):
    return os.path.join(root, ".agents", "factory", "factory-cli.py")


PACKAGE = "dca_factory"
WORKFLOW = "workflow"
MODULES = ("contract",)
#: The gate's command line, an incoming adapter: what decides, with the version stamp; the runner and the cli show and
#: start.
GATE_MODULE = "delivery/adapter/incoming/gate/gate_command"
GATE_SIDE = ("contract", GATE_MODULE)
#: The cli's command line, an incoming adapter: what shows and coordinates.
CLI_MODULE = "delivery/adapter/incoming/cli/cli_command"
#: `factory.sh`'s command line, an incoming adapter: the script finds a Python and hands over to it.
SHELL_MODULE = "delivery/adapter/incoming/shell/shell_command"
#: The cli's commands of one feature each, beside the command line that dispatches to them.
CLI_FEATURES = tuple(f"delivery/adapter/incoming/cli/{name}_commands" for name in (
    "backlog", "checkout", "delivery", "lifecycle", "requests", "session", "upkeep"))
#: The runner's process and the ports of a run's use cases on it, outgoing adapters: what starts the stages.
RUNNER_MODULES = ("delivery/adapter/outgoing/process/runner_process", "delivery/adapter/outgoing/process/runner_ports")
#: What is built in layers (WP-152): the building blocks, the shared kernel, the contexts, the root.
LAYERED = ("building_blocks", "sharedkernel", "discovery", "delivery", "spec", "rulebook", "infrastructure")


def package_modules(folder):
    """Every module under a package folder, its subpackages' too, by its path below it with `/`, sorted."""
    found = []
    for top, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        below = os.path.relpath(top, folder).replace(os.sep, "/")
        found += [name if below == "." else f"{below}/{name}" for name in files if name.endswith((".py", ".md"))]
    return sorted(found)


def package_dir(beside):
    """The pipeline's package beside a gate, a cli or a runner."""
    return os.path.join(os.path.dirname(beside), PACKAGE)


def package_text(beside, modules=MODULES):
    return {m: open(os.path.join(package_dir(beside), m + ".py"), encoding="utf-8").read() for m in modules}


def dotted_modules(package):
    """Every module of the package as its import name, the modules at the package's top last — in their
    order, so a name they import from a context is theirs in a namespace that merges them."""
    names = [m[:-3].replace("/", ".") for m in package_modules(package) if m.endswith(".py")]
    names = [n[: -len(".__init__")] for n in names if n.endswith(".__init__")] + \
        [n for n in names if not n.endswith("__init__") and n not in MODULES and n != "fonts"]
    return [f"{PACKAGE}.{n}" for n in names] + [f"{PACKAGE}.{n}" for n in MODULES]


# A probe run in a fresh interpreter: every module of the package beside argv[1], its names in one namespace `pkg`.
PACKAGE_PROBE = ("import importlib, os, sys, types\n"
                 "sys.dont_write_bytecode = True\n"
                 "sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[1])))\n"
                 "pkg = types.SimpleNamespace()\n"
                 f"MODULES = {MODULES!r}\n"
                 "found = []\n"
                 "for top, dirs, files in os.walk(os.path.join(sys.path[0], 'dca_factory')):\n"
                 "    dirs[:] = [d for d in dirs if d != '__pycache__']\n"
                 "    below = os.path.relpath(top, sys.path[0]).replace(os.sep, '/').replace('/', '.')\n"
                 "    found += [below + ('' if f == '__init__.py' else '.' + f[:-3]) for f in files if f.endswith('.py')]\n"
                 "found = sorted(m for m in found if m not in ['dca_factory.' + n for n in MODULES + ('fonts',)]) \\\n"
                 "    + ['dca_factory.' + m for m in MODULES]\n"
                 "for m in found:\n"
                 "    pkg.__dict__.update({k: v for k, v in vars(importlib.import_module(m)).items()"
                 " if not k.startswith('__')})\n")


def pipeline_sha(root):
    """The hash `gate.installed` records: one SHA-256 over the installed files' digests, as the runner takes it."""
    folder = os.path.join(root, ".agents", "factory")
    listing = ""
    for name in ("story-gate.py", "factory-cli.py", "observe.py", "factory.sh"):
        path = os.path.join(folder, name)
        listing += (f"{hashlib.sha256(open(path, 'rb').read()).hexdigest()}  {name}\n" if os.path.isfile(path)
                    else f"missing  {name}\n")
    for below in (PACKAGE, WORKFLOW):
        package = os.path.join(folder, below)
        if os.path.isdir(package):
            for name in package_modules(package):
                listing += f"{hashlib.sha256(open(os.path.join(package, name), 'rb').read()).hexdigest()}  {below}/{name}\n"
        else:
            listing += f"missing  {below}/\n"
    return hashlib.sha256(listing.encode("utf-8")).hexdigest()


def copy_scripts(beside, root):
    """The gate and the CLI, into a fixture's .agents/factory — as the install puts them there."""
    folder = os.path.dirname(beside)
    os.makedirs(os.path.join(root, ".agents", "factory"), exist_ok=True)
    for name in ("story-gate.py", "factory-cli.py"):
        shutil.copy(os.path.join(folder, name), os.path.join(root, ".agents", "factory", name))
    copy_package(folder, os.path.join(root, ".agents", "factory"))


def copy_package(folder, into):
    """The package beside a gate, into another folder — its modules, no __pycache__ — and the workflow's files
    beside it, which the package loads at start."""
    for name in (PACKAGE, WORKFLOW):
        target = os.path.join(into, name)
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(os.path.join(folder, name), target, ignore=shutil.ignore_patterns("__pycache__"))
DEFAULT_RUNNER = os.path.normpath(os.path.join(HERE, "..", "..", "factory-run", "scripts", "factory.sh"))

EPIC = """---
id: sample
title: A sample epic
intent: Someone cannot see something they need
goal: They can see it
metric: SomethingHappened
domain_contact: the-expert
---

# A sample epic
"""

STORY = """---
id: STORY-1
epic: sample
status: approved
context: Widgets
title: A sample story
depends_on: []
---

# A sample story

## Acceptance criteria

- shows-the-thing: The reader sees the thing.
- shows-nothing-when-empty (happy path): With nothing recorded, the reader sees an empty list, not an error.

## Assumptions

- open: Does an archived thing count?
"""

#: A task (WP-106): no criterion, a finding row of a delivered story it closes.
TASK = """---
id: STORY-1
epic: sample
kind: task
status: approved
context: Widgets
title: Drop the helper nothing calls
closes: [STORY-0#1]
depends_on: []
---

# Drop the helper nothing calls

The judge found a helper in the widget page that nothing calls; it goes, and nothing a reader sees changes.
"""

#: The delivered story whose finding the task closes, and that finding.
TASK_SOURCES = (
    ("product/epics/sample/STORY-0/story.md", "---\nid: STORY-0\nepic: sample\nstatus: delivered\ncontext: Widgets\n"
     "title: The first one\ndelivered: 2026-10-01T10:00:00Z\ndelivered_by: gate\n---\n\n# The first one\n"),
    ("product/epics/sample/STORY-0/findings.md",
     "| # | Perspective | File:line | Severity | Defect | Fix | Status |\n|---|---|---|---|---|---|---|\n"
     "| 1 | clean-code | src/main/Page.java:12 | minor | a helper nothing calls | remove it | open |\n"
     "| 2 | ddd | src/main/Page.java:30 | minor | already handled | — | done |\n"),
)

#: A task's context spec: two criteria in the context's own file, and the glossary naming the feature one moves to.
TASK_MOVED_CRITERION = ("### Rule: A widget is shown\n\n- shows-the-name: The reader sees the widget's name.\n"
                        "Test: com.example.WidgetPageTest#showsTheThing\n")
TASK_REGROUP = (
    ("product/spec/widgets/scenarios.md", "# Widgets\n\n" + TASK_MOVED_CRITERION
     + "\n- lists-in-order: The widgets are listed by name.\n"),
    ("product/spec/widgets/glossary.md", "# Glossary — Widgets\n\n### Detail (detail)\n**Type:** Feature\n"
     "What a reader sees of one widget.\n"),
)
#: A task's plan that moves one criterion into a feature it brings in.
TASK_MOVE_PLAN = (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds feature detail\n"
                  "- moves shows-the-name: context → detail\n\n## Glossary proposals\n"
                  "- Detail (detail): what a reader sees of one widget — Type: Feature\n")

#: A project finding (WP-146): a flaky test's row in product/findings/flaky.md, which a task closes as `flaky#1`.
FLAKY_FINDING = ("product/findings/flaky.md",
                 "---\nfindings: flaky\n---\n\n# Findings — flaky\n\n"
                 "| # | Perspective | File:line | Severity | In plain words | Defect | Fix | Status |\n|---|---|---|---|---|---|---|---|\n"
                 "| 1 | flaky | com.example.OtherTest#holds | minor |  | flaky | fix it | open |\n")

#: Every test command run whole, as a build tool runs an unfiltered suite: each test the set has, by its marker.
WHOLE_RUNNER = ("whole-runner.sh",
                '#!/bin/sh\n# unfiltered, it runs every test it finds in the set, as a build tool does\n'
                'set=$1; shift\n'
                'if [ $# -eq 0 ]; then\n'
                '  for f in $(find "$set" -name "*.java" | sort); do\n'
                '    rel=${f#$set/}; cls=$(echo "${rel%.java}" | tr / .)\n'
                '    for m in $(grep -o "void [A-Za-z0-9_]*(" "$f" | sed "s/void //; s/(//"); do set -- "$@" --select "$cls#$m"; done\n'
                '  done\n'
                'fi\n'
                'exec sh runner.sh "$set" "$@"\n')

#: The same two criteria in the scenario form: keyed Given/When/Then scenarios under Gherkin rules.
STORY_SCENARIOS = STORY.replace("""- shows-the-thing: The reader sees the thing.
- shows-nothing-when-empty (happy path): With nothing recorded, the reader sees an empty list, not an error.
""", """### Rule: What is recorded is shown

#### shows-the-thing
- Given one thing is recorded
- When the reader opens the list
- Then the list shows the thing

### Rule: An empty record is not an error

#### shows-nothing-when-empty (happy path)
- Given nothing is recorded
- When the reader opens the list
- Then the list is empty
- And no error is shown

## Out of scope

- Sharing things with others.
""")

#: A plan whose adapter shape names no test — the form before contract 34.
PLAN_UNNAMED = ("# Plan\n\n## Acceptance criteria\n- shows-the-thing  →  level: integration (adapter: WidgetPage)\n"
                "- shows-nothing-when-empty  →  level: e2e\n")


def plan_digest_of(text):
    """The digest a passing plan gate stamps a plan with (`plan_stamp`)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def plan_stamped(root):
    """The problems with the plan gate's stamp: its passing line carries the plan's digest and the contract."""
    path = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
    plan = os.path.join(root, ".dca-factory", "runs", "STORY-1", "plan.md")
    lines = open(path, encoding="utf-8").read().splitlines() if os.path.isfile(path) else []
    passed = [l for l in lines if "\tgate\tplan\texit=0" in l]
    want = "plan=" + plan_digest_of(open(plan, encoding="utf-8").read())
    if not any(want in l and "\tcontract=" in l for l in passed):
        return [f"no passing plan gate line with {want} and contract= — {passed}"]
    return []


#: The scenarios with quoted texts: one the `Then` says is shown, one a step points at as a form's name, one pressed.
QUOTED_SCENARIOS = STORY_SCENARIOS.replace(
    "- When the reader opens the list\n- Then the list shows the thing",
    "- When the reader presses „Done“ at the thing\n- Then „2 things, 1 open“ is shown"
).replace("- And no error is shown", "- And the list stands near the form „Add“")

#: A story describing behaviour the project already has: adopted, never built.
ADOPTED = STORY.replace("status: approved", "status: adopted").replace(" (happy path):", ":")
#: The tests the adoption wrote itself, each shown to work by a break.
CHARACTERIZED = "\n## Characterization\n- com.example.WidgetPageTest#showsTheThing\n"
#: A break the fixture's runner notices: the test's green marker is gone, so the test is red.
BREAK_THE_THING = """diff --git a/green/comexampleWidgetPageTestshowsTheThing b/green/comexampleWidgetPageTestshowsTheThing
deleted file mode 100644
index e69de29..0000000
"""
def invariant_break(selector):
    """A break that turns exactly this fixture test red: it removes the test's green marker."""
    marker = "green/" + re.sub(r"[^A-Za-z0-9]", "", selector)
    return f"diff --git a/{marker} b/{marker}\ndeleted file mode 100644\nindex e69de29..0000000\n"


#: A break that changes something no test reads.
BREAK_NOTHING = """diff --git a/unrelated.txt b/unrelated.txt
--- a/unrelated.txt
+++ b/unrelated.txt
@@ -1 +1 @@
-a
+b
"""

# A test runner whose verdict hangs on production code in a package named like a build output (`tasks`).
PACKAGED_RUN = """#!/bin/sh
set=$1; shift; [ "$1" = "--select" ] && shift; sel=$1
cls=${sel%%#*}; m=${sel##*#}; simple=${cls##*.}
mkdir -p build/test-results/run
if grep -q shown src/main/java/com/example/tasks/Widget.java 2>/dev/null; then
  printf '<testsuite><testcase classname="%s" name="%s"/></testsuite>' "$cls" "$m" > build/test-results/run/TEST-$simple.xml; exit 0
fi
printf '<testsuite><testcase classname="%s" name="%s"><failure>x</failure></testcase></testsuite>' "$cls" "$m" > build/test-results/run/TEST-$simple.xml; exit 1
"""
PACKAGED_PROFILE = ("compile: true\ntest: sh my.sh src/test/java\ntest.pages: sh my.sh src/test-pages/java\n"
                    "filterFlag: --select\nfilterFormat: \"{class}#{method}\"\n")
PACKAGED_SOURCES = (("my.sh", PACKAGED_RUN), ("unrelated.txt", "a\n"), (".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"),
                    ("src/main/java/com/example/tasks/Widget.java", "class Widget { String s = \"shown\"; }\n"),
                    (".dca-factory/runs/STORY-1/breaks/com.example.WidgetPageTest--showsTheThing.patch", BREAK_NOTHING))


TESTS = """# Tests — STORY-1

<!-- gate:tests -->
| criterion | test |
| --- | --- |
| shows-the-thing | com.example.WidgetPageTest#showsTheThing |
| shows-nothing-when-empty | com.example.WidgetUnitTest#showsNothingWhenEmpty |

## Files
- src/test-pages/java/com/example/WidgetPageTest.java
- src/test/java/com/example/WidgetUnitTest.java
"""

#: WP-82: a plan that changes one value object — its cell describes it too — with three rules, one of them holding a
#: parenthesis and a `;` inside backticks; the unit test file; the filled `gate:invariants` table.
INVARIANT_LINE = "- Widget: name required (null refused); name trimmed (`a; b` stays one rule); 1 to 40 characters"
INVARIANT_PLAN = """# Plan — STORY-1

## Changes
| Element | Kind | Location | New or changed | Evidence |
| --- | --- | --- | --- | --- |
| `Widget` — the thing the page shows (`name`) | Value object | domain/model | new | the story |

## Acceptance criteria
- shows-the-thing  →  level: e2e
- shows-nothing-when-empty  →  level: integration (port)

## Invariants
""" + INVARIANT_LINE + "\n"

INVARIANT_TEST_FILE = ("src/test/java/com/example/WidgetNameTest.java",
                       "package com.example;\nclass WidgetNameTest { void refusesMissing() {} void refusesUntrimmed() {} "
                       "void refusesLong() {} }\n")
PLAN_AND_TEST = ((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN), INVARIANT_TEST_FILE)

INVARIANT_TABLE = """
## Invariants
<!-- gate:invariants -->
| element | rule | invariant | test |
| --- | --- | --- | --- |
| Widget | 1 | name required (null refused) | com.example.WidgetNameTest#refusesMissing |
| Widget | 2 | name trimmed | com.example.WidgetNameTest#refusesUntrimmed |
| Widget | 3 | 1 to 40 characters | com.example.WidgetNameTest#refusesLong |
"""

#: An adoption's plan (#134): its scenarios restated, where each lives, and `## Invariants` for the domain types they
#: exercise — the line follows; the unit tests of the invariant fixture.
ADOPT_PLAN = """# Plan — STORY-1

## Acceptance criteria
- shows-the-thing — src/main/java/com/example/Widget.java:1, com.example.WidgetPageTest#showsTheThing
- shows-nothing-when-empty — src/main/java/com/example/Widget.java:1, com.example.WidgetUnitTest#showsNothingWhenEmpty

## Invariants
"""
INVARIANT_TESTS = ["com.example.WidgetNameTest#refusesMissing", "com.example.WidgetNameTest#refusesUntrimmed",
                   "com.example.WidgetNameTest#refusesLong"]

# The fixture's runner: exit 1 while the marker for that test is absent, 0 once it is there. It
# also refuses a selector it cannot see, so "a run that matched nothing" is reproducible too.
#: A runner invoked the way a build tool is — `gradlew <task>`, no path anywhere in the command.
#: The task names the source set: `test` runs src/test, `test-integration` runs src/test-integration.
TASK_RUNNER_STUB = """#!/bin/sh
task=$1; shift
[ "$1" = "--select" ] && shift
selector=$1
simple=$(echo "$selector" | sed 's/.*\\.//; s/#.*//')
case "$task" in
  test) set=src/test ;;
  *)    set="src/$task" ;;
esac
if [ -z "$(find "$set" -name "$simple.java" 2>/dev/null | head -1)" ]; then
  echo "no tests found for given includes: $selector"
  exit 1
fi
cls=$(echo "$selector" | sed 's/#.*//')
method=$(echo "$selector" | sed 's/.*#//')
mkdir -p "build/test-results/$task"
report="build/test-results/$task/TEST-$simple.xml"
if [ -f "green/$(echo "$selector" | tr -d './#')" ]; then
  printf '<testsuite name="%s"><testcase classname="%s" name="%s"/></testsuite>\\n' \\
    "$cls" "$cls" "$method" > "$report"
  echo "BUILD SUCCESSFUL: $selector"
  exit 0
fi
printf '<testsuite name="%s"><testcase classname="%s" name="%s"><failure>no</failure></testcase></testsuite>\\n' \\
  "$cls" "$cls" "$method" > "$report"
echo "FAILED: $selector"
exit 1
"""

RUNNER_STUB = """#!/bin/sh
# The fixture's test runner: it stands in for a build tool, and it behaves like one in the three
# ways that matter here — it only knows the tests in the source set it was pointed at, a test is
# red until its marker file says otherwise, and it takes several `--select` filters in one run,
# as a build tool does. Every invocation is one line in runner-calls.log.
#   usage: runner.sh <source-set path> [--select <Class>#<method>]...
set=$1; shift
mkdir -p build; echo "runner.sh $set $*" >> build/runner-calls.log
code=0
while [ $# -gt 0 ]; do
  [ "$1" = "--select" ] && { shift; continue; }
  selector=$1; shift
  simple=$(echo "$selector" | sed 's/.*\\.//; s/#.*//')
  simple_method=$(echo "$selector" | sed 's/.*#//')
  if [ -z "$(find "$set" -name "$simple.java" 2>/dev/null | head -1)" ]; then
    echo "no test matched $selector under $set"
    [ "${NO_MATCH_EXIT:-0}" = 0 ] || code=$NO_MATCH_EXIT   # a runner that matched nothing: 0 here, non-zero elsewhere
    continue
  fi
  cls=$(echo "$selector" | sed 's/#.*//')
  mkdir -p build/test-results/run
  report="build/test-results/run/TEST-$simple.$simple_method.xml"
  # a test whose file says ASSERTS_NOTHING passes whatever the code does — an assertion that went
  if [ -f "green/$(echo "$selector" | tr -d './#')" ] \\
      || grep -q ASSERTS_NOTHING "$(find "$set" -name "$simple.java" | head -1)"; then
    printf '<testsuite name="%s"><testcase classname="%s" name="%s"/></testsuite>\\n' \\
      "$cls" "$cls" "$simple_method" > "$report"
    echo "1 test ran, 0 failed: $selector"
    continue
  fi
  printf '<testsuite name="%s"><testcase classname="%s" name="%s"><failure>no</failure></testcase></testsuite>\\n' \\
    "$cls" "$cls" "$simple_method" > "$report"
  if [ -f "timeout/$(echo "$selector" | tr -d './#')" ]; then
    echo "TimeoutError: locator.click: Timeout 30000ms exceeded."
    echo "Call log: waiting for getByRole('button', { name: 'Add' })"
  fi
  echo "1 test ran, 1 failed: $selector"
  code=1
done
exit $code
"""

#: The file contract this checkout's gate implements — a profile written for it declares the same number.
GATE_CONTRACT = int(re.search(r"^CONTRACT = (\d+)", open(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "factory-run", "scripts", "dca_factory", "contract.py"),
    encoding="utf-8").read(), re.M).group(1))

PROFILE = """compile: true
test: sh runner.sh src/test/java
test.pages: sh runner.sh src/test-pages/java
filterFlag: --select
filterFormat: "{class}#{method}"
architecture: true
"""

#: A rule suite's report as the tests of a DCA rule suite write it: a Rust case named after its rule, a .NET case
#: carrying the rule in its argument — both failing — and a passing one.
ARCH_REPORT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="architecture" tests="3" failures="2">
  <testcase classname="shop-architecture::architecture" name="dca_tac_025"><failure message="a bare str"/></testcase>
  <testcase classname="DcaShop.ArchitectureRulesTest" name='DcaRule(qualifiedRuleId: "advanced / DCA-ADV-001")'><failure/></testcase>
  <testcase classname="shop-architecture::architecture" name="dca_cyc_001"/>
</testsuite>
"""

WHOLE_PROFILE = (PROFILE.replace("test: sh runner.sh src/test/java", "test: sh whole-runner.sh src/test/java")
                 .replace("test.pages: sh runner.sh src/test-pages/java", "test.pages: sh whole-runner.sh src/test-pages/java"))

#: The second shape the selector resolves through, with a real runner rather than a stub: tests
#: are functions in a module, the module is named by its path, and pytest writes the JUnit XML the
#: gate reads. The markers under green/ are the same convention the stub runners use.
PYTEST_MODULE = """import os

import pytest


def test_shows_the_thing():
    assert os.path.exists("green/teststest_widgetstest_shows_the_thing")


class TestWidgets:
    def test_shows_nothing_when_empty(self):
        assert os.path.exists("green/teststest_widgetsTestWidgetstest_shows_nothing_when_empty")


@pytest.mark.parametrize("case", ["a", "b"])
def test_in_every_case(case):
    assert os.path.exists(f"green/teststest_widgetstest_in_every_case-{case}")
"""

PYTEST_PROFILE = """test: {python} -m pytest -q --junitxml=test-results/pytest.xml
covers.test: **
filterFormat: "{{file}}::{{method}}"
architecture: true
"""


def pytest_available():
    probe = subprocess.run([sys.executable, "-m", "pytest", "--version"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    return probe.returncode == 0


def pytest_project(criterion, selector, **more):
    """A fixture whose runner is pytest itself, mapping one criterion to one selector."""
    fixture = dict(
        story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", "")
                   .replace("shows-nothing-when-empty", criterion),
        tests=f"# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
              f"| {criterion} | {selector} |\n",
        profile=PYTEST_PROFILE.format(python=sys.executable.replace("\\", "/")),
        extra_sources=(("tests/test_widgets.py", PYTEST_MODULE),
                       ("pytest.ini", "[pytest]\ntestpaths = tests\n")),
    )
    fixture.update(more)
    return fixture


#: A decision record — the question a stage may not answer, kept where an answer can land.
DECISION = """---
id: STORY-1-01
story: STORY-1
stage: plan
asked: 2026-09-22T20:40:00Z
tag: scope
---

# Does an archived thing count?

## Question
The criteria say "the thing"; the glossary knows archived things. Which the reader sees decides
the read model.

## Options
- a: archived things are shown, marked
- b: archived things are hidden

## Recommendation
b — the story's intent is what the reader needs now.
"""

ANSWER = """
## Answer
answer: b
by: the-expert
at: 2026-09-22T21:00:00Z
rationale: archived is history, not inventory.
"""

PLAN_ASKING = """# Plan — STORY-1

## Context
## Changes
## Acceptance criteria

## needs-human
decision: STORY-1-01
Does an archived thing count? See the record.
"""

PLAN_APPLIED = """# Plan — STORY-1

## Context
Decision STORY-1-01 answered b: archived things are hidden — the read model filters them.
## Changes
## Acceptance criteria
"""


#: A judge's story conflict whose answer lands in the test stage.
CONFLICT = DECISION.replace("stage: plan", "stage: test").replace(
    "# Does an archived thing count?", "# May the agreed test of shows-the-thing change?")
JUDGE_CONFLICT = """# Judge — STORY-1

## Verdict
verdict: story-conflict

## needs-human
decision: STORY-1-01
The judge asks whether an agreed expectation may change; the test stage applies the answer.
"""
TECH = """# Widgets — technical decisions

## Stack

A JVM service built with the project's wrapper.

## Frontend approach

Server-rendered pages, no client framework.

## Persistence

One relational database.

## Runtime

A container.

## Integrations

None.

## Version policy

The generator's versions, kept current.
"""
PRODUCT = """# Widgets

## What and for whom

A page that shows the things a person has recorded.

## Surfaces

One web page, desktop and phone.

## How it works

The server keeps the things; the page reads them.

## Look and feel

Plain, readable, the project's own stylesheet.

## Qualities

No accounts; one person per installation.

## Not part of the product

Sharing things with others.
"""
TESTS_ON_DECISION = TESTS + "\nDecision STORY-1-01 answered b: the expectation of shows-the-thing changed.\n"


def record_file(name):
    """Where a record with this id lives in the fixture: `<story>/decisions/<nn>.md` in the story's folder."""
    match = re.match(r"^(.*?)-(accept-\d+|\d+)$", name)
    story, nn = (match.group(1), match.group(2)) if match else (name, name)
    return f"product/epics/sample/{story}/decisions/{nn}.md"


def delivered_story(text, stamp="2026-09-26T07:40:00Z", by="gate"):
    """The story as the gate leaves it once delivered: `status: delivered`, `delivered:` and `delivered_by:` —
    built or adopted, one end state."""
    for status in ("status: adopted", "status: approved"):
        if status in text:
            return text.replace(status, f"status: delivered\ndelivered: {stamp}\ndelivered_by: {by}")
    return text


def story_delivered(root, story_id="STORY-1", epic="sample"):
    """Whether the story says it is delivered — the gate's mark, read off the file."""
    path = os.path.join(root, "product", "epics", epic, story_id, "story.md")
    if not os.path.isfile(path):
        return False
    front = open(path, encoding="utf-8").read().split("\n---", 1)[0]
    return bool(re.search(r"^status:\s*delivered\s*$", front, re.M))


def mark_delivered(root, story_id="STORY-1", stamp="2026-09-26T07:40:00Z", epic="sample"):
    """Write the gate's delivered mark into the fixture's story."""
    path = os.path.join(root, "product", "epics", epic, story_id, "story.md")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(delivered_story(text, stamp))


def undeliver(root, story_id="STORY-1", epic="sample"):
    """Take the delivered mark out of the fixture's story again — what a reopen does to the front matter."""
    path = os.path.join(root, "product", "epics", epic, story_id, "story.md")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    text = re.sub(r"^status: delivered$", "status: approved", text, flags=re.M)
    text = re.sub(r"^delivered(_by)?:.*\n", "", text, flags=re.M)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def with_decisions(*records, plan=None, **more):
    """A fixture with decision records beside the story and, optionally, a plan."""
    sources = [(record_file(name), text) for name, text in records]
    if plan is not None:
        sources.append((".dca-factory/runs/STORY-1/plan.md", plan))
    fixture = dict(extra_sources=tuple(sources) + tuple(more.pop("extra_sources", ())))
    fixture.update(more)
    return fixture


#: A whole suite, as `./gradlew test` or `dotnet test` runs one: it writes a JUnit report of what it
#: executed. It fails while `src/state` says `broken`, and writes no report at all — a runner that
#: matched nothing — while `src/state` says `empty`.
SUITE_STUB = """#!/bin/sh
state=$(cat src/state 2>/dev/null)
[ "$state" = empty ] && { echo "no tests matched"; exit 0; }
mkdir -p build/test-results/suite
if [ "$state" = broken ]; then
  printf '<testsuite name="Suite"><testcase classname="Suite" name="holds"><failure>no</failure></testcase></testsuite>\\n' > build/test-results/suite/TEST-Suite.xml
  echo "1 test, 1 failed"; exit 1
fi
printf '<testsuite name="Suite"><testcase classname="Suite" name="holds"/></testsuite>\\n' > build/test-results/suite/TEST-Suite.xml
echo "1 test, 0 failed"
"""


def change_project(root, profile, state="fixed", repository=False):
    """A project for the change check: the suite stub, its state file, optionally committed."""
    build_project(root, tests=None, profile=profile,
                  extra_sources=(("suite.sh", SUITE_STUB), ("src/state", state + "\n"),
                                 (".gitignore", "build/\n")))
    if repository:
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
    return root


def run_change(gate, root, *args):
    completed = subprocess.run([sys.executable, gate, "--change", *args], cwd=root, capture_output=True,
                               text=True, encoding="utf-8", errors="replace")
    return completed.returncode, completed.stdout + completed.stderr


def write_file(root, path, content):
    os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
    # newline="\n": the bytes as given on every platform — a digest a case computes from the text must match the file
    with open(os.path.join(root, path), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


#: A scenario contract: two mandatory scenarios, one bound to a configuration. A title may hold a dot.
SCENARIOS = """# Scenarios

## scenario.thing.shown
Title: The reader sees the thing
Runs: always

## scenario.thing.empty
Title: An empty list shows v1.0 of nothing
Runs: always

## scenario.thing.embedded
Title: The thing shows inside a frame
Runs: embedded
"""


def junit(*cases):
    """A JUnit report with `(name, outcome)` cases."""
    body = "".join(
        f'<testcase classname="X" name="{name}"/>' if outcome == "passed" else
        f'<testcase classname="X" name="{name}"><{"skipped" if outcome == "skipped" else "failure"}/></testcase>'
        for name, outcome in cases)
    return f'<testsuite name="X">{body}</testsuite>\n'


def trx(*cases):
    body = "".join(f'<UnitTestResult testName="{name}" outcome="{outcome}"/>' for name, outcome in cases)
    return ('<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>'
            f'{body}</Results></TestRun>\n')


def story(story_id, depends_on=(), status="approved"):
    """Another story like STORY-1, with its own id, dependencies and status."""
    return (STORY.replace("STORY-1", story_id)
            .replace("depends_on: []", f"depends_on: [{', '.join(depends_on)}]")
            .replace("status: approved", f"status: {status}"))


def backlog_project(root, *stories, **more):
    """A fixture backlog: STORY-1 plus `(id, depends_on)` stories, no stage file, a profile whose
    only command is `compile: true` — the gates then check files and records, not test runs, so a
    stand-in tool can take several stories through every stage."""
    sources = [(f"product/epics/sample/{sid}/story.md", story(sid, deps)) for sid, deps in stories]
    build_project(root, tests=None, profile="compile: true\n",
                  extra_sources=tuple(sources) + tuple(more.pop("extra_sources", ())), **more)
    return root


def usage_json(gate, root, story, env=None):
    """{stage: figures} of one story's journal, as the status computes them."""
    done = subprocess.run([sys.executable, cli_of(gate), "--usage", "--story", story, "--format", "json"], cwd=root,
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(done.stdout or "{}")
    except ValueError:
        return {}


def schedule_of(gate, root):
    """{story: (state, from)} and the `next:` / `wait:` lines of `story-gate.py --schedule`."""
    listing = subprocess.run([sys.executable, cli_of(gate), "--schedule"], cwd=root, capture_output=True,
                             text=True, encoding="utf-8", errors="replace")
    rows, nxt, wait = {}, "", ""
    for line in listing.stdout.splitlines():
        if line.startswith("next: "):
            nxt = line[6:]
        elif line.startswith("wait: "):
            wait = line[6:]
        elif line and not line.startswith("schedule:"):
            parts = line.split()
            rows[parts[0]] = (parts[1], parts[3] if len(parts) > 3 and parts[2] == "from" else None)
    return rows, nxt, wait, listing.stdout + listing.stderr


DOCUMENT = """# Document — STORY-1

## Glossary

| Term | Context | Added or changed | Definition source |
|---|---|---|---|
| Thing | Widgets | added | `docs/context-map.md:3` — the context's own description |

## Documents updated

| File | What changed | Verified by |
|---|---|---|
| `README.md` | one sentence about the thing | read `README.md:1` |
"""


#: WP-113: a test outside the story that the whole suite runs red (a flake under load) and a run of its own green — or,
#: with `always-red` in the project, red alone too. `required: test` runs the set whole at the build gate.
FLAKY_RUNNER = ("flaky.sh",
                '#!/bin/sh\n# whole, OtherTest is red; alone it is green, unless always-red says otherwise\n'
                'set=$1; shift\nmkdir -p green\n'
                'if [ $# -eq 0 ]; then rm -f green/comexampleOtherTestholds; exec sh whole-runner.sh "$set"; fi\n'
                '[ -f always-red ] || touch green/comexampleOtherTestholds\n'
                'exec sh runner.sh "$set" "$@"\n')
FLAKY_PROFILE = PROFILE.replace("test: sh runner.sh src/test/java", "test: sh flaky.sh src/test/java") + "required: test\n"
OTHER_TEST = ("src/test/java/com/example/OtherTest.java", "class OtherTest { void holds() {} }\n")


def git_blob_of(text):
    """The blob id `git hash-object` gives a file of this text."""
    data = text.encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def flaky_sources(own=False):
    """The flaky runner, the whole runner, OtherTest and the plan gate's baseline of the tests before the story:
    OtherTest is in it — not the story's — unless `own` (then the story wrote it)."""
    before = [("src/test/java/com/example/WidgetUnitTest.java", "class WidgetUnitTest { void showsNothingWhenEmpty() {} }\n"),
              ("src/test-pages/java/com/example/WidgetPageTest.java",
               "class WidgetPageTest { @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n")]
    if not own:
        before.append(OTHER_TEST)
    baseline = "".join(f"{git_blob_of(text)}  {path}\n" for path, text in before)
    return (FLAKY_RUNNER, WHOLE_RUNNER, OTHER_TEST, (".dca-factory/evidence/STORY-1/.tests-baseline", baseline))


def flaky_journal(story):
    """A story's journal with one build gate that noted com.example.OtherTest#holds flaky."""
    return (f".dca-factory/evidence/{story}/journal.tsv",
            "2026-10-17T10:00:00Z\tgate\tbuild\texit=0\tby=runner\tflaky=com.example.OtherTest#holds\tseq=1\n")


def delivered_journal(story, suite=None, executed=1):
    """A delivered story's journal; with `suite`, its gate ran that test command and it executed `executed` case(s)."""
    lines = "2026-10-17T10:00:00Z\tgate\tbuild\texit=0\tby=runner\tseq=1\n"
    if suite:
        lines += f"2026-10-17T10:00:01Z\tsuite\t{suite}\texecuted={executed}\tseq=2\n"
    lines += "2026-10-17T10:00:02Z\tevent\tStoryDeliveredByGate\tseq=3\n"
    return (f".dca-factory/evidence/{story}/journal.tsv", lines)


def read_or_empty(path):
    return open(path, encoding="utf-8").read() if os.path.isfile(path) else ""


def flaky_status(args, root):
    """The status shows a story's flaky notes: in its row (JSON, the cockpit's source) and in the text view."""
    shown = subprocess.run([sys.executable, args.cli, "--status", "--format", "json"], cwd=root, capture_output=True,
                           text=True, encoding="utf-8").stdout
    text = subprocess.run([sys.executable, args.cli, "--status", "--all"], cwd=root, capture_output=True, text=True,
                          encoding="utf-8").stdout
    story = subprocess.run([sys.executable, args.cli, "--status", "--story", "STORY-1"], cwd=root, capture_output=True,
                           text=True, encoding="utf-8").stdout
    try:
        rows = {r["story"]: r for r in json.loads(shown)["rows"]}
    except (ValueError, KeyError):
        return [f"no status JSON: {shown[-300:]}"]
    problems = []
    if rows.get("STORY-1", {}).get("flaky") != ["com.example.OtherTest#holds"]:
        problems.append(f"the row carries no flaky note: {rows.get('STORY-1')}")
    if "flaky" not in text or "com.example.OtherTest#holds" not in text:
        problems.append(f"the status text names no flaky test: {text[-300:]}")
    if "Flaky" not in story:
        problems.append(f"the story view names no flaky test: {story[-300:]}")
    return problems


#: The `guarded:` a fresh install proposes where the fixture holds more than the hook folder the installer makes.
PRESET_GUARDED = {"pytest-dca-ruff": ".githooks/** pyproject.toml"}

#: A build that added an `ignore` line to the rule selection of the architecture suite, listed in its hand-over.
GUARDED_CHANGE = (
    ("src/test-architecture/resources/dca-archunit.properties", "dca.rule.DCA-HEX-014.ignore = .*Page.*\n"),
    (".dca-factory/evidence/STORY-1/changed-build.txt",
     "added\tsrc/main/Thing.java\nmodified\tsrc/test-architecture/resources/dca-archunit.properties\n"),
    (".dca-factory/evidence/STORY-1/changed.txt",
     "added\tsrc/main/Thing.java\nmodified\tsrc/test-architecture/resources/dca-archunit.properties\n"),
    (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/Thing.java` — new\n"
     "- `src/test-architecture/resources/dca-archunit.properties` — the exception\n"),
)

#: A plan that announces that change, with its reason.
GUARDED_PLAN = ("# Plan\n\n## Guarded changes\n- `src/test-architecture/resources/dca-archunit.properties` — the "
                "page's GET reads no use case; the rule's exception is recorded in the plan\n")


class Case:
    """One expectation about the gate: which checks must pass, fail or be skipped."""

    def __init__(self, name, stage, expect_exit, must_pass=(), must_fail=(), must_skip=(), text=(), absent=()):
        self.name = name
        self.stage = stage
        self.expect_exit = expect_exit
        self.must_pass = must_pass
        self.must_fail = must_fail
        self.must_skip = must_skip
        self.text = text
        self.absent = absent


def story_digest(path):
    """The story's digest as the plan gate records it, written here apart from the gate's: LF line endings; the
    front matter the lines between a first line `---` and the next line `---`; in it, an unindented `status:`,
    `delivered:` or `delivered_by:` line left out; SHA-256 over the rest."""
    lines, out, inside = open(path, encoding="utf-8").read().split("\n"), [], None
    for number, line in enumerate(lines):
        if number == 0 and line == "---":
            inside = True
        elif inside and line == "---":
            inside = False
        elif inside and not line.startswith((" ", "\t", "-")) \
                and line.split(":", 1)[0].strip().lower() in ("status", "delivered", "delivered_by"):
            continue
        out.append(line)
    return hashlib.sha256("\n".join(out).encode("utf-8")).hexdigest()


def build_project(root, *, epic=EPIC, story=STORY, tests=TESTS, profile=PROFILE,
                  context_map="# Context map\n\n| Context |\n|---|\n| Widgets |\n",
                  document=None, green=(), rounds=None, ledger=None, extra_sources=(), timeouts=()):
    """A project just large enough for the gate to have something to check."""
    def write(path, content):
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)

    write("product/epics/sample/epic.md", epic)
    write("product/epics/sample/STORY-1/story.md", story)
    write("dca-factory.profile.yaml", profile)
    write("AGENTS.md", "# AGENTS.md\n\nA fixture.\n")
    write("README.md", "A fixture project.\n")
    if context_map is not None:
        write("docs/context-map.md", context_map)
    write("src/test/java/com/example/WidgetUnitTest.java",
          "class WidgetUnitTest { void showsNothingWhenEmpty() {} }\n")
    write("src/test-pages/java/com/example/WidgetPageTest.java",
          "class WidgetPageTest { @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n")
    for path, content in extra_sources:
        write(path, content)
    if tests is not None:
        write(".dca-factory/runs/STORY-1/tests.md", tests)
    if document is not None:
        # a document stage comes after a whole pass: every stage's file, a judge's pass, the story as planned
        for name, content in (("plan.md", "# Plan\n"), ("build.md", "# Build\n"), ("tidy.md", "# Tidy\n"),
                              ("judge.md", "## Verdict\nverdict: pass\n"), ("tests.md", TESTS)):
            if not os.path.isfile(os.path.join(root, ".dca-factory/runs/STORY-1", name)):
                write(".dca-factory/runs/STORY-1/" + name, content)
        if not os.path.isfile(os.path.join(root, ".dca-factory/evidence/STORY-1/.story-digest")):
            write(".dca-factory/evidence/STORY-1/.story-digest", story_digest(os.path.join(root, "product/epics/sample/STORY-1/story.md")))
        write(".dca-factory/runs/STORY-1/document.md", document)
    if rounds is not None:
        write(".dca-factory/evidence/STORY-1/.rounds", str(rounds))
    if ledger is not None:
        write(".dca-factory/evidence/STORY-1/.tests-red", "\n".join(ledger) + "\n")
    write("runner.sh", RUNNER_STUB)
    os.chmod(os.path.join(root, "runner.sh"), 0o755)
    write("gradlew-stub", TASK_RUNNER_STUB)
    os.chmod(os.path.join(root, "gradlew-stub"), 0o755)
    for selector in green:
        write("green/" + re.sub(r"[./#]", "", selector), "")
    for selector in timeouts:
        write("timeout/" + re.sub(r"[./#]", "", selector), "")
    return root


def marked_build_outside_git(root, args):
    """A build stage marked by the CLI in a project that is no git repository, with one file changed in
    its window — the in-session tier on a project before its `git init`."""
    env = dict(os.environ, FACTORY_SESSION_USAGE="off")
    subprocess.run([sys.executable, args.cli, "--stage-start", "build", "--story", "STORY-1"], cwd=root,
                   capture_output=True, env=env)
    write_file(root, "src/main/Thing.java", "class Thing {}\n")
    subprocess.run([sys.executable, args.cli, "--stage-end", "build", "--story", "STORY-1"], cwd=root,
                   capture_output=True, env=env)


#: A discovery report in the shape `factory-discover` writes (WP-85): every claim cites a listed source, an excerpt
#: resolves under the topic's `sources/`, a web source carries the date it was read.
DISCOVERY = """# Discovery: the monthly report

## Problem

The team rebuilds the monthly report by hand, four hours each month [S1].

## Users and evidence

- Team leads rebuild it [S1] after every month's close; the tool has no export [S2].

## Options

- Do nothing — four hours a month stay.
- An export of the month's figures.

## Outcome

- ReportSent — a report reaches its readers without a rebuild.

## Risks and open questions

- open: how many teams build it.

## Proposed work

### monthly-report
- intent: Team leads rebuild the monthly report by hand.
- goal: The report is sent from the figures, no rebuild.
- metric: ReportSent
- domain_contact: open

## Sources

- [S1] Interview 1 — sources/interview-1.md
- [S2] The tool's feature list — https://example.com/features, read 2026-10-02
"""


#: The outcome event of the fixture epic, declared and raised by the aggregate the story changed (WP-84 V1).
OUTCOME_CODE = (
    ("src/main/java/com/example/SomethingHappened.java", "public record SomethingHappened(String widgetId) {}\n"),
    ("src/main/java/com/example/Widget.java",
     "class Widget { void show() { registerEvent(new SomethingHappened(\"w\")); } }\n"),
    (".dca-factory/evidence/STORY-1/changed.txt",
     "added\tsrc/main/java/com/example/SomethingHappened.java\nadded\tsrc/main/java/com/example/Widget.java\n"),
)


def ordered_journal(root, events, story="STORY-1"):
    """The story's journal as a stage run leaves it: `(at, kind, name)` in the order they happened — `wrote` a
    hand-over (with the digest it has now, so the gate sees nothing new), `gate` a pass. The order is the sequence
    numbers', never the files' times."""
    folder = os.path.join(root, ".dca-factory", "runs", story)
    lines = []
    for seq, (at, kind, name) in enumerate(sorted(events), 1):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(at))
        if kind == "wrote":
            digest = hashlib.sha256(open(os.path.join(folder, name), "rb").read()).hexdigest()
            lines.append(f"{stamp}\twrote\t{name}\tsha={digest}\tseq={seq}\n")
        else:
            lines.append(f"{stamp}\tgate\t{name}\texit=0\tby=builder\tseq={seq}\n")
    write_file(root, f".dca-factory/evidence/{story}/journal.tsv", "".join(lines))


def tests_rewritten_after_build(passes):
    """A shared session that went back to its test stage after the build: tests.md was written after build.md,
    tidy and the rest come after it. `passes` are the gates that passed after tests.md was written — the build held
    for the current tests — or none (TODO #122, bench 2026-10-02)."""
    def prepare(root, _args):
        ordered_journal(root, [(at, "wrote", name) for name, at in (
            ("plan.md", 1000), ("build.md", 1200), ("tests.md", 1300), ("tidy.md", 1350), ("judge.md", 1400),
            ("document.md", 1500))] + [(at, "gate", stage) for stage, at in passes])
    return prepare


def plan_corrected_after_tests(passes):
    """A shared builder whose own test gate refused a plan row: it corrected plan.md after writing tests.md and had
    the test gate pass again, in its session. `passes` is that session's gate pass, or none (0.65.2, bench
    2026-10-06: the judge passed the story, the document gate sent it back to test twice)."""
    def prepare(root, _args):
        ordered_journal(root, [(at, "wrote", name) for name, at in (
            ("tests.md", 1300), ("plan.md", 1306), ("build.md", 1400), ("tidy.md", 1450), ("judge.md", 1500),
            ("document.md", 1600))] + [(at, "gate", stage) for stage, at in passes])
    return prepare


def run_gate(gate, root, stage):
    result = subprocess.run(
        [sys.executable, gate, "--story", "STORY-1", "--stage", stage],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    return result.returncode, result.stdout + result.stderr


def checks_by_verdict(output):
    found = {"pass": set(), "fail": set(), "skip": set(), "note": set()}
    for line in output.splitlines():
        match = re.match(r"gate:(pass|fail|skip|note)\s+(\S+)", line.strip())
        if match:
            found[match.group(1)].add(match.group(2))
    return found




# --- the runner's shape ------------------------------------------------------
# The runner is bash, so these cases call it rather than importing anything: the stage order, the
# artefact names, the verdict handling and the two shapes `setup` may leave behind.


_OBSERVE = None


def observe_snapshot(path):
    """Read a tree snapshot with the *observer's* own function, not a copy of its rule here.

    What matters is that `observe.py` refuses to compare a snapshot the runner wrote without a hash
    command; a second implementation of that rule in this file could agree while the observer does
    not, which is the one outcome a check may not have.
    """
    global _OBSERVE
    if _OBSERVE is None:
        spec = importlib.util.spec_from_file_location(
            "factory_observe", os.path.join(HERE, "observe.py"))
        _OBSERVE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_OBSERVE)
    return _OBSERVE.snapshot(path)


def read_snapshot(path):
    """The runner's tree snapshot: digest and path per line."""
    entries = {}
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                parts = line.split("  ", 1)
                if len(parts) == 2:
                    entries[parts[1].strip()] = parts[0].strip()
    except OSError:
        pass
    return entries

#: What a model does after reading its brief, done for a stand-in after it ran: each hand-over it wrote or changed, of
#: the stage it stands in for (every stage of a window) the runner gave a brief, begins with the line naming it
#: (`brief: <digest>`, GATE-BRIEF) — unless it names one already. `BEFORE_BRIEF` notes the hand-overs as they were.
BEFORE_BRIEF = r"""_r="$FACTORY_RUNS/$FACTORY_STORY"; _pre=""
for _h in "$_r"/*.md; do [ -f "$_h" ] && _pre="$_pre $(basename "$_h"):$(cksum < "$_h" | cut -d' ' -f1)"; done"""
NAME_BRIEF = r"""_b="$(dirname "$FACTORY_RUNS")"; [ "$_b" = "." ] && _b=.dca-factory; _b="$_b/evidence/$FACTORY_STORY/brief"
for _d in "$_b"/*.digest; do
  [ -f "$_d" ] || continue
  _s=$(basename "$_d" .digest); _f="$_s.md"; [ "$_s" = test ] && _f=tests.md
  case "$FACTORY_STAGE" in builder|verifier|"$_s") ;; *) continue ;; esac
  _h="$_r/$_f"
  [ -f "$_h" ] || continue
  case " $_pre " in *" $_f:$(cksum < "$_h" | cut -d' ' -f1) "*) continue ;; esac
  if ! grep -q '^brief:' "$_h"; then { printf 'brief: %s\n' "$(cat "$_d")"; cat "$_h"; } > "$_h.$$" && mv "$_h.$$" "$_h"; fi
done"""


def briefed(env):
    """<env> with its stand-in — and the per-stage one a shared window's stand-in calls (FIXTURE_STAND_IN) — followed
    by `NAME_BRIEF`, the stand-in's exit kept; not where FIXTURE_NO_BRIEF says the stand-in reads no brief."""
    if not env or env.get("FIXTURE_NO_BRIEF"):
        return env
    return dict(env, **{key: f"{BEFORE_BRIEF}\n( {env[key]}\n); _c=$?\n{NAME_BRIEF}\nexit $_c"
                        for key in ("FACTORY_TOOL_CMD", "FIXTURE_STAND_IN")
                        if env.get(key) and not (key == "FIXTURE_STAND_IN" and env[key].endswith(".sh"))})


#: words only what every stage is told says — never in a stage's own brief
RULES_TOLD_PROBE = "## A question is a decision record"


def told_text(runner, stage=None):
    """What a stage is told, as the workflow's files hold it — the frames and the told rules' words, whitespace folded:
    every stage's, or <stage>'s alone."""
    workflow = os.path.join(os.path.dirname(runner), "workflow")
    if stage:
        paths = [os.path.join(workflow, "stages", f"{stage}.md")] + sorted(
            glob.glob(os.path.join(workflow, "rules", "stage", f"STAGE-{stage.upper()}-*.md")))
    else:
        paths = [os.path.join(workflow, "every-stage.md")] + sorted(
            glob.glob(os.path.join(workflow, "rules", "stage", "STAGE-COMMON-*.md")))
    return " ".join(" ".join(open(path, encoding="utf-8").read().split()) for path in paths)


def run_runner(runner, root, *args, env=None):
    environment = dict(os.environ)
    environment.update(briefed(env) or {})
    result = subprocess.run(
        [BASH, runner, *args], cwd=root, capture_output=True, text=True, env=environment,
        encoding="utf-8", errors="replace",
    )
    return result.returncode, result.stdout + result.stderr


def in_git(root):
    """`setup` needs a repository (the commit hook and the worker lock live in .git); a fixture gets one."""
    if subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root, capture_output=True).returncode:
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)


def run_setup(runner, root, *args, env=None):
    in_git(root)
    return run_runner(runner, root, "setup", *args, env=env)


def verify_runner(runner, verbose=False):
    """Order, names, verdicts, links — everything about the runner that holds without a model."""
    results = []
    both_green = ["com.example.WidgetPageTest#showsTheThing",
                  "com.example.WidgetUnitTest#showsNothingWhenEmpty"]

    def check(name, ok, detail=""):
        results.append((name, ok, detail))
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok and detail:
            print(f"          {detail}")

    # 1. the stage order, and which gate runs before its stage and which after
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        order = [line.strip()[3:].split("  (")[0].strip()
                 for line in output.splitlines() if line.startswith("── ")]
        expected = ["gate plan", "stage plan", "stage test", "gate test", "stage build",
                    "gate build", "stage tidy", "gate tidy", "stage judge", "stage document",
                    "gate document"]
        check("runner: the plan gate runs before its stage, every other gate after it",
              order == expected, f"got {order}")
        check("runner: a dry run changes nothing", code == 0 and not os.path.isdir(os.path.join(root, ".dca-factory", "runs", "STORY-1", "plan.md")))
        check("reviews: a dry run names one reviewer per built-in perspective, each with its carrier and its file",
              output.count("would run (review:") == 3 and "apply the `review-ddd` skill" in output
              and ".dca-factory/runs/STORY-1/reviews/hexagonal.md" in output
              and output.index("would run (review:ddd)") < output.index("── stage judge"), [l[:120] for l in output.splitlines() if "review:" in l][:3])
        check("reviews: a reviewer is told what reaches it by name — its own brief, not what every stage is told",
              "brief/review.md" in output and not any("review:" in l and "every-stage.md" in l for l in output.splitlines()),
              [l[:200] for l in output.splitlines() if "would run (review:" in l][:1])
        # what a session does with those paths is in what every stage is told, which the prompt names
        common = told_text(runner)
        check("runner: every stage prompt says where things are — the profile, the run folder, the gate's contract "
              "through the cli and what every stage is told, which says never the gate's source; a reviewer's names "
              "its own brief instead",
              output.count("the stack profile is dca-factory.profile.yaml") == 9
              and output.count("factory-cli.py --contract <stage>") == 9
              and output.count(".dca-factory/evidence/STORY-1/brief/every-stage.md") == 6
              and output.count(".dca-factory/evidence/STORY-1/brief/review.md") == 3
              and "Never read the gate's source" in common and "Never read the gate's source" not in output,
              [l[:160] for l in output.splitlines() if "would run" in l][:2])
        document_skill = told_text(runner, "document")
        check("runner: the document stage's brief names the skeleton the pipeline writes, and that brief is in its prompt",
              "--document-skeleton <story>` (the runner runs it" in document_skill
              and "cite paths from `## Paths` in exactly that form" in document_skill
              and ".dca-factory/evidence/STORY-1/brief/document.md" in output,
              document_skill[:200])

    # 1c. an adoption builds nothing: plan, test, judge, then the adopt gate
    for root in throwaway():
        build_project(root, story=STORY.replace("status: approved", "status: adopted"))
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        order = [line.strip()[3:].split("  (")[0].strip()
                 for line in output.splitlines() if line.startswith("── ") and "skipped" not in line]
        check("runner: an adopted story runs plan, test and judge — build, tidy and document are skipped",
              order == ["gate plan", "stage plan", "stage test", "gate test", "stage judge"]
              and "stage document  (skipped: an adopted story is not built)" in output, f"got {order}")
        check("reviews: an adopted story gets no reviewers — nothing was built",
              "would run (review:" not in output and "reviews:" not in output)

    # 1b. a journey walks what is delivered: no build, no tidy
    for root in throwaway():
        build_project(root, story=STORY.replace("status: approved\n", "status: approved\nkind: journey\n")
                      .replace("depends_on: []", "depends_on: [STORY-0]"))
        copy_scripts(runner, root)
        # STORY-0 is not in this backlog, so the story is blocked; a named stage runs it anyway.
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "claude",
                                  "--dry-run")
        order = [line.strip()[3:].split("  (")[0].strip()
                 for line in output.splitlines() if line.startswith("── ") and "skipped" not in line]
        check("runner: a journey runs plan, test, judge and document — build and tidy are skipped and said so",
              order == ["gate plan", "stage plan", "stage test", "gate test", "stage judge", "stage document",
                        "gate document"] and "stage build  (skipped: a journey builds nothing)" in output, f"got {order}")

    # 1d. a later gate sent the story back: its report is the earlier stage's input, or the stage repeats the refusal
    for root in throwaway():
        build_project(root, extra_sources=((".dca-factory/runs/STORY-1/.gate-document.txt",
                                            "gate:fail outcome — no type `SomethingHappened` in the production code\n"),))
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "build", "--tool", "claude",
                                  "--dry-run")
        build_prompt = [l for l in output.splitlines() if "would run" in l and "Carry out the build stage" in l]
        tidy_prompt = [l for l in output.splitlines() if "would run" in l and "Carry out the tidy stage" in l]
        check("runner: a build the document gate sent the story back to is handed that gate's report — the tidy "
              "stage after it is not",
              bool(build_prompt) and ".gate-document.txt" in build_prompt[0]
              and "The document gate refused the story and sent it back to this stage" in build_prompt[0]
              and bool(tidy_prompt) and ".gate-document.txt" not in tidy_prompt[0],
              [l[:200] for l in output.splitlines() if "gate-document" in l][:2])
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "build", "--tool", "claude",
                                  "--dry-run", "--shared-builder")
        shared = [l for l in output.splitlines() if "would run" in l and "Carry out these stages" in l]
        check("runner: the shared builder a document gate sent the story back to is handed that gate's report too",
              bool(shared) and ".gate-document.txt" in shared[0]
              and "sent it back to stage build" in shared[0],
              [l[:200] for l in output.splitlines() if "Carry out" in l][:1])

    # WP-190: a round that repeats the last refusal restarts fresh — from the story, the plan, the gate's report and the
    # round record, never from the earlier attempt's account; in a stage of its own and in the shared builder alike
    for root in throwaway():
        build_project(root, extra_sources=((".dca-factory/runs/STORY-1/.gate-build.txt", "gate:fail tests-green\n"),
                                           (".dca-factory/evidence/STORY-1/.fresh", "build\n")))
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "build", "--tool", "claude",
                                  "--dry-run")
        build_prompt = [l for l in output.splitlines() if "would run" in l and "Carry out the build stage" in l]
        tidy_prompt = [l for l in output.splitlines() if "would run" in l and "Carry out the tidy stage" in l]
        check("runner: a fresh restart is told the story, the plan, the gate's report and the round record — not that "
              "the gate refused it before; the stage after it is told nothing of it",
              bool(build_prompt) and "fresh restart of the build stage" in build_prompt[0]
              and ".gate-build.txt" in build_prompt[0] and "rounds.md" in build_prompt[0]
              and "The gate refused this stage before" not in build_prompt[0]
              and bool(tidy_prompt) and "fresh restart" not in tidy_prompt[0],
              [l[:300] for l in output.splitlines() if "would run" in l][:2])
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "build", "--tool", "claude",
                                  "--dry-run", "--shared-builder")
        shared = [l for l in output.splitlines() if "would run" in l and "Carry out these stages" in l]
        check("runner: the shared builder starts fresh the same way — a new process, no earlier refusal named",
              bool(shared) and "fresh restart of the build stage" in shared[0]
              and "The gate refused stage build before" not in shared[0],
              [l[:300] for l in output.splitlines() if "Carry out" in l][:1])

    # 1a'. shared stages are the default; the profile's `stages: separate` or --separate-stages start one process each
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        plain_env = {k: v for k, v in os.environ.items() if not k.startswith("FACTORY_SHARED_")}
        def stages_of(*extra, profile_line=None):
            if profile_line is not None:
                path = os.path.join(root, "dca-factory.profile.yaml")
                kept = [l for l in open(path, encoding="utf-8").read().splitlines(True) if not l.startswith("stages:")]
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write("".join(kept) + profile_line)
            result = subprocess.run([BASH, runner, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run", *extra],
                                    cwd=root, capture_output=True, text=True, env=plain_env, encoding="utf-8",
                                    errors="replace")
            out = result.stdout + result.stderr
            return result.returncode, out, any("Carry out these stages" in l for l in out.splitlines() if "would run" in l)
        _, out_default, shared_default = stages_of()
        _, out_flag, shared_flag = stages_of("--separate-stages")
        _, out_old, shared_old = stages_of("--shared-builder", "--shared-verifier")
        _, out_profile, shared_profile = stages_of(profile_line="stages: separate\n")
        code_bad, out_bad, _ = stages_of(profile_line="stages: sometimes\n")
        check("stages: without a flag or a profile line the builder and the verifier are shared",
              shared_default and "one shared context" in out_default, out_default[-300:])
        check("stages: --separate-stages starts one process per stage", not shared_flag and "── stage plan" in out_flag,
              out_flag[-300:])
        check("stages: the old --shared-builder and --shared-verifier are still accepted", shared_old, out_old[-200:])
        check("stages: the profile's `stages: separate` starts one process per stage", not shared_profile, out_profile[-300:])
        check("stages: a profile `stages:` that is neither shared nor separate stops the run",
              code_bad == 2 and "neither shared nor separate" in out_bad, out_bad[-200:])

    # 1a''. a task (WP-106): the shared builder carries plan and build — no test stage —, the reviews read the change,
    # tidy follows (WP-235); and so do separate stages
    for root in throwaway():
        build_project(root, story=TASK, tests=None, extra_sources=TASK_SOURCES)
        copy_scripts(runner, root)
        plain_env = {k: v for k, v in os.environ.items() if not k.startswith("FACTORY_SHARED_")}
        output = subprocess.run([BASH, runner, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run"], cwd=root,
                                capture_output=True, text=True, env=plain_env, encoding="utf-8", errors="replace").stdout
        shared = [l for l in output.splitlines() if "would run" in l and "Carry out these stages" in l]
        check("task: the shared builder carries plan and build, and no test stage; the reviews and tidy follow it",
              bool(shared) and "this one session: plan, build." in shared[0] and "brief/test.md" not in shared[0]
              and "── stage tidy" in output and output.index("would run (review:") < output.index("── stage tidy"),
              [l[:240] for l in shared][:1] or output[-300:])
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                                  "--separate-stages")
        check("task: run stage by stage, the test stage is skipped and says why",
              "── stage test  (skipped: a task has no criterion to test" in output and "── stage build" in output,
              [l for l in output.splitlines() if l.startswith("── stage")])

    # 1a. the stage process sees only the project: the isolation flags, one prefix for every stage
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        flags = [line.split("tool flags:", 1)[1].strip() for line in output.splitlines() if "tool flags:" in line]
        wanted = ("--setting-sources project", "--strict-mcp-config", "--tools Read,Write,Edit,Glob,Grep,Bash,Skill",
                  "--exclude-dynamic-system-prompt-sections")
        check("isolation: a Claude stage runs with the project's settings only, no MCP, the stage tools and no "
              "per-machine system prompt", bool(flags) and all(w in flags[0] for w in wanted), flags[:1])
        check("isolation: every stage gets the same flags, so the prompt prefix is shared across stages",
              len(flags) == 6 and len(set(flags)) == 1, flags)
        shell = [line.split("shell allowed:", 1)[1] for line in output.splitlines() if "shell allowed:" in line]
        check("shell: the stage's allow-list names the gate, the cli, the reading tools, git's looking verbs and "
              "`git rm` for a planned removal — no script on stdin, and no head that writes or runs (rm, sed, xargs, "
              "find, echo, printf, mkdir)",
              bool(shell) and all(s in shell[0] for s in ("story-gate.py:*)", "factory-cli.py:*)", "Bash(grep:*)",
                                                             "Bash(cat:*)", "Bash(git apply --check:*)",
                                                             "Bash(git rm:*)"))
              and not any(f"Bash({head}:*)" in shell[0]
                          for head in ("rm", "sed", "xargs", "find", "echo", "printf", "mkdir"))
              and "python3 -" not in shell[0] and "Bash(python3:*)" not in shell[0], shell[:1])
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                                  env=dict(os.environ, FACTORY_ISOLATION="off"))
        flags = [line.split("tool flags:", 1)[1].strip() for line in output.splitlines() if "tool flags:" in line]
        check("isolation: FACTORY_ISOLATION=off drops the flags and the run says so",
              flags and not any(w.split()[0] in flags[0] for w in wanted) and "FACTORY_ISOLATION=off" in output,
              flags[:1])
    for root in throwaway():
        build_project(root, profile=PROFILE + "carrier.build: no-such-craft\n")
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        check("isolation: a carrier the project does not hold stops the run before the first stage, named",
              code == 2 and "no-such-craft" in output and "── stage" not in output, output[-300:])
    # WP-95: a tool per unit — without --tool the profile's `tool.verifier` starts the verifier, `--tool` names one for all
    for root in throwaway():
        build_project(root, profile=PROFILE + "tool.verifier: codex\ntool.judge: codex\n")
        copy_scripts(runner, root)
        os.makedirs(os.path.join(root, "bin"), exist_ok=True)
        for name in ("claude", "codex"):
            write_file(root, f"bin/{name}", "#!/bin/sh\nexit 0\n")
            os.chmod(os.path.join(root, "bin", name), 0o755)
            if os.name == "nt":       # the runner looks a tool up the way Windows does: by a name with an extension
                write_file(root, f"bin/{name}.cmd", "@exit /b 0\n")
        path = os.path.join(root, "bin") + os.pathsep + os.environ.get("PATH", "")
        quiet_env = {k: v for k, v in os.environ.items() if k != "FACTORY_TOOL_EXPLICIT"}
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--dry-run", "--shared-builder",
                                  "--shared-verifier", env=dict(quiet_env, PATH=path))
        separate = run_runner(runner, root, "run", "--story", "STORY-1", "--dry-run", "--separate-stages",
                              env=dict(quiet_env, PATH=path))[1]
        both = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run", "--shared-builder",
                          "--shared-verifier", env=dict(quiet_env, PATH=path))[1]
        check("tool per unit: the profile's `tool.verifier` starts judge and document with that tool, the builder with "
              "the run's; with separate stages `tool.judge` is the judge's alone; `--tool` names one tool for every unit",
              "plan+test+build  (tool: claude" in output and "── stage tidy  (tool: claude" in output
              and "judge+document  (tool: codex" in output
              and "judge+document  (tool: claude" in both and "── stage judge  (tool: codex" in separate
              and "── stage document  (tool: claude" in separate,
              [l for l in output.splitlines() if l.startswith(("── stage", "factory:"))][:8]
              + [l for l in both.splitlines() if l.startswith("── stage")][:3]
              + [l for l in separate.splitlines() if l.startswith(("── stage", "factory:"))][:9])
    # a model per stage: the one flag it becomes, per tool, and who wins against the person's own flags
    def models_of(output):
        rows, stage = {}, None
        for line in output.splitlines():
            if line.startswith("── stage "):
                stage = line.split()[2]
            elif line.strip().startswith("model:") and stage:
                rows[stage] = line.strip()[len("model:"):].strip()
        return rows
    for root in throwaway():
        build_project(root, profile=PROFILE + "model.claude.tidy: model-a\nmodel.codex.tidy: model-c\n")
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        rows = models_of(output)
        check("model: `model.claude.tidy` becomes exactly one --model on the tidy stage, every other stage gets "
              "the pipeline's default",
              rows.get("tidy") == "--model model-a" and all(rows.get(s) == "--model opus" for s in
                                                              ("plan", "test", "build", "judge", "document")), rows)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "codex", "--dry-run")
        rows = models_of(output)
        check("model: the same profile run with Codex passes only Codex's own key",
              rows.get("tidy") == "-m model-c" and rows.get("build") == "", rows)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "opencode", "--dry-run")
        check("model: a tool without a key in the profile gets no model flag and no complaint",
              all(v == "" for v in models_of(output).values()) and "not applied" not in output, models_of(output))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                                  env=dict(os.environ, FACTORY_CLAUDE_ARGS="--model model-z"))
        check("model: a --model in FACTORY_CLAUDE_ARGS wins over the profile, and the run says so",
              "overridden by FACTORY_CLAUDE_ARGS (model-z)" in models_of(output).get("tidy", ""), models_of(output))
    for root in throwaway():
        build_project(root, profile=PROFILE)
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        check("model: without a key every Claude stage runs on the pipeline's default, never on the person's last choice",
              set(models_of(output).values()) == {"--model opus"} and len(models_of(output)) == 6, models_of(output))
    for root in throwaway():
        build_project(root, profile=PROFILE + "model.claude: model-b\n")
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        check("model: `model.<tool>` is the default for every stage without a key of its own",
              set(models_of(output).values()) == {"--model model-b"} and len(models_of(output)) == 6,
              models_of(output))
    for root in throwaway():
        build_project(root, profile=PROFILE.replace("contract: 6", "") + "contract: 99\n")
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "build", "--tool", "claude",
                                  "--dry-run")
        check("contract: a profile newer than the gate stops the run before the first stage, also --from a later one",
              code == 2 and "── stage" not in output and "contract" in output, output[-300:])
    # no model name lives in the pipeline itself, but for a tool's default model in its record
    pipeline_dir = os.path.dirname(os.path.dirname(runner))
    named = []
    for folder, _, names in os.walk(os.path.dirname(pipeline_dir)):
        for name in names:
            if name.endswith(("SKILL.md", ".sh", ".py", ".tmpl")) and "factory-verify" not in folder \
                    and name != "agents.py":
                with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as handle:
                    if re.search(r"\b(opus|sonnet|haiku|gpt-\d|qwen|gemma)\b", handle.read(), re.I):
                        named.append(name)
    check("model: no model name in the runner, the gate, a template or a skill, but the tool records' defaults",
          not named, named)

    # an OpenCode invocation's usage, from the events `opencode run --format json` writes
    for root in throwaway():
        raw = os.path.join(root, "stage.out")
        with open(raw, "w", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(e) for e in [
                {"type": "step_start", "part": {"type": "step-start"}},
                {"type": "text", "part": {"type": "text", "text": "the plan is written"}},
                {"type": "step_finish", "part": {"type": "step-finish", "cost": 0, "tokens": {
                    "total": 12123, "input": 11773, "output": 4, "reasoning": 346, "cache": {"write": 0, "read": 0}}}},
                {"type": "step_finish", "part": {"type": "step-finish", "cost": 0, "tokens": {
                    "input": 200, "output": 50, "reasoning": 0, "cache": {"write": 0, "read": 11700}}}}]) + "\n")
        gate = os.path.join(os.path.dirname(runner), "story-gate.py")
        read = subprocess.run([sys.executable, cli_of(gate), "--usage-from", "opencode-json", raw, "--usage-model",
                               "lmstudio-local/some-model"], capture_output=True, text=True, encoding="utf-8").stdout
        check("opencode: usage is read from the step_finish events, a local model has no price, the answer is shown",
              read.splitlines()[:1] == ["model=lmstudio-local/some-model\tinput=11973\tcache_read=11700\tcache_write=0\toutput=400"]
              and "the plan is written" in read, read)

    # the installed pipeline is the one the stamp records, and stays it while a run lasts: its hash is taken at the
    # start and compared before every gate — a stage that rewrites the gate is stopped at the next one
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        with open(os.path.join(root, ".agents", "factory", "gate.installed"), "w", encoding="utf-8") as handle:
            handle.write(f"plugin: dca-factory\nsha256: {pipeline_sha(root)}\n")
        with open(os.path.join(root, ".agents", "factory", "story-gate.py"), "a", encoding="utf-8") as handle:
            handle.write("# changed by hand\n")
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": 'echo "$FACTORY_STAGE" >> invoked.txt'})
        check("runner: a pipeline that is not the one its stamp records starts nothing, and names the update",
              code == 7 and "is not the one .agents/factory/gate.installed records" in output
              and not os.path.isfile(os.path.join(root, "invoked.txt")), f"exit {code}; {output.strip()[-300:]}")
    # the workflow's files are the pipeline too: a stage or a rule changed in the installed copy is caught the same way
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        with open(os.path.join(root, ".agents", "factory", "gate.installed"), "w", encoding="utf-8") as handle:
            handle.write(f"plugin: dca-factory\nsha256: {pipeline_sha(root)}\n")
        build = os.path.join(root, ".agents", "factory", WORKFLOW, "stages", "build.md")
        found = os.path.isfile(build)
        with open(build, "a", encoding="utf-8") as handle:
            handle.write("A gate that asks less.\n")
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": 'echo "$FACTORY_STAGE" >> invoked.txt'})
        check("runner: a stage file changed in the installed workflow is a pipeline its stamp does not record — "
              "nothing starts",
              found and code == 7 and "is not the one .agents/factory/gate.installed records" in output
              and not os.path.isfile(os.path.join(root, "invoked.txt")), f"exit {code}; {output.strip()[-300:]}")
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        with open(os.path.join(root, ".agents", "factory", "gate.installed"), "w", encoding="utf-8") as handle:
            handle.write(f"plugin: dca-factory\nsha256: {pipeline_sha(root)}\n")
        tests_path = os.path.join(root, "fixture-tests.md")
        with open(tests_path, "w", encoding="utf-8") as handle:
            handle.write(TESTS)
        os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
        rewrite = ('echo "$FACTORY_STAGE" >> invoked.txt; mkdir -p .dca-factory/runs/STORY-1; '
                   'case "$FACTORY_STAGE" in '
                   '  plan) printf "## Context\\n## Changes\\n## Acceptance criteria\\n" > .dca-factory/runs/STORY-1/plan.md ;; '
                   '  test) cat "$FIXTURE_TESTS" > .dca-factory/runs/STORY-1/tests.md; '
                   '        echo "# the gate, made kinder" >> .agents/factory/story-gate.py ;; '
                   'esac')
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": rewrite, "FIXTURE_TESTS": shell_path(tests_path)})
        invoked = open(os.path.join(root, "invoked.txt"), encoding="utf-8").read().split() \
            if os.path.isfile(os.path.join(root, "invoked.txt")) else []
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
        check("runner: a stage that rewrites the gate is stopped before the gate after it runs, journaled, and the "
              "backlog is told to stop",
              code == 7 and invoked == ["plan", "test"] and "changed during STORY-1's run, before its test gate" in output
              and os.path.isfile(journal) and "\tpipeline-changed\ttest" in open(journal, encoding="utf-8").read()
              and os.path.isfile(os.path.join(root, ".dca-factory", "stop")),
              f"exit {code}; invoked {invoked}; {output.strip()[-300:]}")

    def cli(root, *argv):
        return subprocess.run([sys.executable, os.path.join(root, ".agents", "factory", "factory-cli.py"), *argv],
                              cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")

    # the story and the answers are the person's: a stage that answers its own question, or delivers its story in
    # the story's file, is stopped at the end of its window, the story is held, and a person's confirmation frees it
    for label, write in (
            ("answers its own question",
             'mkdir -p product/epics/sample/STORY-1/decisions; cat "$FIXTURE_RECORD" > product/epics/sample/STORY-1/decisions/01.md'),
            ("writes `status: delivered` into its story",
             'sed "s/^status: approved/status: delivered/" product/epics/sample/STORY-1/story.md > s.tmp; '
             'mv s.tmp product/epics/sample/STORY-1/story.md')):
        for root in throwaway():
            build_project(root)
            copy_scripts(runner, root)
            record = os.path.join(root, "fixture-record.md")
            with open(record, "w", encoding="utf-8") as handle:
                handle.write(DECISION + ANSWER)
            stand = ('echo "$FACTORY_STAGE" >> invoked.txt; mkdir -p .dca-factory/runs/STORY-1; '
                     'printf "## Context\\n## Changes\\n## Acceptance criteria\\n" > .dca-factory/runs/STORY-1/plan.md; '
                     + write)
            code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                      env={"FACTORY_TOOL_CMD": stand, "FIXTURE_RECORD": shell_path(record)})
            marked = os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".owned-changed")
            gate_after = subprocess.run([sys.executable, os.path.join(root, ".agents", "factory", "story-gate.py"),
                                         "--story", "STORY-1", "--stage", "plan"], cwd=root, capture_output=True,
                                        text=True, encoding="utf-8", errors="replace").stdout
            held = cli(root, "--schedule").stdout
            was_marked = os.path.isfile(marked)
            confirmed = cli(root, "--owned-confirm", "STORY-1")
            freed = cli(root, "--schedule").stdout
            check(f"runner: a stage that {label} is stopped at its window's end (exit 7), the story held and the gate "
                  f"refusing until a person confirms",
                  code == 7 and "stage ran — the story and the answers are the person" in output and was_marked
                  and "gate:fail owned" in gate_after and "owned-confirm" in held
                  and confirmed.returncode == 0 and not os.path.isfile(marked) and "owned-confirm" not in freed,
                  f"exit {code}; {output.strip()[-240:]} | gate {gate_after.strip()[-200:]} | held {held.strip()[-200:]}")
    # a person's answer between two windows is no stage's change: the window records it as found
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        gate = [sys.executable, os.path.join(root, ".agents", "factory", "story-gate.py"), "--story", "STORY-1"]
        subprocess.run(gate + ["--owned", "start", "plan"], cwd=root, capture_output=True)
        ended = subprocess.run(gate + ["--owned", "end", "plan"], cwd=root, capture_output=True, text=True)
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md", DECISION + ANSWER)
        subprocess.run(gate + ["--owned", "start", "test"], cwd=root, capture_output=True)
        with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"), "a",
                  encoding="utf-8") as handle:
            handle.write("\n## Applied\nat: 2026-10-10T10:00:00Z\nstage: test\n")
        applied = subprocess.run(gate + ["--owned", "end", "test"], cwd=root, capture_output=True, text=True)
        check("runner: an answer written between two windows and the gate's `## Applied` stamp inside one are no "
              "stage's change",
              ended.returncode == 0 and applied.returncode == 0
              and not os.path.isfile(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".owned-changed")),
              f"{ended.returncode} {applied.returncode} {applied.stderr.strip()[-200:]}")

    # 1b. a whole run without a model: the loop, the journal and the final report
    # FACTORY_TOOL_CMD stands in for the tool and writes each stage's artefact, so a defect in the
    # loop — a stage silently skipped, a report naming stages that never ran — fails here rather
    # than after an hour of real work.
    stand_in = (
        'case "$FACTORY_STAGE" in review:*) mkdir -p .dca-factory/runs/STORY-1/reviews; '
        '  printf "# Review\\n\\n## Findings\\n\\n### must-fix (0)\\n\\n### should-fix (0)\\n\\n### nits (0)\\n" '
        '  > ".dca-factory/runs/STORY-1/reviews/${FACTORY_STAGE#review:}.md"; exit 0 ;; esac; '
        'case "$FACTORY_STAGE" in '
        'test) f=tests.md ;; *) f="$FACTORY_STAGE.md" ;; esac; '
        'mkdir -p .dca-factory/runs/STORY-1; '
        'case "$FACTORY_STAGE" in '
        '  plan) printf "## Context\\n## Changes\\n## Acceptance criteria\\n## Invariants\\n- none — the stand-in exercises no domain type\\n" ;; '
        '  test) cat "$FIXTURE_TESTS" ;; '
        '  build) printf "## Changed\\n## Deviations from the plan\\n## Files\\n"; '
        '    for s in $(cat "$FIXTURE_GREEN" 2>/dev/null); do printf -- "- green/%s\\n" "$s"; done ;; '
        '  tidy) printf "## Moves\\n## Left alone\\n## Files\\n" ;; '
        '  judge) printf "## Verdict\\nverdict: pass\\n" ;; '
        '  document) printf "## Glossary\\n" ;; '
        'esac > ".dca-factory/runs/STORY-1/$f"; '
        # red until the build stage, as a real run is: the test gate must see them fail
        'case "$FACTORY_STAGE" in build|tidy|judge|document) '
        '  for s in $(cat "$FIXTURE_GREEN" 2>/dev/null); do mkdir -p green; : > "green/$s"; done ;; '
        'esac'
    )
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        # the stand-in turns the mapped tests green from the build stage onwards
        with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
            handle.write("")
        tests_path = os.path.join(root, "fixture-tests.md")
        with open(tests_path, "w", encoding="utf-8") as handle:
            handle.write(TESTS)
        os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
        greens = " ".join(re.sub(r"[./#]", "", s) for s in both_green)
        with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
            handle.write(greens + "\n")
        env = {"FACTORY_TOOL_CMD": stand_in, "FIXTURE_TESTS": shell_path(tests_path),
               "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env=env)
        stages = [line.split()[2] for line in output.splitlines() if line.startswith("── stage ")]
        check("runner: every stage runs, in order, in a real run",
              stages == ["plan", "test", "build", "tidy", "judge", "document"],
              f"stages that ran: {stages}; the run's last lines:\n"
              + "\n".join("            " + l for l in output.strip().splitlines()[-14:]))
        check("runner: the final line names the stages that ran",
              "ran through plan,test,build,tidy,judge,document." in output,
              [l for l in output.splitlines() if "ran through" in l])
        journal = os.path.join(root, ".dca-factory", "evidence", "STORY-1")
        kept = os.listdir(journal) if os.path.isdir(journal) else []     # absent when nothing ran
        journal_text = open(live_journal(os.path.join(journal, "journal.tsv")), encoding="utf-8").read() \
            if os.path.isfile(live_journal(os.path.join(journal, "journal.tsv"))) else ""
        check("runner: the journal records a start and an end per stage",
              len([l for l in journal_text.splitlines() if "\tstage-end\t" in l and "\treview:" not in l]) == 6)
        # WP-81: one reviewer per perspective before the judge, each its own window, each leaving its file
        names = [l.split("\t")[2] for l in journal_text.splitlines() if "\tstage-start\t" in l]
        reviews = [n for n in names if n.startswith("review:")]
        review_files = sorted(os.listdir(os.path.join(root, ".dca-factory", "runs", "STORY-1", "reviews"))) \
            if os.path.isdir(os.path.join(root, ".dca-factory", "runs", "STORY-1", "reviews")) else []
        check("reviews: three reviewers start before the judge, each a window of its own, each leaving reviews/<perspective>.md",
              sorted(reviews) == ["review:clean-code", "review:ddd", "review:hexagonal"]
              and names.index("judge") > max(names.index(r) for r in reviews)
              and review_files == ["clean-code.md", "ddd.md", "hexagonal.md"]
              and "reviews: ddd, hexagonal, clean-code" in output
              and len([l for l in journal_text.splitlines() if "\tusage\treview:" in l]) == 3,
              (names, review_files))
        check("runner: a tree snapshot is kept around every stage",
              len([f for f in kept if f.startswith("tree-")]) == 12)
        check("runner: every gate run is kept, not only a refusal",
              len([f for f in kept if f.startswith("gate-")]) >= 4)

    # 1b'. --shared-builder: plan to build in one process, gated by it and re-checked by the runner; the reviews read
    # the built change, then tidy continues the builder's session where the tool can resume it (WP-235). The stand-in
    # names its session as Claude's stream does and keeps the session it was asked to continue.
    builder_cmd = ('printf \'{"type":"system","subtype":"init","session_id":"s-%s"}\\n\' "$FACTORY_STAGE"; '
                   'if [ -n "${FACTORY_RESUME:-}" ]; then echo "$FACTORY_STAGE $FACTORY_RESUME" >> resumed.txt; fi; '
                   'if [ "$FACTORY_STAGE" = builder ]; then for s in plan test build; do '
                   'FACTORY_STAGE=$s sh -c "$FIXTURE_STAND_IN"; '
                   'if [ "$s" = test ] && [ -z "${FIXTURE_SKIP_TEST_GATE:-}" ]; then '
                   '"$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi; done; '
                   'else sh -c "$FIXTURE_STAND_IN"; fi')
    for _ in one_shard():
        def shared_run(skip_test_gate=False, dry=False, resumes=False, **project):
            with tmpdir() as root:
                build_project(root, **project)
                copy_scripts(runner, root)
                tests_path = os.path.join(root, "fixture-tests.md")
                with open(tests_path, "w", encoding="utf-8") as handle:
                    handle.write(TESTS)
                os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
                with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
                    handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
                env = {"FACTORY_TOOL_CMD": builder_cmd, "FIXTURE_STAND_IN": stand_in,
                       "FIXTURE_TESTS": shell_path(tests_path), "FIXTURE_PY": shell_path(sys.executable),
                       "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
                if skip_test_gate:
                    env["FIXTURE_SKIP_TEST_GATE"] = "1"
                if resumes:
                    env["FACTORY_TOOL_RESUMES"] = "on"
                args = ["run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in", "--shared-builder"] \
                    + (["--dry-run"] if dry else [])
                code, output = run_runner(runner, root, *args, env=env)
                journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
                starts = [l.split("\t")[2] for l in open(journal, encoding="utf-8").read().splitlines()
                          if "\tstage-start\t" in l and "\tstage-start\treview:" not in l] if os.path.isfile(journal) else []
                lines = lambda path: (open(path, encoding="utf-8").read().splitlines() if os.path.isfile(path) else [])
                events = [l.split("\t") for l in lines(journal)]
                extras = {"calls": lines(os.path.join(root, "build", "runner-calls.log")),
                          "suites": lines(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "suites.tsv")),
                          "resumed": lines(os.path.join(root, "resumed.txt")),
                          "order": [e[2] for e in events if len(e) > 2 and e[1] == "stage-start"],
                          "tidy": [l for l in lines(journal) if "\tstage-start\ttidy\t" in l]}
                return code, output, starts, story_delivered(root), extras
        code, output, starts, delivered, extras = shared_run()
        stage_lines = [l.split("  (")[0][3:] for l in output.splitlines() if l.startswith("── stage ")]
        order = extras["order"]
        check("shared builder: plan to build run as one process, the reviews read the change, then tidy, judge and "
              "document each in their own",
              code == 0 and starts == ["builder", "tidy", "judge", "document"] and delivered
              and stage_lines == ["stage plan+test+build", "stage tidy", "stage judge", "stage document"]
              and "ran through plan,test,build,tidy,judge,document." in output
              and [o for o in order if o.startswith("review:")] == order[1:4] and order[4:5] == ["tidy"],
              f"exit {code}; starts {starts}; {stage_lines}; order {order}; {output.strip().splitlines()[-3:]}")
        check("shared builder: the judge runs no review the reviewers before tidy wrote — three review processes, "
              "none after tidy",
              len([o for o in order if o.startswith("review:")]) == 3 and "tidy" in order
              and not any(o.startswith("review:") for o in order[order.index("tidy"):]), order)
        check("shared builder: a stand-in that cannot resume runs tidy fresh — the runner names why, no session passed",
              "── stage tidy  (tool: stand-in, fresh context — the tool cannot resume the builder's session)" in output
              and extras["resumed"] == [] and bool(extras["tidy"]) and "\tresumed=" not in extras["tidy"][0],
              ([l for l in output.splitlines() if l.startswith("── stage tidy")], extras["resumed"], extras["tidy"]))
        check("shared builder: the runner re-checks the build gate itself, and tidy's gate runs after tidy",
              "── gate build  (re-checked by the runner)" in output and "── gate tidy" in output,
              [l for l in output.splitlines() if l.startswith("── gate")])
        code, output, starts, delivered, extras = shared_run(resumes=True)
        check("shared builder: a tool that resumes continues the builder's own session for tidy — the session its "
              "stream named, journaled as `resumed=`, delivered",
              code == 0 and delivered and extras["resumed"] == ["tidy s-builder"]
              and "── stage tidy  (tool: stand-in, the builder's session resumed)" in output
              and bool(extras["tidy"]) and "\tresumed=s-builder" in extras["tidy"][0],
              (code, extras["resumed"], extras["tidy"], [l for l in output.splitlines() if l.startswith("── stage")]))
        # WP-79 A3: the runner's gates record their passing suite runs, and a gate on a recorded tree runs none. The
        # stand-in's own test gate (2 calls, one per command), the build re-check (2) and tidy's own gate after the
        # tidy stage changed the tree (2) are the only calls — the reviews between them run no suite.
        check("shared builder: each tree's suite runs once — the test gate, the build re-check, tidy's gate; a gate on "
              "a recorded tree reuses it",
              len(extras["calls"]) == 6 and "recorded at" in output and len(extras["suites"]) >= 2,
              f"calls {extras['calls']}; suites {len(extras['suites'])} row(s); "
              f"{[l for l in output.splitlines() if 'recorded at' in l][:2]}")
        code, output, starts, delivered, _extras = shared_run(skip_test_gate=True)
        check("shared builder: a process that never ran the test gate is caught — no red proof, no judge",
              code == 1 and "no red proof" in output and "judge" not in starts and not delivered,
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-2:]}")
        code, output, starts, delivered, _extras = shared_run(
            story=STORY.replace("status: approved\n", "status: approved\nkind: journey\n")
            .replace("depends_on: []", "depends_on: [STORY-0]"), green=both_green)
        stage_lines = [l.split("  (")[0][3:] for l in output.splitlines()
                       if l.startswith("── stage ") and "(skipped" not in l]
        check("shared builder: a journey shares plan and test, its test gate re-checked, and is delivered",
              code == 0 and stage_lines == ["stage plan+test", "stage judge", "stage document"] and delivered
              and "── gate test  (re-checked by the runner)" in output,
              f"exit {code}; {stage_lines}; {output.strip().splitlines()[-3:]}")
        code, output, starts, delivered, _extras = shared_run(story=ADOPTED, green=both_green)
        stage_lines = [l.split("  (")[0][3:] for l in output.splitlines()
                       if l.startswith("── stage ") and "(skipped" not in l]
        check("shared builder: an adopted story shares plan and test, then its judge and the adopt gate deliver it",
              code == 0 and stage_lines == ["stage plan+test", "stage judge"] and delivered,
              f"exit {code}; {stage_lines}; {output.strip().splitlines()[-3:]}")
        code, output, starts, delivered, _extras = shared_run(dry=True)
        check("shared builder: the dry run shows the one shared invocation and starts nothing",
              "stage plan+test+build  (tool: stand-in, one shared context)" in output and starts == [],
              [l for l in output.splitlines() if l.startswith("── stage")])

    # 1b''. --shared-verifier: judge and document in one process, the document gate re-checked by the runner
    verifier_cmd = ('if [ "$FACTORY_STAGE" = verifier ]; then '
                    'if [ -n "${FIXTURE_VERDICT:-}" ]; then mkdir -p .dca-factory/runs/STORY-1; '
                    'printf "## Verdict\\nverdict: %s\\n" "$FIXTURE_VERDICT" > .dca-factory/runs/STORY-1/judge.md; '
                    'else FACTORY_STAGE=judge sh -c "$FIXTURE_STAND_IN"; fi; '
                    'if grep -q "verdict: pass" .dca-factory/runs/STORY-1/judge.md && [ -z "${FIXTURE_NO_DOCUMENT:-}" ]; then '
                    '"$FIXTURE_PY" .agents/factory/factory-cli.py --document-skeleton STORY-1 >/dev/null; '
                    'FACTORY_STAGE=document sh -c "$FIXTURE_STAND_IN"; fi; '
                    'elif [ "$FACTORY_STAGE" = builder ]; then for s in plan test build tidy; do '
                    'FACTORY_STAGE=$s sh -c "$FIXTURE_STAND_IN"; '
                    'if [ "$s" = test ]; then "$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi; done; '
                    'else sh -c "$FIXTURE_STAND_IN"; fi')
    for _ in one_shard():
        def verifier_run(verdict="", dry=False, builder=False, no_document=False, **project):
            with tmpdir() as root:
                build_project(root, **project)
                copy_scripts(runner, root)
                tests_path = os.path.join(root, "fixture-tests.md")
                with open(tests_path, "w", encoding="utf-8") as handle:
                    handle.write(TESTS)
                os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
                with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
                    handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
                env = {"FACTORY_TOOL_CMD": verifier_cmd, "FIXTURE_STAND_IN": stand_in,
                       "FIXTURE_TESTS": shell_path(tests_path), "FIXTURE_PY": shell_path(sys.executable),
                       "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
                if verdict:
                    env["FIXTURE_VERDICT"] = verdict
                if no_document:
                    env["FIXTURE_NO_DOCUMENT"] = "1"
                args = ["run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in", "--shared-verifier"] \
                    + (["--shared-builder"] if builder else []) + (["--dry-run"] if dry else [])
                code, output = run_runner(runner, root, *args, env=env)
                journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
                starts = [l.split("\t")[2] for l in open(journal, encoding="utf-8").read().splitlines()
                          if "\tstage-start\t" in l and "\tstage-start\treview:" not in l] if os.path.isfile(journal) else []
                document = os.path.join(root, ".dca-factory", "runs", "STORY-1", "document.md")
                paths = ""
                if os.path.isfile(document):
                    paths = open(document, encoding="utf-8").read()
                return code, output, starts, story_delivered(root), paths
        code, output, starts, delivered, paths = verifier_run()
        stage_lines = [l.split("  (")[0][3:] for l in output.splitlines() if l.startswith("── stage ")]
        check("shared verifier: plan to tidy each in their own process, then judge and document as one",
              code == 0 and starts == ["plan", "test", "build", "tidy", "verifier"] and delivered
              and stage_lines == ["stage plan", "stage test", "stage build", "stage tidy", "stage judge+document"]
              and "ran through plan,test,build,tidy,judge,document." in output,
              f"exit {code}; starts {starts}; {stage_lines}; {output.strip().splitlines()[-3:]}")
        check("shared verifier: the runner re-checks the document gate itself",
              "── gate document  (re-checked by the runner)" in output, [l for l in output.splitlines() if l.startswith("── gate")])
        code, output, starts, delivered, paths = verifier_run(no_document=True)
        check("shared verifier: a session that ends after judging leaves the document stage to its own process, once — "
              "the story is delivered, the judge not run again (RUN-WINDOW-3)",
              code == 0 and delivered and starts.count("verifier") == 1 and starts[-1] == "document"
              and "the document stage runs once on its own" in output,
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-4:]}")
        code, output, starts, delivered, paths = verifier_run(verdict="changes-requested")
        check("shared verifier: a judge that asks for changes goes back to the build stage, and no document is written",
              code == 1 and not delivered and starts.count("verifier") == 3 and starts.count("build") == 3
              and "three rounds did not converge" in output and not paths,
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-2:]}")
        code, output, starts, delivered, paths = verifier_run(builder=True)
        stage_lines = [l.split("  (")[0][3:] for l in output.splitlines() if l.startswith("── stage ")]
        check("shared verifier: with the shared builder a story's builder and its tidy build, one process checks — "
              "never one with the builder",
              code == 0 and starts == ["builder", "tidy", "verifier"] and delivered
              and stage_lines == ["stage plan+test+build", "stage tidy", "stage judge+document"],
              f"exit {code}; starts {starts}; {stage_lines}")
        code, output, starts, delivered, paths = verifier_run(story=ADOPTED, green=both_green)
        stage_lines = [l.split("  (")[0][3:] for l in output.splitlines()
                       if l.startswith("── stage ") and "(skipped" not in l]
        check("shared verifier: an adopted story's verifier is the judge alone, then the adopt gate delivers it",
              code == 0 and stage_lines == ["stage plan", "stage test", "stage judge"] and delivered,
              f"exit {code}; {stage_lines}; {output.strip().splitlines()[-3:]}")
        code, output, starts, delivered, paths = verifier_run(dry=True)
        check("shared verifier: the dry run shows the one shared invocation and starts nothing",
              "stage judge+document  (tool: stand-in, one shared context)" in output and starts == []
              and "--document-skeleton STORY-1" in output,
              [l for l in output.splitlines() if l.startswith("── stage")])

    # 1b-back. a judge that sends the story back for a test defect: the run goes to the test stage, not the build
    back_judge = ('if [ "$FACTORY_STAGE" = judge ] || [ "$FACTORY_STAGE" = verifier ]; then '
                  'if [ ! -f judged-once ]; then : > judged-once; mkdir -p .dca-factory/runs/STORY-1; '
                  'printf "## Verdict\\nverdict: changes-requested\\nback: test\\n" > .dca-factory/runs/STORY-1/judge.md; '
                  'else was=$FACTORY_STAGE; FACTORY_STAGE=judge sh -c "$FIXTURE_STAND_IN"; '
                  'if [ "$was" = verifier ]; then FACTORY_STAGE=document sh -c "$FIXTURE_STAND_IN"; fi; fi; '
                  'else if [ "$FACTORY_STAGE" = test ]; then printf "%s\\n" "$FACTORY_PROMPT" >> prompts.txt; fi; '
                  'sh -c "$FIXTURE_STAND_IN"; fi')
    for _ in one_shard():
        jumps = []                              # the runner's own `jump` lines of the last run (WP-194)

        def back_run(verifier=False):
            with tmpdir() as root:
                build_project(root)
                copy_scripts(runner, root)
                tests_path = os.path.join(root, "fixture-tests.md")
                with open(tests_path, "w", encoding="utf-8") as handle:
                    handle.write(TESTS)
                os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
                with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
                    handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
                env = {"FACTORY_TOOL_CMD": back_judge, "FIXTURE_STAND_IN": stand_in,
                       "FIXTURE_TESTS": shell_path(tests_path), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
                args = ["run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in"] + (["--shared-verifier"] if verifier else [])
                code, output = run_runner(runner, root, *args, env=env)
                journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
                starts = [l.split("\t")[2] for l in open(journal, encoding="utf-8").read().splitlines()
                          if "\tstage-start\t" in l and "\tstage-start\treview:" not in l] if os.path.isfile(journal) else []
                prompts_file = os.path.join(root, "prompts.txt")
                prompts = open(prompts_file, encoding="utf-8").read() if os.path.isfile(prompts_file) else ""
                jumps[:] = ["\t".join(l.split("\t")[1:5]) for l in open(journal, encoding="utf-8").read().splitlines()
                            if "\tjump\t" in l or "\trestart\t" in l] if os.path.isfile(journal) else []
                return code, output, starts, story_delivered(root), prompts
        code, output, starts, delivered, prompts = back_run()
        check("judge sent back: `back: test` runs the test stage again, then build, tidy and the judge — the story is delivered",
              code == 0 and delivered and starts == ["plan", "test", "build", "tidy", "judge", "test", "build", "tidy", "judge", "document"]
              and "goes back to the test stage" in output,
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-3:]}")
        check("judge sent back: the runner keeps the way back in the journal — `jump test from=judge rule=RUN-VERDICT-1`",
              jumps == ["jump\ttest\tfrom=judge\trule=RUN-VERDICT-1"], jumps)
        second = prompts.strip().splitlines()[-1] if prompts.strip() else ""
        test_skill = told_text(runner, "test")
        check("judge sent back: the test stage runs again on its brief, which says to fix the judge's confirmed defects",
              len(prompts.strip().splitlines()) >= 2 and "Carry out the test stage" in second
              and "`judge.md` says `verdict: changes-requested`: fix exactly this stage's confirmed defects" in test_skill, second[-240:] or "no test prompt recorded")
        code, output, starts, delivered, prompts = back_run(verifier=True)
        check("judge sent back: the shared verifier's `back: test` goes to the test stage as well",
              code == 0 and delivered and starts == ["plan", "test", "build", "tidy", "verifier", "test", "build", "tidy", "verifier"],
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-3:]}")

    # #139: a stage sent back that changes nothing still holds for this pass — the shared builder's window marks a file
    # it left as it was only for the stages it carried, and only where an earlier stage's file is newer; a plan the
    # window did not run is no `same` write after the tests (WP-111)
    back_shared = ('if [ "$FACTORY_STAGE" = verifier ]; then '
                   'if [ ! -f judged-once ]; then : > judged-once; '
                   'printf "## Verdict\\nverdict: changes-requested\\nback: test\\n" > .dca-factory/runs/STORY-1/judge.md; '
                   'else FACTORY_STAGE=judge sh -c "$FIXTURE_STAND_IN"; '
                   '"$FIXTURE_PY" .agents/factory/factory-cli.py --document-skeleton STORY-1 >/dev/null; '
                   'FACTORY_STAGE=document sh -c "$FIXTURE_STAND_IN"; fi; '
                   'elif [ "$FACTORY_STAGE" = builder ]; then '
                   'for s in plan test build tidy; do case "$FACTORY_PROMPT" in *"brief/$s.md"*) '
                   'if [ "$s" = test ] && [ -f judged-once ]; then '
                   '  if [ -n "${FIXTURE_REWRITE:-}" ]; then printf "\\n" >> .dca-factory/runs/STORY-1/tests.md; '
                   '  "$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi; '
                   'else FACTORY_STAGE=$s sh -c "$FIXTURE_STAND_IN"; '
                   '  if [ "$s" = test ]; then "$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi; fi; '
                   'if [ "$s" = build ] && [ -f judged-once ]; then printf "\\nround 2\\n" >> .dca-factory/runs/STORY-1/build.md; fi ;; '
                   'esac; done; '
                   'else sh -c "$FIXTURE_STAND_IN"; fi')
    for rewrite in ("", "1"):
        for root in throwaway():
            build_project(root)
            copy_scripts(runner, root)
            tests_path = os.path.join(root, "fixture-tests.md")
            with open(tests_path, "w", encoding="utf-8") as handle:
                handle.write(TESTS)
            os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
            with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
                handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
            env = {"FACTORY_TOOL_CMD": back_shared, "FIXTURE_STAND_IN": stand_in, "FIXTURE_PY": shell_path(sys.executable),
                   "FIXTURE_TESTS": shell_path(tests_path), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt")),
                   "FIXTURE_REWRITE": rewrite}
            code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                      "--shared-builder", "--shared-verifier", env=env)
            journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
            lines = open(journal, encoding="utf-8").read().splitlines() if os.path.isfile(journal) else []
            starts = [l.split("\t")[2] for l in lines if "\tstage-start\t" in l and "\tstage-start\treview:" not in l]
            stray = [l for l in lines if "\twrote\tplan.md\t" in l and "same=1" in l]
            check("story-pass: a test stage sent back by the judge that "
                  + ("rewrites its file" if rewrite else "changes nothing")
                  + " holds for this pass — no `same` mark for a plan the window did not run, delivered",
                  code == 0 and story_delivered(root) and not stray
                  and starts == ["builder", "tidy", "verifier", "builder", "tidy", "verifier"] and "gate 'document' refused" not in output,
                  f"exit {code}; starts {starts}; stray {stray}; {output.strip().splitlines()[-4:]}")

    # #143: a run stopped by a signal closes its stage window, so a person may change the story before the next run —
    # TERM to the runner alone (the stage ends, nothing more starts) and INT to the whole group (Ctrl-C) (WP-111)
    signalled = ('if [ ! -f stopped-once ]; then : > stopped-once; : > started; sleep 3; exit 0; fi; ' + verifier_cmd)
    for how in (("SIGTERM", False, ""), ("SIGTERM", False, "--shared-builder"), ("SIGINT", True, "")) \
            if os.name != "nt" else ():
        for root in throwaway():
            build_project(root)
            copy_scripts(runner, root)
            tests_path = os.path.join(root, "fixture-tests.md")
            with open(tests_path, "w", encoding="utf-8") as handle:
                handle.write(TESTS)
            os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
            with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
                handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
            env = {"FACTORY_TOOL_CMD": signalled, "FIXTURE_STAND_IN": stand_in, "FIXTURE_TESTS": shell_path(tests_path),
                   "FIXTURE_PY": shell_path(sys.executable), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
            process = subprocess.Popen([BASH, runner, "run", "--story", "STORY-1", "--from", "plan", "--tool",
                                        "stand-in", *([how[2]] if how[2] else [])], cwd=root, env=dict(os.environ, **briefed(env)), stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, start_new_session=True)
            deadline = time.time() + 30
            while not os.path.isfile(os.path.join(root, "started")) and time.time() < deadline:
                time.sleep(0.1)
            sig, group = getattr(signal, how[0]), how[1]
            if group:
                os.killpg(process.pid, sig)
            else:
                process.send_signal(sig)
            first, _ = process.communicate(timeout=60)
            first = first.decode("utf-8", errors="replace")
            left = os.path.isfile(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".owned-digest"))
            story_path = os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md")
            with open(story_path, "a", encoding="utf-8") as handle:
                handle.write("\nA sentence the person added between the two runs.\n")
            code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                      env=env)
            check(f"signal: a run stopped by {how[0]}" + (" to its group" if group else " to the runner")
                  + (" in a shared builder" if how[2] else "")
                  + " closes its stage window"
                  + " — the story changed before `--from plan` runs, and the plan gate passes",
                  process.returncode in (130, 143) and not left and code == 0 and story_delivered(root)
                  and "changed while this stage runs" not in output,
                  f"first exit {process.returncode}, digest left {left}; {first.strip().splitlines()[-2:]}; "
                  f"exit {code}; {output.strip().splitlines()[-3:]}")
    # a window a killed run left open (no handler ran): `--from` names where the story starts and closes it
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        tests_path = os.path.join(root, "fixture-tests.md")
        with open(tests_path, "w", encoding="utf-8") as handle:
            handle.write(TESTS)
        os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
        with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
            handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
        write_file(root, ".dca-factory/evidence/STORY-1/.owned-digest", "0" * 64 + "  story.md\n")
        env = {"FACTORY_TOOL_CMD": verifier_cmd, "FIXTURE_STAND_IN": stand_in, "FIXTURE_TESTS": shell_path(tests_path),
               "FIXTURE_PY": shell_path(sys.executable), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                  env=env)
        check("signal: a window a killed run left open is closed by `--from` — the plan gate passes, the story is delivered",
              code == 0 and story_delivered(root) and "closes the stage window an earlier run" in output
              and "changed while this stage runs" not in output, f"exit {code}; {output.strip().splitlines()[-3:]}")

    # a story resumed `--from plan` with the plan an earlier pass left, which today's plan gate refuses: the gate
    # before the plan stage does not check the hand-over the stage is about to write anew (WP-235)
    for shared in ("", "--shared-builder"):
        for root in throwaway():
            build_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md",
                                                INVARIANT_PLAN.split("## Invariants")[0]),))
            copy_scripts(runner, root)
            tests_path = os.path.join(root, "fixture-tests.md")
            with open(tests_path, "w", encoding="utf-8") as handle:
                handle.write(TESTS)
            os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
            with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
                handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
            env = {"FACTORY_TOOL_CMD": verifier_cmd, "FIXTURE_STAND_IN": stand_in, "FIXTURE_TESTS": shell_path(tests_path),
                   "FIXTURE_PY": shell_path(sys.executable), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
            code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                      *([shared] if shared else []), env=briefed(env))
            check("resume: an old plan.md the plan gate would refuse is not checked before the plan stage runs again"
                  + (" (shared builder)" if shared else ""),
                  code == 0 and story_delivered(root) and "refused the story" not in output,
                  f"exit {code}; {output.strip().splitlines()[-4:]}")

    # 1b-recheck. the runner's re-check of a shared builder refuses: a round with the gate's report, not a stop
    recheck_cmd = ('if [ "$FACTORY_STAGE" = builder ]; then '
                   'printf "%s\\n" "$FACTORY_PROMPT" >> \"$FIXTURE_HOME/builder-prompts.txt\"; '
                   'for s in plan test build tidy; do case "$FACTORY_PROMPT" in *"brief/$s.md"*) '
                   'FACTORY_STAGE=$s sh -c "$FIXTURE_STAND_IN"; '
                   'if [ "$s" = test ]; then "$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi ;; esac; done; '
                   # the first pass hands over a build.md on a brief it was not given — refused; the round writes it
                   # again (a file it left unlisted the gate lists itself)
                   'if [ ! -f \"$FIXTURE_HOME/built-once\" ]; then : > \"$FIXTURE_HOME/built-once\"; mkdir -p src/main; echo "class Stray {}" > src/main/Stray.java; '
                   'printf "brief: 000000000000\\n\\n## Changed\\n" > .dca-factory/runs/STORY-1/build.md; fi; '
                   'else sh -c "$FIXTURE_STAND_IN"; fi')
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        in_git(root)
        tests_path = os.path.join(root, "fixture-tests.md")
        with open(tests_path, "w", encoding="utf-8") as handle:
            handle.write(TESTS)
        os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
        with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
            handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
        write_file(root, ".gitignore", "build/\nbuilder-prompts.txt\nbuilt-once\n")   # test reports; the fixture's own notes
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.name=v", "-c", "user.email=v@v", "commit", "-qm", "base"], cwd=root, capture_output=True)
        # the stage runs in the story's worktree: the fixture keeps its own notes in the project, by its path
        env = {"FACTORY_TOOL_CMD": recheck_cmd, "FIXTURE_STAND_IN": stand_in, "FIXTURE_PY": shell_path(sys.executable),
               "FIXTURE_HOME": shell_path(root),
               "FIXTURE_TESTS": shell_path(tests_path), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                  "--shared-builder", env=env)
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
        starts = [l.split("\t")[2] for l in open(journal, encoding="utf-8").read().splitlines()
                  if "\tstage-start\t" in l and "\tstage-start\treview:" not in l] if os.path.isfile(journal) else []
        prompts = open(os.path.join(root, "builder-prompts.txt"), encoding="utf-8").read().strip().splitlines() \
            if os.path.isfile(os.path.join(root, "builder-prompts.txt")) else []
        check("shared builder: a refused re-check is a round — the builder runs again from that stage with the gate's "
              "report, and the story is delivered",
              code == 0 and story_delivered(root) and starts[:2] == ["builder", "builder"]
              and len(prompts) == 2 and ".gate-build.txt" in prompts[1] and "brief/plan.md" not in prompts[1]
              and output.count("── gate build  (re-checked by the runner)") == 2
              and output.count("ran through") == 1,
              f"exit {code}; starts {starts}; prompts {[p[-120:] for p in prompts]}; {output.strip().splitlines()[-4:]}")
        # in a story's worktree too: an absolute path is a command the stage's allow-list does not grant
        named = sorted(set(re.findall(r"`\S+ (\S*(?:factory-cli|story-gate)\.py)", " ".join(prompts))))
        check("prompt: the shared builder names the cli and the gate by the path the allow-list grants, never absolutely",
              bool(named) and all(path.startswith(".agents/factory/") for path in named), named)
        common = told_text(runner)
        check("prompt: a stage is asked for independent calls in one turn and for plain commands the allow-list covers "
              "— by what every stage is told, which its prompt names",
              bool(prompts) and "brief/every-stage.md" in prompts[0]
              and "into one turn" in common and "One plain command per call" in common,
              [p[-400:] for p in prompts[:1]])

    # 1b-api. the catalog nodes the profile names (`knowledge.read`) are in the prompt as paths; without the key the
    # prompt names none and says nothing about a method's API
    for read, expected in (("guide/language-mappings/building-blocks.md", True), (None, False)):
        for root in throwaway():
            build_project(root, profile=PROFILE + "knowledge: dca-knowledge\n"
                          + (f"knowledge.read: {read}\n" if read else ""))
            copy_scripts(runner, root)
            write_file(root, ".claude/skills/dca-knowledge/catalog/index.md", "# catalog\n")
            write_file(root, ".claude/skills/dca-knowledge/catalog/guide/language-mappings/building-blocks.md", "# markers\n")
            in_git(root)
            run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                       env={"FACTORY_TOOL_CMD": 'printf "%s\\n" "$FACTORY_PROMPT" >> api-prompts.txt; exit 1'})
            said = open(os.path.join(root, "api-prompts.txt"), encoding="utf-8").read() \
                if os.path.isfile(os.path.join(root, "api-prompts.txt")) else ""
            named = "read once: .claude/skills/dca-knowledge/catalog/guide/language-mappings/building-blocks.md" in said
            check("prompt: the catalog nodes `knowledge.read` names are in the stage prompt as paths" if expected else
                  "prompt: without `knowledge.read` the prompt names no node and no method's API",
                  bool(said) and named == expected and "building blocks" not in said, said[-500:])

    # 1b-buildback. the build stage finds a defect in a test's own code (not in what it asserts): it writes
    # `back: test`, and the round goes to the test stage — no human asked, the break proves the repair
    buildback_cmd = ('if [ "$FACTORY_STAGE" = build ] && [ ! -f sent-back ]; then : > sent-back; '
                     'sh -c "$FIXTURE_STAND_IN"; printf "\\n## Back to the test stage\\nback: test\\n'
                     'The page object cannot match any entry; what the test asserts is unchanged.\\n" >> .dca-factory/runs/STORY-1/build.md; '
                     'elif [ "$FACTORY_STAGE" = builder ]; then '
                     'for s in plan test build tidy; do case "$FACTORY_PROMPT" in *"brief/$s.md"*) '
                     'FACTORY_STAGE=$s sh -c "$FIXTURE_STAND_IN"; '
                     'if [ "$s" = test ]; then "$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi ;; esac; done; '
                     'if [ ! -f sent-back ]; then : > sent-back; printf "\\nback: test\\n" >> .dca-factory/runs/STORY-1/build.md; fi; '
                     'else if [ "$FACTORY_STAGE" = test ]; then printf "%s\\n" "$FACTORY_PROMPT" >> test-prompts.txt; fi; '
                     'sh -c "$FIXTURE_STAND_IN"; fi')
    for _ in one_shard():
        back_lines = []                         # the runner's own `jump` lines of the last run (WP-194)

        def buildback_run(shared=False, cmd=None):
            with tmpdir() as root:
                build_project(root)
                copy_scripts(runner, root)
                tests_path = os.path.join(root, "fixture-tests.md")
                with open(tests_path, "w", encoding="utf-8") as handle:
                    handle.write(TESTS)
                os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
                with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
                    handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
                env = {"FACTORY_TOOL_CMD": cmd or buildback_cmd, "FIXTURE_STAND_IN": stand_in, "FIXTURE_PY": shell_path(sys.executable),
                       "FIXTURE_TESTS": shell_path(tests_path), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
                args = ["run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in"] + (["--shared-builder"] if shared else [])
                code, output = run_runner(runner, root, *args, env=env)
                journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
                starts = [l.split("\t")[2] for l in open(journal, encoding="utf-8").read().splitlines()
                          if "\tstage-start\t" in l and "\tstage-start\treview:" not in l] if os.path.isfile(journal) else []
                prompts_file = os.path.join(root, "test-prompts.txt")
                prompts = open(prompts_file, encoding="utf-8").read().strip().splitlines() if os.path.isfile(prompts_file) else []
                back_lines[:] = ["\t".join(l.split("\t")[1:5]) for l in open(journal, encoding="utf-8").read().splitlines()
                                 if "\tjump\t" in l] if os.path.isfile(journal) else []
                asked = os.path.isdir(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions"))
                return code, output, starts, story_delivered(root), prompts, asked
        code, output, starts, delivered, prompts, asked = buildback_run()
        check("build sent back: `back: test` in build.md runs the test stage again, then the build — no human asked, "
              "the story is delivered",
              code == 0 and delivered and not asked
              and starts == ["plan", "test", "build", "test", "build", "tidy", "judge", "document"]
              and "goes back to the test stage" in output,
              f"exit {code}; starts {starts}; asked {asked}; {output.strip().splitlines()[-3:]}")
        check("build sent back: the runner keeps the way back in the journal — `jump test from=build rule=RUN-BACK-1`",
              back_lines == ["jump\ttest\tfrom=build\trule=RUN-BACK-1"], back_lines)
        common = told_text(runner)
        check("build sent back: the second test prompt names build.md, and what every stage is told says not to change "
              "what the test asserts",
              len(prompts) == 2 and "The build stage sent the story back: " in prompts[1] and "build.md" in prompts[1]
              and "brief/every-stage.md" in prompts[1]
              and "*The build stage sent the story back*: `build.md` names a defect in a test's own code — the test "
                  "stage repairs exactly that, without changing what it asserts" in common,
              prompts[-1][-260:] if prompts else "no test prompt recorded")
        code, output, starts, delivered, prompts, asked = buildback_run(shared=True)
        check("build sent back: a shared builder's `back: test` is a round from the test stage as well",
              code == 0 and delivered and not asked and starts[:2] == ["builder", "builder"]
              and "goes back to the test stage" in output,
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-3:]}")
        # 0.55.1: the shared builder went back to the test stage in its own session, repaired the test and built again
        # — build.md still carries the finding's `back: test`; its test gate ran after its build gate. That round
        # converged; sending the story back again would find nothing to do, three times, and end in needs-human (bench
        # 2026-10-01).
        resolved_cmd = ('if [ "$FACTORY_STAGE" = builder ]; then '
                        'for s in plan test build; do case "$FACTORY_PROMPT" in *"brief/$s.md"*) '
                        'FACTORY_STAGE=$s sh -c "$FIXTURE_STAND_IN"; '
                        'if [ "$s" = test ]; then "$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi; '
                        'if [ "$s" = build ]; then printf "\\n## Back to the test stage\\nback: test\\n" >> .dca-factory/runs/STORY-1/build.md; '
                        '"$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage build >/dev/null; '
                        '"$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; '
                        '"$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage build >/dev/null; fi ;; '
                        'esac; done; '
                        'else sh -c "$FIXTURE_STAND_IN"; fi')
        code, output, starts, delivered, prompts, asked = buildback_run(shared=True, cmd=resolved_cmd)
        check("build sent back: a `back: test` the shared session repaired itself — its test gate after its build gate "
              "— is no round: one builder, delivered",
              code == 0 and delivered and not asked and starts.count("builder") == 1
              and "goes back to the test stage" not in output,
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-3:]}")

    # 0.57.1: the shared verifier rewrote tests.md after the build gate passed — the document gate's `story-pass`
    # refuses over an earlier pass's build.md, and the round runs on from the build, not the document stage alone,
    # which cannot fix it and ends in needs-human (bench 2026-10-02)
    stale_cmd = ('if [ "$FACTORY_STAGE" = verifier ]; then FACTORY_STAGE=judge sh -c "$FIXTURE_STAND_IN"; '
                 '"$FIXTURE_PY" .agents/factory/factory-cli.py --document-skeleton STORY-1 >/dev/null; '
                 'FACTORY_STAGE=document sh -c "$FIXTURE_STAND_IN"; '
                 'if [ ! -f touched ]; then : > touched; printf "\\n" >> .dca-factory/runs/STORY-1/tests.md; fi; '
                 'elif [ "$FACTORY_STAGE" = builder ]; then '
                 'for s in plan test build tidy; do case "$FACTORY_PROMPT" in *"brief/$s.md"*) '
                 'FACTORY_STAGE=$s sh -c "$FIXTURE_STAND_IN"; '
                 'if [ "$s" = test ]; then "$FIXTURE_PY" .agents/factory/story-gate.py --story STORY-1 --stage test >/dev/null; fi ;; '
                 'esac; done; '
                 'else sh -c "$FIXTURE_STAND_IN"; fi')
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        tests_path = os.path.join(root, "fixture-tests.md")
        with open(tests_path, "w", encoding="utf-8") as handle:
            handle.write(TESTS)
        os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
        with open(os.path.join(root, "greens.txt"), "w", encoding="utf-8") as handle:
            handle.write(" ".join(re.sub(r"[./#]", "", s) for s in both_green) + "\n")
        env = {"FACTORY_TOOL_CMD": stale_cmd, "FIXTURE_STAND_IN": stand_in, "FIXTURE_PY": shell_path(sys.executable),
               "FIXTURE_TESTS": shell_path(tests_path), "FIXTURE_GREEN": shell_path(os.path.join(root, "greens.txt"))}
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                  "--shared-builder", "--shared-verifier", env=env)
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
        starts = [l.split("\t")[2] for l in open(journal, encoding="utf-8").read().splitlines()
                  if "\tstage-start\t" in l and "\tstage-start\treview:" not in l] if os.path.isfile(journal) else []
        check("story-pass: a document gate refused over an earlier pass's build runs on from the build — "
              "builder, tidy, verifier, twice, delivered",
              code == 0 and story_delivered(root) and starts == ["builder", "tidy", "verifier", "builder", "tidy", "verifier"]
              and "runs stage 'build' again" in output,
              f"exit {code}; starts {starts}; {output.strip().splitlines()[-4:]}")

    # 1c. a stage that writes no file stops the run, and says which file was missing
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": "true"})
        check("runner: a stage that produced no file stops the run",
              code != 0 and "produced no .dca-factory/runs/STORY-1/plan.md" in output,
              output.strip().splitlines()[-1] if output.strip() else "no output")

    # 1c'. WP-169: the runner gives each stage its brief — what every stage is told once, the stage's own beside it with
    # the digest its hand-over names; a hand-over that names no brief is refused at the next gate (GATE-BRIEF)
    for root in throwaway():
        build_project(root, extra_sources=(("tests.fixture", TESTS),))
        copy_scripts(runner, root)
        unnamed = ('mkdir -p .dca-factory/runs/STORY-1; if [ "$FACTORY_STAGE" = plan ]; then '
                   'printf "# Plan\\n## Context\\n## Changes\\n## Acceptance criteria\\n" > .dca-factory/runs/STORY-1/plan.md; '
                   'else cp tests.fixture .dca-factory/runs/STORY-1/tests.md; fi')
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": unnamed, "FIXTURE_NO_BRIEF": "1"})
        folder = os.path.join(root, ".dca-factory", "evidence", "STORY-1", "brief")
        own = open(os.path.join(folder, "test.md"), encoding="utf-8").read() \
            if os.path.isfile(os.path.join(folder, "test.md")) else ""
        digest = open(os.path.join(folder, "plan.digest"), encoding="utf-8").read().strip() \
            if os.path.isfile(os.path.join(folder, "plan.digest")) else ""
        check("brief: each stage's brief lies in the story's evidence folder — what every stage is told once, the "
              "stage's own beside it naming that file and the line its hand-over begins with",
              os.path.isfile(os.path.join(folder, "every-stage.md")) and own.startswith("# The test stage — a story")
              and "brief/every-stage.md" in own and "`brief: " in own and bool(digest)
              and RULES_TOLD_PROBE not in own,
              sorted(os.listdir(folder)) if os.path.isdir(folder) else "no brief folder")
        check("brief: a hand-over that names no brief is refused at the gate after it — the plan's at the test gate",
              code != 0 and "gate:fail brief" in output and "plan.md names no brief" in output
              and f"`brief: {digest}`" in output and "refused (GATE-BRIEF)" in output,
              [l for l in output.splitlines() if "brief" in l][:3])

    # 0.219.0: the skeleton the pipeline writes begins with the line naming the brief — written by the runner before
    # the brief, it is stamped when the brief is — so a stage that fills the skeleton in names the brief it was given
    for root in throwaway():
        build_project(root, extra_sources=(("tests.fixture", TESTS),))
        copy_scripts(runner, root)
        filled = ('mkdir -p .dca-factory/runs/STORY-1; if [ "$FACTORY_STAGE" = plan ]; then '
                  'printf "filled in\\n" >> .dca-factory/runs/STORY-1/plan.md; '
                  'else cp tests.fixture .dca-factory/runs/STORY-1/tests.md; fi')
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": filled, "FIXTURE_NO_BRIEF": "1"})
        digest = read_or_empty(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "brief", "plan.digest")).strip()
        plan = read_or_empty(os.path.join(root, ".dca-factory", "runs", "STORY-1", "plan.md"))
        check("brief: a skeleton the stage filled in begins with the brief the stage was given, and its gate holds it",
              bool(digest) and plan.startswith(f"brief: {digest}\n\n# Plan") and "plan.md names no brief" not in output
              and "tests.md names no brief" in output,
              [plan[:80]] + [l for l in output.splitlines() if "brief" in l][:3])

    # the line each hand-over begins with stands in the prompt itself, not only at the end of its brief: a session
    # that works two stages reads the second brief less carefully, and its hand-over came without the line
    for root in throwaway():
        build_project(root, extra_sources=(("tests.fixture", TESTS),))
        copy_scripts(runner, root)
        keep = ('mkdir -p .dca-factory/runs/STORY-1; printf "%s\\n" "$FACTORY_PROMPT" >> prompts.log; '
                'if [ "$FACTORY_STAGE" = plan ]; then '
                'printf "# Plan\\n## Context\\n## Changes\\n## Acceptance criteria\\n" > .dca-factory/runs/STORY-1/plan.md; '
                'else cp tests.fixture .dca-factory/runs/STORY-1/tests.md; fi')
        run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                   env={"FACTORY_TOOL_CMD": keep, "FIXTURE_NO_BRIEF": "1"})
        digest = read_or_empty(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "brief", "plan.digest")).strip()
        prompts = read_or_empty(os.path.join(root, "prompts.log"))
        check("brief: the prompt names the line the stage's hand-over begins with",
              bool(digest) and f"plan `brief: {digest}`" in prompts, prompts[:600])

    # what the test stage changed after it listed its files — a compile stub in a production file — the runner adds to
    # its `## Files` before the gate: the list is the factory's to know
    for root in throwaway():
        build_project(root, extra_sources=(("tests.fixture", TESTS + "\n## Files\n"),))
        copy_scripts(runner, root)
        for command in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        stub = ('mkdir -p .dca-factory/runs/STORY-1; if [ "$FACTORY_STAGE" = plan ]; then '
                'printf "# Plan\\n## Context\\n## Changes\\n## Acceptance criteria\\n" > .dca-factory/runs/STORY-1/plan.md; '
                'else cp tests.fixture .dca-factory/runs/STORY-1/tests.md; mkdir -p src; echo stub > src/stub.txt; fi')
        run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                   "--separate-stages", "--max-stages", "2", env={"FACTORY_TOOL_CMD": stub})
        listed = read_or_empty(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"))
        check("files: a file the test stage changed but did not list is added to its `## Files` before the gate",
              "- `src/stub.txt`" in listed, listed[-400:])

    # 1d. a stage that escalates stops the run
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        escalating = ('mkdir -p .dca-factory/runs/STORY-1; printf "## Context\\n## Changes\\n'
                      '## Acceptance criteria\\n## needs-human\\nSomeone must decide.\\n" '
                      '> .dca-factory/runs/STORY-1/plan.md')
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": escalating})
        stages = [line.split()[2] for line in output.splitlines() if line.startswith("── stage ")]
        check("runner: a stage that ends with needs-human stops the run",
              code != 0 and stages == ["plan"] and "needs-human" in output,
              f"stages that ran: {stages}, exit {code}")

    # 1d1. a bare needs-human heading from the template is not an escalation
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        bare = ('mkdir -p .dca-factory/runs/STORY-1; printf "## Context\\n## Changes\\n'
                '## Acceptance criteria\\n## needs-human\\n(none)\\n" > .dca-factory/runs/STORY-1/plan.md')
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": bare})
        stages = [line.split()[2] for line in output.splitlines() if line.startswith("── stage ")]
        check("runner: an empty needs-human heading does not stop the run",
              stages[:2] == ["plan", "test"] and "ends with a needs-human section" not in output,
              f"stages that ran: {stages}")
        bare = bare.replace("(none)", "None.")
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "plan", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": bare})
        stages = [line.split()[2] for line in output.splitlines() if line.startswith("── stage ")]
        check("runner: a needs-human heading that says `None.` does not stop the run",
              stages[:2] == ["plan", "test"] and "ends with a needs-human section" not in output,
              f"stages that ran: {stages}")

    # 1d3. `run --story` without --from starts where the story's files say, never at plan by default
    def gated(root):
        copy_scripts(runner, root)
        return root

    for root in throwaway():
        gated(build_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n"),)))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        order = [line.strip()[3:].split("  (")[0].strip() for line in output.splitlines() if line.startswith("── ")]
        check("runner: without --from a story with plan and tests written resumes at build, not at plan",
              code == 0 and order[:1] == ["stage build"] and "starts at build" in output, f"got {order}")
    for root in throwaway():
        gated(build_project(root, document="# Document\n", story=delivered_story(STORY)))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": "false"})
        check("runner: a delivered story runs nothing without --from, and says so",
              code == 0 and "is delivered" in output and "── " not in output, output[-300:])
    for root in throwaway():
        gated(build_project(root, story=STORY.replace("depends_on: []", "depends_on: [STORY-0]")))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": "false"})
        check("runner: a story whose dependency is not delivered does not run without --from, and names --from",
              code == 1 and "blocked" in output and "--from" in output and "── " not in output, output[-300:])
    # 1d3'. a --from that names no stage runs nothing and keeps the count
    for root in throwaway():
        gated(build_project(root, rounds=2))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "Build", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": "echo INVOKED"})
        rounds = open(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".rounds"), encoding="utf-8").read().strip() \
            if os.path.isfile(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".rounds")) else "gone"
        check("runner: an unknown --from stage is refused (exit 2), invokes nothing and keeps the rounds",
              code == 2 and "INVOKED" not in output and rounds == "2", f"exit {code}; rounds {rounds}")
    # a task runs no test stage: a --from test is refused for it, never run
    for root in throwaway():
        build_project(root, story=STORY.replace("status: approved", "kind: task\nstatus: approved"), tests=None)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "test", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": "echo INVOKED"})
        check("runner: --from test is refused for a task, which runs no test stage — nothing invoked",
              code == 2 and "INVOKED" not in output and "a task runs no test stage" in output, output[-300:])
    # 1d3''. the stages are the workflow's: the cli prints them, and the runner's stages and --from names come from them
    #       — a stage file added to a copy of the workflow is a stage of that copy's runner, without a line of code changed
    for root in throwaway():
        gated(build_project(root))
        cli = cli_of(runner)
        names = subprocess.run(
            [sys.executable, "-c", PACKAGE_PROBE + "m = pkg; print(' '.join(r.name for r in m.all_stages())); "
             "print(' '.join(r.name for r in m.all_stages() if r.in_order))",
             os.path.join(os.path.dirname(runner), "story-gate.py")],
            capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
        every = subprocess.run([sys.executable, cli, "--stages", "--all"], cwd=root, capture_output=True, text=True,
                               encoding="utf-8").stdout.strip()
        order = subprocess.run([sys.executable, cli, "--stages"], cwd=root, capture_output=True, text=True,
                               encoding="utf-8").stdout.strip()
        shell = subprocess.run([sys.executable, cli, "--stages", "--shell", "--place", "runs"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        check("cli: --stages prints the gate's table — every row with --all, the run order without; --shell the same "
              "order as the runner's STAGES and the run folder quoted",
              len(names) == 2 and every == names[0] and order == names[1]
              and f"STAGES=({order})" in shell.splitlines() and "PLACE_RUNS=.dca-factory/runs" in shell.splitlines(),
              f"table {names}; --all {every!r}; --stages {order!r}; shell {shell[:200]!r}")
        patched = os.path.join(root, "patched-plugin")
        shutil.copytree(os.path.normpath(os.path.join(os.path.dirname(runner), "..", "..")), patched, symlinks=True)
        stages = os.path.join(patched, "factory-run", "scripts", WORKFLOW, "stages")
        for name, place in (("adopt", 8), ("integrate", 9)):
            path = os.path.join(stages, f"{name}.md")
            body = open(path, encoding="utf-8").read()
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(re.sub(r"(?m)^order: \d+$", f"order: {place}", body, count=1))
        with open(os.path.join(stages, "probe.md"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("---\nname: probe\norder: 7\nhand_over: probe.md\nkinds:\n- story\ntraits:\n- in_order\n---\n\n"
                         "# probe\n")
        patched_runner = os.path.join(patched, "factory-run", "scripts", "factory.sh")
        code_bad, refused = run_runner(patched_runner, root, "run", "--story", "STORY-1", "--from", "nonsense",
                                       "--tool", "claude", "--dry-run")
        code_probe, probed = run_runner(patched_runner, root, "run", "--story", "STORY-1", "--from", "probe",
                                        "--tool", "claude", "--dry-run")
        check("runner: a stage file added to the workflow is a stage of the runner — named among --from's stages and "
              "run from there, the runner and the package unchanged",
              code_bad == 2 and "document probe adopt integrate)" in refused
              and code_probe == 0 and "── stage probe" in probed and "names no stage" not in probed,
              f"exit {code_bad}/{code_probe}; {refused[-200:]!r}; {probed[-300:]!r}")
    # 1d4. three rounds stop a story; a person's --from starts a new count, keeps the old one, and the gate
    #      checks the existing file before the stage is invoked
    for root in throwaway():
        gated(build_project(root, rounds=3, extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n"),
                                                          (".dca-factory/runs/STORY-1/.gate-test.txt", "gate:fail rounds — stale\n"))))
        stopped_code, stopped = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                           env={"FACTORY_TOOL_CMD": "false"})
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "test", "--tool", "stand-in",
                                  "--max-stages", "0", env={"FACTORY_TOOL_CMD": "false"})
        kept = glob.glob(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "rounds.*"))
        journal_path = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
        journal = open(journal_path, encoding="utf-8").read() if os.path.isfile(journal_path) else ""
        check("runner: a story stopped after three rounds does not run without --from",
              stopped_code == 1 and "stopped" in stopped and "── " not in stopped, stopped[-300:])
        check("runner: --from starts a new count of rounds and keeps the old one in the journal folder",
              not os.path.isfile(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".rounds")) and len(kept) == 1
              and "\trounds-reset\t" in journal, output[-400:])
        check("runner: resumed at a gated stage whose file exists, the gate decides before the stage is invoked",
              "── gate test  (the file exists" in output
              and output.index("── gate test  (the file exists") < (output.find("── stage test") % (len(output) + 1)),
              output[-400:])
    # 1d5. a program missing on the PATH stops the story once, without a round
    for root in throwaway():
        gated(build_project(root, tests=None, profile=PROFILE.replace("compile: true", "compile: dca-no-such-tool"),
                            extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n"), ("tests.fixture", TESTS))))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--from", "test", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": "mkdir -p .dca-factory/runs/STORY-1; cp tests.fixture .dca-factory/runs/STORY-1/tests.md"})
        stages = [line.split()[2] for line in output.splitlines() if line.startswith("── stage ")]
        check("runner: a gate refused on the environment stops once, counts no round and runs no stage again",
              code == 1 and stages == ["test"] and "refused on the environment" in output
              and not os.path.isfile(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".rounds")),
              f"stages {stages}, exit {code}: {output[-400:]}")

    # 1d2. a stage that asks writes the record; the run names it and how to resume
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        asking = ('mkdir -p .dca-factory/runs/STORY-1 product/epics/sample/STORY-1/decisions; '
                  'cat "$FIXTURE_DECISION" > product/epics/sample/STORY-1/decisions/01.md; '
                  'cat "$FIXTURE_PLAN" > .dca-factory/runs/STORY-1/plan.md')
        with open(os.path.join(root, "decision.md"), "w", encoding="utf-8") as handle:
            handle.write(DECISION)
        with open(os.path.join(root, "plan.md"), "w", encoding="utf-8") as handle:
            handle.write(PLAN_ASKING)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": asking,
                                       "FIXTURE_DECISION": shell_path(os.path.join(root, "decision.md")),
                                       "FIXTURE_PLAN": shell_path(os.path.join(root, "plan.md"))})
        check("runner: a stage that asks a question names the record and the command that resumes",
              code == 3 and "product/epics/sample/STORY-1/decisions/01.md" in output
              and "run --story STORY-1 — it resumes at plan" in output,
              [l for l in output.splitlines() if "decision" in l][:3])
        # and with the question still open, the next run does not start a stage
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  "--from", "test", env={"FACTORY_TOOL_CMD": "true"})
        stages = [line.split()[2] for line in output.splitlines() if line.startswith("── stage ")]
        check("runner: while a question is open no stage runs, whatever --from says",
              code == 3 and stages == [] and "waits for a decision" in output,
              f"stages that ran: {stages}")

    # 1e. install keeps what the project owns
    source = shell_path(os.path.normpath(os.path.join(os.path.dirname(runner), "..", "..")))
    # 1e'. a project that already drives a browser gets that command and `browser: playwright` in its profile
    for root in throwaway():
        for path, text in (("build.gradle", "plugins { id 'java' }\napply from: \"gradle/plugins/test-e2e.gradle\"\n"),
                           ("gradle/plugins/test-e2e.gradle", "dependencies { testE2eImplementation 'com.microsoft.playwright:playwright:1.62.0' }\n")):
            os.makedirs(os.path.dirname(os.path.join(root, path)) or root, exist_ok=True)
            with open(os.path.join(root, path), "w", encoding="utf-8") as handle:
                handle.write(text)
        run_setup(runner, root, "--tool", "claude", "--from", source, "--copy")
        profile_text = open(os.path.join(root, "dca-factory.profile.yaml"), encoding="utf-8").read() \
            if os.path.isfile(os.path.join(root, "dca-factory.profile.yaml")) else ""
        check("install: a Playwright setup it finds becomes the end-user command and `browser: playwright`",
              "e2eTest: ./gradlew test-e2e --rerun" in profile_text and "\nbrowser: playwright" in profile_text,
              [l for l in profile_text.splitlines() if l.startswith(("e2eTest", "browser"))])
    # 1d'. the carriers a profile names reach Claude's own skill directory, and only those
    carrier = next((name for name in ("dca-modelling", "review-clean-code", "e2e-testing")
                    if any(os.path.isdir(os.path.join(plugins_dir, plugin, "skills", name))
                           for plugin in os.listdir(plugins_dir))), None) \
        if os.path.isdir(plugins_dir := os.path.dirname(os.path.dirname(source))) else None
    # a stage in Claude Code reads CLAUDE.md, not AGENTS.md: setup makes CLAUDE.md import it, keeping the rest
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", source)
        fresh = read_or_empty(os.path.join(root, "CLAUDE.md"))
        other = os.path.join(root, "other")
        os.makedirs(other)
        build_project(other, extra_sources=(("CLAUDE.md", "# Ours\n\nKeep this.\n"),))
        run_setup(runner, other, "--tool", "claude", "--from", source)
        kept = read_or_empty(os.path.join(other, "CLAUDE.md"))
        run_runner(runner, other, "update", "--from", source)
        again = read_or_empty(os.path.join(other, "CLAUDE.md"))
        check("install: for Claude Code, CLAUDE.md imports AGENTS.md — written where there is none, one line added at "
              "the top of the project's own, never twice",
              fresh == "@AGENTS.md\n" and kept == "@AGENTS.md\n\n# Ours\n\nKeep this.\n" and again == kept,
              (fresh, kept, again))
    if carrier:
        for root in throwaway():
            build_project(root, profile=PROFILE + f"carrier.build: {carrier}\n")
            code, output = run_setup(runner, root, "--tool", "claude", "--from", source)
            skills_dir = os.path.join(root, ".claude", "skills")
            # skill folders only: a copying install (no symlinks, as on Windows) keeps its list beside them
            entries = sorted(e for e in os.listdir(skills_dir) if not e.startswith(".")) if os.path.isdir(skills_dir) else []
            check("install: a carrier the profile names is placed in .claude/skills beside the pipeline, "
                  "no other craft skill", os.path.isdir(skills_dir) and not os.path.islink(skills_dir)
                  and os.path.isfile(os.path.join(skills_dir, carrier, "SKILL.md"))
                  and "factory-run" in entries
                  and len(entries) == 1 + sum(os.path.isfile(os.path.join(source, d, "SKILL.md")) for d in os.listdir(source)),
                  f"exit {code}; {entries}")
            code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
            check("install: after it, the runner's carrier check passes", code == 0 and "── stage plan" in output,
                  output[-200:])
    for root in throwaway():
        build_project(root)
        own = os.path.join(root, ".codex", "skills", "our-own-skill")
        os.makedirs(own)
        with open(os.path.join(own, "SKILL.md"), "w", encoding="utf-8") as handle:
            handle.write("---\nname: our-own-skill\ndescription: the project's own\n---\n")
        stale = os.path.join(root, ".codex", "skills", "gone-from-the-source")
        if SYMLINKS:
            os.symlink(os.path.join(source, "no-longer-here"), stale)
        run_setup(runner, root, "--tool", "codex", "--from", source)
        entries = os.listdir(os.path.join(root, ".codex", "skills"))
        check("install: a skill the project owns survives the install",
              "our-own-skill" in entries and
              os.path.isfile(os.path.join(own, "SKILL.md")),
              f"{sorted(entries)[:5]}…")
        if SYMLINKS:
            check("install: a link whose skill is gone from the source is pruned",
                  "gone-from-the-source" not in entries)
    if SYMLINKS:
        for root in throwaway():
            # a folder of the pipeline's links only, one of them to a skill the pipeline dropped, its ignore line kept
            build_project(root)
            run_setup(runner, root, "--tool", "claude", "--from", source)
            skills = os.path.join(root, ".claude", "skills")
            dropped = os.path.join(skills, "stage-dropped")
            os.symlink(os.path.join(source, "stage-dropped"), dropped)
            with open(os.path.join(root, ".gitignore"), "a", encoding="utf-8") as handle:
                handle.write(".claude/skills/stage-dropped\n.claude/skills/*.local\n")
            code, output = run_runner(runner, root, "update", "--from", source)
            with open(os.path.join(root, ".gitignore"), encoding="utf-8") as handle:
                ignores = handle.read().splitlines()
            check("update: a link of the pipeline's to a skill it dropped is pruned, its ignore line with it; a "
                  "pattern of the project's own stays",
                  not os.path.lexists(dropped) and ".claude/skills/stage-dropped" not in ignores
                  and ".claude/skills/*.local" in ignores and ".claude/skills/factory-run" in ignores,
                  f"exit {code}; link left {os.path.lexists(dropped)}; "
                  f"{[i for i in ignores if 'dropped' in i or '*' in i or 'factory-run' in i]}")
    if SYMLINKS:
        for root in throwaway():
            build_project(root)
            skills = os.path.join(root, ".codex", "skills")
            os.makedirs(skills)
            elsewhere = os.path.join(root, "our-factory-status")
            os.makedirs(elsewhere)
            with open(os.path.join(elsewhere, "SKILL.md"), "w", encoding="utf-8") as handle:
                handle.write("---\nname: factory-status\ndescription: the project's own plan stage\n---\n")
            os.symlink(elsewhere, os.path.join(skills, "factory-status"))
            run_setup(runner, root, "--tool", "codex", "--from", source)
            check("install: a link the *project* made is not replaced either",
                  os.path.realpath(os.path.join(skills, "factory-status")) == os.path.realpath(elsewhere),
                  f"factory-status now points at {os.path.realpath(os.path.join(skills, 'factory-status'))}")
    else:
        print("  skip  install: the two link cases — this account cannot create symlinks, so install copies")

    # 1g. a backlog run: story after story, past a question, and back to it once it is answered.
    # The stand-in writes each stage's file; STORY-1's plan stage asks until its record is answered.
    stand_in_backlog = """#!/bin/sh
echo "$FACTORY_STORY $FACTORY_STAGE" >> invocations.log
d=".dca-factory/runs/$FACTORY_STORY"; rec=product/epics/sample/STORY-1/decisions/01.md
mkdir -p "$d" product/epics/sample/STORY-1/decisions
case "$FACTORY_STAGE" in
  plan)
    if [ "$FACTORY_STORY" = STORY-1 ] && ! grep -q '^## Answer' "$rec" 2>/dev/null; then
      cat fixture/decision.md > "$rec"; cat fixture/plan-asking.md > "$d/plan.md"
    elif [ "$FACTORY_STORY" = STORY-1 ]; then cat fixture/plan-applied.md > "$d/plan.md"
    else printf '## Context\\n## Changes\\n## Acceptance criteria\\n' > "$d/plan.md"; fi ;;
  test) cat fixture/tests.md > "$d/tests.md" ;;
  build) printf '## Changed\\n\\n## Files\\n' > "$d/build.md" ;;
  tidy) printf '## Moves\\n\\n## Files\\n' > "$d/tidy.md" ;;
  judge) printf '## Verdict\\nverdict: pass\\n' > "$d/judge.md" ;;
  document) printf '## Glossary\\n' > "$d/document.md" ;;
esac
[ -n "${FIXTURE_USAGE:-}" ] && printf '%s' "$FIXTURE_USAGE"
exit 0
"""

    def backlog_fixture(root):
        backlog_project(root, ("STORY-2", []), ("STORY-3", ["STORY-1"]),
                        extra_sources=(("fixture/decision.md", DECISION),
                                       ("fixture/plan-asking.md", PLAN_ASKING),
                                       ("fixture/plan-applied.md", PLAN_APPLIED),
                                       ("fixture/tests.md", TESTS),
                                       # the stand-in's own log is not the story's change
                                       (".gitignore", "invocations.log\n")))
        # LF on every platform: a shell script with CRLF endings is not the script it looks like
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(stand_in_backlog)
        copy_scripts(runner, root)
        return {"FACTORY_TOOL_CMD": "sh stand-in.sh"}

    def invocations(root):
        path = os.path.join(root, "invocations.log")
        return open(path, encoding="utf-8").read().split("\n")[:-1] if os.path.isfile(path) else []

    def answer(root):
        with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"), "a",
                  encoding="utf-8") as handle:
            handle.write(ANSWER)

    # WP-66: a story that waits for acceptance stops the runner like a question, and counts no round
    for root in throwaway():
        env = backlog_fixture(root)
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as h:
            h.write("acceptance: all\n")
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", env=env)
        folder = os.path.join(root, ".dca-factory", "runs", "STORY-2")
        check("acceptance: the runner stops with exit 3 at the document gate's question, counting no round",
              code == 3 and not story_delivered(root, "STORY-2")
              and os.path.isfile(os.path.join(root, "product", "epics", "sample", "STORY-2", "decisions", "accept-1.md"))
              and not os.path.isfile(os.path.join(folder, ".gate-document.txt"))
              and not os.path.isfile(os.path.join(root, ".dca-factory", "evidence", "STORY-2", ".rounds")),
              f"exit {code}; {output.strip().splitlines()[-2:]}")
        with open(os.path.join(root, "product", "epics", "sample", "STORY-2", "decisions", "accept-1.md"), "a",
                  encoding="utf-8") as h:
            h.write("\n## Answer\nanswer: accepted\nby: a-human\nat: 2026-09-25T15:00:00Z\n")
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", env=env)
        check("acceptance: once accepted, the runner's next run delivers the story",
              code == 0 and story_delivered(root, "STORY-2"),
              f"exit {code}; {output.strip().splitlines()[-2:]}")

    # WP-190 E: a story whose text came from a tracker runs its stages without a secret in their environment — the
    # tool's own sign-in kept —, a person's story with everything. The tool is named: its sign-in is what is kept,
    # and a machine without any tool on the PATH must not decide the case
    for origin, wanted in (("tracker", "absent"), ("person", "present")):
        for root in throwaway():
            env = backlog_fixture(root)
            path = os.path.join(root, "product", "epics", "sample", "STORY-2", "story.md")
            text = open(path, encoding="utf-8").read()
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text.replace("\nid: STORY-2\n", f"\nid: STORY-2\nsource: {origin}\n", 1))
            stand_in = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
                'echo "$FACTORY_STORY $FACTORY_STAGE" >> invocations.log',
                'echo "$FACTORY_STORY $FACTORY_STAGE" >> invocations.log; '
                'if [ -n "${SHOP_API_TOKEN:-}" ]; then t=present; else t=absent; fi; '
                'echo "$t ${ANTHROPIC_API_KEY:-none}" >> env.log')
            with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(stand_in)
            code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--max-stages", "1", "--tool", "claude",
                                      env={**env, "SHOP_API_TOKEN": "s3cret", "ANTHROPIC_API_KEY": "kept"})
            seen = read_or_empty(os.path.join(root, "env.log")).split()
            check(f"runner: a story whose source is {origin} runs its stage with the secret {wanted}, the tool's "
                  f"own sign-in kept",
                  seen[:2] == [wanted, "kept"], f"exit {code}; env.log {seen}; {output.strip().splitlines()[-2:]}")

    # WP-190 A: after the judge's pass the tests' strength is measured where the profile names `mutation:` — skipped
    # and named without it, and never a refusal either way
    for line, wanted in (("", "skipped=no-key"), ("mutation: echo 'Killed 3 (75%)'; exit 1\n", "skipped=no-files")):
        for root in throwaway():
            env = backlog_fixture(root)
            with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
                handle.write(line)
            code, output = run_runner(runner, root, "run", "--story", "STORY-2", env=env)
            journal = read_or_empty(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv")))
            check(f"runner: the judge's pass is followed by the mutation measure, {wanted.split('=')[1]} — skipped, "
                  f"named, and the story delivered all the same",
                  code == 0 and f"\tmutation\t-\t{wanted}" in journal and "mutation — skipped" in output
                  and story_delivered(root, "STORY-2"), f"exit {code}; {output.strip().splitlines()[-3:]}")

    # WP-190 F: a build stage that finds the specification contradicting itself stops with needs-human, and the run
    # journals the stop as a contradiction — counted apart from a failure
    for root in throwaway():
        env = backlog_fixture(root)
        stand_in = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            "  build) printf '## Changed\\n\\n## Files\\n' > \"$d/build.md\" ;;",
            "  build) mkdir -p product/epics/sample/STORY-2/decisions; printf -- '---\\nid: STORY-2-01\\nstory: "
            "STORY-2\\nstage: build\\n---\\n\\n# Which holds?\\n\\n## Question\\nThe test and the "
            "criterion disagree.\\n' > product/epics/sample/STORY-2/decisions/01.md; printf '## Changed\\n\\n"
            "## needs-human\\ndecision: STORY-2-01\\ncontradiction: the criterion shows three, its test "
            "expects two\\n' > \"$d/build.md\" ;;")
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(stand_in)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--separate-stages", env=env)
        journal = read_or_empty(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv")))
        check("runner: a build stage that finds the specification contradicting itself stops for a person, journaled "
              "as a contradiction",
              code == 3 and "\tcontradiction\tbuild\tdecision=STORY-2-01" in journal
              and "contradicting itself: the criterion shows three" in output
              and "STORY-2 tidy" not in invocations(root),
              f"exit {code}; {output.strip().splitlines()[-4:]}; {invocations(root)}")

    # nine invocations per story: the six stages and the three reviewers between build and tidy — started at once, so
    # their order in the log is not the run's to decide; `norm` sorts each run of reviewer entries
    six = ["plan", "test", "build", "review:clean-code", "review:ddd", "review:hexagonal", "tidy", "judge", "document"]

    def norm(ran):
        out, i = list(ran), 0
        while i < len(out):
            if " review:" in out[i]:
                j = i
                while j < len(out) and " review:" in out[j]:
                    j += 1
                out[i:j] = sorted(out[i:j])
                i = j
            else:
                i += 1
        return out
    for root in throwaway():
        env = backlog_fixture(root)
        code, output = run_runner(runner, root, "run", env=env)
        ran = norm(invocations(root))
        check("backlog: a story that asks at its plan stage does not stop the stories that do not need it",
              code == 0 and ran == ["STORY-1 plan"] + [f"STORY-2 {s}" for s in six],
              f"exit {code}, invocations {ran}, last lines: {output.strip().splitlines()[-3:]}")
        check("backlog: the story that depends on the waiting one stays blocked",
              "STORY-3  blocked" in output, [l for l in output.splitlines() if "STORY-3" in l])
        answer(root)
        code, output = run_runner(runner, root, "run", env=env)
        ran = norm(invocations(root)[10:])
        check("backlog: after the answer the story resumes at the stage that asked, then its dependant runs",
              code == 0 and ran == [f"STORY-1 {s}" for s in six] + [f"STORY-3 {s}" for s in six],
              f"exit {code}, invocations {ran}, last lines: {output.strip().splitlines()[-4:]}")
        record = open(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"),
                      encoding="utf-8").read()
        check("backlog: the resumed stage's answer is stamped applied", "## Applied" in record)
        code, output = run_runner(runner, root, "run", env=env)
        check("backlog: with everything delivered a run invokes nothing",
              code == 0 and len(invocations(root)) == 28 and "nothing more can run" in output,
              f"exit {code}, {len(invocations(root))} invocations")

    # 1h. --watch: waits on the answer without invoking anything, then picks the story up itself
    for root in throwaway():
        env = backlog_fixture(root)
        environment = dict(os.environ)
        environment.update(briefed(env))
        log_path = os.path.join(root, "watch.log")
        with open(log_path, "w", encoding="utf-8") as log:
            process = subprocess.Popen([BASH, runner, "run", "--watch", "--interval", "1"],
                                       cwd=root, stdout=log, stderr=subprocess.STDOUT, env=environment)
            deadline = time.time() + 60
            while time.time() < deadline and "waiting for an answer" not in open(
                    log_path, encoding="utf-8", errors="replace").read():
                time.sleep(0.2)
            idle_before = len(invocations(root))
            time.sleep(3)                             # three polls at least
            idle_after = len(invocations(root))
            answer(root)
            try:
                code = process.wait(timeout=90)
            except subprocess.TimeoutExpired:
                process.kill()
                code = "timeout"
        output = open(log_path, encoding="utf-8", errors="replace").read()
        check("watch: waiting for an answer invokes no agent",
              idle_before == 10 and idle_after == idle_before,
              f"{idle_before} invocations when the wait began, {idle_after} three seconds later")
        check("watch: a confirmed answer is picked up without anyone restarting the story",
              code == 0 and len(invocations(root)) == 28 and "nothing waits on an answer" in output,
              f"exit {code}, {len(invocations(root))} invocations, last lines: {output.strip().splitlines()[-3:]}")

    # 1i. the limits: --max-stages stops dispatch and keeps the work, the stop file ends a run
    for root in throwaway():
        env = backlog_fixture(root)
        code, output = run_runner(runner, root, "run", "--max-stages", "2", env=env)
        check("backlog: --max-stages stops before the next invocation and keeps what ran",
              code == 4 and invocations(root) == ["STORY-1 plan", "STORY-2 plan"]
              and os.path.isfile(os.path.join(root, ".dca-factory", "runs", "STORY-2", "plan.md")),
              f"exit {code}, invocations {invocations(root)}")
    for root in throwaway():
        env = backlog_fixture(root)
        os.makedirs(os.path.join(root, ".dca-factory"), exist_ok=True)
        open(os.path.join(root, ".dca-factory", "stop"), "w").close()
        code, output = run_runner(runner, root, "run", env=env)
        check("backlog: the stop file ends the run before any story starts",
              code == 0 and invocations(root) == [] and "stops here" in output,
              f"exit {code}, invocations {invocations(root)}")

    # 1j. a refused gate after its stage: the stage runs again with the report, one round counted
    for root in throwaway():
        env = backlog_fixture(root)
        # the test stage forgets the mapping the first time, and writes it the second
        stand_in = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            '  test) cat fixture/tests.md > "$d/tests.md" ;;',
            '  test) if [ -f "$d/.forgot" ]; then cat fixture/tests.md > "$d/tests.md"; '
            'else : > "$d/.forgot"; echo "# Tests" > "$d/tests.md"; fi ;;')
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(stand_in)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        ran = invocations(root)
        check("runner: a refused gate sends the story back to that stage, one round counted",
              code == 0 and ran.count("STORY-2 test") == 2 and "round 1 runs stage 'test' again" in output
              and open(os.path.join(root, ".dca-factory", "evidence", "STORY-2", ".rounds"), encoding="utf-8").read().strip() == "1",
              f"exit {code}, invocations {ran}")
    for root in throwaway():
        env = backlog_fixture(root)
        stand_in = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            '  test) cat fixture/tests.md > "$d/tests.md" ;;', '  test) echo "# Tests" > "$d/tests.md" ;;')
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(stand_in)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        # the same refusal each time (WP-190): the second round starts fresh, the fresh restart refused as before stops
        # the story for a person, the round record naming each round
        evidence = os.path.join(root, ".dca-factory", "evidence", "STORY-2")
        journal = read_or_empty(live_journal(os.path.join(evidence, "journal.tsv")))
        record = read_or_empty(os.path.join(evidence, "rounds.md"))
        check("runner: a gate that refuses the same way again restarts the stage fresh once, then stops the story",
              code == 1 and invocations(root).count("STORY-2 test") == 3 and "(RUN-ROUNDS-3)" in output
              and "RUN-ROUNDS-4" in output and "needs-human" in output and "\tfresh\ttest\t" in journal
              and record.count("- round ") == 3 and os.path.isdir(os.path.join(evidence, "attempts")),
              f"exit {code}, invocations {invocations(root)}; {record[-300:]}")

    # 1k. a repeat judge round sees the previous verdict
    for root in throwaway():
        env = backlog_fixture(root)
        stand_in = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            "  judge) printf '## Verdict\\nverdict: pass\\n' > \"$d/judge.md\" ;;",
            "  judge) echo \"$FACTORY_PROMPT\" >> judge-prompts.log; "
            "if [ -f \"$d/.judge-previous.md\" ]; then printf '## Verdict\\nverdict: pass\\n' > \"$d/judge.md\"; "
            "else printf '## Verdict\\nverdict: changes-requested\\n' > \"$d/judge.md\"; fi ;;")
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(stand_in)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        prompts = open(os.path.join(root, "judge-prompts.log"), encoding="utf-8").read() \
            if os.path.isfile(os.path.join(root, "judge-prompts.log")) else ""
        check("runner: the judge's repeat round is handed the previous verdict",
              code == 0 and prompts.count("Carry out the judge stage") == 2
              and ".judge-previous.md" in prompts.split("Carry out the judge stage")[2]
              and ".judge-previous.md" not in prompts.split("Carry out the judge stage")[1],
              f"exit {code}; prompts: {prompts[-300:]}")

    # 1m. a judge's story conflict is a question: the run waits, and names the stage that applies it
    for root in throwaway():
        env = backlog_fixture(root)
        with open(os.path.join(root, "fixture", "judge-conflict.md"), "w", encoding="utf-8") as handle:
            handle.write(JUDGE_CONFLICT.replace("STORY-1", "STORY-2"))
        with open(os.path.join(root, "fixture", "conflict.md"), "w", encoding="utf-8") as handle:
            handle.write(CONFLICT.replace("STORY-1", "STORY-2"))
        stand_in = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            "  judge) printf '## Verdict\\nverdict: pass\\n' > \"$d/judge.md\" ;;",
            "  judge) mkdir -p product/epics/sample/STORY-2/decisions; cat fixture/conflict.md > product/epics/sample/STORY-2/decisions/01.md; "
            "cat fixture/judge-conflict.md > \"$d/judge.md\" ;;")
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(stand_in)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        check("runner: a judge's story conflict with a record waits for the answer at the stage that applies it",
              code == 3 and "it resumes at test" in output, f"exit {code}; {[l for l in output.splitlines() if 'decision' in l][:3]}")

    # 1n. what a stage cost: recorded per invocation, summed per story and stage, bounded per story
    claude_like = ('{"result":"done","total_cost_usd":0.01,"modelUsage":{"some-model":{"inputTokens":100,'
                   '"outputTokens":900,"cacheReadInputTokens":0,"cacheCreationInputTokens":0}}}')
    for root in throwaway():
        env = backlog_fixture(root)
        env.update({"FIXTURE_USAGE": claude_like, "FACTORY_USAGE_FORMAT": "claude-json"})
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        journal = open(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv")), encoding="utf-8").read()
        stages = usage_json(os.path.join(root, ".agents", "factory", "story-gate.py"), root, "STORY-2")
        check("usage: each invocation's tokens land in the story's journal",
              code == 0 and journal.count("\tusage\t") == 9 and "output=900" in journal,
              f"exit {code}; usage lines {journal.count(chr(9) + 'usage' + chr(9))}")
        check("usage: the report sums tokens and cost per stage and per story",
              len(stages) == 9 and sum(e["tokens"] for e in stages.values()) == 9000
              and round(sum(e["cost"] for e in stages.values()), 2) == 0.09
              and sum(e["output"] for e in stages.values()) == 8100,
              {k: (e["tokens"], e["output"], e["cost"]) for k, e in stages.items()})
        check("usage: the stage's final message still reaches the log", "done" in output, output[-200:])
        _, _, _, sched = schedule_of(os.path.join(root, ".agents", "factory", "story-gate.py"), root)
        check("usage: the schedule shows a story's tokens", "9,000 tokens" in sched,
              [l for l in sched.splitlines() if "STORY-2" in l])
    for root in throwaway():
        env = backlog_fixture(root)
        env.update({"FIXTURE_USAGE": claude_like, "FACTORY_USAGE_FORMAT": "claude-json"})
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in",
                                  "--story-budget", "2500", env=env)
        first = len(invocations(root))
        code2, output2 = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in",
                                    "--from", "build", "--story-budget", "2500", env=env)
        check("usage: --story-budget stops dispatch once the story has used it, and a restart keeps the count",
              code == 4 and first == 3 and code2 == 4 and len(invocations(root)) == 3
              and ("has used 3000 tokens" in output2 or "has reached its --story-budget 2500" in output2),
              f"exit {code}/{code2}, invocations {first}/{len(invocations(root))}; {output2.strip().splitlines()[-3:]}")
    for root in throwaway():
        env = backlog_fixture(root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        stages = usage_json(os.path.join(root, ".agents", "factory", "story-gate.py"), root, "STORY-2")
        check("usage: a tool that reports nothing is counted as unknown, never as zero",
              sum(e["runs"] - e["measured"] for e in stages.values()) == 9
              and all(e["tokens"] == 0 for e in stages.values()), {k: (e["runs"], e["measured"]) for k, e in stages.items()})

    # 1l. a resumed document stage whose file already holds is not invoked again
    for root in throwaway():
        env = backlog_fixture(root)
        run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        undeliver(root, "STORY-2")
        before = len(invocations(root))
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in",
                                  "--from", "document", env=env)
        check("runner: a document file that already holds costs no invocation on resume",
              code == 0 and len(invocations(root)) == before and "already holds" in output
              and story_delivered(root, "STORY-2"),
              f"exit {code}, {len(invocations(root)) - before} new invocation(s)")

    # 1o. update: the newest pipeline, the same tools, links stay links and copies stay copies
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "codex", "--from", source)
        stamp = os.path.join(root, ".agents", "factory", "gate.installed")
        text = open(stamp, encoding="utf-8").read()
        with open(stamp, "w", encoding="utf-8") as handle:
            handle.write(re.sub(r"version: .*", "version: 0.0.1", text))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("contract: 1\n")
        project_runner = os.path.join(root, ".agents", "factory", "factory.sh")
        code, output = run_runner(project_runner, root, "update", "--from", source)
        entries = os.listdir(os.path.join(root, ".codex", "skills"))
        check("update: run from the project's own runner, it brings the stamp to the pipeline it names",
              code == 0 and "updated 0.0.1 →" in output and "version: 0.0.1" not in open(stamp, encoding="utf-8").read(),
              output.strip().splitlines()[-3:])
        # Without symlinks the install copied in the first place (the probe above), so the update keeps copies.
        kept_kind = os.path.islink(os.path.join(root, ".codex", "skills", "factory-run")) if SYMLINKS else \
            os.path.isdir(os.path.join(root, ".codex", "skills", "factory-run"))
        check("update: a tool keeps how it holds the skills (links, or copies where the shell cannot link), "
              "and no tool is added",
              kept_kind and "factory-run" in entries and not os.path.exists(os.path.join(root, ".opencode")),
              sorted(entries)[:4])
        check("update: an older contract line in the profile is named, and the profile is left alone",
              "raise it to 'contract:" in output
              and "contract: 1" in open(os.path.join(root, "dca-factory.profile.yaml"), encoding="utf-8").read(),
              [l for l in output.splitlines() if "contract" in l][:2])
        check("update: every story and epic without `created:` gets one, and the update says so (WP-146)",
              "created: written into 1 story and 1 epic" in output
              and re.search(r"^created: \d{4}-", open(os.path.join(root, "product/epics/sample/STORY-1/story.md"),
                                                       encoding="utf-8").read(), re.M) is not None,
              [l for l in output.splitlines() if "created" in l][:2])
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", source, "--copy")
        copied = os.path.join(root, ".claude", "skills", "factory-run", "SKILL.md")
        with open(copied, "a", encoding="utf-8") as handle:
            handle.write("\nSTALE COPY\n")
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "update",
                                  "--from", source)
        check("update: copies stay copies, refreshed from the pipeline, and are to be committed",
              code == 0 and os.path.isdir(os.path.join(root, ".claude", "skills", "factory-run"))
              and not os.path.islink(os.path.join(root, ".claude", "skills", "factory-run"))
              and "STALE COPY" not in open(copied, encoding="utf-8").read() and "commit" in output,
              output.strip().splitlines()[-4:])
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "codex", "--from", source)
        stamp = os.path.join(root, ".agents", "factory", "gate.installed")
        text = open(stamp, encoding="utf-8").read()
        with open(stamp, "w", encoding="utf-8") as handle:
            handle.write(re.sub(r"version: .*", "version: 0.0.1", text))
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--live",
                                  env={"FACTORY_PLUGIN_DIR": source})
        check("status --live: a project behind the pipeline is told so, with the update to run",
              code == 0 and "installed from pipeline 0.0.1" in output, [l for l in output.splitlines() if "pipeline" in l][:2])

    for root in throwaway():
        # a newer pipeline with a skill the project's runner never heard of, and its own install step
        newer = os.path.join(root, "newer-plugin")
        shutil.copytree(os.path.normpath(os.path.join(os.path.dirname(runner), "..", "..")), newer, symlinks=True)
        os.makedirs(os.path.join(newer, "factory-brand-new"))
        with open(os.path.join(newer, "factory-brand-new", "SKILL.md"), "w", encoding="utf-8") as handle:
            handle.write("---\nname: factory-brand-new\ndescription: a skill added in a later release\n---\n")
        # the newer release's install step, in its package — the project's runner hands the update to that release
        newer_install = os.path.join(newer, "factory-run", "scripts", PACKAGE, "delivery", "adapter", "outgoing",
                                     "install", "installer.py")
        step = "        self.governance(source)\n"
        body = open(newer_install, encoding="utf-8").read()
        assert step in body, "the install step the case extends moved"
        with open(newer_install, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(body.replace(step, step + '        open(".agents/factory/added-by-the-newer-install", "w")'
                                                   '.close()\n', 1))
        project = os.path.join(root, "project")
        os.makedirs(project)
        build_project(project)
        run_setup(runner, project, "--tool", "claude", "--from", source, "--copy")
        code, output = run_runner(os.path.join(project, ".agents", "factory", "factory.sh"), project, "update",
                                  "--from", shell_path(newer))
        check("update: a newer pipeline's new skill arrives, and its own install step runs, not the old copy's",
              code == 0 and os.path.isfile(os.path.join(project, ".claude", "skills", "factory-brand-new", "SKILL.md"))
              and os.path.isfile(os.path.join(project, ".agents", "factory", "added-by-the-newer-install")),
              output.strip().splitlines()[-3:])

    for root in throwaway():
        # copies: the project's own skills, including one with a pipeline skill's name, survive; a skill
        # the pipeline dropped leaves the copy
        build_project(root)
        skills_dir = os.path.join(root, ".claude", "skills")
        for own in ("our-own-skill", "factory-status"):
            os.makedirs(os.path.join(skills_dir, own))
            with open(os.path.join(skills_dir, own, "SKILL.md"), "w", encoding="utf-8") as handle:
                handle.write(f"---\nname: {own}\ndescription: the project's own\n---\nOURS\n")
        code, output = run_setup(runner, root, "--tool", "claude", "--from", source, "--copy")
        manifest = open(os.path.join(skills_dir, ".dca-factory-skills"), encoding="utf-8").read().split()
        check("copies: the project's own skills stay, a same-named one is not overwritten, and the list names only "
              "what the pipeline copied",
              "OURS" in open(os.path.join(skills_dir, "factory-status", "SKILL.md"), encoding="utf-8").read()
              and os.path.isdir(os.path.join(skills_dir, "our-own-skill")) and "factory-run" in manifest
              and "factory-status" not in manifest and "our-own-skill" not in manifest
              and "kept the project's own .claude/skills/factory-status" in output, output.strip().splitlines()[-3:])
        dropped = os.path.join(tempfile.mkdtemp(), "trimmed-plugin")   # outside the project: an update's source never lies inside it
        shutil.copytree(os.path.normpath(os.path.join(os.path.dirname(runner), "..", "..")), dropped, symlinks=True)
        shutil.rmtree(os.path.join(dropped, "factory-decisions"))
        write_file(dropped, "factory-run/scripts/__pycache__/factory-cli.cpython-314.pyc", "stale")
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "update",
                                  "--from", shell_path(dropped))
        check("copies: a skill the pipeline dropped is removed on update; the project's own stay",
              code == 0 and not os.path.exists(os.path.join(skills_dir, "factory-decisions"))
              and os.path.isdir(os.path.join(skills_dir, "our-own-skill"))
              and "OURS" in open(os.path.join(skills_dir, "factory-status", "SKILL.md"), encoding="utf-8").read(),
              [l for l in output.splitlines() if "removed" in l or "kept" in l][:3])
        cached = [d for d, subdirs, _ in os.walk(skills_dir) if os.path.basename(d) == "__pycache__"]
        check("copies: no __pycache__ a run left in the source travels into the project's skills", not cached, cached)

    # 1s. a Python older than the package needs is refused in one line, before anything runs
    for root in throwaway():
        backlog_fixture(root)
        write_file(root, "old-python", "#!/bin/sh\nexit 1\n")              # answers every version question with no
        os.chmod(os.path.join(root, "old-python"), 0o755)
        result = subprocess.run([BASH, runner, "backlog"], cwd=root, capture_output=True, text=True,
                                env=dict(os.environ, FACTORY_PYTHON=shell_path(os.path.join(root, "old-python"))),
                                encoding="utf-8", errors="replace")
        check("runner: a FACTORY_PYTHON older than 3.12 is refused in one line, without a traceback",
              result.returncode == 2 and "needs Python 3.12 or newer" in result.stderr
              and "Traceback" not in result.stderr, f"exit {result.returncode}; {result.stderr.strip()[-300:]}")

    # 1r. inside an agent session the runner does not start a real tool
    for root in throwaway():
        env = backlog_fixture(root)
        nested = dict(os.environ)
        nested.pop("FACTORY_TOOL_CMD", None)
        nested.update({"CLAUDE_CODE_SESSION_ID": "some-session", "PATH": os.environ.get("PATH", "")})
        result = subprocess.run([BASH, runner, "run", "--story", "STORY-2", "--tool", "claude"], cwd=root,
                                capture_output=True, text=True, env=nested, encoding="utf-8", errors="replace")
        check("runner: inside an agent session it refuses a real tool, before any stage",
              result.returncode == 6 and "belongs to an agent session" in result.stderr
              and not os.path.exists(os.path.join(root, ".dca-factory", "runs", "STORY-2", "plan.md")),
              f"exit {result.returncode}; {result.stderr.strip().splitlines()[-1:] if result.stderr else ''}")
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in",
                                  env=dict(env, CLAUDE_CODE_SESSION_ID="some-session"))
        check("runner: a stand-in starts no tool and is not refused inside a session",
              code == 0 and len(invocations(root)) == 9, f"exit {code}")

    # 1q. a custom command is handed the stage's model and the journal says it was not applied by the runner
    for root in throwaway():
        env = backlog_fixture(root)
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("model.claude.build: model-q\n")
        env = dict(env, FACTORY_TOOL_CMD='echo "$FACTORY_STAGE=$FACTORY_MODEL" >> models.log; sh stand-in.sh')
        with open(os.path.join(root, ".gitignore"), "a", encoding="utf-8") as handle:
            handle.write("models.log\n")
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "claude", env=env)
        seen = open(os.path.join(root, "models.log"), encoding="utf-8").read().split() \
            if os.path.isfile(os.path.join(root, "models.log")) else []
        journal = open(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv")), encoding="utf-8").read() \
            if os.path.isfile(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv"))) else ""
        status = subprocess.run([sys.executable, cli_in(root), "--status",
                                 "--story", "STORY-2"], cwd=root, capture_output=True, text=True, encoding="utf-8").stdout
        build_row = next((l for l in status.splitlines() if "Stages" in l), "")
        check("model: a custom command gets FACTORY_MODEL for its stage only, the journal records the request "
              "as not applied by the runner, and the status says so",
              "build=model-q" in seen and "plan=" in seen
              and "model_requested=model-q\tmodel_applied=no (passed as FACTORY_MODEL" in journal
              and "requested model-q: not applied" in build_row,
              f"exit {code}; {seen}; {build_row}")

    # 1p. a runner does not start while another worker holds the checkout
    for root in throwaway():
        env = backlog_fixture(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run([sys.executable, cli_in(root), "--claim",
                        "claude-session:other"], cwd=root, capture_output=True)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", env=env)
        check("runner: another worker's claim stops it before any stage, and it says who holds the checkout",
              code == 5 and invocations(root) == [] and "held by claude-session:other" in output,
              f"exit {code}; {output.strip().splitlines()[-2:]}")
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in",
                                  env=dict(env, FACTORY_STALE_AFTER="0"))
        released = not os.path.exists(os.path.join(root, ".git", "dca-factory-worker.lock"))
        check("runner: it takes over a stale claim, runs, and gives the checkout back at the end",
              code == 0 and len(invocations(root)) == 9 and released, f"exit {code}, released {released}")

    # 1q. a session starts knowing where the pipeline stands: AGENTS.md for every tool, a hook for Claude
    for root in throwaway():
        build_project(root)
        with open(os.path.join(root, "AGENTS.md"), "a", encoding="utf-8") as handle:
            handle.write("\nThe project's own line.\n")
        os.makedirs(os.path.join(root, ".claude"), exist_ok=True)
        with open(os.path.join(root, ".claude", "settings.json"), "w", encoding="utf-8") as handle:
            json.dump({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}, handle)
        run_setup(runner, root, "--tool", "claude", "--from", source)
        run_runner(runner, root, "update", "--from", source)
        agents = open(os.path.join(root, "AGENTS.md"), encoding="utf-8").read()
        settings = json.load(open(os.path.join(root, ".claude", "settings.json"), encoding="utf-8"))
        commands = [h["command"] for e in settings["hooks"]["SessionStart"] for h in e["hooks"]]
        check("priming: AGENTS.md carries the pipeline's section once, and keeps the project's own lines",
              agents.count("<!-- dca-factory: start -->") == 1 and "The project's own line." in agents
              and "factory-cli.py --status --brief" in agents and "story-gate.py --status" not in agents
              and "factory.sh status" not in agents, agents[-300:])
        check("priming: the section asks once, in fixed words, whether a user story goes through the factory",
              '"As a story through the factory — to an existing epic, a new epic — or directly by hand?"' in agents
              and "`/factory-run` with the person's words" in agents, agents[-900:])
        check("priming: Claude's SessionStart hook is added once, beside the project's own hooks",
              sum(1 for c in commands if c.endswith(".agents/factory/factory-cli.py --status --brief --session-start")) == 1
              and not any("story-gate.py --status" in c for c in commands)
              and "echo mine" in commands and not any("factory.sh" in c for c in commands), commands)
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--brief")
        lines = [l for l in output.splitlines() if l.startswith("factory: ") and "detection finds" not in l]
        check("priming: `factory.sh status --brief` prints the state and what comes next, then what is missing",
              code == 0 and len(lines) >= 2 and "next:" in lines[1]
              and all("/factory-setup" in l for l in lines[2:]), lines)
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--brief",
                                  "--session-start")
        check("priming: with --session-start it adds what the session should do with them",
              code == 0 and "At the person's first message" in output and "/factory-backlog" in output,
              output.strip().splitlines()[-1:])
        # WP-93 6: a session sees which story another factory holds, by whom and how long — not only a count; a claim
        # whose story this checkout lacks, and one on an id this checkout uses for another story, each named
        claims = os.path.join(root, ".dca-factory", "claims.tsv")
        write_file(root, ".dca-factory/claims.tsv",
                   "STORY-1\tanna@example.org\tlaptop-a\t2026-01-02T03:04:05Z\t0\t\t\n"
                   "STORY-9\tben@example.org\tdesk-b\t2026-01-02T03:04:05Z\t0\t\t\n"
                   "STORY-5\tme@example.org\there\t2026-01-02T03:04:05Z\t1\t\t\n")
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--brief",
                                  "--session-start")
        check("priming: another factory's claims get their own line — story, who on which host, how long, a stale one "
              "marked; an orphan named with its release; an own claim not; the session is told not to build them",
              code == 0 and "claimed by other factories: STORY-1 (anna@example.org on laptop-a," in output
              and "stale?" in output and "orphan claim STORY-9" in output
              and "release STORY-9 --force" in output and "STORY-5" not in output
              and "A story another factory claimed is not built here" in output,
              [l for l in output.splitlines() if "claim" in l][:4])
        # WP-104: the cockpit reads the same from the status JSON — the claims with their kind and action, and the
        # judge's open minors
        write_file(root, "product/epics/sample/STORY-1/findings.md",
                   "| # | Perspective | File:line | Severity | In plain words | Defect | Fix | Status |\n|---|---|---|---|---|---|---|---|\n"
                   "| 1 | ddd | src/main/Thing.java:3 | minor | the step is checked where nobody looks | a guard the plan did not name | name it | open |\n"
                   "| 2 | ddd | src/main/Thing.java:9 | minor | done | closed already | — | done |\n")
        write_file(root, "product/epics/sample/STORY-0/story.md",
                   "---\nid: STORY-0\nepic: sample\nstatus: delivered\ncontext: Widgets\ntitle: The first one\n---\n\n# The first one\n")
        write_file(root, "product/epics/sample/STORY-0/findings.md",
                   "| # | Perspective | File:line | Severity | Defect | Fix | Status |\n|---|---|---|---|---|---|---|\n"
                   "| 1 | clean-code | src/main/Old.java:1 | minor | an old row | old fix | open |\n")
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--format",
                                  "json")
        try:
            view = json.loads(output[output.index("{"):])
        except ValueError:
            view = {}
        kinds = {c.get("story"): c.get("kind") for c in view.get("claims", [])}
        found = view.get("findings", [])
        new = next((f for f in found if f.get("story") == "STORY-1"), {"action": {"skill": ""}, "defect": "", "severity": "", "file": ""})
        old = next((f for f in found if f.get("story") == "STORY-0"), {"action": {"skill": ""}, "defect": ""})
        check("status json: the claims of other factories by kind with an action, and the open findings with their file, "
              "perspective, fix and the plain-words sentence first (empty for a row from before contract 23); the review "
              "perspectives the profile asks for",
              kinds == {"STORY-1": "held", "STORY-9": "orphan"}
              and next(c for c in view["claims"] if c["story"] == "STORY-9")["action"]["shell"].endswith(
                  "release STORY-9 --force")
              and len(found) == 2 and new["severity"] == "minor"
              and new.get("perspective") == "ddd" and new.get("fix") == "name it"
              and new.get("plain") == "the step is checked where nobody looks"
              and new["defect"] == "a guard the plan did not name"
              and new["action"]["skill"].endswith("STORY-1: the step is checked where nobody looks")
              and new["file"].endswith("STORY-1/findings.md")
              # a row from before contract 23 reads with the sentence empty, its defect in its place
              and old.get("plain") == "" and old["defect"] == "an old row"
              and old["action"]["skill"].endswith("STORY-0: an old row")
              # the perspectives the profile asks for now, the built-ins first — a view shows those reviewers alone
              and [p.get("name") for p in view.get("perspectives", [])] == ["ddd", "hexagonal", "clean-code"]
              and view["perspectives"][0].get("carrier") == "review-ddd",
              [view.get("claims"), view.get("findings")])
        write_file(root, ".dca-factory/claims.tsv",
                   "STORY-1\tanna@example.org\tlaptop-a\t2026-01-02T03:04:05Z\t0\tother-epic\tSort the list\n")
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--brief")
        check("priming: a foreign claim on an id this checkout uses for another story is a collision, not a holder",
              code == 0 and "id collision: STORY-1 — another factory claimed it for \"Sort the list\"" in output
              and "claimed by other factories" not in output, [l for l in output.splitlines() if "claim" in l][:3])
        os.remove(claims)
        # The same hook runs in a stage the runner started; there it must say the claim is the stage's own.
        subprocess.run([sys.executable, cli_in(root), "--claim", "runner:host:1"], cwd=root, capture_output=True)
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--brief",
                                  "--session-start", env={"FACTORY_WORKER": "runner:host:1", "FACTORY_STAGE": "plan",
                                                          "FACTORY_STORY": "STORY-1"})
        check("priming: a stage the runner started is told at session start that the claim is its own, not a second writer's",
              code == 0 and "stage plan of story STORY-1" in output and "runner:host:1" in output
              and "this session's own" in output and "At the person's first message" not in output,
              output.strip().splitlines()[-2:])
        # a shared builder is named by the stages it carries out — told "stage builder", a model took itself for the
        # build stage alone and refused the plan its prompt asked for
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "status", "--brief",
                                  "--session-start", env={"FACTORY_WORKER": "runner:host:1", "FACTORY_STAGE": "builder",
                                                          "FACTORY_STORY": "STORY-1"})
        check("priming: a shared builder is told it carries out plan, test, build and tidy, all in this session",
              code == 0 and "the shared builder of story STORY-1" in output and "plan, test, build, tidy" in output
              and "stage builder" not in output, output.strip().splitlines()[-1:])
        # every gate run over a story is on record, with who ran it, so a later gate can tell this pass's files and a
        # report can tell the runner's refusals from a stage's own checks
        gate_at = os.path.join(root, ".agents", "factory", "story-gate.py")
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))
        def gate_lines():
            return [l for l in (open(journal, encoding="utf-8").read().splitlines() if os.path.isfile(journal) else [])
                    if "\tgate\tplan\t" in l]
        plain = subprocess.run([sys.executable, gate_at, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8")
        before = gate_lines()
        staged = subprocess.run([sys.executable, gate_at, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                                capture_output=True, text=True, encoding="utf-8",
                                env=dict(os.environ, FACTORY_WORKER="runner:host:1", FACTORY_STAGE="builder"))
        after = gate_lines()
        check("journal: a gate run is recorded with who ran it — a stage session under a runner (`by=builder`), a "
              "person or a session without one (`by=session`), each numbered",
              plain.returncode == 0 and staged.returncode == 0 and len(before) == 1
              and re.search(r"\texit=0\tby=session\tseq=\d+$", before[0]) is not None
              and len(after) == 2 and re.search(r"\texit=0\tby=builder\tseq=\d+$", after[1]) is not None,
              (plain.returncode, staged.returncode, before, after, staged.stdout[-300:]))
        subprocess.run([sys.executable, cli_in(root), "--release"], cwd=root, capture_output=True)

    # 1e2. a stage the runner starts is told which worker started it, for the hook and the prompt alike
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        in_git(root)
        seen_path = os.path.join(root, "worker.txt")
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in",
                                  env={"FACTORY_TOOL_CMD": 'printf "%s|%s|%s" "$FACTORY_WORKER" "$FACTORY_STAGE" '
                                                           '"$FACTORY_STORY" > worker.txt; exit 1'})
        seen = open(seen_path, encoding="utf-8").read().strip() if os.path.isfile(seen_path) else ""
        check("runner: a stage starts with the worker that started it, its stage and its story in the environment "
              "(FACTORY_WORKER, FACTORY_STAGE, FACTORY_STORY)",
              seen.startswith("runner:") and seen.endswith("|plan|STORY-1"), seen or output[-400:])

    # 1f. the snapshot sees files in a directory this run added
    for root in throwaway():
        build_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"],
                       cwd=root, capture_output=True)
        os.makedirs(os.path.join(root, "src", "brand-new"))
        with open(os.path.join(root, "src", "brand-new", "Added.java"), "w", encoding="utf-8") as handle:
            handle.write("class Added {}\n")
        os.remove(os.path.join(root, "README.md"))
        run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "stand-in", "--from", "judge",
                   env={"FACTORY_TOOL_CMD": 'mkdir -p .dca-factory/runs/STORY-1; printf "## Verdict\\nverdict: pass\\n" '
                                            '> .dca-factory/runs/STORY-1/judge.md'})
        snap = read_snapshot(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "tree-before-judge.txt"))
        check("snapshot: a file inside a directory this run added is hashed, not skipped",
              "src/brand-new/Added.java" in snap,
              f"{len(snap)} entries: {sorted(snap)[:4]}…")
        check("snapshot: a tracked file that is gone is recorded as deleted, not left out",
              snap.get("README.md") == "deleted", f"{len(snap)} entries: {sorted(snap.items())[:4]}…")

    # 1g. no sha256 command on the machine: the snapshot says so instead of recording empty
    # digests, because empty digests compare equal and would read as "this stage changed nothing".
    for root in throwaway():
        build_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        code, output = run_runner(
            runner, root, "run", "--story", "STORY-1", "--tool", "stand-in", "--from", "judge",
            env={"FACTORY_SHA256": "none",
                 "FACTORY_TOOL_CMD": 'mkdir -p .dca-factory/runs/STORY-1; printf "## Verdict\\nverdict: pass\\n" '
                                     '> .dca-factory/runs/STORY-1/judge.md'})
        tree = os.path.join(root, ".dca-factory", "evidence", "STORY-1", "tree-before-judge.txt")
        first = open(tree, encoding="utf-8").readline().strip() if os.path.isfile(tree) else ""
        check("snapshot: without a sha256 command the snapshot says so, and the run says it too",
              first.startswith("# no-sha256-command") and "no sha256 command found" in output,
              f"first line {first!r}")
        check("snapshot: the observer reads a names-only snapshot as absent, not as unchanged",
              observe_snapshot(tree) is None,
              "a placeholder digest must never compare equal to a real one")

    # 1h. an install step that cannot write must abort, not report success. A regular file where
    # `.agents/factory` has to be a directory is the cheapest way to make one `mkdir` fail.
    for root in throwaway():
        build_project(root)
        shutil.rmtree(os.path.join(root, ".agents"), ignore_errors=True)
        with open(os.path.join(root, ".agents"), "w", encoding="utf-8") as handle:
            handle.write("not a directory\n")
        code, output = run_setup(runner, root, "--tool", "codex", "--from", source)
        check("install: a write that fails aborts the install instead of reporting success",
              code != 0 and "install aborted" in output
              and not os.path.isfile(os.path.join(root, ".agents", "factory", "story-gate.py")),
              f"exit {code}: {output.strip().splitlines()[-1] if output.strip() else ''!r}")

    # 1i. the architecture test is found where source layouts actually put it — several directories
    # down. A `**` glob without `shopt -s globstar` matches one level and reported none.
    for root in throwaway():
        build_project(root, extra_sources=(
            ("src/test-architecture/java/com/example/ArchitectureTest.java",
             "class ArchitectureTest {}\n"),))
        code, output = run_setup(runner, root, "--tool", "codex", "--from", source)
        check("install: an architecture test nested in a source set is found",
              "architecture governance found" in output,
              [l for l in output.splitlines() if "governance" in l])

    # 1j. the install stamps where the gate came from, and a later run says when the project is
    # behind the pipeline. The gate itself cannot tell: a copied script has nothing to compare to.
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "codex", "--from", source)
        stamp = os.path.join(root, ".agents", "factory", "gate.installed")
        stamped = open(stamp, encoding="utf-8").read() if os.path.isfile(stamp) else ""
        check("install: the pipeline's identity and contract are recorded in the project",
              "plugin: dca-factory" in stamped and "version: " in stamped and "contract: " in stamped,
              stamped.strip().replace("\n", " | "))
        check("install: the record carries nothing machine-local, so it can be committed",
              root not in stamped and "source:" not in stamped and "installed:" not in stamped
              and os.sep + "Users" not in stamped,
              "a path or a timestamp would be wrong in every other checkout")
        # a newer pipeline beside the project: the record says this version, the plugin copy says otherwise
        plugin = os.path.join(root, "newer-plugin", "factory-run", "scripts")
        os.makedirs(plugin)
        shutil.copy(os.path.join(os.path.dirname(runner), "factory-cli.py"), os.path.join(plugin, "factory-cli.py"))
        shutil.copy(os.path.join(os.path.dirname(runner), "story-gate.py"), os.path.join(plugin, "story-gate.py"))
        copy_package(os.path.dirname(runner), plugin)
        body = open(os.path.join(package_dir(runner), "contract.py"), encoding="utf-8").read()
        with open(os.path.join(plugin, PACKAGE, "contract.py"), "w", encoding="utf-8") as handle:
            handle.write(body.replace('VERSION = "', 'VERSION = "9.9.9-', 1))
        env = {"FACTORY_PLUGIN_DIR": shell_path(os.path.join(root, "newer-plugin"))}
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude",
                                  "--dry-run", env=env)
        check("install: a run says when the project is behind the pipeline beside it",
              "brings the project up to date" in output,
              [l for l in output.splitlines() if "installed from pipeline" in l])
        # and a differing *contract* is the louder message, because it is a compatibility question
        contract = re.search(r"^CONTRACT = (\d+)", body, re.M).group(1)
        with open(os.path.join(plugin, PACKAGE, "contract.py"), "w", encoding="utf-8") as handle:
            handle.write(re.sub(r"^CONTRACT = \d+", f"CONTRACT = {int(contract) + 1}", body, count=1, flags=re.M))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude",
                                  "--dry-run", env=env)
        check("install: a differing file contract is reported as a compatibility question",
              f"installed against file contract {contract}" in output and f"implements {int(contract) + 1}" in output
              and "stack profile" in output,      # the message wraps, so match per line, not across
              [l for l in output.splitlines() if "contract" in l])
        # an older pipeline beside it (an old plugin cache) is nothing to update to: no word about it
        with open(os.path.join(plugin, PACKAGE, "contract.py"), "w", encoding="utf-8") as handle:
            handle.write(re.sub(r"^CONTRACT = \d+", "CONTRACT = 1", body, count=1, flags=re.M)
                         .replace('VERSION = "', 'VERSION = "0.0.1-', 1))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude",
                                  "--dry-run", env=env)
        check("install: a pipeline older than the installed one asks for no update",
              "installed against file contract" not in output and "brings the project up to date" not in output,
              [l for l in output.splitlines() if "contract" in l or "pipeline" in l])

    # 2. the artefact name the runner waits for is the file contract's, not the stage's name
    for root in throwaway():
        build_project(root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude",
                                  "--from", "test", "--dry-run")
        check("runner: the test stage's artefact is tests.md, not test.md",
              "tests.md" in output or "would run" in output,
              "the dry run should name the stage assignment")

    # 3. the judge's verdict decides what comes next
    for verdict, expect in (("pass", "pass"), ("changes-requested", "changes-requested"),
                            ("story-conflict", "story-conflict")):
        for root in throwaway():
            os.makedirs(os.path.join(root, ".dca-factory", "runs", "STORY-1"))
            with open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "judge.md"), "w", encoding="utf-8") as handle:
                handle.write(f"# Judge\n\n## Verdict\nverdict: {verdict}\n")
            code, output = run_runner(
                runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                env={"FACTORY_VERIFY_VERDICT": "1"})
            # the dry run does not reach the judge, so read the runner's own reader directly
            parsed = subprocess.run(
                [sys.executable, "-c", PACKAGE_PROBE + "import os\nrun = pkg.Run(pkg.run_options([]), os.getcwd(), "
                 "'.dca-factory/runs')\nprint(run.verdict_of('STORY-1'))", cli_of(runner)],
                cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
            check(f"runner: reads the verdict '{verdict}' from the file", parsed == expect,
                  f"parsed {parsed!r}")

    # a stage reads the pipeline, the evidence and the skills and never writes them: Claude Code gets them as
    # folders to read under a deny rule for every editing tool, in the checkout and in a worktree; Codex, which reads
    # everywhere, gets the writable folders alone
    # the invocation is the tool record's: the runner builds it and evals it
    def invocation(tool, *extra, env=None, base=None):
        given = {"--writable": [], "--readable": [], "--protect": [], "--allow": [""], "--tool-model": [""]}
        for flag, value in zip(extra[::2], extra[1::2]):
            given[flag] = given[flag] + [value] if flag in ("--writable", "--readable", "--protect") else [value]
        call = (f"print(pkg.tool_invocation(pkg.TOOL[{tool!r}], {given['--tool-model'][-1]!r}, {given['--writable']!r}, "
                f"{given['--readable']!r}, {given['--protect']!r}, {given['--allow'][-1]!r}))")
        environment = base if base is not None else {**os.environ, "FACTORY_ISOLATION": "off"}
        return package_probe(runner, call, env={**environment, **(env or {})})
    linked = ("--writable", "/home/p/product/epics", "--readable", "/home/p/.agents/factory",
              "--protect", "/home/p/.agents/factory", "--protect", "/home/p/.dca-factory/evidence")
    claude_line, codex_line = invocation("claude", *linked), invocation("codex", *linked)
    checkout_line = invocation("claude", "--protect", "/home/p/.agents/factory")
    check("runner: Claude reads the pipeline and the evidence through --add-dir and may not edit them; Codex gets "
          "the writable folders alone; in the checkout the deny rules stand all the same",
          "--add-dir /home/p/product/epics" in claude_line and "--add-dir /home/p/.agents/factory" in claude_line
          and "Edit(//home/p/.agents/factory/**)" in claude_line
          and "Edit(//home/p/.dca-factory/evidence/**)" in claude_line
          and "--add-dir /home/p/product/epics" in codex_line and ".agents/factory" not in codex_line
          and "--disallowedTools" not in codex_line
          and "--add-dir" not in checkout_line and "Edit(//home/p/.agents/factory/**)" in checkout_line
          and claude_line.endswith('"$prompt"') and codex_line.endswith('"$prompt"'),
          [claude_line, codex_line, checkout_line])

    # every tool against its real binary where one is installed: each flag its record passes is in the binary's help;
    # a binary not installed here is named, not probed
    for tool in ("claude", "codex", "opencode"):
        probe = subprocess.run([sys.executable, cli_of(runner), "--tool-probe", tool], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
        if probe.returncode == 3:
            check(f"tools: {tool} is not installed here — its record is not probed", True)
        else:
            check(f"tools: {tool} — every flag a stage needs is in this binary's help, an isolation flag it lacks is named",
                  probe.returncode == 0, probe.stdout.strip())
    for root in throwaway():
        build_project(root)
        copy_scripts(runner, root)
        lacking = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                             env=dict(os.environ, FACTORY_TOOL_HELP_CLAUDE="  -p, --print\n  --model <model>\n"))
        claude_help = ("  -p, --print\n  --permission-mode <mode>\n  --output-format <format>\n  --verbose\n  --model <model>\n"
                       "  --add-dir <directories...>\n  --allowedTools, --allowed-tools <tools...>\n"
                       "  --disallowedTools, --disallowed-tools <tools...>\n  --setting-sources <sources>\n"
                       "  --tools <tools...>\n  --exclude-dynamic-system-prompt-sections\n"
                       "  --settings <file-or-json>\n")
        bare = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                          env=dict(os.environ, FACTORY_TOOL_HELP_CLAUDE=claude_help))
        flags = [line.split("tool flags:", 1)[1].strip() for line in bare[1].splitlines() if "tool flags:" in line]
        check("tools: a binary that lacks a flag a stage needs stops the run before the first stage, named",
              lacking[0] == 2 and "does not name" in lacking[1] and "--add-dir" in lacking[1]
              and "── stage" not in lacking[1], lacking[1][-300:])
        check("tools: an isolation flag the binary lacks is left out of every stage and named at the start",
              bare[0] == 0 and "claude knows no --strict-mcp-config" in bare[1] and flags
              and all("--strict-mcp-config" not in f and "--setting-sources project" in f
                      and "blockReadsOutsideWorkingDirectories" in f for f in flags),
              bare[1][-300:])

    # OpenCode runs a server of its own (attached to the background service, it would take that process's
    # configuration) and reads an empty configuration folder of the pipeline's (it has no flag that keeps the
    # person's setup out); a folder the person names wins, and FACTORY_ISOLATION=off drops it
    plain = invocation("opencode", base={k: v for k, v in os.environ.items() if k != "OPENCODE_CONFIG_DIR"})
    own = invocation("opencode", env={"FACTORY_ISOLATION": "on", "OPENCODE_CONFIG_DIR": "/mine"})
    check("tools: OpenCode runs --standalone with an empty configuration folder of the pipeline's — the person's "
          "named folder wins, and isolation off drops it",
          "opencode run --standalone" in plain and re.search(r"^OPENCODE_CONFIG_DIR=\S+ ", plain) is not None
          and "--pure" not in plain and "OPENCODE_CONFIG_DIR" not in own
          and "OPENCODE_CONFIG_DIR" not in invocation("opencode"), [plain.strip(), own])

    # OpenCode, where the person switches it on, gets the same shell list and the same protected folders through its
    # permission block; a block the person set is theirs and is handed over unchanged
    allow = ("--allow", "Bash(python3 .agents/factory/story-gate.py:*),Bash(git status:*),Bash(grep:*)")
    block_of = lambda line: shlex.split(line)[0].split("=", 1)[1] if line.startswith("OPENCODE_CONFIG_CONTENT=") else None
    worktree = {"FACTORY_HOME": "/home/p"}
    default = block_of(invocation("opencode", *allow, *linked, env={"OPENCODE_CONFIG_CONTENT": "", **worktree}))
    off = block_of(invocation("opencode", *allow, *linked, env={"FACTORY_OPENCODE_PERMISSIONS": "off",
                                                               "OPENCODE_CONFIG_CONTENT": ""}))
    on = block_of(invocation("opencode", *allow, *linked, env={"FACTORY_OPENCODE_PERMISSIONS": "on",
                                                              "OPENCODE_CONFIG_CONTENT": "", **worktree}))
    mine = block_of(invocation("opencode", *allow, *linked, env={"FACTORY_OPENCODE_PERMISSIONS": "on",
                                                                "OPENCODE_CONFIG_CONTENT": '{"x":1}'}))
    try:
        block = json.loads(on or "").get("permission", {})
    except ValueError:
        block = {}
    check("runner: OpenCode's permission block, on unless switched off, denies every shell head but the list and every edit "
          "under the protected folders, named relative to the project (an absolute edit rule matches nothing there) and "
          "refused as external folders by their path in a worktree; off, nothing; the person's own block wins",
          off == "" and default == on and mine == '{"x":1}' and block.get("bash", {}).get("*") == "deny"
          and block.get("bash", {}).get("git status*") == "allow"
          and block.get("edit", {}).get(".agents/factory/**") == "deny"
          and block.get("edit", {}).get(".dca-factory/evidence/**") == "deny"
          and not any(key.startswith("/") for key in block.get("edit", {}))
          and block.get("edit", {}).get("*") == "allow"
          and block.get("external_directory", {}).get("/home/p/product/epics/**") == "allow"
          and block.get("external_directory", {}).get("/home/p/.agents/factory/**") == "deny",
          [off, on, mine])

    # 4. the round counter is a file, and it counts up
    for root in throwaway():
        os.makedirs(os.path.join(root, ".dca-factory", "runs", "STORY-1"))
        counted = subprocess.run(
            [sys.executable, "-c", PACKAGE_PROBE + "import os\nrun = pkg.Run(pkg.run_options([]), os.getcwd(), "
             "'.dca-factory/runs')\nprint(run.bump_rounds('STORY-1'), run.bump_rounds('STORY-1'))", cli_of(runner)],
            cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.split()
        check("runner: the round counter is a file and counts up", counted == ["1", "2"],
              f"got {counted}")

    # 1s. installing from a plugin cache, re-installing copies, and what an install leaves for git
    def cache_fixture(home, with_core=True):
        """A Claude plugin cache: `<plugin>/<version>/skills`, two versions of the pipeline and of a neighbour."""
        cache = os.path.join(home, ".claude", "plugins", "cache", "m")
        pipeline = os.path.normpath(os.path.join(os.path.dirname(runner), "..", ".."))
        for plugin, version in (("dca-factory", "0.1.0"), ("dca-factory", "0.2.0"), ("dca-core", "0.1.0"),
                                ("dca-core", "0.2.0")):
            if plugin == "dca-core" and not with_core:
                continue
            folder = os.path.join(cache, plugin, version)
            os.makedirs(os.path.join(folder, ".claude-plugin"))
            write_file(folder, ".claude-plugin/plugin.json", json.dumps({"name": plugin, "version": version}))
            if plugin == "dca-factory" and version == "0.2.0":
                shutil.copytree(pipeline, os.path.join(folder, "skills"), symlinks=True)
            else:
                name = "dca-modelling" if plugin == "dca-core" else "factory-status"
                write_file(folder, f"skills/{name}/SKILL.md",
                           f"---\nname: {name}\ndescription: {plugin} {version}\n---\n")
        return os.path.join(cache, "dca-factory", "0.2.0", "skills")
    if SYMLINKS:
        for root, home in throwaway(2):
            build_project(root, profile=PROFILE + "carrier.build: dca-modelling\n")
            cached = cache_fixture(home)
            run_setup(runner, root, "--tool", "codex", "--from", shell_path(cached), "--link", env={"HOME": home})
            skills = os.path.join(root, ".codex", "skills")
            targets = {e: os.path.realpath(os.path.join(skills, e)) for e in os.listdir(skills)} \
                if os.path.isdir(skills) else {}
            check("install: from a plugin cache the neighbours' newest versions are linked, never an older "
                  "version of the pipeline itself",
                  targets.get("dca-modelling", "").endswith(os.path.join("dca-core", "0.2.0", "skills", "dca-modelling"))
                  and not any(os.sep + "0.1.0" + os.sep in t for t in targets.values()),
                  {k: v[-40:] for k, v in targets.items() if "0.1.0" in v or k == "dca-modelling"})
    for root, home in throwaway(2):
        build_project(root, profile=PROFILE + "carrier.build: dca-modelling\n")
        cached = cache_fixture(home)
        run_setup(runner, root, "--tool", "claude", "--from", shell_path(cached), "--copy", env={"HOME": home})
        shutil.rmtree(os.path.join(home, ".claude", "plugins", "cache", "m", "dca-core"))
        code, output = run_runner(os.path.join(root, ".agents", "factory", "factory.sh"), root, "update",
                                  "--from", shell_path(cached), env={"HOME": home})
        carrier_copy = os.path.join(root, ".claude", "skills", "dca-modelling", "SKILL.md")
        manifest = os.path.join(root, ".claude", "skills", ".dca-factory-skills")
        check("copies: a copied carrier survives an update, also when no neighbour has it any more",
              code == 0 and os.path.isfile(carrier_copy)
              and "dca-modelling" in open(manifest, encoding="utf-8").read().split(), output.strip().splitlines()[-4:])
    for root in throwaway():
        build_project(root)
        shells = [b for b in ("/bin/bash",) if os.path.isfile(b)] or [BASH]
        in_git(root)
        completed = subprocess.run([shells[0], runner, "setup", "--tool", "none"], cwd=root, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace")
        check("setup: `--tool none` writes gate, runner and hook — also under the system bash",
              completed.returncode == 0 and os.path.isfile(os.path.join(root, ".agents", "factory", "story-gate.py")),
              f"{shells[0]}: exit {completed.returncode}; {(completed.stderr or completed.stdout).strip()[-200:]}")
    for root in throwaway():
        build_project(root)
        in_git(root)
        with open(os.path.join(root, ".gitignore"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("build/")                                 # no newline at the end
        run_setup(runner, root, "--tool", "none")
        code, output = run_setup(runner, root, "--tool", "none")
        ignores = open(os.path.join(root, ".gitignore"), encoding="utf-8").read().splitlines()
        write_file(root, "src/.DS_Store", "finder")
        ignored = subprocess.run(["git", "check-ignore", "-q", "src/.DS_Store"], cwd=root).returncode == 0
        check("install: `.gitignore` keeps the files a file manager drops out of git — once, the last line whole",
              ignores[:1] == ["build/"] and ignores.count(".DS_Store") == 1 and ignores.count("Thumbs.db") == 1
              and ignored and "file manager" not in output, f"{ignores} | src/.DS_Store ignored: {ignored}")
        write_file(root, ".dca-factory/evidence/STORY-1/journal.tsv", "event\n")
        write_file(root, ".dca-factory/evidence/STORY-1/builder.101500.out", "{}\n")
        write_file(root, ".dca-factory/runs/STORY-1/plan.md", "# Plan\n")
        ignored_ = lambda rel: subprocess.run(["git", "check-ignore", "-q", rel], cwd=root).returncode == 0
        protocol = ignored_(".dca-factory/evidence/STORY-1/builder.101500.out") and ignored_(".dca-factory/runs/STORY-1/plan.md")
        journal = not ignored_(".dca-factory/evidence/STORY-1/journal.tsv")
        write_file(root, ".dca-factory/theme/theme.css", ":root {}\n")
        theme = not ignored_(".dca-factory/theme/theme.css")
        check("install: `.gitignore` keeps the pipeline's own protocol (`.dca-factory/`) out of git and lets the story "
              "journals (WP-150) and the page's theme (WP-180) in — once",
              ignores.count("/.dca-factory/*") == 1 and "/.dca-factory" not in ignores and protocol and journal and theme
              and ignores.count("!/.dca-factory/theme/") == 1 and "own protocol" not in output and "journals" not in output,
              f"{ignores} | protocol ignored: {protocol}, journal in git: {journal}, theme in git: {theme}")
    for root in throwaway():
        build_project(root)
        in_git(root)
        write_file(root, ".gitignore", "build/\n/.dca-factory/runs/\n")      # the project commits its evidence
        run_setup(runner, root, "--tool", "none")
        ignores = open(os.path.join(root, ".gitignore"), encoding="utf-8").read().splitlines()
        check("install: a `.gitignore` that names `.dca-factory` itself is the project's choice — left as it is",
              "/.dca-factory/runs/" in ignores and not any(line.rstrip("/") == "/.dca-factory" for line in ignores),
              ignores)
    for root in throwaway():
        build_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run(["git", "config", "core.hooksPath", ".husky"], cwd=root, capture_output=True)
        with open(os.path.join(root, ".gitattributes"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write("*.png binary")                          # no newline at the end
        code, output = run_setup(runner, root, "--tool", "claude")
        hooks = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=root, capture_output=True,
                               text=True).stdout.strip()
        attributes = open(os.path.join(root, ".gitattributes"), encoding="utf-8").read().splitlines()
        check("install: another hook manager's `core.hooksPath` is kept, and the install says how to chain",
              hooks == ".husky" and "left as it is" in output, f"hooksPath {hooks!r}")
        check("install: `.gitattributes` without a final newline keeps its last line whole",
              attributes[:1] == ["*.png binary"] and any(l.startswith(".dca-factory/evidence/**") for l in attributes), attributes)
        for command in (["add", "-A"], ["reset", "-q", "--", ".claude"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        staged = subprocess.run([sys.executable, os.path.join(root, ".agents", "factory", "story-gate.py"), "--change",
                                 "--staged", "--checks", "compile"], cwd=root, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        check("hook: right after a link install the commit check does not refuse the tool folders it left untracked",
              "gate:fail snapshot" not in staged.stdout and os.path.exists(os.path.join(root, ".claude", "skills")),
              [l for l in staged.stdout.splitlines() if "snapshot" in l][:2])
    for root in throwaway():
        env = backlog_fixture(root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in", "--max-stages", "x",
                                  env=env)
        check("runner: `run` refuses a --max-stages that is not a number, before any stage",
              code == 2 and invocations(root) == [], f"exit {code}")
    if os.name != "nt":
        for root in throwaway():
            env = backlog_fixture(root)
            subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
            lock = os.path.join(root, ".git", "dca-factory-worker.lock")
            process = subprocess.Popen([BASH, runner, "run", "--story", "STORY-2", "--tool", "stand-in"], cwd=root,
                                       env=dict(os.environ, FACTORY_TOOL_CMD="sleep 6"),
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            # Wait for the stage itself to be under way — the claim taken and the stage's start in the
            # journal — rather than for a fixed time a loaded machine does not keep.
            journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv"))
            deadline = time.time() + 20
            while time.time() < deadline and not (
                    os.path.exists(lock) and os.path.isfile(live_journal(journal))
                    and "stage-start" in open(live_journal(journal), encoding="utf-8", errors="replace").read()):
                time.sleep(0.1)
            time.sleep(0.3)
            process.terminate()
            time.sleep(0.8)
            held_while_running = os.path.exists(lock)
            process.communicate(timeout=30)
            check("runner: a TERM while a stage runs gives the checkout back only after that stage has ended",
                  held_while_running and not os.path.exists(lock) and process.returncode == 143,
                  f"held while running {held_while_running}, released {not os.path.exists(lock)}, "
                  f"exit {process.returncode}")
        # a stage past its time limit is stopped, with what it started, and named; the journal says why it ended
        for limit_env, profile_line in (({"FACTORY_STAGE_TIMEOUT": "2"}, ""), ({}, "stageTimeout: 2s\n")):
            for root in throwaway():
                env = backlog_fixture(root)
                subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
                if profile_line:
                    with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
                        handle.write(profile_line)
                began = time.time()
                code, output = run_runner(runner, root, "run", "--story", "STORY-2", "--tool", "stand-in",
                                          env=dict(limit_env, FACTORY_TOOL_CMD="sleep 30"))
                journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv"))
                ended = open(journal, encoding="utf-8").read() if os.path.isfile(journal) else ""
                check(f"runner: a stage past its time limit ({'FACTORY_STAGE_TIMEOUT' if limit_env else 'the profile'}"
                      ") is stopped and named, and the journal says it timed out",
                      code == 1 and time.time() - began < 25 and "ran past its time limit of 2s" in output
                      and "exit=timeout" in ended
                      and not os.path.exists(os.path.join(root, ".git", "dca-factory-worker.lock")),
                      f"exit {code}; {time.time() - began:.0f}s; {output.strip()[-300:]}")
        # an interrupt stops the stage's tool too, and the checkout is given back at once
        for root in throwaway():
            env = backlog_fixture(root)
            subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
            lock = os.path.join(root, ".git", "dca-factory-worker.lock")
            marker = os.path.join(root, "tool-finished")
            process = subprocess.Popen([BASH, runner, "run", "--story", "STORY-2", "--tool", "stand-in"], cwd=root,
                                       env=dict(os.environ, FACTORY_TOOL_CMD=f"sleep 8; touch {shell_path(marker)}"),
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-2", "journal.tsv"))
            deadline = time.time() + 20
            while time.time() < deadline and not (
                    os.path.exists(lock) and os.path.isfile(live_journal(journal))
                    and "stage-start" in open(live_journal(journal), encoding="utf-8", errors="replace").read()):
                time.sleep(0.1)
            time.sleep(0.5)
            began = time.time()
            process.send_signal(signal.SIGINT)
            output = process.communicate(timeout=30)[0].decode("utf-8", errors="replace")
            took = time.time() - began
            time.sleep(8)
            check("runner: an interrupt stops the running stage's tool and gives the checkout back at once (exit 130)",
                  process.returncode == 130 and took < 7 and not os.path.exists(lock) and not os.path.exists(marker),
                  f"exit {process.returncode}; {took:.1f}s; lock {os.path.exists(lock)}; tool ran on "
                  f"{os.path.exists(marker)}; {output.strip()[-200:]}")

    # 5. install leaves live links from a checkout, one per skill, never the whole folder
    source = shell_path(os.path.normpath(os.path.join(os.path.dirname(runner), "..", "..")))
    for root in throwaway():
        build_project(root)
        code, output = run_setup(runner, root, "--tool", "claude", "--from", source)
        target = os.path.join(root, ".claude", "skills")
        if SYMLINKS:
            link = os.path.join(target, "factory-run")
            check("install: from a checkout the pipeline's skills are live links for Claude Code, one per skill",
                  os.path.isdir(target) and not os.path.islink(target) and os.path.islink(link)
                  and os.path.realpath(link) == os.path.realpath(os.path.join(source, "factory-run")),
                  f"{target} → {os.path.realpath(link) if os.path.exists(link) else 'missing'}")
        else:
            # No symlinks for this account: the install copies and says so, rather than failing
            # on a link this machine cannot make.
            check("install: without symlinks the skills are copied, and the install says why",
                  os.path.isdir(os.path.join(target, "factory-run")) and not os.path.islink(target)
                  and "copied" in output,
                  [l for l in output.splitlines() if "skills" in l][:2])
        check("install: the gate is copied into the project, where every tool and CI can call it",
              os.path.isfile(os.path.join(root, ".agents", "factory", "story-gate.py")))
        project_runner = os.path.join(root, ".agents", "factory", "factory.sh")
        status_code, status_out = run_runner(project_runner, root, "status") if os.path.isfile(project_runner) \
            else (None, "")
        all_code, all_out = run_runner(project_runner, root, "status", "--all") if os.path.isfile(project_runner) \
            else (None, "")
        epic_code, epic_out = run_runner(project_runner, root, "status", "--epic", "sample") \
            if os.path.isfile(project_runner) else (None, "")
        check("install: the runner is copied beside the gate, and `factory.sh status` works from there — short, "
              "`--all` the whole table, `--epic` one epic",
              status_code == 0 and "Waiting for you" in status_out and "Next in line" in status_out
              and "Backlog" not in status_out and all_code == 0 and "Backlog" in all_out
              and epic_code == 0 and "A sample epic" in epic_out,
              f"exit {status_code}/{all_code}/{epic_code}; {status_out[:120]}")
        usage_code, usage_out = run_runner(project_runner, root, "status", "--usage") if os.path.isfile(project_runner) \
            else (None, "")
        check("install: `factory.sh status --usage` passes on to the gate", usage_code == 0 and "Tokens" in usage_out,
              f"exit {usage_code}; {usage_out[:120]}")
        check("install: a stack profile is written when the project has none",
              os.path.isfile(os.path.join(root, "dca-factory.profile.yaml")))
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "codex", "--from", source)
        entries = os.listdir(os.path.join(root, ".codex", "skills"))
        pipeline = {"factory-run", "factory-backlog", "factory-setup",
                    "factory-decisions", "factory-status", "factory-update", "factory-help"}
        check("install: a tool without plugins also gets the craft the profile may name",
              pipeline.issubset(set(entries)) and len(entries) > len(pipeline),
              f"{len(entries)} skills: {sorted(entries)[:6]}…")
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", source, "--copy")
        target = os.path.join(root, ".claude", "skills", "factory-run")
        check("install --copy: a real copy for a project with no source to point at",
              os.path.isdir(target) and not os.path.islink(target))

    failed = [name for name, ok, _ in results if not ok]
    print(f"\nverify: {len(results) - len(failed)}/{len(results)} runner cases behaved as specified")
    return failed

# --- setup: the presets, the check and the write ------------------------------------------------
# What a build tool looks like is data (templates/presets/). These cases hold the profile the
# presets write to what the installer wrote before they existed — byte for byte in every active
# line — and the one change made on purpose: Gradle's test commands (`test:`, `e2eTest:`) carry
# `--rerun`, because an up-to-date task writes no new report and a required suite would prove nothing.

PRESET_FIXTURES = {
    "gradle": {"gradlew": "#!/bin/sh\n", "build.gradle": "plugins { id 'java' }\n"},
    "gradle-playwright": {"build.gradle.kts":
                          'dependencies { testImplementation("com.microsoft.playwright:playwright:1.62.0") }\n'},
    "gradle-playwright-e2e": {"build.gradle": "plugins { id 'java' }\napply from: \"gradle/plugins/test-e2e.gradle\"\n",
                              "gradle/plugins/test-e2e.gradle":
                                  "tasks.register('test-e2e', Test)\n"
                                  "dependencies { testE2eImplementation 'com.microsoft.playwright:playwright:1.62.0' }\n"},
    "gradle-conventions": {"gradlew": "#!/bin/sh\n",
                           ".agents/dca/conventions.md": "Run `./gradlew archTest` for the architecture rules.\n"},
    "gradle-integration": {"gradlew": "#!/bin/sh\n", "build.gradle": "apply from: 'gradle/plugins/test-integration.gradle'\n",
                           "gradle/plugins/test-integration.gradle": "tasks.register('test-integration', Test)\n"},
    "maven": {"pom.xml": "<project/>\n"},
    "maven-integration": {"pom.xml": "<project><source>src/test-integration/java</source></project>\n"},
    "dotnet-integration": {"App.sln": "\n", "tests/App.IntegrationTests/App.IntegrationTests.csproj": "<Project/>\n"},
    "maven-playwright": {"pom.xml": "<project><dependency>com.microsoft.playwright</dependency></project>\n"},
    "dotnet": {"App.sln": "\n"},
    # a unit project of its own: `test:` runs it, not the whole solution
    "dotnet-unit": {"App.sln": "\n", "tests/App.UnitTests/App.UnitTests.csproj": "<Project/>\n"},
    # every level a project of its own: no command runs another level's tests a second time
    "dotnet-levels": {"App.sln": "\n", "tests/App.UnitTests/App.UnitTests.csproj": "<Project/>\n",
                      "tests/App.IntegrationTests/App.IntegrationTests.csproj": "<Project/>\n",
                      "tests/App.ArchitectureTests/App.ArchitectureTests.csproj": "<Project/>\n",
                      "tests/App.E2E/App.E2E.csproj": '<Project><PackageReference Include="Microsoft.Playwright" /></Project>\n'},
    "dotnet-playwright": {"App.sln": "\n", "tests/App.E2E/App.E2E.csproj":
                          '<Project><PackageReference Include="Microsoft.Playwright" /></Project>\n'},
    "pytest-ini": {"pytest.ini": "[pytest]\n"},
    "pytest-pyproject": {"pyproject.toml": "[tool.pytest.ini_options]\n"},
    "pytest-setupcfg": {"setup.cfg": "[pytest]\n"},
    # the DCA rule suite for Python is the architecture governance; ruff formats
    "pytest-dca-ruff": {"pyproject.toml": "[tool.pytest.ini_options]\n\n[tool.dca]\nbase-package = \"app\"\n\n[tool.ruff]\n"},
    # a project uv manages runs its tools in its own environment
    "pytest-uv": {"pyproject.toml": "[tool.pytest.ini_options]\n", "uv.lock": "version = 1\n"},
    "npm-playwright": {"package.json": '{"devDependencies": {"@playwright/test": "1.62.0"}}\n'},
    # cargo-nextest with a junit path: the report is the evidence; plain cargo: the exit code is
    "cargo-nextest": {"Cargo.toml": "[workspace]\n", ".config/nextest.toml": '[profile.ci.junit]\npath = "junit.xml"\n'},
    "cargo-nextest-e2e": {"Cargo.toml": "[workspace]\n", ".config/nextest.toml": '[profile.ci.junit]\npath = "junit.xml"\n',
                          "crates/e2e/Cargo.toml": '[package]\nname = "e2e"\n'},
    "cargo": {"Cargo.toml": "[package]\n"},
    # the DCA rule suite for Rust is the architecture governance; with nextest its tests run by name
    "cargo-dca": {"Cargo.toml": "[workspace]\n", "crates/arch/Cargo.toml": '[dev-dependencies]\ndca-rules = "0.1"\n'},
    "cargo-nextest-dca": {"Cargo.toml": "[workspace]\n", ".config/nextest.toml": '[profile.ci.junit]\npath = "junit.xml"\n',
                          "crates/arch/Cargo.toml": '[dev-dependencies]\ndca-rules = "0.1"\n'},
    "empty": {},
}
_GRADLE = ['compile: ./gradlew testClasses', 'test: ./gradlew test --rerun', 'e2eTest: ./gradlew test --rerun',
           'filterFlag: --tests', 'filterFormat: "{class}.{method}"', 'architecture: ./gradlew test-architecture']
_MAVEN = ['compile: ./mvnw test-compile', 'test: ./mvnw test', 'e2eTest: ./mvnw test', 'filterFlag: -Dtest',
          'filterFormat: "{class}#{method}"', 'architecture: ./mvnw -Dtest=*ArchitectureTest test',
          'filterJoin: ","']
_DOTNET = ['compile: dotnet build', 'test: dotnet test --logger trx', 'e2eTest: dotnet test --logger trx',
           'filterFlag: --filter', 'filterFormat: "FullyQualifiedName~{class}.{method}"',
           'architecture: dotnet test --filter FullyQualifiedName~Architecture', 'filterJoin: "|"', 'covers.test: **']
_PYTEST = ['test: {py} -m pytest -q --junitxml=test-results/pytest.xml',
           'e2eTest: {py} -m pytest -q --junitxml=test-results/pytest.xml', 'filterFormat: "{file}::{method}"',
           'covers.test: **']
PRESET_GOLDEN = {
    "gradle": _GRADLE,
    "gradle-playwright": _GRADLE + ["browser: playwright"],
    "gradle-playwright-e2e": [_GRADLE[0] + " testE2eClasses", _GRADLE[1], "e2eTest: ./gradlew test-e2e --rerun"]
                             + _GRADLE[3:] + ["browser: playwright"],
    "gradle-conventions": _GRADLE[:5] + ["architecture: ./gradlew archTest"],
    "gradle-integration": _GRADLE + ["test.integration: ./gradlew test-integration --rerun"],
    "maven": _MAVEN,
    "maven-integration": _MAVEN + ["test.integration: ./mvnw test", "covers.test.integration: src/test-integration/"],
    "dotnet-integration": _DOTNET + ["test.integration: dotnet test tests/App.IntegrationTests --logger trx"],
    "maven-playwright": _MAVEN + ["browser: playwright"],
    "dotnet": _DOTNET,
    "dotnet-unit": _DOTNET[:1] + ["test: dotnet test tests/App.UnitTests --logger trx"] + _DOTNET[2:-1],
    "dotnet-levels": _DOTNET[:1] + ["test: dotnet test tests/App.UnitTests --logger trx",
                                    "e2eTest: dotnet test tests/App.E2E/App.E2E.csproj --logger trx"] + _DOTNET[3:5]
                     + ["architecture: dotnet test tests/App.ArchitectureTests", _DOTNET[6], "browser: playwright",
                        "test.integration: dotnet test tests/App.IntegrationTests --logger trx"],
    "dotnet-playwright": _DOTNET[:2] + ["e2eTest: dotnet test tests/App.E2E/App.E2E.csproj --logger trx"]
                         + _DOTNET[3:] + ["browser: playwright"],
    "pytest-ini": _PYTEST, "pytest-pyproject": _PYTEST, "pytest-setupcfg": _PYTEST,
    "pytest-uv": [l.replace("{py}", "uv run python") for l in _PYTEST],
    "pytest-dca-ruff": _PYTEST[:3] + ["architecture: {py} -m dca_rules && {py} -m mypy",
                                      "format: {py} -m ruff format --check .", "formatFix: {py} -m ruff format .",
                                      "covers.test: **"],
    "npm-playwright": ["browser: playwright"],
    "cargo-nextest": ["compile: cargo build --workspace --all-targets",
                      'test: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(lib) | kind(bin)"',
                      'e2eTest: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(test)"', "filterFlag: -E",
                      'filterFormat: "test(/(^|::){method}$/)"', "format: cargo fmt --all --check", "formatFix: cargo fmt --all",
                      'test.integration: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(test)"',
                      "testReport: target/nextest/ci/junit.xml", "covers.test: **"],
    "cargo": ["compile: cargo build --workspace --all-targets", "test: cargo test --workspace",
              "e2eTest: cargo test --workspace", 'filterFormat: "{method}"', "format: cargo fmt --all --check",
              "formatFix: cargo fmt --all", "testEvidence: exit-code", "covers.test: **", "integration: none"],
    "cargo-dca": ["compile: cargo build --workspace --all-targets", "test: cargo test --workspace",
                  "e2eTest: cargo test --workspace", 'filterFormat: "{method}"',
                  "architecture: cargo test --workspace dca_",
                  "lint: cargo clippy --workspace --all-targets -- -D clippy::disallowed_types -D clippy::disallowed_methods",
                  "format: cargo fmt --all --check", "formatFix: cargo fmt --all", "testEvidence: exit-code",
                  "covers.test: **", "integration: none"],
    "cargo-nextest-dca": ["compile: cargo build --workspace --all-targets",
                          'test: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(lib) | kind(bin)"',
                          'e2eTest: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(test)"', "filterFlag: -E",
                          'filterFormat: "test(/(^|::){method}$/)"',
                          'architecture: cargo nextest run --workspace --profile ci -E "test(/^dca_[a-z]+_[0-9]+$/)"',
                          "lint: cargo clippy --workspace --all-targets -- -D clippy::disallowed_types -D clippy::disallowed_methods",
                          "format: cargo fmt --all --check", "formatFix: cargo fmt --all",
                          'test.integration: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(test)"',
                          "testReport: target/nextest/ci/junit.xml", "covers.test: **"],
    "cargo-nextest-e2e": ["compile: cargo build --workspace --all-targets",
                          'test: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(lib) | kind(bin)"',
                          'e2eTest: cargo nextest run --workspace --profile ci --no-tests=pass -E "package(e2e)"', "filterFlag: -E",
                          'filterFormat: "test(/(^|::){method}$/)"', "format: cargo fmt --all --check",
                          "formatFix: cargo fmt --all",
                          'test.integration: cargo nextest run --workspace --profile ci --no-tests=pass -E "kind(test) & !package(e2e)"',
                          "testReport: target/nextest/ci/junit.xml", "covers.test: **",
                          "covers.e2eTest: e2e/** crates/e2e/**"],
    "empty": [],
}

#: The `required:` line setup writes from what it detected (WP-228): every level, the architecture and the format
#: check — a browser suite stays out. Compared apart from the other lines: the template's slot decides its place.
PRESET_REQUIRED = {
    "gradle": "compile test architecture", "gradle-playwright": "compile test architecture",
    "gradle-conventions": "compile test architecture", "gradle-integration": "compile test test.integration architecture",
    "maven": "compile test architecture", "maven-playwright": "compile test architecture",
    "maven-integration": "compile test test.integration architecture",
    "dotnet": "compile test architecture", "dotnet-playwright": "compile test architecture",
    "dotnet-integration": "compile test test.integration architecture",
    "dotnet-levels": "compile test test.integration architecture",
    "cargo": "compile test format", "cargo-dca": "compile test architecture lint format",
    "cargo-nextest": "compile test test.integration e2eTest format",
    "cargo-nextest-e2e": "compile test test.integration e2eTest format",
    "cargo-nextest-dca": "compile test test.integration e2eTest architecture lint format",
}


def active_lines(path):
    if not os.path.isfile(path):
        return None
    return [l for l in open(path, encoding="utf-8").read().splitlines() if l.strip() and not l.startswith("#")]


def tree_digest(root):
    """Every file's content under root, for "changed no file" — the tool folders' links included."""
    seen = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            path = os.path.join(folder, name)
            try:
                seen[os.path.relpath(path, root)] = hashlib.sha256(open(path, "rb").read()).hexdigest() \
                    if not os.path.islink(path) else "link:" + os.readlink(path)
            except OSError:
                seen[os.path.relpath(path, root)] = "?"
    return seen


# A command line the docs show: the program, then its words up to the end of the code span or a `#` comment.
DOC_COMMAND = re.compile(r"(factory\.sh|story-gate\.py|factory-cli\.py)\b([^`#]*)")
# The runner's subcommands that hand their flags on — to the cli, the gate or the fixture suite — beside its own.
PASSED_ON = {"backlog": "cli", "decisions": "cli", "follow": "cli", "help": "cli", "discover": "cli",
             "up": "cli", "down": "cli", "serve": "cli", "request": "cli", "requests": "cli", "rules": "cli",
             "lessons": "cli", "check": "gate", "verify": "verify"}


def shell_flags(text):
    """The flags `factory.sh`'s command line reads itself: each word it compares a flag with — `word == "--x"`,
    `word in ("--x", "--y")`, `args[:1] == ["--x"]` —, not the ones it hands on to the cli or the gate."""
    compared = re.findall(r'word == "(--[\w-]+)"', text) + re.findall(r'args\[:1\] == \["(--[\w-]+)"\]', text)
    for group in re.findall(r"word in \(([^)]*)\)", text):
        compared += re.findall(r'"(--[\w-]+)"', group)
    return set(compared)


def doc_unknown_flags(text, accepted):
    """Every `--flag` the text shows in a command line of factory.sh, story-gate.py or factory-cli.py that the
    program does not accept; `accepted` maps sh, gate, cli and verify to their flags."""
    spans, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif fenced:
            spans.append(line)
        else:
            spans += re.findall(r"`([^`]+)`", line)
    unknown = set()
    for span in spans:
        for program, rest in DOC_COMMAND.findall(span):
            words = rest.split()
            if program == "factory.sh":
                known = accepted["sh"] | accepted.get(PASSED_ON.get(words[0] if words else ""), set())
            else:
                known = accepted["gate" if program == "story-gate.py" else "cli"]
            unknown |= {f"{program} {flag}" for flag in re.findall(r"(?<![\w-])(--[a-z][\w-]*)", rest)
                        if flag not in known}
    return sorted(unknown)


def verify_setup(runner, verbose=False):
    results = []

    def check(name, ok, detail=""):
        results.append((name, ok, detail))
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok and detail:
            print(f"          {detail}")

    source = shell_path(os.path.normpath(os.path.join(os.path.dirname(runner), "..", "..")))
    profile_of = lambda root: os.path.join(root, "dca-factory.profile.yaml")
    project_runner = lambda root: os.path.join(root, ".agents", "factory", "factory.sh")

    def fixture(root, files):
        for path, text in files.items():
            write_file(root, path, text)

    # the pipeline alone, with no method plugin beside it: what the presets write, no carrier line
    lone_home = tempfile.mkdtemp()
    lone = shell_path(os.path.join(lone_home, "plugins", "dca-factory", "skills"))
    shutil.copytree(source, lone, symlinks=True)

    # item 2: the golden profiles, before and after the presets
    python = None
    for name, files in PRESET_FIXTURES.items():
        for root in throwaway():
            fixture(root, files)
            code, output = run_setup(runner, root, "--tool", "none", "--from", lone)
            lines = active_lines(profile_of(root)) or []
            if python is None:
                python = next((l.split()[1] for l in lines if l.startswith("test:") and "pytest" in l), None)
            template = open(os.path.join(source, "factory-run", "templates", "factory.profile.yaml.tmpl"),
                            encoding="utf-8").read()
            wanted = ["contract: " + re.search(r"^contract: (\d+)", template, re.M).group(1)]
            # the template's own policy lines, as it writes them into every new profile
            wanted += re.findall(r"^release: \S+$", template, re.M)
            wanted += [l.replace("{py}", python or "python3") for l in PRESET_GOLDEN[name]]
            # what judges a stage beside the profile (WP-190): the hook folder the installer made, and what the
            # fixture holds of the architecture suite's selection
            wanted += ["guarded: " + PRESET_GUARDED.get(name, ".githooks/**")]
            required = [l for l in lines if l.startswith("required:")]
            lines = [l for l in lines if not l.startswith("required:")]
            want_required = [f"required: {PRESET_REQUIRED[name]}"] if name in PRESET_REQUIRED else None
            check(f"presets: the {name} fixture gets the profile the installer wrote before the presets",
                  code == 0 and lines == wanted and (want_required is None or required == want_required),
                  f"exit {code}; got {lines} {required}; want {wanted} {want_required}")

    # a profile without an integration level is named until someone decides one
    for name, want in (("gradle", True), ("gradle-integration", False)):
        for root in throwaway():
            fixture(root, PRESET_FIXTURES[name])
            run_setup(runner, root, "--tool", "none", "--from", lone)
            checked = run_setup(runner, root, "--check")[1]
            check(f"setup: --check {'names' if want else 'does not name'} a missing integration level ({name})",
                  ("no integration level" in checked or "? integration level" in checked) == want, checked.strip()[-400:])

    # a browser suite outside `required:` is named: no gate would run it whole
    for extra, want in (("e2eTest: ./gradlew test-e2e --rerun\nrequired: compile test\n", True),
                        ("e2eTest: ./gradlew test-e2e --rerun\nrequired: compile test e2eTest\n", False),
                        ("e2eTest: none\nrequired: compile test\n", False)):
        for root in throwaway():
            fixture(root, PRESET_FIXTURES["gradle"])
            run_setup(runner, root, "--tool", "none", "--from", lone)
            path = os.path.join(root, "dca-factory.profile.yaml")
            kept = [l for l in open(path, encoding="utf-8").read().splitlines(True)
                    if not l.startswith(("e2eTest:", "required:"))]
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("".join(kept) + extra)
            checked = run_setup(runner, root, "--check")[1]
            check(f"setup: --check {'names' if want else 'does not name'} a browser suite outside required "
                  f"({extra.splitlines()[0]} · {extra.splitlines()[1]})",
                  ("? e2eTest in required" in checked) == want, checked.strip()[-400:])

    # item 4: a new stack is one file — a made-up one in FACTORY_STACKS_DIR, no change to the script
    for root, stacks in throwaway(2):
        write_file(stacks, "cargo.preset", "kind: stack\norder: 10\ndetect.exists: Cargo.toml\n"
                                            "compile: cargo test --no-run\ntest: cargo nextest run\n")
        write_file(root, "Cargo.toml", "[package]\n")
        code, output = run_setup(runner, root, "--tool", "none", "--from", lone, env={"FACTORY_STACKS_DIR": stacks})
        lines = active_lines(profile_of(root)) or []
        check("presets: a preset file in FACTORY_STACKS_DIR makes a profile for a stack the script never names",
              code == 0 and "compile: cargo test --no-run" in lines and "test: cargo nextest run" in lines, lines)
    body = open(runner, encoding="utf-8").read().splitlines()
    knowledge = [f"{n}: {l.strip()}" for n, l in enumerate(body, 1)
                 if re.search(r"gradlew|mvnw|dotnet|pytest|playwright", l, re.I) and not l.strip().startswith("#")]
    check("presets: the runner carries no stack knowledge outside comments", not knowledge, knowledge[:3])

    # item 9: no repository, no setup — and nothing written
    for root in throwaway():
        write_file(root, "build.gradle", "plugins { id 'java' }\n")
        code, output = run_runner(runner, root, "setup", "--tool", "none", "--from", source)
        check("setup: outside a git repository it stops with one line and writes nothing",
              code == 1 and "not a git repository" in output and not os.path.exists(os.path.join(root, ".agents")),
              f"exit {code}; {output.strip()}")

    # item 10: the check and the write, on an empty, a complete and a conflicting profile
    for root in throwaway():
        fixture(root, PRESET_FIXTURES["gradle-playwright-e2e"])
        in_git(root)
        code, output = run_runner(runner, root, "setup", "--check")
        check("setup --check: without a runner it writes nothing and exits 1",
              code == 1 and "no runner — factory.sh setup" in output and not os.path.exists(os.path.join(root, ".agents")),
              f"exit {code}; {output.strip()}")
        run_setup(runner, root, "--tool", "none", "--from", source)
        code, output = run_runner(runner, root, "setup", "--check")
        check("setup --check: right after setup the profile declares everything detection finds",
              code == 0 and "declares everything" in output, output.strip().splitlines()[-2:])
        before = tree_digest(root)
        code, output = run_runner(runner, root, "setup")
        check("setup: a second bare setup on an installed project reports and changes no file",
              code == 0 and "installs nothing" in output and tree_digest(root) == before,
              f"exit {code}; {output.strip().splitlines()[:1]}")
        profile = profile_of(root)
        text = open(profile, encoding="utf-8").read()
        with open(profile, "w", encoding="utf-8") as handle:
            handle.write(text.replace("browser: playwright\n", "").replace("\ntest: ./gradlew test --rerun", "\ntest: ./gradlew test"))
        code, output = run_runner(runner, root, "setup", "--check")
        check("setup --check: a missing detected key exits 1 and names the check it switches on",
              code == 1 and "? browser   missing" in output and "playwright" in output and "the plan takes browser tests" in output,
              output.strip().splitlines())
        check("setup --check: a value that differs is a note — kept, with the key --replace takes",
              "· test   differs" in output and "--replace test" in output, [l for l in output.splitlines() if "differs" in l])
        before = tree_digest(root)
        run_runner(runner, root, "setup", "--check")
        check("setup --check: read-only", tree_digest(root) == before)
        code, output = run_runner(runner, root, "setup", "--write")
        after = open(profile, encoding="utf-8").read()
        check("setup --write: adds the missing key and keeps the person's value",
              code == 0 and "\nbrowser: playwright" in after and "test: ./gradlew test\n" in after, output.strip())
        once = tree_digest(root)
        code, output = run_runner(runner, root, "setup", "--write")
        check("setup --write: a second write changes nothing", code == 0 and tree_digest(root) == once
              and "nothing written" in output, output.strip())
        code, output = run_runner(runner, root, "setup", "--write", "--replace", "test")
        check("setup --write --replace: takes the detected value for that one key",
              code == 0 and "\ntest: ./gradlew test --rerun" in open(profile, encoding="utf-8").read(), output.strip())
        code, output = run_runner(runner, root, "setup", "--check")
        check("setup --check: the conflict resolved, exit 0", code == 0, output.strip().splitlines()[-1:])

    # TODO #127: `setup --write` without FACTORY_PLUGIN_DIR takes nothing from a plugin-cache entry older than the
    # pipeline the project runs — its carriers would replace the project's newer copies
    for root, home in throwaway(2):
        fixture(root, PRESET_FIXTURES["gradle-playwright-e2e"])
        in_git(root)
        run_setup(runner, root, "--tool", "none", "--from", source)
        old = os.path.join(home, ".claude", "plugins", "cache", "m", "dca-factory", "0.0.1")
        write_file(old, ".claude-plugin/plugin.json", json.dumps({"name": "dca-factory", "version": "0.0.1"}))
        shutil.copytree(source, os.path.join(old, "skills"), symlinks=True)
        contract = os.path.join(old, "skills", "factory-run", "scripts", PACKAGE, "contract.py")
        text = open(contract, encoding="utf-8").read()
        with open(contract, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(re.sub(r'(?m)^VERSION = .*$', 'VERSION = "0.0.1"', text))
        profile = profile_of(root)
        with open(profile, encoding="utf-8") as handle:
            text = handle.read()
        with open(profile, "w", encoding="utf-8") as handle:
            handle.write(text.replace("browser: playwright\n", ""))
        before = tree_digest(root)
        code, output = run_runner(project_runner(root), root, "setup", "--write",
                                  env={"HOME": home, "FACTORY_PLUGIN_DIR": "", "FACTORY_STACKS_DIR": ""})
        check("setup --write: an older pipeline in the plugin cache is no source — refused, named, nothing changed",
              code == 2 and "0.0.1" in output and "older than the" in output and tree_digest(root) == before,
              f"exit {code}; {output.strip()[-300:]}")
        # TODO #185: `update` without --from does not go back to it either; named with --from, it is what was asked
        code, output = run_runner(project_runner(root), root, "update",
                                  env={"HOME": home, "FACTORY_PLUGIN_DIR": ""})
        check("update: an older pipeline in the plugin cache is no source — refused, named, nothing changed",
              code == 2 and "0.0.1" in output and "older than the" in output and tree_digest(root) == before,
              f"exit {code}; {output.strip()[-300:]}")
        code, output = run_runner(project_runner(root), root, "update", "--from",
                                  shell_path(os.path.join(old, "skills")), env={"HOME": home, "FACTORY_PLUGIN_DIR": ""})
        check("update: an older pipeline named with --from is installed — the person asked for it",
              code == 0 and "→ 0.0.1" in output, f"exit {code}; {output.strip()[-300:]}")

    # formatFix beside every detected format; covers.* only while its command is the detected one
    for root in throwaway():
        fixture(root, {"build.gradle": "plugins { id 'com.diffplug.spotless' version '8.2.1' }\n"})
        run_setup(runner, root, "--tool", "none", "--from", source)
        lines = active_lines(profile_of(root)) or []
        check("presets: a detected formatter writes its check and its fix together",
              "format: ./gradlew spotlessCheck" in lines and "formatFix: ./gradlew spotlessApply" in lines, lines)
    for root in throwaway():
        fixture(root, {"App.sln": "\n", ".editorconfig": "root = true\n"})
        run_setup(runner, root, "--tool", "none", "--from", source)
        lines = active_lines(profile_of(root)) or []
        check("presets: dotnet format is detected by .editorconfig beside a solution, with its fix",
              "format: dotnet format --verify-no-changes" in lines and "formatFix: dotnet format" in lines, lines)
        text = open(profile_of(root), encoding="utf-8").read()
        with open(profile_of(root), "w", encoding="utf-8") as handle:
            handle.write(text.replace("test: dotnet test --logger trx", "test: dotnet test tests/Unit --logger trx")
                         .replace("covers.test: **\n", ""))
        code, output = run_runner(runner, root, "setup", "--check")
        check("setup --check: `covers.test` is not proposed to a `test:` the person narrowed",
              code == 0 and "covers.test" not in output and "· test   differs" in output, output.strip().splitlines())
    # a solution with a project per level: a profile that runs each level once is what detection proposes
    for root in throwaway():
        fixture(root, PRESET_FIXTURES["dotnet-levels"])
        run_setup(runner, root, "--tool", "none", "--from", source)
        text = open(profile_of(root), encoding="utf-8").read()
        with open(profile_of(root), "w", encoding="utf-8") as handle:
            handle.write(re.sub(r"(?m)^(test|architecture|covers\.test):.*\n", "", text)
                         + "test: dotnet test tests/App.UnitTests --logger trx\n"
                         + "architecture: dotnet test tests/App.ArchitectureTests\n")
        code, output = run_runner(runner, root, "setup", "--check")
        check("setup --check: a unit project and an architecture project are not proposed as the whole solution",
              code == 0 and "detected" in output and "differs" not in output and "covers.test" not in output,
              output.strip().splitlines())
    for root in throwaway():
        write_file(root, ".editorconfig", "root = true\n")
        write_file(root, "build.gradle", "plugins { id 'java' }\n")
        run_setup(runner, root, "--tool", "none", "--from", source)
        check("presets: .editorconfig alone makes no .NET formatter of a Gradle project",
              not any(l.startswith("format") for l in active_lines(profile_of(root)) or []))

    # item 7: the profile is written before the skills, so a carrier it names is linked in the same run
    carrier = next((name for name in ("dca-modelling", "e2e-testing")
                    if any(os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(source)), plugin, "skills", name))
                           for plugin in os.listdir(os.path.dirname(os.path.dirname(source))))), None)
    if carrier and SYMLINKS:
        for root, plugins in throwaway(2):
            # the pipeline copied beside the real method plugins, its template naming the carrier
            real = os.path.dirname(os.path.dirname(source))
            for plugin in os.listdir(real):
                if plugin != "dca-factory" and os.path.isdir(os.path.join(real, plugin, "skills")):
                    os.makedirs(os.path.join(plugins, plugin))
                    os.symlink(os.path.join(real, plugin, "skills"), os.path.join(plugins, plugin, "skills"))
            copy = os.path.join(plugins, "dca-factory", "skills")
            shutil.copytree(source, copy, symlinks=True)
            with open(os.path.join(copy, "factory-run", "templates", "factory.profile.yaml.tmpl"), "a",
                      encoding="utf-8") as handle:
                handle.write(f"carrier.build: {carrier}\n")
            build_project(root)
            os.remove(profile_of(root))
            code, output = run_setup(runner, root, "--tool", "claude", "--from", shell_path(copy))
            code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
            check("setup: a carrier the new profile names is linked in the same run, and the first run passes "
                  "the carrier check", os.path.isfile(os.path.join(root, ".claude", "skills", carrier, "SKILL.md"))
                  and code == 0, output.strip().splitlines()[-2:])

    # item 7: update replaces the files in-process and leaves the profile alone
    for root in throwaway():
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", source, "--copy")
        with open(profile_of(root), "a", encoding="utf-8") as handle:
            handle.write("# the person's own line\n")
        profile_before = open(profile_of(root), encoding="utf-8").read()
        gate = os.path.join(root, ".agents", "factory", "story-gate.py")
        with open(gate, "a", encoding="utf-8") as handle:
            handle.write("# an older copy\n")
        observer = os.path.join(root, ".agents", "factory", "observe.py")
        os.remove(observer)
        code, output = run_runner(project_runner(root), root, "update", "--from", source)
        check("update: gate and observer replaced, the profile left alone, and `setup --check` named at the end",
              code == 0 and "# an older copy" not in open(gate, encoding="utf-8").read() and os.path.isfile(observer)
              and open(profile_of(root), encoding="utf-8").read() == profile_before and "setup --check" in output,
              output.strip().splitlines()[-3:])

    # copies installed from a cache, at the cache's own version: `update` without --from finds the cache,
    # never the project's copies — on a version tie the copies would win by order and be refused as the source
    for root, home in throwaway(2):
        cache = os.path.join(home, ".claude", "plugins", "cache", "m", "dca-factory", "1.2.3")
        write_file(cache, ".claude-plugin/plugin.json", "{}")
        shutil.copytree(source, os.path.join(cache, "skills"), symlinks=True)
        env = {"HOME": home, "FACTORY_PLUGIN_DIR": ""}
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", shell_path(os.path.join(cache, "skills")), env=env)
        gate = os.path.join(root, ".agents", "factory", "story-gate.py")
        with open(gate, "a", encoding="utf-8") as handle:
            handle.write("# an older copy\n")
        code, output = run_runner(project_runner(root), root, "update", env=env)
        check("update: copies at the cache's version are updated from the cache without --from, never from themselves",
              code == 0 and "# an older copy" not in open(gate, encoding="utf-8").read(),
              f"exit {code}; " + " / ".join(output.strip().splitlines()[-2:]))

    # a clone of a project that keeps its skill links out of git has no links: update brings them back
    if can_symlink():
        for root in throwaway():
            build_project(root)
            subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
            run_setup(runner, root, "--tool", "claude", "--from", source)
            write_file(root, ".gitignore", ".claude/skills/\n")
            skills = os.path.join(root, ".claude", "skills")
            os.remove(skills) if os.path.islink(skills) else shutil.rmtree(skills)
            code, output = run_runner(project_runner(root), root, "update", "--from", source)
            check("update: a clone without its ignored skill links gets them back as links",
                  code == 0 and (os.path.islink(skills) or os.path.islink(os.path.join(skills, "factory-run"))),
                  output.strip().splitlines()[-3:])

    # an update started from the project's own runner, with no --from: the skill links name the pipeline,
    # the project's skill folder does not — linked onto themselves they would become loops
    if can_symlink():
        for root, home in throwaway(2):
            build_project(root)
            run_setup(runner, root, "--tool", "claude", "--from", source)
            # one link per skill, as the install makes them
            skills = os.path.join(root, ".claude", "skills")
            link = os.path.join(skills, "factory-run")
            target = os.path.dirname(os.path.realpath(link))
            before = os.path.realpath(link)
            env = {"HOME": home, "FACTORY_PLUGIN_DIR": ""}
            code, output = run_runner(project_runner(root), root, "update", "--from",
                                      os.path.join(root, ".claude", "skills"), env=env)
            check("update: a folder of the project's own links as the source (what an older runner hands over) "
                  "updates from the pipeline they lead to",
                  code == 0 and os.path.realpath(link) == before, output.strip().splitlines()[-3:])
            copy = os.path.join(root, "own-copy")
            shutil.copytree(target, copy, symlinks=True)
            code, output = run_runner(project_runner(root), root, "update", "--from", copy, env=env)
            check("update: a source inside the project is refused, and the links are left as they were",
                  code == 2 and "inside this project" in output and os.path.realpath(link) == before, output.strip())
            shutil.rmtree(copy)
            os.remove(skills) if os.path.islink(skills) else shutil.rmtree(skills)
            os.makedirs(skills)
            for name in os.listdir(target):
                os.symlink(os.path.join(target, name), os.path.join(skills, name))
            code, output = run_runner(project_runner(root), root, "update", env=env)
            check("update: from the project's own runner without --from, the links still lead to the pipeline",
                  code == 0 and os.path.realpath(link) == before and not before.startswith(os.path.realpath(root)),
                  output.strip().splitlines()[-3:])

    # item 11: the verbs mirror the skills; the old ones are gone
    for root in throwaway():
        env = dict(os.environ)
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", source)
        for verb in ("install", "schedule", "usage", "change", "parity"):
            code, output = run_runner(project_runner(root), root, verb)
            check(f"verbs: `{verb}` is gone", code == 2, f"exit {code}")
        code, output = run_runner(project_runner(root), root, "status", "STORY-1")
        check("verbs: `status <story>` names the story, as dcf takes it (WP-237)", code == 0, f"exit {code}")
        code, output = run_runner(project_runner(root), root, "backlog")
        check("verbs: `backlog` shows the backlog by epic with what comes next, and works nothing off",
              code == 0 and "Backlog —" in output and "STORY-1 can start from plan" in output
              and not os.path.exists(os.path.join(root, ".dca-factory", "runs", "STORY-1", "plan.md")),
              output.strip().splitlines()[-2:])
        code, output = run_runner(project_runner(root), root, "backlog", "--check")
        check("verbs: `backlog --check` runs the plan gate's backlog checks over every story",
              code == 0 and "1 story(ies) checked" in output, output.strip().splitlines()[-2:])
        code, output = run_runner(project_runner(root), root, "discover", "--check", "nothing-here")
        check("verbs: `discover --check <topic>` is the discovery report's check through the gate",
              code == 1 and "gate:fail discovery" in output and "product/discovery/nothing-here/discovery.md" in output,
              output.strip().splitlines()[-2:])
        code, output = run_runner(project_runner(root), root, "discover")
        check("verbs: `discover` without --check is a usage error — the report is written in a session", code == 2,
              f"exit {code}")
        code, output = run_runner(project_runner(root), root, "status", "--story", "STORY-1")
        check("verbs: `status --story` is the story's view", code == 0, output.strip().splitlines()[:1])
        code, output = run_runner(project_runner(root), root, "check", "--checks", "compile")
        check("verbs: `check` is the profile's checks outside a story", "gate:" in output and code in (0, 1),
              output.strip().splitlines()[-1:])
        code, output = run_runner(project_runner(root), root, "verify", "--story", "STORY-1")
        check("verbs: `verify --story` runs the observer the setup copied beside the gate",
              os.path.isfile(os.path.join(root, ".agents", "factory", "observe.py")) and "observe" in output.lower(),
              output.strip().splitlines()[:2])
        with tmpdir() as fake:
            write_file(fake, "factory-run/scripts/story-gate.py", 'VERSION = "99.0.0"\nCONTRACT = 99\n')
            write_file(fake, "factory-verify/scripts/verify.py", "print('verify: the stand-in machinery ran')\n")
            code, output = run_runner(project_runner(root), root, "verify", "--fixtures",
                                      env={"FACTORY_PLUGIN_DIR": shell_path(fake)})
            check("verbs: `verify --fixtures` runs the newest pipeline's own suite",
                  code == 0 and "stand-in machinery ran" in output, output.strip())
        settings = os.path.join(root, ".claude", "settings.json")
        data = json.load(open(settings, encoding="utf-8"))
        data["permissions"]["allow"] += ["Bash(bash .agents/factory/factory.sh usage:*)",
                                         "Bash(bash .agents/factory/factory.sh schedule:*)"]
        json.dump(data, open(settings, "w", encoding="utf-8"))
        run_runner(project_runner(root), root, "update", "--from", source)
        allow = json.load(open(settings, encoding="utf-8"))["permissions"]["allow"]
        check("permissions: update removes the retired verbs and allows the reading ones",
              not any(" usage:" in a or " schedule:" in a for a in allow)
              and all(f"factory.sh {v}:*)" in " ".join(allow) for v in ("status", "decisions", "backlog", "setup --check", "verify")),
              allow)
        hook = open(os.path.join(root, ".githooks", "pre-commit"), encoding="utf-8").read()
        check("hook: the commit hook runs `factory.sh check --staged`", "check --staged" in hook and "--change" not in hook)
        # status --brief names what detection finds and the profile lacks — not the session-start hook
        write_file(root, "build.gradle", "dependencies { testImplementation 'com.microsoft.playwright:playwright:1' }\n")
        code, output = run_runner(project_runner(root), root, "status", "--brief", env={"FACTORY_PLUGIN_DIR": source})
        check("status --brief: a line when detection finds a key the profile does not declare",
              code == 0 and "detection finds" in output and "browser" in output, output.strip().splitlines()[:1])
        gate_brief = subprocess.run([sys.executable, cli_in(root), "--status", "--brief", "--session-start"], cwd=root, capture_output=True,
                                    text=True, encoding="utf-8").stdout
        check("status --brief: the gate's session-start lines carry no detection", "detection" not in gate_brief)
    # WP-64 1a: a carrier line only for a skill installed beside the pipeline; the places from AGENTS.md
    governed = {"build.gradle": "dependencies { testImplementation 'dev.domaincentric:dca-archunit:0.6.0' }\n"}
    for root in throwaway():
        build_project(root)
        os.remove(profile_of(root))
        fixture(root, governed)
        run_setup(runner, root, "--tool", "claude", "--from", lone)
        lines = active_lines(profile_of(root)) or []
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        check("carriers: with only the pipeline installed no carrier line is active, and the first run does not "
              "stop", not any(l.startswith(("carrier.", "review.", "reviews:")) for l in lines) and code == 0,
              f"{[l for l in lines if 'carrier' in l or 'review' in l]}; exit {code}; {output.strip()[-160:]}")
    plugins_dir = os.path.dirname(os.path.dirname(source))
    installed = {name for plugin in os.listdir(plugins_dir) if plugin != "dca-factory"
                 for name in (os.listdir(os.path.join(plugins_dir, plugin, "skills"))
                              if os.path.isdir(os.path.join(plugins_dir, plugin, "skills")) else [])}
    for root in throwaway():
        build_project(root)
        os.remove(profile_of(root))
        fixture(root, governed)
        write_file(root, ".agents/dca/conventions.md", "# conventions\n\nbuilding_blocks_api: the catalog's "
                   "`guide/language-mappings/building-blocks.md` (the markers) — never a jar\n")
        run_setup(runner, root, "--tool", "claude", "--from", source)
        lines = active_lines(profile_of(root)) or []
        if "dca-knowledge" in installed:
            check("knowledge.read: setup takes the API node from the method's conventions file into the profile",
                  "knowledge.read: guide/language-mappings/building-blocks.md" in lines,
                  [l for l in lines if l.startswith("knowledge")])
        wanted = [f"{key}: {skill}" for key, skill in (("knowledge", "dca-knowledge"), ("carrier.plan", "dca-modelling"),
                                                         ("carrier.build", "dca-modelling"),
                                                         ("carrier.glossary", "ubiquitous-language"),
                                                         ("carrier.domain", "context-map"), ("carrier.test", "testing"),
                                                         ("review.ddd", "review-ddd"),
                                                         ("review.hexagonal", "review-hexagonal"),
                                                         ("review.clean-code", "review-clean-code"))
                  if skill in installed]
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        check("carriers: with the method plugins beside it, a line for every installed carrier, and the first run "
              "passes the carrier check", wanted and all(w in lines for w in wanted) and code == 0,
              f"want {wanted}; got {[l for l in lines if 'carrier' in l or 'review' in l]}; exit {code}")
        check("carriers: setup names no guard — the rule suite holds the invariants at the gate",
              not any(l.startswith("carrier.guard") for l in lines), [l for l in lines if "guard" in l])
        # a carrier line `setup --write` adds brings its skill along — the next run does not stop on it
        if "product-discovery" in installed:
            path = profile_of(root)
            kept = [l for l in open(path, encoding="utf-8").read().splitlines(True) if not l.startswith("carrier.discover:")]
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("".join(kept))
            shutil.rmtree(os.path.join(root, ".claude", "skills", "product-discovery"), ignore_errors=True)
            if os.path.islink(os.path.join(root, ".claude", "skills", "product-discovery")):
                os.remove(os.path.join(root, ".claude", "skills", "product-discovery"))
            written = run_runner(runner, root, "setup", "--write", env={"FACTORY_PLUGIN_DIR": source})[1]
            again, after = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
            check("carriers: `setup --write` puts the skill of a carrier line it adds into the project, and the next run passes",
                  "carrier.discover: product-discovery" in (active_lines(profile_of(root)) or [])
                  and os.path.isfile(os.path.join(root, ".claude", "skills", "product-discovery", "SKILL.md")) and again == 0,
                  f"exit {again}; {written.strip()[-200:]} {after.strip()[-200:]}")
        check("carriers: the method's audit skill is not written as a judge perspective — no `review.dca:`, no `reviews:` "
              "from the setup; an adoption opts in by hand",
              not any(l.startswith(("review.dca", "reviews:")) for l in lines),
              [l for l in lines if l.startswith(("review", "reviews"))])
        check("carriers: the built-in perspectives get their reviewer and a link, and stay out of `reviews:` — "
              "every judge runs the same one",
              "review-ddd" not in installed or (
                  all(f"{k}: {k.replace('.', '-')}" in lines for k in ("review.ddd", "review.hexagonal", "review.clean-code"))
                  and all(os.path.isfile(os.path.join(root, ".claude", "skills", n, "SKILL.md"))
                          for n in ("review-ddd", "review-hexagonal", "review-clean-code"))
                  and not any(l.startswith("reviews:") and ("ddd" in l or "hexagonal" in l) for l in lines)),
              [l for l in lines if l.startswith(("review", "reviews"))])
    # WP-182: the frontend craft is the project's where it has a browser surface — with rules of its own as well, which
    # the craft then follows
    if "frontend" in installed:
        surface = {"src/main/resources/templates/home.html": "<main></main>\n", "src/main/resources/static/main.css": "main {}\n"}
        for roots in throwaway(2):
            for root, own in zip(roots, (None, "# Tech\n\n## Frontend approach\n\nServer templates.\n\nStyling: BEM names\n")):
                build_project(root)
                os.remove(profile_of(root))
                fixture(root, surface)
                if own:
                    write_file(root, "product/tech.md", own)
                run_setup(runner, root, "--tool", "claude", "--from", source)
                lines = active_lines(profile_of(root)) or []
                check("carriers: a project with a browser surface gets `carrier.frontend: frontend` — "
                      + ("its tech.md's styling method as well" if own else "without a styling method named"),
                      "carrier.frontend: frontend" in lines, [l for l in lines if l.startswith("carrier.")])
        for root in throwaway():
            build_project(root)
            os.remove(profile_of(root))
            run_setup(runner, root, "--tool", "claude", "--from", source)
            check("carriers: a project without a browser surface gets no carrier.frontend",
                  not any(l.startswith("carrier.frontend") for l in (active_lines(profile_of(root)) or [])))
    for root in throwaway():
        write_file(root, "dca.profile.yaml", "overview: docs/what.md\nverify_command: ./gradlew archTest\n")
        run_setup(runner, root, "--tool", "none", "--from", lone)
        lines = active_lines(profile_of(root)) or []
        check("places: setup copies nothing of `dca.profile.yaml` into the factory's profile — no place, no "
              "architecture command it states; the factory reads them from there",
              not any(l.startswith(("product:", "tech:", "architecture: ./gradlew archTest")) for l in lines), lines)
        agents = open(os.path.join(root, "AGENTS.md"), encoding="utf-8").read()
        check("places: the pipeline's AGENTS.md block carries no location line of its own",
              "product/overview.md" not in agents.split("<!-- dca-factory: start -->")[1], agents[-400:])
    # WP-63 7a: renamed skills — the run stops on an old name, update removes an unedited old copy
    for root in throwaway():
        build_project(root, profile=PROFILE + "carrier.build: ddd-modelling\nreview.domain: review-domain\n")
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run")
        check("renames: a profile naming a renamed skill stops the run, with the new line for each",
              code == 2 and "carrier.build: ddd-modelling → carrier.build: dca-modelling" in output
              and "review.domain: review-domain → review.ddd: review-ddd" in output and "── stage" not in output,
              output.strip().splitlines()[-5:])
    for root, home in throwaway(2):
        cache = os.path.join(home, ".claude", "plugins", "cache", "m")
        for plugin, version, skill, body in (("software-craftsmanship", "0.5.0", "review-craft", "old v0.5.0\n"),
                                             ("software-craftsmanship", "0.5.1", "review-craft", "old v0.5.1\n"),
                                             ("software-craftsmanship", "0.5.1", "e2e-testing", "old e2e\n"),
                                             ("dca-core", "0.6.1", "ddd-modelling", "old modelling\n"),
                                             ("dca-craft", "0.6.0", "e2e-testing", "new e2e\n")):
            write_file(os.path.join(cache, plugin, version), f"skills/{skill}/SKILL.md",
                       f"---\nname: {skill}\ndescription: {body.strip()}\n---\n{body}")
            write_file(os.path.join(cache, plugin, version), ".claude-plugin/plugin.json",
                       json.dumps({"name": plugin, "version": version}))
        build_project(root, profile=PROFILE + "carrier.build: ddd-modelling\n")
        run_setup(runner, root, "--tool", "claude", "--from", source, "--copy")
        skills_dir = os.path.join(root, ".claude", "skills")
        for skill, body in (("review-craft", "old v0.5.1\n"), ("ddd-modelling", "edited by the project\n")):
            write_file(skills_dir, f"{skill}/SKILL.md", f"---\nname: {skill}\ndescription: x\n---\n{body}")
        shutil.copyfile(os.path.join(cache, "software-craftsmanship", "0.5.1", "skills", "review-craft", "SKILL.md"),
                        os.path.join(skills_dir, "review-craft", "SKILL.md"))      # byte for byte, on every platform
        code, output = run_runner(project_runner(root), root, "update", "--from", source, env={"HOME": home})
        check("renames: update removes a copy byte for byte the old plugin's newest, and keeps and names an edited one",
              not os.path.exists(os.path.join(skills_dir, "review-craft"))
              and os.path.isfile(os.path.join(skills_dir, "ddd-modelling", "SKILL.md"))
              and "removed .claude/skills/review-craft" in output and "kept .claude/skills/ddd-modelling" in output,
              [l for l in output.splitlines() if "review-craft" in l or "ddd-modelling" in l])
        check("renames: update names the old profile key with its new form and writes nothing into the profile",
              "carrier.build: ddd-modelling → carrier.build: dca-modelling" in output
              and "carrier.build: ddd-modelling" in open(profile_of(root), encoding="utf-8").read(), output.strip()[-300:])
    for home in throwaway():
        cache = os.path.join(home, ".claude", "plugins", "cache", "m")
        write_file(os.path.join(cache, "dca-factory", "9.0.0"), ".claude-plugin/plugin.json", "{}")
        shutil.copytree(source, os.path.join(cache, "dca-factory", "9.0.0", "skills"), symlinks=True)
        for plugin, version in (("software-craftsmanship", "0.5.1"), ("dca-craft", "0.6.0")):
            write_file(os.path.join(cache, plugin, version), "skills/e2e-testing/SKILL.md",
                       f"---\nname: e2e-testing\ndescription: {plugin}\n---\n")
        with tmpdir() as root:
            build_project(root)
            run_setup(runner, root, "--tool", "codex", "--from",
                      shell_path(os.path.join(cache, "dca-factory", "9.0.0", "skills")), env={"HOME": home})
            link = os.path.join(root, ".codex", "skills", "e2e-testing")
            check("renames: a plugin left in the cache under its old name is no source — e2e-testing comes from dca-craft",
                  os.path.isdir(link) and "dca-craft" in open(os.path.join(link, "SKILL.md"), encoding="utf-8").read(),
                  os.path.realpath(link) if os.path.exists(link) else "missing")
    for root in throwaway():
        build_project(root, profile=PROFILE + "carrier.guard: some-guard\ncarrier.frontend: some-frontend\n")
        copy_scripts(runner, root)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                                  env={"FACTORY_ISOLATION": "off"})
        prompts = {l.split()[2]: next((m for m in output.splitlines()[i + 1:i + 2]), "")
                   for i, l in enumerate(output.splitlines()) if l.startswith("── stage ")}
        check("guard: the build and tidy prompts carry the declared carrier.guard, the other stages not",
              "some-guard" in prompts.get("build", "") and "some-guard" in prompts.get("tidy", "")
              and not any("some-guard" in prompts.get(s, "") for s in ("plan", "test", "judge", "document")),
              {k: v[-90:] for k, v in prompts.items()})
        check("frontend: the build and tidy prompts carry the declared carrier.frontend, the other stages not",
              "some-frontend" in prompts.get("build", "") and "some-frontend" in prompts.get("tidy", "")
              and not any("some-frontend" in prompts.get(s, "") for s in ("plan", "test", "judge", "document")),
              {k: v[-90:] for k, v in prompts.items()})
    if SYMLINKS:
        # a link under a skill's OLD name whose folder the rename moved away: the update removes it and
        # takes the name off the list; the new name is linked by the install
        for root, gone in throwaway(2):
            build_project(root)
            run_setup(runner, root, "--tool", "claude", "--from", source)
            stale = os.path.join(root, ".claude", "skills", "dca-review")
            os.symlink(os.path.join(gone, "dca-core", "skills", "dca-review"), stale)
            with open(os.path.join(root, ".claude", "skills", ".dca-factory-skills"), "a", encoding="utf-8") as handle:
                handle.write("dca-review\n")
            code, output = run_runner(runner, root, "update", "--from", source)
            listed = open(os.path.join(root, ".claude", "skills", ".dca-factory-skills"), encoding="utf-8").read().split()
            check("renames: a link under a renamed skill's old name whose folder is gone is removed by the update, "
                  "and the name leaves the list",
                  not os.path.lexists(stale) and "dca-review" not in listed and "removed the link" in output,
                  f"exists {os.path.lexists(stale)}; listed {'dca-review' in listed}; {[l for l in output.splitlines() if 'dca-review' in l][:2]}")
        for root, gone in throwaway(2):
            build_project(root)
            os.makedirs(os.path.join(root, ".codex", "skills"))
            os.symlink(os.path.join(gone, "renamed-plugin", "skills", "e2e-testing"),
                       os.path.join(root, ".codex", "skills", "e2e-testing"))
            code, output = run_setup(runner, root, "--tool", "codex", "--from", source)
            link = os.path.join(root, ".codex", "skills", "e2e-testing")
            check("renames: a link into a folder that no longer exists is pruned and the skill linked afresh",
                  os.path.isfile(os.path.join(link, "SKILL.md")) and "no longer exists" in output,
                  os.readlink(link) if os.path.islink(link) else "no link")
    for root in throwaway():
        # adding a tool to an installed project from another pipeline version is an update nobody asked for
        build_project(root)
        run_setup(runner, root, "--tool", "none", "--from", source)
        gate_copy = os.path.join(root, ".agents", "factory", PACKAGE, "contract.py")
        text = open(gate_copy, encoding="utf-8").read()
        older = re.sub(r'^VERSION = "[^"]+"', 'VERSION = "0.0.1"', text, count=1, flags=re.M)
        with open(gate_copy, "w", encoding="utf-8") as handle:
            handle.write(older)
        code, output = run_setup(runner, root, "--tool", "codex", "--from", source)
        check("setup: --tool for a new tool refuses to replace an installed pipeline of another version",
              code == 2 and "update first" in output and open(gate_copy, encoding="utf-8").read() == older
              and not os.path.exists(os.path.join(root, ".codex", "skills")), f"exit {code}; {output.strip()[-200:]}")
    if SYMLINKS:
        for root in throwaway():
            # a folder of the project's own that carries a pipeline skill's name, beside skills of its own
            build_project(root)
            write_file(root, ".claude/skills/factory-status/SKILL.md", "---\nname: factory-status\ndescription: ours\n---\n")
            write_file(root, ".claude/skills/our-skill/SKILL.md", "---\nname: our-skill\ndescription: ours\n---\n")
            code, output = run_setup(runner, root, "--tool", "claude", "--from", source)
            own = os.path.join(root, ".claude", "skills", "factory-status")
            check("setup: a project's own skill folder with a pipeline skill's name is kept and named",
                  os.path.isdir(own) and not os.path.islink(own) and "ours" in open(os.path.join(own, "SKILL.md")).read()
                  and "kept the project's own .claude/skills/factory-status" in output, output.strip()[-300:])
    for root, market in throwaway(2):
        # a copy install whose method skills were copied by hand (dca-new, a bench base): not the install's, so
        # never replaced unasked — an identical one is taken over, a different one is named with `--adopt`, and an
        # adopted one follows the method plugin from then on
        pipeline = os.path.join(market, "plugins", "dca-factory", "skills")
        shutil.copytree(source, pipeline, symlinks=True)
        def method(name, text):
            write_file(os.path.join(market, "plugins", "dca-core", "skills"), f"{name}/SKILL.md",
                       f"---\nname: {name}\ndescription: {text}\n---\n")
        method("dca-modelling", "modelling v2"); method("dca-knowledge", "knowledge v1")
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", shell_path(pipeline), "--copy")
        write_file(root, ".claude/skills/dca-modelling/SKILL.md", "---\nname: dca-modelling\ndescription: modelling v1\n---\n")
        write_file(root, ".claude/skills/dca-knowledge/SKILL.md", "---\nname: dca-knowledge\ndescription: knowledge v1\n---\n")
        skill_text = lambda n: open(os.path.join(root, ".claude", "skills", n, "SKILL.md"), encoding="utf-8").read()
        listed = lambda: open(os.path.join(root, ".claude", "skills", ".dca-factory-skills"), encoding="utf-8").read().split()
        code, output = run_runner(project_runner(root), root, "update", "--from", shell_path(pipeline))
        check("update: a hand-made copy of a method skill that differs is kept and named with `--adopt`",
              code == 0 and "modelling v1" in skill_text("dca-modelling")
              and "update --adopt dca-modelling" in output, output.strip()[-400:])
        method("dca-knowledge", "knowledge v2")
        code, output = run_runner(project_runner(root), root, "update", "--from", shell_path(pipeline))
        check("update: an identical hand-made copy of a method skill is the install's from then on — it follows the plugin",
              code == 0 and "knowledge v2" in skill_text("dca-knowledge") and "dca-knowledge" in listed(),
              output.strip()[-400:])
        code, output = run_runner(project_runner(root), root, "update", "--from", shell_path(pipeline),
                                  "--adopt", "dca-modelling")
        method("dca-modelling", "modelling v3")
        code2, output2 = run_runner(project_runner(root), root, "update", "--from", shell_path(pipeline))
        check("update: `--adopt <skill>` takes a method skill's copy over, and every later update refreshes it",
              code == 0 and code2 == 0 and "modelling v3" in skill_text("dca-modelling")
              and "dca-modelling" in listed() and "kept the project's own .claude/skills/dca-modelling" not in output2,
              output.strip()[-300:] + " | " + output2.strip()[-300:])
    if SYMLINKS:
        # an update from a newer version in the plugin cache: the links into the older one are the install's own
        for tool, extra in (("codex", ""), ("claude", "carrier.build: e2e-testing\n")):
            for root, home in throwaway(2):
                cache = os.path.join(home, ".claude", "plugins", "cache", "m")
                def version(number, craft):
                    write_file(os.path.join(cache, "dca-factory", number), ".claude-plugin/plugin.json", "{}")
                    shutil.copytree(source, os.path.join(cache, "dca-factory", number, "skills"), symlinks=True)
                    write_file(os.path.join(cache, "dca-craft", craft), "skills/e2e-testing/SKILL.md",
                               f"---\nname: e2e-testing\ndescription: craft {craft}\n---\n")
                    return shell_path(os.path.join(cache, "dca-factory", number, "skills"))
                older = version("9.0.0", "0.6.0")
                build_project(root, profile=PROFILE + extra)
                run_setup(runner, root, "--tool", tool, "--from", older, "--link", env={"HOME": home})
                newer = version("9.1.0", "0.7.0")
                code, output = run_runner(project_runner(root), root, "update", "--from", newer, env={"HOME": home})
                skills = os.path.join(root, f".{tool}", "skills")
                where = {n: real_path(os.path.join(skills, n)) for n in ("factory-run", "e2e-testing")}
                check(f"update: {tool}'s links into an older cache version follow the newer one, the carrier's too",
                      code == 0 and "/9.1.0/" in where["factory-run"] and "/0.7.0/" in where["e2e-testing"]
                      and "kept the project's own" not in output, f"exit {code}; {where}")
        for root, home in throwaway(2):
            # the links point into a version since removed from the cache, and nothing ignores them
            cache = os.path.join(home, ".claude", "plugins", "cache", "m")
            for number in ("9.0.0", "9.1.0"):
                write_file(os.path.join(cache, "dca-factory", number), ".claude-plugin/plugin.json", "{}")
                shutil.copytree(source, os.path.join(cache, "dca-factory", number, "skills"), symlinks=True)
            build_project(root)
            skills = os.path.join(root, ".claude", "skills")
            os.makedirs(skills)
            for name in os.listdir(source):
                if os.path.isdir(os.path.join(source, name)):
                    os.symlink(os.path.join(cache, "dca-factory", "9.0.0", "skills", name), os.path.join(skills, name))
            run_setup(runner, root, "--tool", "none", "--from", source)
            shutil.rmtree(os.path.join(cache, "dca-factory", "9.0.0"))
            code, output = run_runner(project_runner(root), root, "update", "--from",
                                      shell_path(os.path.join(cache, "dca-factory", "9.1.0", "skills")), env={"HOME": home})
            run_skill = os.path.join(skills, "factory-run", "SKILL.md")
            check("update: a tool whose skill links are broken is updated, not skipped",
                  code == 0 and os.path.isfile(run_skill) and "/9.1.0/" in real_path(run_skill),
                  f"exit {code}; {os.path.realpath(run_skill)}; {output.strip()[-300:]}")
    # the install's list names its entries in both modes; the mode follows the source; a project's own
    # skill with a pipeline name survives setup and update; .gitignore carries one line per link
    def manifest_of(root, tool="claude"):
        path = os.path.join(root, f".{tool}", "skills", ".dca-factory-skills")
        return open(path, encoding="utf-8").read().splitlines() if os.path.isfile(path) else []

    def ignore_lines(root):
        path = os.path.join(root, ".gitignore")
        return open(path, encoding="utf-8").read().splitlines() if os.path.isfile(path) else []

    if SYMLINKS:
        for root in throwaway():
            build_project(root)
            write_file(root, ".claude/skills/factory-run/SKILL.md", "---\nname: factory-run\ndescription: PROJECT OWN\n---\n")
            code, output = run_setup(runner, root, "--tool", "claude", "--from", source)
            own = os.path.join(root, ".claude", "skills", "factory-run", "SKILL.md")
            code2, output2 = run_runner(project_runner(root), root, "update", "--from", source)
            skills = os.path.join(root, ".claude", "skills")
            links = [n for n in os.listdir(skills) if os.path.islink(os.path.join(skills, n))]
            check("install: a project's own folder with a pipeline skill's name survives setup and update, the links stay links",
                  code == 0 and code2 == 0 and "PROJECT OWN" in open(own, encoding="utf-8").read()
                  and "kept the project's own .claude/skills/factory-run" in output2 and len(links) >= 6
                  and "mode: link" in manifest_of(root) and "factory-run" not in manifest_of(root),
                  f"exit {code}/{code2}; links {len(links)}; {manifest_of(root)[:3]}; {output2.strip()[-300:]}")
            check("install: .gitignore carries one line per link, none for the folder or the project's own skill",
                  ".claude/skills/factory-status" in ignore_lines(root) and ".claude/skills/factory-run" not in ignore_lines(root)
                  and ".claude/skills" not in ignore_lines(root) and ".claude/skills/" not in ignore_lines(root),
                  ignore_lines(root)[:5])
        # TODO #154: an update writes the protocol's own line only where it is missing — the skill lines stay where they
        # stand, so the `/.dca-factory` line written after them does not move among them on every update
        for root in throwaway():
            build_project(root)
            run_setup(runner, root, "--tool", "claude", "--from", source)
            before = ignore_lines(root)
            code, output = run_runner(project_runner(root), root, "update", "--from", source)
            code2, output2 = run_runner(project_runner(root), root, "update", "--from", source)
            check("update: .gitignore is left as it stands — no line removed and appended again, `/.dca-factory/*` once",
                  code == 0 and code2 == 0 and ignore_lines(root) == before and before.count("/.dca-factory/*") == 1
                  and ".gitignore keeps the skill links" not in output + output2,
                  f"exit {code}/{code2}; moved: {[l for a, l in zip(before, ignore_lines(root)) if a != l][:4]}")
        for root, home in throwaway(2):
            cache = os.path.join(home, ".claude", "plugins", "cache", "m")
            write_file(os.path.join(cache, "dca-factory", "9.0.0"), ".claude-plugin/plugin.json", "{}")
            shutil.copytree(source, os.path.join(cache, "dca-factory", "9.0.0", "skills"), symlinks=True)
            cached = shell_path(os.path.join(cache, "dca-factory", "9.0.0", "skills"))
            build_project(root)
            code, output = run_setup(runner, root, "--tool", "claude", "--from", cached, env={"HOME": home})
            skills = os.path.join(root, ".claude", "skills")
            plan = os.path.join(skills, "factory-status")
            check("install: from a plugin cache the skills are copies, listed as such, and no skill is ignored",
                  code == 0 and os.path.isdir(plan) and not os.path.islink(plan) and "mode: copy" in manifest_of(root)
                  and "source: cache" in manifest_of(root) and "plugin cache" in output
                  and not any(line.startswith(".claude/") for line in ignore_lines(root)),
                  f"exit {code}; {manifest_of(root)[:3]}; {output.strip()[-200:]}")
            code, output = run_runner(project_runner(root), root, "update", "--from", source, "--link", env={"HOME": home})
            check("update: --link switches the project's copies to links into a checkout, listed and ignored",
                  code == 0 and os.path.islink(plan) and "mode: link" in manifest_of(root)
                  and "source: checkout" in manifest_of(root) and ".claude/skills/factory-status" in ignore_lines(root),
                  f"exit {code}; {manifest_of(root)[:3]}; {output.strip()[-200:]}")
            code, output = run_runner(project_runner(root), root, "update", "--from", cached, "--link", env={"HOME": home})
            check("update: a link into a checkout follows to a cache when named, and the report warns about the cache",
                  code == 0 and "/9.0.0/" in real_path(plan) and "plugin cache" in output
                  and "kept the project's own" not in output, f"exit {code}; {os.path.realpath(plan)}; {output.strip()[-300:]}")
            code, output = run_runner(project_runner(root), root, "update", "--from", cached, "--copy", env={"HOME": home})
            check("update: --copy switches back to copies and drops the ignore lines",
                  code == 0 and os.path.isdir(plan) and not os.path.islink(plan) and "mode: copy" in manifest_of(root)
                  and ".claude/skills/factory-status" not in ignore_lines(root), f"exit {code}; {ignore_lines(root)}")
        for root in throwaway():
            build_project(root)
            run_setup(runner, root, "--tool", "none", "--from", source)
            os.makedirs(os.path.join(root, ".claude", "skills"))
            os.symlink(os.path.join(root, "nowhere"), os.path.join(root, ".claude", "skills", "gone-skill"))
            gate = os.path.join(root, ".agents", "factory", "story-gate.py")
            result = subprocess.run([sys.executable, gate, "--status", "--brief"], cwd=root, capture_output=True,
                                    text=True, encoding="utf-8", errors="replace")
            check("status: --brief names a skill link that points nowhere and the update that relinks it",
                  "gone-skill points nowhere" in result.stdout and "/factory-update" in result.stdout,
                  result.stdout.strip()[-300:] + result.stderr.strip()[-200:])
    for root in throwaway():
        # a copy from before the list: taken over only byte for byte, an edited one is the project's
        build_project(root)
        run_setup(runner, root, "--tool", "claude", "--from", source, "--copy")
        skills = os.path.join(root, ".claude", "skills")
        os.remove(os.path.join(skills, ".dca-factory-skills"))
        with open(os.path.join(skills, "factory-status", "SKILL.md"), "a", encoding="utf-8") as handle:
            handle.write("# edited by the project\n")
        code, output = run_runner(project_runner(root), root, "update", "--from", source)
        check("update: a copy from before the list is taken over only byte for byte; an edited one is kept and named",
              code == 0 and "edited by the project" in open(os.path.join(skills, "factory-status", "SKILL.md"), encoding="utf-8").read()
              and "kept the project's own .claude/skills/factory-status" in output and "factory-status" not in manifest_of(root)
              and "factory-help" in manifest_of(root), f"exit {code}; {output.strip()[-300:]}")
    for root in throwaway():
        build_project(root)
        code, output = run_setup(runner, root, "--tool", "claude", "--from", source)
        check("install: for Claude Code the report names the second listing under the plugin's namespace",
              "dca-factory:<skill>" in output, output.strip()[-300:])
    # one parser: factory.sh asks the cli, the runner calls its readers, both read with the gate's — and the gate only decides
    def cli(root, *argv):
        done = subprocess.run([sys.executable, cli_in(root), *argv], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        return done.returncode, done.stdout.strip()

    for root in throwaway():
        build_project(root, profile=PROFILE + 'model.claude.tidy: "haiku"\nmodel.claude: sonnet\n'
                                             "carrier.build: dca-core:dca-modelling\nreview.ddd: review-ddd\n")
        run_setup(runner, root, "--tool", "none", "--from", source)
        heads = cli(root, "--command-heads")[1].split()
        check("cli: --get, --command-heads, --carriers, --carrier-lines and --model read the profile as the gate does",
              cli(root, "--get", "carrier.build")[1] == "dca-core:dca-modelling"
              and cli(root, "--get", "nothing-here")[1] == ""
              and heads and len(heads) == len(set(heads)) and all(not h.startswith("{{") for h in heads)
              and cli(root, "--carriers")[1].split("\n") == ["dca-modelling", "review-ddd"]
              and "carrier.build dca-core:dca-modelling" in cli(root, "--carrier-lines")[1].split("\n")
              and cli(root, "--model", "claude", "tidy")[1] == "haiku" and cli(root, "--model", "claude", "build")[1] == "sonnet"
              and cli(root, "--model", "codex", "build")[1] == "",
              f"{heads}; {cli(root, '--carriers')[1]!r}; {cli(root, '--model', 'claude', 'tidy')[1]!r}")
        write_file(root, ".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: `changes-requested`\n")
        write_file(root, ".dca-factory/runs/STORY-1/build.md", "# Build\n\n## needs-human\n- decision: STORY-1-01. The browser…\n")
        write_file(root, ".dca-factory/runs/STORY-1/tidy.md", "# Tidy\n\n## needs-human\n(none)\n")
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md", "---\nid: STORY-1-01\nstory: STORY-1\nstage: build\n---\n\n# Q?\n")
        write_file(root, "product/epics/sample/STORY-1/decisions/02.md",
                   "---\nid: STORY-1-02\nstory: STORY-1\nstage: plan\n---\n\n# Q?\n\n## Answer\nanswer: yes\nby: x\nat: y\n")
        read = package_probe(runner, "import json, os\nrun = pkg.Run(pkg.run_options([]), os.getcwd(), '.dca-factory/runs')\n"
                             "print(json.dumps([run.verdict_of('STORY-1'), run.verdict_of('STORY-9'), "
                             "pkg.needs_human_lines('.dca-factory/runs/STORY-1/build.md', 'STORY-1'), "
                             "pkg.needs_human_lines('.dca-factory/runs/STORY-1/tidy.md'), run.open_decisions('STORY-1')]))",
                             cwd=root)
        check("runner: reads the verdict, a stage's needs-human and the open records as the gate does",
              json.loads(read or "[]") == ["changes-requested", "", ["STORY-1-01\tbuild\tproduct/epics/sample/STORY-1/decisions/01.md"],
                                           None, "product/epics/sample/STORY-1/decisions/01.md"], read)
        # the project's own runner copy runs with the cli and the package beside its gate: two entry points of one
        # package, so one release by construction
        code, output = run_runner(project_runner(root), root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                                  env={"FACTORY_ISOLATION": "off"})
        check("runner: the project's own copy of the runner runs with the cli and the package beside its gate",
              code != 2 and "Nothing was started" not in output, f"exit {code}; {output.strip()[-200:]}")
        # no package, or no cli: nothing runs
        package = os.path.join(root, ".agents", "factory", PACKAGE)
        shutil.move(package, package + ".away")
        code, output = run_runner(project_runner(root), root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                                  env={"FACTORY_ISOLATION": "off"})
        shutil.move(package + ".away", package)
        check("runner: without the package beside the gate nothing is started, and the update is named",
              code == 2 and f"no {PACKAGE}/ beside the gate" in output, f"exit {code}; {output.strip()[-200:]}")
        project_cli = cli_in(root)
        os.remove(project_cli)
        code, output = run_runner(project_runner(root), root, "run", "--story", "STORY-1", "--tool", "claude", "--dry-run",
                                  env={"FACTORY_ISOLATION": "off"})
        check("runner: without the cli beside the gate nothing is started, and the update is named",
              code == 2 and "no factory-cli.py beside the gate" in output, f"exit {code}; {output.strip()[-200:]}")
        code, output = run_runner(project_runner(root), root, "update", "--from", source)
        stamp = open(os.path.join(root, ".agents", "factory", "gate.installed"), encoding="utf-8").read()
        check("update: puts the cli beside the gate, and the record names the files of the release and their hash",
              code == 0 and os.path.isfile(project_cli) and "files: story-gate.py factory-cli.py" in stamp
              and re.search(r"^sha256: [0-9a-f]{64}$", stamp, re.M) is not None,
              f"exit {code}; {stamp.strip()}")
        handed = subprocess.run([sys.executable, os.path.join(root, ".agents", "factory", "story-gate.py"),
                                 "--status", "--brief"], cwd=root, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
        check("gate: a flag that moved to the cli is handed over, so an older caller still gets its answer",
              handed.returncode == 0 and handed.stdout.startswith("factory:"), handed.stdout.strip()[:200])
    modules = package_text(runner, MODULES + (GATE_MODULE, CLI_MODULE) + RUNNER_MODULES)
    gate_text = "\n".join(modules[m] for m in GATE_SIDE)
    cli_text = "\n".join(modules[m] for m in MODULES + (CLI_MODULE,) + RUNNER_MODULES if m not in GATE_SIDE)
    runner_text = open(runner, encoding="utf-8").read()
    observe_text = open(os.path.join(os.path.dirname(runner), "..", "..", "factory-verify", "scripts", "observe.py"),
                        encoding="utf-8").read()
    # one owner per name: a module that defines a name another defines too hides it from its own code, and every
    # module imports what it uses by name from the one module that defines it — from above, never from below
    defined = lambda text: set(re.findall(r"^def (\w+)\(", text, re.M)) | set(re.findall(r"^class (\w+)\b", text, re.M)) \
        | set(re.findall(r"^([A-Z_][A-Z0-9_]*) = ", text, re.M))
    owners = {}
    for name in MODULES:
        for symbol in defined(modules[name]) - {"main"}:
            owners.setdefault(symbol, []).append(name)
    shadowed = sorted(f"{symbol}: {', '.join(at)}" for symbol, at in owners.items() if len(at) > 1)
    check("package: no module defines a function, class or constant another module defines", not shadowed, shadowed)
    # a module at the package's top imports from the ones above it; what is in a context, the shared kernel and the
    # building blocks, it imports from wherever it is — the layer check below holds those
    upward = [f"{name} imports from {source}" for name in MODULES
              for source in re.findall(r"^from \.(\w+)\b[\w.]* import", modules[name], re.M)
              if source not in LAYERED and (source not in MODULES or MODULES.index(source) >= MODULES.index(name))]
    merged = [name for name in MODULES if "globals().update" in modules[name] or "import *" in modules[name]]
    check("package: every module imports by name from the modules above it — no star, no namespace merge, no cycle",
          not upward and not merged, upward + merged)
    package = package_dir(runner)
    placed = architecture.place_findings(package)
    check("package: every module has its place in the layers — at the top only the version stamp", not placed, placed[:8])
    layered = architecture.layer_findings(package)
    check("package: every import follows the layers — DCA-ONI-001/002, DCA-HEX-001/002/006, DCA-LAY-003, "
          "DCA-STR-002/003/004/006", not layered, layered[:8])
    bare = architecture.value_findings(package)
    check("package: no bare primitive or time type in a domain field or a domain signature — each is a value object; "
          "a single yes/no fact may be a bool field, never a bool parameter",
          not bare, bare[:8])
    decorated = architecture.marker_findings(package)
    check("package: a value, an identifier, a domain event is a frozen dataclass by its base — no decorator of its own",
          not decorated, decorated[:8])
    ports = architecture.port_findings(package)
    check("package: every output port is marked, implemented, and implemented outside the core — DCA-HEX-009/010, "
          "DCA-TAC-015/020", not ports, ports[:8])
    cycles = architecture.cycle_findings(package)
    check("package: no import cycle among the package's modules", not cycles, cycles[:4])
    entries = {name: open(os.path.join(os.path.dirname(runner), name), encoding="utf-8").read()
               for name in ("story-gate.py", "factory-cli.py")}
    check("package: story-gate.py and factory-cli.py are entry points — a Python older than 3.12 refused, bytecode in "
          "the user's cache, never in the project, the package's main, nothing more",
          all(len(text.splitlines()) <= 14 and "sys.version_info < (3, 12)" in text
              and "sys.pycache_prefix = sys.pycache_prefix or" in text
              and "dont_write_bytecode" not in text and "import main" in text
              for text in entries.values()), {k: len(v.splitlines()) for k, v in entries.items()})
    check("stages: no list of stage names outside the gate's table — the gate, the cli and the runner read STAGES",
          not stage_lists(modules, runner_text), stage_lists(modules, runner_text))
    check("gate: carries no colour code and no session-log path — those are the cli's",
          "\\x1b[" not in gate_text and ".claude/projects" not in gate_text
          and "\\x1b[" in package_text(runner, ("delivery/adapter/incoming/cli/terminal",))[
              "delivery/adapter/incoming/cli/terminal"])
    parsed = [l.strip()[:80] for l in runner_text.splitlines()
              if "sed -n" in l and not l.strip().startswith("#")
              and re.search(r"profile|judge\.md|needs-human|\$DECISIONS|carrier\.|model\\\.", l)]
    check("runner: factory.sh parses no profile, stage file or record itself — every read goes through the cli",
          not parsed, parsed[:3])
    # the runner reads in its own process: a cli process per question costs a Python start each, ~0.1 s, some
    # twenty times a stage; what is left as a process changes state — the release, a skeleton, a worktree, the schedule
    reader_verbs = ("--get", "--model", "--kind", "--start", "--command-heads", "--perspectives", "--place", "--usage",
                    "--usage-from", "--journal-line", "--claim")
    run_text = "\n".join(modules[m] for m in RUNNER_MODULES)
    spawned = sorted({verb for verb in reader_verbs
                      if re.search(rf'self\.cli\([^)]*"{re.escape(verb)}"', run_text)
                      or re.search(rf'self\.cli_path,[^\]]*"{re.escape(verb)}"', run_text)})
    check("runner: reads the profile, the stage files, the records and the journal in its own process — no cli for a question",
          not spawned, spawned)
    # a jump is the way a rule names (WP-167): the run's use case returns no stage it named itself
    route_module = "delivery/application/delivery/run_story"
    route_text = package_text(runner, (route_module,))[route_module]
    named = re.findall(r"return (?:PLAN|TEST|BUILD|TIDY|JUDGE|DOCUMENT|ADOPT|INTEGRATE|StageName\()", route_text)
    check("runner: jumps where a rule's `goes` says — the run names no stage it returns to",
          not named and route_text.count('jump("') >= 5, named)
    duplicated = [n for n in ("CRITERION", "MAPPING_ROW", "SELECTOR") if re.search(rf"^{n} = re\.compile", observe_text, re.M)]
    check("observe: defines no reader the gate has — it imports the gate's",
          not duplicated and "def front_matter(" not in observe_text
          and re.search(r"^from dca_factory[. ]", observe_text, re.M),
          duplicated)
    # every flag the README shows on a command line is one its program accepts
    argparse_flags = lambda text: {flag for call in re.findall(r"add_argument\(([^)]*)", text)
                                   for flag in re.findall(r'"(--[\w-]+)"', call)}
    # the cli is delivery's command line, the rulebook's (`--rules`) and learning's (`--lessons`), one entry point
    rules_module = "rulebook/adapter/incoming/cli/rules_command"
    lessons_module = "learning/adapter/incoming/cli/lessons_command"
    rules_cli = package_text(runner, (rules_module, lessons_module))[rules_module] \
        + package_text(runner, (lessons_module,))[lessons_module]
    feature_clis = package_text(runner, CLI_FEATURES)
    accepted = {"gate": argparse_flags(modules[GATE_MODULE]),
                "cli": argparse_flags(modules[CLI_MODULE]) | argparse_flags(rules_cli)
                       | {flag for text in feature_clis.values() for flag in argparse_flags(text)},
                "verify": argparse_flags(open(__file__, encoding="utf-8").read()),
                "sh": shell_flags(package_text(runner, (SHELL_MODULE,))[SHELL_MODULE])}
    readme = open(os.path.join(os.path.dirname(runner), "..", "..", "..", "README.md"), encoding="utf-8").read()
    unknown = doc_unknown_flags(readme, accepted)
    planted = doc_unknown_flags("`factory.sh run --no-such-flag` · `factory.sh follow --once`", accepted)
    check("docs: every flag the README shows for factory.sh, story-gate.py or factory-cli.py is one the program accepts",
          not unknown and planted == ["factory.sh --no-such-flag"], f"{unknown}; planted {planted}")
    shutil.rmtree(lone_home, ignore_errors=True)

    failures = [name for name, ok, _ in results if not ok]
    print(f"\nverify: {len(results) - len(failures)}/{len(results)} setup cases behaved as specified")

    return failures


# --- WP-75: one owner per place — the story carries its state, the run folder is protocol ---------------
OLD_PROFILE = ".agents/factory/factory.profile.yaml"


def package_probe(beside, code, cwd=None, env=None):
    """<code> run in a fresh interpreter over the package beside <beside>, its names in `pkg`; what it printed."""
    return subprocess.run([sys.executable, "-c", PACKAGE_PROBE + code, beside], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env).stdout.strip()


def gate_module(path):
    """The package beside a gate as one namespace, for the few functions and constants a case reads directly."""
    import importlib
    import types
    sys.dont_write_bytecode = True
    folder = os.path.dirname(os.path.abspath(path))
    if folder not in sys.path:
        sys.path.insert(0, folder)
    namespace = types.SimpleNamespace()
    for name in dotted_modules(os.path.join(folder, PACKAGE)):
        namespace.__dict__.update({k: v for k, v in vars(importlib.import_module(name)).items()
                                   if not k.startswith("__")})
    return namespace


def old_layout(root, delivered="2026-09-20T10:00:00Z"):
    """A project as dca-factory 0.48 left it: the profile under .agents/factory/, project/backlog/, a decisions
    store, run artefacts under tasks/ — beside the project's own files under tasks/."""
    write_file(root, "project/backlog/sample/epic.md", EPIC)
    write_file(root, "project/backlog/sample/STORY-1.md", STORY)
    write_file(root, "project/backlog/sample/STORY-2.md", story("STORY-2", ["STORY-1"]))
    write_file(root, "product/overview.md", PRODUCT)
    write_file(root, "product/tech.md", TECH)
    write_file(root, OLD_PROFILE, "contract: 9\ncompile: true\nbacklog: project/backlog\n")
    write_file(root, ".agents/factory/decisions/STORY-1-01.md", DECISION + ANSWER)
    write_file(root, ".agents/factory/decisions/STORY-1-accept-1.md",
               "---\nid: STORY-1-accept-1\nstory: STORY-1\nstage: document\nkind: acceptance\n"
               "asked: 2026-09-20T09:00:00Z\ndigest: none\n---\n\n# Accept STORY-1?\n\n## Answer\n"
               "answer: accepted\nby: a-human\nat: 2026-09-20T09:30:00Z\n")
    for name, text in (("plan.md", PLAN_APPLIED), ("tests.md", TESTS), ("build.md", "# Build\n"), ("tidy.md", "# Tidy\n"),
                       ("judge.md", "## Verdict\nverdict: pass\n"), ("document.md", DOCUMENT),
                       (".delivered", delivered + "\n"), (".story-digest", "0" * 64 + "\n"),
                       (".verify/journal.tsv", "2026-09-20T09:00:00Z\tgate\tdocument\texit=0\n")):
        write_file(root, f"tasks/STORY-1/{name}", text)
    write_file(root, "tasks/STORY-2/plan.md", PLAN_APPLIED.replace("STORY-1", "STORY-2"))
    write_file(root, "tasks/STORY-2/.story-digest", hashlib.sha256(
        open(os.path.join(root, "project/backlog/sample/STORY-2.md"), "rb").read()).hexdigest() + "\n")
    write_file(root, "tasks/prd.md", "# The author's PRD, from before the pipeline\n")
    write_file(root, "tasks/notes/todo.txt", "not the factory's\n")
    write_file(root, ".gitattributes", "*.png binary\ntasks/**/.verify/journal.tsv merge=union\n")
    write_file(root, "AGENTS.md", "# AGENTS.md\n")


def verify_places(args):
    """The cases of the layout with one owner per place."""
    expectations = []
    gate = gate_module(args.gate)

    def cli(root, *argv):
        return subprocess.run([sys.executable, args.cli, *argv], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")

    def gate_run(root, *argv):
        return subprocess.run([sys.executable, args.gate, *argv], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")

    # ids are unique project-wide: a second story under the same id is refused, naming both files
    for root in throwaway():
        backlog_project(root, ("STORY-2", []), extra_sources=(
            ("product/epics/other/epic.md", EPIC.replace("id: sample", "id: other")),
            ("product/epics/other/STORY-2/story.md", story("STORY-2").replace("epic: sample", "epic: other"))))
        checked = gate_run(root, "--check-backlog")
        planned = gate_run(root, "--story", "STORY-2", "--stage", "plan")
        rows, nxt, _w, listing = schedule_of(args.gate, root)
        both = ("product/epics/other/STORY-2/story.md", "product/epics/sample/STORY-2/story.md")
        expectations.append(("ids: a story id used twice is refused by the backlog check, the plan gate and the schedule, "
                             "naming both files",
                             checked.returncode == 1 and all(p in checked.stdout for p in both) and "not unique" in checked.stdout
                             and planned.returncode == 1 and all(p in planned.stdout for p in both)
                             and rows.get("STORY-1", ("",))[0] == "ready"
                             and sum(1 for line in listing.splitlines() if "not unique" in line and "STORY-2" in line) == 2
                             and nxt.startswith("STORY-1"),
                             f"check {checked.returncode}: {checked.stdout.strip()[-200:]} | plan {planned.returncode} | "
                             f"{listing.strip()[-300:]}"))

    # an epic the story names and nobody wrote is the `epic` check's refusal: the other checks still run
    for root in throwaway():
        backlog_project(root, extra_sources=(
            ("product/epics/nowhere/STORY-2/story.md", story("STORY-2").replace("epic: sample", "epic: nowhere")),))
        checked = gate_run(root, "--check-backlog")
        planned = gate_run(root, "--story", "STORY-2", "--stage", "plan")
        expectations.append(("epics: a story naming an epic without epic.md is refused by the `epic` check of the backlog "
                             "check and the plan gate, and the other checks still run",
                             checked.returncode == 1 and "gate:fail STORY-2 epic" in checked.stdout
                             and "has no epic.md" in checked.stdout
                             and planned.returncode == 1 and "gate:fail epic" in planned.stdout
                             and "gate:fail gate" not in planned.stdout and "gate:pass story" in planned.stdout,
                             f"check {checked.returncode}: {checked.stdout.strip()[-300:]} | plan {planned.returncode}: "
                             f"{planned.stdout.strip()[-400:]}"))

    # the run folder is protocol: deleted after two deliveries, nothing about state changes
    for root in throwaway():
        backlog_project(root, ("STORY-2", ["STORY-1"]), ("STORY-3", ["STORY-2"]),
                        story=delivered_story(STORY, "2026-09-21T10:00:00Z"),
                        extra_sources=(("product/epics/sample/STORY-2/story.md",
                                        delivered_story(story("STORY-2", ["STORY-1"]), "2026-09-22T10:00:00Z")),
                                       (".dca-factory/runs/STORY-1/document.md", DOCUMENT),
                                       (".dca-factory/runs/STORY-2/document.md", DOCUMENT),
                                       (".dca-factory/evidence/STORY-2/journal.tsv",
                                        "2026-09-22T09:00:00Z\tstage-start\tplan\ttool=x\n"
                                        "2026-09-22T09:10:00Z\tstage-end\tplan\texit=0\n")))
        before = schedule_of(args.gate, root)
        status_before = cli(root, "--status", "--part", "backlog", "--format", "json").stdout
        shutil.rmtree(os.path.join(root, ".dca-factory"))
        after = schedule_of(args.gate, root)
        status_after = cli(root, "--status", "--part", "backlog", "--format", "json").stdout
        states = lambda text: [(r["story"], r["state"], r["delivered"]) for r in json.loads(text or "{}").get("rows", [])]
        expectations.append(("runs: deleting the run folder after two delivered stories changes no state — the schedule, "
                             "the dependencies and the status read the same, only the tokens are gone",
                             before[0] == after[0] and before[1] == after[1] == "STORY-3 plan"
                             and after[0].get("STORY-2") == ("delivered", None) and states(status_before) == states(status_after)
                             and [s for _st, s, _d in states(status_after)][:2] == ["delivered", "delivered"],
                             f"{before[0]} → {after[0]}; next {before[1]} → {after[1]}; {states(status_after)}"))

    # code in the checkout that no run folder claims: nothing starts on top of it — unless a story was delivered
    # after HEAD, whose code waits for its commit
    for root in throwaway():
        backlog_project(root, ("STORY-2", []), extra_sources=((".gitignore", "green/\n"),))
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        clean = schedule_of(args.gate, root)
        os.remove(os.path.join(root, "src", "test", "java", "com", "example", "WidgetUnitTest.java"))
        gone = schedule_of(args.gate, root)
        write_file(root, "src/main/java/com/example/Thing.java", "class Thing {}\n")
        stray = schedule_of(args.gate, root)
        mark_delivered(root, "STORY-1", (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        delivered_since = schedule_of(args.gate, root)
        expectations.append(("runs: a changed source file that no story's run folder claims stops the schedule and is named — "
                             "a file that is gone does not; a story delivered since the last commit explains it, and the "
                             "next story runs",
                             clean[1].startswith("STORY-1") and gone[1].startswith("STORY-1") and stray[1].startswith("none")
                             and "no story's run folder claims" in stray[1]
                             and "src/main/java/com/example/Thing.java" in stray[1] and delivered_since[1] == "STORY-2 plan",
                             f"clean {clean[1]!r}; gone {gone[1]!r}; stray {stray[1]!r}; since {delivered_since[1]!r}"))

    # the gate's one write into a story keeps everything else byte for byte, line endings included
    for root in throwaway():
        crlf = STORY.replace("\n", "\r\n")
        path = os.path.join(root, "story.md")
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(crlf)
        gate.write_story_fields(path, status="delivered", delivered="2026-09-28T10:00:00Z")
        with open(path, encoding="utf-8", newline="") as handle:
            written = handle.read()
        gate.write_story_fields(path, status="approved", delivered=None)
        with open(path, encoding="utf-8", newline="") as handle:
            restored = handle.read()
        expectations.append(("story: `status: delivered` and `delivered:` are written into the front matter and taken out "
                             "again with every other byte as it was, line endings included",
                             written == crlf.replace("status: approved\r\n",
                                                     "status: delivered\r\ndelivered: 2026-09-28T10:00:00Z\r\n")
                             and restored == crlf,
                             f"{written[:160]!r}"))

    # an older layout is named and not read: the story gate fails on it, the backlog check notes it
    for root in throwaway():
        build_project(root)
        os.makedirs(os.path.join(root, ".agents", "factory"), exist_ok=True)
        os.replace(os.path.join(root, "dca-factory.profile.yaml"), os.path.join(root, OLD_PROFILE))
        os.rename(os.path.join(root, "product"), os.path.join(root, "project"))
        os.rename(os.path.join(root, "project", "epics"), os.path.join(root, "project", "backlog"))
        planned = gate_run(root, "--story", "STORY-1", "--stage", "plan")
        checked = gate_run(root, "--check-backlog")
        expectations.append(("layout: the profile under .agents/factory/ and project/backlog/ are named as the older layout "
                             "with the update that migrates it, and the story gate does not run on them",
                             planned.returncode == 1 and "gate:fail layout" in planned.stdout
                             and "factory.sh update" in planned.stdout and "dca-factory.profile.yaml" in planned.stdout
                             and "project/backlog/ is now product/epics/" in planned.stdout
                             and "gate:note layout" in checked.stdout,
                             planned.stdout.strip()[-400:]))

    # the migration: once, idempotent, and the project's own files under tasks/ untouched
    for root in throwaway():
        old_layout(root)
        foreign_before = {p: open(os.path.join(root, p), "rb").read() for p in ("tasks/prd.md", "tasks/notes/todo.txt")}
        first = cli(root, "--migrate-layout")
        digest_after_first = tree_digest(root)
        second = cli(root, "--migrate-layout")
        rows, nxt, _w, listing = schedule_of(args.gate, root)
        story_1 = open(os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md"), encoding="utf-8").read()
        profile = open(os.path.join(root, "dca-factory.profile.yaml"), encoding="utf-8").read()
        digest_2 = open(os.path.join(root, ".dca-factory", "evidence", "STORY-2", ".story-digest"), encoding="utf-8").read().strip()
        expectations.append(("migrate: the profile moves to the root with `epics:` and the contract, project/backlog/ becomes "
                             "product/epics/, each record lands beside its story, the run artefacts move and the delivery "
                             "goes into the story — the project's own files under tasks/ untouched, a second run moves nothing",
                             first.returncode == 0 and "status: delivered\ndelivered: 2026-09-20T10:00:00Z" in story_1
                             and "epics: product/epics" in profile and "backlog:" not in profile
                             and f"contract: {gate_module(args.gate).CONTRACT}" in profile
                             and not os.path.exists(os.path.join(root, OLD_PROFILE))
                             and os.path.isfile(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"))
                             and os.path.isfile(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "accept-1.md"))
                             and not os.path.exists(os.path.join(root, ".agents", "factory", "decisions"))
                             and os.path.isfile(os.path.join(root, ".dca-factory", "runs", "STORY-1", "document.md"))
                             and not os.path.exists(os.path.join(root, ".dca-factory", "runs", "STORY-1", ".delivered"))
                             and not os.path.exists(os.path.join(root, "tasks", "STORY-1"))
                             and all(open(os.path.join(root, p), "rb").read() == c for p, c in foreign_before.items())
                             and digest_2 == story_digest(os.path.join(root, "product", "epics", "sample", "STORY-2", "story.md"))
                             and ".dca-factory/evidence/**/journal.tsv merge=union"
                             in open(os.path.join(root, ".gitattributes"), encoding="utf-8").read()
                             and "nothing to move" in second.stdout and tree_digest(root) == digest_after_first
                             and rows.get("STORY-1") == ("delivered", None) and rows.get("STORY-2", ("",))[0] == "in-progress",
                             f"{first.stdout.strip()[-500:]} | second: {second.stdout.strip()} | {rows}"))

    # contract 17: what proves a story's work leaves its run folder — `update` moves `.verify/` and the marks to the
    # evidence folder beside it, keeps what is there already, and moves nothing a second time
    for root in throwaway():
        backlog_project(root, extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", "# Plan\n"),
            (".dca-factory/runs/STORY-1/.verify/journal.tsv", "2026-10-01T10:00:00Z\tgate\tplan\texit=0\n"),
            (".dca-factory/runs/STORY-1/.verify/base-tree", "none\n"),
            (".dca-factory/runs/STORY-1/.tests-red", "a.b#c\t" + "0" * 64 + "\n"),
            (".dca-factory/runs/STORY-1/.rounds", "2\n"),
            (".dca-factory/evidence/STORY-1/.rounds", "1\n"),
            (".gitattributes", ".dca-factory/runs/**/.verify/journal.tsv merge=union\n")))
        first = cli(root, "--migrate-layout")
        second = cli(root, "--migrate-layout")
        run_dir, ev = (os.path.join(root, ".dca-factory", part, "STORY-1") for part in ("runs", "evidence"))
        expectations.append(("migrate: the journal, the base tree and the marks move from the run folder to the evidence "
                             "folder, a mark there already is kept and said, the hand-overs stay, the merge rule follows",
                             first.returncode == 0 and os.path.isfile(os.path.join(ev, "journal.tsv"))
                             and os.path.isfile(os.path.join(ev, "base-tree")) and os.path.isfile(os.path.join(ev, ".tests-red"))
                             and open(os.path.join(ev, ".rounds"), encoding="utf-8").read() == "1\n"
                             and "the run folder's dropped: .rounds" in first.stdout
                             and not os.path.exists(os.path.join(run_dir, ".verify"))
                             and os.path.isfile(os.path.join(run_dir, "plan.md"))
                             and ".dca-factory/evidence/**/journal.tsv merge=union"
                             in open(os.path.join(root, ".gitattributes"), encoding="utf-8").read()
                             and "evidence →" not in second.stdout,
                             first.stdout + second.stdout))

    # WP-150 D: a story from before the record is read once from its hand-overs, then its journal is the record
    for root in throwaway():
        backlog_project(root, extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Open assumptions\n- the order\n- none\n"),
            (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
                                                   "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n"
                                                   "|---|---|---|---|---|---|\n"
                                                   "| ddd | a.java:1 | minor | w | domain-term: says Item | rename |\n"),
            (".dca-factory/evidence/STORY-1/journal.tsv", "2026-10-01T10:00:00Z\tgate\tplan\texit=0\tseq=1\n")))
        first = cli(root, "--migrate-layout")
        second = cli(root, "--migrate-layout")
        for name in ("plan.md", "judge.md"):
            os.remove(os.path.join(root, ".dca-factory", "runs", "STORY-1", name))
        shown_ = cli(root, "--status", "--story", "STORY-1", "--format", "json")
        journal = open(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv")), encoding="utf-8").read()
        try:
            signals = json.loads(shown_.stdout)["signals"]
        except (ValueError, KeyError):
            signals = {}
        expectations.append(("migrate: a story from before the record is read once from its hand-overs — the signals "
                             "stay with the hand-overs gone, a second update writes nothing",
                             first.returncode == 0 and "the journal is the record of 1 more story" in first.stdout
                             and "the journal is the record" not in second.stdout
                             and journal.count("\trecord\t") == 1 and signals.get("plan_open") == 1
                             and signals.get("domain") == {"domain-term": 1},
                             f"{first.stdout} | {second.stdout} | {signals} | {shown_.stderr[-300:]}"))

    # contract 16: a story is a folder — the flat layout of before is named, not read, and `update` moves each story
    # with its decisions and findings into a folder named after its id, through git where the files are tracked
    for root in throwaway():
        build_project(root, tests=None)
        os.replace(os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md"),
                   os.path.join(root, "product", "epics", "sample", "STORY-1.md"))
        os.rmdir(os.path.join(root, "product", "epics", "sample", "STORY-1"))
        write_file(root, "product/epics/sample/STORY-1.decisions/01.md", DECISION + ANSWER)
        write_file(root, "product/epics/sample/STORY-1.findings.md", "| 1 | ddd | a.java:1 | minor | d | f | open |\n")
        write_file(root, "product/epics/sample/legacy-name.md", story("STORY-2"))
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        planned = gate_run(root, "--story", "STORY-1", "--stage", "plan")
        checked = gate_run(root, "--check-backlog")
        first = cli(root, "--migrate-layout")
        second = cli(root, "--migrate-layout")
        moved = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout
        rows, nxt, _w, listing = schedule_of(args.gate, root)
        folder = os.path.join(root, "product", "epics", "sample")
        expectations.append(("layout: flat story files are named as the older layout and not read; the update moves each "
                             "into a folder named after its id with its decisions and findings, through git, once",
                             planned.returncode == 1 and "flat layout" in planned.stdout
                             and "gate:note layout" in checked.stdout and "flat layout" in checked.stdout
                             and first.returncode == 0
                             and os.path.isfile(os.path.join(folder, "STORY-1", "story.md"))
                             and os.path.isfile(os.path.join(folder, "STORY-1", "decisions", "01.md"))
                             and os.path.isfile(os.path.join(folder, "STORY-1", "findings.md"))
                             and os.path.isfile(os.path.join(folder, "STORY-2", "story.md"))
                             and not os.path.exists(os.path.join(folder, "STORY-1.md"))
                             and not os.path.exists(os.path.join(folder, "STORY-1.decisions"))
                             and not os.path.exists(os.path.join(folder, "legacy-name.md"))
                             and "R  product/epics/sample/STORY-1.md -> product/epics/sample/STORY-1/story.md" in moved
                             and "nothing to move" in second.stdout
                             and rows.get("STORY-1", ("",))[0] in ("ready", "resumable", "in-progress") and "STORY-2" in rows,
                             f"plan {planned.stdout.strip()[-200:]} | {first.stdout.strip()[-400:]} | {moved} | {rows}"))

    # epics in order: an epic's `depends_on:` holds its stories until every story of the epic it names is delivered;
    # without one, the earlier epic's story goes first; an unknown epic or a cycle is refused by the backlog check
    def epic(name, deps=()):
        return EPIC.replace("id: sample", f"id: {name}").replace("---\n\n#", f"depends_on: [{', '.join(deps)}]\n---\n\n#", 1)

    def epic_story(sid, name):
        return story(sid).replace("epic: sample", f"epic: {name}")
    for root in throwaway():
        backlog_project(root, extra_sources=(
            ("product/epics/alpha/epic.md", epic("alpha")),
            ("product/epics/alpha/ZZZ-1/story.md", epic_story("ZZZ-1", "alpha")),
            ("product/epics/beta/epic.md", epic("beta")),
            ("product/epics/beta/AAA-1/story.md", epic_story("AAA-1", "beta")),
            ("product/epics/gamma/epic.md", epic("gamma", ["alpha"])),
            ("product/epics/gamma/BBB-1/story.md", epic_story("BBB-1", "gamma"))))
        os.remove(os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md"))
        os.rmdir(os.path.join(root, "product", "epics", "sample", "STORY-1"))
        first = schedule_of(args.gate, root)
        mark_delivered(root, "ZZZ-1", epic="alpha")
        second = schedule_of(args.gate, root)
        expectations.append(("epics: an epic's `depends_on:` holds its stories until the epic it names is delivered; "
                             "between epics without one, the earlier epic's story runs first, whatever the story ids",
                             first[1] == "ZZZ-1 plan" and first[0].get("BBB-1", ("",))[0] == "blocked"
                             and "depends on epic alpha (0 of 1 delivered)" in first[3]
                             and second[1] == "AAA-1 plan" and second[0].get("BBB-1", ("",))[0] == "ready",
                             f"{first[3].strip()} || {second[3].strip()}"))
    for root in throwaway():
        backlog_project(root, extra_sources=(
            ("product/epics/alpha/epic.md", epic("alpha", ["nowhere"])),
            ("product/epics/alpha/ZZZ-1/story.md", epic_story("ZZZ-1", "alpha")),
            ("product/epics/beta/epic.md", epic("beta", ["gamma"])),
            ("product/epics/beta/AAA-1/story.md", epic_story("AAA-1", "beta")),
            ("product/epics/gamma/epic.md", epic("gamma", ["beta"])),
            ("product/epics/gamma/BBB-1/story.md", epic_story("BBB-1", "gamma"))))
        checked = gate_run(root, "--check-backlog")
        rows, nxt, _w, listing = schedule_of(args.gate, root)
        expectations.append(("epics: an epic that depends on no epic there is or sits on a cycle is refused by the backlog "
                             "check and blocks its stories; an epic outside it runs",
                             checked.returncode == 1 and "'nowhere'" in checked.stdout
                             and "dependency cycle between epics: beta, gamma" in checked.stdout
                             and nxt == "STORY-1 plan"
                             and all(rows.get(sid, ("",))[0] == "blocked" for sid in ("ZZZ-1", "AAA-1", "BBB-1")),
                             f"{checked.stdout.strip()[-400:]} || {listing.strip()}"))

    # a criterion key that already holds in the spec with another text is said when the story is written, not when it
    # is planned: the plan would read it as a change and the delivery would replace what holds
    held = ("product/spec/widgets/scenarios.md", "# Widgets\n\n- shows-the-thing: The reader sees the old thing.\n"
            "Test: com.example.WidgetPageTest#showsTheThing\n")
    for root in throwaway():
        build_project(root, extra_sources=(held,))
        refused = gate_run(root, "--check-backlog")
        write_file(root, "product/epics/sample/STORY-1/story.md", STORY.replace(
            "## Assumptions", "## Changed expectations\n\n- The reader sees the thing, no longer the old thing.\n\n"
                              "## Assumptions"))
        backed = gate_run(root, "--check-backlog")
        expectations.append(("backlog: a criterion whose key holds in the spec with another text is refused at the "
                             "backlog check; the story's `## Changed expectations` backs it",
                             refused.returncode == 1 and "spec-delta" in refused.stdout
                             and "shows-the-thing" in refused.stdout and "gate:fail STORY-1 spec-delta" not in backed.stdout,
                             f"{refused.stdout.strip()[-300:]} || {backed.stdout.strip()[-300:]}"))

    # a word the story names that its source does not know is said while the story is written (WP-230): an event its
    # context's glossary lacks, a profile key the schema lacks — each with the nearest known word; free prose, a
    # known event and a field outside a profile line are not read
    words = ("product/spec/widgets/glossary.md", "# Glossary — Widgets\n\n| Thing recorded | ThingRecorded | event | "
             "A thing was recorded. |\n")
    for root in throwaway():
        build_project(root, extra_sources=(words,))
        write_file(root, "product/epics/sample/STORY-1/story.md", STORY.replace(
            "- shows-the-thing: The reader sees the thing.",
            "- shows-the-thing: The reader sees the thing once `ThingRecordd` and `ThingRecorded` came, ThingGone "
            "did not, and `back: build` stands.\n- uses-the-judge-model: With `model.judge: opus` in the profile the "
            "judge runs on it."))
        said = gate_run(root, "--check-backlog")
        expectations.append(("backlog: an event the glossary lacks and a profile key the schema lacks are noted with "
                             "the nearest known word; a known event, free prose and a field are not",
                             said.returncode == 0 and "`ThingRecordd`" in said.stdout and "`ThingRecorded`?" in said.stdout
                             and "`model.judge`" in said.stdout and "`model.claude.judge`" in said.stdout
                             and "ThingGone" not in said.stdout and "`back`" not in said.stdout,
                             said.stdout.strip()[-500:]))

    # a story released under contract 40 waits for its review by fresh readers (WP-230): `review.md` on its digest,
    # no row open, a cited source checked, never believed; a story released before, or without the stamp, passes
    for root in throwaway():
        gloss = ("product/spec/widgets/glossary.md", "# Glossary — Widgets\n\n| Thing | Thing | term | A thing. |\n")
        build_project(root, extra_sources=(gloss,))
        story_file = os.path.join(root, "product/epics/sample/STORY-1/story.md")
        write_file(root, "product/epics/sample/STORY-1/story.md", STORY.replace("status: approved",
                                                                                "status: approved\napproved_contract: 40"))
        digest = subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from dca_factory.delivery.adapter."
             "outgoing.files.story_layout import story_digest; print(story_digest(sys.argv[2]))",
             os.path.dirname(os.path.abspath(args.gate)), story_file], capture_output=True, text=True).stdout.strip()
        def review(on, row):
            write_file(root, "product/epics/sample/STORY-1/review.md",
                       f"---\nstory: STORY-1\ndigest: {on}\nreaders:\n  comprehension: ran\n  critic: ran\n---\n\n"
                       "# Review\n\n## Findings\n\n| # | line | source | cites | kind | proposed | became |\n"
                       f"|---|---|---|---|---|---|---|\n{row}\n")
            return gate_run(root, "--check-backlog")
        missing = gate_run(root, "--check-backlog")
        corrected = "| 1 | 12 | product/spec/widgets/glossary.md:3 | Thing | source-decides | thing | corrected |"
        held = review(digest, corrected)
        stale = review("0" * 64, corrected)
        invented = review(digest, corrected.replace(":3 |", ":3 |").replace("| Thing |", "| Widget |"))
        asked = review(digest, "| 1 | 12 | — | — | open | Does an archived thing count? | asked |")
        # an answer applied after the review writes `- answered:` into the story; the review stays on its digest (WP-235)
        with open(story_file, "a", encoding="utf-8") as handle:
            handle.write("- answered: an archived thing counts (DEC-STORY-1-01)\n")
        applied = review(digest, corrected)
        write_file(root, "product/epics/sample/STORY-1/story.md", STORY)
        os.remove(os.path.join(root, "product/epics/sample/STORY-1/review.md"))
        older = gate_run(root, "--check-backlog")
        expectations.append(("backlog: a story released from contract 40 needs `review.md` on its digest with nothing "
                             "open; a cited source that does not hold is open; one released before passes",
                             missing.returncode == 1 and "story-review" in missing.stdout
                             and held.returncode == 0 and "gate:fail" not in held.stdout
                             and "did not run" not in held.stdout
                             and stale.returncode == 1 and "earlier text" in stale.stdout
                             and invented.returncode == 1 and "`Widget`" in invented.stdout
                             and asked.returncode == 1 and "archived" in asked.stdout
                             and applied.returncode == 0 and "earlier text" not in applied.stdout
                             and "story-review" not in older.stdout,
                             " || ".join(r.stdout.strip()[-200:] for r in (missing, held, stale, invented, asked, applied,
                                                                            older))))

    # a story released under contract 43 cites an identity (WP-243 #1): `<file>#<anchor>` holds wherever the lines
    # around it move, an anchor gone refuses, and a line citation is no longer read
    for root in throwaway():
        gloss = ("product/spec/widgets/glossary.md", "# Glossary — Widgets\n\n### Thing (thing)\n\nA thing.\n")
        build_project(root, extra_sources=(gloss,))
        story_file = os.path.join(root, "product/epics/sample/STORY-1/story.md")
        write_file(root, "product/epics/sample/STORY-1/story.md", STORY.replace("status: approved",
                                                                                "status: approved\napproved_contract: 43"))
        digest = subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from dca_factory.delivery.adapter."
             "outgoing.files.story_layout import story_digest; print(story_digest(sys.argv[2]))",
             os.path.dirname(os.path.abspath(args.gate)), story_file], capture_output=True, text=True).stdout.strip()
        def anchored(source):
            write_file(root, "product/epics/sample/STORY-1/review.md",
                       f"---\nstory: STORY-1\ndigest: {digest}\nreaders:\n  critic: ran\n---\n\n# Review\n\n"
                       "## Findings\n\n| # | line | source | cites | kind | proposed | became |\n"
                       f"|---|---|---|---|---|---|---|\n| 1 | 12 | {source} | Thing | source-decides | thing | corrected |\n")
            return gate_run(root, "--check-backlog")
        held = anchored("product/spec/widgets/glossary.md#Thing")
        write_file(root, *gloss[:1], "# Glossary — Widgets\n\n### Gadget\n\nA gadget.\n\n### Thing (thing)\n\nA thing.\n")
        moved = anchored("product/spec/widgets/glossary.md#Thing")
        lined = anchored("product/spec/widgets/glossary.md:7")
        write_file(root, *gloss[:1], "# Glossary — Widgets\n\n### Gadget\n\nA gadget, no longer the other.\n")
        gone = anchored("product/spec/widgets/glossary.md#Thing")
        expectations.append(("backlog: under contract 43 a review row cites `<file>#<anchor>` — it holds after the "
                             "glossary's lines moved, refuses once the term is gone, and a `<file>:<line>` is refused",
                             held.returncode == 0 and moved.returncode == 0 and "gate:fail" not in moved.stdout
                             and lined.returncode == 1 and "<file>#<anchor>" in lined.stdout
                             and gone.returncode == 1 and "names no such heading" in gone.stdout,
                             " || ".join(r.stdout.strip()[-200:] for r in (held, moved, lined, gone))))

    # one configuration of the method below the factory's (WP-99): `dca.profile.yaml` gives the architecture
    # command and the places the factory's profile does not name; the factory's profile wins where it names one
    for root in throwaway():
        build_project(root)
        write_file(root, "dca.profile.yaml", "root: docs/product/\nepics: work/epics\nverify_command: ./gradlew archTest\n")
        profile_path = os.path.join(root, "dca-factory.profile.yaml")
        with open(profile_path, encoding="utf-8") as handle:
            kept = [l for l in handle if not l.startswith("architecture:")]
        with open(profile_path, "w", encoding="utf-8") as handle:
            handle.writelines(kept)
        layered = {key: cli(root, "--get", key).stdout.strip() for key in ("architecture", "product", "epics", "tech")}
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("architecture: ./gradlew test-architecture\ntech: elsewhere/tech.md\n")
        own = {key: cli(root, "--get", key).stdout.strip() for key in ("architecture", "tech", "product")}
        expectations.append(("configuration: `dca.profile.yaml` gives the architecture command and the places, `root:` "
                             "moving every place it does not name; the factory's profile wins where it names one",
                             layered == {"architecture": "./gradlew archTest", "product": "docs/product/overview.md",
                                         "epics": "work/epics", "tech": "docs/product/tech.md"}
                             and own == {"architecture": "./gradlew test-architecture", "tech": "elsewhere/tech.md",
                                         "product": "docs/product/overview.md"},
                             f"{layered} | {own}"))
    return expectations


STAGE_NAMES = ("plan", "test", "build", "tidy", "judge", "document", "adopt", "integrate")


def stage_lists(modules, runner_text):
    """Every place that lists two stage names or more by hand, outside the table and the checks registered against
    it — and any stage name the gate's `main` decides on. A stage is a row: a list beside the table drifts from it."""
    import ast
    found = []
    for label, text in ((f"{name}.py", modules[name]) for name in MODULES + (GATE_MODULE, CLI_MODULE) + RUNNER_MODULES):
        tree = ast.parse(text)
        skip = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "STAGES" for t in node.targets):
                skip.update(range(node.lineno, node.end_lineno + 1))
            if isinstance(node, ast.FunctionDef):
                for decorator in node.decorator_list:
                    skip.update(range(decorator.lineno, decorator.end_lineno + 1))
            if isinstance(node, ast.FunctionDef) and node.name == "main" and label == f"{GATE_MODULE}.py":
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Constant) and inner.value in STAGE_NAMES:
                        found.append(f"{label}:{inner.lineno} main names {inner.value!r}")
        for node in ast.walk(tree):
            if isinstance(node, (ast.Tuple, ast.List, ast.Set)) and node.lineno not in skip:
                names = [e.value for e in node.elts if isinstance(e, ast.Constant) and e.value in STAGE_NAMES]
                if len(names) >= 2:
                    found.append(f"{label}:{node.lineno} {names}")
    word = r"\b(?:" + "|".join(STAGE_NAMES) + r")\b"
    for number, line in enumerate(runner_text.splitlines(), 1):
        code = line.split(" #", 1)[0] if not line.lstrip().startswith("#") else ""
        lists = re.findall(r"\w+\+?=\(([^)]*)\)", code) + re.findall(r"\bfor \w+ in ([^;]*);", code) \
            + re.findall(r"^\s*([\w|]+)\)", code) + re.findall(r'case "([^"]*)" in', code) \
            + re.findall(r'case " ([^"]*) " in', code) \
            + re.findall(r"\bin ([\w|]+)\)", code)
        hits = [part for part in lists if len(re.findall(word, part)) >= 2]
        if hits or len(re.findall(r'\[ "\$\w+" !?= ' + word + r" \]", code)) >= 2:
            found.append(f"factory.sh:{number} {code.strip()[:90]}")
    return found


def quiet_git_maintenance():
    """The fixtures commit thousands of times, and after a commit git may start its automatic maintenance as a
    process of its own — costly where a process start is (Git Bash), and nothing a throwaway repository needs. Through
    the environment, so every git the suite and the factory start reads it; the person's own settings stay."""
    count = int(os.environ.get("GIT_CONFIG_COUNT", "0") or 0)
    for key, value in (("maintenance.auto", "false"), ("gc.auto", "0")):
        os.environ[f"GIT_CONFIG_KEY_{count}"], os.environ[f"GIT_CONFIG_VALUE_{count}"] = key, value
        count += 1
    os.environ["GIT_CONFIG_COUNT"] = str(count)


def main(argv=None):
    quiet_git_maintenance()
    parser = argparse.ArgumentParser(description="verify the factory")
    parser.add_argument("--gate", default=DEFAULT_GATE)
    parser.add_argument("--cli", default=DEFAULT_CLI, help="the CLI beside the gate (default: beside --gate)")
    parser.add_argument("--runner", default=DEFAULT_RUNNER)
    parser.add_argument("--group", choices=("all", "checks", "runner", "worktree", "setup", "unit"), default="all",
                        help="run one group only: the gate's and the schedule's checks, the runner, the worktrees "
                             "and the parallel run, the install, the package's functions called directly")
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS, metavar="N",
                        help=f"processes side by side, the fixtures of every group spread over them "
                             f"(default {DEFAULT_JOBS}: the machine's cores, at most 6; 1 runs in this process, in order)")
    parser.add_argument("--shard", metavar="I/N", help=argparse.SUPPRESS)
    parser.add_argument("--results", metavar="FILE", help=argparse.SUPPRESS)
    parser.add_argument("--junit", metavar="FILE", help="write every case as a JUnit XML report")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    if args.shard:
        index, count = (int(n) for n in args.shard.split("/"))
        SHARD[:] = [index, count]
    # The runner's cases describe the stages one by one; shared stages are the default since 0.64, so the
    # suite runs separate stages unless a case asks for shared ones (`--shared-builder`) or clears these.
    os.environ.setdefault("FACTORY_SHARED_BUILDER", "0")
    os.environ.setdefault("FACTORY_SHARED_VERIFIER", "0")
    # A person's hook file (`~/.claude/factory-hooks.json`) would change the settings every Claude stage is started
    # with; the suite holds to the pipeline's own, on every machine.
    os.environ["FACTORY_CLAUDE_HOOKS"] = os.path.join(os.sep, "nonexistent", "factory-hooks.json")
    # A suite started in the background inherits an ignored SIGINT, and every runner it starts would too — the
    # interrupt cases would then send a Ctrl-C nobody hears. A handler of our own gives the children the default.
    if hasattr(signal, "SIGINT") and signal.getsignal(signal.SIGINT) == signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.default_int_handler)
    # Every case runs in a throwaway directory, so a path given relative to the caller's directory
    # would resolve to nothing there — and the whole suite would fail with the gate merely missing.
    args.gate = os.path.abspath(args.gate)
    args.cli = os.path.abspath(args.cli) if args.cli != DEFAULT_CLI else cli_of(args.gate)
    args.runner = os.path.abspath(args.runner)

    if not os.path.isfile(args.gate):
        print(f"verify: no gate at {args.gate}")
        return 2
    if not os.path.isfile(args.cli):
        print(f"verify: no cli at {args.cli} — the gate and the cli are one release, in one folder")
        return 2
    try:
        if args.jobs > 1 and not args.shard:
            return run_shards(args)
        return run_groups(args)
    finally:
        if args.results:
            with open(args.results, "w", encoding="utf-8") as handle:
                json.dump({"rows": [(group, name, bool(ok), str(detail)) for group, name, ok, detail in RESULTS],
                           "times": [[group, name, seconds] for (group, name), seconds in TIMES.items()]}, handle)
        if args.junit:
            write_junit(args.junit)


GROUPS = ("checks", "runner", "worktree", "setup", "unit")


def run_shards(args):
    """Every group's fixtures over `--jobs` processes: one process per group and shard, at most `--jobs` at once.
    A shard's output is shown when it is done; a case every shard runs (one without a fixture) is shown and
    counted once."""
    groups = GROUPS if args.group == "all" else (args.group,)
    queue = [(group, index) for group in groups for index in range(1 if group == "unit" else args.jobs)]
    running, outputs, started = [], {}, time.monotonic()
    common = [sys.executable, os.path.abspath(__file__), "--gate", args.gate, "--cli", args.cli,
              "--runner", args.runner, "--jobs", "1"] + (["-v"] if args.verbose else [])
    print(f"verify: {len(groups)} group(s) in {args.jobs} shard(s) each, {args.jobs} at a time")
    while queue or running:
        while queue and len(running) < args.jobs:
            group, index = queue.pop(0)
            results = tempfile.NamedTemporaryFile(prefix=f"verify-{group}-{index}-", suffix=".json", delete=False)
            results.close()
            # the shard's output goes to a file, not a pipe: a pipe fills up and the shard would wait on it
            log = open(results.name + ".log", "w+", encoding="utf-8", errors="replace")
            process = subprocess.Popen(common + ["--group", group, "--shard", f"{index}/{args.jobs}",
                                                 "--results", results.name],
                                       stdout=log, stderr=subprocess.STDOUT)
            running.append((group, index, results.name, process, log, time.monotonic()))
        for entry in list(running):
            group, index, path, process, log, began = entry
            if process.poll() is None:
                continue
            running.remove(entry)
            log.seek(0)
            output = log.read()
            log.close()
            try:
                os.unlink(log.name)
            except OSError:
                pass
            try:
                with open(path, encoding="utf-8") as handle:
                    written = json.load(handle)
                found = [tuple(row) for row in written["rows"]]
                for group_, name_, seconds in written["times"]:
                    TIMES.setdefault((group_, name_), seconds)
            except (OSError, ValueError, KeyError, TypeError):
                found = []
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass
            known = {(g, n) for g, n, _ok, _d in RESULTS}
            fresh = [row for row in found if (row[0], row[1]) not in known]
            RESULTS.extend(fresh)
            names = {n for _g, n, _ok, _d in fresh}
            print(f"\n── {group} {index + 1}/{args.jobs} ({int(time.monotonic() - began)} s)")
            for line in output.splitlines():
                if line.startswith("  ok    ") and line[8:] not in names:
                    continue                       # a case every shard runs, shown by the first
                if line.startswith("verify: ") and " cases behaved" in line:
                    continue                       # the shard's count; the groups are counted below
                if line.startswith("verify: the factory behaves") or line.startswith("verify: FAILED"):
                    continue
                print(line)
            if process.returncode != 0 and all(row[2] for row in found):
                # not a case that failed — the shard itself broke off (a traceback, a missing file)
                RESULTS.append((group, f"{group} shard {index + 1}/{args.jobs} ended with exit {process.returncode}",
                                False, output[-800:]))
                print(f"  FAIL  shard ended with exit {process.returncode}: {output[-400:]}")
        if running:
            time.sleep(0.2)
    print()
    failed = 0
    for group in groups:
        rows = [row for row in RESULTS if row[0] == group]
        bad = sum(1 for row in rows if not row[2])
        failed += bad
        print(f"verify: {len(rows) - bad}/{len(rows)} {group} cases behaved as specified")
    print(f"verify: {int(time.monotonic() - started)} s")
    if failed:
        print(f"\nverify: FAILED — {failed} case(s)")
        return 1
    print("\nverify: the factory behaves as specified")
    return 0


def write_junit(path):
    """One testsuite per group, one testcase per case; a failure carries the detail."""
    from xml.sax.saxutils import quoteattr
    groups = {}
    for group, name, ok, detail in RESULTS:
        groups.setdefault(group, []).append((name, ok, detail))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<testsuites>"]
    for group, cases in groups.items():
        failed = sum(1 for _, ok, _ in cases if not ok)
        lines.append(f'  <testsuite name={quoteattr(group)} tests="{len(cases)}" failures="{failed}">')
        for name, ok, detail in cases:
            seconds = TIMES.get((group, name), 0.0)
            lines.append(f'    <testcase classname={quoteattr(group)} name={quoteattr(name)} time="{seconds:.3f}">')
            if not ok:
                lines.append(f'      <failure message={quoteattr(str(detail)[:400])}/>')
            lines.append("    </testcase>")
        lines.append("  </testsuite>")
    lines.append("</testsuites>")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def run_groups(args):
    if args.group in ("runner", "worktree", "setup", "unit"):
        return run_runner_groups(args, [], args.group)

    both_green = ["com.example.WidgetPageTest#showsTheThing",
                  "com.example.WidgetUnitTest#showsNothingWhenEmpty"]
    # two tests in one class, both covered by `test:` — one command, so one process
    unit_two = ["com.example.WidgetUnitTest#showsTheThing", "com.example.WidgetUnitTest#showsNothingWhenEmpty"]
    UNIT_TESTS = TESTS.replace("| shows-the-thing | com.example.WidgetPageTest#showsTheThing |",
                               "| shows-the-thing | com.example.WidgetUnitTest#showsTheThing |")
    UNIT_TWO = ("src/test/java/com/example/WidgetUnitTest.java",
                "class WidgetUnitTest { void showsTheThing() {} void showsNothingWhenEmpty() {} }\n")

    def expect_calls(root, counts, both=()):
        """The runner's call log against what one process per command means: `counts` is how many
        invocations named each source set; `both` are selectors that must share one invocation."""
        path = os.path.join(root, "build/runner-calls.log")
        calls = open(path, encoding="utf-8").read().splitlines() if os.path.isfile(path) else []
        problems = []
        for source_set, wanted in counts.items():
            seen = sum(1 for c in calls if f" {source_set} " in c + " ")
            if seen != wanted:
                problems.append(f"{source_set}: {seen} invocation(s), wanted {wanted}")
        if both and not any(all(s in c for s in both) for c in calls):
            problems.append(f"no single invocation carries {' and '.join(both)}")
        return [f"{p} — calls: {calls}" for p in problems]

    cases = [
        # --- the plan gate ------------------------------------------------
        (Case("plan: a complete story passes", "plan", 0,
              must_pass=("story", "approved", "epic", "context-map", "instruction-size")),
         dict()),
        # 0.219.0: the line a changed domain type has under `## Invariants` is the plan's, so its gate refuses it missing
        (Case("plan: a plan that changes a value object without an invariants line is refused at its own gate", "plan", 1,
              must_fail=("invariants",), text=("without an `## Invariants` line: Widget",)),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN.split("## Invariants")[0]),))),
        (Case("plan: a value object with its invariants line passes, no table asked for before the tests", "plan", 0,
              must_pass=("invariants",), absent=("gate:invariants` table",)),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN),))),
        (Case("plan: a profile on contract 12 is not asked for invariants at the plan gate", "plan", 0,
              absent=("gate:fail invariants",)),
         dict(profile=PROFILE + "contract: 12\n",
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN.split("## Invariants")[0]),))),
        # WP-218: an adapter shape only where the `Then` names what the adapter produces
        (Case("adapter-shape: a `Then` that shows back what the `When` entered gets no adapter shape, naming it", "plan", 1,
              must_fail=("adapter-shape",), text=("give them the port shape alone: shows-the-thing",)),
         dict(story=STORY_SCENARIOS.replace("- When the reader opens the list\n- Then the list shows the thing",
                                            "- When the reader records the thing „  Alpha  “\n- Then the list shows „Alpha“"),
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (port) and integration (adapter: WidgetPage, test: WidgetPageTest#showsAlpha)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n"),))),
        (Case("adapter-shape: a text the `When` did not enter, a status, a field or a message keep the adapter shape", "plan", 0,
              must_pass=("adapter-shape",), text=("(2)",)),
         dict(story=QUOTED_SCENARIOS.replace("- Then the list is empty\n", "- Then the answer has status 404\n"),
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#showsTwoThingsOneOpen)\n"
                              "- shows-nothing-when-empty  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#answers404)\n"),))),
        (Case("adapter-shape: a field the `Then` names keeps the adapter shape, whatever value it holds", "plan", 0,
              must_pass=("adapter-shape",)),
         dict(story=STORY_SCENARIOS.replace("- When the reader opens the list\n- Then the list shows the thing",
                                            "- When the reader records the thing „Alpha“\n- Then the field Name holds „Alpha“"),
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#keepsAlphaInTheField)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n"),))),
        (Case("adapter-shape: a plan a plan gate passed before the stamps keeps its rules and passes", "plan", 0,
              absent=("give them the port shape alone",)),
         dict(story=STORY_SCENARIOS.replace("- When the reader opens the list\n- Then the list shows the thing",
                                            "- When the reader records the thing „  Alpha  “\n- Then the list shows „Alpha“"),
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (port) and integration (adapter: WidgetPage, test: WidgetPageTest#showsAlpha)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n"),
                             (".dca-factory/evidence/STORY-1/journal.tsv", "2026-11-01T10:00:00Z\tgate\tplan\texit=0\tby=runner\tseq=1\n")))),
        (Case("plan stamp: a passing plan gate stamps the plan's digest and the contract it held the plan to", "plan", 0,
              must_pass=("adapter-shape",)),
         dict(story=QUOTED_SCENARIOS, after=plan_stamped,
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#showsTwoThingsOneOpen)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n"),))),
        (Case("adapter-shape: an older profile (contract 34) is not held to it", "plan", 0,
              absent=("give them the port shape alone",)),
         dict(profile=PROFILE + "contract: 34\n",
              story=STORY_SCENARIOS.replace("- When the reader opens the list\n- Then the list shows the thing",
                                            "- When the reader records the thing „  Alpha  “\n- Then the list shows „Alpha“"),
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (port) and integration (adapter: WidgetPage, test: WidgetPageTest#showsAlpha)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n"),))),
        (Case("plan: an epic missing a field is refused", "plan", 1, must_fail=("epic",)),
         dict(epic=EPIC.replace("domain_contact: the-expert\n", ""))),
        (Case("plan: a draft story is refused", "plan", 1, must_fail=("approved",)),
         dict(story=STORY.replace("status: approved", "status: draft"))),
        # WP-190 E: where a story's text came from decides what its stages may reach
        (Case("plan: a story from a tracker passes, its reach named", "plan", 0, must_pass=("story",),
              text=("its text came from a tracker: every stage runs offline",)),
         dict(story=STORY.replace("status: approved", "status: approved\nsource: tracker"))),
        (Case("plan: a `source:` that names no known place is refused", "plan", 1, must_fail=("story",),
              text=("`source:` names none of person, tracker, import",)),
         dict(story=STORY.replace("status: approved", "status: approved\nsource: email"))),
        (Case("plan: a story without status is skipped, not refused", "plan", 0,
              must_skip=("approved",)),
         dict(story=STORY.replace("status: approved\n", ""))),
        (Case("plan: with release: required a story without status is refused before any stage runs", "plan", 1,
              must_fail=("approved",), text=("release: required",)),
         dict(story=STORY.replace("status: approved\n", ""), profile=PROFILE + "release: required\n")),
        (Case("plan: with release: required an approved story passes", "plan", 0, must_pass=("approved",)),
         dict(profile=PROFILE + "release: required\n")),
        (Case("plan: a context that is not on the map is refused", "plan", 1,
              must_fail=("context-map",)),
         dict(context_map="# Context map\n\n| Context |\n|---|\n| Something else |\n")),
        (Case("plan: a context whose name is only part of another's or of a sentence is not on the map", "plan", 1,
              must_fail=("context-map",)),
         dict(context_map="# Context map\n\nWidgets are handled elsewhere.\n\n| Context |\n|---|\n| Widgets Admin |\n")),
        (Case("plan: no context map at all is skipped and named", "plan", 0,
              must_skip=("context-map",)),
         dict(context_map=None)),
        (Case("plan: three rounds stop the run", "plan", 1, must_fail=("rounds",)),
         dict(rounds=3)),
        (Case("plan: no project description is a note, not a failure", "plan", 0,
              text=("no product description at product/overview.md", "no technical description at product/tech.md")),
         dict()),
        (Case("plan: a complete product and technical description pass", "plan", 0, must_pass=("product", "tech")),
         dict(extra_sources=(("product/overview.md", PRODUCT), ("product/tech.md", TECH)))),
        (Case("plan: a technical description with an empty heading is refused", "plan", 1,
              must_fail=("tech",), text=("empty `## Persistence`",)),
         dict(extra_sources=(("product/tech.md", TECH.replace("One relational database.", "<!-- where -->")),))),
        (Case("plan: a `tech:` that names no file is refused", "plan", 1, must_fail=("tech",)),
         dict(profile=PROFILE + "tech: docs/tech.md\n")),
        (Case("plan: the designed map is read first — a context designed and not built yet passes", "plan", 0,
              must_pass=("context-map",), text=("is on product/domain.md",)),
         dict(context_map="# Context map\n\n| Context |\n|---|\n| Something else |\n",
              extra_sources=(("product/domain.md", "# Designed\n\n| Context |\n|---|\n| Widgets |\n"),))),
        (Case("plan: a context the designed map lacks is refused, whatever the generated map says", "plan", 1,
              must_fail=("context-map",)),
         dict(extra_sources=(("product/domain.md", "# Designed\n\n| Context |\n|---|\n| Something else |\n"),))),
        (Case("plan: a `domain:` that names no file is refused", "plan", 1, must_fail=("context-map",)),
         dict(profile=PROFILE + "domain: docs/designed.md\n")),
        (Case("plan: a product scope with an empty heading is refused, comments do not count", "plan", 1,
              must_fail=("product",), text=("empty `## Look and feel`",)),
         dict(extra_sources=(("product/overview.md", PRODUCT.replace(
             "Plain, readable, the project's own stylesheet.", "<!-- style direction -->")),))),
        (Case("plan: a product scope missing a heading is refused", "plan", 1,
              must_fail=("product",), text=("missing `## Qualities`",)),
         dict(extra_sources=(("product/overview.md", PRODUCT.replace("## Qualities", "## Quality")),))),
        (Case("plan: a `product:` that names no file is refused", "plan", 1, must_fail=("product",)),
         dict(profile=PROFILE + "product: docs/product.md\n")),
        # --- a model per stage, bound to a tool -------------------------------
        (Case("plan: model keys bound to a tool pass", "plan", 0, must_pass=("models",)),
         dict(profile=PROFILE + "model.claude.tidy: model-a\nmodel.claude: model-b\nmodel.codex.document: model-c\n")),
        (Case("plan: an unqualified model key is refused, naming the tool-bound form", "plan", 1,
              must_fail=("models",), text=("`model.tidy` names no tool", "model.<tool>.<stage>")),
         dict(profile=PROFILE + "model.tidy: model-a\n")),
        (Case("plan: a bare `model:` is refused too", "plan", 1, must_fail=("models",), text=("`model` names no tool",)),
         dict(profile=PROFILE + "model: model-a\n")),
        (Case("plan: a misspelt stage in a model key is refused", "plan", 1, must_fail=("models",),
              text=("no stage `tdy`",)),
         dict(profile=PROFILE + "model.claude.tdy: model-a\n")),
        (Case("plan: a misspelt tool in a model key is refused", "plan", 1, must_fail=("models",),
              text=("no tool `clade`",)),
         dict(profile=PROFILE + "model.clade.tidy: model-a\n")),
        # --- the scenario form of acceptance criteria -----------------------
        (Case("plan: keyed scenarios under rules pass, beside an out-of-scope section", "plan", 0,
              must_pass=("story",), text=("with 2 criterion(s)",)),
         dict(story=STORY_SCENARIOS)),
        (Case("test: a scenario's key is what the test stage binds", "test", 0,
              must_pass=("tests-mapped", "tests-red")),
         dict(story=STORY_SCENARIOS, profile=PROFILE + "contract: 14\n")),
        # WP-98: the plan's spec delta against the living spec — a change of what holds needs a person's sentence
        (Case("spec: a story that changes a criterion the spec holds, with no `## Changed expectations` and no "
              "answered decision, is refused at the test gate", "test", 1, must_fail=("spec-delta",),
              text=("no person said so",)),
         dict(extra_sources=(("product/spec/widgets/scenarios.md", "# Widgets\n\n- shows-the-thing: The reader sees the old thing.\nTest: com.example.WidgetPageTest#showsTheThing\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- changes shows-the-thing\n")))),
        (Case("spec: the same change backed by the story's `## Changed expectations` passes the spec check", "test", 0,
              must_pass=("spec-delta",), text=("backed by the story's `## Changed expectations`",)),
         dict(story=STORY.replace("## Assumptions", "## Changed expectations\n\n- The reader sees the thing, no longer the "
                                                   "old thing.\n\n## Assumptions"),
              extra_sources=(("product/spec/widgets/scenarios.md", "# Widgets\n\n- shows-the-thing: The reader sees the old thing.\nTest: com.example.WidgetPageTest#showsTheThing\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- changes shows-the-thing\n")))),
        # #164: a rule the story rewords takes what the spec holds under it along — and a rewording the story's own
        # words name needs its line in the delta
        (Case("spec: a rule `## Changed expectations` rewords, with no `rule` line in the delta, is refused", "test", 1,
              must_fail=("spec-delta",), text=('names the rule "Old"', "kept-thing follow it")),
         dict(story=STORY.replace("## Assumptions", "## Changed expectations\n\n- The rule \"Old\" reads \"New\".\n\n"
                                                   "## Assumptions"),
              extra_sources=(("product/spec/widgets/scenarios.md", "# Widgets\n\n### Rule: Old\n\n- kept-thing: It holds.\nTest: com.example.WidgetPageTest#keptThing\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n")))),
        (Case("spec: the same rewording named as `rule \"Old\" → \"New\"` passes, the held criterion following it", "test", 0,
              must_pass=("spec-delta",)),
         dict(story=STORY.replace("## Assumptions", "## Changed expectations\n\n- The rule \"Old\" reads \"New\".\n\n"
                                                   "## Assumptions"),
              extra_sources=(("product/spec/widgets/scenarios.md", "# Widgets\n\n### Rule: Old\n\n- kept-thing: It holds.\nTest: com.example.WidgetPageTest#keptThing\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- rule \"Old\" → \"New\"\n- holds kept-thing\n")))),
        (Case("spec: a delta that removes a criterion the spec does not hold is refused", "test", 1,
              must_fail=("spec-delta",), text=("`removes gone` — the spec has no `gone`",)),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- removes gone\n"),))),
        (Case("spec: the delivering gate merges the story into its context's spec with a test line per criterion",
              "document", 0, must_pass=("delivered", "spec")),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              after=lambda root: [] if os.path.isfile(os.path.join(root, "product/spec/widgets/scenarios.md")) and all(
                  line in open(os.path.join(root, "product/spec/widgets/scenarios.md"), encoding="utf-8").read() for line in
                  ("- shows-nothing-when-empty: With nothing recorded", "Test: com.example.WidgetUnitTest#showsNothingWhenEmpty",
                   "Test: com.example.WidgetPageTest#showsTheThing")) and "(happy path)" not in open(
                  os.path.join(root, "product/spec/widgets/scenarios.md"), encoding="utf-8").read()
              else ["product/spec/widgets/scenarios.md does not hold both criteria with their test lines"])),
        (Case("spec: a test line of the spec whose test is gone stops the delivering gate", "document", 1,
              must_fail=("spec-tests",), text=("names a test that is gone",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=(("product/spec/widgets/scenarios.md",
                              "# Widgets\n\n- older-thing: An older thing holds.\nTest: com.example.GoneTest#older\n"),))),
        # WP-105: the spec per feature — a new feature is born in the delta, a criterion that changes feature moves,
        # the delivery writes the feature's file and checks the spec's shape before it writes
        (Case("spec: a story's feature the context does not have yet is refused without `adds feature`", "test", 1,
              must_fail=("spec-delta",), text=("`adds feature listing`",)),
         dict(story=STORY.replace("context: Widgets", "context: Widgets\nfeature: listing"),
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds shows-the-thing\n"
                              "- adds shows-nothing-when-empty\n"),))),
        (Case("spec: a criterion the context holds elsewhere is refused unless the delta moves it", "test", 1,
              must_fail=("spec-delta",), text=("`moves shows-the-thing: context → listing`",)),
         dict(story=STORY.replace("context: Widgets", "context: Widgets\nfeature: listing"),
              extra_sources=(("product/spec/widgets/scenarios.md", "# Widgets\n\n- shows-the-thing: The reader sees the thing.\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds feature listing\n")))),
        (Case("spec: a new feature and a moved criterion named in the delta pass", "test", 0, must_pass=("spec-delta",)),
         dict(story=STORY.replace("context: Widgets", "context: Widgets\nfeature: listing"),
              extra_sources=(("product/spec/widgets/scenarios.md", "# Widgets\n\n- shows-the-thing: The reader sees the thing.\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds feature listing\n"
                              "- moves shows-the-thing: context → listing\n- adds shows-nothing-when-empty\n")))),
        (Case("spec: delivered, the story's criteria stand in its feature's file and the moved one leaves the context's",
              "document", 0, must_pass=("delivered", "spec")),
         dict(story=STORY.replace("context: Widgets", "context: Widgets\nfeature: listing"), green=both_green,
              ledger=both_green, document=DOCUMENT,
              extra_sources=(("product/spec/widgets/scenarios.md", "# Widgets\n\n- shows-the-thing: The reader sees the thing.\n"),
                             ("product/spec/widgets/glossary.md", "# Widgets\n\n### Listing (listing)\n\n**Definition:** The "
                              "things a reader has, as a list.\n\n**Type:** Feature\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds feature listing\n"
                              "- moves shows-the-thing: context → listing\n- adds shows-nothing-when-empty\n")),
              after=lambda root: [] if "shows-the-thing" not in open(os.path.join(root, "product/spec/widgets/scenarios.md"),
                                                                  encoding="utf-8").read()
              and all(key in open(os.path.join(root, "product/spec/widgets/listing/scenarios.md"), encoding="utf-8").read()
                      for key in ("shows-the-thing", "shows-nothing-when-empty"))
              else ["the criteria are not in widgets/listing/scenarios.md, or shows-the-thing stayed in the context's file"])),
        (Case("spec: a feature without its glossary entry stops the delivery, and nothing is written", "document", 1,
              must_fail=("spec",), text=("has no glossary entry of `Type: Feature`", "nothing written")),
         dict(story=STORY.replace("context: Widgets", "context: Widgets\nfeature: listing"), green=both_green,
              ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds feature listing\n"
                              "- adds shows-the-thing\n- adds shows-nothing-when-empty\n"),),
              after=lambda root: [] if not os.path.exists(os.path.join(root, "product/spec/widgets/listing"))
              else ["the feature folder was written though the delivery was refused"])),
        (Case("spec: prose before the first criterion of a spec file stops the delivery", "document", 1,
              must_fail=("spec",), text=("text before the first criterion or rule",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=(("product/spec/widgets/scenarios.md",
                              "# Widgets\n\nSome words nobody keyed.\n\n- older-thing: An older thing holds.\n"),))),
        # WP-106 B: a feature taken away — the story's criterion is the absence; the scenarios that held leave the spec
        # with their tests, and the delivery asks for none of them
        (Case("removal: delivered, the removed criteria leave the spec, and their deleted test is not asked for",
              "document", 0, must_pass=("delivered", "spec"), absent=("names a test that is gone",)),
         dict(story=STORY.replace("## Assumptions", "## Changed expectations\n\n- The list no longer offers an export.\n\n"
                                                   "## Assumptions"),
              green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=(("product/spec/widgets/scenarios.md",
                              "# Widgets\n\n- exports-the-list: The reader exports the list.\nTest: com.example.ExportTest#exports\n"
                              "- export-names-the-file: The export names its file.\nTest: com.example.ExportTest#names\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds shows-the-thing\n"
                              "- adds shows-nothing-when-empty\n- removes exports-the-list: the export goes\n"
                              "- removes export-names-the-file: the export goes\n")),
              after=lambda root: [] if "export" not in open(os.path.join(root, "product/spec/widgets/scenarios.md"),
                                                         encoding="utf-8").read()
              else ["product/spec/widgets/scenarios.md still holds the export"])),
        (Case("plan: a rule without a scenario is refused", "plan", 1, must_fail=("gate",),
              text=("has no scenario",)),
         dict(story=STORY_SCENARIOS.replace("### Rule: An empty record is not an error\n",
                                             "### Rule: An empty record is not an error\n\n### Rule: Nothing is lost\n"))),
        (Case("plan: a scenario with two triggers is refused", "plan", 1, must_fail=("gate",),
              text=("has 2 triggers",)),
         dict(story=STORY_SCENARIOS.replace("- When the reader opens the list\n- Then the list shows the thing",
                                             "- When the reader opens the list\n- And sorts it\n- Then the list shows the thing"))),
        (Case("plan: a scenario without an outcome is refused", "plan", 1, must_fail=("gate",),
              text=("has no `Then`",)),
         dict(story=STORY_SCENARIOS.replace("- Then the list shows the thing\n", ""))),
        (Case("plan: an unknown step is refused", "plan", 1, must_fail=("gate",), text=("is not a step",)),
         dict(story=STORY_SCENARIOS.replace("- Then the list is empty", "- Expect the list is empty"))),
        (Case("plan: a key used twice is refused", "plan", 1, must_fail=("gate",), text=("appears twice",)),
         dict(story=STORY_SCENARIOS.replace("#### shows-nothing-when-empty", "#### shows-the-thing"))),
        # --- contract 9: the happy path, the levels, the journey ---------------
        (Case("plan: a story with no happy path is refused", "plan", 1, must_fail=("happy-path",),
              text=("0 scenarios marked `(happy path)`",)),
         dict(story=STORY.replace(" (happy path):", ":"))),
        (Case("plan: a story with two happy paths is refused", "plan", 1, must_fail=("happy-path",),
              text=("2 scenarios marked",)),
         dict(story=STORY.replace("- shows-the-thing:", "- shows-the-thing (happy path):"))),
        (Case("plan: a scenario marked happy path passes and keeps its key", "plan", 0,
              must_pass=("happy-path", "story"), text=("happy path: shows-nothing-when-empty",)),
         dict(story=STORY_SCENARIOS)),
        (Case("plan: a contract-8 profile is not held to the happy path", "plan", 0, must_skip=("happy-path",)),
         dict(story=STORY.replace(" (happy path):", ":"), profile=PROFILE + "contract: 8\n")),
        (Case("plan: a journey without depends_on is refused", "plan", 1, must_fail=("journey",)),
         dict(story=STORY.replace("status: approved\n", "status: approved\nkind: journey\n")
              .replace(" (happy path):", ":"))),
        (Case("plan: a journey over delivered stories needs no happy path", "plan", 0, must_pass=("journey",)),
         dict(story=STORY.replace("status: approved\n", "status: approved\nkind: journey\n")
              .replace(" (happy path):", ":").replace("depends_on: []", "depends_on: [STORY-0]"))),
        (Case("test: an end-user test for a scenario that is not the happy path is refused", "test", 1,
              must_fail=("levels",), text=("shows-the-thing (com.example.WidgetPageTest#showsTheThing)",)),
         dict(profile=PROFILE.replace("test.pages:", "e2eTest:"))),
        (Case("test: an end-user test without its scenario's title as display name is refused", "test", 1,
              must_fail=("test-titles",), text=('"Shows the thing"',)),
         dict(profile=PROFILE.replace("test.pages:", "e2eTest:"),
              story=STORY.replace(" (happy path):", ":").replace("- shows-the-thing:", "- shows-the-thing (happy path):"),
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java",
                              "class WidgetPageTest { void showsTheThing() {} }\n"),))),
        (Case("test: a scenario's `Title:` line is the title its end-user test carries", "test", 0,
              must_pass=("test-titles",)),
         dict(profile=PROFILE.replace("test.pages:", "e2eTest:") + "contract: 14\n",
              story=STORY_SCENARIOS.replace("#### shows-the-thing\n", "#### shows-the-thing (happy path)\nTitle: The list shows what is recorded\n")
              .replace("#### shows-nothing-when-empty (happy path)", "#### shows-nothing-when-empty"),
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java",
                              "class WidgetPageTest { @DisplayName(\"The list shows what is recorded\") void showsTheThing() {} }\n"),))),
        (Case("test: a `Title:` with a quote matches the escaped literal its end-user test carries", "test", 0,
              must_pass=("test-titles",)),
         dict(profile=PROFILE.replace("test.pages:", "e2eTest:") + "contract: 14\n",
              story=STORY_SCENARIOS.replace("#### shows-the-thing\n", "#### shows-the-thing (happy path)\nTitle: The list shows a \"Recorded\" heading\n")
              .replace("#### shows-nothing-when-empty (happy path)", "#### shows-nothing-when-empty"),
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java",
                              "class WidgetPageTest { @DisplayName(\"The list shows a \\\"Recorded\\\" heading\") void showsTheThing() {} }\n"),))),
        (Case("test: an end-user test the plan gave browser-only passes the level check", "test", 0,
              must_pass=("levels",)),
         dict(profile=PROFILE.replace("test.pages:", "e2eTest:"), extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n- shows-the-thing: The reader sees the "
                                       "thing. → level: browser-only (a script draws it after load)\n"),))),
        (Case("test: a title only in a comment is not the end-user test's display name", "test", 1,
              must_fail=("test-titles",)),
         dict(profile=PROFILE.replace("test.pages:", "e2eTest:"),
              story=STORY.replace(" (happy path):", ":").replace("- shows-the-thing:", "- shows-the-thing (happy path):"),
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java",
                              "class WidgetPageTest {\n  // Shows the thing is covered elsewhere\n  void showsTheThing() {}\n}\n"),))),
        (Case("test: a test of the same simple name in another package does not stand in for the mapped one",
              "test", 1, must_fail=("tests-exist",)),
         dict(extra_sources=(("src/test/java/com/example/WidgetUnitTest.java", "class WidgetUnitTest { }\n"),
                             ("src/test/java/com/other/WidgetUnitTest.java",
                              "package com.other;\nclass WidgetUnitTest { void showsNothingWhenEmpty() {} }\n")))),
        (Case("test: the happy path's end-user test passes the level check", "test", 0, must_pass=("levels",)),
         dict(profile=PROFILE.replace("test.pages:", "e2eTest:"),
              story=STORY.replace(" (happy path):", ":").replace("- shows-the-thing:", "- shows-the-thing (happy path):"))),
        # --- adoption: existing behaviour into the backlog, with evidence -----
        (Case("plan: an adopted story passes the plan gate, held to no happy path", "plan", 0,
              must_pass=("approved",), must_skip=("happy-path",)),
         dict(story=ADOPTED)),
        (Case("test: an adopted story's tests are green at the test gate", "test", 0, must_pass=("tests-green",)),
         dict(story=ADOPTED, green=both_green)),
        (Case("adopt: every scenario on a green existing test and a judge's pass adopts the story — one end state: "
              "`status: delivered`, `delivered_by: gate`", "adopt", 0,
              must_pass=("tests-green", "adopt-judged", "delivered"), must_skip=("break-proof",)),
         dict(story=ADOPTED, green=both_green, extra_sources=((".dca-factory/runs/STORY-1/judge.md", "# Judge\n\nverdict: pass\n"),),
              after=lambda root: [] if re.search(r"^status: delivered\ndelivered: \S+\ndelivered_by: gate$", open(
                  os.path.join(root, "product/epics/sample/STORY-1/story.md"), encoding="utf-8").read(), re.M)
              else ["the adopted story does not read `status: delivered` … `delivered_by: gate`"])),
        (Case("adopt: without a judge's pass nothing is adopted", "adopt", 1, must_fail=("adopt-judged",)),
         dict(story=ADOPTED, green=both_green)),
        (Case("adopt: a red test is not adopted", "adopt", 1, must_fail=("tests-green",)),
         dict(story=ADOPTED, green=both_green[:1], extra_sources=((".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"),))),
        (Case("adopt: a characterization test without its break is refused", "adopt", 1, must_fail=("break-proof",),
              text=("no break at",)),
         dict(story=ADOPTED, green=both_green, tests=TESTS + CHARACTERIZED,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"),))),
        (Case("adopt: a characterization test red under its break passes, on a scratch copy", "adopt", 0,
              must_pass=("break-proof",), text=("red under its break",)),
         dict(story=ADOPTED, green=both_green, tests=TESTS + CHARACTERIZED,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"),
                             (".dca-factory/runs/STORY-1/breaks/com.example.WidgetPageTest--showsTheThing.patch", BREAK_THE_THING)))),
        (Case("adopt: a characterization test named by its simple class is found and broken as the table's", "adopt", 0,
              must_pass=("break-proof",), text=("com.example.WidgetPageTest#showsTheThing (shows-the-thing): red",)),
         dict(story=ADOPTED, green=both_green, tests=TESTS + "\n## Characterization\n- WidgetPageTest#showsTheThing\n",
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"),
                             (".dca-factory/runs/STORY-1/breaks/WidgetPageTest--showsTheThing.patch", BREAK_THE_THING)))),
        (Case("adopt: a break written with Windows line endings still applies", "adopt", 0,
              must_pass=("break-proof",), text=("red under its break",)),
         dict(story=ADOPTED, green=both_green, tests=TESTS + CHARACTERIZED,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"),
                             (".dca-factory/runs/STORY-1/breaks/com.example.WidgetPageTest--showsTheThing.patch",
                              BREAK_THE_THING.replace("\n", "\r\n"))))),
        (Case("adopt: a break that leaves the test green is refused and names it", "adopt", 1,
              must_fail=("break-proof",), text=("stays green under its break",)),
         dict(story=ADOPTED, green=both_green, tests=TESTS + CHARACTERIZED,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"), ("unrelated.txt", "a\n"),
                             (".dca-factory/runs/STORY-1/breaks/com.example.WidgetPageTest--showsTheThing.patch", BREAK_NOTHING)))),
        (Case("adopt: a break that changes nothing is refused where the code sits in a package named `tasks`",
              "adopt", 1, must_fail=("break-proof",), text=("stays green under its break",)),
         dict(story=ADOPTED, profile=PACKAGED_PROFILE, tests=TESTS + CHARACTERIZED, extra_sources=PACKAGED_SOURCES)),
        # #134, contract 24: an adoption names the invariants of the domain types its scenarios exercise, and every rule
        # has a unit test of its own — an existing one mapped, or a characterization test with its break.
        (Case("test: an adoption whose plan names no invariant line is refused", "test", 1,
              must_fail=("invariants",), text=("an adoption names the invariants",)),
         dict(story=ADOPTED, green=both_green, extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN),))),
        (Case("test: an adoption whose scenarios exercise no domain type says `none — <why>` and passes", "test", 0,
              must_pass=("invariants", "tests-green")),
         dict(story=ADOPTED, green=both_green, extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN
                                                               + "- none — the scenarios read a list, no rule of its own\n"),))),
        (Case("test: an adoption maps every rule of a domain type it exercises to a unit test of its own", "test", 0,
              must_pass=("invariants", "tests-green"), text=("3 rules, 3 rows",)),
         dict(story=ADOPTED, green=both_green + INVARIANT_TESTS, tests=TESTS + INVARIANT_TABLE,
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN + INVARIANT_LINE + "\n"), INVARIANT_TEST_FILE))),
        (Case("test: an adoption's rule without a unit test is refused, naming the rule", "test", 1,
              must_fail=("invariants",), text=("without a unit test of their own: Widget 2",)),
         dict(story=ADOPTED, green=both_green + INVARIANT_TESTS,
              tests=TESTS + INVARIANT_TABLE.replace("com.example.WidgetNameTest#refusesUntrimmed", ""),
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN + INVARIANT_LINE + "\n"), INVARIANT_TEST_FILE))),
        (Case("test: an adoption on a profile of contract 23 is not asked for invariants", "test", 0,
              must_pass=("tests-green",), absent=("gate:fail invariants",)),
         dict(story=ADOPTED, green=both_green, profile=PROFILE + "contract: 23\n",
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN),))),
        (Case("adopt: an invariant's unit test that is red is not adopted", "adopt", 1, must_fail=("tests-green",),
              text=("WidgetNameTest",)),
         dict(story=ADOPTED, green=both_green, tests=TESTS + INVARIANT_TABLE,
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN + INVARIANT_LINE + "\n"), INVARIANT_TEST_FILE,
                             (".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n")))),
        (Case("adopt: every rule on a green unit test of its own adopts the story", "adopt", 0,
              must_pass=("invariants", "tests-green", "delivered")),
         dict(story=ADOPTED, green=both_green + INVARIANT_TESTS, tests=TESTS + INVARIANT_TABLE,
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN + INVARIANT_LINE + "\n"), INVARIANT_TEST_FILE,
                             (".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n")))),
        (Case("adopt: a characterization test written for an invariant needs its break", "adopt", 1,
              must_fail=("break-proof",), text=("WidgetNameTest#refusesLong", "no break at")),
         dict(story=ADOPTED, green=both_green + INVARIANT_TESTS,
              tests=TESTS + INVARIANT_TABLE + "\n## Characterization\n- com.example.WidgetNameTest#refusesLong\n",
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", ADOPT_PLAN + INVARIANT_LINE + "\n"), INVARIANT_TEST_FILE,
                             (".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n")))),
        (Case("test: a journey's test is green at its gate, the inverse of a story", "test", 0,
              must_pass=("tests-green",)),
         dict(story=STORY.replace("status: approved\n", "status: approved\nkind: journey\n")
              .replace("depends_on: []", "depends_on: [STORY-0]"), green=both_green)),
        # --- the test gate ------------------------------------------------
        (Case("test: every criterion mapped and red passes", "test", 0,
              must_pass=("tests-mapped", "tests-exist", "compiles", "tests-red")),
         dict()),
        # WP-100: a criterion's integrated test runs through the real input port
        (Case("tests-real: an integrated test of a criterion that mocks its input port is refused", "test", 1,
              must_fail=("tests-real",), text=("ShowWidgetInputPort",)),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),))),
        (Case("tests-real: the plan's `integration (adapter: …)` level stubs the input port by design and passes", "test", 0,
              must_pass=("tests-real", "tests-planned")),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#showsTheThing)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n")))),
        # WP-216 lever 6: the plan names the adapter's test, the test gate finds it among the criterion's rows
        (Case("tests-planned: an adapter shape without its test is refused, naming the criterion", "test", 1,
              must_fail=("tests-planned",), text=("without naming its test", "shows-the-thing")),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n")))),
        # a plan keeps the rules it came about under: a plan gate passed it before the stamps, or stamped it older
        (Case("tests-planned: a plan from before the stamps, an adapter shape without its test, passes", "test", 0,
              absent=("without naming its test",)),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n"),
                             (".dca-factory/evidence/STORY-1/journal.tsv", "2026-11-01T10:00:00Z\tgate\tplan\texit=0\tby=runner\tseq=1\n")))),
        (Case("tests-planned: a plan stamped under contract 33, an adapter shape without its test, passes", "test", 0,
              absent=("without naming its test",)),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", PLAN_UNNAMED),
                             (".dca-factory/evidence/STORY-1/journal.tsv",
                              f"2026-11-01T10:00:00Z\tgate\tplan\texit=0\tby=runner\tplan={plan_digest_of(PLAN_UNNAMED)}\tcontract=33\tseq=1\n")))),
        (Case("tests-planned: a plan stamped under contract 35, an adapter shape without its test, is refused", "test", 1,
              must_fail=("tests-planned",), text=("without naming its test",)),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", PLAN_UNNAMED),
                             (".dca-factory/evidence/STORY-1/journal.tsv",
                              f"2026-11-01T10:00:00Z\tgate\tplan\texit=0\tby=runner\tplan={plan_digest_of(PLAN_UNNAMED)}\tcontract=35\tseq=1\n")))),
        (Case("tests-planned: a plan changed since its stamp is held to today's contract and refused", "test", 1,
              must_fail=("tests-planned",), text=("without naming its test",)),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", PLAN_UNNAMED),
                             (".dca-factory/evidence/STORY-1/journal.tsv",
                              "2026-11-01T10:00:00Z\tgate\tplan\texit=0\tby=runner\tplan=000000000000\tcontract=33\tseq=1\n")))),
        (Case("tests-planned: the adapter test the plan names is not mapped to its criterion: refused, naming both",
              "test", 1, must_fail=("tests-planned",), text=("shows-the-thing (WidgetPageTest#showsOneThing)",)),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#showsOneThing)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n")))),
        # 0.188.3: a round renames a planned test in tests.md, never in plan.md
        (Case("tests-planned: a planned test a round renamed under tests.md's `## Plan changes` is held to its new name",
              "test", 0, text=("gate:note tests-planned", "WidgetPageTest#showsTheOldThing → WidgetPageTest#showsTheThing")),
         dict(tests=TESTS.replace("| shows-the-thing | com.example.WidgetPageTest#showsTheThing |\n", "| shows-the-thing | com.example.WidgetPageTest#showsTheThing |\n") + "\n## Plan changes\n- `WidgetPageTest#showsTheOldThing` → `WidgetPageTest#showsTheThing` — the judge: named after what it shows\n",
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} void showsOneThing() {} }\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#showsTheOldThing)\n- shows-nothing-when-empty  →  level: e2e\n")))),
        (Case("tests-planned: a planned test renamed without its line under `## Plan changes` is refused", "test", 1,
              must_fail=("tests-planned",), text=("shows-the-thing (WidgetPageTest#showsTheOldThing)", "## Plan changes")),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} void showsOneThing() {} }\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#showsTheOldThing)\n- shows-nothing-when-empty  →  level: e2e\n")))),
        (Case("tests-planned: a planned test a round split into two is held to both", "test", 0,
              text=("gate:note tests-planned",)),
         dict(tests=TESTS.replace("| shows-the-thing | com.example.WidgetPageTest#showsTheThing |\n", "| shows-the-thing | com.example.WidgetPageTest#showsTheThing |\n| shows-the-thing | com.example.WidgetPageTest#showsOneThing |\n") + "\n## Plan changes\n- `WidgetPageTest#showsTheOldThing` → `WidgetPageTest#showsTheThing`, `WidgetPageTest#showsOneThing` — split\n",
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} void showsOneThing() {} }\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n- shows-the-thing  →  level: integration (adapter: WidgetPage, test: WidgetPageTest#showsTheOldThing)\n- shows-nothing-when-empty  →  level: e2e\n")))),
        (Case("tests-planned: an older profile (contract 33) is not held to it", "test", 0,
              absent=("without naming its test",)),
         dict(profile=PROFILE + "contract: 33\n",
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (adapter: WidgetPage)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n")))),
        # WP-186, 0.144.1: both shapes on one line — the adapter's test stubs the port beside a test through the port
        (Case("tests-real: both shapes in the level, the adapter's test stubs the port beside one through it, passes",
              "test", 0, must_pass=("tests-real",)),
         dict(tests=TESTS.replace("| shows-nothing-when-empty |",
                                  "| shows-the-thing | com.example.WidgetPortTest#showsTheThing |\n"
                                  "| shows-nothing-when-empty |")
              .replace("## Files\n", "## Files\n- src/test-pages/java/com/example/WidgetPortTest.java\n"),
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             ("src/test-pages/java/com/example/WidgetPortTest.java", "class WidgetPortTest { @Autowired ShowWidgetInputPort port; void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (port) and integration (adapter: WidgetPage, test: WidgetPageTest#showsTheThing) — port: the count\n"
                              "- shows-nothing-when-empty  →  level: e2e\n")))),
        (Case("tests-real: both shapes in the level, every test of the criterion stubs the port: the port shape is missing",
              "test", 1, must_fail=("tests-real",), text=("the port shape is missing", "shows-the-thing")),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private ShowWidgetInputPort port; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"
                              "- shows-the-thing  →  level: integration (port) and integration (adapter: WidgetPage)\n"
                              "- shows-nothing-when-empty  →  level: e2e\n")))),
        (Case("tests-real: an integrated test that replaces a repository, and a unit test that mocks the port, pass",
              "test", 0, must_pass=("tests-real",)),
         dict(extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java", "class WidgetPageTest { @MockitoBean private WidgetRepository widgets; @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),
                             ("src/test/java/com/example/WidgetUnitTest.java", "class WidgetUnitTest { @Mock ShowWidgetInputPort port; void showsNothingWhenEmpty() {} }\n")))),
        # WP-186: a criterion's test says the text its `Then` quotes as shown — the bench's count a port test proved
        # as a number while the scenario said a sentence is shown; a form's name is an element, not a text shown
        (Case("tests-assert-then: a text the `Then` quotes, in no test of its criterion, is refused naming both", "test", 1,
              must_fail=("tests-assert-then",),
              text=("shows-the-thing: „2 things, 1 open“ is in no test of it (WidgetPageTest)",), absent=("„Add“",)),
         dict(story=QUOTED_SCENARIOS, profile=PROFILE + "contract: 14\n",
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java",
                              "class WidgetPageTest { @DisplayName(\"Shows the thing\") void showsTheThing() { "
                              "assertThat(count.open()).isEqualTo(1); } }\n"),))),
        (Case("tests-assert-then: the text in a constant of the test's class passes, the form's name asks nothing",
              "test", 0, must_pass=("tests-assert-then", "tests-red")),
         dict(story=QUOTED_SCENARIOS, profile=PROFILE + "contract: 14\n",
              extra_sources=(("src/test-pages/java/com/example/WidgetPageTest.java",
                              "class WidgetPageTest { static final String COUNT = \"2 things, 1 open\"; "
                              "@DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"),))),
        (Case("tests-assert-then: a criterion whose test has no source file is named, not guessed at", "test", 1,
              must_fail=("tests-assert-then", "tests-exist"), text=("no source file holds their test",)),
         dict(story=QUOTED_SCENARIOS, profile=PROFILE + "contract: 14\n",
              tests=TESTS.replace("com.example.WidgetPageTest#showsTheThing", "com.example.GoneTest#showsTheThing"))),
        (Case("test: a tests.md without `## Files` gets the stage's recorded changes from the gate — the list is the "
              "factory's to know", "test", 0, must_pass=("files-listed",)),
         dict(tests=TESTS.split("\n## Files")[0] + "\n", extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-test.txt", "modified\tsrc/test/java/com/example/WidgetUnitTest.java\n"),))),
        # WP-79 A2: the cheap checks come first, and a refusal among them leaves every process unstarted.
        (Case("test: a refusal before the suites leaves the runner uncalled", "test", 1,
              must_fail=("tests-mapped",), must_skip=("compiles", "tests-red"), text=("refused first",)),
         dict(tests=TESTS.replace("| shows-the-thing | com.example.WidgetPageTest#showsTheThing |\n", ""), extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-test.txt", "modified\tsrc/test/java/com/example/WidgetUnitTest.java\n"),),
              after=lambda root: [] if not os.path.isfile(os.path.join(root, "build/runner-calls.log"))
              else ["the runner was called: " + open(os.path.join(root, "build/runner-calls.log")).read()])),
        # WP-79 C10: a hand-over larger than what it has to say is noted, never refused.
        (Case("test: a plan larger than its measure is noted, and the gate passes", "test", 0,
              must_pass=("tests-red",), text=("gate:note size — plan.md is",)),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md",
                              "# Plan\n\n## Acceptance criteria\n- shows-the-thing  →  level: e2e\n\n## Context\n"
                              + ("the same sentence, restated once more for nobody. " * 90) + "\n"),))),
        (Case("test: a plan line the skeleton wrote and nobody finished is refused", "test", 1,
              must_fail=("plan-levels",), text=("gives no level to shows-nothing-when-empty",)),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md",
                              "# Plan\n\n## Acceptance criteria\n- shows-the-thing  →  level: e2e\n"
                              "- shows-nothing-when-empty  →  level: \n"),))),
        # WP-82, 0.57.0: every domain type the plan changes names its invariants; every rule has its own unit test in
        # tests.md's `gate:invariants` table, a selector that exists as class and method and is no criterion's test.
        # WP-148 A: every named rule's test is shown to guard it — red before the build, or red under its break
        (Case("test: a rule whose test is red before the build is proven by that run — no break asked", "test", 0,
              must_pass=("invariant-breaks",), text=("red before the build — the rule is new",)),
         dict(tests=TESTS + INVARIANT_TABLE, extra_sources=PLAN_AND_TEST,
              after=lambda root: [] if "\tred" in open(os.path.join(root, ".dca-factory/evidence/STORY-1/"
                                                                       "invariant-breaks.tsv"), encoding="utf-8").read()
              else ["invariant-breaks.tsv holds no `red` verdict"])),
        # WP-220 step 6: a rule's test the run reports under another name (a display name, a nested class) is held to
        # the report as a criterion's test is — the file mentioning the method is not enough
        (Case("test: a rule whose test the run never reports under its name is refused, not taken as proven", "test", 1,
              must_fail=("invariant-breaks",), text=("WidgetNameTest#refusesLong", "no run gave it a verdict")),
         dict(tests=TESTS + INVARIANT_TABLE,
              profile=PROFILE.replace("test: sh runner.sh src/test/java", "test: sh renaming-runner.sh src/test/java"),
              extra_sources=PLAN_AND_TEST + (("renaming-runner.sh",
                  '#!/bin/sh\nsh runner.sh "$@"; code=$?\n'
                  'for r in build/test-results/run/TEST-WidgetNameTest.refusesLong.xml; do\n'
                  '  [ -f "$r" ] && sed \'s/name="refusesLong"/name="a long name is refused"/\' "$r" > "$r.x" '
                  '&& mv "$r.x" "$r"\ndone\nexit $code\n'),))),
        (Case("test: a rule whose test is green already, with no break, is refused and names the break's place", "test", 1,
              must_fail=("invariant-breaks",),
              text=("WidgetNameTest#refusesMissing", "green before the build, so the rule exists already")),
         dict(tests=TESTS + INVARIANT_TABLE, green=INVARIANT_TESTS, extra_sources=PLAN_AND_TEST)),
        (Case("test: rules green already, each red under its break on one scratch copy, pass and are recorded killed",
              "test", 0, must_pass=("invariant-breaks",), text=("green already, red under its break",)),
         dict(tests=TESTS + INVARIANT_TABLE, green=INVARIANT_TESTS,
              extra_sources=PLAN_AND_TEST + tuple(
                  (f".dca-factory/runs/STORY-1/breaks/{sel.replace('#', '--')}.patch", invariant_break(sel))
                  for sel in INVARIANT_TESTS),
              after=lambda root: [] if open(os.path.join(root, ".dca-factory/evidence/STORY-1/invariant-breaks.tsv"),
                                            encoding="utf-8").read().count("\tkilled") == 3
              else ["invariant-breaks.tsv does not hold three `killed`"])),
        # WP-186, 0.144.1: the test gate run again after the build — its rules green now — keeps the red an earlier
        # run saw, for the version of the test file it saw it in; another version asks for its break again
        (Case("test: rules an earlier run saw red, green now in the same test file, keep that proof — no break asked",
              "test", 0, must_pass=("invariant-breaks",), text=("red before the build",)),
         dict(tests=TESTS + INVARIANT_TABLE, green=INVARIANT_TESTS, extra_sources=PLAN_AND_TEST + (
             (".dca-factory/evidence/STORY-1/invariant-breaks.tsv", "".join(
                 f"Widget\t{n}\t{sel}\tred\t"
                 f"{hashlib.sha256(INVARIANT_TEST_FILE[1].encode('utf-8')).hexdigest()}\n"
                 for n, sel in enumerate(INVARIANT_TESTS, 1))),),
              after=lambda root: [] if open(os.path.join(root, ".dca-factory/evidence/STORY-1/invariant-breaks.tsv"),
                                            encoding="utf-8").read().count("\tred\t") == 3
              else ["invariant-breaks.tsv does not keep three `red` with their digest"])),
        (Case("test: rules seen red in another version of their test file need their break again", "test", 1,
              must_fail=("invariant-breaks",), text=("green before the build, so the rule exists already",)),
         dict(tests=TESTS + INVARIANT_TABLE, green=INVARIANT_TESTS, extra_sources=PLAN_AND_TEST + (
             (".dca-factory/evidence/STORY-1/invariant-breaks.tsv", "".join(
                 f"Widget\t{n}\t{sel}\tred\t{'0' * 64}\n"
                 for n, sel in enumerate(INVARIANT_TESTS, 1))),))),
        (Case("test: a rule's test that stays green under its break is refused", "test", 1,
              must_fail=("invariant-breaks",), text=("refusesLong", "stays green under its break")),
         dict(tests=TESTS + INVARIANT_TABLE, green=INVARIANT_TESTS,
              extra_sources=PLAN_AND_TEST + (("unrelated.txt", "a\n"),) + tuple(
                  (f".dca-factory/runs/STORY-1/breaks/{sel.replace('#', '--')}.patch",
                   BREAK_NOTHING if sel.endswith("refusesLong") else invariant_break(sel))
                  for sel in INVARIANT_TESTS))),
        (Case("test: a profile on contract 24 is not asked for a rule's break", "test", 0,
              must_pass=("tests-red",), absent=("gate:fail invariant-breaks", "gate:pass invariant-breaks")),
         dict(tests=TESTS + INVARIANT_TABLE, green=INVARIANT_TESTS, extra_sources=PLAN_AND_TEST,
              profile=PROFILE + "contract: 24\n")),
        (Case("test: a plan that changes a value object without an invariants line is refused", "test", 1,
              must_fail=("invariants",), text=("without an `## Invariants` line: Widget",)),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN.split("## Invariants")[0]),))),
        (Case("test: every rule with its own unit test passes — the element read from a cell that describes it too, "
              "a rule's parentheses no class name", "test", 0, must_pass=("invariants", "tests-red"),
              text=("3 rules, 3 rows",)),
         dict(tests=TESTS + INVARIANT_TABLE, extra_sources=PLAN_AND_TEST)),
        (Case("test: named invariants without a `gate:invariants` table are refused", "test", 1,
              must_fail=("invariants",), text=("no `<!-- gate:invariants -->` table",)),
         dict(extra_sources=PLAN_AND_TEST)),
        (Case("test: a criterion's test named for an invariant is refused — an invariant gets its own", "test", 1,
              must_fail=("invariants",), text=("is a criterion's test",)),
         dict(tests=TESTS + INVARIANT_TABLE.replace("com.example.WidgetNameTest#refusesMissing",
                                                    "com.example.WidgetUnitTest#showsNothingWhenEmpty"),
              extra_sources=PLAN_AND_TEST)),
        (Case("test: an invariant test whose method is not in the class is refused", "test", 1,
              must_fail=("invariants",), text=("WidgetNameTest#refusesNothing is not in the project",)),
         dict(tests=TESTS + INVARIANT_TABLE.replace("#refusesLong", "#refusesNothing"), extra_sources=PLAN_AND_TEST)),
        (Case("test: a rule whose row has no test is refused, naming the rule", "test", 1,
              must_fail=("invariants",), text=("without a unit test of their own: Widget 2",)),
         dict(tests=TESTS + INVARIANT_TABLE.replace("com.example.WidgetNameTest#refusesUntrimmed", ""),
              extra_sources=PLAN_AND_TEST)),
        (Case("test: a domain type with `none — <why>` needs no unit test", "test", 0,
              must_pass=("invariants", "tests-red")),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN.replace(
             INVARIANT_LINE, "- Widget: none — a name only, rules live in WidgetName")),))),
        (Case("test: a plan that changes no domain type is not asked for invariants", "test", 0,
              must_pass=("tests-red",), absent=("gate:fail invariants", "gate:pass invariants")),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN.split("## Invariants")[0].replace(
             "| Value object |", "| Use case |")),))),
        (Case("test: a profile on contract 12 is not asked for invariants", "test", 0,
              must_pass=("tests-red",), absent=("gate:fail invariants",)),
         dict(profile=PROFILE + "contract: 12\n",
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN.split("## Invariants")[0]),))),
        (Case("test: an element with its kind in parentheses — `- Widget (value object): …` — is that element", "test", 0,
              must_pass=("invariants",)),
         dict(tests=TESTS + INVARIANT_TABLE,
              extra_sources=((".dca-factory/runs/STORY-1/plan.md",
                              INVARIANT_PLAN.replace("- Widget:", "- Widget (value object):")), INVARIANT_TEST_FILE))),
        (Case("test: an invariant line that names no element — a sentence before the colon — is no element", "test", 0,
              must_pass=("invariants",), absent=("Note", "aggregate")),
         dict(tests=TESTS + INVARIANT_TABLE,
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN
                              + "- Note on the rules: none crosses an aggregate\n- The aggregate Widget: holds them all\n"),
                             INVARIANT_TEST_FILE))),
        # WP-186, 0.144.1: `- none — <why>` with a colon in the why named an element `none` with one rule to test
        (Case("test: `- none — <why>` with a colon in the why is no element and asks for no unit test", "test", 0,
              must_pass=("tests-red",), absent=("gate:fail invariants", "none 1")),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md", INVARIANT_PLAN.split("## Invariants")[0].replace(
             "| Value object |", "| Use case |") + "## Invariants\n- none — no domain type changes: the operation "
             "loads no record (`a-recipe.md` § Why)\n"),))),
        (Case("test: a lean plan gets no size note", "test", 0, must_pass=("tests-red",), absent=("gate:note size",)),
         dict(extra_sources=((".dca-factory/runs/STORY-1/plan.md",
                              "# Plan\n\n## Acceptance criteria\n- shows-the-thing  →  level: e2e\n"
                              "- shows-nothing-when-empty  →  level: integration\n"),))),
        (Case("test: an unmapped criterion is refused", "test", 1, must_fail=("tests-mapped",)),
         dict(tests="\n".join(TESTS.splitlines()[:5]) + "\n")),
        (Case("test: a selector with no source file is refused", "test", 1,
              must_fail=("tests-exist",)),
         dict(tests=TESTS.replace("WidgetUnitTest", "MissingTest"))),
        (Case("test: a test that is already green is refused", "test", 1, must_fail=("tests-red",)),
         dict(green=both_green)),
        (Case("test: a source set no command covers is refused", "test", 1,
              must_fail=("tests-red",), text=("no declared test command covers",)),
         dict(tests=TESTS.replace("com.example.WidgetPageTest#showsTheThing",
                                  "com.example.OtherTest#showsTheThing"),
              extra_sources=(("src/other/java/com/example/OtherTest.java",
                              "class OtherTest { void showsTheThing() {} }\n"),))),
        (Case("test: a mandatory epic field left blank is refused", "plan", 1, must_fail=("epic",),
              text=("missing domain_contact",)),
         dict(epic=EPIC.replace("domain_contact: the-expert", "domain_contact:"))),
        (Case("test: a runner that cannot start is no evidence", "test", 1,
              must_fail=("tests-red",), text=("no test report from this run shows it ran",)),
         dict(profile=PROFILE.replace("test: sh runner.sh src/test/java",
                                      "test: sh no-such-runner.sh src/test/java\ncovers.test: **"))),
        (Case("test: a runner that reports no test but names the selector is no evidence", "test", 1,
              must_fail=("tests-red",), text=("no test report from this run shows it ran",)),
         # The reviewer's case: it exists, it exits 1, and it prints the selector back — so its
         # output differs per selector while it executes nothing. Only a report settles it.
         dict(profile=PROFILE.replace(
             "test: sh runner.sh src/test/java",
             "test: sh -c 'echo \"no tests found for given includes: $2\"; exit 1' --"
             "\ncovers.test: **"))),
        (Case("test: a crashed runner that exits like a failing test is no evidence", "test", 1,
              must_fail=("tests-red",), text=("no test report from this run shows it ran",)),
         dict(profile=PROFILE.replace("test: sh runner.sh src/test/java",
                                      "test: sh -c 'exit 1' --\ncovers.test: **"))),
        (Case("test: with testEvidence: exit-code the weaker check is named, not hidden", "test", 0,
              must_skip=("tests-red",), text=("rests on the exit code",)),
         dict(profile=PROFILE.replace(
             "test: sh runner.sh src/test/java",
             "test: sh runner-noreport.sh src/test/java\ncovers.test: **\ntestEvidence: exit-code"),
              extra_sources=(("runner-noreport.sh",
                              "#!/bin/sh\necho \"ran $3\"\nexit 1\n"),))),
        (Case("test: a command whose declared scope is everything covers every test", "test", 0,
              must_pass=("tests-red",)),
         dict(profile="compile: true\ntest: sh runner.sh .\ncovers.test: **\n"
                      'filterFlag: --select\nfilterFormat: "{class}#{method}"\narchitecture: true\n')),
        (Case("test: a pathless task is not assumed to run another source set", "test", 1,
              must_fail=("tests-red",), text=("no declared test command covers",)),
         # The build-tool shape: `<tool> test` carries no path at all. A test in another source set
         # must not be attributed to it — that task does not run those tests, and calling the
         # criterion covered would certify something nothing executes.
         dict(tests=TESTS.replace("com.example.WidgetPageTest#showsTheThing",
                                  "com.example.OtherTest#showsTheThing"),
              extra_sources=(("src/test-integration/java/com/example/OtherTest.java",
                              "class OtherTest { void showsTheThing() {} }\n"),),
              profile="compile: true\ntest: ./gradlew-stub test\n"
                      'filterFlag: --select\nfilterFormat: "{class}#{method}"\narchitecture: true\n')),
        (Case("test: a pathless task still covers its own source set", "test", 0,
              must_pass=("tests-red",)),
         dict(story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", ""),
              tests="# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
                    "| shows-nothing-when-empty | com.example.WidgetUnitTest#showsNothingWhenEmpty |\n",
              profile="compile: true\ntest: ./gradlew-stub test\n"
                      'filterFlag: --select\nfilterFormat: "{class}#{method}"\narchitecture: true\n')),
        (Case("test: a project file names the directory it covers", "test", 0,
              must_pass=("tests-red",)),
         dict(profile="compile: true\ntest: sh runner.sh src/test/java/com/example/WidgetUnitTest.java\n"
                      "test.pages: sh runner.sh src/test-pages/java\nfilterFlag: --select\n"
                      'filterFormat: "{class}#{method}"\narchitecture: true\n')),
        (Case("test: any stack works when it says where its report is", "test", 0,
              must_pass=("tests-red",)),
         # A runner of no particular ecosystem: it writes JUnit XML — what pytest, jest, gotestsum,
         # nextest, PHPUnit and RSpec all can emit — to a path of its own, declared in the profile.
         dict(story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", ""),
              tests="# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
                    "| shows-nothing-when-empty | com.example.WidgetUnitTest#showsNothingWhenEmpty |\n",
              profile="compile: true\ntest: sh other-stack.sh\ncovers.test: **\n"
                      "testReport: reports/junit-*.xml\nfilterFlag: -k\n"
                      'filterFormat: "{class}#{method}"\narchitecture: true\n',
              extra_sources=(("other-stack.sh",
                              '#!/bin/sh\n'
                              '# -k <Class>#<method>, JUnit XML wherever this stack puts it\n'
                              'selector=$2\n'
                              'cls=$(echo "$selector" | sed "s/#.*//")\n'
                              'method=$(echo "$selector" | sed "s/.*#//")\n'
                              'mkdir -p reports\n'
                              'printf \'<testsuite><testcase classname="%s" name="%s">\''
                              '\'<failure>not yet</failure></testcase></testsuite>\\n\' '
                              '"$cls" "$method" > reports/junit-run.xml\n'
                              'echo "1 failed"\nexit 1\n'),))),
        (Case("test: a report from before the run is not this run's evidence", "test", 1,
              must_fail=("tests-red",), text=("no test report from this run shows it ran",)),
         # A failure report left by an earlier run, and a runner that finds nothing now: the old
         # file must not stand in for a test that was never executed.
         dict(profile=PROFILE.replace(
                  "test: sh runner.sh src/test/java",
                  "test: sh -c 'echo \"No tests found\"; exit 1' --\ncovers.test: **"),
              extra_sources=(
                  ("build/test-results/stale/TEST-WidgetUnitTest.xml",
                   '<testsuite><testcase classname="com.example.WidgetUnitTest" '
                   'name="showsNothingWhenEmpty"><failure>from yesterday</failure>'
                   "</testcase></testsuite>\n"),
                  ("build/test-results/stale/TEST-WidgetPageTest.xml",
                   '<testsuite><testcase classname="com.example.WidgetPageTest" '
                   'name="showsTheThing"><failure>from yesterday</failure>'
                   "</testcase></testsuite>\n"),
              ))),
        (Case("test: another method's result does not settle this one", "test", 1,
              must_fail=("tests-red",), text=("case(s) for that class",)),
         # The report holds two cases for the class and neither is named like the mapped method —
         # attributing one of them would let a sibling decide this criterion.
         dict(story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", ""),
              tests="# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
                    "| shows-nothing-when-empty | com.example.WidgetUnitTest#showsNothingWhenEmpty |\n",
              profile="compile: true\ntest: sh sibling-runner.sh\ncovers.test: **\n"
                      'filterFlag: --select\nfilterFormat: "{class}#{method}"\narchitecture: true\n',
              extra_sources=(("sibling-runner.sh",
                              '#!/bin/sh\nmkdir -p build/test-results/run\n'
                              'printf \'<testsuite>\''
                              '\'<testcase classname="com.example.WidgetUnitTest" name="a nice title">\''
                              '\'<failure>no</failure></testcase>\''
                              '\'<testcase classname="com.example.WidgetUnitTest" name="another title"/>\''
                              '\'</testsuite>\\n\' > build/test-results/run/TEST-WidgetUnitTest.xml\n'
                              'echo "2 tests ran"\nexit 1\n'),))),
        (Case("test: a single case in the class is not the mapped test either", "test", 1,
              must_fail=("tests-red",), text=("1 case(s) for that class", "otherMethod")),
         # The reviewer's case: the report holds exactly one case, and it is a *sibling*. A filtered
         # run is not a promise that the filter was honoured, so one case proves nothing by itself.
         dict(story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", ""),
              tests="# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
                    "| shows-nothing-when-empty | com.example.WidgetUnitTest#showsNothingWhenEmpty |\n",
              profile="compile: true\ntest: sh one-sibling-runner.sh\ncovers.test: **\n"
                      'filterFlag: --select\nfilterFormat: "{class}#{method}"\narchitecture: true\n',
              extra_sources=(("one-sibling-runner.sh",
                              '#!/bin/sh\nmkdir -p build/test-results/run\n'
                              'printf \'<testsuite><testcase classname="com.example.WidgetUnitTest" \''
                              '\'name="otherMethod"><failure>no</failure></testcase></testsuite>\\n\' '
                              '> build/test-results/run/TEST-WidgetUnitTest.xml\n'
                              'echo "1 test ran"\nexit 1\n'),))),
        (Case("test: a display name declared in the code settles it", "test", 0,
              must_pass=("tests-red",), text=("display name declared in the code",)),
         dict(story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", ""),
              tests="# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
                    "| shows-nothing-when-empty | com.example.WidgetUnitTest#showsNothingWhenEmpty |\n",
              profile="compile: true\ntest: sh titled-runner.sh\ncovers.test: **\n"
                      'filterFlag: --select\nfilterFormat: "{class}#{method}"\narchitecture: true\n',
              extra_sources=(
                  ("src/test/java/com/example/WidgetUnitTest.java",
                   "class WidgetUnitTest {\n"
                   '  @DisplayName("shows an invitation when nothing is recorded")\n'
                   "  void showsNothingWhenEmpty() {}\n"
                   '  @DisplayName("another title")\n'
                   "  void somethingElse() {}\n}\n"),
                  ("titled-runner.sh",
                   '#!/bin/sh\nmkdir -p build/test-results/run\n'
                   'printf \'<testsuite>\''
                   '\'<testcase classname="com.example.WidgetUnitTest" \''
                   '\'name="shows an invitation when nothing is recorded">\''
                   '\'<failure>not yet</failure></testcase>\''
                   '\'<testcase classname="com.example.WidgetUnitTest" name="another title"/>\''
                   '\'</testsuite>\\n\' > build/test-results/run/TEST-WidgetUnitTest.xml\n'
                   'echo "2 tests ran"\nexit 1\n'),
              ))),
        (Case("test: a display name with an escaped quote matches the report's unescaped name", "test", 0,
              must_pass=("tests-red",), text=("display name declared in the code",)),
         dict(story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", ""),
              tests="# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
                    "| shows-nothing-when-empty | com.example.WidgetUnitTest#showsNothingWhenEmpty |\n",
              profile="compile: true\ntest: sh quoted-runner.sh\ncovers.test: **\n"
                      'filterFlag: --select\nfilterFormat: "{class}#{method}"\narchitecture: true\n',
              extra_sources=(
                  ("src/test/java/com/example/WidgetUnitTest.java",
                   "class WidgetUnitTest {\n"
                   '  @DisplayName("shows a \\"Discover\\" row")\n'
                   "  void showsNothingWhenEmpty() {}\n}\n"),
                  ("quoted-runner.sh",
                   '#!/bin/sh\nmkdir -p build/test-results/run\n'
                   'printf \'<testsuite><testcase classname="com.example.WidgetUnitTest" \''
                   '\'name="shows a &quot;Discover&quot; row"><failure>not yet</failure></testcase>\''
                   '\'</testsuite>\\n\' > build/test-results/run/TEST-WidgetUnitTest.xml\n'
                   'echo "1 test ran"\nexit 1\n'),
              ))),
        # --- the version contract -----------------------------------------
        # Two numbers, two jobs: the *contract* says whether this gate can read the project's
        # files at all, so a mismatch is a refusal. The script's *version* is provenance and an
        # update hint, which only the installer can see — the runner checks that, not the gate.
        (Case("contract: a profile written for a newer gate is refused", "plan", 1,
              must_fail=("contract",), text=("run `factory.sh update`",)),
         dict(profile="contract: 99\n" + PROFILE)),
        (Case("contract: a profile written for an older gate is still read", "plan", 0,
              text=("worth bringing up to date",)),
         dict(profile="contract: 0\n" + PROFILE)),
        (Case("contract: a profile that declares none is not treated as a failing check", "plan", 0,
              text=("declares no `contract:`",)),
         dict()),
        (Case("contract: a contract that is not a number is refused", "plan", 1,
              must_fail=("contract",)),
         dict(profile="contract: latest\n" + PROFILE)),
        # A key outside the profile's schema is read by nobody: named with the nearest known key, never a refusal.
        (Case("profile: a key nobody reads is a note naming the nearest known key, and the stage passes", "plan", 0,
              must_pass=("contract",),
              text=("gate:note profile", "`requried:` is no key the pipeline reads", "did you mean `required:`?")),
         dict(profile=f"contract: {GATE_CONTRACT}\nrequried: compile\n" + PROFILE)),
        (Case("profile: the keys of a family and the schema's own keys are not flagged", "plan", 0,
              absent=("no key the pipeline reads",)),
         dict(profile=PROFILE + "test.integration: true\ncovers.test.integration: **\nreview.security: review-x\n"
                                "carrier.discover: product-discovery\nmodel.claude.tidy: haiku\nknowledge.read: a.md\n"
                                "stageTimeout: 30m\nhttp.stub: none\nadopt.breakProof: all\nchecks.backlog: test\n")),

        # --- the shape the selector depends on ------------------------------
        # The documented limit, as a case: a selector resolves through a source file *named after
        # the class*. Stated in prose it is a claim; here it is the behaviour, so the day the
        # profile learns to declare another shape, this case is what has to change with it.
        (Case("selector: a class whose file is not named after it is not found", "test", 1,
              must_fail=("tests-exist",), text=("no source file for",)),
         dict(story=STORY.replace("- shows-the-thing: The reader sees the thing.\n", ""),
              tests="# Tests\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n"
                    "| shows-nothing-when-empty | com.example.Widgets#showsNothingWhenEmpty |\n")),

        # --- decision records ----------------------------------------------
        # The question a stage may not answer is a file of its own, so an answer has a place to
        # land and a second session finds it. The gate reads the state off the file: open blocks,
        # a draft is still open, an answer is applied by the stage that asked and stamped here.
        (Case("decisions: a needs-human section without a record has asked nobody", "test", 1,
              must_fail=("decisions",), text=("names no `decision: <id>`",)),
         with_decisions(plan=PLAN_ASKING.replace("decision: STORY-1-01\n", ""))),
        (Case("decisions: a needs-human section naming a record that does not exist is refused", "test", 1,
              must_fail=("decisions",), text=("does not exist or names another story",)),
         with_decisions(plan=PLAN_ASKING)),
        (Case("decisions: an open record blocks the story and says where to answer", "test", 1,
              must_fail=("decisions",),
              text=("STORY-1-01 is open", "product/epics/sample/STORY-1/decisions/01.md", "`by:` and `at:`")),
         with_decisions(("STORY-1-01", DECISION), plan=PLAN_ASKING)),
        # The kind of question is one word from the factory's list, counted across stories (a lesson), never answered.
        (Case("decisions: a stage's open question without a `tag:` is refused, and the list is named", "test", 1,
              must_fail=("decisions",), text=("names no `tag:`", "`test-level`", "never used to answer")),
         with_decisions(("STORY-1-01", DECISION.replace("tag: scope\n", "")), plan=PLAN_ASKING)),
        (Case("decisions: a `tag:` outside the factory's list is refused", "test", 1,
              must_fail=("decisions",), text=("`tag: layout` is none of the factory's list",)),
         with_decisions(("STORY-1-01", DECISION.replace("tag: scope", "tag: layout")), plan=PLAN_ASKING)),
        (Case("decisions: a tagged open question is refused for being open alone", "test", 1,
              must_fail=("decisions",), text=("STORY-1-01 is open",), absent=("`tag:",)),
         with_decisions(("STORY-1-01", DECISION), plan=PLAN_ASKING)),
        (Case("decisions: a stage that writes on after the id on its decision line still names that record", "test", 1,
              must_fail=("decisions",), text=("STORY-1-01 is open",)),
         with_decisions(("STORY-1-01", DECISION),
                        plan=PLAN_ASKING.replace("decision: STORY-1-01\n", "decision: STORY-1-01. The archive is open.\n"))),
        (Case("decisions: an answer without a name and a time is a draft, and a draft unblocks nothing",
              "test", 1, must_fail=("decisions",), text=("not confirmed", "`by:`")),
         with_decisions(("STORY-1-01", DECISION + "\n## Answer\nanswer: b\n"), plan=PLAN_ASKING)),
        (Case("decisions: an answered record whose stage still asks says which stage to re-run", "test", 1,
              must_fail=("decisions",), text=("re-run that stage", "--from plan")),
         with_decisions(("STORY-1-01", DECISION + ANSWER), plan=PLAN_ASKING)),
        (Case("decisions: a stage that ran again without citing the answer is refused", "test", 1,
              must_fail=("decisions",), text=("does not cite STORY-1-01",)),
         with_decisions(("STORY-1-01", DECISION + ANSWER),
                        plan=PLAN_APPLIED.replace("STORY-1-01", "the decision"))),
        (Case("decisions: an applied answer passes and is stamped in the record", "test", 0,
              must_pass=("decisions",), text=("applied by stage plan", "'b' by the-expert")),
         with_decisions(("STORY-1-01", DECISION + ANSWER), plan=PLAN_APPLIED)),
        (Case("decisions: a record whose id is not its file name is refused", "test", 1,
              must_fail=("decisions",), text=("is found by its file name",)),
         with_decisions(("STORY-1-02", DECISION), plan=PLAN_APPLIED)),
        (Case("decisions: a record for another story is not this story's", "test", 0,
              text=("no decision record for this story",)),
         with_decisions(("STORY-9-01", DECISION.replace("STORY-1", "STORY-9")))),
        (Case("decisions: the check runs on every stage, not only the plan gate", "build", 1,
              must_fail=("decisions",), text=("STORY-1-01 is open",)),
         with_decisions(("STORY-1-01", DECISION), green=both_green, ledger=both_green)),
        (Case("decisions: the plan gate lets an answered plan question through — its stage runs next",
              "plan", 0, text=("the plan stage runs next and applies it",)),
         with_decisions(("STORY-1-01", DECISION + ANSWER), plan=PLAN_ASKING)),
        (Case("decisions: a judge's story conflict answered for the plan stage lets the plan gate through",
              "plan", 0, text=("the plan stage runs next and applies it",)),
         dict(extra_sources=(("product/epics/sample/STORY-1/decisions/01.md",
                              CONFLICT.replace("stage: test", "stage: plan") + ANSWER),
                             (".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED.replace("Decision STORY-1-01 answered b: ", "")),
                             (".dca-factory/runs/STORY-1/judge.md", JUDGE_CONFLICT)))),
        (Case("decisions: an open plan question still stops the plan gate", "plan", 1,
              must_fail=("decisions",), text=("STORY-1-01 is open",)),
         with_decisions(("STORY-1-01", DECISION), plan=PLAN_ASKING)),
        (Case("document: a row saying nothing was updated names no file, and says how that was checked",
              "document", 0, must_pass=("documented",)),
         dict(document=DOCUMENT.replace("| `README.md` | one sentence about the thing | read `README.md:1` |",
                                        "| — | none | `docs/context-map.md:3` still describes the context |"))),
        (Case("document: a nothing-row without `Verified by` is still a claim", "document", 1,
              must_fail=("documented",), text=("the row saying nothing was updated",)),
         dict(document=DOCUMENT.replace("| `README.md` | one sentence about the thing | read `README.md:1` |",
                                        "| — | none | |"))),
        # WP-79 A1: one process per test command. Every selector a command covers goes into one run and is
        # read from that run's report by name; a runner that drops a joined filter costs a process, never a
        # verdict; a required command runs whole once and that run is the mapped tests' evidence too.
        (Case("build: every selector a command covers runs in one process of it", "build", 0,
              must_pass=("tests-green",)),
         dict(tests=UNIT_TESTS, extra_sources=(UNIT_TWO,), green=unit_two, ledger=unit_two,
              after=lambda root: expect_calls(root, {"src/test/java": 1}, both=("WidgetUnitTest#showsTheThing",
                                                                                "WidgetUnitTest#showsNothingWhenEmpty")))),
        # WP-218: every domain type the story changes has its line under `## Invariants`
        (Case("invariants-cover: a domain type the story changed without an invariants line is refused, naming it",
              "build", 1, must_fail=("invariants-cover",), text=("WidgetId (src/main/java/com/example/domain/WidgetId.java)",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two, profile=PROFILE + "layer.domain: src/main/java/**/domain/**\n",
              extra_sources=(UNIT_TWO, ("src/main/java/com/example/domain/WidgetId.java", "record WidgetId(String value) { static WidgetId fromText(String t) { return new WidgetId(t); } }\n"),
                             (".dca-factory/evidence/STORY-1/changed-build.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"), (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/java/com/example/domain/WidgetId.java` — fromText\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Changes\n| Element | Kind |\n| --- | --- |\n| Widget | aggregate |\n\n## Invariants\n- Widget: none — no rule of its own\n")))),
        (Case("invariants-cover: a domain type with its line, `none — <why>` included, passes", "build", 0,
              must_pass=("invariants-cover",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two, profile=PROFILE + "layer.domain: src/main/java/**/domain/**\n",
              extra_sources=(UNIT_TWO, ("src/main/java/com/example/domain/WidgetId.java", "record WidgetId(String value) { static WidgetId fromText(String t) { return new WidgetId(t); } }\n"),
                             (".dca-factory/evidence/STORY-1/changed-build.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"), (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/java/com/example/domain/WidgetId.java` — fromText\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Changes\n| Element | Kind |\n| --- | --- |\n| Widget | aggregate |\n\n## Invariants\n- Widget: none — no rule of its own\n- WidgetId: none — any text, parsed elsewhere\n")))),
(Case("invariants-cover: a type the build reached gets its line in build.md, the plan stays as planned",
              "build", 0, must_pass=("invariants-cover",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two, profile=PROFILE + "layer.domain: src/main/java/**/domain/**\n",
              extra_sources=(UNIT_TWO, ("src/main/java/com/example/domain/WidgetId.java", "record WidgetId(String value) { static WidgetId fromText(String t) { return new WidgetId(t); } }\n"),
                             (".dca-factory/evidence/STORY-1/changed-build.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"), (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/java/com/example/domain/WidgetId.java` — fromText\n\n## Invariants\n- WidgetId: none — any text, parsed elsewhere\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Changes\n| Element | Kind |\n| --- | --- |\n| Widget | aggregate |\n\n## Invariants\n- Widget: none — no rule of its own\n")))),
        (Case("invariants-cover: a plan from before the stamps keeps its rules and passes", "build", 0,
              absent=("invariants-cover — the story changes",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two, profile=PROFILE + "layer.domain: src/main/java/**/domain/**\n",
              extra_sources=(UNIT_TWO, ("src/main/java/com/example/domain/WidgetId.java", "record WidgetId(String value) { static WidgetId fromText(String t) { return new WidgetId(t); } }\n"),
                             (".dca-factory/evidence/STORY-1/changed-build.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"), (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/java/com/example/domain/WidgetId.java` — fromText\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Changes\n| Element | Kind |\n| --- | --- |\n| Widget | aggregate |\n\n## Invariants\n- Widget: none — no rule of its own\n"),
                             (".dca-factory/evidence/STORY-1/journal.tsv", "2026-11-01T10:00:00Z\tgate\tplan\texit=0\tby=runner\tseq=1\n")))),
        (Case("invariants-cover: without `layer.domain` and without the method's configuration no type is known", "build", 0,
              absent=("invariants-cover — the story changes",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two,
              extra_sources=(UNIT_TWO, ("src/main/java/com/example/domain/WidgetId.java", "record WidgetId(String value) { static WidgetId fromText(String t) { return new WidgetId(t); } }\n"),
                             (".dca-factory/evidence/STORY-1/changed-build.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt", "modified\tsrc/main/java/com/example/domain/WidgetId.java\n"), (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/java/com/example/domain/WidgetId.java` — fromText\n"), (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Changes\n| Element | Kind |\n| --- | --- |\n| Widget | aggregate |\n\n## Invariants\n- Widget: none — no rule of its own\n")))),
        # WP-218: a round asks no person about a minor
        (Case("minor-question: a round's question citing only a place the judge ranked minor is refused", "build", 1,
              must_fail=("minor-question",), text=("STORY-1-01", "01")),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two, profile=PROFILE + "contract: 36\n",
              extra_sources=(UNIT_TWO, (".dca-factory/runs/STORY-1/judge.md", "# Judge\n\n## Verdict\nverdict: changes-requested\nback: build\n\n## Confirmed defects\n| Perspective | File:line | Severity | Defect |\n|---|---|---|---|\n| ddd | `src/main/java/com/example/WidgetStore.java:38` | minor | no version on save |\n| test | `src/test/java/com/example/WidgetUnitTest.java:12` | major | reads its stub back |\n"), ("product/epics/sample/STORY-1/decisions/01.md", "---\nid: STORY-1-01\nstory: STORY-1\nstage: build\nasked: 2026-11-15T00:00:00Z\ntag: persistence\n---\n\n# Should the widget carry a version?\n\n## Question\nThe judge confirmed a defect at `WidgetStore.java:38`.\n\n## Options\n- a: no\n- b: yes\n\n## Recommendation\na\n")))),
        (Case("minor-question: a round's question citing a place the judge ranked major is a person's", "build", 1,
              must_pass=("minor-question",), must_fail=("decisions",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two, profile=PROFILE + "contract: 36\n",
              extra_sources=(UNIT_TWO, (".dca-factory/runs/STORY-1/judge.md", "# Judge\n\n## Verdict\nverdict: changes-requested\nback: build\n\n## Confirmed defects\n| Perspective | File:line | Severity | Defect |\n|---|---|---|---|\n| ddd | `src/main/java/com/example/WidgetStore.java:38` | minor | no version on save |\n| test | `src/test/java/com/example/WidgetUnitTest.java:12` | major | reads its stub back |\n"), ("product/epics/sample/STORY-1/decisions/01.md", "---\nid: STORY-1-01\nstory: STORY-1\nstage: build\nasked: 2026-11-15T00:00:00Z\ntag: persistence\n---\n\n# Should the widget carry a version?\n\n## Question\nThe judge confirmed a defect at `src/test/java/com/example/WidgetUnitTest.java:12`.\n\n## Options\n- a: no\n- b: yes\n\n## Recommendation\na\n")))),
        (Case("build: a runner that drops a joined filter costs one process per selector, not a verdict", "build", 0,
              must_pass=("tests-green",), text=("run alone",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two,
              profile=PROFILE.replace("test: sh runner.sh src/test/java", "test: sh first-only.sh src/test/java"),
              extra_sources=(UNIT_TWO, ("first-only.sh",
                                        '#!/bin/sh\n# honours the first --select and drops the rest\n'
                                        'set=$1; shift\n[ "$1" = "--select" ] && shift\n'
                                        'exec sh runner.sh "$set" --select "$1"\n')),
              after=lambda root: expect_calls(root, {"src/test/java": 2}))),
        (Case("build: `filterJoin` puts every selector into one expression of the flag", "build", 0,
              must_pass=("tests-green",), absent=("run alone",)),
         dict(tests=UNIT_TESTS, green=unit_two, ledger=unit_two,
              profile=PROFILE.replace("test: sh runner.sh src/test/java", "test: sh expr-runner.sh src/test/java")
              + 'filterJoin: "|"\n',
              extra_sources=(UNIT_TWO, ("expr-runner.sh",
                                        '#!/bin/sh\n# one --select with the selectors joined by |, as `dotnet test --filter` takes them\n'
                                        'set=$1; shift\n[ "$1" = "--select" ] && shift\n'
                                        'expr=$1\nargs=""\nold=$IFS; IFS="|"; for s in $expr; do args="$args --select $s"; done; IFS=$old\n'
                                        'exec sh runner.sh "$set" $args\n')),
              after=lambda root: expect_calls(root, {"src/test/java": 1}, both=("WidgetUnitTest#showsTheThing",
                                                                                "WidgetUnitTest#showsNothingWhenEmpty")))),
        (Case("build: a required command runs whole once, and that run is the mapped tests' evidence", "build", 0,
              must_pass=("tests-green", "suite"), text=("the run the mapped tests were read from",)),
         dict(green=both_green, ledger=both_green,
              profile=PROFILE.replace("test: sh runner.sh src/test/java", "test: sh whole-runner.sh src/test/java")
              + "required: test\n",
              extra_sources=(("whole-runner.sh",
                              '#!/bin/sh\n# unfiltered, it runs every test it finds in the set, as a build tool does\n'
                              'set=$1; shift\n'
                              'if [ $# -eq 0 ]; then\n'
                              '  for f in $(find "$set" -name "*.java" | sort); do\n'
                              '    rel=${f#$set/}; cls=$(echo "${rel%.java}" | tr / .)\n'
                              '    for m in $(grep -o "void [A-Za-z0-9_]*(" "$f" | sed "s/void //; s/(//"); do set -- "$@" --select "$cls#$m"; done\n'
                              '  done\n'
                              'fi\n'
                              'exec sh runner.sh "$set" "$@"\n'),),
              after=lambda root: expect_calls(root, {"src/test/java": 1, "src/test-pages/java": 1}))),
        # WP-113: a red test the story did not write, change or name runs again alone, once — green, the gate passes
        # with `flaky <test>` in the report and the journal and no round; red again, as before; the story's own never
        (Case("build: a test outside the story, red in the whole suite and green on its own run, is flaky — the gate "
              "passes, no round", "build", 0, must_pass=("tests-green", "suite"),
              text=("flaky com.example.OtherTest#holds",)),
         dict(green=both_green, ledger=both_green, profile=FLAKY_PROFILE, extra_sources=flaky_sources(),
              after=lambda root: [] if "flaky=com.example.OtherTest#holds" in read_or_empty(
                  live_journal(os.path.join(root, ".dca-factory/evidence/STORY-1/journal.tsv"))) else
              [f"the journal has no flaky= line: {read_or_empty(live_journal(os.path.join(root, '.dca-factory/evidence/STORY-1/journal.tsv')))[-300:]}"])),
        (Case("build: a test outside the story red again on its own run keeps the suite red, named as outside the story",
              "build", 1, must_fail=("suite",), text=("outside this story's change",), absent=("flaky com.",)),
         dict(green=both_green, ledger=both_green, profile=FLAKY_PROFILE,
              extra_sources=flaky_sources() + (("always-red", ""),))),
        (Case("build: the story's own test red in the whole suite is never run again — the red proof stays exact",
              "build", 1, must_fail=("suite",), absent=("flaky com.", "outside this story's change")),
         dict(green=both_green, ledger=both_green, profile=FLAKY_PROFILE, extra_sources=flaky_sources(own=True),
              after=lambda root: [c for c in read_or_empty(os.path.join(root, "build/runner-calls.log")).splitlines()
                                  if c.endswith("--select com.example.OtherTest#holds")])),
        (Case("build: without a filter in the profile nothing is run again — the whole run decides, as before", "build", 1,
              must_fail=("suite",), absent=("flaky com.",)),
         dict(green=both_green, ledger=both_green,
              profile=FLAKY_PROFILE.replace("filterFlag: --select\n", "").replace('filterFormat: "{class}#{method}"\n', ""),
              extra_sources=flaky_sources())),
        (Case("document: a test noted flaky in this story and in another becomes an open finding of the project's, not of "
              "the story", "document", 0, must_pass=("documented", "findings"),
              text=("flaky test(s) noted in two stories", "product/findings/flaky.md")),
         dict(document=DOCUMENT, extra_sources=(flaky_journal("STORY-1"), flaky_journal("STORY-0")),
              after=lambda root: [] if "| 1 | flaky | com.example.OtherTest#holds | minor |" in read_or_empty(
                  os.path.join(root, "product/findings/flaky.md"))
              and "flaky" not in read_or_empty(os.path.join(root, "product/epics/sample/STORY-1/findings.md")) else
              [f"no flaky row in product/findings/flaky.md, or one in the story's: "
               f"{read_or_empty(os.path.join(root, 'product/findings/flaky.md'))[-300:]}"])),
        (Case("document: a test noted flaky in one story alone is a note, not a finding", "document", 0,
              must_pass=("documented",), absent=("flaky test(s) noted in two stories",)),
         dict(document=DOCUMENT, extra_sources=(flaky_journal("STORY-1"),),
              after=lambda root: flaky_status(args, root))),
        (Case("build: a required suite that ran nothing fails the build gate, though the story's tests are green — "
              "once a delivered story has run a test of it",
              "build", 1, must_fail=("suite",), text=("no report written by this run shows an executed test",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "required: test\n",
              extra_sources=(delivered_journal("STORY-0", "test"),))),
        (Case("build: a required suite that ran nothing fails as before where a delivered story is from before the "
              "suite lines — nothing tells the level is empty",
              "build", 1, must_fail=("suite",), text=("no report written by this run shows an executed test",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "required: test\n",
              extra_sources=(delivered_journal("STORY-0"),))),
        (Case("build: a required suite that runs no test before any delivered story has run one is skipped — an empty "
              "level, not a broken one", "build", 0, must_skip=("suite",), text=("no test of this level yet",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "required: test\n")),
        (Case("build: a required test command the profile does not declare fails the build gate", "build", 1,
              must_fail=("suite",), text=("no `test.integration:` command",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "required: test.integration\n")),
        (Case("plan: an epic field written as `\"\"` is empty, not filled", "plan", 1, must_fail=("epic",),
              text=("missing intent",)),
         dict(epic=EPIC.replace("intent: Someone cannot see something they need", 'intent: ""'))),
        (Case("build: without a policy the build gate runs only the story's tests, as before", "build", 0,
              must_pass=("tests-green",)),
         dict(green=both_green, ledger=both_green)),
        (Case("document: an empty `## needs-human` left from the template stops nothing", "document", 0,
              must_pass=("documented",)),
         dict(document=DOCUMENT + "\n## needs-human\n(none)\n")),
        (Case("document: `## needs-human` with a sentence-cased `None.` stops nothing either", "document", 0,
              must_pass=("documented",)),
         dict(document=DOCUMENT + "\n## needs-human\nNone.\n")),
        (Case("document: `## needs-human` with `- None.` or `_None._` stops nothing either", "document", 0,
              must_pass=("documented",)),
         dict(document=DOCUMENT + "\n## needs-human\n- None.\n_None._\n")),
        (Case("document: a judge who asked for changes delivers nothing", "document", 1,
              must_fail=("story-pass",), text=("verdict: changes-requested",)),
         dict(document=DOCUMENT, extra_sources=((".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: changes-requested\n"),))),
        (Case("document: a judge's file without a verdict delivers nothing", "document", 1,
              must_fail=("story-pass",), text=("`verdict: none`",)),
         dict(document=DOCUMENT, extra_sources=((".dca-factory/runs/STORY-1/judge.md", ""),))),
        (Case("document: a story changed after it was planned delivers nothing", "document", 1,
              must_fail=("story-pass",), text=("changed after it was planned",)),
         dict(document=DOCUMENT, extra_sources=((".dca-factory/evidence/STORY-1/.story-digest", "0" * 64),))),
        # WP-84 V1 (contract 14): the story that introduces the epic's outcome event says so (`publishes:`); the plan
        # gate holds it to the epic's metric, the document gate to the code — the bench's epic said `TaskCreated`, the
        # code published `TaskAdded`, and nothing compared them (TODO #117)
        # WP-85: an epic that came from a discovery links its report, and the link resolves
        (Case("plan: an epic's `discovery:` link to a report that is there passes", "plan", 0, must_pass=("epic",)),
         dict(epic=EPIC.replace("domain_contact:", "discovery: product/discovery/sample/discovery.md\ndomain_contact:"),
              extra_sources=(("product/discovery/sample/discovery.md", "# Discovery\n"),))),
        (Case("plan: an epic's `discovery:` link to a report that is not there is refused", "plan", 1,
              must_fail=("epic",), text=("product/discovery/sample/discovery.md",)),
         dict(epic=EPIC.replace("domain_contact:", "discovery: product/discovery/sample/discovery.md\ndomain_contact:"))),
        (Case("plan: a story's `publishes:` is the epic's outcome event", "plan", 0, must_pass=("outcome",)),
         dict(story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"))),
        (Case("plan: a story that publishes an event the epic's metric does not name is refused", "plan", 1,
              must_fail=("outcome",), text=("SomethingAdded",)),
         dict(story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingAdded"))),
        (Case("document: the outcome event is declared, and a production file the story changed raises it", "document", 0,
              must_pass=("outcome",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=OUTCOME_CODE)),
        (Case("document: an outcome event the code does not declare is refused — the code named it otherwise", "document", 1,
              must_fail=("outcome",), text=("no type `SomethingHappened`",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=tuple((path.replace("SomethingHappened", "SomethingAdded"),
                                   text.replace("SomethingHappened", "SomethingAdded")) for path, text in OUTCOME_CODE))),
        (Case("document: an outcome event nothing the story changed raises is refused", "document", 1,
              must_fail=("outcome",), text=("nothing the story changed",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=OUTCOME_CODE[:1] + ((".dca-factory/evidence/STORY-1/changed.txt",
                                                  "added\tsrc/main/java/com/example/SomethingHappened.java\n"),
                                                 ("src/main/java/com/example/Widget.java", "class Widget {}\n")))),
        (Case("document: an outcome event nested in the aggregate that raises it counts as raised", "document", 0,
              must_pass=("outcome",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=(("src/main/java/com/example/Widget.java",
                              "class Widget { record SomethingHappened(String id) {} "
                              "void show() { registerEvent(new SomethingHappened(\"w\")); } }\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt",
                              "added\tsrc/main/java/com/example/Widget.java\n")))),
        (Case("document: an outcome event declared and constructed in the aggregate's Python module counts as raised",
              "document", 0, must_pass=("outcome",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=(("src/app/widget.py",
                              "class SomethingHappened(DomainEvent):\n    id: str\n\n\nclass Widget:\n"
                              "    def show(self) -> None:\n        self.register_event(SomethingHappened(\"w\"))\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt", "added\tsrc/app/widget.py\n")))),
        (Case("document: a Python module that only declares and names the event does not raise it", "document", 1,
              must_fail=("outcome",), text=("nothing the story changed",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=(("src/app/widget.py",
                              "class SomethingHappened(DomainEvent):\n    id: str\n\n\nclass Widget:\n"
                              "    def last(self) -> SomethingHappened | None:\n        return None\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt", "added\tsrc/app/widget.py\n")))),
        (Case("document: an event the project raised before this story is named as the wrong story's `publishes:`",
              "document", 1, must_fail=("outcome",), text=("belongs on the story that introduces the event",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=OUTCOME_CODE[:2] + ((".dca-factory/evidence/STORY-1/changed.txt",
                                                  "modified\tsrc/main/java/com/example/Other.java\n"),
                                                 ("src/main/java/com/example/Other.java", "class Other {}\n")))),
        (Case("document: an event's own factory and an import are no raise — the event file names itself, the "
              "aggregate only imports it", "document", 1, must_fail=("outcome",), text=("nothing the story changed",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=(("src/main/java/com/example/SomethingHappened.java",
                              "public record SomethingHappened(String widgetId) {\n"
                              "  static SomethingHappened of(String id) { return new SomethingHappened(id); } }\n"),
                             ("src/main/java/com/example/Widget.java",
                              "import com.example.SomethingHappened;\nclass Widget { void show() {} }\n"),
                             (".dca-factory/evidence/STORY-1/changed.txt",
                              "added\tsrc/main/java/com/example/SomethingHappened.java\n"
                              "added\tsrc/main/java/com/example/Widget.java\n")))),
        (Case("document: a camel-cased test source set is no production code", "document", 1,
              must_fail=("outcome",), text=("no type `SomethingHappened`",)),
         dict(document=DOCUMENT, story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"),
              extra_sources=tuple((path.replace("src/main/java", "src/integrationTest/java"), text)
                                  for path, text in OUTCOME_CODE))),
        (Case("document: a contract 13 profile is not asked for the outcome event", "document", 0,
              absent=("outcome",)),
         dict(document=DOCUMENT, profile=PROFILE + "contract: 13\n",
              story=STORY.replace("depends_on: []", "depends_on: []\npublishes: SomethingHappened"))),
        (Case("document: a build whose gate passed after the tests were rewritten in the same pass delivers",
              "document", 0, must_pass=("story-pass",), absent=("written for an earlier pass",)),
         dict(document=DOCUMENT, prepare=tests_rewritten_after_build((("build", 1320), ("tidy", 1360))))),
        (Case("document: a build older than the tests, its gate not run since, is an earlier pass's", "document", 1,
              must_fail=("story-pass",), text=("build.md (written for an earlier pass)",)),
         dict(document=DOCUMENT, prepare=tests_rewritten_after_build((("build", 1210),)))),
        (Case("document: tests written before a plan correction hold when the session's own test gate passed after it",
              "document", 0, must_pass=("story-pass",), absent=("written for an earlier pass",)),
         dict(document=DOCUMENT, prepare=plan_corrected_after_tests((("test", 1310),)))),
        (Case("document: tests older than the plan, no test gate passed since, are an earlier pass's", "document", 1,
              must_fail=("story-pass",), text=("tests.md (written for an earlier pass)",)),
         dict(document=DOCUMENT, prepare=plan_corrected_after_tests(()))),
        (Case("test: a test recorded red before may be green when its expectation changed on a decision",
              "test", 0, must_pass=("tests-red", "decisions"), text=("expectation changed on decision STORY-1-01",)),
         dict(tests=TESTS_ON_DECISION, green=both_green, ledger=both_green,
              **with_decisions(("STORY-1-01", CONFLICT + ANSWER), plan=PLAN_APPLIED))),
        (Case("test: an answer a later stage asked for that changes a test (`applies: test`) is the test stage's",
              "test", 0, must_pass=("tests-red", "decisions"), text=("expectation changed on decision STORY-1-01",)),
         dict(tests=TESTS_ON_DECISION, green=both_green, ledger=both_green,
              **with_decisions(("STORY-1-01", CONFLICT.replace("stage: test", "stage: build")
                                + ANSWER.replace("answer: b\n", "answer: b\napplies: test\n")), plan=PLAN_APPLIED))),
        (Case("test: without that decision, green before the build is still refused", "test", 1,
              must_fail=("tests-red",), text=("passes before the build stage",)),
         dict(green=both_green, ledger=both_green)),
        (Case("test: a story planned again keeps the tests an earlier pass saw red and built green",
              "test", 0, must_pass=("tests-red",), text=("recorded red in an earlier pass",)),
         dict(green=both_green, ledger=both_green, extra_sources=((".dca-factory/runs/STORY-1/build.md", "# Build\n"),))),
        (Case("test: a story running again for a human's correction keeps the tests it had met, green",
              "test", 0, must_pass=("tests-red",), text=("expectation changed on decision STORY-1-accept-1",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("product/epics/sample/STORY-1/decisions/accept-1.md",
              "---\nid: STORY-1-accept-1\nstory: STORY-1\nstage: document\nkind: acceptance\n"
              "asked: 2026-09-25T15:00:00Z\ndigest: none\n---\n\n# Accept STORY-1?\n\n## Answer\n"
              "answer: correction: two cards on m\nby: a-human\nat: 2026-09-25T15:10:00Z\n"),))),
        # --- the build gate -----------------------------------------------
        # --- the hand-over names what the stage changed ------------------------
        (Case("build: a hand-over that lists every changed file passes the files check", "build", 0,
              must_pass=("files-listed", "pipeline")),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Thing.java\nmodified\tsrc/main/Page.java\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Changed\n\n## Files\n\n- `src/main/Thing.java` — new\n"
                                        "- `src/main/Page.java` — shows it\n")))),
        # WP-106: a task — no criterion, the existing suite run whole, the finding rows it names closed at delivery
        (Case("task: a task without a criterion that closes an open finding row passes the plan gate", "plan", 0,
              must_pass=("task",), absent=("happy-path",), text=("closes STORY-0#1",)),
         dict(story=TASK, tests=None, extra_sources=TASK_SOURCES)),
        (Case("task: a task closes a row of the project's findings — `flaky#1` of product/findings/flaky.md — at delivery",
              "document", 0, must_pass=("delivered", "findings"), text=("closed flaky#1",)),
         dict(story=TASK.replace("closes: [STORY-0#1]", "closes: [flaky#1]"), tests=None,
              document="# Document\n\n## Glossary\n(none)\n", extra_sources=TASK_SOURCES + (FLAKY_FINDING,),
              after=lambda root: [] if "| 1 | flaky | com.example.OtherTest#holds | minor |  | flaky | fix it | done |"
              in read_or_empty(os.path.join(root, "product/findings/flaky.md")) else
              [f"the row is not done: {read_or_empty(os.path.join(root, 'product/findings/flaky.md'))[-300:]}"])),
        (Case("task: a task with an acceptance criterion is refused — a criterion is behaviour, a story's", "plan", 1,
              must_fail=("task",), text=("shows-the-thing",)),
         dict(story=STORY.replace("status: approved", "kind: task\nstatus: approved"), tests=None)),
        (Case("task: a task that closes a row already done, or one that is not there, is refused", "plan", 1,
              must_fail=("task",), text=("STORY-0#2 (done already)", "STORY-0#9 (no such finding row)")),
         dict(story=TASK.replace("closes: [STORY-0#1]", "closes: [STORY-0#2, STORY-0#9]"), tests=None,
              extra_sources=TASK_SOURCES)),
        (Case("task: the build gate runs every test command whole, maps nothing and asks for no red proof", "build", 0,
              must_pass=("suite", "compiles"), absent=("tests-mapped", "tests-green", "red-proof")),
         dict(story=TASK, tests=None, green=both_green, profile=WHOLE_PROFILE,
              extra_sources=TASK_SOURCES + (WHOLE_RUNNER,))),
        (Case("task: a red test anywhere in the suite refuses the task's build gate", "build", 1, must_fail=("suite",)),
         dict(story=TASK, tests=None, green=both_green[:1], profile=WHOLE_PROFILE,
              extra_sources=TASK_SOURCES + (WHOLE_RUNNER,))),
        (Case("task: delivered, it closes the finding rows it names and merges nothing into the spec", "document", 0,
              must_pass=("delivered", "findings"), text=("closed STORY-0#1",), absent=("acceptance",)),
         dict(story=TASK, tests=None, document="# Document\n\n## Glossary\n(none)\n", extra_sources=TASK_SOURCES,
              profile=PROFILE + "acceptance: all\n",
              after=lambda root: [] if open(os.path.join(root, "product/epics/sample/STORY-0/findings.md"),
                                            encoding="utf-8").read().count("| done |") == 2
              and not os.path.isdir(os.path.join(root, "product/spec")) else ["the row is not done, or a spec was written"])),
        (Case("task: delivered, a row the plan found fixed already is set to done with the rest; a row it leaves open — "
              "its fix would change what an actor sees — stays open for a story", "document", 0,
              must_pass=("delivered", "findings"), text=("closed STORY-0#1", "left open STORY-0#3")),
         dict(story=TASK.replace("closes: [STORY-0#1]", "closes: [STORY-0#1, STORY-0#3]"), tests=None,
              document="# Document\n\n## Glossary\n(none)\n",
              extra_sources=TASK_SOURCES[:1] + ((TASK_SOURCES[1][0], TASK_SOURCES[1][1]
                                                 + "| 3 | clean-code | src/main/Cli.java:4 | minor | a vague word in "
                                                   "the output | name it | open |\n"),
                                                (".dca-factory/runs/STORY-1/plan.md",
                                                 "# Plan\n\n## Rows already fixed\n- STORY-0#1: the helper is gone "
                                                 "from today's code\n\n## Rows left open\n- STORY-0#3: the word "
                                                 "`stale` in the command's output\n")),
              after=lambda root: [] if (lambda text: "| 1 | clean-code | src/main/Page.java:12 | minor | a helper "
                                        "nothing calls | remove it | done |" in text
                                        and "| name it | open |" in text)(
                  read_or_empty(os.path.join(root, "product/epics/sample/STORY-0/findings.md")))
              else [read_or_empty(os.path.join(root, "product/epics/sample/STORY-0/findings.md"))[-400:]])),
        # a task regroups its spec by feature: it moves criteria, word for word, and nothing else
        (Case("task: a task whose spec delta only moves a criterion into a new feature passes the plan gate", "plan", 0,
              must_pass=("task",), text=("moves 1 criterion(s) in",)),
         dict(story=TASK, tests=None, extra_sources=TASK_SOURCES + TASK_REGROUP + (TASK_MOVE_PLAN,))),
        (Case("task: a task whose spec delta adds or changes a criterion is refused — that is a story", "plan", 1,
              must_fail=("task",), text=("`adds shows-more` — a task only moves criteria",
                                         "`changes lists-in-order` — a task only moves criteria")),
         dict(story=TASK, tests=None, extra_sources=TASK_SOURCES + TASK_REGROUP + (
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- adds shows-more\n"
              "- changes lists-in-order\n"),))),
        (Case("task: a move from a feature the criterion does not stand under is refused, named", "plan", 1,
              must_fail=("task",), text=("`moves lists-in-order: detail → context` — it stands under context",)),
         dict(story=TASK, tests=None, extra_sources=TASK_SOURCES + TASK_REGROUP + (
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Spec delta\n- moves lists-in-order: detail → context\n"),))),
        (Case("task: delivered, the criterion it moves stands in its new feature, key, text and test line word for word",
              "document", 0, must_pass=("delivered", "spec"), text=("1 moved between features",)),
         dict(story=TASK, tests=None, document="# Document\n\n## Glossary\n(none)\n",
              extra_sources=TASK_SOURCES + TASK_REGROUP + (TASK_MOVE_PLAN,),
              after=lambda root: [] if TASK_MOVED_CRITERION in read_or_empty(
                  os.path.join(root, "product/spec/widgets/detail/scenarios.md"))
              and "shows-the-name" not in read_or_empty(os.path.join(root, "product/spec/widgets/scenarios.md"))
              and "lists-in-order" in read_or_empty(os.path.join(root, "product/spec/widgets/scenarios.md"))
              else ["the criterion did not move word for word: "
                    + read_or_empty(os.path.join(root, "product/spec/widgets/detail/scenarios.md"))[-300:]])),
        # WP-102: the plan's file list holds after the build
        (Case("plan-files: a file the plan says removed and the build left is refused, named, though build.md "
              "explains it", "build", 1, must_fail=("plan-files",), text=("src/main/static/index.html",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/static/index.html", "<p>placeholder</p>\n"),
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n"
              "- `src/main/static/index.html` — changes: removed, the placeholder\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/static/index.html` — not removed: "
              "deleting a file is outside this session's shell\n")))),
        (Case("plan-files: a file the plan says new and the build did not write is refused, named", "build", 1,
              must_fail=("plan-files",), text=("src/main/Thing.java",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n- `src/main/Thing.java` — changes: new, "
              "the thing\n- `src/main/Page.java` — read: the pattern\n"),))),
        # WP-226: a round the judge sent back is counted against the files its verdict named — a note, never a refusal
        (Case("round-scope: a round's file beyond the verdict's named files is counted and named, the gate passes",
              "build", 0, text=("gate:note round-scope", "1 of 2 changed file(s) within the verdict's 1 file(s), "
                                "1 beyond; beyond: src/main/Other.java")),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/Thing.java", "class Thing {}\n"), ("src/main/Other.java", "class Other {}\n"),
             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: `changes-requested`\n\n## Confirmed defects\n"
              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"
              "| ddd | src/main/Thing.java:1 | major | w | domain-term: says Item | rename |\n"),
             (".dca-factory/evidence/STORY-1/changed-build.txt",
              "modified\tsrc/main/Thing.java\nmodified\tsrc/main/Other.java\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/Thing.java` — the term\n"
              "- `src/main/Other.java` — beside it\n\ncause: the term was taken from the request, not the glossary\n")))),
        (Case("fix-cause: a round whose build hand-over names no cause is refused", "build", 1,
              must_fail=("fix-cause",), text=("names no cause",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/Thing.java", "class Thing {}\n"),
             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: `changes-requested`\n\n## Confirmed defects\n"
              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"
              "| ddd | src/main/Thing.java:1 | major | w | domain-term: says Item | rename |\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/Thing.java` — the term\n")))),
        (Case("fix-cause: a round whose build hand-over names its cause passes", "build", 0,
              text=("gate:pass fix-cause",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/Thing.java", "class Thing {}\n"),
             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: `changes-requested`\n\n## Confirmed defects\n"
              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"
              "| ddd | src/main/Thing.java:1 | major | w | domain-term: says Item | rename |\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/Thing.java` — the term\n\n"
              "cause: the term was taken from the request, not the glossary\n")))),
        (Case("round-scope: outside a round the check is skipped", "build", 0, must_skip=("round-scope",)),
         dict(green=both_green, ledger=both_green)),
        # 0.188.1: what the build takes back stands in build.md; plan.md stays as its gate passed it
        (Case("plan-files: a planned file the build took back with its reason in build.md passes, noted for the judge",
              "build", 0, text=("gate:note plan-files", "src/main/Thing.java (one class was enough)")),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n- `src/main/Thing.java` — changes: new, the thing\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n## Plan changes\n- `src/main/Thing.java` — one class was enough\n")))),
        (Case("plan-kept: a plan changed after its stamped gate is refused at once", "build", 1,
              must_fail=("plan-kept",), text=("plan.md changed after its gate passed it",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/Thing.java", "class Thing {}\n"),
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n- `src/main/Thing.java` — changes: new, the thing\n"),
             (".dca-factory/evidence/STORY-1/journal.tsv",
              "2026-11-15T10:00:00Z\tgate\tplan\texit=0\tby=builder\tplan=000000000000\tcontract=38\tseq=1\n"
              "2026-11-15T10:05:00Z\tgate\tbuild\texit=1\tfail=plan-files\tby=builder\tseq=2\n"
              "2026-11-15T10:05:10Z\twrote\tplan.md\tsha=ffff\tseq=3\n")))),
        (Case("plan-kept: a plan the plan stage wrote again after an answer is no later stage's", "build", 0,
              absent=("plan.md changed after its gate passed it",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/Thing.java", "class Thing {}\n"),
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n- `src/main/Thing.java` — changes: new, the thing\n"),
             (".dca-factory/evidence/STORY-1/journal.tsv",
              "2026-11-15T10:00:00Z\tgate\tplan\texit=0\tby=builder\tplan=000000000000\tcontract=38\tseq=1\n"
              "2026-11-15T10:05:00Z\tgate\tplan\texit=0\tby=runner\tseq=2\n"
              "2026-11-15T10:05:10Z\twrote\tplan.md\tsha=ffff\tseq=3\n")))),
        (Case("plan-kept: a plan as its stamped gate passed it passes", "build", 0, must_pass=("plan-kept",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/Thing.java", "class Thing {}\n"),
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n- `src/main/Thing.java` — changes: new, the thing\n"),
             (".dca-factory/evidence/STORY-1/journal.tsv",
              f"2026-11-15T10:00:00Z\tgate\tplan\texit=0\tby=builder\tplan={plan_digest_of("# Plan\n\n## Files\n- `src/main/Thing.java` — changes: new, the thing\n")}\tcontract=38\tseq=1\n")))),
        (Case("plan-files: a removed file gone and a new one written pass", "build", 0, must_pass=("plan-files",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             ("src/main/Thing.java", "class Thing {}\n"),
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n- `src/main/Thing.java` — changes: new\n"
              "- `src/main/static/index.html` — changes: removed, the placeholder\n"
              "- `src/main/Page.java` — changes: shows the thing\n"),))),
        (Case("plan-files: a plan without `## Files` is skipped and named", "build", 0, must_skip=("plan-files",),
              text=("plan.md has no `## Files` section",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Acceptance criteria\n"),))),
        (Case("build: a changed file the hand-over does not list is written into it by the gate — the list is the "
              "factory's to know", "build", 0, must_pass=("files-listed",), text=("list(s) the 2 file(s)",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Thing.java\nmodified\tsrc/main/Page.java\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Changed\n| File | Why |\n|---|---|\n| `src/main/Thing.java` | new |\n")))),
        (Case("build: a stage that changed the installed pipeline is refused and the files named — listed or not",
              "build", 1, must_fail=("pipeline",), text=("changed the installed pipeline: .agents/factory/story-gate.py",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt",
              "added\tsrc/main/Thing.java\nmodified\t.agents/factory/story-gate.py\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Changed\n\n## Files\n\n- `src/main/Thing.java` — new\n"
                                        "- `.agents/factory/story-gate.py` — a faster gate\n")))),
        # WP-233 § 1: a refused rule suite names the rules of its failing cases; the linters are a check of their own
        (Case("architecture: a refused rule suite names the rules of the failing cases in the report its run wrote, "
              "and the journal counts the refusal by them", "build", 1, must_fail=("architecture",),
              text=("rule(s) [DCA-TAC-025] [DCA-ADV-001]",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE.replace("architecture: true", "architecture: sh arch.sh"),
              extra_sources=(("arch.sh", "mkdir -p build/test-results/arch && cp arch-report.xml "
                                         "build/test-results/arch/TEST-arch.xml && exit 1\n"),
                             ("arch-report.xml", ARCH_REPORT)),
              after=lambda root: [] if "rules=architecture/DCA-TAC-025,architecture/DCA-ADV-001" in open(
                  live_journal(os.path.join(root, ".dca-factory/evidence/STORY-1/journal.tsv")), encoding="utf-8").read()
              else ["the journal's gate line does not name architecture/DCA-TAC-025 and architecture/DCA-ADV-001"])),
        (Case("architecture: a refused suite whose reports name no rule is refused as before, naming none", "build", 1,
              must_fail=("architecture",), text=("`sh -c 'exit 1'` failed:",), absent=("rule(s)",)),
         dict(green=both_green, ledger=both_green,
              profile=PROFILE.replace("architecture: true", "architecture: sh -c 'exit 1'"))),
        (Case("lint: a refused linter is its own check, named by its command — never by a linter's rule", "build", 1,
              must_fail=("lint",), must_pass=("architecture",),
              text=("`sh -c 'echo clippy::too_many_lines dca_tac_025; exit 1'` failed:",), absent=("rule(s)",)),
         dict(green=both_green, ledger=both_green,
              profile=PROFILE + "lint: sh -c 'echo clippy::too_many_lines dca_tac_025; exit 1'\n")),
        (Case("lint: a green linter passes beside the rule suite", "tidy", 0, must_pass=("lint", "architecture")),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "lint: true\n")),
        (Case("lint: the build gate runs `lint:` where the profile declares it", "build", 0,
              must_pass=("lint", "architecture"), text=("`true` succeeded",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "lint: true\n")),
        (Case("lint: a profile without `lint:` has the build gate skip it, named", "build", 0,
              must_skip=("lint",), must_pass=("architecture",), text=("no `lint:` command in the stack profile",)),
         dict(green=both_green, ledger=both_green)),
        # WP-190: what judges a stage — the profile and the `guarded:` globs — changes only where the plan announces it
        (Case("guarded: a stage that adds an ignore line to a guarded rule-selection file is refused, named",
              "build", 1, must_fail=("pipeline",),
              text=("changed what judges it: src/test-architecture/resources/dca-archunit.properties",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "guarded: src/test-architecture/** .githooks/**\n",
              extra_sources=GUARDED_CHANGE)),
        (Case("guarded: the same change announced in the plan's `## Guarded changes` passes, named", "build", 0,
              must_pass=("pipeline",), text=("guarded change(s) the plan announced",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "guarded: src/test-architecture/** .githooks/**\n",
              extra_sources=GUARDED_CHANGE + ((".dca-factory/runs/STORY-1/plan.md", GUARDED_PLAN),))),
        (Case("guarded: a stage that changed the stack profile's `test:` is refused — the profile is always guarded",
              "build", 1, must_fail=("pipeline",), text=("changed what judges it: dca-factory.profile.yaml",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "modified\tdca-factory.profile.yaml\n"),
             (".dca-factory/evidence/STORY-1/changed.txt", "modified\tdca-factory.profile.yaml\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `dca-factory.profile.yaml` — a faster test\n")))),
        (Case("guarded: a guarded change a stage put back — in its record, no longer in the story's — passes",
              "build", 0, must_pass=("pipeline",), absent=("changed what judges it",)),
         dict(green=both_green, ledger=both_green, profile=PROFILE + "guarded: src/test-architecture/**\n",
              extra_sources=GUARDED_CHANGE[:2] + (
                  (".dca-factory/evidence/STORY-1/changed.txt", "added\tsrc/main/Thing.java\n"),)
              + GUARDED_CHANGE[3:])),
        (Case("guarded: the plan gate refuses a guarded change without a reason, and a path that is not guarded",
              "plan", 1, must_fail=("guarded",), text=("src/main/Thing.java, which the guarded set",
                                                       "without a reason")),
         dict(profile=PROFILE + "guarded: src/test-architecture/**\n", extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Guarded changes\n"
              "- `src/test-architecture/resources/dca-archunit.properties`\n- `src/main/Thing.java` — a reason\n"),))),
        (Case("guarded: the plan gate passes a guarded change with its reason", "plan", 0, must_pass=("guarded",)),
         dict(profile=PROFILE + "guarded: src/test-architecture/**\n",
              extra_sources=((".dca-factory/runs/STORY-1/plan.md", GUARDED_PLAN),))),
        (Case("build: a hand-over without a Files section gets the stage's changed files from the gate", "build", 0,
              must_pass=("files-listed",), text=("list(s) the 1 file(s)",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Thing.java\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Criteria\n")))),
        (Case("build: a stage that changed files and wrote no hand-over is refused — the gate has nothing to list "
              "them in", "build", 1, must_fail=("files-listed",), text=("has no `## Files` section",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Thing.java\n"),))),
        (Case("build: without a changed-files record the files check is skipped and named", "build", 0,
              must_skip=("files-listed",)),
         dict(green=both_green, ledger=both_green)),
        (Case("build: a stage running its own gate inside its window is told the gate after its end checks the "
              "files, even with an earlier round's record there", "build", 0,
              must_skip=("files-listed",), text=("still open",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Other.java\n"),
             (".dca-factory/evidence/STORY-1/journal.tsv",
              "2026-09-26T13:55:20.100Z\tstage-start\tbuild\ttool=claude-session\n")))),
        (Case("build: after a shared builder its record is the one checked — a file it changed that no hand-over "
              "lists is written into build.md by the gate", "build", 0, must_pass=("files-listed",),
              text=("list(s) the 2 file(s)",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-builder.txt", "added\tsrc/main/Thing.java\nmodified\tsrc/main/Page.java\n"),
             (".dca-factory/evidence/STORY-1/journal.tsv", "2026-09-27T10:00:00.000Z\tstage-start\tbuilder\ttool=claude\n2026-09-27T10:30:00.000Z\tstage-end\tbuilder\texit=0\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/Thing.java` — new\n")))),
        (Case("build: after a shared builder a file listed by any of its hand-overs passes, and an older per-stage "
              "record is not read", "build", 0, must_pass=("files-listed",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Stale.java\n"),
             (".dca-factory/evidence/STORY-1/changed-builder.txt", "added\tsrc/test/ThingTest.java\nadded\tsrc/main/Thing.java\n"),
             (".dca-factory/evidence/STORY-1/journal.tsv",
              "2026-09-26T09:00:00.000Z\tstage-start\tbuild\ttool=claude\n2026-09-26T09:10:00.000Z\tstage-end\tbuild\texit=0\n"
              + "2026-09-27T10:00:00.000Z\tstage-start\tbuilder\ttool=claude\n2026-09-27T10:30:00.000Z\tstage-end\tbuilder\texit=0\n"),
             (".dca-factory/runs/STORY-1/tidy.md", "## Files\n\n- `src/test/ThingTest.java` — renamed a helper\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n- `src/main/Thing.java` — new\n")))),
        (Case("build: outside git the stage's changes are not observed — the files check is skipped and says why, "
              "never passed as `0 files changed`", "build", 0,
              must_skip=("files-listed",), text=("not a git repository",), absent=("list(s) the 0 file(s)",)),
         dict(green=both_green, ledger=both_green, prepare=marked_build_outside_git,
              extra_sources=((".dca-factory/runs/STORY-1/build.md", "## Files\n\n- nothing listed\n"),))),
        (Case("tidy: a stage that changed no file needs no `## Files` section", "tidy", 0,
              must_pass=("files-listed",), text=("changed no file",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-tidy.txt", ""),
             (".dca-factory/runs/STORY-1/tidy.md", "# Tidy\n\nNothing to tidy: the build left no duplication.\n")))),
        (Case("build: a backticked route or `/` in a table's *Why* cell is prose, not a listed path", "build", 0,
              must_pass=("files-listed",), absent=("listed but not changed",)),
         dict(green=both_green, ledger=both_green, extra_sources=(
             (".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Thing.java\n"),
             (".dca-factory/runs/STORY-1/build.md", "## Files\n\n| File | Why |\n|---|---|\n"
                                        "| `src/main/Thing.java` | handles `GET /`, redirects to `/` |\n")))),
        (Case("plan: a gate run over a delivered story checks it and leaves its marks as they are", "plan", 0,
              text=("is delivered — checked",)),
         dict(story=delivered_story(STORY, "2026-09-27T10:00:00Z"),
              extra_sources=((".dca-factory/evidence/STORY-1/.story-digest", "the-digest-of-the-delivery\n"),),
              after=lambda root: [f"{name} was rewritten" for name, kept in
                                  ((".story-digest", "the-digest-of-the-delivery"),)
                                  if open(os.path.join(root, ".dca-factory/evidence/STORY-1", name), encoding="utf-8").read().strip() != kept])),
        (Case("document: a gate run over a delivered story checks it and leaves the delivery mark as it is",
              "document", 0, text=("is delivered — checked",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              story=delivered_story(STORY, "2026-09-27T10:00:00Z"),
              after=lambda root: [] if "delivered: 2026-09-27T10:00:00Z" in open(
                  os.path.join(root, "product/epics/sample/STORY-1/story.md"), encoding="utf-8").read() else ["delivered: was rewritten"])),
        (Case("build: green with the test stage's record passes", "build", 0,
              must_pass=("tests-green", "architecture"),
              text=("via `test.pages:`", "via `test:`")),
         dict(green=both_green, ledger=both_green)),
        (Case("build: green without any record is skipped and named", "build", 0,
              must_skip=("tests-green",), text=("no `.tests-red`",)),
         dict(green=both_green)),
        (Case("build: green but missing from the record is refused", "build", 1,
              must_fail=("tests-green",), text=("never recorded red",)),
         dict(green=both_green, ledger=both_green[:1])),
        (Case("build: a red test is refused", "build", 1, must_fail=("tests-green",)),
         dict(ledger=both_green)),
        # WP-190: a refused gate's journal line names its failing tests beside its checks, so a repeated refusal is
        # told from another after the reports are pruned
        (Case("build: a refused gate journals its failing tests (`tests=`) beside its checks", "build", 1,
              must_fail=("tests-green",)),
         dict(green=both_green[:1], ledger=both_green, after=lambda root: [] if re.search(
             r"\tgate\tbuild\texit=1\tfail=[^\t]*tests-green[^\t]*\t.*tests=com\.example\.WidgetUnitTest#showsNothingWhenEmpty",
             read_or_empty(live_journal(os.path.join(root, ".dca-factory/evidence/STORY-1/journal.tsv")))) else
             [read_or_empty(live_journal(os.path.join(root, ".dca-factory/evidence/STORY-1/journal.tsv")))[-400:]])),
        # --- the tidy gate ------------------------------------------------
        (Case("tidy: the build gate's checks, run again", "tidy", 0,
              must_pass=("tests-green", "architecture")),
         dict(green=both_green, ledger=both_green)),
        # --- the document gate --------------------------------------------
        (Case("document: a path with its line number resolves", "document", 0,
              must_pass=("documented",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT)),
        (Case("document: a bare file name with a line is a citation — it resolves from the project root or is refused",
              "document", 1, must_fail=("documented",), text=("WidgetUnitTest.java:1",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT.replace("read `README.md:1`", "read `WidgetUnitTest.java:1`"))),
        (Case("document: the same citation written from the project root resolves", "document", 0,
              must_pass=("documented",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT.replace("read `README.md:1`", "read `src/test/java/com/example/WidgetUnitTest.java:1`"))),
        (Case("test: a test red on an action's timeout, with no expectation, is red and noted as such", "test", 0,
              must_pass=("tests-red",), text=("red on a timeout, not on an assertion",)),
         dict(timeouts=("com.example.WidgetPageTest#showsTheThing",))),
        (Case("test: a test red on its assertion gets no timeout note", "test", 0,
              must_pass=("tests-red",), absent=("red on a timeout",)),
         dict()),
        (Case("document: an invented path is refused", "document", 1, must_fail=("documented",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT.replace("`README.md`", "`docs/invented.md`"))),
        (Case("document: a glossary row without a source is refused", "document", 1,
              must_fail=("documented",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT.replace("`docs/context-map.md:3` — the context's own description", ""))),
        # 0.54.0: the judge's confirmed defects that did not block are kept beside the story at delivery.
        (Case("document: the judge's confirmed minors land in <story>/findings.md when the story is delivered", "document", 0,
              must_pass=("delivered", "findings"), text=("2 confirmed finding(s) kept in", "2 open there",
                                                         "`delivered_by: gate`")),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n| Perspective | File:line | Severity | Defect | Fix |\n|---|---|---|---|---|\n| clean-code | src/main/Thing.java:3 | minor | a name that says nothing | rename it |\n| ddd | src/main/Thing.java:9 | minor | an event in the present tense | past tense |\n"),),
              after=lambda root: [] if os.path.isfile(os.path.join(root, "product/epics/sample/STORY-1/findings.md"))
              and open(os.path.join(root, "product/epics/sample/STORY-1/findings.md"), encoding="utf-8").read().count("| open |") == 2
              else ["no STORY-1/findings.md with two open rows in the story's folder"])),
        # 0.84.0 (contract 23): the finding in plain words — its own column in judge.md, kept in findings.md.
        (Case("document: the judge's plain-words sentence lands in findings.md in its own column after Severity",
              "document", 0, must_pass=("delivered", "findings"), text=("1 confirmed finding(s) kept in",),
              absent=("without `In plain words`",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
                              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"
                              "| clean-code | src/main/Thing.java:3 | minor | the page checks the step twice | repeats `Page`'s guard (`:3`–`:9`) | call the guard once |\n"),),
              after=lambda root: [] if "| 1 | clean-code | src/main/Thing.java:3 | minor |  |  | the page checks the step twice | "
              "repeats `Page`'s guard (`:3`–`:9`) | call the guard once | open |" in open(
                  os.path.join(root, "product/epics/sample/STORY-1/findings.md"), encoding="utf-8").read()
              and "| # | Perspective | File:line | Severity | Origin | Outcome | In plain words | Defect | Fix | Status |" in open(
                  os.path.join(root, "product/epics/sample/STORY-1/findings.md"), encoding="utf-8").read()
              else ["findings.md has no row with the plain sentence after Severity, Origin and Outcome"])),
        # WP-208: a finding's origin is computed from the story's diff; the verdict is weighed by its rows
        (Case("story-pass: a judge's pass with a major on a line the story added is no pass", "document", 1,
              must_fail=("story-pass",), text=("major at src/main/Thing.java:2",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/evidence/STORY-1/story.diff", "diff --git a/src/main/Thing.java b/src/main/Thing.java\n--- a/src/main/Thing.java\n+++ b/src/main/Thing.java\n@@ -1,2 +1,4 @@\n class Thing {\n+  int a;\n+  int b;\n }\n"), (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n| ddd | src/main/Thing.java:2 | major | the thing guards nothing | no guard | add the guard |\n")))),
        (Case("story-pass: changes-requested whose only major lies on code the story did not write is delivered, the row "
              "kept as pre-existing", "document", 0, must_pass=("delivered",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/evidence/STORY-1/story.diff", "diff --git a/src/main/Thing.java b/src/main/Thing.java\n--- a/src/main/Thing.java\n+++ b/src/main/Thing.java\n@@ -1,2 +1,4 @@\n class Thing {\n+  int a;\n+  int b;\n }\n"), (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: changes-requested\n\n## Confirmed defects\n| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n| ddd | src/main/Thing.java:40 | major | the thing guards nothing | no guard | add the guard |\n")),
              after=lambda root: [] if "| src/main/Thing.java:40 | major | pre-existing |" in open(
                  os.path.join(root, "product/epics/sample/STORY-1/findings.md"), encoding="utf-8").read()
              else ["findings.md has no pre-existing major row"])),
        # WP-209: a blocking finding of an earlier round stays beside the story with what became of it
        (Case("findings: a major an earlier verdict raised is kept at delivery with what became of it", "document", 0,
              must_pass=("delivered",), text=("1 blocking finding(s) of an earlier round kept in",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
                              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"),
                             (".dca-factory/evidence/STORY-1/journal.tsv",
                              "2026-11-15T10:00:00Z\tsignal\tjudge\trun=r1\tsha=0000000000000000\tfindings=1\tverdict=changes-requested\tweighed=changes-requested\tseq=1\n"
                              "2026-11-15T10:00:00Z\tfinding\tddd\trun=r1\tseverity=major\tfile=src/main/Thing.java:3\torigin=introduced\tsince=first\tblocks=yes\tline=\tdefect=unchecked null\tseq=2\n"
                              "2026-11-15T10:20:00Z\tsignal\tjudge\trun=r2\tsha=1111111111111111\tfindings=0\tverdict=pass\tweighed=pass\tseq=3\n"
                              "2026-11-15T10:20:00Z\toutcome\tddd\trun=r2\tseverity=major\tfile=src/main/Thing.java:3\torigin=introduced\toutcome=fixed\tdefect=unchecked null\tseq=4\n")),
              after=lambda root: [] if "| src/main/Thing.java:3 | major | introduced | fixed |" in open(
                  os.path.join(root, "product/epics/sample/STORY-1/findings.md"), encoding="utf-8").read()
              else ["findings.md keeps no earlier major with its outcome"])),
        (Case("story-pass: changes-requested with a major the story introduced still delivers nothing", "document", 1,
              must_fail=("story-pass",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/evidence/STORY-1/story.diff", "diff --git a/src/main/Thing.java b/src/main/Thing.java\n--- a/src/main/Thing.java\n+++ b/src/main/Thing.java\n@@ -1,2 +1,4 @@\n class Thing {\n+  int a;\n+  int b;\n }\n"), (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: changes-requested\n\n## Confirmed defects\n| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n| ddd | src/main/Thing.java:3 | major | the thing guards nothing | no guard | add the guard |\n")))),
        (Case("document: a judge table from before contract 23 is still kept, its rows noted for the missing sentence",
              "document", 0, must_pass=("delivered", "findings"),
              text=("2 confirmed finding(s) kept in", "gate:note findings — 2 confirmed defect(s) in judge.md without `In plain words`")),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=((".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n| Perspective | File:line | Severity | Defect | Fix |\n|---|---|---|---|---|\n| clean-code | src/main/Thing.java:3 | minor | a name that says nothing | rename it |\n| ddd | src/main/Thing.java:9 | minor | an event in the present tense | past tense |\n"),),
              after=lambda root: [] if "| 2 | ddd | src/main/Thing.java:9 | minor |  |  |  | an event in the present tense | past tense | open |"
              in open(os.path.join(root, "product/epics/sample/STORY-1/findings.md"), encoding="utf-8").read()
              else ["an old judge row is not kept with an empty plain-words cell"])),
        (Case("document: a findings.md from before contract 23 is widened when a row is added — its rows kept, one table",
              "document", 0, must_pass=("findings",), text=("1 confirmed finding(s) kept in", "2 open there")),
         dict(green=both_green, ledger=both_green, document=DOCUMENT,
              extra_sources=(("product/epics/sample/STORY-1/findings.md",
                              "---\nstory: STORY-1\n---\n\n# Findings — STORY-1\n\n"
                              "| # | Perspective | File:line | Severity | Defect | Fix | Status |\n|---|---|---|---|---|---|---|\n"
                              "| 1 | ddd | src/main/Old.java:1 | minor | an old defect | old fix | open |\n"),
                             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
                              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"
                              "| hexagonal | src/main/Thing.java:5 | minor | the shop asks the database from the page | adapter call in the controller | go through the port |\n")),
              after=lambda root: (lambda text: [] if
                                  "| # | Perspective | File:line | Severity | Origin | Outcome | In plain words | Defect | Fix | Status "
                                  "| Target | Type | Qualifier |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                                  "| 1 | ddd | src/main/Old.java:1 | minor | introduced |  |  | an old defect | old fix | open |  |  |  |\n"
                                  "| 2 | hexagonal | src/main/Thing.java:5 | minor |  |  | the shop asks the database from the page | "
                                  "adapter call in the controller | go through the port | open |  |  |  |" in text
                                  else [text[-500:]])(open(os.path.join(root, "product/epics/sample/STORY-1/findings.md"),
                                                           encoding="utf-8").read()))),
        # WP-81: one review file per perspective; a missing one is a note, a malformed one is refused.
        (Case("document: three review files in the skills' format pass the reviews check", "document", 0,
              must_pass=("reviews",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=tuple(
             (f".dca-factory/runs/STORY-1/reviews/{name}.md", "# Review\n\n## Findings\n\n### must-fix (0)\n\n### should-fix (0)\n\n### nits (0)\n")
             for name in ("ddd", "hexagonal", "clean-code")))),
        (Case("document: a perspective without a review file is a note, not a refusal", "document", 0,
              text=("gate:note reviews — no review file for hexagonal",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=tuple(
             (f".dca-factory/runs/STORY-1/reviews/{name}.md", "# Review\n\n## Findings\n\n### must-fix (0)\n\n### should-fix (0)\n\n### nits (0)\n")
             for name in ("ddd", "clean-code")))),
        (Case("document: a review file without a findings section is refused", "document", 1,
              must_fail=("reviews",), text=("not a review report",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
             (".dca-factory/runs/STORY-1/reviews/ddd.md", "# Review\n\nLooks fine to me.\n"),))),
        # WP-176: a finding names a review perspective — experimental, a note; a known one says nothing.
        (Case("document: a confirmed finding under a perspective the profile does not know is a note", "document", 0,
              text=("gate:note judge-perspective — a confirmed finding names a perspective the profile does not know: plan",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"
              "| plan | src/main/Thing.java:5 | minor | the plan named no test | a criterion untested | name it |\n"
              "| ddd | src/main/Thing.java:9 | minor | a name not from the glossary | a synonym | the glossary's word |\n"),))),
        (Case("document: confirmed findings under the profile's perspectives say nothing of their perspective", "document", 0,
              absent=("judge-perspective",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
              "| Perspective | File:line | Severity | In plain words | Defect | Fix |\n|---|---|---|---|---|---|\n"
              "| clean-code | src/main/Thing.java:5 | minor | a name that says nothing | a vague name | rename it |\n"),))),
        # WP-221: a confirmed finding names its target, type and qualifier — experimental, a note; a listed class passes.
        (Case("document: a confirmed finding without a listed class is a note, never a refusal", "document", 0,
              text=("gate:note judge-class — 1 confirmed finding(s) without a listed target, type and qualifier: "
                    "src/main/Thing.java:5",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
              "| Perspective | File:line | Severity | Target | Type | Qualifier | In plain words | Defect | Fix |\n"
              "|---|---|---|---|---|---|---|---|---|\n"
              "| clean-code | src/main/Thing.java:5 | minor | tests | copy | extra | a fixture copied | duplicate | lift it |\n"
              "| clean-code | src/main/Thing.java:9 | minor | test | duplication | extraneous | a fixture copied "
              "| duplicate | lift it |\n"),))),
        (Case("document: confirmed findings with a listed class pass the class check", "document", 0,
              text=("gate:pass judge-class — 1 confirmed finding(s), each with its class",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n"
              "| Perspective | File:line | Severity | Target | Type | Qualifier | In plain words | Defect | Fix |\n"
              "|---|---|---|---|---|---|---|---|---|\n"
              "| clean-code | src/main/Thing.java:9 | minor | Test | `duplication` | extraneous | a fixture copied "
              "| duplicate | lift it |\n"),))),
        (Case("document: `reviews:` in the profile adds a perspective the check expects a file for", "document", 0,
              text=("gate:note reviews — no review file for security",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, profile=PROFILE + "reviews: security\n",
              extra_sources=tuple(
             (f".dca-factory/runs/STORY-1/reviews/{name}.md", "# Review\n\n## Findings\n\n### must-fix (0)\n\n### should-fix (0)\n\n### nits (0)\n")
             for name in ("ddd", "hexagonal", "clean-code")))),
        # 0.52.1: the measure counts the stage's own text — the pipeline's `## Paths` does not — with a share per criterion.
        (Case("document: a long pipeline-written Paths section earns no size note", "document", 0,
              must_pass=("documented",), absent=("gate:note size",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT + "\n## Paths\n" + "- `src/test/java/com/example/WidgetUnitTest.java`\n" * 60)),
        (Case("document: a document.md over its measure in its own text is noted, never refused", "document", 0,
              must_pass=("documented",), text=("gate:note size — document.md is", "of the stage's own text", "never a reason to edit")),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT + "\n## Not documented\n" + ("- a sentence restated once more for nobody at all\n" * 60))),
        # WP-80 B: a proposed term is found by any of its words; open only under `## Not documented`.
        (Case("document: a proposed term is found in the glossary by its code word", "document", 0,
              must_pass=("glossary",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Glossary proposals\n- Titel (title): the text of a task\n"),
             ("src/main/java/com/example/glossary.md", "# Glossary\n\n### Title\n\n**Definition:** the text.\n\n**Type:** Value Object\n")))),
        (Case("document: a proposed term is found by the domain word before the parenthesis", "document", 0,
              must_pass=("glossary",)),
         dict(green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Glossary proposals\n- Titel (title): the text of a task\n"),
             ("src/main/java/com/example/glossary.md", "# Glossary\n\n### TITEL (TaskTitle)\n\n**Definition:** the text.\n\n**Type:** Value Object\n")))),
        (Case("document: a proposed term named open under Not documented is accounted for", "document", 0,
              must_pass=("glossary",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT + "\n## Not documented\n- Titel (title): the domain contact has to define it\n",
              extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Glossary proposals\n- Titel (title): the text of a task\n"),
             ("src/main/java/com/example/glossary.md", "# Glossary\n\n### Thing\n\n**Definition:** a thing.\n\n**Type:** Entity\n")))),
        (Case("document: a proposed term only in a pre-filled Glossary row is refused", "document", 1,
              must_fail=("glossary",), text=("named as open under `## Not documented`",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT.replace("| Thing | Widgets | added | `docs/context-map.md:3` — the context's own description |",
                                        "| Thing | Widgets | added | `docs/context-map.md:3` — the context's own description |\n"
                                        "| Titel (title) | Widgets | added | `.dca-factory/runs/STORY-1/plan.md` `## Glossary proposals` |"),
              extra_sources=(
             (".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Glossary proposals\n- Titel (title): the text of a task\n"),
             ("src/main/java/com/example/glossary.md", "# Glossary\n\n### Thing\n\n**Definition:** a thing.\n\n**Type:** Entity\n")))),
        (Case("document: a needs-human section stops the run", "document", 1,
              must_fail=("documented",)),
         dict(green=both_green, ledger=both_green,
              document=DOCUMENT + "\n## needs-human\n\nSomeone has to decide.\n")),
    ]

    # --- the second shape, on a real runner ----------------------------------
    # The cases above drive stubs, so they prove the gate's logic and nothing about a runner. These
    # drive pytest: a module-path selector is found, filtered by `{file}`, and read back from the
    # JUnit XML pytest writes — the whole chain for a stack whose tests are functions, not classes.
    if pytest_available():
        function = "tests.test_widgets#test_shows_the_thing"
        in_class = "tests.test_widgets.TestWidgets#test_shows_nothing_when_empty"
        parametrised = "tests.test_widgets#test_in_every_case"
        cases += [
            # a module-level function: the module *is* the file named after the class part, so
            # the first shape finds it; the filter and the report are what is new here
            (Case("pytest: a function in a module is found, selected by file and read back", "test", 0,
                  must_pass=("tests-exist", "tests-red"),
                  text=("via `test:`", "report by name")),
             pytest_project("shows-the-thing", function)),
            (Case("pytest: the same function turns green, and the report says so", "build", 0,
                  must_pass=("tests-green",), text=("report by name",)),
             pytest_project("shows-the-thing", function, green=[function], ledger=[function])),
            (Case("pytest: a method in a class inside the module is found — and not yet selectable",
                  "test", 1, must_pass=("tests-exist",), must_fail=("tests-red",),
                  text=("by the module path", "no test report from this run shows it ran")),
             pytest_project("shows-nothing-when-empty", in_class)),
            (Case("pytest: a function the module does not declare is not found", "test", 1,
                  must_fail=("tests-exist",), text=("has no test_nobody_wrote",)),
             pytest_project("shows-the-thing", "tests.test_widgets#test_nobody_wrote")),
            (Case("pytest: a parametrised test is one test, and one failing case fails it", "build", 1,
                  must_fail=("tests-green",)),
             pytest_project("shows-the-thing", parametrised,
                            green=[parametrised + "-a"], ledger=[parametrised])),
        ]
    else:
        print(f"verify: pytest is not importable by {sys.executable} — the pytest cases were "
              f"skipped, which proves nothing about that stack (pip install pytest)")

    failures = []
    for case, fixture in cases:
        for root in throwaway():
            # `prepare` runs the CLI's marks or a git command over the fixture before the gate; `after`
            # looks at what the gate left behind and returns the problems it finds.
            fixture = dict(fixture)
            prepare, after = fixture.pop("prepare", None), fixture.pop("after", None)
            build_project(root, **fixture)
            if prepare:
                prepare(root, args)
            code, output = run_gate(args.gate, root, case.stage)
            found = checks_by_verdict(output)
            problems = []
            if code != case.expect_exit:
                problems.append(f"exit {code}, expected {case.expect_exit}")
            for check in case.must_pass:
                if check not in found["pass"]:
                    problems.append(f"'{check}' did not pass")
            for check in case.must_fail:
                if check not in found["fail"]:
                    problems.append(f"'{check}' did not fail")
            for check in case.must_skip:
                if check not in found["skip"]:
                    problems.append(f"'{check}' was not skipped")
            for needle in case.text:
                if needle not in output:
                    problems.append(f"the report never says {needle!r}")
            for needle in case.absent:
                if needle in output:
                    problems.append(f"the report says {needle!r}")
            if after:
                problems.extend(after(root))
            note_result(case.name, not problems, "; ".join(problems))
            if problems:
                failures.append((case.name, problems, output))
                print(f"  FAIL  {case.name}")
                for problem in problems:
                    print(f"          {problem}")
                if args.verbose:
                    print("        --- gate output ---")
                    for line in output.splitlines():
                        print(f"        {line}")
            else:
                print(f"  ok    {case.name}")

    print(f"\nverify: {len(cases) - len(failures)}/{len(cases)} gate cases behaved as specified")

    # --- the inbox: one listing a second session can act on --------------------
    # Not a stage gate, so not a Case: the listing reads the store alone and orders it so that
    # what waits on a human comes first. Read from files only — a record's state is never stored.
    print()
    inbox_failures = []
    for root in throwaway():
        build_project(root, **with_decisions(
            ("STORY-1-01", DECISION),
            ("STORY-1-02", DECISION.replace("STORY-1-01", "STORY-1-02") + "\n## Answer\nanswer: a\n"),
            ("STORY-1-03", DECISION.replace("STORY-1-01", "STORY-1-03") + ANSWER),
            ("STORY-1-04", DECISION.replace("STORY-1-01", "STORY-1-04") + ANSWER
             + "\n## Applied\nat: 2026-09-22T21:30:00Z\nstage: plan\n"),
            ("STORY-9-01", DECISION.replace("STORY-1", "STORY-9").replace(
                "- a: archived things are shown, marked\n- b: archived things are hidden\n",
                "- **a — the check also knows the stories in flight.** It also accepts\n  titles not delivered yet.\n"
                "- **b — this story writes its scenarios.** Nothing else changes.\n"
                "- **c - neither.** Keep it as it is.\n")),
            extra_sources=(("product/epics/sample/STORY-9/story.md", story("STORY-9")),)))
        listing = subprocess.run([sys.executable, args.cli, "--list-decisions"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace")
        inbox = json.loads(subprocess.run([sys.executable, args.cli, "--list-decisions", "--format", "json"], cwd=root,
                                          capture_output=True, text=True, encoding="utf-8").stdout or "{}")
        states = [r["state"] for r in inbox.get("records", [])]
        expectations = [
            ("inbox: every record is listed, open first, then draft, answered, applied",
             states == ["open", "open", "draft", "answered", "applied"], f"states in order: {states}"),
            ("inbox: an answered record shows its answer and who gave it",
             "→ b (the-expert)" in listing.stdout, listing.stdout[-600:]),
            ("inbox: the summary counts what waits on a human, and Next says how to answer — in an agent and in a shell",
             "5 records · 3 wait for you" in listing.stdout and "/factory-decisions" in listing.stdout
             and "factory.sh answer " in listing.stdout, listing.stdout[-600:]),
        ]
        bold = next((r for r in inbox.get("records", []) if r["id"] == "STORY-9-01"), {})
        expectations.append(("inbox: options written bold with a dash after the label read as options a, b, c, "
                             "the recommendation as the key it names",
                             [o["key"] for o in bold.get("options", [])] == ["a", "b", "c"]
                             and bold["options"][0]["text"] == "the check also knows the stories in flight. "
                                                               "It also accepts titles not delivered yet."
                             and bold.get("recommended") == "b"
                             and [o["key"] for o in next(r for r in inbox["records"] if r["id"] == "STORY-1-01")
                                  ["options"]] == ["a", "b"], bold))
        one_story = subprocess.run([sys.executable, args.cli, "--list-decisions", "--story", "STORY-9"],
                                   cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations.append(("inbox: --story narrows the listing to one story",
                             "STORY-9-01" in one_story.stdout and "STORY-1-01" not in one_story.stdout
                             and "1 record · 1 waits for you" in one_story.stdout,
                             one_story.stdout.strip().splitlines()[-1:]))
        for name, ok, detail in drain(expectations):
            print(f"  {'ok   ' if ok else 'FAIL '} {name}")
            note_result(name, ok, detail)
            if not ok:
                print(f"          {detail}")
                inbox_failures.append(name)
    failures += [(name, [], "") for name in inbox_failures]

    # --- lessons (WP-185): the same kind of question in several stories becomes a record in decide; a person's
    # `never` stops it for good, `not now` lets it back on more evidence. Counted, never guessed.
    print()
    lesson_failures = []
    expectations = []

    def tagged(n, tag="test-level"):
        return (f"STORY-{n}-01", DECISION.replace("STORY-1", f"STORY-{n}").replace("tag: scope", f"tag: {tag}"))

    def lesson_project(root, count):
        build_project(root, **with_decisions(
            *[tagged(n) for n in range(1, count + 1)], tagged(9, "scope"),
            extra_sources=tuple((f"product/epics/sample/STORY-{n}/story.md", story(f"STORY-{n}"))
                                for n in list(range(2, count + 1)) + [9])))

    def cli_json(root, *argv):
        done = subprocess.run([sys.executable, args.cli, *argv, "--format", "json"], cwd=root, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        return json.loads(done.stdout or "{}")

    def cli_text(root, *argv):
        return subprocess.run([sys.executable, args.cli, *argv], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace").stdout

    def answer(path, given):
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"\n## Answer\nanswer: {given}\nby: the-lead\nat: 2026-11-10T10:00:00Z\n")

    record = "product/decisions/lesson-question-widgets-test-level.md"
    for root in throwaway():
        lesson_project(root, 2)
        below = cli_json(root, "--lessons")
        expectations.append(("lessons: two stories asking the same kind of question are below the threshold — nothing",
                             below.get("candidates") == [] and below.get("signals", {}).get("question") == 3, below))
    for root in throwaway():
        lesson_project(root, 3)
        at = cli_json(root, "--lessons")
        found = at.get("candidates") or [{}]
        expectations.append(("lessons: the third story asking the same kind of question is one candidate with its "
                             "evidence, the description recommended",
                             len(at.get("candidates", [])) == 1 and found[0].get("key") == "widgets/test-level"
                             and [e["source"] for e in found[0]["evidence"]] == ["STORY-1-01", "STORY-2-01", "STORY-3-01"]
                             and found[0].get("recommended") == "description", at))
        written = cli_text(root, "--lessons", "--write")
        again = cli_text(root, "--lessons", "--write")
        inbox = cli_json(root, "--list-decisions")
        lesson = next((r for r in inbox.get("records", []) if r["id"] == "lesson-question-widgets-test-level"), {})
        text = read_or_empty(os.path.join(root, record))
        expectations.append(("lessons: written once as an open record of the project's own, a lesson in decide, "
                             "offering the places with their skills, `not-now` and `never`",
                             "1 lesson record(s) written" in written and "0 lesson record(s) written" in again
                             and lesson.get("kind") == "lesson" and lesson.get("state") == "open"
                             and not lesson.get("story") and "`/dca-describe`" in text
                             and "- f: not-now" in text and "- g: never" in text and "kind: lesson" in text,
                             (written, again, lesson.get("kind"), text[:400])))
        answer(os.path.join(root, record), "g")
        build_project(root, **with_decisions(*[tagged(n) for n in range(1, 6)],
                                             extra_sources=tuple((f"product/epics/sample/STORY-{n}/story.md",
                                                                  story(f"STORY-{n}")) for n in range(2, 6))))
        after = cli_json(root, "--lessons")
        rewritten = cli_text(root, "--lessons", "--write")
        expectations.append(("lessons: `never` stops the same candidate, even on more evidence",
                             after.get("candidates") == [] and "0 lesson record(s) written" in rewritten,
                             (after, rewritten)))
    for root in throwaway():
        lesson_project(root, 3)
        cli_text(root, "--lessons", "--write")
        answer(os.path.join(root, record), "f")
        same = cli_json(root, "--lessons")
        build_project(root, **with_decisions(*[tagged(n) for n in range(1, 5)],
                                             extra_sources=tuple((f"product/epics/sample/STORY-{n}/story.md",
                                                                  story(f"STORY-{n}")) for n in range(2, 5))))
        grown = cli_text(root, "--lessons", "--write")
        expectations.append(("lessons: `not now` waits for more evidence, then asks again under the next free id",
                             same.get("candidates") == [] and "lesson-question-widgets-test-level-2" in grown
                             and os.path.isfile(os.path.join(root, "product/decisions/lesson-question-widgets-test-level-2.md")),
                             (same, grown)))
    for root in throwaway():
        lesson_project(root, 3)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "start"], cwd=root,
                       capture_output=True)
        cli_text(root, "--lessons", "--write")
        left = subprocess.run(["git", "status", "--porcelain", "--", "product/decisions"], cwd=root, capture_output=True,
                              text=True).stdout
        subject = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=root, capture_output=True, text=True).stdout
        expectations.append(("lessons: a record written is committed at once, never left in the person's checkout",
                             left == "" and subject.startswith("chore(lessons): ask lesson-question-widgets-test-level"),
                             (left, subject)))
    # the place is written by the skill that owns it — here the line the description skill would write — and the
    # record links it; the next story's brief sends the plan to that description
    for root in throwaway():
        lesson_project(root, 3)
        cli_text(root, "--lessons", "--write")
        with open(os.path.join(root, record), "a", encoding="utf-8") as handle:
            handle.write("\n## Answer\nanswer: a\nby: the-lead\nat: 2026-11-10T10:00:00Z\n")
        waiting = cli_text(root, "--list-decisions")
        line = "- Every story names its test level in the criterion: a browser test for the happy path alone."
        write_file(root, "product/tech.md", read_or_empty(os.path.join(root, "product/tech.md")) + "\n" + line + "\n")
        with open(os.path.join(root, record), "a", encoding="utf-8") as handle:
            handle.write("written: product/tech.md\n")
        linked = cli_text(root, "--list-decisions")
        brief = cli_text(root, "--stage-brief", "STORY-9", "plan")
        expectations.append(("lessons: a place is written by the skill that owns it — the inbox says whom an answered "
                             "lesson waits for, then links what was written, and the next story's plan brief reads it",
                             "description, not written yet: waits for `/dca-describe`" in " ".join(waiting.split())
                             and "written: product/tech.md" in linked and "product/tech.md" in brief
                             and line in read_or_empty(os.path.join(root, "product/tech.md")),
                             (waiting[-400:], linked[-400:], "product/tech.md" in brief)))
    # what is the factory's goes up: an anonymised issue text a person sends — no project content, no path
    for root in throwaway():
        lesson_project(root, 3)
        cli_text(root, "--lessons", "--write")
        refused = subprocess.run([sys.executable, args.cli, "--lessons", "--issue", "lesson-question-widgets-test-level"],
                                 cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
        answer(os.path.join(root, record), "e")
        issued = cli_text(root, "--lessons", "--issue", "lesson-question-widgets-test-level")
        kept = [os.path.join(root, ".dca-factory", "issues", n)
                for n in sorted(os.listdir(os.path.join(root, ".dca-factory", "issues")))] \
            if os.path.isdir(os.path.join(root, ".dca-factory", "issues")) else []
        text = read_or_empty(kept[0]) if kept else ""
        leaks = [w for w in ("widgets", "STORY-", "product/", "archived", root) if w in text or w in os.path.basename(
            kept[0] if kept else "")]
        expectations.append(("lessons: a lesson answered `factory` becomes an issue text with no project path or "
                             "content in it — the tag, the count and the pipeline only; an unanswered one writes none",
                             refused.returncode == 1 and len(kept) == 1 and not leaks
                             and "question tag: `test-level`" in text and "target: factory" in text
                             and "stories: 3" in text and "send it to the maintainers yourself" in issued,
                             (refused.returncode, kept, leaks, text[:300])))
    # someone has the role: `lessons:` names the loop keeper, the status and the help call the role by that name
    for root in throwaway():
        lesson_project(root, 3)
        cli_text(root, "--lessons", "--write")
        unnamed = " ".join(cli_text(root, "--status").split())
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("lessons: the-lead\n")
        status = " ".join(cli_text(root, "--status").split())
        helped = " ".join(cli_text(root, "--help-view").split())
        gate = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        expectations.append(("lessons: the loop keeper — `lessons:` in the profile, else whoever answers the "
                             "decisions — is named by the status and the help, and the gate reads the key as known",
                             "1 lesson for the loop keeper (whoever answers the decisions)" in unnamed
                             and "1 lesson for the loop keeper (the-lead)" in status
                             and "The loop keeper (the-lead;" in helped
                             and "`lessons:` is no key the pipeline reads" not in gate,
                             (unnamed[-300:], status[-300:], helped[:200])))

    # --- garbage collection (WP-232): open findings of one class in one context, at `cleanup.after`, become one
    # draft task that closes them; counted, never judged
    def finding_row(n, kind="code | duplication | extraneous", status="open", perspective="clean-code"):
        return (f"| {n} | {perspective} | src/main/Page{n}.java:{n} | minor | introduced |  | the page {n} repeats a "
                f"helper | copies a helper | use the one helper | {status} | {kind} |\n")

    def cleanup_project(root, rows, profile_more="", extra=()):
        """Delivered stories in Widgets, their findings spread over them — `rows` a list of per-story row lists."""
        sources = []
        for k, story_rows in enumerate(rows, start=1):
            sid = f"STORY-{10 + k}"
            sources.append((f"product/epics/sample/{sid}/story.md",
                            f"---\nid: {sid}\nepic: sample\nstatus: delivered\ncontext: Widgets\ntitle: Story {k}\n"
                            f"delivered: 2026-11-0{k}T10:00:00Z\ndelivered_by: gate\n---\n\n# Story {k}\n"))
            sources.append((f"product/epics/sample/{sid}/findings.md",
                            f"---\nstory: {sid}\nepic: sample\n---\n\n# Findings — {sid}\n\n"
                            "| # | Perspective | File:line | Severity | Origin | Outcome | In plain words | Defect | Fix "
                            "| Status | Target | Type | Qualifier |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
                            + "".join(story_rows)))
        build_project(root, profile=PROFILE + profile_more, extra_sources=tuple(sources) + tuple(extra))
        with open(os.path.join(root, "AGENTS.md"), "a", encoding="utf-8") as handle:
            handle.write("\n- A name or a constant lives once; whoever needs it reads it from there — never a\n"
                         "  second literal beside it.\n- Run the build before a commit.\n")

    def spread(count, kind="code | duplication | extraneous", start=1):
        """<count> open rows of one class over three stories."""
        found = [[], [], []]
        for i in range(count):
            found[i % 3].append(finding_row(start + i // 3, kind))
        return found

    cleanup_task = "product/epics/cleanup/CLEANUP-1/story.md"
    for root in throwaway():
        cleanup_project(root, spread(9))
        listed = cli_json(root, "--lessons", "--cleanup")
        written = cli_text(root, "--lessons", "--write")
        expectations.append(("cleanup: nine open findings of one class in one context are below `cleanup.after` "
                             "(default 10) — nothing listed, nothing drafted",
                             listed.get("candidates") == [] and listed.get("after") == 10
                             and "0 cleanup task(s) drafted" in written
                             and not os.path.exists(os.path.join(root, cleanup_task)), (listed, written[-300:])))
    for root in throwaway():
        rows = spread(10)
        rows[0].append(finding_row(7, status="done"))                       # closed: no task closes it again
        rows[1].append(finding_row(8, kind="code | naming | incorrect"))    # another class: counted on its own
        cleanup_project(root, rows)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "start"], cwd=root,
                       capture_output=True)
        listed = cli_json(root, "--lessons", "--cleanup")
        listed_text = cli_text(root, "--lessons", "--cleanup")
        found = (listed.get("candidates") or [{}])[0]
        untouched = not os.path.exists(os.path.join(root, "product/epics/cleanup"))
        written = cli_text(root, "--lessons", "--write")
        again = cli_text(root, "--lessons", "--write")
        task = read_or_empty(os.path.join(root, cleanup_task))
        front = task.split("\n---", 1)[0]
        closes = re.search(r"^closes: \[(.*)\]$", front, re.M)
        named = sorted(c.strip() for c in closes.group(1).split(",")) if closes else []
        expected = sorted(f"STORY-{11 + i % 3}#{1 + i // 3}" for i in range(10))
        expectations.append(("cleanup: ten open findings of one class in one context are one candidate — `--cleanup` "
                             "lists it with its rows and writes nothing",
                             len(listed.get("candidates", [])) == 1
                             and found.get("key") == "clean-code/code/duplication/extraneous"
                             and found.get("context") == "Widgets" and found.get("findings") == 10
                             and found.get("writes") is True and "clean-code/code/duplication/extraneous" in listed_text
                             and untouched, (listed, listed_text[-300:])))
        epic = read_or_empty(os.path.join(root, "product/epics/cleanup/epic.md"))
        expectations.append(("cleanup: `--write` drafts one task under the cleanup epic — `kind: task`, `status: draft`, "
                             "the class it cleans, `closes:` every open row of the class and no other, the rows' words "
                             "and the instruction line that says a thing lives once",
                             "1 cleanup task(s) drafted" in written and "kind: task" in front
                             and "status: draft" in front and "context: Widgets" in front
                             and "cleans: clean-code/code/duplication/extraneous" in front and named == expected
                             and "the page 1 repeats a helper" in task and "lives once" in task
                             and "Run the build" not in task and "metric:" in epic and "domain_contact:" in epic,
                             (written[-300:], task[:900])))
        expectations.append(("cleanup: the task says each row is where it was seen, found in today's code by the plan; "
                             "a row no longer there is closed as fixed, a row whose fix an actor would see is left open "
                             "for a story; earlier tests stay as they are for a class outside the tests",
                             "`STORY-11#1` seen at src/main/Page1.java:1" in task and "## Rows already fixed" in task
                             and "## Rows left open" in task and "a journal word" in task
                             and "a test that existed before it stays as it is" in task
                             and "duplicate test function" not in task, task[-1600:]))
        committed = subprocess.run(["git", "status", "--porcelain", "--", "product/epics/cleanup"], cwd=root,
                                   capture_output=True, text=True).stdout
        expectations.append(("cleanup: a second write drafts none — one cleanup task per class and context — and the "
                             "draft is committed at once",
                             "0 cleanup task(s) drafted" in again and committed == ""
                             and not os.path.exists(os.path.join(root, "product/epics/cleanup/CLEANUP-2")),
                             (again[-300:], committed)))
        checked = subprocess.run([sys.executable, args.gate, "--check-backlog", "--story", "CLEANUP-1"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations.append(("cleanup: the drafted task passes the backlog check — epic complete, context on the map, "
                             "the rows it closes there and open",
                             checked.returncode == 0 and "1 story(ies) checked" in checked.stdout,
                             checked.stdout.strip()[-600:]))
        # released, it still stands: more findings of the class draft no second task; delivered, it stops nothing
        write_file(root, cleanup_task, task.replace("status: draft", "status: approved"))
        with open(os.path.join(root, "product/epics/sample/STORY-11/findings.md"), "a", encoding="utf-8") as handle:
            handle.write(finding_row(9) + finding_row(10) + "".join(finding_row(n) for n in range(11, 20)))
        released = cli_text(root, "--lessons", "--write")
        write_file(root, cleanup_task, task.replace("status: draft", "status: delivered\ndelivered: 2026-11-20T10:00:00Z"))
        after = cli_text(root, "--lessons", "--write")
        second = read_or_empty(os.path.join(root, "product/epics/cleanup/CLEANUP-2/story.md"))
        expectations.append(("cleanup: a released cleanup task stops another for its class and context; once it is "
                             "delivered, the rows still open make the next one, under the next free id",
                             "0 cleanup task(s) drafted" in released and "1 cleanup task(s) drafted" in after
                             and "id: CLEANUP-2" in second and "STORY-11#9" in second,
                             (released[-200:], after[-200:])))
    for root in throwaway():
        # a class in the tests: the task allows a helper moved and a duplicate dropped, every assertion kept
        cleanup_project(root, spread(10, "test | duplication | extraneous"))
        cli_text(root, "--lessons", "--write")
        task = read_or_empty(os.path.join(root, cleanup_task))
        expectations.append(("cleanup: a task of a class in the tests allows a helper or a sample moved into the test "
                             "support and a duplicate test function deleted, every assertion kept",
                             "cleans: clean-code/test/duplication/extraneous" in task
                             and "test support module" in task and "deleting a duplicate test function" in task
                             and "as long as every assertion is kept" in task
                             and "a test that existed before it stays as it is" not in task, task[-1600:]))
    for root in throwaway():
        # three classes over the bound, room for two: the largest two first; a row a standing task names is no row
        rows = [a + b + c for a, b, c in zip(spread(12), spread(11, "code | naming | incorrect", start=10),
                                             spread(11, "code | dead-code | extraneous", start=20))]
        task = TASK.replace("STORY-1", "TASK-7").replace("STORY-0#1", "STORY-11#20")
        cleanup_project(root, rows, "cleanup.open: 2\n",
                        extra=(("product/epics/sample/TASK-7/story.md", task),))
        listed = cli_json(root, "--lessons", "--cleanup")
        written = cli_text(root, "--lessons", "--write")
        keys = [(c["key"], c["findings"], c["writes"]) for c in listed.get("candidates", [])]
        expectations.append(("cleanup: at most `cleanup.open` drafts at a time, the largest first; the rest wait, "
                             "counted — and a row another task closes already is not counted again",
                             keys == [("clean-code/code/duplication/extraneous", 12, True),
                                      ("clean-code/code/naming/incorrect", 11, True),
                                      ("clean-code/code/dead-code/extraneous", 10, False)]
                             and listed.get("wait") == 1 and "2 cleanup task(s) drafted" in written
                             and not os.path.exists(os.path.join(root, "product/epics/cleanup/CLEANUP-3")),
                             (keys, listed.get("wait"), written[-300:])))

    def class_rows(count, kind, first_row, first_page, perspective="clean-code"):
        """<count> open rows of one class over three stories: row numbers from <first_row>, pages from <first_page>."""
        found = [[], [], []]
        for i in range(count):
            n, page = first_row + i // 3, first_page + i // 3
            found[i % 3].append(f"| {n} | {perspective} | src/main/Page{page}.java:{n} | minor | introduced |  | the page "
                                f"{page} has it | defect {n} | fix {n} | open | {kind} |\n")
        return found

    def front_of(path):
        return read_or_empty(path).split("\n---", 1)[0]

    def draft_of(root, n):
        return os.path.join(root, f"product/epics/cleanup/CLEANUP-{n}/story.md")

    for root in throwaway():
        # two classes on the same pages, one apart: the second waits for the first, the third for none; a later
        # draft waits for the latest undelivered task whose rows' files it shares
        rows = [a + b + c for a, b, c in zip(class_rows(12, "code | duplication | extraneous", 1, 1),
                                             class_rows(11, "code | naming | incorrect", 10, 1),
                                             class_rows(10, "code | dead-code | extraneous", 20, 20))]
        cleanup_project(root, rows)
        written = cli_text(root, "--lessons", "--write")
        first, second, third = (front_of(draft_of(root, n)) for n in (1, 2, 3))
        for n in (1, 2, 3):
            write_file(root, f"product/epics/cleanup/CLEANUP-{n}/story.md",
                       read_or_empty(draft_of(root, n)).replace("status: draft", "status: approved"))
        for k, more in enumerate(class_rows(10, "code | comment | extraneous", 30, 3), start=11):
            with open(os.path.join(root, f"product/epics/sample/STORY-{k}/findings.md"), "a", encoding="utf-8") as h:
                h.write("".join(more))
        later = cli_text(root, "--lessons", "--write")
        fourth = front_of(draft_of(root, 4))
        expectations.append(("cleanup: drafts whose rows' files overlap form a chain — the later one `depends_on` the "
                             "latest earlier cleanup task not yet delivered that shares a file; no overlap, no "
                             "dependency",
                             "3 cleanup task(s) drafted" in written and "depends_on: []" in first
                             and "depends_on: [CLEANUP-1]" in second and "depends_on: []" in third
                             and "\tafter CLEANUP-1" in written and "1 cleanup task(s) drafted" in later
                             and "cleans: clean-code/code/comment/extraneous" in fourth
                             and "depends_on: [CLEANUP-2]" in fourth,
                             (written[-500:], second, third, later[-300:], fourth)))

    def lesson_record(root, rid, key, answered, at):
        write_file(root, f"product/decisions/{rid}.md",
                   f"---\nid: {rid}\nkind: lesson\nlesson: finding\nkey: {key}\nstories: 3\n---\n\n# {key}\n\n"
                   f"## Answer\nanswer: {answered}\nby: the-lead\nat: {at}\n")

    for root in throwaway():
        # an open lesson's shell form is the answer verb with the record's id, never a hand edit of the file
        cleanup_project(root, class_rows(10, "code | naming | incorrect", 1, 10))
        write_file(root, "product/decisions/lesson-finding-code-naming.md",
                   "---\nid: lesson-finding-code-naming\nkind: lesson\nlesson: finding\nkey: code/naming\n"
                   "stories: 3\n---\n\n# code/naming\n")
        shown = cli_text(root, "--status")
        expectations.append(("status: an open lesson's shell form is `factory.sh answer <id> <option>`, never "
                             "\"write the answer into …\"",
                             "answer lesson-finding-code-naming <option>" in shown
                             and "write the answer into" not in shown, shown[-800:]))

    for root in throwaway():
        # the lesson of the class itself, never its coarser key; answered `instructions`, the task names the lines
        # that fit its type
        rows = [a + b + c for a, b, c in zip(
            class_rows(11, "code | interface | incorrect", 1, 1, perspective="hexagonal"),
            class_rows(10, "code | naming | incorrect", 10, 20),
            class_rows(10, "code | domain-concept | incorrect", 20, 40, perspective="ddd"))]
        cleanup_project(root, rows)
        with open(os.path.join(root, "AGENTS.md"), "a", encoding="utf-8") as handle:
            handle.write("- Values at a port or a verb carry their own types, never a bare string.\n"
                         "- A domain decision is made by the domain object that holds its data.\n")
        lesson_record(root, "lesson-finding-hexagonal-code-interface-incorrect", "hexagonal/code/interface/incorrect",
                      "instructions — a line of the agent instructions", "2026-11-10T10:00:00Z")
        lesson_record(root, "lesson-finding-code-interface", "code/interface",
                      "profile-check — a check", "2026-11-12T10:00:00Z")
        lesson_record(root, "lesson-finding-code-naming", "code/naming", "instructions — a line",
                      "2026-11-12T10:00:00Z")
        lesson_record(root, "lesson-finding-clean-code-code-naming-incorrect", "clean-code/code/naming/incorrect",
                      "never — not this", "2026-11-12T10:00:00Z")
        lesson_record(root, "lesson-finding-ddd-code-domain-concept-incorrect", "ddd/code/domain-concept/incorrect",
                      "instructions — a line", "2026-11-12T10:00:00Z")
        cli_text(root, "--lessons", "--write")
        drafts = [read_or_empty(draft_of(root, n)) for n in (1, 2, 3)]
        tasks = {d.split("cleans: ", 1)[-1].split("\n", 1)[0]: d for d in drafts}
        interface = tasks.get("hexagonal/code/interface/incorrect", "")
        naming = tasks.get("clean-code/code/naming/incorrect", "")
        concept = tasks.get("ddd/code/domain-concept/incorrect", "")
        expectations.append(("cleanup: the task names the lesson of its class itself, never one of a coarser key, and "
                             "where it was answered `instructions` the project's AGENTS.md lines that fit the class's "
                             "type; no lesson of the class, none named",
                             "lesson-finding-hexagonal-code-interface-incorrect" in interface
                             and "lesson-finding-code-interface`" not in interface
                             and "Values at a port or a verb carry their own types" in interface
                             and "lives once" not in interface and "A domain decision" not in interface
                             and "lesson-finding-code-naming" not in naming
                             and "No lesson placed a rule for this class" in naming
                             and "lesson-finding-ddd-code-domain-concept-incorrect" in concept
                             and "A domain decision is made by the domain object" in concept
                             and "Values at a port" not in concept,
                             (interface[:1400], naming[:1200], concept[:1400])))
    for root in throwaway():
        # answered `instructions`, but no line of AGENTS.md fits the type: the task says so
        cleanup_project(root, class_rows(10, "code | naming | incorrect", 1, 1))
        lesson_record(root, "lesson-finding-clean-code-code-naming-incorrect", "clean-code/code/naming/incorrect",
                      "instructions — a line", "2026-11-12T10:00:00Z")
        cli_text(root, "--lessons", "--write")
        task = read_or_empty(os.path.join(root, cleanup_task))
        expectations.append(("cleanup: a class whose lesson was answered `instructions` and no AGENTS.md line fits its "
                             "type names the lesson and says no line says it yet",
                             "lesson-finding-clean-code-code-naming-incorrect" in task
                             and "No line of the project's AGENTS.md says this yet" in task
                             and "From the project's AGENTS.md" not in task, task[:1400]))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            lesson_failures.append(name)
    failures += [(name, [], "") for name in lesson_failures]

    # --- the change check: the same checks outside a story, and the commit checks what it commits
    print()
    change_failures = []
    expectations = []
    for root in throwaway():
        change_project(root, "compile: true\n")
        code, output = run_change(args.gate, root)
        verdicts = checks_by_verdict(output)
        expectations.append(("change: without `required:` nothing is mandatory, and what it skipped is named",
                             code == 0 and "test" in verdicts["skip"] and "nothing is mandatory" in output,
                             output.strip().splitlines()[-3:]))
    for root in throwaway():
        change_project(root, "compile: true\ntest: sh suite.sh\nrequired: compile test architecture\n")
        code, output = run_change(args.gate, root)
        expectations.append(("change: a required check the profile does not declare fails",
                             code == 1 and "architecture" in checks_by_verdict(output)["fail"]
                             and "`architecture` is required" in output, output.strip().splitlines()[-3:]))
    for root in throwaway():
        change_project(root, "compile: true\ntest: sh suite.sh\nrequired: compile test\n", state="empty")
        write_file(root, *delivered_journal("STORY-0", "test"))
        code, output = run_change(args.gate, root)
        expectations.append(("change: a required test command that ran no test fails, though it exited 0, once a "
                             "delivered story has run a test of it",
                             code == 1 and "no report written by this run shows an executed test" in output,
                             output.strip().splitlines()[-3:]))
    for root in throwaway():
        change_project(root, "compile: true\ntest: sh suite.sh\nrequired: compile test\n", state="empty")
        code, output = run_change(args.gate, root)
        expectations.append(("change: in a project before its first test the required test command that ran none "
                             "passes the commit — the first commit of a new project is green",
                             code == 0 and "no test of this level yet" in output, output.strip().splitlines()[-3:]))
    for root in throwaway():
        change_project(root, "compile: true\ntest: sh suite.sh\nrequired: compile test\n")
        write_file(root, *delivered_journal("STORY-0", "e2eTest"))     # the end-user level has had a test
        code, output = run_change(args.gate, root)
        expectations.append(("change: a required suite that ran and passed passes",
                             code == 0 and "ran 1 case(s), none failed" in output, output.strip().splitlines()[-3:]))
        # an end-user suite that needs a running system runs nothing here; it is not required
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("e2eTest: sh runner.sh src/test-pages/java\n")
        code, output = run_change(args.gate, root)
        expectations.append(("change: a test command that is not required and ran nothing is named, not failed",
                             code == 0 and "(e2eTest) exited 0, but no report" in output
                             and "e2eTest" not in output.split("gate:pass policy")[1].split("\n")[0],
                             output.strip().splitlines()[-4:]))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("format: false\n")
        code, output = run_change(args.gate, root)
        expectations.append(("change: with a policy, a red optional check is reported and does not decide",
                             code == 0 and "optional (not in `required:`), so it does not decide" in output,
                             output.strip().splitlines()[-4:]))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("required: compile test e2eTest format\n")
        code, output = run_change(args.gate, root)
        expectations.append(("change: `required:` binds each test command by its own key",
                             code == 1 and "(e2eTest) exited 0, but no report" in output
                             and "format" in checks_by_verdict(output)["fail"]
                             and "ran 1 case(s)" in output, output.strip().splitlines()[-4:]))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("required: compile test\n")
        code, output = run_change(args.gate, root, "--checks", "compile")
        expectations.append(("change: a narrowed scope names a required check it left out, never passes it",
                             code == 0 and "test" in checks_by_verdict(output)["skip"]
                             and "a later scope (CI) has to run it" in output, output.strip().splitlines()[-3:]))
    for root in throwaway():
        change_project(root, "compile: true\ntest: sh suite.sh\nrequired: compile test\n", repository=True)
        # staged: broken; working tree: the fix, not staged
        write_file(root, "src/state", "broken\n")
        subprocess.run(["git", "add", "src/state"], cwd=root, capture_output=True)
        write_file(root, "src/state", "fixed\n")
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: a failing staged version with an unstaged fix beside it is refused",
                             code == 1 and "modified, not staged: src/state" in output
                             and "ran 1 case" not in output, output.strip().splitlines()[-4:]))
        code, output = run_change(args.gate, root)
        expectations.append(("change: the same tree checked as a working tree passes — the index is what differs",
                             code == 0, output.strip().splitlines()[-2:]))
        write_file(root, "src/state", "broken\n")
        write_file(root, "src/extra.txt", "not staged\n")
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: an untracked file is drift too — the commit would not contain it",
                             code == 1 and "untracked: src/extra.txt" in output, output.strip().splitlines()[-4:]))
        os.remove(os.path.join(root, "src", "extra.txt"))
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: a staged version that fails is refused, with the working tree matching it",
                             code == 1 and "index tree" in output and "failed" in output,
                             output.strip().splitlines()[-3:]))
        state_before = open(os.path.join(root, "src", "state"), encoding="utf-8").read()
        expectations.append(("change: checking leaves the user's files as they were",
                             state_before == "broken\n", state_before))
        # a running factory writes its protocol beside a person's commit: no drift of the commit's
        write_file(root, "src/state", "fixed\n")
        subprocess.run(["git", "add", "src/state"], cwd=root, capture_output=True)
        write_file(root, ".dca-factory/evidence/STORY-9/journal.tsv", "2026-10-15T08:00:00Z\tstage\tbuild\tseq=1\n")
        write_file(root, ".dca-factory/runs/STORY-9/build.md", "# Build\n")
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: what the pipeline writes itself (`.dca-factory/`) is no drift — a running "
                             "factory refuses no person's commit",
                             code == 0 and "untracked: .dca-factory" not in output
                             and "the pipeline writes itself left out" in output, output.strip().splitlines()[-4:]))
    for root in throwaway():
        # a commit of the backlog alone changes no code: it runs what `checks.backlog` names, nothing without it
        change_project(root, "compile: false\ntest: sh suite.sh\ne2eTest: false\nrequired: compile test e2eTest\n",
                       state="broken", repository=True)
        write_file(root, "product/epics/epic-a/story-a/story.md", "---\nid: story-a\nstatus: draft\n---\n")
        write_file(root, ".dca-factory/evidence/story-a/journal.tsv", "2026-10-24T08:00:00Z\tbacklog\tstart\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        verdicts = checks_by_verdict(output)
        expectations.append(("change: a commit of the backlog alone runs no check without `checks.backlog`, and "
                             "names the required ones as left to CI",
                             code == 0 and "only the backlog and the pipeline's own files (2 path(s))" in output
                             and "runs no check" in output and "compile" in verdicts["skip"]
                             and "test" in verdicts["skip"] and "ran 1 case" not in output,
                             output.strip().splitlines()[-5:]))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("checks.backlog: test\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: the profile is code — a commit that stages it with the backlog runs every check",
                             code == 1 and "only the backlog" not in output and "compile" in checks_by_verdict(output)["fail"],
                             output.strip().splitlines()[-4:]))
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "profile", "--no-verify"],
                       cwd=root, capture_output=True)
        write_file(root, "product/epics/epic-a/story-a/story.md", "---\nid: story-a\nstatus: approved\n---\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        verdicts = checks_by_verdict(output)
        expectations.append(("change: `checks.backlog: test` runs the `test:` command alone on a backlog commit",
                             code == 1 and "runs test" in output and "1 failing case(s)" in output
                             and "compile" in verdicts["skip"] and "e2eTest" in verdicts["skip"],
                             output.strip().splitlines()[-5:]))
        code, output = run_change(args.gate, root, "--staged", "--checks", "compile")
        expectations.append(("change: an explicit `--checks` scope wins over `checks.backlog`",
                             code == 1 and "only the backlog" not in output
                             and "compile" in checks_by_verdict(output)["fail"] and "failing case" not in output,
                             output.strip().splitlines()[-4:]))
        write_file(root, "src/state", "fixed\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: a commit of the backlog with code beside it runs every check",
                             code == 1 and "only the backlog" not in output and "compile" in checks_by_verdict(output)["fail"],
                             output.strip().splitlines()[-4:]))
        subprocess.run(["git", "reset", "-q", "src/state"], cwd=root, capture_output=True)
        write_file(root, "src/state", "broken\n")
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("checks.backlog: test smoke\n")
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "profile", "--no-verify"],
                       cwd=root, capture_output=True)
        write_file(root, "product/epics/epic-a/story-a/story.md", "---\nid: story-a\nstatus: draft\n---\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: `checks.backlog` naming no check and no test command fails the policy",
                             code == 1 and "`checks.backlog:` names smoke" in output, output.strip().splitlines()[-5:]))
    for root in throwaway():
        # an update of the installed pipeline changes nothing the project builds: no project check runs over it
        change_project(root, "compile: false\ntest: sh suite.sh\nrequired: compile test\n", state="broken",
                       repository=True)
        write_file(root, ".agents/factory/factory-cli.py", "# a newer copy\n")
        write_file(root, ".claude/skills/factory-run/SKILL.md", "---\nname: factory-run\n---\n")
        write_file(root, ".githooks/pre-commit", "#!/bin/sh\n# a newer copy\n")
        write_file(root, ".dca-factory/evidence/story-a/journal.tsv", "2026-11-01T08:00:00Z\tbacklog\tstart\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: a commit of the installed pipeline alone runs no project check",
                             code == 0 and "only the installed pipeline and its skill copies (4 path(s))" in output
                             and "compile" not in checks_by_verdict(output)["fail"] and "ran 1 case" not in output,
                             output.strip().splitlines()[-4:]))
        write_file(root, "product/epics/epic-a/story-a/story.md", "---\nid: story-a\nstatus: draft\n---\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: the installed pipeline with the backlog beside it is a backlog commit",
                             code == 0 and "only the backlog and the pipeline's own files" in output
                             and "only the installed pipeline" not in output, output.strip().splitlines()[-4:]))
        write_file(root, "src/state", "fixed\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_change(args.gate, root, "--staged")
        expectations.append(("change: the installed pipeline with code beside it runs every check",
                             code == 1 and "only the installed pipeline" not in output
                             and "compile" in checks_by_verdict(output)["fail"], output.strip().splitlines()[-4:]))
    for root in throwaway():
        # the hook is the same command; `git commit -a` hands it a temporary index
        change_project(root, "compile: true\ntest: sh suite.sh\nrequired: compile test\n", repository=True)
        os.makedirs(os.path.join(root, ".githooks"), exist_ok=True)
        shutil.copy(os.path.join(os.path.dirname(args.gate), "..", "templates", "githooks", "pre-commit"),
                    os.path.join(root, ".githooks", "pre-commit"))
        os.chmod(os.path.join(root, ".githooks", "pre-commit"), 0o755)
        shutil.copy(os.path.join(os.path.dirname(args.gate), "..", "templates", "githooks", "reference-transaction"),
                    os.path.join(root, ".githooks", "reference-transaction"))
        os.chmod(os.path.join(root, ".githooks", "reference-transaction"), 0o755)
        copy_scripts(args.gate, root)
        shutil.copy(args.runner, os.path.join(root, ".agents", "factory", "factory.sh"))   # the hook calls `check`
        subprocess.run(["git", "config", "core.hooksPath", ".githooks"], cwd=root, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)      # a project commits both
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "gate",
                        "--no-verify"], cwd=root, capture_output=True)
        environment = dict(os.environ, FACTORY_PYTHON=shell_path(sys.executable))
        commit = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam"]
        write_file(root, "src/state", "broken\n")
        refused = subprocess.run(commit + ["broken"], cwd=root, capture_output=True, text=True, env=environment)
        write_file(root, "src/state", "fixed, and changed\n")
        accepted = subprocess.run(commit + ["fixed"], cwd=root, capture_output=True, text=True, env=environment)
        log = subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.split()
        expectations.append(("change: the commit hook refuses `git commit -a` of a failing version",
                             refused.returncode != 0 and "commit refused" in refused.stderr
                             and "1 failing case(s)" in refused.stderr and "not staged" not in refused.stderr,
                             (refused.stdout + refused.stderr).strip().splitlines()[-3:]))
        expectations.append(("change: the commit hook lets `git commit -a` of a passing version through",
                             accepted.returncode == 0 and log[:1] == ["fixed"] and "broken" not in log
                             and "ran 1 case(s)" in accepted.stderr,
                             f"log {log}; {(accepted.stdout + accepted.stderr).strip().splitlines()[-3:]}"))
        lock = os.path.join(root, ".dca-factory", "integrate.lock")
        expectations.append(("change: the main line's lock a commit held is given back as its ref update ends",
                             accepted.returncode == 0 and refused.returncode != 0 and not os.path.exists(lock),
                             os.listdir(lock) if os.path.isdir(lock) else "no lock"))
        # a commit aborted after its pre-commit hook took the lock — here by its commit-msg hook — leaves no lock a
        # writer has to wait for: its git process is gone, so the next writer takes it over at once
        write_file(root, ".githooks/commit-msg", "#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(root, ".githooks", "commit-msg"), 0o755)
        write_file(root, "src/state", "fixed, and changed again\n")
        aborted = subprocess.run(commit + ["aborted"], cwd=root, capture_output=True, text=True, env=environment)
        taken = subprocess.run([sys.executable, "-c",
                                "import sys; sys.path.insert(0, sys.argv[1]);"
                                "from dca_factory.delivery.adapter.outgoing.git.main_line_lock import MainLineLockFolder;"
                                "lock = MainLineLockFolder(sys.argv[2], 'a factory writer', 0);"
                                "lock.take(); lock.drop(); print('taken')",
                                os.path.dirname(args.gate), lock], capture_output=True, text=True)
        expectations.append(("change: the lock of an aborted commit is free for the next writer at once",
                             aborted.returncode != 0 and taken.stdout.strip() == "taken" and not os.path.exists(lock),
                             (taken.stdout + taken.stderr).strip().splitlines()[-3:]))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            change_failures.append(name)
    failures += [(name, [], "") for name in change_failures]

    # --- parity: every implementation proves every mandatory scenario, from its own reports -------
    print()
    parity_failures = []
    for root in throwaway():
        reports = {
            "complete": ("one/TEST-x.xml", junit(("The reader sees the thing", "passed"),
                                                 ("An empty list shows v1.0 of nothing", "passed"),
                                                 ("The thing shows inside a frame", "skipped"))),
            "trx": ("two/results.trx", trx(("The reader sees the thing", "Passed"),
                                           ("An empty list shows v1.0 of nothing", "Passed"))),
            "skipping": ("three/TEST-x.xml", junit(("The reader sees the thing", "passed"),
                                                   ("An empty list shows v1.0 of nothing", "skipped"))),
            "missing": ("four/TEST-x.xml", junit(("The reader sees the thing", "passed"))),
            "failing": ("five/TEST-x.xml", junit(("The reader sees the thing", "failed"),
                                                 ("An empty list shows v1.0 of nothing", "passed"))),
            "unbound": ("six/TEST-x.xml", junit(("showsTheThing", "passed"))),
        }
        config = "scenarios: contract/scenarios.md\n"
        os.makedirs(os.path.join(root, "contract"))
        write_file(root, "contract/scenarios.md", SCENARIOS)
        for name, (path, body) in reports.items():
            os.makedirs(os.path.join(root, os.path.dirname(path)), exist_ok=True)
            write_file(root, path, body)
            config += f"implementation.{name}: {os.path.dirname(path)}/**/*.{path.rsplit('.', 1)[1]}\n"
        config += "implementation.absent: seven/**/*.xml\n"
        write_file(root, "parity.conf", config)
        completed = subprocess.run([sys.executable, args.gate, "--parity", "parity.conf"], cwd=root,
                                   capture_output=True, text=True, encoding="utf-8", errors="replace")
        output = completed.stdout + completed.stderr
        verdicts = checks_by_verdict(output)
        expectations = [
            ("parity: an implementation that proves every mandatory scenario passes; a bound one may skip",
             "complete" in verdicts["pass"] and "not proven here" in output and "scenario.thing.embedded" in output,
             [l for l in output.splitlines() if "complete" in l]),
            ("parity: a TRX report binds by its test name, dots and all",
             "trx" in verdicts["pass"], [l for l in output.splitlines() if "trx" in l]),
            ("parity: a skipped mandatory scenario fails, though the suite passed",
             "skipping" in verdicts["fail"] and "scenario.thing.empty skipped" in output,
             [l for l in output.splitlines() if "skipping" in l]),
            ("parity: a mandatory scenario missing from the reports fails",
             "missing" in verdicts["fail"] and "scenario.thing.empty missing" in output,
             [l for l in output.splitlines() if "missing" in l]),
            ("parity: a failing scenario fails its implementation, not the other ones",
             "failing" in verdicts["fail"] and "scenario.thing.shown failed" in output,
             [l for l in output.splitlines() if "failing" in l]),
            ("parity: reports that name no scenario at all mean the binding is gone",
             "unbound" in verdicts["fail"] and "binding" in output, [l for l in output.splitlines() if "unbound" in l]),
            ("parity: an implementation without reports fails and says to run its suite",
             "absent" in verdicts["fail"] and "run its suite first" in output,
             [l for l in output.splitlines() if "absent" in l]),
            ("parity: the verdict names the contract's digest, and one failure fails the whole check",
             completed.returncode == 1 and "sha256" in output, output.strip().splitlines()[-1:]),
        ]
    for root in throwaway():
        os.makedirs(os.path.join(root, "one"))
        write_file(root, "scenarios.md", SCENARIOS + "\n## scenario.thing.untitled\n**Title:** Bold is not the line\n")
        write_file(root, "one/TEST-x.xml", junit(("The reader sees the thing", "passed"),
                                                 ("An empty list shows v1.0 of nothing", "passed")))
        write_file(root, "parity.conf", "scenarios: scenarios.md\nimplementation.one: one/**/*.xml\n")
        completed = subprocess.run([sys.executable, args.gate, "--parity", "parity.conf"], cwd=root,
                                   capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations.append(("parity: a scenario without its `Title:` line fails the contract, not left out",
                             completed.returncode == 1 and "gate:fail contract" in completed.stdout
                             and "scenario.thing.untitled" in completed.stdout, completed.stdout.strip()[-300:]))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            parity_failures.append(name)
    failures += [(name, [], "") for name in parity_failures]

    # --- the red proof is about one version of a test ------------------------------------------------
    print()
    proof_failures, expectations = [], []
    for root in throwaway():
        build_project(root)
        run_gate(args.gate, root, "test")
        ledger = open(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".tests-red"), encoding="utf-8").read()
        expectations.append(("red-proof: the test gate records each red test with its file's digest",
                             ledger.count("\t") == 2, ledger.strip()))
        os.makedirs(os.path.join(root, "green"), exist_ok=True)
        for selector in both_green:
            with open(os.path.join(root, "green", re.sub(r"[./#]", "", selector)), "w") as handle:
                handle.write("")
        code, output = run_gate(args.gate, root, "build")
        expectations.append(("red-proof: the build gate passes a test that is the version seen failing",
                             "red-proof" in checks_by_verdict(output)["pass"], [l for l in output.splitlines() if "red-proof" in l]))
        page_test = os.path.join(root, "src", "test-pages", "java", "com", "example", "WidgetPageTest.java")
        with open(page_test, "w", encoding="utf-8") as handle:
            handle.write("class WidgetPageTest { void showsTheThing() { /* the assertion went */ } }\n")
        code, output = run_gate(args.gate, root, "build")
        expectations.append(("red-proof: a test changed after it was seen failing fails the build gate",
                             code == 1 and "red-proof" in checks_by_verdict(output)["fail"]
                             and "WidgetPageTest.java" in output, [l for l in output.splitlines() if "red-proof" in l]))
        os.makedirs(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions"), exist_ok=True)
        with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"), "w", encoding="utf-8") as handle:
            handle.write(CONFLICT + ANSWER)
        with open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"), "a", encoding="utf-8") as handle:
            handle.write("\nDecision STORY-1-01 answered b: the expectation of shows-the-thing changed.\n")
        code, output = run_gate(args.gate, root, "build")
        expectations.append(("red-proof: the same change passes on an answered decision of the test stage",
                             "red-proof" in checks_by_verdict(output)["pass"], [l for l in output.splitlines() if "red-proof" in l]))
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green)
        code, output = run_gate(args.gate, root, "build")
        expectations.append(("red-proof: a red record without digests (an older gate) is skipped and named",
                             code == 0 and "red-proof" in checks_by_verdict(output)["skip"],
                             [l for l in output.splitlines() if "red-proof" in l]))
    # WP-151 A: tidy may rework the story's tests; its gate runs each moved one on the tree the test stage left, with
    # the working tree's tests laid over it, and the moved test carries the proof only where it is red there.
    page_rel = "src/test-pages/java/com/example/WidgetPageTest.java"
    compile_stub = ("if grep -rq renamedCall src/test-pages && ! grep -rq renamedCall src/main; then "
                    "echo 'cannot find symbol: renamedCall'; exit 1; fi\n")

    def tidy_fixture(root, red_tree=True, timeouts=()):
        build_project(root, profile=PROFILE.replace("compile: true", "compile: sh compile.sh"), timeouts=timeouts)
        write_file(root, "compile.sh", compile_stub)
        if red_tree:
            subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        run_gate(args.gate, root, "test")
        for selector in both_green:
            write_file(root, "green/" + re.sub(r"[./#]", "", selector), "")
        return os.path.join(root, ".dca-factory", "evidence", "STORY-1")

    def page_test(root, body):
        write_file(root, page_rel, "class WidgetPageTest { @DisplayName(\"Shows the thing\") void showsTheThing() { "
                                   + body + " } }\n")

    for root in throwaway():
        evidence = tidy_fixture(root)
        expectations.append(("red-reproof: the test gate's pass records the tree it saw red",
                             os.path.isfile(os.path.join(evidence, "red-tree")), sorted(os.listdir(evidence))))
        ledger = open(os.path.join(evidence, ".tests-red"), encoding="utf-8").read()
        page_test(root, "page.thing();")
        write_file(root, "src/test-pages/java/com/example/support/WidgetPage.java", "class WidgetPage {}\n")
        code, output = run_gate(args.gate, root, "tidy")
        journal = open(live_journal(os.path.join(evidence, "journal.tsv")), encoding="utf-8").read()
        expectations.append(("red-reproof: a test tidy moved is red again on the red tree, its digest taken, the journal "
                             "names it",
                             code == 0 and "red-reproof" in checks_by_verdict(output)["pass"]
                             and open(os.path.join(evidence, ".tests-red"), encoding="utf-8").read() != ledger
                             and "red-reproved\tcom.example.WidgetPageTest#showsTheThing\tby=tidy" in journal,
                             [l for l in output.splitlines() if "red-" in l]))
        code, output = run_gate(args.gate, root, "tidy")
        expectations.append(("red-reproof: the re-proved version is the one the red proof holds afterwards",
                             code == 0 and "red-proof" in checks_by_verdict(output)["pass"]
                             and "red-reproof" not in checks_by_verdict(output)["pass"],
                             [l for l in output.splitlines() if "red-" in l]))
    for root in throwaway():
        tidy_fixture(root)
        page_test(root, "/* ASSERTS_NOTHING */")
        code, output = run_gate(args.gate, root, "tidy")
        expectations.append(("red-reproof: a move that leaves the test green on the red tree is refused",
                             code == 1 and "red-reproof" in checks_by_verdict(output)["fail"]
                             and "green on the tree the test stage left" in output,
                             [l for l in output.splitlines() if "red-" in l]))
    for root in throwaway():
        tidy_fixture(root)
        page_test(root, "thing.renamedCall();")
        write_file(root, "src/main/Thing.java", "class Thing { void renamedCall() {} }\n")
        code, output = run_gate(args.gate, root, "tidy")
        expectations.append(("red-reproof: a test that calls production code tidy renamed does not compile on the red "
                             "tree and is refused",
                             code == 1 and "red-reproof" in checks_by_verdict(output)["fail"]
                             and "do not compile" in output and "renamedCall" in output,
                             [l for l in output.splitlines() if "red-" in l or "renamedCall" in l]))
    for root in throwaway():
        tidy_fixture(root, timeouts=("com.example.WidgetPageTest#showsTheThing",))   # in the red tree as well
        page_test(root, "page.thing();")
        code, output = run_gate(args.gate, root, "tidy")
        expectations.append(("red-reproof: red on the red tree only on a timeout is refused",
                             code == 1 and "red-reproof" in checks_by_verdict(output)["fail"] and "timeout" in output,
                             [l for l in output.splitlines() if "red-" in l]))
    for root in throwaway():
        tidy_fixture(root, red_tree=False)
        page_test(root, "page.thing();")
        code, output = run_gate(args.gate, root, "tidy")
        expectations.append(("red-reproof: without a red tree (an older story, outside git) a moved test fails the red "
                             "proof as before",
                             code == 1 and "red-proof" in checks_by_verdict(output)["fail"]
                             and "red-reproof" not in checks_by_verdict(output)["pass"],
                             [l for l in output.splitlines() if "red-" in l]))
    # WP-79 C10: the plan's criteria lines come with the keys; the stage gives the levels.
    for root in throwaway():
        build_project(root)
        done = subprocess.run([sys.executable, args.cli, "--plan-skeleton", "STORY-1"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        plan = os.path.join(root, ".dca-factory", "runs", "STORY-1", "plan.md")
        text = open(plan, encoding="utf-8").read() if os.path.isfile(plan) else ""
        expectations.append(("plan skeleton: the file's headings and one line per criterion key, no criterion text",
                             done.returncode == 0 and "- shows-the-thing  →  level: " in text
                             and "- shows-nothing-when-empty  →  level: " in text and "The reader sees the thing" not in text
                             and "## Files" in text and "## Glossary proposals" in text,
                             f"exit {done.returncode}; {(done.stdout + done.stderr).strip()[:160]}; {text!r}"))
        with open(plan, "w", encoding="utf-8") as handle:
            handle.write(text.replace("- shows-nothing-when-empty  →  level: ",
                                      "- shows-nothing-when-empty  →  level: browser-only (the Then is a layout)"))
        again = subprocess.run([sys.executable, args.cli, "--plan-skeleton", "STORY-1"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations.append(("plan skeleton: an existing plan is left as it is",
                             again.returncode == 0 and "left as it is" in again.stdout
                             and "browser-only" in open(plan, encoding="utf-8").read(),
                             f"exit {again.returncode}; {again.stdout.strip()[:120]}"))
    # 0.57.0: the test stage's skeleton carries one `gate:invariants` row per rule the plan names; the stage fills in
    # the tests only, so format, numbering and a forgotten rule cannot be refused.
    for root in throwaway():
        build_project(root, tests=None, extra_sources=PLAN_AND_TEST + (
            (".dca-factory/evidence/STORY-1/changed-test.txt", "added\tsrc/test/java/com/example/WidgetNameTest.java\n"),))
        tests_md = os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md")
        done = subprocess.run([sys.executable, args.cli, "--files-skeleton", "STORY-1", "test"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        text = open(tests_md, encoding="utf-8").read() if os.path.isfile(tests_md) else ""
        again = subprocess.run([sys.executable, args.cli, "--files-skeleton", "STORY-1", "test"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        text_again = open(tests_md, encoding="utf-8").read() if os.path.isfile(tests_md) else ""
        expectations.append(("invariants skeleton: --files-skeleton test writes one empty row per plan rule under "
                             "`## Invariants`, the `;` inside backticks kept in one rule, and adds none a second time",
                             done.returncode == 0 and "<!-- gate:invariants -->" in text
                             and "| Widget | 1 | name required (null refused) | |" in text
                             and "| Widget | 2 | name trimmed (`a; b` stays one rule) | |" in text
                             and "| Widget | 3 | 1 to 40 characters | |" in text and "| Widget | 4 |" not in text
                             and text_again == text,
                             f"exit {done.returncode}; {done.stdout.strip()[-160:]}; {text[-400:]!r}"))
    # WP-79 A4: the hand-over's file list is the pipeline's to write, from the record the gate reads.
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green, extra_sources=(
            (".dca-factory/evidence/STORY-1/changed-build.txt",
             "added\tsrc/main/Thing.java\nmodified\tsrc/main/Other.java\n"),))
        build_md = os.path.join(root, ".dca-factory", "runs", "STORY-1", "build.md")

        def skeleton(stage):
            done = subprocess.run([sys.executable, args.cli, "--files-skeleton", "STORY-1", stage], cwd=root,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")
            return done.returncode, done.stdout + done.stderr
        code, out = skeleton("build")
        text = open(build_md, encoding="utf-8").read() if os.path.isfile(build_md) else ""
        expectations.append(("files skeleton: a missing build.md is created with every changed file as a row",
                             code == 0 and "## Changed" in text and "| `src/main/Thing.java` | |" in text
                             and "| `src/main/Other.java` | |" in text and "## Deviations from the plan" in text
                             and "## Criteria" not in text and "## Checks" not in text,
                             f"exit {code}; {out.strip()[:160]}; {text[:200]!r}"))
        gate_code, gate_out = run_gate(args.gate, root, "build")
        expectations.append(("files skeleton: the build gate's files-listed passes on the skeleton's list",
                             "files-listed" in checks_by_verdict(gate_out)["pass"],
                             [l for l in gate_out.splitlines() if "files-listed" in l]))
        with open(build_md, "w", encoding="utf-8") as handle:
            handle.write("# Build — STORY-1\n\n## Changed\n| File | Why |\n|---|---|\n| `src/main/Thing.java` | the new thing |\n\n"
                         "## Criteria\n- shows-the-thing: met\n")
        code, out = skeleton("build")
        text = open(build_md, encoding="utf-8").read()
        expectations.append(("files skeleton: a build.md the stage wrote first gains only the missing row and keeps its own",
                             code == 0 and "| `src/main/Thing.java` | the new thing |" in text
                             and text.count("Thing.java") == 1 and "| `src/main/Other.java` | |" in text
                             and text.index("Other.java") < text.index("## Criteria"),
                             f"exit {code}; {out.strip()[:160]}; {text!r}"))
        code, out = skeleton("build")
        expectations.append(("files skeleton: a second run adds nothing",
                             code == 0 and "nothing added" in out and open(build_md, encoding="utf-8").read() == text,
                             f"exit {code}; {out.strip()[:160]}"))
    # Inside a shared builder's window there is no record yet: the tree against the story's base, minus
    # what the earlier hand-overs list — the union the gate checks.
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green)
        env = dict(os.environ, GIT_AUTHOR_NAME="f", GIT_AUTHOR_EMAIL="f@x", GIT_COMMITTER_NAME="f",
                   GIT_COMMITTER_EMAIL="f@x")
        for command in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "base"]):
            subprocess.run(command, cwd=root, capture_output=True, env=env)
        subprocess.run([sys.executable, args.gate, "--record-base", "--story", "STORY-1"], cwd=root, capture_output=True)
        os.makedirs(os.path.join(root, "src", "main"), exist_ok=True)
        for name in ("Thing.java", "Other.java"):
            with open(os.path.join(root, "src", "main", name), "w", encoding="utf-8") as handle:
                handle.write("class X {}\n")
        with open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"), "a", encoding="utf-8") as handle:
            handle.write("- `src/main/Thing.java`\n")
        done = subprocess.run([sys.executable, args.cli, "--files-skeleton", "STORY-1", "build"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        build_md = os.path.join(root, ".dca-factory", "runs", "STORY-1", "build.md")
        text = open(build_md, encoding="utf-8").read() if os.path.isfile(build_md) else ""
        expectations.append(("files skeleton: inside the builder's window the list is the tree against the base, "
                             "minus what tests.md lists",
                             done.returncode == 0 and "| `src/main/Other.java` | |" in text and "Thing.java" not in text
                             and ".dca-factory" not in text,
                             f"exit {done.returncode}; {(done.stdout + done.stderr).strip()[:160]}; {text!r}"))
    # WP-79 A3: the runner's own record of its suite runs, keyed by the tree and signed with its key.
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green)
        keyed = dict(os.environ, FACTORY_SUITES_KEY="fixture-key")
        log = os.path.join(root, "build", "runner-calls.log")
        calls = lambda: len(open(log, encoding="utf-8").read().splitlines()) if os.path.isfile(log) else 0
        record = os.path.join(root, ".dca-factory", "evidence", "STORY-1", "suites.tsv")

        # `compile: true` and `architecture: true` are one invocation, so the second is read from the
        # record inside one gate run; whether the *tests* ran fresh is what the test lines say.
        fresh = lambda out: not any("recorded at" in l for l in out.splitlines() if "tests-green" in l)

        def gate(*extra, env=None):
            done = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "build", *extra],
                                  cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            return done.returncode, done.stdout + done.stderr
        code, output = gate(env=keyed)
        expectations.append(("suites record: a gate without --record-suites writes no record",
                             code == 0 and not os.path.isfile(record) and calls() == 2, f"exit {code}; calls {calls()}"))
        code, output = gate("--record-suites")
        expectations.append(("suites record: --record-suites without the key records nothing and says so",
                             code == 0 and not os.path.isfile(record) and "without FACTORY_SUITES_KEY" in output,
                             f"exit {code}; {[l for l in output.splitlines() if 'suites' in l]}"))
        code, output = gate("--record-suites", env=keyed)
        first = calls()
        expectations.append(("suites record: the runner's gate records its passing runs",
                             code == 0 and os.path.isfile(record) and first == 6 and fresh(output),
                             f"exit {code}; calls {first}; record {os.path.isfile(record)}"))
        code, output = gate("--record-suites", env=keyed)
        expectations.append(("suites record: a second runner gate on the same tree runs no suite and says where the verdict came from",
                             code == 0 and calls() == first and output.count("recorded at") >= 2
                             and "tests-green" in checks_by_verdict(output)["pass"],
                             f"exit {code}; calls {calls()} (was {first}); {[l for l in output.splitlines() if 'recorded at' in l][:3]}"))
        os.makedirs(os.path.join(root, "src", "main"), exist_ok=True)
        with open(os.path.join(root, "src", "main", "Thing.java"), "w", encoding="utf-8") as handle:
            handle.write("class Thing {}\n")
        code, output = gate("--record-suites", env=keyed)
        second = calls()
        expectations.append(("suites record: a tree that differs by one file runs everything again",
                             code == 0 and second == first + 2 and fresh(output),
                             f"exit {code}; calls {second} (was {first})"))
        rows = open(record, encoding="utf-8").read().splitlines() if os.path.isfile(record) else []
        planted = [row.rsplit("\t", 1)[0] + "\t" + "0" * 64 for row in rows]
        os.makedirs(os.path.dirname(record), exist_ok=True)
        with open(record, "w", encoding="utf-8") as handle:
            handle.write("\n".join(planted) + "\n")
        code, output = gate("--record-suites", env=keyed)
        expectations.append(("suites record: a row without the runner's signature is not read",
                             code == 0 and calls() == second + 2 and fresh(output),
                             f"exit {code}; calls {calls()} (was {second})"))
    # A build stage that edited a test and put it back: the file changed within the window (back), the
    # hand-over does not list it, and it is the version the ledger holds — a restoration, not a change.
    for root in throwaway():
        build_project(root)
        run_gate(args.gate, root, "test")
        os.makedirs(os.path.join(root, "green"), exist_ok=True)
        for selector in both_green:
            with open(os.path.join(root, "green", re.sub(r"[./#]", "", selector)), "w") as handle:
                handle.write("")
        page_test = "src/test-pages/java/com/example/WidgetPageTest.java"
        verify = os.path.join(root, ".dca-factory", "evidence", "STORY-1")
        os.makedirs(verify, exist_ok=True)
        with open(os.path.join(verify, "changed-build.txt"), "w", encoding="utf-8") as handle:
            handle.write(f"added\tsrc/main/Thing.java\nmodified\t{page_test}\n")
        with open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "build.md"), "w", encoding="utf-8") as handle:
            handle.write("## Changed\n| File | Why |\n|---|---|\n| `src/main/Thing.java` | new |\n")
        code, output = run_gate(args.gate, root, "build")
        expectations.append(("files-listed: a test put back to the version the test stage saw red is a restoration, "
                             "not an unlisted change",
                             "files-listed" in checks_by_verdict(output)["pass"] and "restored" in output
                             and "WidgetPageTest.java" in output, [l for l in output.splitlines() if "files-listed" in l]))
        with open(os.path.join(root, page_test), "w", encoding="utf-8") as handle:
            handle.write("class WidgetPageTest { void showsTheThing() { /* the assertion went */ } }\n")
        code, output = run_gate(args.gate, root, "build")
        handed = open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "build.md"), encoding="utf-8").read()
        expectations.append(("files-listed: the same test changed to another version is a change — the gate lists "
                             "it in build.md (and the red proof fails)",
                             code == 1 and "files-listed" in checks_by_verdict(output)["pass"]
                             and "red-proof" in checks_by_verdict(output)["fail"] and page_test in handed,
                             [l for l in output.splitlines() if "files-listed" in l or "red-proof" in l]))
    for root in throwaway():
        backlog_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                             (".dca-factory/evidence/STORY-1/journal.tsv",
                                              "t\tstage-start\tplan\ttool=x\nt\tstage-end\tplan\texit=0\n"
                                              "t\tstage-start\ttest\ttool=x\n")))
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: each story shows the stage invocations its journal recorded",
                             "2 stage invocation(s)" in output, [l for l in output.splitlines() if "STORY-1" in l]))
    # A test the judge sent back to the test stage: strengthened after its build met it, so it is green and can
    # never be seen red again. The test gate asks for its break — one change to the code that turns it red.
    page_test = "src/test-pages/java/com/example/WidgetPageTest.java"
    old_page = "class WidgetPageTest { @DisplayName(\"Shows the thing\") void showsTheThing() {} }\n"
    new_page = "class WidgetPageTest { @DisplayName(\"Shows the thing\") void showsTheThing() { /* asserts the word too */ } }\n"
    for _ in one_shard():
        def strengthened(with_break):
            with tmpdir() as root:
                extra = [(page_test, new_page), (".dca-factory/runs/STORY-1/build.md", "## Changed\n"),
                         ("unrelated.txt", "a\n")]
                if with_break:
                    extra.append((".dca-factory/runs/STORY-1/breaks/com.example.WidgetPageTest--showsTheThing.patch",
                                  with_break))
                build_project(root, green=both_green, extra_sources=tuple(extra))
                digest_old = hashlib.sha256(old_page.encode("utf-8")).hexdigest()
                unit = os.path.join(root, "src/test/java/com/example/WidgetUnitTest.java")
                digest_unit = hashlib.sha256(open(unit, "rb").read()).hexdigest()
                write_file(root, ".dca-factory/evidence/STORY-1/.tests-red",
                           f"com.example.WidgetPageTest#showsTheThing\t{digest_old}\n"
                           f"com.example.WidgetUnitTest#showsNothingWhenEmpty\t{digest_unit}\n")
                code, output = run_gate(args.gate, root, "test")
                ledger = open(os.path.join(root, ".dca-factory/evidence/STORY-1/.tests-red"), encoding="utf-8").read()
                return code, output, ledger
        code, output, ledger = strengthened(None)
        expectations.append(("judge sent back: a test changed after its build met it, green without a break, is refused "
                             "at the test gate", code == 1 and "break-proof" in checks_by_verdict(output)["fail"],
                             [l for l in output.splitlines() if "break-proof" in l or "tests-red" in l][:4]))
        old_digest = hashlib.sha256(old_page.encode("utf-8")).hexdigest()
        expectations.append(("judge sent back: a refused break leaves the earlier red proof in the record, so the next run "
                             "can prove the new version instead of a test never seen red",
                             f"com.example.WidgetPageTest#showsTheThing\t{old_digest}" in ledger
                             and "com.example.WidgetUnitTest#showsNothingWhenEmpty" in ledger,
                             ledger.splitlines()))
        code, output, ledger = strengthened(BREAK_THE_THING)
        new_digest = hashlib.sha256(new_page.encode("utf-8")).hexdigest()
        expectations.append(("judge sent back: the same test with a break that turns it red passes, and the red record "
                             "holds its new version", code == 0 and "break-proof" in checks_by_verdict(output)["pass"]
                             and new_digest in ledger,
                             [l for l in output.splitlines() if "break-proof" in l or "tests-red" in l][:4]))
        code, output, ledger = strengthened(BREAK_NOTHING)
        expectations.append(("judge sent back: a break the strengthened test does not notice is refused",
                             code == 1 and "break-proof" in checks_by_verdict(output)["fail"] and "stays green" in output,
                             [l for l in output.splitlines() if "break-proof" in l][:3]))
    for root in throwaway():
        build_project(root)
        back_of = lambda *stage: package_probe(args.gate, "import os\nrun = pkg.Run(pkg.run_options([]), os.getcwd(), "
                                                          f"'.dca-factory/runs')\nprint(run.back_to('STORY-1', *{stage!r}))",
                                               cwd=root)
        def back_to(text):
            write_file(root, ".dca-factory/runs/STORY-1/judge.md", text)
            return back_of()
        write_file(root, ".dca-factory/runs/STORY-1/build.md", "## Criteria\n\n## Back to the test stage\nback: test\n")
        from_build = back_of("build")
        write_file(root, ".dca-factory/runs/STORY-1/build.md", "## Criteria\n")
        none_from_build = back_of("build")
        expectations.append(("back-to: `--stage build` reads build.md — `test` when it says so, else nothing to go back to",
                             from_build == "test" and none_from_build == "", (from_build, none_from_build)))
        answers = (back_to("## Verdict\nverdict: changes-requested\nback: test\n"),
                   back_to("## Verdict\nverdict: changes-requested\n"),
                   back_to("## Verdict\nverdict: changes-requested\nback: `build`\n"))
        expectations.append(("back-to: the judge's `back: test` sends the story to the test stage; without it, the build",
                             answers == ("test", "build", "build"), answers))
    # A shared builder runs its own gates inside its open window, before any changed-files record exists. The
    # gate reads the story's changes against its base tree instead, so the builder sees an unlisted file while
    # it can still list it — not only the runner, afterwards.
    for _ in one_shard():
        def builder_window(listed):
            with tmpdir() as root:
                build_project(root, green=both_green, ledger=both_green)
                write_file(root, ".gitignore", "build/\n")      # test reports, as a real project ignores them
                in_git(root)
                subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
                subprocess.run(["git", "-c", "user.name=v", "-c", "user.email=v@v", "commit", "-qm", "base"], cwd=root,
                               capture_output=True)
                subprocess.run([sys.executable, args.gate, "--record-base", "--story", "STORY-1"], cwd=root, capture_output=True)
                write_file(root, "src/main/Thing.java", "class Thing {}\n")
                write_file(root, "src/main/State.java", "enum State { OPEN }\n")
                write_file(root, ".dca-factory/evidence/STORY-1/journal.tsv",
                           "2026-09-29T14:05:22.000Z\tstage-start\tbuilder\ttool=claude\n")
                rows = "".join(f"| `{p}` | new |\n" for p in listed)
                write_file(root, ".dca-factory/runs/STORY-1/build.md", "## Changed\n| File | Why |\n|---|---|\n" + rows)
                return run_gate(args.gate, root, "build")
        code, output = builder_window(["src/main/Thing.java"])
        expectations.append(("builder window: the gate inside an open shared-builder window lists the story's changes "
                             "so far that no hand-over names — State.java written into build.md",
                             "files-listed" in checks_by_verdict(output)["pass"] and "list(s) the 2 file(s)" in output,
                             [l for l in output.splitlines() if "files-listed" in l]))
        code, output = builder_window(["src/main/Thing.java", "src/main/State.java"])
        expectations.append(("builder window: with every changed file listed, the check passes inside the window",
                             "files-listed" in checks_by_verdict(output)["pass"],
                             [l for l in output.splitlines() if "files-listed" in l]))
    # The gate's brief report: what passed is one line, what did not stays verbatim — for a stage that runs its
    # own gate and reads the report into its context.
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green)
        done = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "build", "--brief"],
                              cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
        lines = (done.stdout + done.stderr).splitlines()
        passes = [l for l in lines if l.startswith("gate:pass ") and not l.startswith("gate:pass story ")]
        expectations.append(("brief: the checks that passed are one line, and the verdict line stays",
                             done.returncode == 0 and len(passes) == 1 and re.match(r"gate:pass \d+ check\(s\) — ", passes[0])
                             and "tests-green" in passes[0] and "gate:pass story STORY-1 stage build" in lines,
                             lines[:6]))
        write_file(root, ".dca-factory/evidence/STORY-1/changed-build.txt", "added\tsrc/main/Thing.java\n")
        done = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "build", "--brief"],
                              cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
        lines = (done.stdout + done.stderr).splitlines()
        expectations.append(("brief: a refusal stays verbatim beside the one line of passes",
                             done.returncode == 1 and any(l.startswith("gate:fail files-listed — ") and "has no `## Files` section" in l
                                                          for l in lines)
                             and sum(1 for l in lines if re.match(r"gate:pass \d+ check\(s\) — ", l)) == 1,
                             lines[:8]))
    # The contract the cli prints is the gate's own: the selector pattern and the table marker are the constants
    # the checks read, so the text cannot say one thing while the gate checks another.
    for root in throwaway():
        build_project(root)
        gate_names = gate_module(args.gate)
        def contract(stage):
            done = subprocess.run([sys.executable, cli_of(args.gate), "--contract", stage], cwd=root, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace")
            return done.returncode, done.stdout + done.stderr
        code_t, text_t = contract("test")
        code_p, text_p = contract("plan")
        code_j, text_j = contract("judge")
        code_d, text_d = contract("document")
        code_g, text_g = contract("glossary")
        code_r, text_r = contract("review")
        code_x, text_x = contract("verify")
        expectations.append(("contract: --contract review says who writes reviews/<perspective>.md, in what shape, and how the judge reads it",
                             code_r == 0 and "reviews/<perspective>.md" in text_r and "### must-fix" in text_r
                             and "converges" in text_r, text_r[:200]))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as handle:
            handle.write("reviews: security, frontend\nreview.security: dca-craft:review-security\n")
        listed = subprocess.run([sys.executable, args.cli, "--perspectives"], cwd=root, capture_output=True, text=True,
                                encoding="utf-8", errors="replace").stdout.splitlines()
        expectations.append(("perspectives: the three built-ins first, then the profile's `reviews:`, each with the carrier "
                             "`review.<name>:` names or `review-<name>`, the plugin prefix dropped",
                             listed == ["ddd\treview-ddd", "hexagonal\treview-hexagonal", "clean-code\treview-clean-code",
                                        "security\treview-security", "frontend\treview-frontend"], listed))
        expectations.append(("contract: --contract glossary says how a proposed term is found and the entry's shape; "
                             "--contract document says the same rule and names no `## Checks` for build",
                             code_g == 0 and "found by `titel` or by `title`" in text_g and "**Definition:**" in text_g
                             and "found by `titel` or by `title`" in text_d and "## Not documented" in text_d
                             and "## Checks" not in contract("build")[1].split("no `## Checks`")[0],
                             (text_g[:200], text_d[-400:])))
        expectations.append(("contract: --contract test prints the table marker, the selector pattern the gate matches and the "
                             "Files section", code_t == 0 and "<!-- gate:tests -->" in text_t
                             and repr(gate_names.SELECTOR.pattern) in text_t and repr(gate_names.MAPPING_ROW.pattern) in text_t
                             and "## Files" in text_t and ".tests-red" in text_t and len(text_t) < 3500,   # contract 15's clauses row, contract 19's moved tests, contract 25's breaks
                             text_t[:300]))
        expectations.append(("contract: plan, judge and document print their shapes; an unknown stage is refused",
                             code_p == 0 and "level: e2e | integration | browser-only" in text_p
                             and code_j == 0 and "verdict: pass | changes-requested | story-conflict" in text_j
                             and code_d == 0 and "## Paths" in text_d and "Verified by" in text_d
                             and code_x == 2 and "--contract takes one of" in text_x,
                             (text_p[:120], text_j[:120], text_d[:120], text_x[:120])))
    # 0.54.0: a second delivery adds no row twice; the findings file is no story; --findings lists the open rows
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
            (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n\n## Confirmed defects\n| Perspective | File:line | Severity | Defect | Fix |\n|---|---|---|---|---|\n| clean-code | src/main/Thing.java:3 | minor | a name that says nothing | rename it |\n| ddd | src/main/Thing.java:9 | minor | an event in the present tense | past tense |\n"),))
        run_gate(args.gate, root, "document")
        write_file(root, "product/epics/sample/STORY-1/story.md",
                   open(os.path.join(root, "product/epics/sample/STORY-1/story.md"), encoding="utf-8").read()
                   .replace("status: delivered", "status: approved"))
        run_gate(args.gate, root, "document")
        path = os.path.join(root, "product/epics/sample/STORY-1/findings.md")
        text = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
        listed = subprocess.run([sys.executable, cli_of(args.gate), "--findings"], cwd=root, capture_output=True,
                                text=True, encoding="utf-8", errors="replace").stdout
        backlog = subprocess.run([sys.executable, args.gate, "--check-backlog"], cwd=root, capture_output=True,
                                 text=True, encoding="utf-8", errors="replace").stdout
        expectations.append(("findings: a story delivered twice keeps two rows, not four; the file is no story to the backlog "
                             "check; --findings lists the open rows with story, severity and place",
                             text.count("| open |") == 2 and "STORY-1.findings" not in backlog
                             and listed.count("STORY-1\tminor\tsrc/main/Thing.java") == 2 and "2 open finding(s)" in listed,
                             (text[-300:], listed[:200], [l for l in backlog.splitlines() if "findings" in l])))
    # WP-80 B: the skeleton carries one `## Glossary` row per proposed term, as the plan wrote it.
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md",
             "# Plan\n\n## Glossary proposals\n- Titel (title): the text of a task\n- Liste: the tasks in order\n"),))
        run_folder = os.path.join(root, ".dca-factory", "runs", "STORY-1")
        os.remove(os.path.join(run_folder, "document.md"))
        done = subprocess.run([sys.executable, cli_of(args.gate), "--document-skeleton", "STORY-1"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        target = os.path.join(run_folder, "document.md")
        text = open(target, encoding="utf-8").read() if os.path.isfile(target) else ""
        expectations.append(("document-skeleton: one `## Glossary` row per proposed term, the term as the plan wrote it, "
                             "the story's context, and the plan as the source",
                             done.returncode == 0 and "| Titel (title) | Widgets | added | `.dca-factory/runs/STORY-1/plan.md`" in text
                             and "| Liste | Widgets | added |" in text and "2 proposed term(s)" in done.stdout
                             and text.index("| Titel (title) |") < text.index("## Documents updated"),
                             (done.stdout.strip()[:160], text[:400])))
    # The document skeleton: every changed path and run file under `## Paths`, root-relative; a skeleton the stage
    # fills passes the document gate; a bare name typed beside it is still refused.
    for root in throwaway():
        build_project(root, green=both_green, ledger=both_green, document=DOCUMENT)
        run_folder = os.path.join(root, ".dca-factory", "runs", "STORY-1")
        os.remove(os.path.join(run_folder, "document.md"))
        write_file(root, "src/main/Thing.java", "class Thing {}\n")
        write_file(root, ".dca-factory/evidence/STORY-1/changed.txt",
                   "added\tsrc/main/Thing.java\nremoved\tsrc/main/Gone.java\n")
        def skeleton():
            done = subprocess.run([sys.executable, cli_of(args.gate), "--document-skeleton", "STORY-1"], cwd=root,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")
            target = os.path.join(run_folder, "document.md")
            text = open(target, encoding="utf-8").read() if os.path.isfile(target) else ""
            return done.returncode, done.stdout + done.stderr, text
        code_s, out_s, text_s = skeleton()
        code_2, out_2, text_2 = skeleton()
        expectations.append(("document-skeleton: the file names every changed path and run file under `## Paths`, from the "
                             "project root, and a second call keeps the file",
                             code_s == 0 and "## Paths" in text_s and "- `src/main/Thing.java`" in text_s
                             and "- `.dca-factory/runs/STORY-1/plan.md`" in text_s and "- `.dca-factory/runs/STORY-1/judge.md`" in text_s
                             and "Gone.java" not in text_s and "## Documents updated" in text_s
                             and text_2 == text_s and "2 path(s)" not in out_s and "skeleton with" in out_s,
                             (out_s.strip(), text_s[-300:])))
        paths_section = text_s[text_s.index("## Paths"):] if "## Paths" in text_s else "## Paths\n"
        write_file(root, ".dca-factory/runs/STORY-1/document.md", DOCUMENT + "\n" + paths_section)
        code, output = run_gate(args.gate, root, "document")
        expectations.append(("document-skeleton: a skeleton the stage filled, its `## Paths` left in place, passes the document gate",
                             code == 0 and "documented" in checks_by_verdict(output)["pass"],
                             [l for l in output.splitlines() if "documented" in l]))
        write_file(root, ".dca-factory/runs/STORY-1/document.md",
                   DOCUMENT.replace("read `README.md:1`", "read `WidgetUnitTest.java:1`") + "\n" + paths_section)
        code, output = run_gate(args.gate, root, "document")
        expectations.append(("document-skeleton: a bare name typed beside the skeleton's paths is still refused",
                             code == 1 and "documented" in checks_by_verdict(output)["fail"] and "WidgetUnitTest.java:1" in output,
                             [l for l in output.splitlines() if "documented" in l]))
    expectations += verify_places(args)
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            proof_failures.append(name)
    failures += [(name, [], "") for name in proof_failures]

    # --- the two usage formats the runner reads, in the shape the tools really write ------------------
    for root in throwaway():
        claude_out = os.path.join(root, "claude.json")
        with open(claude_out, "w", encoding="utf-8") as handle:
            handle.write('{"type":"result","result":"ok","total_cost_usd":0.023707,"usage":{"input_tokens":10},'
                         '"modelUsage":{"claude-haiku-4-5":{"inputTokens":10,"outputTokens":79,'
                         '"cacheReadInputTokens":14220,"cacheCreationInputTokens":10940,"costUSD":0.023707}}}')
        codex_out = os.path.join(root, "codex.jsonl")
        with open(codex_out, "w", encoding="utf-8") as handle:
            handle.write('{"type":"thread.started","thread_id":"t"}\n{"type":"turn.started"}\n'
                         '{"type":"item.completed","item":{"type":"agent_message","text":"ok"}}\n'
                         '{"type":"turn.completed","usage":{"input_tokens":12850,"cached_input_tokens":9984,'
                         '"cache_write_input_tokens":0,"output_tokens":5,"reasoning_output_tokens":0}}\n')
        # what `--output-format stream-json --verbose` writes: events as they happen, the result event last
        stream_events = [
            {"type": "system", "subtype": "init", "model": "claude-haiku-4-5"},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read",
                                                           "input": {"file_path": "plan.md"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "…"}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "the plan is written"}]}},
            json.loads(open(claude_out, encoding="utf-8").read())]
        stream_out = os.path.join(root, "claude-stream.jsonl")
        with open(stream_out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(e) for e in stream_events) + "\n")
        cut_out = os.path.join(root, "claude-stream-cut.jsonl")
        with open(cut_out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(e) for e in stream_events[:-1]) + "\n")
        error_out = os.path.join(root, "claude-stream-error.jsonl")
        with open(error_out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(e) for e in stream_events[:-1] + [dict(
                stream_events[-1], subtype="error_max_turns", is_error=True, result="")]) + "\n")
        read = lambda *a: subprocess.run([sys.executable, args.cli, "--usage-from", *a], capture_output=True,
                                         text=True, encoding="utf-8").stdout
        c, x, n = read("claude-json", claude_out), read("codex-jsonl", codex_out, "--usage-model", "gpt-x"), \
            read("none", codex_out)
        st, cut, err = read("claude-json", stream_out), read("claude-json", cut_out), read("claude-json", error_out)
        expectations = [
            ("usage: Claude's JSON result is read per model, with its cost",
             c.startswith("model=claude-haiku-4-5\tinput=10\tcache_read=14220\tcache_write=10940\toutput=79\tcost=0.0237"), c),
            ("usage: Codex's JSONL is read from its turn events, cached input apart",
             x.startswith("model=gpt-x\tinput=2866\tcache_read=9984\tcache_write=0\toutput=5") and "ok" in x, x),
            ("usage: an unknown format reads as unknown", n.startswith("unknown"), n[:40]),
            ("usage: Claude's stream is read from its result event, the same figures as the single object",
             st.splitlines()[:1] == c.splitlines()[:1] and "ok" in st, st),
            ("usage: a Claude stream cut off before its result reads as unknown, its last answer is shown",
             cut.startswith("unknown") and "the plan is written" in cut, cut),
            ("usage: a Claude stream that ended in an error still has its usage read",
             err.splitlines()[:1] == c.splitlines()[:1], err),
        ]
        # follow: the stage in flight, one line per tool call — a cut stream is running, a result ends it
        verify_dir = os.path.join(root, ".dca-factory", "evidence", "STORY-1")
        os.makedirs(verify_dir)
        shutil.copy(cut_out, os.path.join(verify_dir, "builder.000001.out"))
        follow = lambda *a: subprocess.run([sys.executable, args.cli, "--follow", "--once", *a], cwd=root,
                                           capture_output=True, text=True, encoding="utf-8").stdout
        running = json.loads(follow("--format", "json") or "{}")
        shutil.copy(stream_out, os.path.join(verify_dir, "builder.000001.out"))
        done, text = json.loads(follow("--format", "json") or "{}"), follow()
        expectations += [
            ("follow: a stage's stream reads as one line per tool call and answer, and runs until its result",
             running.get("story") == "STORY-1" and running.get("stage") == "builder" and running.get("running") is True
             and running.get("lines", [None])[1:] == ["▸ Read plan.md", "  the plan is written"], running),
            ("follow: the result event ends the stage, with its turns and cost",
             done.get("running") is False and str(done.get("lines", [""])[-1]).startswith("■ done")
             and text.startswith("══ STORY-1 · builder"), (done, text[:200])),
        ]
        # one process of a delivered story, and all of them in order, the stages of a shared one as headings
        with open(os.path.join(verify_dir, "verifier.000002.out"), "w", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(e) for e in [
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill",
                                                               "input": {"skill": "stage-judge"}}]}},
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "verdict: pass"}]}},
                stream_events[-1]]) + "\n")
        os.utime(os.path.join(verify_dir, "verifier.000002.out"), (time.time() + 5, time.time() + 5))
        builder_only = json.loads(follow("--story", "STORY-1", "--process", "builder", "--format", "json") or "{}")
        every = json.loads(follow("--story", "STORY-1", "--all", "--format", "json") or "{}")
        expectations += [
            ("follow: --process shows one process of a story, though a later one wrote last",
             builder_only.get("stage") == "builder", builder_only),
            ("follow: --all shows every process of a story in the order they began; a shared one's stages are headings",
             [p.get("stage") for p in every.get("processes", [])] == ["builder", "verifier"]
             and "── judge" in every["processes"][1]["lines"], every),
        ]
        # the parts of a shared builder: split where it loads a stage's skill; input and cache tokens per answer,
        # the process's output and cost shared out — the parts add up to what the process reported
        def answer(mid, stamp, skill=None, text="", read=0, write=0, out=1):
            content = [{"type": "tool_use", "name": "Skill", "input": {"skill": skill}}] if skill else []
            content += [{"type": "text", "text": text}] if text else []
            return {"type": "assistant", "timestamp": stamp, "message": {"id": mid, "content": content, "usage": {
                "input_tokens": 1, "cache_read_input_tokens": read, "cache_creation_input_tokens": write,
                "cache_creation": {"ephemeral_1h_input_tokens": write, "ephemeral_5m_input_tokens": 0},
                "output_tokens": out}}}
        shared_events = [
            answer("m1", "2026-10-06T08:00:00Z", skill="stage-plan", read=1000, write=100),
            answer("m2", "2026-10-06T08:01:00Z", text="p" * 100, read=1000),
            answer("m2", "2026-10-06T08:01:00Z", text="p" * 100, read=1000),      # one answer, two events
            answer("m3", "2026-10-06T08:02:00Z", skill="dca-factory:stage-test", read=3000, write=300),
            answer("m4", "2026-10-06T08:05:00Z", text="t" * 300, read=3000),
            {"type": "result", "total_cost_usd": 2.0, "modelUsage": {"m": {"outputTokens": 800}}}]
        parts_out = os.path.join(root, "builder-parts.jsonl")
        with open(parts_out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(e) for e in shared_events) + "\n")
        probe = (PACKAGE_PROBE + "import json\ncli = pkg\n"
                 "parts, cost = cli.stream_parts(sys.argv[2])\n"
                 "print(json.dumps({'cost': cost, 'parts': [dict(stage=p['stage'], seconds=(p['end'] - p['start']).total_seconds(),"
                 " read=p['cache_read'], output=p['output'], weight=p['weight']) for p in parts]}))\n")
        shared = json.loads(subprocess.run([sys.executable, "-c", probe, args.cli, parts_out], capture_output=True,
                                           text=True, encoding="utf-8").stdout or "{}")
        got = shared.get("parts", [])
        expectations += [
            ("parts: a shared builder's stream splits where it loads a stage's skill, with each part's time and tokens",
             [p["stage"] for p in got] == ["plan", "test"] and [p["seconds"] for p in got] == [120.0, 180.0]
             and [p["read"] for p in got] == [2000, 6000], shared),
            ("parts: the process's output is shared out by what each part wrote and adds up to what it reported",
             sum(p["output"] for p in got) == 800 and got and got[1]["output"] > got[0]["output"], shared),
        ]
        # a call the tool denied: named after the process ended, with the stage it fell in; a failed command beside it
        # stays a failure, and the result line counts the denials
        denied_events = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "id": "u1",
                                                           "input": {"skill": "stage-test"}}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "id": "u2",
                                                           "input": {"command": "for f in src/*; do cat $f; done"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u2", "is_error": True,
                                                      "content": "A variable in this command can't be checked before it runs"}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "id": "u3",
                                                           "input": {"command": "./gradlew test"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u3", "is_error": True,
                                                      "content": "Exit code 1\nFAILED: TaskTest"}]}},
            {"type": "result", "num_turns": 4, "permission_denials": [
                {"tool_name": "Bash", "tool_use_id": "u2", "tool_input": {"command": "for f in src/*; do cat $f; done"}}]}]
        denied_out = os.path.join(root, "builder-denied.jsonl")
        with open(denied_out, "w", encoding="utf-8") as handle:
            handle.write("\n".join(json.dumps(e) for e in denied_events) + "\n")
        probe = (PACKAGE_PROBE + "import json\ncli = pkg\n"
                 "print(json.dumps({'denied': cli.stream_denials(sys.argv[2]),"
                 " 'lines': cli.follow_lines(open(sys.argv[2]).read())[0]}))\n")
        seen = json.loads(subprocess.run([sys.executable, "-c", probe, args.cli, denied_out], capture_output=True,
                                         text=True, encoding="utf-8").stdout or "{}")
        lines = seen.get("lines", [])
        expectations += [
            ("denied: a call the result names as denied is listed with the shared stage it fell in",
             seen.get("denied") == [{"stage": "test", "tool": "Bash", "command": "for f in src/*; do cat $f; done"}], seen),
            ("denied: follow marks the denied call, keeps a failed command a failure and counts denials in the result",
             "✗ denied: A variable in this command can't be checked before it runs" in lines
             and "✗ Exit code 1 — FAILED: TaskTest" in lines and any(l.startswith("■ done") and "1 denied" in l for l in lines),
             lines),
        ]
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- WP-230: the fresh readers' share of a backlog window is booked apart as `backlog-review` -------------
    for root in throwaway():
        home = os.path.join(root, "claude-home")
        session = "0000-review"
        log_dir = os.path.join(home, "projects", "-some-project")
        os.makedirs(os.path.join(log_dir, session, "subagents"))
        def said(stamp, mid, out, text=""):
            return json.dumps({"type": "assistant", "timestamp": stamp, "message": {
                "id": mid, "model": "claude-x", "content": [{"type": "text", "text": text}],
                "usage": {"input_tokens": 1, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
                          "output_tokens": out}}})
        with open(os.path.join(log_dir, f"{session}.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(said("2026-09-23T10:01:00.000Z", "w1", 50) + "\n")
        with open(os.path.join(log_dir, session, "subagents", "agent-r.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"type": "user", "timestamp": "2026-09-23T10:02:00.000Z",
                                     "message": {"content": "factory-reader: critic"}}) + "\n"
                         + said("2026-09-23T10:02:01.000Z", "r1", 7) + "\n")
        with open(os.path.join(log_dir, session, "subagents", "agent-o.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(said("2026-09-23T10:03:00.000Z", "o1", 3) + "\n")
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "S-1", "journal.tsv"))
        os.makedirs(os.path.dirname(journal))
        with open(journal, "w", encoding="utf-8") as handle:
            handle.write("2026-09-23T10:00:00.000Z\twindow-start\tbacklog\ttool=claude-session\n"
                         "2026-09-23T10:05:00.000Z\twindow-end\tbacklog\n"
                         "2026-09-23T10:05:00.000Z\tusage\tbacklog\ttool=claude-session\t"
                         f"window=2026-09-23T10:00:00.000Z/2026-09-23T10:05:00.000Z\tsession=claude:{session}\n")
        environment = dict(os.environ, CLAUDE_CODE_SESSION_ID=session, CLAUDE_CONFIG_DIR=home)
        subprocess.run([sys.executable, args.cli, "--window-start", "decisions", "--story", "S-1"], cwd=root,
                       env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace")
        booked = usage_json(args.gate, root, "S-1", environment)
        expectations = [("usage: the readers' subagent logs inside a backlog window are booked as backlog-review and "
                         "subtracted from backlog; another subagent stays in backlog",
                         booked.get("backlog-review", {}).get("output") == 7
                         and booked.get("backlog", {}).get("output") == 53, booked)]
        for name, ok, detail in drain(expectations):
            print(f"  {'ok   ' if ok else 'FAIL '} {name}")
            note_result(name, ok, detail)
            if not ok:
                print(f"          {detail}")
                failures.append((name, [], ""))

    # --- usage inside a session: the tool's own log, read for the window between two marks ------------
    for root in throwaway():
        home = os.path.join(root, "claude-home")
        session = "0000-session"
        log_dir = os.path.join(home, "projects", "-some-project")
        os.makedirs(os.path.join(log_dir, session, "subagents"))
        def response(stamp, mid, out, model="claude-x"):
            return json.dumps({"type": "assistant", "timestamp": stamp, "message": {
                "id": mid, "model": model, "usage": {"input_tokens": 1, "cache_read_input_tokens": 100,
                                                     "cache_creation_input_tokens": 10, "output_tokens": out}}})
        with open(os.path.join(log_dir, f"{session}.jsonl"), "w", encoding="utf-8") as handle:
            handle.write("\n".join([
                response("2026-09-23T10:00:00.000Z", "m0", 999),                    # before the stage
                # in it: one response written as three blocks, the output growing to its last one — as
                # Claude Code writes it; counting the first block alone would read 3 instead of 50
                response("2026-09-23T10:01:00.000Z", "m1", 3),
                response("2026-09-23T10:01:00.100Z", "m1", 3),
                response("2026-09-23T10:01:00.200Z", "m1", 50),
                response("2026-09-23T10:01:30.000Z", "s1", 0, "<synthetic>"),       # no model call
                response("2026-09-23T10:09:00.000Z", "m9", 999)]) + "\n")          # after it
        with open(os.path.join(log_dir, session, "subagents", "agent-a.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(response("2026-09-23T10:02:00.000Z", "a1", 7) + "\n")
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "S-1", "journal.tsv"))
        os.makedirs(os.path.dirname(journal))
        with open(journal, "w", encoding="utf-8") as handle:
            handle.write("2026-09-23T10:00:30.000Z\tstage-start\tplan\ttool=claude-session\n")
        environment = dict(os.environ, CLAUDE_CODE_SESSION_ID=session, CLAUDE_CONFIG_DIR=home)
        # the mark runs "now"; the log is from the past, so the window is closed by hand as the mark would
        subprocess.run([sys.executable, args.cli, "--stage-end", "plan", "--story", "S-1"], cwd=root,
                       env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace")
        journal = live_journal(journal)             # the story runs: its journal is the running one now
        lines = open(journal, encoding="utf-8").read().splitlines()
        recorded = [l for l in lines if "\tusage\t" in l]
        if recorded:
            fixed = recorded[0].split("\t")
            fixed = [("window=2026-09-23T10:00:30.000Z/2026-09-23T10:05:00.000Z" if f.startswith("window=") else f)
                     for f in fixed]
            with open(journal, "w", encoding="utf-8") as handle:
                handle.write("\n".join(l for l in lines if "\tusage\t" not in l) + "\n" + "\t".join(fixed) + "\n")
        plan = usage_json(args.gate, root, "S-1", environment).get("plan", {})
        codex_home = os.path.join(root, "codex-home")
        rollout = os.path.join(codex_home, "sessions", "2026", "09", "23", "rollout-x.jsonl")
        os.makedirs(os.path.dirname(rollout))
        def totals(stamp, inp, cached, out):
            return json.dumps({"timestamp": stamp, "type": "event_msg", "payload": {"type": "token_count", "info": {
                "total_token_usage": {"input_tokens": inp, "cached_input_tokens": cached,
                                      "cache_write_input_tokens": 0, "output_tokens": out}}}})
        with open(rollout, "w", encoding="utf-8") as handle:
            handle.write("\n".join([
                json.dumps({"type": "session_meta", "payload": {"cwd": root}}),
                json.dumps({"type": "turn_context", "payload": {"model": "codex-model"}}),
                totals("2026-09-23T10:00:00.000Z", 1000, 800, 10),                 # before the stage
                totals("2026-09-23T10:02:00.000Z", 3000, 2000, 40),
                totals("2026-09-23T10:02:00.000Z", 3000, 2000, 40)]) + "\n")      # repeated: totals, not sums
        whole = subprocess.run([sys.executable, args.cli, "--usage-from", "codex-session", rollout],
                               capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        with open(journal, "a", encoding="utf-8") as handle:
            handle.write("2026-09-23T10:01:00.000Z\tstage-start\ttest\ttool=codex-session\n"
                         f"2026-09-23T10:03:00.000Z\tusage\ttest\ttool=codex-session\t"
                         f"window=2026-09-23T10:01:00.000Z/2026-09-23T10:03:00.000Z\tlog={rollout}\n")
        test_stage = usage_json(args.gate, root, "S-1").get("test", {})
        # the next stage mark writes what can be read into the journal; `--usage` itself only reads
        subprocess.run([sys.executable, args.cli, "--stage-start", "document", "--story", "S-1"], cwd=root,
                       env=environment, capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations = [
            ("usage in a session: the mark records the window and the session's id — no path, which would name "
             "the machine and the person in a committed file",
             bool(recorded) and "window=" in recorded[0] and "session=claude:0000-session" in recorded[0]
             and "log=" not in recorded[0] and home not in recorded[0], recorded[:1]),
            ("usage in a session: Claude's log is read for the window, each response once, subagents included, "
             "synthetic entries left out",
             [plan.get(k) for k in ("runs", "measured", "input", "cache_read", "cache_write", "output")]
             == [1, 1, 2, 200, 20, 57], plan),
            ("usage in a session: a session log has no cost, and the report says so rather than 0.00",
             plan.get("priced") == 0, plan),
            ("usage in a session: at the next stage mark the numbers are written into the journal and the "
             "machine-local log path leaves it",
             any("output=57" in l and "log=" not in l for l in open(journal, encoding="utf-8").read().splitlines()),
             [l for l in open(journal, encoding="utf-8").read().splitlines() if "usage" in l][:1]),
            ("usage in a session: Codex's running totals are differenced over the window",
             [test_stage.get(k) for k in ("input", "cache_read", "cache_write", "output")] == [800, 1200, 0, 30],
             test_stage),
            ("usage from a whole old log: a Codex session is read to its last total",
             whole.startswith("model=codex-model\tinput=1000\tcache_read=2000\tcache_write=0\toutput=40"), whole),
        ]
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- status: an epic is listed from its own file, also before its first story -------------------
    for root in throwaway():
        write_file(root, "product/epics/reminders/epic.md",
                   "---\nid: reminders\ntitle: Remind the reader\ngoal: fewer forgotten books\nmetric: ReminderSent\n"
                   "discovery: product/discovery/forgetting/discovery.md\n---\n# Remind the reader\n")
        # a second empty epic whose `discovery:` is a list — sorted after the first, so the next step stays the same
        write_file(root, "product/epics/zz-digest/epic.md",
                   "---\nid: zz-digest\ntitle: A weekly digest\ngoal: more books finished\nmetric: DigestSent\n"
                   "discovery:\n  - product/discovery/forgetting/discovery.md\n  - product/discovery/habits/discovery.md\n"
                   "---\n# A weekly digest\n")
        shown_status = lambda *more: subprocess.run([sys.executable, args.cli, "--status", *more], cwd=root,
                                                    capture_output=True, text=True, encoding="utf-8").stdout
        model = json.loads(shown_status("--format", "json") or "{}")
        listed = [e for e in model.get("epics", []) if e.get("epic") == "reminders"]
        expectations = [
            ("status: an epic without a story is listed from its epic.md, with its title, goal, outcome and discovery",
             len(listed) == 1 and listed[0]["total"] == 0 and listed[0]["title"] == "Remind the reader"
             and listed[0]["metric"] == "ReminderSent"
             and listed[0]["discovery"] == "product/discovery/forgetting/discovery.md", listed),
            ("status: the next step of an empty epic is cutting its stories, in the backlog skill's argument form",
             model.get("next", {}).get("action", {}).get("skill") == "/factory-backlog stories reminders", model.get("next")),
            ("status: the project description as it stands — a missing part says so, with the headings it needs",
             [(d["part"], d["present"]) for d in model.get("description", [])]
             == [("product", False), ("tech", False), ("domain", False)]
             and "Surfaces" in model["description"][0]["required"], model.get("description")),
            ("status: a list-valued front-matter field of an epic is joined with commas, never its Python form",
             [e.get("discovery") for e in model.get("epics", []) if e.get("epic") == "zz-digest"]
             == ["product/discovery/forgetting/discovery.md, product/discovery/habits/discovery.md"],
             [e.get("discovery") for e in model.get("epics", [])]),
            ("status: the backlog of an epic without a story says No story yet and shows no sums",
             "No story yet." in shown_status("--part", "backlog")
             and "0 of 0 delivered" not in shown_status("--part", "backlog")
             and "0 of 0 delivered" not in shown_status(), shown_status("--part", "backlog")[-400:]),
            ("status: the terminal and the session view say the empty epic has no story yet",
             "no story yet — /factory-backlog stories reminders" in shown_status("--all")
             and "No story yet — `/factory-backlog stories reminders`." in shown_status("--format", "md", "--all"),
             shown_status("--all")[-400:]),
        ]
        write_file(root, "product/overview.md", "# Product\n\n## What and for whom\n\nA list.\n\n## Surfaces\n\n"
                                               "<!-- the pages -->\n\n## Qualities\n\nFast.\n")
        product = json.loads(shown_status("--format", "json") or "{}").get("description", [{}])[0]
        expectations.append(("status: a part of the description that is there names its missing and its empty headings "
                             "— a template comment is not content",
                             product.get("present") and "Surfaces" in product.get("empty", [])
                             and "How it works" in product.get("missing", [])
                             and product.get("sections") == ["What and for whom", "Surfaces", "Qualities"], product))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- status for the person (WP-146): short by default, the backlog newest first, a story's and an epic's details --
    for root in throwaway():
        dated = lambda text, created: text.replace("\ntitle:", f"\ncreated: {created}\ntitle:", 1)
        scenario_story = dated(story("STORY-3"), "2026-10-03T08:00:00Z").replace(
            "## Acceptance criteria\n\n- shows-the-thing: The reader sees the thing.\n"
            "- shows-nothing-when-empty (happy path): With nothing recorded, the reader sees an empty list, not an error.\n",
            "## Story\n\nAs a reader I want to see the thing, so that I know it is there.\n\n## Acceptance criteria\n\n"
            "### Rule: The thing shows\n\n#### shows-the-thing (happy path)\nTitle: The reader sees the thing\n"
            "- Given one thing recorded\n- When the reader opens the list\n- Then the thing is listed\n"
            "- And nothing else is\n")
        backlog_project(root, ("STORY-2", []), ("STORY-4", []), ("STORY-5", []), ("STORY-6", []), ("STORY-7", []),
                        ("STORY-8", ["STORY-1"]), extra_sources=(
            ("product/epics/sample/STORY-2/story.md", dated(story("STORY-2"), "2026-10-02T08:00:00Z")),
            ("product/epics/sample/STORY-3/story.md", scenario_story),
            ("product/epics/sample/STORY-0/story.md", delivered_story(story("STORY-0"), "2026-10-01T10:00:00Z")),
            ("product/epics/sample/STORY-9/story.md", delivered_story(story("STORY-9"), "2026-10-05T10:00:00Z")),
            ("product/epics/later/epic.md", dated(EPIC.replace("id: sample", "id: later"), "2026-10-10T00:00:00Z")
             + "\n## Journey\n\n- open: the reader sees it\n"),
            ("product/epics/later/LATER-1/story.md", story("LATER-1").replace("epic: sample", "epic: later"))))
        cli_run = lambda *more: subprocess.run([sys.executable, args.cli, "--status", *more], cwd=root,
                                               capture_output=True, text=True, encoding="utf-8")
        short, whole, md = cli_run().stdout, cli_run("--all").stdout, cli_run("--format", "md").stdout
        model = json.loads(cli_run("--format", "json").stdout or "{}")
        listed = [l.split()[1] for l in short.split("Next in line", 1)[-1].split("\n\n", 1)[0].splitlines()
                  if re.match(r"^\s+· ", l)]
        epic_order = [e["epic"] for e in model.get("epics", [])]
        sample = next((e for e in model.get("epics", []) if e["epic"] == "sample"), {"rows": []})
        story_view = json.loads(cli_run("--story", "STORY-3", "--format", "json").stdout or "{}")
        epic_json = json.loads(cli_run("--epic", "later", "--format", "json").stdout or "{}")
        epic_text, unknown = cli_run("--epic", "later").stdout, cli_run("--epic", "nowhere")
        expectations = [
            ("status (short): what runs, what waits, the next stories in the schedule's order — the first five, the rest "
             "counted — and one line of totals; no table of every story, no tokens table",
             all(h in short for h in ("Running", "Waiting for you", "Next in line"))
             and listed == model.get("queue", {}).get("ready", [])[:5] and len(listed) == 5
             and "… 3 more ready · 1 blocked" in short and "2 of 11 delivered · 8 ready · 1 blocked" in short
             and "Tokens" not in short and "STORY-8" not in short.split("Next in line", 1)[-1].split("──", 1)[0]
             and "status --all" in short and "status --epic <id>" in short, short[-1500:]),
            ("status --all: the whole table — every story by epic, the tokens",
             "Tokens" in whole and "STORY-8" in whole and "LATER-1" in whole, whole[-600:]),
            ("status --format md (short): the same parts for a session, the rest counted",
             "**Next in line**" in md and "… 3 more ready · 1 blocked" in md and "**Tokens**" not in md, md[-900:]),
            ("status --format json: the whole model whatever the form, with the queue in the schedule's order",
             len(model.get("rows", [])) == 11 and model.get("queue", {}).get("blocked") == 1
             and model.get("queue", {}).get("ready") == ["LATER-1"] + [f"STORY-{n}" for n in range(1, 8)],
             model.get("queue")),
            ("status: the epics newest first by `created:`, an epic without it after them",
             epic_order.index("later") < epic_order.index("sample"), epic_order),
            ("status: the stories within an epic newest first by `created:`, the undated after them in the schedule's "
             "order",
             [r["story"] for r in sample["rows"]][:3] == ["STORY-3", "STORY-2", "STORY-0"]
             and [r.get("created") for r in sample["rows"]][:2] == ["2026-10-03T08:00:00Z", "2026-10-02T08:00:00Z"],
             [r["story"] for r in sample["rows"]]),
            ("status: the delivered stories newest delivery first, as the factory orders them",
             model.get("delivered_order") == ["STORY-9", "STORY-0"], model.get("delivered_order")),
            ("status --story --format json: the story's own words and its criteria as scenarios — title, rule, steps",
             story_view.get("description") == "As a reader I want to see the thing, so that I know it is there."
             and story_view.get("path") == "product/epics/sample/STORY-3/story.md"
             and [(c["key"], c["title"], c["rule"], c["happy"], [st["word"] for st in c["steps"]])
                  for c in story_view.get("scenarios", [])]
             == [("shows-the-thing", "The reader sees the thing", "The thing shows", True, ["Given", "When", "Then", "And"])],
             story_view.get("scenarios")),
            ("status --story: the line form reads as a criterion with its text",
             [(c["key"], c["text"]) for c in json.loads(cli_run("--story", "STORY-2", "--format", "json").stdout
                                                         or "{}").get("scenarios", [])][:1]
             == [("shows-the-thing", "The reader sees the thing.")], ""),
            ("status --epic: one epic — its fields, its own text, its stories with their state, the file to open",
             all(epic_json.get(k) for k in ("intent", "goal", "metric", "domain_contact", "path", "created"))
             and [r["story"] for r in epic_json.get("rows", [])] == ["LATER-1"]
             and "Journey" in epic_json.get("description", "") and "Intent" in epic_text and "LATER-1" in epic_text,
             {k: epic_json.get(k) for k in ("intent", "path", "created", "description")}),
            ("status --story/--epic --format json: every section in the file's order, the criteria's and the stories' "
             "place kept, one line of what is up, the story's view to open with — an epic is one page and names none",
             [x["heading"] for x in story_view.get("sections", [])] == ["Story", "Assumptions"] and story_view.get("criteria_at") == 1
             and story_view.get("superseded") is False and story_view.get("view") in ("story", "pipeline")
             and story_view.get("situation", "").startswith("ready")
             and "Journey" in [x["heading"] for x in epic_json.get("sections", [])]
             and "0 of 1 delivered" not in epic_json.get("situation", "") and "view" not in epic_json,
             {k: story_view.get(k) for k in ("sections", "criteria_at", "situation", "view")}),
            ("status --epic: an epic there is not is refused with the ones there are",
             unknown.returncode == 1 and "later, sample" in unknown.stdout, unknown.stdout),
        ]
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- created: filled once from git, never over a value there, the story as planned unchanged (WP-146) ---------
    for root in throwaway():
        backlog_project(root, ("STORY-2", []))
        write_file(root, "product/epics/sample/STORY-2/story.md",
                   story("STORY-2").replace("\ntitle:", "\ncreated: 2026-01-02T03:04:05Z\ntitle:", 1))
        write_file(root, "backlog/sample/STORY-4/story.md", story("STORY-4"))             # moved by a layout change
        in_git(root)
        dated_env = dict(os.environ, GIT_AUTHOR_DATE="2026-10-11T12:13:14+02:00", GIT_COMMITTER_DATE="2026-10-11T12:13:14+02:00")
        for command in (["git", "add", "-A"], ["git", "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "backlog"]):
            subprocess.run(command, cwd=root, capture_output=True, env=dated_env)
        moved_env = dict(os.environ, GIT_AUTHOR_DATE="2026-10-15T09:00:00+00:00", GIT_COMMITTER_DATE="2026-10-15T09:00:00+00:00")
        for command in (["git", "mv", "backlog/sample/STORY-4", "product/epics/sample/STORY-4"],
                        ["git", "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "layout", "--no-verify"]):
            subprocess.run(command, cwd=root, capture_output=True, env=moved_env)
        write_file(root, "product/epics/sample/STORY-3/story.md", STORY.replace("STORY-1", "STORY-3"))       # not in git yet
        digest_of = lambda path: subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); from dca_factory.delivery.adapter.outgoing.files.story_layout import "
             "story_digest; print(story_digest(sys.argv[2]))", os.path.dirname(os.path.abspath(args.cli)), path],
            capture_output=True, text=True).stdout.strip()
        story1 = os.path.join(root, "product/epics/sample/STORY-1/story.md")
        planned = digest_of(story1)
        first = subprocess.run([sys.executable, args.cli, "--backfill-created"], cwd=root, capture_output=True, text=True)
        again = subprocess.run([sys.executable, args.cli, "--backfill-created"], cwd=root, capture_output=True, text=True)
        front_of = lambda rel: read_or_empty(os.path.join(root, rel)).split("\n---", 1)[0]
        expectations = [
            ("backfill: a story and an epic without `created:` get the time of the commit that added them, in UTC",
             "created: 2026-10-11T10:13:14Z" in front_of("product/epics/sample/STORY-1/story.md")
             and "created: 2026-10-11T10:13:14Z" in front_of("product/epics/sample/epic.md"), first.stdout),
            ("backfill: a `created:` there is never overwritten; a file git does not hold yet takes its own time",
             "created: 2026-01-02T03:04:05Z" in front_of("product/epics/sample/STORY-2/story.md")
             and front_of("product/epics/sample/STORY-2/story.md").count("created:") == 1
             and re.search(r"^created: \d{4}-\d\d-\d\dT", front_of("product/epics/sample/STORY-3/story.md"), re.M)
             and "1 not in git yet" in first.stdout, first.stdout),
            ("backfill: a file a layout change moved keeps the day it was first added, followed through the rename",
             "created: 2026-10-11T10:13:14Z" in front_of("product/epics/sample/STORY-4/story.md"),
             front_of("product/epics/sample/STORY-4/story.md")),
            ("backfill: run again, it writes nothing", "nothing written" in again.stdout, again.stdout),
            ("backfill: `created:` is not part of the story as planned — its digest stays",
             planned and digest_of(story1) == planned, (planned, digest_of(story1))),
        ]
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- status: what runs, what waits, every story, the cost — in one look -------------------------
    for root in throwaway():
        backlog_project(root, ("STORY-2", []), extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", PLAN_ASKING),
            ("product/epics/sample/STORY-1/decisions/01.md", DECISION),
            (".dca-factory/evidence/STORY-2/journal.tsv",
             "2026-09-23T10:00:00Z\tstage-start\tplan\ttool=x\n2026-09-23T10:01:00Z\tstage-end\tplan\texit=0\n"
             "2026-09-23T10:01:00Z\tusage\tplan\ttool=x\tmodel=m\tinput=10\tcache_read=0\tcache_write=0\toutput=90\tcost=0.01\n"
             "2026-09-23T10:02:00Z\tstage-start\ttest\ttool=x\n")))
        run = lambda *more: subprocess.run([sys.executable, args.cli, "--status", *more], cwd=root,
                                           capture_output=True, text=True, encoding="utf-8").stdout
        out = run("--all")
        part = lambda text, name, until: text.split(name, 1)[1].split(until, 1)[0] if name in text else ""
        story2 = next((l for l in part(out, "Backlog", "Tokens").splitlines() if "STORY-2" in l), "")
        expectations = [
            ("status: a stage with a start and no end is shown with when it started (UTC) — as interrupted once it is "
             "older than a stage may take, on top as well",
             "✗ STORY-2   test   since 2026-09-23 10:02 UTC · never ended — possibly interrupted" in part(out, "Running", "Backlog")
             and "✗ STORY-2" in part(out, "Waiting for you", "Running")
             and re.search(r"✗ STORY-2\s+interrupted\?\s+test", story2) is not None,
             part(out, "Waiting for you", "Backlog") + story2),
            ("status: what needs a person is listed first, with the story and what to do",
             re.search(r"\? STORY-1\s+waiting for your answer\n\s+agent\s+/factory-decisions\n\s+shell\s+bash \.agents/factory/"
                       r"factory\.sh answer STORY-1-01 <option>", part(out, "Waiting for you", "Running")) is not None,
             part(out, "Waiting for you", "Running")),
            ("status: one row per story, grouped under its epic; its tokens by class, per epic and in total, with the cost",
             "sample" in part(out, "Backlog", "Tokens") and "STORY-1" in part(out, "Backlog", "Tokens")
             and re.search(r"^\s+↳ STORY-2\s+2\s+10\s+90\s+0\s+0\s+100\s+0\.01$", part(out, "Tokens", "\n" + "─" * 72), re.M)
             and re.search(r"^\s+sample\s+2\s+10\s+90\s+0\s+0\s+100\s+0\.01$", part(out, "Tokens", "\n" + "─" * 72), re.M)
             and re.search(r"^\s+total\s+2\s+10\s+90\s+0\s+0\s+100\s+0\.01$", part(out, "Tokens", "\n" + "─" * 72), re.M),
             part(out, "Tokens", "\n" + "─" * 72)),
            ("status: the same files give the same text — no clock in the view without --live",
             out == run("--all") and run() == run(), ""),
            ("status: no colour when the output is not a terminal, colour when asked for",
             "\x1b[" not in out and "\x1b[" in run("--color", "always"), ""),
        ]
        md = run("--format", "md", "--all")
        cells = lambda text: sorted(c.strip() for l in text.splitlines() if l.startswith("|") and "---" not in l
                                    for c in l.strip("|").split("|")[1:])
        text_rows = [l for l in part(out, "Backlog", "Tokens").splitlines() if re.match(r"^\s+[?!✗▶✓·] STORY", l)]
        md_rows = [l for l in md.splitlines() if re.match(r"^\| [👀❓⛔⏳✅➖] STORY", l)]
        expectations += [
            ("status --format md: the same rows as the terminal view, with the session's marks",
             len(text_rows) == len(md_rows) == 2 and "⛔ STORY-2" in md and "❓ STORY-1" in md
             and all(r.split("|")[2].strip() in out for r in md_rows), "\n".join(md_rows)),
            ("status --format json: the model, readable by a tool",
             json.loads(run("--format", "json"))["total"] == 2, ""),
        ]
        helper = lambda *more: subprocess.run([sys.executable, args.cli, "--help-view", *more], cwd=root,
                                              capture_output=True, text=True, encoding="utf-8").stdout
        help_text, help_md = helper(), helper("--format", "md")
        flow = json.loads(helper("--format", "json"))["flow"]
        resolved = lambda argument: subprocess.run([sys.executable, args.cli, "--resolve", argument], cwd=root,
                                                   capture_output=True, text=True, encoding="utf-8")
        by_name, typo, wish, nothing = (resolved(a) for a in ("story-2", "STROY-2", "show the newest items first", ""))
        expectations += [
            ("resolve: one word naming a story is that story, whatever its case",
             by_name.returncode == 0 and by_name.stdout.strip() == "story STORY-2", by_name.stdout),
            ("resolve: one word naming no story is refused with the ids there are — never a new story",
             typo.returncode == 2 and typo.stdout.startswith("unknown STROY-2") and "STORY-1, STORY-2" in typo.stdout,
             typo.stdout),
            ("resolve: more than one word is a wish, nothing is the backlog",
             wish.stdout.strip() == "wish" and nothing.stdout.strip() == "backlog"
             and wish.returncode == nothing.returncode == 0, wish.stdout + nothing.stdout),
            ("help: a wish is one of the commands, agent only",
             "`/factory-run <your words>` | — needs an agent session" in help_md, help_md[:600]),
        ]
        expectations += [
            ("help: the flow in a fixed order — a foundation once, an inflow, the cycle — one place marked: an open question",
             [f["step"] for f in flow] == ["describe", "set up", "discover", "backlog", "run", "decide", "delivered"]
             and [f["part"] for f in flow] == ["foundation"] * 2 + ["inflow"] + ["cycle"] * 4
             and [f["mark"] for f in flow if f["mark"] not in ("none", "done")] == ["question"]
             and {f["step"]: f["mark"] for f in flow}["set up"] == "done"
             and {f["step"]: f["mark"] for f in flow}["decide"] == "question", flow),
            ("help: the backlog skill's argument forms and the discovery list are commands of their own",
             all(c in help_md for c in ("`/factory-backlog epic <id> --from <report>`", "`/factory-backlog stories <epic>`",
                                        "`/factory-backlog release <story> …`", "`/factory-backlog journey <epic>`",
                                        "`factory.sh discover --list`",
                                        "`/dca-describe <change>`")), help_md[:1500]),
            ("help: every command in its agent and its shell form, the marks and the files",
             all(c in help_text for c in ("/factory-status", "factory.sh status", "/factory-decisions",
                                          "factory.sh decisions", "factory.sh help", "Marks", "Files", "Next"))
             and "`factory.sh backlog --check`" in help_md and "| 👀 | `!` |" in help_md
             and "**waits for your answer**" in help_md and help_md.count("`/factory-setup`") == 2, help_md[:900]),
            ("help: the same files give the same text, in the terminal and in the session",
             help_text == helper() and help_md == helper("--format", "md") and "\x1b[" not in help_text, ""),
        ]
        story_view = run("--story", "STORY-2")
        stages = part(story_view, "Stages", "\n" + "─" * 72)
        expectations += [
            ("status of one story: each stage its own row with runs, the four token classes, the cost, and a total",
             re.search(r"^\s+plan\s+1\s+1 min\s+10\s+90\s+0\s+0\s+100\s+0\.01$", stages, re.M)
             and re.search(r"^\s+test\s+1 \(1 not measured\)\s+—\s+—\s+—\s+—\s+—\s+not measured\s+—$", stages, re.M)
             and re.search(r"^\s+total\s+2\s+1 min\s+10\s+90\s+0\s+0\s+100\s+0\.01$", stages, re.M), stages),
            ("status of one story: its passes and what waits", "Passes" in story_view and "1  first delivery" in story_view,
             story_view),
        ]
    for root in throwaway():
        # switched off: the gate records the stage and reads no session log
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "S-1", "journal.tsv"))
        os.makedirs(os.path.dirname(journal))
        with open(journal, "w", encoding="utf-8") as handle:
            handle.write("2026-09-23T10:00:30.000Z\tstage-start\tplan\ttool=claude-session\n")
        environment = dict(os.environ, CLAUDE_CODE_SESSION_ID="0000-session", FACTORY_SESSION_USAGE="off")
        out = subprocess.run([sys.executable, args.cli, "--stage-end", "plan", "--story", "S-1"], cwd=root,
                             env=environment, capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("usage in a session: FACTORY_SESSION_USAGE=off records the stage as unknown and "
                             "no session", "switched off" in out and "session=" not in open(journal, encoding="utf-8").read(),
                             out.strip()))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "w",
                  encoding="utf-8") as handle:
            handle.write("sessionUsage: off\n")
        with open(journal, "a", encoding="utf-8") as handle:
            handle.write("2026-09-23T10:06:00.000Z\tstage-start\ttest\ttool=claude-session\n")
        out = subprocess.run([sys.executable, args.cli, "--stage-end", "test", "--story", "S-1"], cwd=root,
                             env=dict(os.environ, CLAUDE_CODE_SESSION_ID="0000-session"), capture_output=True,
                             text=True, encoding="utf-8").stdout
        expectations.append(("usage in a session: `sessionUsage: off` in the profile does the same for the project",
                             "switched off" in out, out.strip()))
    for root in throwaway():
        # Codex: found by the id in its file name; no other session's log is opened
        codex_home = os.path.join(root, "codex-home")
        day = os.path.join(codex_home, "sessions", "2026", "09", "23")
        os.makedirs(day)
        entry = lambda stamp, out: json.dumps({"timestamp": stamp, "type": "event_msg", "payload": {
            "type": "token_count", "info": {"total_token_usage": {"input_tokens": 100, "cached_input_tokens": 0,
                                                                  "output_tokens": out}}}})
        with open(os.path.join(day, "rollout-2026-09-23T10-00-00-abc-123.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(entry("2026-09-23T10:02:00.000Z", 7) + "\n")
        with open(os.path.join(day, "rollout-2026-09-23T10-00-00-other-999.jsonl"), "w", encoding="utf-8") as handle:
            handle.write("not json — a log that must not be opened\n")
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "S-1", "journal.tsv"))
        os.makedirs(os.path.dirname(journal))
        with open(journal, "w", encoding="utf-8") as handle:
            handle.write("2026-09-23T10:01:00.000Z\tstage-start\tplan\ttool=codex-session\n"
                         "2026-09-23T10:03:00.000Z\tusage\tplan\ttool=codex-session\t"
                         "window=2026-09-23T10:01:00.000Z/2026-09-23T10:03:00.000Z\tsession=codex:abc-123\n")
        plan = usage_json(args.gate, root, "S-1", dict(os.environ, CODEX_HOME=codex_home)).get("plan", {})
        expectations.append(("usage in a session: a Codex session is found by its id alone",
                             plan.get("runs") == 1 and plan.get("measured") == 1 and plan.get("output") == 7, plan))
    for root in throwaway():
        # a union merge: one branch read the window, the other still points at the log; lines interleave
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "S-1", "journal.tsv"))
        os.makedirs(os.path.dirname(journal))
        window = "window=2026-09-23T10:00:00.000Z/2026-09-23T10:05:00.000Z"
        with open(journal, "w", encoding="utf-8") as handle:
            handle.write("2026-09-23T10:05:00.000Z\tstage-end\tplan\texit=0\n"
                         f"2026-09-23T10:05:00.000Z\tusage\tplan\ttool=claude-session\tmodel=m\tinput=1\t"
                         f"cache_read=0\tcache_write=0\toutput=9\t{window}\n"
                         f"2026-09-23T10:05:00.000Z\tusage\tplan\ttool=claude-session\t{window}\tlog=/gone.jsonl\n"
                         "2026-09-23T10:00:00.000Z\tstage-start\tplan\ttool=claude-session\n")
        plan = usage_json(args.gate, root, "S-1").get("plan", {})
        status_out = subprocess.run([sys.executable, args.cli, "--status"], cwd=root, capture_output=True,
                                    text=True, encoding="utf-8", errors="replace").stdout
        expectations.append(("usage after a union merge: one window read on one branch and pending on the other "
                             "counts once", plan.get("runs") == 1 and plan.get("measured") == 1
                             and plan.get("output") == 9, plan))
        expectations.append(("status after a union merge: a stage is running only if its start is the latest "
                             "event by time, not by line", "Nothing is running." in status_out,
                             status_out[:400]))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- one worker per checkout: the claim, and what the schedule does with a running stage -----------
    for root in throwaway():
        build_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        claim = lambda owner, *more: subprocess.run([sys.executable, args.cli, "--claim", owner], cwd=root,
                                                    env=dict(os.environ, **dict(more)), capture_output=True,
                                                    text=True, encoding="utf-8")
        first, second, again = claim("worker-a"), claim("worker-b"), claim("worker-a")
        taken = claim("worker-b", ("FACTORY_STALE_AFTER", "0"))
        lock_in_git = os.path.isfile(os.path.join(root, ".git", "dca-factory-worker.lock"))
        subprocess.run([sys.executable, args.cli, "--release", "worker-b"], cwd=root, capture_output=True)
        expectations = [
            ("claim: the first worker takes the checkout, the second is refused and told who holds it",
             first.returncode == 0 and second.returncode == 3 and "held by worker-a" in second.stdout, second.stdout),
            ("claim: the holder renews its own claim", again.returncode == 0, again.stdout),
            ("claim: a holder with no sign of life is taken over, and that is said",
             taken.returncode == 0 and "took over from worker-a" in taken.stdout, taken.stdout),
            ("claim: it lives in the git directory, so it is never committed and never drift",
             lock_in_git, os.listdir(os.path.join(root, ".git"))[:6]),
            ("claim: the holder gives it back", not os.path.exists(os.path.join(root, ".git", "dca-factory-worker.lock")), ""),
        ]
    # TODO #156: a runner's claim on this host whose process is gone is taken over at once, and that is said; one whose
    # process lives, or one of another host, still holds the checkout
    if os.name != "nt":
        for root in throwaway():
            build_project(root)
            subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
            claim = lambda owner: subprocess.run([sys.executable, args.cli, "--claim", owner], cwd=root,
                                                 capture_output=True, text=True, encoding="utf-8")
            ended = subprocess.Popen([sys.executable, "-c", "pass"])
            ended.wait()
            host = socket.gethostname() or "host"
            claim(f"runner:{host}:{ended.pid}")
            taken = claim("worker-new")
            alive = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
            try:
                subprocess.run([sys.executable, args.cli, "--release", "worker-new"], cwd=root, capture_output=True)
                claim(f"runner:{host}:{alive.pid}")
                living = claim("worker-other")
            finally:
                alive.kill()
                alive.wait()
            subprocess.run([sys.executable, args.cli, "--release", f"runner:{host}:{alive.pid}"], cwd=root,
                           capture_output=True)
            claim(f"runner:elsewhere-{host}:{ended.pid}")
            foreign = claim("worker-third")
            expectations += [
                ("claim: a runner's claim whose process no longer runs on this host is taken over at once, and said",
                 taken.returncode == 0 and f"took over from runner:{host}:{ended.pid}" in taken.stdout
                 and "no longer runs" in taken.stdout, taken.stdout),
                ("claim: a runner whose process still runs keeps the checkout",
                 living.returncode == 3 and "held by runner:" in living.stdout, living.stdout),
                ("claim: a runner's claim from another host is not judged by a pid here",
                 foreign.returncode == 3 and "held by runner:elsewhere-" in foreign.stdout, foreign.stdout),
            ]
    for root in throwaway():
        build_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        environment = dict(os.environ, CLAUDE_CODE_SESSION_ID="listening-session")
        before = subprocess.run([sys.executable, args.cli, "--status", "--live"], cwd=root, capture_output=True, text=True,
                                encoding="utf-8").stdout
        subprocess.run([sys.executable, args.cli, "--listening"], cwd=root, env=environment, capture_output=True)
        after = subprocess.run([sys.executable, args.cli, "--status", "--live"], cwd=root, capture_output=True, text=True,
                               encoding="utf-8").stdout
        ended = subprocess.run([sys.executable, args.cli, "--status", "--live"], cwd=root, capture_output=True, text=True,
                               encoding="utf-8", env=dict(os.environ, FACTORY_LISTEN_STALE="60")).stdout
        brief = subprocess.run([sys.executable, args.cli, "--status", "--brief"], cwd=root, capture_output=True,
                               text=True, encoding="utf-8").stdout
        expectations += [
            ("listening: before any look the status says no session has looked",
             "no session has looked at the backlog" in before, before[-400:]),
            ("listening: a look is shown with the session and how long ago",
             "listening: claude-session:listening-session, last look 0 min ago" in after
             and "listening:" in brief, after[-400:]),
            ("listening: it lives in the git directory, never committed",
             os.path.isfile(os.path.join(root, ".git", "dca-factory-listener.json")), ""),
        ]
        write_old = os.path.join(root, ".git", "dca-factory-listener.json")
        data = json.load(open(write_old, encoding="utf-8"))
        data["beat"] = "2026-01-01T00:00:00Z"
        json.dump(data, open(write_old, "w", encoding="utf-8"))
        old = subprocess.run([sys.executable, args.cli, "--status", "--live"], cwd=root, capture_output=True, text=True,
                             encoding="utf-8").stdout
        expectations.append(("listening: a long silence reads as a loop that has probably ended",
                             "probably ended" in old, old[-400:]))
    for root in throwaway():
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        backlog_project(root, ("STORY-2", []), extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
            (".dca-factory/evidence/STORY-1/journal.tsv", f"{now}\tstage-start\ttest\ttool=x\n"),))
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a stage that started and has not ended is running, and nothing else starts",
                             rows.get("STORY-1", ("",))[0] == "running" and nxt.startswith("none")
                             and "STORY-1 is running" in nxt, f"{rows.get('STORY-1')}, next: {nxt}"))
        completed = subprocess.run([sys.executable, args.cli, "--schedule"], cwd=root, capture_output=True,
                                   text=True, encoding="utf-8", env=dict(os.environ, FACTORY_STALE_AFTER="0"))
        expectations.append(("schedule: a start with no sign of life is taken as interrupted, and the story is "
                             "named again", "possibly interrupted" in completed.stdout
                             and "next: STORY-1" in completed.stdout, completed.stdout.strip().splitlines()[-1:]))
    for root in throwaway():
        build_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run([sys.executable, args.cli, "--claim", "someone-else"], cwd=root, capture_output=True)
        out = subprocess.run([sys.executable, args.cli, "--stage-start", "plan", "--story", "STORY-1"], cwd=root,
                             env=dict(os.environ, CLAUDE_CODE_SESSION_ID="this-session"), capture_output=True,
                             text=True, encoding="utf-8")
        expectations.append(("claim: a session's stage mark is refused while another worker holds the checkout",
                             out.returncode == 3 and not os.path.exists(
                                 live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv"))), out.stdout))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- contract 15: every Then and And names the line that asserts it; a stored-state clause never on a stub ----
    print()
    expectations = []
    probe = (PACKAGE_PROBE + "import json\ng = pkg\n"
             "root, contract = sys.argv[2], sys.argv[3]\n"
             "body = open(root + '/story.md', encoding='utf-8').read()\n"
             "test = 'src/test/java/com/example/WidgetPageTest.java'\n"
             "from dca_factory.delivery.adapter.outgoing.files.stage_evidence_files import StageEvidenceFiles, story_content\n"
             "from dca_factory.delivery.domain.model.epic import EpicId\n"
             "from dca_factory.delivery.domain.model.story import Story, StoryId, StoryStatus\n"
             "from dca_factory.delivery.domain.model.story_words import Place, ScenarioKey, Selector\n"
             "from dca_factory.delivery.domain.model.test_facts import MappedTest\n"
             "from dca_factory.delivery.domain.service.design_checks import DesignChecks\n"
             "ev = StageEvidenceFiles(root, root + '/runs', g.place('epics'), {'contract': contract})\n"
             "tests = tuple(MappedTest(ScenarioKey(key), Selector(selector), Place(root + '/' + test), None, None)\n"
             "              for key, selector in (('shows-widget', 'com.example.WidgetPageTest#shows'),\n"
             "                                    ('refuses-get', 'com.example.WidgetPageTest#refuses')))\n"
             "story = Story.restore(StoryId('S-1'), EpicId(''), StoryStatus.OTHER, content=story_content({}, body, ()))\n"
             "found = DesignChecks.clauses(story, ev.gate().reads(ev.declared_contract()), tests, ev)\n"
             "entries = [(f.state.value, f.check.value, f.said.value) for f in found]\n"
             "print(json.dumps({'entries': entries, 'clauses': g.scenario_clauses(body)}))\n")
    clause_story = ("## Acceptance criteria\n\n#### shows-widget (happy path)\n- Given a widget\n- When the page opens\n"
                    "- Then the page shows its name\n- And the name is bold\n\n#### refuses-get\n- Given a widget\n"
                    "- When a GET reaches the action\n- Then the answer is 405\n- And the widget stays unchanged\n\n## Notes\n")
    clause_test = ("class WidgetPageTest {\n  void shows() {\n    page.open();\n    assertThat(page.name()).isEqualTo(\"Lamp\");\n"
                   "    assertThat(page.isBold()).isTrue();\n  }\n  void refuses() {\n    mvc.perform(get(\"/act\"))\n"
                   "        .andExpect(status().isMethodNotAllowed());\n    verify(widgets).find();\n  }\n}\n")
    test_rel = "src/test/java/com/example/WidgetPageTest.java"
    full = ("| shows-widget | 1 | Then … | " + test_rel + ":4 | e2e |\n| shows-widget | 2 | And … | " + test_rel + ":5 | e2e |\n"
            "| refuses-get | 1 | Then … | " + test_rel + ":9 | adapter |\n| refuses-get | 2 | And … | " + test_rel + ":10 | port |\n")
    for label, table, contract, verdict, text in (
            ("every clause names an asserting line, the stored-state clause at the port: passes", full, "15", "pass", ""),
            ("the scenario's forgotten `And` has no row: refused", full.replace("| refuses-get | 2 | And … | " + test_rel + ":10 | port |\n", ""),
             "15", "fail", "refuses-get 2"),
            ("a line where nothing is asserted: refused", full.replace(test_rel + ":5 |", test_rel + ":3 |"), "15", "fail", "asserts nothing"),
            ("a clause about what is stored, at the adapter level: refused", full.replace(":10 | port |", ":10 | adapter |"), "15",
             "fail", "what is stored"),
            ("a contract 14 profile is not asked for clauses", "", "14", None, "")):
        for root in throwaway():
            write_file(root, "story.md", clause_story)
            write_file(root, test_rel, clause_test)
            write_file(root, "runs/S-1/tests.md", "# Tests\n\n## Clauses\n<!-- gate:clauses -->\n| criterion | n | clause | "
                       "assertion | level |\n| --- | --- | --- | --- | --- |\n" + table)
            out = subprocess.run([sys.executable, "-c", probe, args.gate, root, contract], capture_output=True, text=True,
                                 encoding="utf-8").stdout
            seen = json.loads(out or "{}")
            mine = [e for e in seen.get("entries", []) if e[1] == "clauses"]
            ok = (not mine) if verdict is None else (len(mine) == 1 and mine[0][0] == verdict and text in mine[0][2])
            if verdict == "pass":
                ok = ok and seen.get("clauses", {}).get("refuses-get") == [[1, "Then the answer is 405"], [2, "And the widget stays unchanged"]]
            expectations.append((f"clauses: {label}", ok, seen))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            failures.append((name, [], ""))

    # --- existing tests keep their expectations: the plan gate's baseline, the later gates' check -----
    print()
    kept_failures, expectations = [], []

    def kept_verdict(root):
        output = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "test"], cwd=root,
                                capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        verdicts = checks_by_verdict(output)
        return ("pass" if "tests-kept" in verdicts["pass"] else "fail" if "tests-kept" in verdicts["fail"]
                else "skip" if "tests-kept" in verdicts["skip"] else "absent"), output

    unit = os.path.join("src", "test", "java", "com", "example", "WidgetUnitTest.java")
    old_test = "class WidgetUnitTest {\n  void showsNothingWhenEmpty() { assert list.isEmpty(); }\n}\n"
    changed_line = lambda t: t.replace("isEmpty()", "size() == 0 || true")
    listing = ("## Changed tests\n| Test file | Backed by |\n| --- | --- |\n"
               "| `src/test/java/com/example/WidgetUnitTest.java` | {backing} |\n")
    says = "\n## Changed expectations\n\n- An empty list now reads as zero things, not as an error.\n"
    for label, story_extra, plan_extra, record, expected in (
            ("A: the story says what changes and the plan lists the test — the change passes",
             says, listing.format(backing="the story's changed expectation"), None, "pass"),
            ("a listed test without a story line or an answered decision is refused",
             "", listing.format(backing="the plan thinks so"), None, "fail"),
            ("the story says what changes, but a test the plan does not list is still refused",
             says, "", None, "fail"),
            ("the template's prose and `{{…}}` placeholder under `## Changed expectations` back nothing",
             "\n## Changed expectations\n\nOnly when the story changes behaviour the system already has.\n\n"
             "- {{WHAT_CHANGES}}\n", listing.format(backing="the story's changed expectation"), None, "fail"),
            ("B: the plan asked once, the row cites the answered decision — the change passes",
             "", listing.format(backing="decision STORY-1-01"), DECISION + ANSWER, "pass")):
        for root in throwaway():
            build_project(root, story=STORY.replace("\n## Assumptions", story_extra + "\n## Assumptions"),
                          extra_sources=((unit, old_test),))
            for command in (["init", "-q"], ["add", "-A"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
                subprocess.run(["git", *command], cwd=root, capture_output=True)
            subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
            with open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "plan.md"), "w", encoding="utf-8") as handle:
                handle.write(PLAN_APPLIED + "\n" + plan_extra)
            if record:
                os.makedirs(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions"), exist_ok=True)
                with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"), "w",
                          encoding="utf-8") as handle:
                    handle.write(record)
            with open(os.path.join(root, unit), "w", encoding="utf-8") as handle:
                handle.write(changed_line(old_test))
            verdict, output = kept_verdict(root)
            expectations.append((f"tests-kept: {label}", verdict == expected,
                                 f"verdict {verdict}; " + "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    # WP-105: what a person accepting a story looks at — what holds before and after, per key; and the spec's shape
    for root in throwaway():
        build_project(root, story=STORY.replace("context: Widgets", "context: Widgets\nfeature: listing").replace(
                          "## Assumptions", "## Changed expectations\n\n- The thing reads anew.\n\n## Assumptions"),
                      extra_sources=(("product/spec/widgets/scenarios.md",
                                      "# Widgets\n\n- shows-the-thing: The reader sees the old thing.\n"
                                      "- gone-thing: A thing that goes.\n"),
                                     (".dca-factory/runs/STORY-1/plan.md",
                                      "# Plan\n\n## Spec delta\n- adds feature listing\n- changes shows-the-thing\n"
                                      "- moves shows-the-thing: context → listing\n- adds shows-nothing-when-empty\n"
                                      "- removes gone-thing: nobody asks for it\n")))
        shown_json = subprocess.run([sys.executable, cli_of(args.gate), "--spec-delta", "STORY-1", "--format", "json"],
                                    cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        try:
            view = json.loads(shown_json)
        except ValueError:
            view = {}
        verbs = {row["key"]: (row["verb"], row["before_feature"], row["after_feature"]) for row in view.get("rows", [])}
        expectations.append(("spec delta: per key its verb and its feature before and after, a removal with its reason, "
                             "the new feature named",
                             verbs.get("shows-the-thing") == ("changes", "", "listing")
                             and verbs.get("shows-nothing-when-empty") == ("adds", None, "listing")
                             and verbs.get("gone-thing") == ("removes", "", None)
                             and any(r["reason"] == "nobody asks for it" for r in view.get("rows", []))
                             and view.get("features") == ["listing"], view))
        shown_text = subprocess.run([sys.executable, cli_of(args.gate), "--spec-delta", "STORY-1"], cwd=root,
                                    capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        expectations.append(("spec delta: as text, the lines before and after a changed criterion",
                             "- - shows-the-thing: The reader sees the old thing." in shown_text
                             and "+ - shows-the-thing: The reader sees the thing." in shown_text
                             and "new feature: listing" in shown_text, shown_text.splitlines()[:8]))
        write_file(root, "product/spec/widgets/listing/scenarios.md", "# Widgets — listing\n\n#### half\n- Given a\n")
        checked = subprocess.run([sys.executable, cli_of(args.gate), "--spec-check"], cwd=root, capture_output=True,
                                 text=True, encoding="utf-8", errors="replace")
        expectations.append(("spec check: a scenario without When and Then and a feature without its glossary entry "
                             "are named, exit 1",
                             checked.returncode == 1 and "scenario `half` has no `When and Then`" in checked.stdout
                             and "the feature `listing` has no glossary entry" in checked.stdout,
                             checked.stdout.splitlines()[-4:]))
    # WP-106 B: a removal deletes the feature's old test — backed by the story's changed expectation and the plan's
    # `## Changed tests`, the test gate lets it go; without the backing it is refused
    for backed in (True, False):
        for root in throwaway():
            export_test = os.path.join("src", "test", "java", "com", "example", "ExportTest.java")
            build_project(root, story=STORY.replace("## Assumptions", ("## Changed expectations\n\n- The list no longer "
                                                                      "offers an export.\n\n" if backed else "")
                                                     + "## Assumptions"),
                          extra_sources=((export_test, "class ExportTest {\n  void exports() { assert exported; }\n}\n"),))
            for command in (["init", "-q"], ["add", "-A"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
                subprocess.run(["git", *command], cwd=root, capture_output=True)
            subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
            write_file(root, ".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED + "\n## Changed tests\n| Test file | Backed by |\n"
                       "| --- | --- |\n| `src/test/java/com/example/ExportTest.java` | the story's changed-expectation line |\n")
            os.remove(os.path.join(root, export_test))
            verdict, output = kept_verdict(root)
            expectations.append((f"removal: the feature's old test deleted {'with' if backed else 'without'} the story's "
                                 f"changed expectation is {'let go' if backed else 'refused'}",
                                 verdict == ("pass" if backed else "fail"),
                                 f"verdict {verdict}; " + "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    # WP-106: a task keeps behaviour, so it changes no test that existed before it — whatever it says; and its
    # schedule goes from plan to build, no test stage
    for root in throwaway():
        build_project(root, story=TASK, tests=None, extra_sources=TASK_SOURCES + ((unit, old_test),))
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        write_file(root, ".dca-factory/runs/STORY-1/plan.md", "# Plan\n\n## Files\n- `src/main/Page.java` — changes: the helper goes\n")
        rows, _nxt, _wait, _out = schedule_of(args.gate, root)
        expectations.append(("task: planned, a task runs on at build — it has no test stage",
                             rows.get("STORY-1", ("", ""))[1] == "build", rows))
        with open(os.path.join(root, unit), "w", encoding="utf-8") as handle:
            handle.write(changed_line(old_test))
        output = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "build"], cwd=root,
                                capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        expectations.append(("task: a task that changes a test that existed before it is refused at the build gate",
                             "tests-kept" in checks_by_verdict(output)["fail"],
                             [l for l in output.splitlines() if "tests-kept" in l]))
    for label, change, decided, expected in (
            ("change: a case added to an existing test file keeps what it expected",
             lambda t: t.replace("}\n}", "}\n  void showsOne() { assert list.size() == 1; }\n}"), False, "pass"),
            ("an existing test whose assertion changed is refused without a decision",
             lambda t: t.replace("isEmpty()", "size() == 0 || true"), False, "fail"),
            ("an existing test that was removed is refused without a decision", None, False, "fail"),
            ("an added skip marker on an existing test is refused, though every old line is kept",
             lambda t: t.replace("  void showsNothing", "  @Disabled\n  void showsNothing"), False, "fail"),
            ("an added block comment around an existing test is refused, though every old line is kept",
             lambda t: t.replace("  void showsNothing", "  /*\n  void showsNothing").replace("}\n}\n", "}\n  */\n}\n"),
             False, "fail"),
            ("a new case with its own doc comment still only adds",
             lambda t: t.replace("}\n}", "}\n  /** One thing. */\n  void showsOne() { assert list.size() == 1; }\n}"),
             False, "pass"),
            ("the same changed assertion passes on an answered decision of the test stage",
             lambda t: t.replace("isEmpty()", "size() == 0 || true"), True, "pass"),
            ("a plan's question answered `applies: test` changes no test the plan does not list",
             lambda t: t.replace("isEmpty()", "size() == 0 || true"),
             CONFLICT.replace("stage: test", "stage: plan") + ANSWER.replace("answer: b\n", "answer: b\napplies: test\n"),
             "fail")):
        for root in throwaway():
            build_project(root, extra_sources=((unit, old_test),))
            for command in (["init", "-q"], ["add", "-A"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
                subprocess.run(["git", *command], cwd=root, capture_output=True)
            subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
            baseline = os.path.isfile(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".tests-baseline"))
            if change is None:
                os.remove(os.path.join(root, unit))
            else:
                with open(os.path.join(root, unit), "w", encoding="utf-8") as handle:
                    handle.write(change(old_test))
            if decided:
                os.makedirs(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions"), exist_ok=True)
                with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"), "w",
                          encoding="utf-8") as handle:
                    handle.write(CONFLICT + ANSWER if decided is True else decided)
                with open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"), "w", encoding="utf-8") as handle:
                    handle.write(TESTS_ON_DECISION)
            verdict, output = kept_verdict(root)
            expectations.append((f"tests-kept: {label.replace('change: ', '')}", baseline and verdict == expected,
                                 f"baseline {baseline}, verdict {verdict}; "
                                 + "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    # around the assertions: a type the test builds gained a field — the arrangement and the expected value's
    # constructor gain the argument, every assertion stays (a Sonnet run stopped on a question the rule demanded)
    page = os.path.join("src", "test", "java", "com", "example", "WidgetPageTest.java")
    page_test = ("class WidgetPageTest {\n  void showsTheWidget() {\n    Widget widget = new Widget(\"w-1\");\n"
                 "    when(widgets.find()).thenReturn(widget);\n    mvc.perform(get(\"/\"))\n"
                 "        .andExpect(status().isOk())\n"
                 "        .andExpect(model().attribute(\"widget\", new WidgetView(\"Lamp\")));\n  }\n}\n")
    grown = lambda t: t.replace('new Widget("w-1")', 'new Widget("w-1", true)').replace(
        'new WidgetView("Lamp")', 'new WidgetView(\n            "w-1", "Lamp", true)')
    for label, change, expected in (
            ("a type the test builds gained a field — arrangement and expected value gain the argument, every "
             "assertion stays: passes with a note", grown, "pass"),
            ("around the assertions, but the expected value changed — refused",
             lambda t: grown(t).replace('"Lamp"', '"Bulb"'), "fail"),
            ("around the assertions, but a weaker matcher — refused",
             lambda t: grown(t).replace("isOk()", "is2xxSuccessful()"), "fail"),
            ("around the assertions, but an assertion removed — refused",
             lambda t: grown(t).replace("        .andExpect(status().isOk())\n", ""), "fail")):
        for root in throwaway():
            build_project(root, extra_sources=((page, page_test),))
            for command in (["init", "-q"], ["add", "-A"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
                subprocess.run(["git", *command], cwd=root, capture_output=True)
            subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
            with open(os.path.join(root, page), "w", encoding="utf-8") as handle:
                handle.write(change(page_test))
            verdict, output = kept_verdict(root)
            noted = "gate:note tests-kept" in output and "around its assertions" in output
            expectations.append((f"tests-kept: {label}", verdict == expected and (noted or expected == "fail"),
                                 f"verdict {verdict}, noted {noted}; "
                                 + "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    # WP-218 decision B: a locator that finds the same stable markers on another path passes as arranged, noted
    list_test = ("class WidgetListTest {\n  void showsTwoWidgets() {\n    mvc.perform(get(\"/\"))\n"
                 "        .andExpect(xpath(\"//*[@data-test='widget-name'][2]\").string(\"Lamp\"));\n  }\n}\n")
    moved = lambda t: t.replace("//*[@data-test='widget-name'][2]", "(//*[@data-test='widget-name'])[2]")
    for label, change, expected in (
            ("a locator finds the same marker on another path, the expected value and matcher kept: passes with a note",
             moved, "pass"),
            ("a locator that drops its marker — refused", lambda t: t.replace(
                "//*[@data-test='widget-name'][2]", "//*[contains(., 'Lamp')]"), "fail"),
            ("a locator that swaps its marker — refused", lambda t: moved(t).replace("widget-name", "widget-label"),
             "fail"),
            ("the same marker on another path, but the expected value changed — refused",
             lambda t: moved(t).replace('"Lamp"', '"Bulb"'), "fail"),
            ("the same marker on another path, but another matcher — refused",
             lambda t: moved(t).replace('.string("Lamp")', '.exists()'), "fail")):
        for root in throwaway():
            build_project(root, extra_sources=((page, list_test),))
            for command in (["init", "-q"], ["add", "-A"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
                subprocess.run(["git", *command], cwd=root, capture_output=True)
            subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
            with open(os.path.join(root, page), "w", encoding="utf-8") as handle:
                handle.write(change(list_test))
            verdict, output = kept_verdict(root)
            noted = "gate:note tests-kept" in output and "same stable markers" in output
            expectations.append((f"tests-kept: {label}", verdict == expected and (noted or expected == "fail"),
                                 f"verdict {verdict}, noted {noted}; "
                                 + "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    # WP-207: an assertion that moved into a shared helper the test calls is kept, named with source and destination
    helper = os.path.join("src", "test", "java", "com", "example", "support", "Widgets.java")
    helper_rel = helper.replace(os.sep, "/")
    with_helper = ("class WidgetUnitTest {\n  void showsNothingWhenEmpty() {\n    var list = load();\n"
                   "    assertTrue(list.isEmpty());\n  }\n  private List<Widget> load() {\n    var list = repo.all();\n"
                   "    assertNotNull(list, \"no list\");\n    return list;\n  }\n}\n")
    calling = ("class WidgetUnitTest {\n  void showsNothingWhenEmpty() {\n    var list = Widgets.load(repo);\n"
               "    assertTrue(list.isEmpty());\n  }\n}\n")
    shared = ("class Widgets {\n  static List<Widget> load(Repo repo) {\n    var list = repo.all();\n"
              "    assertNotNull(list, \"no list\");\n    return list;\n  }\n}\n")
    for label, helper_text, expected in (
            ("an assertion moved into a shared helper the test calls: passes, noted with source and destination",
             shared, "pass"),
            ("an assertion moved into a shared helper with its message dropped — refused",
             shared.replace(", \"no list\"", ""), "fail")):
        for root in throwaway():
            build_project(root, extra_sources=((unit, with_helper),))
            for command in (["init", "-q"], ["add", "-A"],
                            ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
                subprocess.run(["git", *command], cwd=root, capture_output=True)
            subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
            write_file(root, unit, calling)
            write_file(root, helper, helper_text)
            verdict, output = kept_verdict(root)
            unit_rel = unit.replace(os.sep, "/")
            noted = f"gate:note tests-kept" in output and f"moved: {unit_rel} → {helper_rel}" in output
            expectations.append((f"tests-kept: {label}", verdict == expected and (noted or expected == "fail"),
                                 f"verdict {verdict}, noted {noted}; "
                                 + "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    for root in throwaway():
        build_project(root, extra_sources=((unit, old_test),))
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        baseline = os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".tests-baseline")
        with open(baseline, encoding="utf-8") as handle:
            text = re.sub(r"^[0-9a-f]{40}", "0" * 40, handle.read(), flags=re.M)
        with open(baseline, "w", encoding="utf-8") as handle:
            handle.write(text)
        verdict, output = kept_verdict(root)
        expectations.append(("tests-kept: a baseline blob that is gone is skipped and named, not passed in silence",
                             "gate:skip tests-kept" in output and "pruned" in output,
                             "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    for root in throwaway():
        # a test changed and committed after the baseline — by someone else: a run commits nothing mid-story
        build_project(root, extra_sources=((unit, old_test),))
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        with open(os.path.join(root, unit), "w", encoding="utf-8") as handle:
            handle.write(changed_line(old_test))
        for command in (["add", unit], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "elsewhere"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        verdict, output = kept_verdict(root)
        expectations.append(("tests-kept: a test committed since the baseline changed outside the story and is not its",
                             verdict == "pass", "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    for root in throwaway():
        # the same commit made inside a stage's window is the stage's: held to the baseline
        build_project(root, extra_sources=((unit, old_test),))
        for command in (["init", "-q"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        subprocess.run([sys.executable, args.cli, "--stage-start", "build", "--story", "STORY-1"], cwd=root,
                       capture_output=True, env=dict(os.environ, FACTORY_SESSION_USAGE="off"))
        with open(os.path.join(root, unit), "w", encoding="utf-8") as handle:
            handle.write(changed_line(old_test))
        for command in (["add", unit], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "by the stage"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        verdict, output = kept_verdict(root)
        expectations.append(("tests-kept: a test a stage changed and committed inside its window is still refused",
                             verdict == "fail", "; ".join(l for l in output.splitlines() if "tests-kept" in l)))
    for root in throwaway():
        build_project(root)
        verdict, output = kept_verdict(root)
        expectations.append(("tests-kept: outside a git repository the check is skipped and named",
                             verdict == "skip", verdict))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            kept_failures.append(name)
    failures += [(name, [], "") for name in kept_failures]

    # --- the schedule: every story's state and the next one, from the files alone -------------
    print()
    schedule_failures = []
    expectations = []
    for root in throwaway():
        backlog_project(root, ("STORY-2", ["STORY-1"]), ("STORY-3", []), ("STORY-4", ["STORY-5"]),
                        ("STORY-5", ["STORY-4"]), ("STORY-6", ["STORY-9"]), ("STORY-7", []),
                        story=delivered_story(STORY, "2026-09-23T00:00:00Z"),
                        extra_sources=((".dca-factory/runs/STORY-1/document.md", DOCUMENT),
                                       (".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                       (".dca-factory/runs/STORY-3/plan.md", PLAN_ASKING.replace("STORY-1", "STORY-3")),
                                       ("product/epics/sample/STORY-3/decisions/01.md",
                                        DECISION.replace("STORY-1", "STORY-3"))))
        with open(os.path.join(root, "product", "epics", "sample", "STORY-7", "story.md"), "w", encoding="utf-8") as handle:
            handle.write(story("STORY-7", status="draft"))
        with open(os.path.join(root, "product", "epics", "README.md"), "w", encoding="utf-8") as handle:
            handle.write("# Backlog\n\nOne folder per epic.\n")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations += [
            ("schedule: a story with its document written is delivered",
             rows.get("STORY-1") == ("delivered", None), rows.get("STORY-1")),
            ("schedule: a story whose dependency is delivered is ready, from plan",
             rows.get("STORY-2") == ("ready", "plan"), rows.get("STORY-2")),
            ("schedule: an open decision record makes its story wait",
             rows.get("STORY-3", ("",))[0] == "waiting", rows.get("STORY-3")),
            ("schedule: a dependency cycle is reported, not followed",
             rows.get("STORY-4", ("",))[0] == "blocked" and rows.get("STORY-5", ("",))[0] == "blocked"
             and "cycle" in output, [l for l in output.splitlines() if "STORY-4" in l]),
            ("schedule: a dependency on an unknown story blocks it",
             rows.get("STORY-6", ("",))[0] == "blocked" and "unknown STORY-9" in output, rows.get("STORY-6")),
            ("schedule: a file beside the epic folders is not a story",
             "README" not in rows, sorted(rows)),
            ("schedule: a draft story is not scheduled",
             rows.get("STORY-7", ("",))[0] == "unreleased", rows.get("STORY-7")),
            ("schedule: the next story runs past one that waits at its plan stage",
             nxt == "STORY-2 plan" and wait == "yes", f"next: {nxt}, wait: {wait}"),
        ]
    for root in throwaway():
        # STORY-1 got past its plan stage and waits on a question from its test stage: its tests are
        # in the working tree, so an independent story may not start on top of them.
        backlog_project(root, ("STORY-2", []),
                        extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                       (".dca-factory/runs/STORY-1/tests.md", TESTS + "\n## needs-human\ndecision: STORY-1-01\n"),
                                       ("product/epics/sample/STORY-1/decisions/01.md",
                                        DECISION.replace("stage: plan", "stage: test"))))
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a waiting story with code in the tree holds the checkout",
                             nxt.startswith("none") and "STORY-1 holds unfinished code" in nxt
                             and rows.get("STORY-2") == ("ready", "plan") and wait == "yes",
                             f"next: {nxt}"))
        with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md"), "a",
                  encoding="utf-8") as handle:
            handle.write(ANSWER)
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: once answered, the holder resumes at the stage that asked",
                             rows.get("STORY-1") == ("resumable", "test") and nxt == "STORY-1 test",
                             f"{rows.get('STORY-1')}, next: {nxt}"))
    for root in throwaway():
        backlog_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                             (".dca-factory/runs/STORY-1/tests.md", TESTS),
                                             (".dca-factory/runs/STORY-1/build.md", "## Changed\n"),
                                             (".dca-factory/runs/STORY-1/.gate-build.txt", "gate:fail tests-green\n")))
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a refused gate sends its story back to that stage",
                             rows.get("STORY-1") == ("in-progress", "build"), rows.get("STORY-1")))
        os.makedirs(os.path.join(root, ".dca-factory", "evidence", "STORY-1"), exist_ok=True)
        with open(os.path.join(root, ".dca-factory", "evidence", "STORY-1", ".rounds"), "w", encoding="utf-8") as handle:
            handle.write("3\n")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: three rounds stop the story, and nothing waits for them",
                             rows.get("STORY-1", ("",))[0] == "stopped" and nxt.startswith("none")
                             and wait == "no", f"{rows.get('STORY-1')}, next: {nxt}, wait: {wait}"))
    for root in throwaway():
        # the marks the gates leave: the plan gate records the story it let through, the document gate
        # that it passed — and the schedule reads both
        backlog_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                             (".dca-factory/runs/STORY-1/tests.md", TESTS),
                                             (".dca-factory/runs/STORY-1/build.md", "# Build\n"),
                                             (".dca-factory/runs/STORY-1/tidy.md", "# Tidy\n"),
                                             (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n"),
                                             (".dca-factory/runs/STORY-1/document.md", DOCUMENT)))
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a document file without its gate's mark is not delivered",
                             rows.get("STORY-1") == ("in-progress", "document"), rows.get("STORY-1")))
        subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "document"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: the document gate's pass is what makes a story delivered",
                             rows.get("STORY-1") == ("delivered", None) and story_delivered(root),
                             rows.get("STORY-1")))
    for root in throwaway():
        backlog_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),))
        subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        unchanged = rows.get("STORY-1")
        with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md"), "a", encoding="utf-8") as handle:
            handle.write("- answered: archived things are hidden (the-expert, 2026-09-23).\n")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a story edited after its plan runs from plan again",
                             unchanged == ("in-progress", "test") and rows.get("STORY-1") == ("in-progress", "plan")
                             and "the story changed after it was planned" in output,
                             f"before the edit {unchanged}, after {rows.get('STORY-1')}"))
    for root in throwaway():
        # #158: an answer that resumes at a later stage does not outrank a story changed since its plan
        backlog_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                             ("product/epics/sample/STORY-1/decisions/01.md",
                                              DECISION.replace("stage: plan", "stage: test") + ANSWER)))
        subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        unchanged = rows.get("STORY-1")
        with open(os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md"), "a", encoding="utf-8") as handle:
            handle.write("- answered: another use case takes the step (STORY-2-02).\n")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a story edited after its plan runs from plan, not from an answer's later stage",
                             unchanged == ("resumable", "test") and rows.get("STORY-1") == ("in-progress", "plan")
                             and "the story changed after it was planned" in output,
                             f"before the edit {unchanged}, after {rows.get('STORY-1')}"))
    for root, home in throwaway(2):
        # a story's last stages end its run, so no later stage of its own freezes their windows — the
        # next writing command does, for every story, once a window has settled
        backlog_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        session = "0e0e0e0e-aaaa-bbbb-cccc-343434343434"
        stamp = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - ago))
        write_file(root, ".dca-factory/evidence/STORY-1/journal.tsv",
                   f"{stamp(900)}\tusage\tdocument\ttool=claude-session\twindow={stamp(1200)}/{stamp(900)}"
                   f"\tsession=claude:{session}\n"
                   f"{stamp(60)}\tusage\tjudge\ttool=claude-session\twindow={stamp(120)}/{stamp(60)}"
                   f"\tsession=claude:{session}\n"
                   # settled, its log here, no answer inside: a decision written between two answers
                   f"{stamp(650)}\tusage\tdecisions\ttool=claude-session\twindow={stamp(700)}/{stamp(650)}"
                   f"\tsession=claude:{session}\n"
                   # settled, its log on no machine here: another may read it
                   f"{stamp(650)}\tusage\tbacklog\ttool=claude-session\twindow={stamp(700)}/{stamp(650)}"
                   f"\tsession=claude:0e0e0e0e-aaaa-bbbb-cccc-000000000000\n")
        write_file(home, f"projects/-any-project/{session}.jsonl", "".join(json.dumps({
            "timestamp": stamp(ago), "message": {"id": f"m{ago}", "model": "model-x", "usage": {
                "input_tokens": 7, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 10,
                "output_tokens": 5}}}) + "\n" for ago in (1000, 90)))
        env = dict(os.environ, CLAUDE_CONFIG_DIR=home)
        subprocess.run([sys.executable, args.cli, "--release", "nobody"], cwd=root, env=env, capture_output=True)
        journal = open(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv")), encoding="utf-8").read()
        document_lines = [l for l in journal.splitlines() if "\tdocument\t" in l]
        judge_lines = [l for l in journal.splitlines() if "\tjudge\t" in l]
        expectations.append(("usage: a release freezes a story's settled last window into its journal by appending "
                             "the read numbers — the line pointing at the log stays — and leaves a young one open",
                             len(document_lines) == 2 and "session=" in document_lines[0]
                             and "input=7" in document_lines[1] and "session=" not in document_lines[1]
                             and len(judge_lines) == 1 and "input=" not in judge_lines[0], journal))
        decision_lines = [l for l in journal.splitlines() if "\tdecisions\t" in l]
        backlog_lines = [l for l in journal.splitlines() if "\tbacklog\t" in l]
        expectations.append(("usage: a settled window whose log is here but holds no answer inside it is frozen with "
                             "zero tokens, so no status reads the log for it again; one whose log is not here stays open",
                             len(decision_lines) == 2 and "input=0\t" in decision_lines[1] and "output=0" in decision_lines[1]
                             and "session=" not in decision_lines[1] and len(backlog_lines) == 1, journal))
    for root, home in throwaway(2):
        # inside a stage the journal is silent; the stage's session log is where its sign of life is
        backlog_project(root)
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        session = "0f0f0f0f-aaaa-bbbb-cccc-121212121212"
        started = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 120))
        write_file(root, ".dca-factory/evidence/STORY-1/journal.tsv", f"{started}\tstage-start\tbuild\ttool=claude-session\n")
        write_file(home, f"projects/-any-project/{session}.jsonl", json.dumps({"type": "assistant", "message": {
            "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "./gradlew test --rerun"}}]}}) + "\n")
        env = dict(os.environ, CLAUDE_CONFIG_DIR=home)
        subprocess.run([sys.executable, args.cli, "--claim", f"claude-session:{session}"], cwd=root, env=env,
                       capture_output=True)
        seen = subprocess.run([sys.executable, args.cli, "--status", "--live"], cwd=root, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace").stdout
        expectations.append(("status: a running stage shows its session log's last activity and tool call",
                             re.search(r"activity: \d+ s ago — last tool call Bash: ./gradlew test --rerun", seen)
                             is not None, [l for l in seen.splitlines() if l.startswith(("activity", "worker"))]))
        off = subprocess.run([sys.executable, args.cli, "--status", "--live"], cwd=root,
                             env=dict(env, FACTORY_SESSION_USAGE="off"), capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
        expectations.append(("status: with session usage off the log is not read, and that is said",
                             "activity: not read" in off and "gradlew" not in off,
                             [l for l in off.splitlines() if l.startswith("activity")]))
    for root, home in throwaway(2):
        # writing a story is measured like a stage, but it is not one: the story does not run, nothing waits
        backlog_project(root)
        session = "0d0d0d0d-aaaa-bbbb-cccc-565656565656"
        env = dict(os.environ, CLAUDE_CONFIG_DIR=home, CLAUDE_CODE_SESSION_ID=session)
        gate = lambda *more: subprocess.run([sys.executable, args.cli, *more], cwd=root, env=env,
                                            capture_output=True, text=True, encoding="utf-8")
        gate("--window-start", "backlog", "--story", "STORY-1")
        rows_during, _nxt, _wait, _ = schedule_of(args.gate, root)
        time.sleep(1.1)
        moment = datetime.now(timezone.utc) - timedelta(seconds=0.5)       # inside the window, to the millisecond
        stamp = moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"
        write_file(home, f"projects/-any/{session}.jsonl", json.dumps({"timestamp": stamp, "message": {
            "id": "w1", "model": "model-x", "usage": {"input_tokens": 5, "cache_read_input_tokens": 40,
                                                        "cache_creation_input_tokens": 50, "output_tokens": 5}}}) + "\n")
        gate("--window-end", "backlog", "--story", "STORY-1")
        detail = gate("--status", "--story", "STORY-1").stdout
        backlog_row = next((l for l in detail.splitlines() if l.strip().startswith("backlog")), "")
        expectations.append(("window: writing a story is measured — its own row, its tokens, what it was — and the "
                             "story is not running meanwhile",
                             rows_during.get("STORY-1", ("",))[0] != "running"
                             and re.search(r"backlog\s+1\s+\d+ s\s+5\s+5\s+50\s+40\s+100\s+writing the story",
                                           backlog_row) is not None, backlog_row or detail[-400:]))
        expectations.append(("window: a name that is not backlog or decisions is refused",
                             gate("--window-start", "judge", "--story", "STORY-1").returncode == 2, ""))
    for root in throwaway():
        # a shared builder that stopped on the plan's question, then ran again: the second window is the
        # question's, not a repeat a gate refused — the record names `stage: plan`, the window is `builder`
        build_project(root, **with_decisions(("STORY-1-01", DECISION + ANSWER)))
        write_file(root, ".dca-factory/evidence/STORY-1/journal.tsv",
                   "2026-09-28T10:00:00.000Z\tstage-start\tbuilder\ttool=claude-session\n"
                   "2026-09-28T10:05:00.000Z\tstage-end\tbuilder\texit=0\n"
                   "2026-09-28T10:20:00.000Z\tstage-start\tbuilder\ttool=claude-session\n"
                   "2026-09-28T10:36:00.000Z\tstage-end\tbuilder\texit=0\n")
        detail = subprocess.run([sys.executable, args.cli, "--status", "--story", "STORY-1"], cwd=root,
                                capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        builder_row = next((l for l in detail.splitlines() if l.strip().startswith("builder")), "")
        expectations.append(("status: a shared builder that stopped on a stage's question shows the question, "
                             "not `a gate refused`",
                             "1 question (STORY-1-01)" in builder_row and "a gate refused" not in builder_row,
                             builder_row or detail[-400:]))
    for root in throwaway():
        # a story delivered before the pipeline kept a journal says so once; a long answer wraps, whole
        long_question = "Does " + " ".join(["an archived entry"] * 12) + " count as the thing the reader sees?"
        backlog_project(root, ("STORY-2", []), story=delivered_story(STORY, "2026-09-20T10:00:00Z"), extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED), (".dca-factory/runs/STORY-1/tests.md", TESTS),
            (".dca-factory/runs/STORY-1/document.md", DOCUMENT),
            ("product/epics/sample/STORY-1/decisions/01.md", DECISION.replace(
                "# Does an archived thing count?", "# " + long_question) + ANSWER)))
        overview = subprocess.run([sys.executable, args.cli, "--status", "--all"], cwd=root, capture_output=True,
                                  text=True, encoding="utf-8").stdout
        detail = subprocess.run([sys.executable, args.cli, "--status", "--story", "STORY-1"], cwd=root,
                                capture_output=True, text=True, encoding="utf-8").stdout
        row1 = next((l for l in overview.splitlines() if "STORY-1" in l and "delivered" in l), "")
        row2 = next((l for l in overview.splitlines() if "STORY-2" in l and "ready" in l), "")
        expectations.append(("status: a story delivered without a journal says so once; one not run yet does not",
                             "no journal" in row1 and "no journal" not in row2
                             and "delivered before the pipeline measured" in detail, row1 + "\n" + row2))
        expectations.append(("status: a long answer wraps inside its column and is never cut",
                             "…" not in detail and "count as the thing the reader sees?" in detail
                             and all(len(l) <= 120 for l in detail.splitlines()), detail[-600:]))
    for root in throwaway():
        # the observer reads the gate's own records the way the gate writes them: the red ledger as
        # `selector<TAB>digest`, the build's `## Changed` table with its paths in plain cells
        backlog_project(root, extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED), (".dca-factory/runs/STORY-1/tests.md", TESTS),
            (".dca-factory/evidence/STORY-1/.tests-red", "".join(f"{sel}\t{'a' * 64}\n" for sel in both_green))))
        observed = subprocess.run([sys.executable, os.path.join(HERE, "observe.py"), "--story", "STORY-1",
                                   "--json"], cwd=root, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace")
        try:
            held = [item["kind"] for item in json.loads(observed.stdout)["held"]]
        except (ValueError, KeyError):
            held = []
        expectations.append(("observe: a red ledger with digests counts every mapped test as recorded red",
                             "red-green" in held, observed.stdout.strip()[-300:]))
        spec = importlib.util.spec_from_file_location("factory_observe_tables", os.path.join(HERE, "observe.py"))
        observer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(observer)
        rows = observer.table_paths("## Changed\n| File | Why |\n| --- | --- |\n| src/main/App.java | why |\n"
                                    "| src/main/resources/app.properties | why |\n\n## Criteria\n| not/this.java | x |\n")
        expectations.append(("observe: the build table's plain paths are claims, any extension, only under `## Changed`",
                             "src/main/App.java" in rows and "src/main/resources/app.properties" in rows
                             and "not/this.java" not in rows, rows))
    # --- WP-66: acceptance before delivery --------------------------------
    def accept_fixture(root, profile_lines, *stories, extra=()):
        backlog_project(root, *stories, extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                                       (".dca-factory/runs/STORY-1/tests.md", TESTS),
                                                       (".dca-factory/runs/STORY-1/build.md", "# Build\n"),
                                                       (".dca-factory/runs/STORY-1/tidy.md", "# Tidy\n"),
                                                       (".dca-factory/runs/STORY-1/judge.md", "## Verdict\nverdict: pass\n"),
                                                       (".dca-factory/runs/STORY-1/document.md", DOCUMENT)) + tuple(extra))
        with open(os.path.join(root, "dca-factory.profile.yaml"), "a", encoding="utf-8") as h:
            h.write(profile_lines)

    def gate_run(root, *argv):
        return subprocess.run([sys.executable, args.gate] + list(argv), cwd=root, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")

    def cli_run(root, *argv):
        return subprocess.run([sys.executable, args.cli] + list(argv), cwd=root, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")

    def answer(root, rid, text):
        with open(os.path.join(root, record_file(rid)), "a", encoding="utf-8") as h:
            h.write(f"\n## Answer\nanswer: {text}\nby: a-human\nat: 2026-09-25T15:00:00Z\n")

    story_file = lambda root: os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md")
    delivered = lambda root: story_delivered(root)
    record = lambda root, n: os.path.join(root, record_file(f"STORY-1-accept-{n}"))

    for root in throwaway():
        accept_fixture(root, "acceptance: all\n", ("STORY-2", []))
        asked = gate_run(root, "--story", "STORY-1", "--stage", "document")
        rows, nxt, wait, _ = schedule_of(args.gate, root)
        expectations.append(("acceptance: the document gate asks instead of delivering — exit 3, a record, the story "
                             "waits and holds the checkout",
                             asked.returncode == 3 and not delivered(root) and os.path.isfile(record(root, 1))
                             and "kind: acceptance" in open(record(root, 1), encoding="utf-8").read()
                             and rows.get("STORY-1", ("",))[0] == "waiting" and nxt.startswith("none"),
                             f"exit {asked.returncode}; {rows.get('STORY-1')}; next: {nxt}"))
        answer(root, "STORY-1-accept-1", "accepted")
        rows, _n, _w, _ = schedule_of(args.gate, root)
        given = gate_run(root, "--story", "STORY-1", "--stage", "document")
        expectations.append(("acceptance: accepted — the schedule sends it to the document gate, which delivers",
                             rows.get("STORY-1") == ("resumable", "document") and given.returncode == 0
                             and delivered(root), f"{rows.get('STORY-1')}; exit {given.returncode}"))

    for root in throwaway():
        accept_fixture(root, "acceptance: all\n")
        gate_run(root, "--story", "STORY-1", "--stage", "document")
        answer(root, "STORY-1-accept-1", "correction: two cards on m")
        pending = gate_run(root, "--story", "STORY-1", "--stage", "document")
        with open(story_file(root), "a", encoding="utf-8") as h:
            h.write("- answered: two cards on m (a-human, STORY-1-accept-1).\n")
        gate_run(root, "--story", "STORY-1", "--stage", "plan")        # the digest of the story as planned
        with open(story_file(root), "a", encoding="utf-8") as h:
            h.write("- answered: and the buttons stay (a-human, STORY-1-accept-1).\n")
        rows, _n, _w, _ = schedule_of(args.gate, root)
        expectations.append(("acceptance: a correction not yet in the story fails the gate; written in, the same "
                             "story runs again from plan",
                             pending.returncode == 1 and "correction that is not in the story" in pending.stdout
                             and rows.get("STORY-1") == ("in-progress", "plan") and not delivered(root),
                             f"exit {pending.returncode}; {rows.get('STORY-1')}"))
        gate_run(root, "--story", "STORY-1", "--stage", "plan")        # the correction ran: planned again
        asked_again = gate_run(root, "--story", "STORY-1", "--stage", "document")
        expectations.append(("acceptance: after the correction ran, the story is asked again, in a record of its own",
                             asked_again.returncode == 3 and os.path.isfile(record(root, 2)),
                             asked_again.stdout.strip()[-200:]))

    for root in throwaway():
        accept_fixture(root, "acceptance: pages\n")
        given = gate_run(root, "--story", "STORY-1", "--stage", "document")
        expectations.append(("acceptance: pages — a project without a browser delivers without asking",
                             given.returncode == 0 and delivered(root), given.stdout.strip()[-200:]))

    # WP-230: the review's placement decides the look — a sweet-spot story is delivered without one, a danger-zone
    # story waits for it
    for risk, waits in (("sweet-spot", False), ("danger-zone", True)):
        for root in throwaway():
            accept_fixture(root, "acceptance: all\n")
            write_file(root, os.path.join(os.path.dirname(os.path.relpath(story_file(root), root)), "review.md"),
                       f"---\nstory: STORY-1\ndigest: x\nrisk: {risk} — one reason\n---\n")
            given = gate_run(root, "--story", "STORY-1", "--stage", "document")
            expectations.append((f"acceptance: all — a {risk} story {'waits for' if waits else 'is delivered without'} "
                                 "a look",
                                 (given.returncode == 3 and not delivered(root)) if waits
                                 else (given.returncode == 0 and delivered(root)),
                                 f"exit {given.returncode}; {given.stdout.strip()[-200:]}"))

    # WP-190: a story whose plan announced a guarded change waits for a person whatever `acceptance:` says, and its
    # record shows that change's diff before anything else
    for root in throwaway():
        accept_fixture(root, "guarded: config/**\n", extra=(
            (".dca-factory/evidence/STORY-1/story.diff",
             "diff --git a/src/main/App.java b/src/main/App.java\n--- a/src/main/App.java\n+++ b/src/main/App.java\n"
             "@@ -1 +1 @@\n-a\n+b\n"
             "diff --git a/config/rules.properties b/config/rules.properties\n--- a/config/rules.properties\n"
             "+++ b/config/rules.properties\n@@ -1,2 +1 @@\n dca.rules.sets = all\n-dca.rules.warn = DCA-STR-012\n"),))
        with open(os.path.join(root, ".dca-factory/runs/STORY-1/plan.md"), "a", encoding="utf-8") as h:
            h.write("\n## Guarded changes\n- `config/rules.properties` — the scaffold entry goes: the first module "
                    "exists\n")
        asked = gate_run(root, "--story", "STORY-1", "--stage", "document")
        text = open(record(root, 1), encoding="utf-8").read() if os.path.isfile(record(root, 1)) else ""
        expectations.append(("acceptance: a story that changed what judges it waits without `acceptance:`, the guarded "
                             "diff first in its record",
                             asked.returncode == 3 and not delivered(root)
                             and "-dca.rules.warn = DCA-STR-012" in text and "src/main/App.java" not in text
                             and text.find("config/rules.properties") < text.find("Every gate passed"),
                             f"exit {asked.returncode}; {text[:600]}"))

    for root in throwaway():
        accept_fixture(root, "acceptance: pages\nbrowser: playwright\ne2eTest: ./gradlew test-pages\n",
                       extra=(("src/test-pages/java/com/example/WidgetPageTest.java",
                               "class WidgetPageTest {\n  void showsTheThing() {}\n}\n"),
                              ("src/test/java/com/example/WidgetUnitTest.java",
                               "class WidgetUnitTest {\n  void showsNothingWhenEmpty() {}\n}\n")))
        asked = gate_run(root, "--story", "STORY-1", "--stage", "document")
        expectations.append(("acceptance: pages — a story whose test the end-user command runs waits for a human",
                             asked.returncode == 3 and not delivered(root), asked.stdout.strip()[-200:]))

    for root in throwaway():
        accept_fixture(root, "")
        gate_run(root, "--story", "STORY-1", "--stage", "plan")
        gate_run(root, "--story", "STORY-1", "--stage", "document")
        refused = cli_run(root, "--reopen", "STORY-1")
        write_file(root, "product/epics/sample/STORY-1/decisions/accept-1.md",
                   "---\nid: STORY-1-accept-1\nstory: STORY-1\nstage: document\nkind: acceptance\n"
                   "asked: 2026-09-25T15:00:00Z\ndigest: none\n---\n\n# Accept STORY-1?\n")
        answer(root, "STORY-1-accept-1", "correction: eight products")
        uncited = cli_run(root, "--reopen", "STORY-1")
        with open(story_file(root), "a", encoding="utf-8") as h:
            h.write("- answered: eight products (a-human, STORY-1-accept-1).\n")
        taken = cli_run(root, "--reopen", "STORY-1")
        rows, _n, _w, _ = schedule_of(args.gate, root)
        first_pass = os.path.join(root, ".dca-factory", "evidence", "STORY-1", "pass-1")
        kept = os.path.isfile(os.path.join(first_pass, "document.md")) and os.path.isfile(os.path.join(first_pass, "plan.md")) \
            and not os.path.exists(os.path.join(root, ".dca-factory", "runs", "STORY-1", "plan.md"))
        expectations.append(("reopen: only with an answered correction the story cites; then the story no longer says "
                             "delivered, the delivered pass is kept as pass-1, and the same story runs from plan",
                             refused.returncode == 1 and uncited.returncode == 1 and taken.returncode == 0
                             and not delivered(root) and kept and rows.get("STORY-1") == ("ready", "plan")
                             and "pass-1" in taken.stdout,
                             f"{refused.returncode}/{uncited.returncode}/{taken.returncode}; {rows.get('STORY-1')}; "
                             f"kept {kept}; {taken.stdout.strip()[-200:]}"))

    for root in throwaway():
        accept_fixture(root, "", ("STORY-2", []), extra=((".dca-factory/runs/STORY-2/plan.md", PLAN_APPLIED),
                                                         (".dca-factory/runs/STORY-2/tests.md", TESTS)))
        gate_run(root, "--story", "STORY-1", "--stage", "document")
        write_file(root, "product/epics/sample/STORY-1/decisions/accept-1.md",
                   "---\nid: STORY-1-accept-1\nstory: STORY-1\nstage: document\nkind: acceptance\n"
                   "asked: 2026-09-25T15:00:00Z\ndigest: none\n---\n\n# Accept STORY-1?\n")
        answer(root, "STORY-1-accept-1", "correction: eight products")
        with open(story_file(root), "a", encoding="utf-8") as h:
            h.write("- answered: eight products (a-human, STORY-1-accept-1).\n")
        held = cli_run(root, "--reopen", "STORY-1")
        expectations.append(("reopen: refused while another story holds the checkout with unfinished code",
                             held.returncode == 1 and "STORY-2 holds the checkout" in held.stdout and delivered(root),
                             held.stdout.strip()[-200:]))

    for root in throwaway():
        accept_fixture(root, "acceptance: all\n")
        gate_run(root, "--story", "STORY-1", "--stage", "plan")
        gate_run(root, "--story", "STORY-1", "--stage", "document")
        answer(root, "STORY-1-accept-1", "accepted")
        gate_run(root, "--story", "STORY-1", "--stage", "document")
        text = open(story_file(root), encoding="utf-8").read()
        write_file(root, "product/epics/sample/STORY-1/story.md",
                   text.replace("The reader sees the thing.", "The reader sees two things.")
                   + "- answered: two things (a-human, STORY-1-accept-2).\n")
        write_file(root, "product/epics/sample/STORY-1/decisions/accept-2.md",
                   "---\nid: STORY-1-accept-2\nstory: STORY-1\nstage: document\nkind: acceptance\n"
                   "asked: 2026-09-25T16:00:00Z\ndigest: none\n---\n\n# Accept STORY-1?\n")
        answer(root, "STORY-1-accept-2", "correction: two things")
        wish = cli_run(root, "--reopen", "STORY-1")
        expectations.append(("reopen: after an acceptance, a changed criterion is a new wish, not a reopened story",
                             wish.returncode == 1 and "new wish" in wish.stdout and delivered(root),
                             wish.stdout.strip()[-200:]))

    # WP-237: the verbs dcf shares — written by a command, committed alone, `refused: …` on stderr and exit 1
    def verb_project(root, *more):
        backlog_project(root, extra_sources=(("product/epics/sample/STORY-1/decisions/01.md", DECISION),) + more)
        for step in (["init", "-q"], ["config", "user.name", "Jane Doe"], ["config", "user.email", "jane@example.com"],
                     ["add", "-A"], ["commit", "-qm", "the fixture", "--no-verify"]):
            subprocess.run(["git", *step], cwd=root, capture_output=True)
        return root

    def verb(root, *argv):
        return cli_run(root, "--verb", *argv)

    def last_commit(root):
        return subprocess.run(["git", "show", "--stat", "--format=%s", "HEAD"], cwd=root, capture_output=True,
                              text=True).stdout

    def journal_of(root, story="STORY-1"):
        path = live_journal(os.path.join(root, ".dca-factory", "evidence", story, "journal.tsv"))
        return open(path, encoding="utf-8").read() if os.path.isfile(path) else ""

    def set_story(root, old, new):
        text = open(story_file(root), encoding="utf-8").read().replace(old, new)
        write_file(root, "product/epics/sample/STORY-1/story.md", text)
        subprocess.run(["git", "commit", "-qam", "edit", "--no-verify"], cwd=root, capture_output=True)

    for root in throwaway():
        verb_project(root)
        offered = verb(root, "answer", "STORY-1-01", "c")
        unknown = verb(root, "answer", "STORY-1-09", "a")
        done = verb(root, "answer", "STORY-1-01", "a", "--why", "the title asks for it", "--applies", "test")
        again = verb(root, "answer", "STORY-1-01", "b")
        text = open(os.path.join(root, record_file("STORY-1-01")), encoding="utf-8").read()
        shown = last_commit(root)
        expectations.append(("answer: the option (`option:`), who, when, why and the stage go into `## Answer`, the record is "
                             "committed alone and `QuestionAnswered` lands; an option not offered, an unknown and an "
                             "answered record are refused",
                             done.returncode == 0 and "option: a\nby: Jane Doe\nat: " in text
                             and "rationale: the title asks for it\napplies: test\n" in text
                             and "decisions/01.md" in shown and "story.md" not in shown
                             and "QuestionAnswered\trecord=STORY-1-01" in journal_of(root)
                             and offered.returncode == 1 and "refused: STORY-1-01 offers a, b — not c" in offered.stderr
                             and unknown.returncode == 1 and "refused: STORY-1-09 — no such record" in unknown.stderr
                             and again.returncode == 1 and "refused: STORY-1-01 is answered already" in again.stderr,
                             f"{done.returncode}/{offered.returncode}/{unknown.returncode}/{again.returncode}; "
                             f"{done.stdout}{done.stderr}{offered.stderr}{again.stderr}; {shown}"))

    for root in throwaway():
        verb_project(root)
        empty = verb(root, "answer", "STORY-1-01", "--own", "  ")
        both = verb(root, "answer", "STORY-1-01", "a", "--own", "keep both")
        own = verb(root, "answer", "STORY-1-01", "--own", "keep both, the newer one first", "--applies", "plan")
        text = open(os.path.join(root, record_file("STORY-1-01")), encoding="utf-8").read()
        shown = last_commit(root)
        expectations.append(("answer --own: the person's words are the answer — `answer: <words>` and no `option:`, committed "
                             "alone, `QuestionAnswered` lands; empty words are refused, an option beside `--own` is a "
                             "usage error",
                             own.returncode == 0 and "answered: STORY-1-01 — in own words" in own.stdout
                             and "answer: keep both, the newer one first\nby: Jane Doe\nat: " in text and "option:" not in text
                             and "applies: plan\n" in text and "decisions/01.md" in shown
                             and "QuestionAnswered\trecord=STORY-1-01" in journal_of(root)
                             and empty.returncode == 1 and "refused: STORY-1-01 — own words are empty" in empty.stderr
                             and both.returncode == 2,
                             f"{own.returncode}/{empty.returncode}/{both.returncode}; {own.stdout}{own.stderr}"
                             f"{empty.stderr}{both.stderr}; {text[-300:]}"))

    acceptance = ("product/epics/sample/STORY-1/decisions/accept-1.md",
                  "---\nid: STORY-1-accept-1\nstory: STORY-1\nstage: document\nkind: acceptance\n"
                  "asked: 2026-09-25T15:00:00Z\ndigest: none\n---\n\n# Accept STORY-1?\n")
    for root in throwaway():
        verb_project(root, acceptance)
        accepted = verb(root, "accept", "STORY-1")
        text = open(os.path.join(root, record_file("STORY-1-accept-1")), encoding="utf-8").read()
        none = verb(root, "accept", "STORY-1")
        expectations.append(("accept: the open acceptance takes `answer: accepted`, committed at once, "
                             "`DeliveryAccepted` lands; a story with none open is refused",
                             accepted.returncode == 0 and "answer: accepted\nby: Jane Doe" in text
                             and "accept-1.md" in last_commit(root) and "DeliveryAccepted" in journal_of(root)
                             and none.returncode == 1 and "refused: STORY-1 waits for no acceptance" in none.stderr,
                             f"{accepted.returncode}/{none.returncode}; {accepted.stderr}{none.stderr}"))

    for root in throwaway():
        verb_project(root, acceptance)
        set_story(root, "status: approved", "status: delivered\ndelivered: 2026-09-26T07:40:00Z\ndelivered_by: gate")
        uncorrected = verb(root, "reopen", "STORY-1")
        corrected = verb(root, "accept", "STORY-1", "--correct", "the list shows the oldest first")
        carried = "- answered: correction — the list shows the oldest first (STORY-1-accept-1)" in open(
            story_file(root), encoding="utf-8").read()
        reopened = verb(root, "reopen", "STORY-1")
        text = open(story_file(root), encoding="utf-8").read()
        expectations.append(("accept --correct, reopen: the correction answers the acceptance and the story carries "
                             "it, both committed; reopen refuses a story citing none, then takes the delivered story "
                             "back to `status: approved`, committed alone, `StoryReopened` landed",
                             uncorrected.returncode == 1 and "cites no answered correction" in uncorrected.stderr
                             and corrected.returncode == 0 and carried and "CorrectionAsked" in journal_of(root)
                             and reopened.returncode == 0 and "status: approved" in text and "delivered:" not in text
                             and "story.md" in last_commit(root) and "StoryReopened" in journal_of(root),
                             f"{uncorrected.returncode}/{corrected.returncode}/{reopened.returncode}; "
                             f"{uncorrected.stderr}{corrected.stderr}{reopened.stdout}{reopened.stderr}"))

    for root in throwaway():
        verb_project(root)
        not_delivered = verb(root, "reopen", "STORY-1")
        unconfirmed = verb(root, "confirm-owned", "STORY-1")
        expectations.append(("reopen, confirm-owned: a story that is not delivered and one waiting for no "
                             "confirmation are refused in dcf's words",
                             not_delivered.returncode == 1 and "refused: STORY-1 is not delivered" in not_delivered.stderr
                             and unconfirmed.returncode == 1
                             and "refused: STORY-1 waits for no confirmation" in unconfirmed.stderr,
                             not_delivered.stderr + unconfirmed.stderr))

    for root in throwaway():
        verb_project(root)
        set_story(root, "status: approved", "status: draft")
        held = verb(root, "release", "STORY-1")
        still = "status: draft" in open(story_file(root), encoding="utf-8").read()
        set_story(root, "- open: Does an archived thing count?", "- answered: it does not (STORY-1-01)")
        subprocess.run(["git", "rm", "-q", record_file("STORY-1-01")], cwd=root, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "no record", "--no-verify"], cwd=root, capture_output=True)
        released = verb(root, "release", "STORY-1")
        text = open(story_file(root), encoding="utf-8").read()
        twice = verb(root, "release", "STORY-1")
        expectations.append(("backlog release: a draft with an open question is refused and stays a draft; one that "
                             "holds is approved, committed, `StoryReleased` lands; released twice changes nothing",
                             held.returncode == 1 and "open question" in held.stderr and still
                             and released.returncode == 0 and "status: approved" in text
                             and "story.md" in last_commit(root) and "StoryReleased" in journal_of(root)
                             and twice.returncode == 0 and "released already" in twice.stdout,
                             f"{held.returncode}/{released.returncode}/{twice.returncode}; {held.stderr}"
                             f"{released.stdout}{released.stderr}"))

    for root in throwaway():
        verb_project(root, ("product/epics/sample/STORY-3/story.md", story("STORY-3", ("STORY-1",))))
        unknown = verb(root, "supersede", "STORY-1", "--for", "STORY-9")
        kept = "status: approved" in open(story_file(root), encoding="utf-8").read()
        superseded = verb(root, "supersede", "STORY-1", "--for", "STORY-3")
        text = open(story_file(root), encoding="utf-8").read()
        expectations.append(("backlog supersede: an unknown replacement is refused; then `status: superseded` and "
                             "`superseded_by:`, committed, the dependent story named",
                             unknown.returncode == 1 and kept and superseded.returncode == 0
                             and "status: superseded" in text and "superseded_by: STORY-3" in text
                             and "STORY-3 depends on" in superseded.stdout and "StorySuperseded" in journal_of(root),
                             f"{unknown.returncode}/{superseded.returncode}; {unknown.stderr}{superseded.stdout}"))

    for root in throwaway():
        verb_project(root)
        set_story(root, "status: approved", "status: delivered\ndelivered: 2026-09-26T07:40:00Z\ndelivered_by: gate")
        refused = verb(root, "supersede", "STORY-1")
        expectations.append(("backlog supersede: a delivered story is refused — undone by a new story",
                             refused.returncode == 1 and "undone by a new story" in refused.stderr, refused.stderr))

    for root in throwaway():
        verb_project(root)
        nobody = verb(root, "deliver-by-hand", "STORY-1")
        by_hand = verb(root, "deliver-by-hand", "STORY-1", "--by", "Jane")
        text = open(story_file(root), encoding="utf-8").read()
        expectations.append(("backlog deliver-by-hand: without --by exit 2; with it `delivered_by: hand:Jane`, "
                             "committed",
                             nobody.returncode == 2 and "--by names who delivered it" in nobody.stderr
                             and by_hand.returncode == 0 and "delivered_by: hand:Jane" in text
                             and "story.md" in last_commit(root),
                             f"{nobody.returncode}/{by_hand.returncode}; {by_hand.stdout}{by_hand.stderr}"))
        proved = verb(root, "prove", "STORY-1")
        expectations.append(("backlog prove: a story delivered by hand goes to `status: adopted`, committed",
                             proved.returncode == 0 and "status: adopted" in open(story_file(root), encoding="utf-8").read()
                             and "story.md" in last_commit(root), proved.stdout + proved.stderr))

    for root in throwaway():
        verb_project(root, ("product/epics/sample/STORY-7/story.md", story("STORY-7")))
        free = verb(root, "free-id", "STORY")
        usage = verb(root, "answer", "STORY-1-01")
        expectations.append(("backlog free-id: the id after the highest; a verb with too few words is a usage error",
                             free.returncode == 0 and free.stdout.strip() == "STORY-8" and usage.returncode == 2,
                             f"{free.stdout.strip()}; {usage.returncode}"))

    # WP-85: a discovery report under product/discovery/<topic>/ — the shape, the sources, the proposed work
    discovery = DISCOVERY
    for label, files, want_code, want_text in (
            ("discovery: a report in shape, every claim's source resolving, passes", (), 0, "gate:pass discovery"),
            ("discovery: a missing section is refused", (("discovery.md", discovery.replace("## Options\n", "## Choices\n")),),
             1, "## Options"),
            ("discovery: a claim citing a source the list does not carry is refused",
             (("discovery.md", discovery.replace("[S1] after", "[S7] after")),), 1, "[S7]"),
            ("discovery: an excerpt that is not there is refused", (("sources/interview-1.md", None),), 1,
             "sources/interview-1.md"),
            ("discovery: a web source without the date it was read is refused",
             (("discovery.md", discovery.replace(", read 2026-10-02", "")),), 1, "S2"),
            ("discovery: proposed work without its outcome fact is refused",
             (("discovery.md", discovery.replace("- metric: ReportSent\n", "")),), 1, "metric"),
            ("discovery: a goal longer than an epic's title is refused, naming the words it takes",
             (("discovery.md", re.sub(r"- goal: .*\n", "- goal: " + " ".join(["word"] * 21) + "\n", discovery, count=1)),), 1,
             "the goal takes 21 words"),
            ("discovery: a topic whose originals/ git does not ignore is refused", ((".gitignore", None),), 1, "originals/"),
            ("discovery: a proposed description change naming its file and its change passes",
             (("discovery.md", discovery.replace("## Sources", "## Proposed description changes\n\n### overview.md — For whom\n- change: team leads of small teams too [S1]\n\n## Sources")),), 0,
             "1 proposed description change(s)"),
            ("discovery: a proposed description change that names no description file is refused",
             (("discovery.md", discovery.replace("## Sources", "## Proposed description changes\n\n### the users\n- change: team leads of small teams too [S1]\n\n## Sources")),), 1,
             "names none of overview.md"),
            ("discovery: a proposed description change without its change is refused",
             (("discovery.md", discovery.replace("## Sources", "## Proposed description changes\n\n### overview.md — For whom\n- why: the interviews\n\n## Sources")),), 1,
             "says no `- change:`"),
            ("discovery: proposed description changes stand between the proposed work and the sources",
             (("discovery.md", discovery.replace("## Proposed work", "## Proposed description changes\n\n### overview.md — For whom\n- change: team leads of small teams too [S1]\n\n## Proposed work")),), 1,
             "stands between"),
            ("discovery: a proposed description change whose field is written `- Change:` is read all the same",
             (("discovery.md", discovery.replace("## Sources", "## Proposed description changes\n\n### overview.md — For whom\n- Change: team leads of small teams too [S1]\n\n## Sources")),), 0,
             "1 proposed description change(s)"),
            ("discovery: an empty `## Proposed description changes` is refused like empty proposed work",
             (("discovery.md", discovery.replace("## Sources", "## Proposed description changes\n\n## Sources")),), 1,
             "`## Proposed description changes` proposes nothing")):
        for root in throwaway():
            topic = "product/discovery/monthly-report/"
            base = {"discovery.md": discovery, "sources/interview-1.md": "Interview 1, a team lead:\n\nWe rebuild it by hand.\n",
                    ".gitignore": "originals/\n"}
            base.update(dict(files))
            backlog_project(root, extra_sources=tuple((topic + n, c) for n, c in base.items() if c is not None))
            done = subprocess.run([sys.executable, args.gate, "--check-discovery", "monthly-report"], cwd=root,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")
            expectations.append((label, done.returncode == want_code and want_text in done.stdout, done.stdout.strip()[-300:]))
    for root in throwaway():
        # a missing `## Proposed work` is one finding — the position of the description changes is not a second
        topic = "product/discovery/monthly-report/"
        text = discovery.replace("## Sources", "## Proposed description changes\n\n### overview.md — For whom\n"
                                               "- change: team leads of small teams too [S1]\n\n## Sources")
        text = text.split("## Proposed work", 1)[0] + "## Proposed description changes" \
            + text.split("## Proposed description changes", 1)[1]
        backlog_project(root, extra_sources=((topic + "discovery.md", text),
                                             (topic + "sources/interview-1.md", "Interview 1, a team lead:\n\nWe rebuild it by hand.\n"),
                                             (topic + ".gitignore", "originals/\n")))
        done = subprocess.run([sys.executable, args.gate, "--check-discovery", "monthly-report"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations.append(("discovery: without `## Proposed work` the missing section is the finding, not the position",
                             done.returncode == 1 and "`## Proposed work`" in done.stdout and "stands between" not in done.stdout,
                             done.stdout.strip()[-300:]))
    for root in throwaway():
        # the list: every topic, its proposals and which the backlog already holds, its description changes
        topic = "product/discovery/monthly-report/"
        backlog_project(root, extra_sources=(
            (topic + "discovery.md", discovery.replace("## Sources", "## Proposed description changes\n\n### overview.md — For whom\n- change: team leads of small teams too [S1]\n\n## Sources")),
            ("product/epics/monthly-report/epic.md", "---\nid: monthly-report\ntitle: The report\n---\n# The report\n")))
        listed = subprocess.run([sys.executable, args.cli, "--discover-list", "--format", "json"], cwd=root,
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        model = json.loads(listed.stdout or "{}")
        topics = model.get("topics", [])
        proposals = {p["id"]: p for t in topics for p in t["proposals"]}
        text = subprocess.run([sys.executable, args.cli, "--discover-list"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        expectations.append(("discover --list: each topic with its proposals — an epic the backlog holds is named, "
                             "the others say how to release them",
                             len(topics) == 1 and proposals.get("monthly-report", {}).get("epic") == "monthly-report"
                             and all(p["metric"] for p in proposals.values())
                             and [{k: v for k, v in c.items() if k != "actions"} for c in topics[0]["description_changes"]]
                             == [{"target": "overview.md — For whom", "change": "team leads of small teams too [S1]", "why": ""}]
                             and [a["request"]["kind"] for a in topics[0]["description_changes"][0]["actions"]] == ["describe"]
                             and not proposals["monthly-report"]["actions"]
                             and all([a["request"]["kind"] for a in p["actions"]] == ["epic-from"]
                                     for p in proposals.values() if not p["epic"])
                             and "epic monthly-report" in text and "/dca-describe" in text,
                             listed.stdout[-500:]))
    for root in throwaway():
        backlog_project(root)
        done = subprocess.run([sys.executable, args.gate, "--check-discovery", "nothing-here"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations.append(("discovery: a topic without a report is refused, not passed as empty",
                             done.returncode == 1 and "product/discovery/nothing-here/discovery.md" in done.stdout,
                             done.stdout.strip()[-300:]))
    for root in throwaway():
        # the backlog skill checks one story while it is still being written: the plan gate's checks,
        # none of its marks — a baseline taken then would be the wrong one, and the files it leaves
        # under tasks/ make the commit hook refuse the backlog commit
        backlog_project(root, ("STORY-2", []))
        one = subprocess.run([sys.executable, args.gate, "--check-backlog", "--story", "STORY-1"], cwd=root,
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        missing = subprocess.run([sys.executable, args.gate, "--check-backlog", "--story", "STORY-9"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace")
        expectations.append(("backlog check: one story is checked, and nothing is written under tasks/",
                             one.returncode == 0 and "1 story(ies) checked" in one.stdout
                             and not os.path.exists(os.path.join(root, ".dca-factory", "runs", "STORY-1")),
                             one.stdout.strip()[-200:]))
        expectations.append(("backlog check: a story that is not there is refused, not passed as empty",
                             missing.returncode == 1 and "no story STORY-9" in missing.stdout,
                             missing.stdout.strip()[-200:]))
    for root in throwaway():
        # a judge's story conflict: waits, resumes where the answer lands, then runs the rest again
        backlog_project(root, extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED), (".dca-factory/runs/STORY-1/tests.md", TESTS),
            (".dca-factory/runs/STORY-1/build.md", "## Changed\n"), (".dca-factory/runs/STORY-1/tidy.md", "## Moves\n"),
            (".dca-factory/runs/STORY-1/judge.md", JUDGE_CONFLICT),
            ("product/epics/sample/STORY-1/decisions/01.md", CONFLICT)))
        rows, nxt, wait, output = schedule_of(args.gate, root)
        waiting = rows.get("STORY-1")
        record = os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md")
        with open(record, "a", encoding="utf-8") as handle:
            handle.write(ANSWER)
        rows, nxt, wait, output = schedule_of(args.gate, root)
        resumable = rows.get("STORY-1")
        with open(os.path.join(root, ".dca-factory", "runs", "STORY-1", "tests.md"), "w", encoding="utf-8") as handle:
            handle.write(TESTS_ON_DECISION)
        with open(record, "a", encoding="utf-8") as handle:
            handle.write("\n## Applied\nat: 2026-09-23T08:00:00Z\nstage: test\n")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a judge's story conflict waits, resumes where its answer lands, then "
                             "runs the stages after it again",
                             waiting[0] == "waiting" and resumable == ("resumable", "test")
                             and rows.get("STORY-1") == ("in-progress", "build"),
                             f"open {waiting}, answered {resumable}, applied {rows.get('STORY-1')}"))
    for root in throwaway():
        backlog_project(root, ("STORY-2", []), extra_sources=((".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED),
                                                             (".dca-factory/runs/STORY-1/tests.md", TESTS)))
        path = os.path.join(root, "product", "epics", "sample", "STORY-1", "story.md")
        with open(path, encoding="utf-8") as handle:
            text = handle.read().replace("status: approved", "status: superseded")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a superseded story holds the checkout for nobody, tests or not",
                             rows.get("STORY-1", ("",))[0] == "superseded" and nxt == "STORY-2 plan", f"next: {nxt}"))
    for root in throwaway():
        backlog_project(root, extra_sources=((".dca-factory/runs/STORY-1/.gate-plan.txt", "gate:fail epic\n"),))
        epic = os.path.join(root, "product", "epics", "sample", "epic.md")
        complete = open(epic, encoding="utf-8").read()
        write_file(root, "product/epics/sample/epic.md", complete.replace("goal: They can see it\n", ""))
        refusal = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8")
        rows, nxt, wait, output = schedule_of(args.gate, root)
        stopped = rows.get("STORY-1")
        write_file(root, "product/epics/sample/epic.md", complete)          # repaired after the refusal
        rows, nxt, wait, output = schedule_of(args.gate, root)
        expectations.append(("schedule: a story the plan gate refused runs from plan again once it was repaired",
                             refusal.returncode == 1 and stopped[0] == "stopped"
                             and rows.get("STORY-1") == ("in-progress", "plan"),
                             f"refusal {refusal.returncode}; before {stopped}, after {rows.get('STORY-1')}"))
    for root in throwaway():
        os.makedirs(os.path.join(root, ".dca-factory", "evidence", "S-1"))
        journal = live_journal(os.path.join(root, ".dca-factory", "evidence", "S-1", "journal.tsv"))
        line = "2026-01-01T00:00:00Z\tusage\tbuild\ttool=claude-session\twindow=2026-01-01T00:00:00Z/2026-01-01T00:01:00Z\tsession=claude:abc\n"
        write_file(root, ".dca-factory/evidence/S-1/journal.tsv", "2026-01-01T00:00:00Z\tstage-start\tbuild\ttool=claude-session\n" + line)
        before = open(journal, encoding="utf-8").read()
        home = os.path.join(root, "home")
        write_file(home, "projects/p/abc.jsonl", json.dumps({"timestamp": "2026-01-01T00:00:30Z", "type": "assistant",
                   "message": {"id": "m1", "model": "x", "usage": {"input_tokens": 5, "output_tokens": 7}}}) + "\n")
        subprocess.run([sys.executable, args.cli, "--usage"], cwd=root, capture_output=True, text=True,
                       encoding="utf-8", env=dict(os.environ, CLAUDE_CONFIG_DIR=home))
        expectations.append(("usage: `--usage` only reads — the journal is not rewritten",
                             open(journal, encoding="utf-8").read() == before, ""))
    for root in throwaway():
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        write_file(root, ".git/dca-factory-worker.lock", "")
        taken = subprocess.run([sys.executable, args.cli, "--claim", "someone"], cwd=root, capture_output=True,
                               text=True, encoding="utf-8")
        expectations.append(("claim: a claim file that cannot be read yet is aged by its file, not taken over on sight",
                             taken.returncode == 3, taken.stdout.strip()))
    # --- what a story changed: the record and the diff a stage is handed, in a repository without a commit
    for root in throwaway():
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        for name, text in (("src/A.txt", "a\n"), ("src/B.txt", "b\n")):
            os.makedirs(os.path.join(root, "src"), exist_ok=True)
            with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
                handle.write(text)
        mark = lambda edge: subprocess.run([sys.executable, args.gate, f"--stage-{edge}", "build", "--story", "S-1"],
                                           cwd=root, capture_output=True, text=True, encoding="utf-8",
                                           env=dict(os.environ, FACTORY_SESSION_USAGE="off"))
        mark("start")
        with open(os.path.join(root, "src", "A.txt"), "w", encoding="utf-8") as handle:
            handle.write("a, changed\n")
        with open(os.path.join(root, "src", "C.txt"), "w", encoding="utf-8") as handle:
            handle.write("c\n")
        os.remove(os.path.join(root, "src", "B.txt"))
        os.makedirs(os.path.join(root, ".dca-factory", "runs", "S-1"), exist_ok=True)
        with open(os.path.join(root, ".dca-factory", "runs", "S-1", "build.md"), "w", encoding="utf-8") as handle:
            handle.write("## Files\n")                      # a run artefact: never part of the change
        mark("end")
        folder = os.path.join(root, ".dca-factory", "evidence", "S-1")
        read = lambda name: open(os.path.join(folder, name), encoding="utf-8").read() if os.path.isfile(
            os.path.join(folder, name)) else ""
        expectations += [
            ("changes: a stage's added, changed and removed files are recorded, run artefacts left out",
             sorted(read("changed-build.txt").splitlines()) == ["added\tsrc/C.txt", "modified\tsrc/A.txt",
                                                                "removed\tsrc/B.txt"],
             read("changed-build.txt")),
            ("changes: the story's record sums its stages", sorted(read("changed.txt").splitlines()) ==
             ["added\tsrc/C.txt", "modified\tsrc/A.txt", "removed\tsrc/B.txt"], read("changed.txt")),
            ("changes: a repository without a commit still gets the story's diff",
             "+a, changed" in read("story.diff") and "src/C.txt" in read("story.diff")
             and "src/B.txt" in read("story.diff") and "build.md" not in read("story.diff"), read("story.diff")[:300]),
        ]
    commit = lambda root: [subprocess.run(["git", *command], cwd=root, capture_output=True) for command in (
        ["init", "-q"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"])]
    marker = lambda cwd, stage, edge: subprocess.run(
        [sys.executable, args.gate, f"--stage-{edge}", stage, "--story", "S-1"], cwd=cwd, capture_output=True,
        text=True, encoding="utf-8", env=dict(os.environ, FACTORY_SESSION_USAGE="off"))
    rows_of = lambda cwd, name: sorted(open(os.path.join(cwd, ".dca-factory", "evidence", "S-1", name),
                                            encoding="utf-8").read().splitlines()) \
        if os.path.isfile(os.path.join(cwd, ".dca-factory", "evidence", "S-1", name)) else []
    for root in throwaway():
        for name in ("A", "B", "D"):
            write_file(root, f"src/{name}.txt", name.lower() + "\n")
        commit(root)
        write_file(root, "src/D.txt", "d, dirty before the stage\n")
        marker(root, "build", "start")
        write_file(root, "src/A.txt", "a, changed\n")
        write_file(root, "src/C.txt", "c\n")
        write_file(root, "src/D.txt", "d\n")
        os.remove(os.path.join(root, "src", "B.txt"))
        marker(root, "build", "end")
        want = ["added\tsrc/C.txt", "modified\tsrc/A.txt", "modified\tsrc/D.txt", "removed\tsrc/B.txt"]
        expectations += [
            ("changes: after a commit, a deleted tracked file is removed, a clean one edited is modified, a dirty "
             "one put back is modified", rows_of(root, "changed-build.txt") == want, rows_of(root, "changed-build.txt")),
            ("changes: the story's record says the same, from the tree recorded at its first stage",
             rows_of(root, "changed.txt") == want, rows_of(root, "changed.txt")),
        ]
    for root in throwaway():
        write_file(root, "src/A.txt", "a\n")
        commit(root)
        marker(root, "plan", "start")
        write_file(root, "src/E.txt", "first pass\n")
        marker(root, "plan", "end")
        marker(root, "plan", "start")                                 # the stage runs again
        write_file(root, "src/F.txt", "second pass\n")
        marker(root, "plan", "end")
        diff = open(os.path.join(root, ".dca-factory", "evidence", "S-1", "story.diff"), encoding="utf-8").read()
        expectations.append(("changes: a stage run again keeps the first pass in the story's record and diff",
                             rows_of(root, "changed.txt") == ["added\tsrc/E.txt", "added\tsrc/F.txt"]
                             and "first pass" in diff, rows_of(root, "changed.txt")))
    for root in throwaway():
        write_file(root, "other/X.txt", "x\n")
        write_file(root, "project/src/A.txt", "a\n")
        commit(root)
        project = os.path.join(root, "project")
        marker(project, "build", "start")
        write_file(root, "project/src/A.txt", "a, changed\n")
        write_file(root, "other/X.txt", "x, outside the project\n")
        marker(project, "build", "end")
        diff = open(os.path.join(project, ".dca-factory", "evidence", "S-1", "story.diff"), encoding="utf-8").read()
        expectations.append(("changes: a project inside a larger repository gets its own paths, and nothing "
                             "outside it", rows_of(project, "changed-build.txt") == ["modified\tsrc/A.txt"]
                             and rows_of(project, "changed.txt") == ["modified\tsrc/A.txt"]
                             and "+a, changed" in diff and "X.txt" not in diff,
                             f"{rows_of(project, 'changed-build.txt')} / {rows_of(project, 'changed.txt')}"))
    for root in throwaway():
        mark = lambda edge: subprocess.run([sys.executable, args.gate, f"--stage-{edge}", "plan", "--story", "S-1"],
                                           cwd=root, capture_output=True, text=True, encoding="utf-8",
                                           env=dict(os.environ, FACTORY_SESSION_USAGE="off"))
        mark("start"); mark("end")
        diff = os.path.join(root, ".dca-factory", "evidence", "S-1", "story.diff")
        expectations.append(("changes: outside a repository there is no diff, and the file says so",
                             os.path.isfile(diff) and "no diff" in open(diff, encoding="utf-8").read(), ""))

    for root in throwaway():
        write_file(root, ".dca-factory/runs/S-1/judge.md", "## Verdict\nverdict: changes-requested\n")
        started = subprocess.run([sys.executable, args.cli, "--stage-start", "judge", "--story", "S-1"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8",
                                 env=dict(os.environ, FACTORY_SESSION_USAGE="off"))
        expectations.append(("judge: in a session, the repeat round's stage mark moves the verdict before it aside",
                             os.path.isfile(os.path.join(root, ".dca-factory", "runs", "S-1", ".judge-previous.md"))
                             and not os.path.exists(os.path.join(root, ".dca-factory", "runs", "S-1", "judge.md"))
                             and ".judge-previous.md" in started.stdout, started.stdout.strip()))
    # --- the project description before the first story, checked without a story -------------------
    for root in throwaway():
        check = lambda: subprocess.run([sys.executable, args.gate, "--project"], cwd=root,
                                       capture_output=True, text=True, encoding="utf-8")
        none = check()
        write_file(root, "product/overview.md", PRODUCT)
        only_product = check()
        write_file(root, "product/tech.md", TECH.replace("## Runtime\n\nA container.\n", "## Runtime\n\n"))
        incomplete = check()
        write_file(root, "product/tech.md", TECH)
        complete = check()
        expectations.append(("project: `--project` exits 3 while a part is missing, 1 when a heading is empty, 0 "
                             "when both stand", (none.returncode, only_product.returncode, incomplete.returncode,
                                                 complete.returncode) == (3, 3, 1, 0)
                             and "/factory-setup" in none.stdout,
                             f"exits {none.returncode}/{only_product.returncode}/{incomplete.returncode}/"
                             f"{complete.returncode}; {none.stdout.strip()}"))
        write_file(root, "product/domain.md", "# D\n\n## Glossary\n\n### widgets\n\n| Word | In the code | Kind | Meaning |\n"
                                              "|---|---|---|---|\n| Teil | `Widget` | term | a part |\n")
        left = check()
        expectations.append(("project: a `## Glossary` left in the designed domain is a note that names the update "
                             "and blocks nothing — a context's words are in its own glossary",
                             left.returncode == 0 and "gate:note domain" in left.stdout and "`widgets`" in left.stdout
                             and "factory.sh update" in left.stdout, f"exit {left.returncode}; {left.stdout.strip()}"))
    for root in throwaway():
        # the layout before `project/`: named with the move, never read
        write_file(root, "backlog/product.md", PRODUCT)
        write_file(root, "backlog/sample/epic.md", EPIC)
        write_file(root, "backlog/sample/STORY-1.md", STORY)
        write_file(root, "dca-factory.profile.yaml", PROFILE)
        brief = subprocess.run([sys.executable, args.cli, "--status", "--brief"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        planned = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "plan"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("layout: a backlog at the project root is named with the move to project/, and not read",
                             "backlog/ at the root is now product/epics/" in brief and "backlog/product.md" in brief
                             and "backlog/ at the root is now product/epics/" in planned and "gate:fail layout" in planned
                             and "no story 'STORY-1' under product/epics" in planned,
                             f"{brief.strip()} | {planned.strip()[-200:]}"))
    for root in throwaway():
        backlog_project(root, extra_sources=(("product/epics/sample/STORY-2/story.md",
                                               story("STORY-2").replace(" (happy path):", ":")),))
        checked = subprocess.run([sys.executable, args.gate, "--check-backlog"], cwd=root, capture_output=True,
                                 text=True, encoding="utf-8").stdout
        expectations.append(("check-backlog: a story without a happy path is named, as the plan gate would",
                             "happy-path" in checked and "STORY-2" in checked and "0 scenarios marked" in checked,
                             checked[-500:]))
    for root in throwaway():
        backlog_project(root, extra_sources=(("product/epics/sample/STORY-2/story.md",
                                               story("STORY-2").replace("depends_on: []",
                                                                        "depends_on: []\npublishes: SomethingAdded")),))
        checked = subprocess.run([sys.executable, args.gate, "--check-backlog"], cwd=root, capture_output=True,
                                 text=True, encoding="utf-8").stdout
        expectations.append(("check-backlog: a `publishes:` the epic's metric does not name is refused before the run",
                             "gate:fail STORY-2 outcome" in checked and "SomethingAdded" in checked, checked[-500:]))
    for root in throwaway():
        # an adopted story: to adopt, then delivered (one end state); a story depending on it waits for the adoption
        backlog_project(root, ("STORY-2", ["STORY-1"]),
                        story=STORY.replace("status: approved", "status: adopted"))
        first = subprocess.run([sys.executable, args.cli, "--status", "--part", "backlog"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        rows, _n, _w, listing = schedule_of(args.gate, root)
        write_file(root, ".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n")
        judged = schedule_of(args.gate, root)[0]
        mark_delivered(root, "STORY-1")
        after = subprocess.run([sys.executable, args.cli, "--status", "--part", "backlog"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("adopt: an adopted story reads 'to adopt', and a story depending on it waits for the adoption",
                             "to adopt" in first and rows.get("STORY-2", ("", ""))[0] == "blocked", listing))
        expectations.append(("adopt: after the judge's pass only the adopt gate is left",
                             judged.get("STORY-1", ("", ""))[1] == "adopt", judged))
        expectations.append(("adopt: once adopted it reads 'delivered' — built or adopted, one end state",
                             "delivered" in after and "(adopted)" not in after and "to adopt" not in after, after[-500:]))
        expectations.append(("status: an adopted story counts as delivered in its epic's header",
                             "1 of 2 delivered" in after, after[-500:]))
    for root in throwaway():
        # a killed runner leaves a stage-start without an end; a delivered story stays delivered, not running
        started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        backlog_project(root, story=delivered_story(STORY),
                        extra_sources=((".dca-factory/runs/STORY-1/document.md", "# Document\n"),
                                             (".dca-factory/evidence/STORY-1/journal.tsv",
                                              f"{started}\tstage-start\ttidy\ttool=claude\n")))
        rows, nxt, _w, listing = schedule_of(args.gate, root)
        shown = subprocess.run([sys.executable, args.cli, "--status"], cwd=root, capture_output=True,
                               text=True, encoding="utf-8").stdout
        expectations.append(("schedule: a delivered story with an open stage in its journal is delivered, not running",
                             rows.get("STORY-1", ("", ""))[0] == "delivered" and "Nothing is running." in shown
                             and "1 of 1 delivered" in shown, listing + shown[-400:]))
    for root in throwaway():
        # `--start`: where `run --story` begins without --from — the story's state, never plan by default
        backlog_project(root, ("STORY-2", ["STORY-1"]), extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", "# Plan\n"), (".dca-factory/runs/STORY-1/tests.md", TESTS)))
        start_of = lambda sid: subprocess.run([sys.executable, args.cli, "--story", sid, "--start"], cwd=root,
                                              capture_output=True, text=True, encoding="utf-8")
        one, two, unknown = start_of("STORY-1"), start_of("STORY-2"), start_of("STORY-9")
        expectations.append(("start: a story with plan and tests written starts at build",
                             "state: in-progress" in one.stdout and "start: build" in one.stdout, one.stdout))
        expectations.append(("start: a story whose dependency is not delivered starts nowhere, and says why",
                             "state: blocked" in two.stdout and "start: none" in two.stdout
                             and "STORY-1" in two.stdout, two.stdout))
        expectations.append(("start: an unknown story is refused (exit 2)", unknown.returncode == 2,
                             unknown.stdout + unknown.stderr))
    for label, older, newer, want in (
            # a story planned again — its text changed, a correction, a story conflict — runs every stage after
            ("a re-planned story resumes after its new plan, not at an earlier pass's document",
             ("tests.md", "build.md", "tidy.md", "judge.md", "document.md"), ("plan.md",), "test"),
            ("`changes-requested` over an earlier pass's document resumes at build",
             ("plan.md", "tests.md", "build.md", "tidy.md", "document.md"), ("judge.md",), "build"),
            ("a build run again after `changes-requested` resumes at tidy, not at build once more",
             ("plan.md", "tests.md", "tidy.md", "judge.md"), ("build.md",), "tidy")):
        for root in throwaway():
            files = {"plan.md": "# Plan\n", "tests.md": TESTS, "build.md": "# Build\n", "tidy.md": "# Tidy\n",
                     "judge.md": "## Verdict\nverdict: " + ("changes-requested" if "judge.md" in newer
                                                             or "changes" in label else "pass") + "\n",
                     "document.md": "# Document\n"}
            backlog_project(root, extra_sources=tuple((f".dca-factory/runs/STORY-1/{n}", files[n]) for n in older + newer))
            ordered_journal(root, [(1000 + n, "wrote", name) for n, name in enumerate(older + newer)])
            start = subprocess.run([sys.executable, args.cli, "--story", "STORY-1", "--start"], cwd=root,
                                   capture_output=True, text=True, encoding="utf-8").stdout
            expectations.append((f"start: {label}", f"start: {want}" in start, start))
    for root in throwaway():
        # the document gate refused for `story-pass`: build.md is an earlier pass's, so the story runs on from the
        # build — running the document stage again changes nothing it could fix (bench 2026-10-02)
        files = (("plan.md", "# Plan\n", 1000), ("build.md", "# Build\n", 1100), ("tests.md", TESTS, 1200),
                 ("tidy.md", "# Tidy\n", 1300), ("judge.md", "## Verdict\nverdict: pass\n", 1400),
                 ("document.md", "# Document\n", 1500), (".gate-document.txt", "gate:fail story-pass\n", 1600))
        backlog_project(root, extra_sources=tuple((f".dca-factory/runs/STORY-1/{n}", c) for n, c, _a in files))
        ordered_journal(root, [(at, "wrote", name) for name, _content, at in files if not name.startswith(".")])
        start = subprocess.run([sys.executable, args.cli, "--story", "STORY-1", "--start"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("start: a refused document gate over an earlier pass's build resumes at build, "
                             "not at document", "start: build" in start, start))
    for root in throwaway():
        # WP-84 V1: the document gate found no outcome event in the code — the build adds it, not the document stage
        files = (("plan.md", "# Plan\n", 1000), ("tests.md", TESTS, 1100), ("build.md", "# Build\n", 1200),
                 ("tidy.md", "# Tidy\n", 1300), ("judge.md", "## Verdict\nverdict: pass\n", 1400),
                 ("document.md", "# Document\n", 1500),
                 (".gate-document.txt", "gate:fail outcome — no type `SomethingHappened`\n", 1600))
        backlog_project(root, extra_sources=tuple((f".dca-factory/runs/STORY-1/{n}", c) for n, c, _a in files))
        ordered_journal(root, [(at, "wrote", name) for name, _content, at in files if not name.startswith(".")])
        start = subprocess.run([sys.executable, args.cli, "--story", "STORY-1", "--start"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("start: a document gate that found no outcome event resumes at build",
                             "start: build" in start, start))
    # WP-94 step 2: the pass order is the journal's sequence, never the files' times
    stage_files = {"plan.md": "# Plan\n", "tests.md": TESTS, "build.md": "# Build\n", "tidy.md": "# Tidy\n",
                   "judge.md": "## Verdict\nverdict: pass\n", "document.md": "# Document\n"}
    order = ("plan.md", "tests.md", "build.md", "tidy.md", "judge.md", "document.md")

    def journal_of(root, lines):
        write_file(root, ".dca-factory/evidence/STORY-1/journal.tsv",
                   "".join(f"2026-10-10T10:00:00Z\t{line}\tseq={n}\n" for n, line in enumerate(lines, 1)))

    def sha(root, name):
        return hashlib.sha256(open(os.path.join(root, ".dca-factory", "runs", "STORY-1", name), "rb").read()).hexdigest()

    def start_of(root):
        return subprocess.run([sys.executable, args.cli, "--story", "STORY-1", "--start"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8").stdout

    for root in throwaway():
        # every event in one second: tests rewritten after the build, no build gate since — the build is an earlier
        # pass's, which a two-second window of file times read as one pass
        backlog_project(root, extra_sources=tuple((f".dca-factory/runs/STORY-1/{n}", stage_files[n]) for n in order))
        journal_of(root, [f"wrote\t{n}\tsha={sha(root, n)}" for n in order] + [f"wrote\ttests.md\tsha={sha(root, 'tests.md')}"])
        first = start_of(root)
        journal_of(root, [f"wrote\t{n}\tsha={sha(root, n)}" for n in order]
                   + [f"wrote\ttests.md\tsha={sha(root, 'tests.md')}", "gate\tbuild\texit=0\tby=runner",
                      "gate\ttidy\texit=0\tby=runner", "gate\tdocument\texit=0\tby=runner"])
        held = start_of(root)
        expectations.append(("pass order: tests written after the build in the same second make the build an earlier "
                             "pass's; the build's gate passing after them makes it hold",
                             "start: build" in first and "start: build" not in held, first + "|" + held))
    for root in throwaway():
        # the integrate gate refused: the build runs again — until the build stage wrote build.md after the refusal
        backlog_project(root, extra_sources=tuple((f".dca-factory/runs/STORY-1/{n}", stage_files[n]) for n in order)
                        + ((".dca-factory/runs/STORY-1/.gate-integrate.txt", "gate:fail compiles\n"),))
        base = [f"wrote\t{n}\tsha={sha(root, n)}" for n in order]
        journal_of(root, base + ["gate\tintegrate\texit=1\tfail=compiles\tby=runner"])
        refused = start_of(root)
        write_file(root, ".dca-factory/runs/STORY-1/build.md", "# Build\nadapted to the main line\n")
        journal_of(root, base + ["gate\tintegrate\texit=1\tfail=compiles\tby=runner",
                                 f"wrote\tbuild.md\tsha={sha(root, 'build.md')}"])
        rebuilt = start_of(root)
        expectations.append(("pass order: an integrate refusal sends the story to build until build.md is written after "
                             "it, by sequence, not by the files' times",
                             "start: build" in refused and "integrate gate refused" in refused
                             and "integrate gate refused" not in rebuilt, refused + "|" + rebuilt))
    for root in throwaway():
        # `outdated document.md`: the integrate step's mark instead of moving the file — the document stage runs
        # again, or a later document gate pass makes the file hold as it stands
        backlog_project(root, extra_sources=tuple((f".dca-factory/runs/STORY-1/{n}", stage_files[n]) for n in order))
        base = [f"wrote\t{n}\tsha={sha(root, n)}" for n in order]
        journal_of(root, base + ["outdated\tdocument.md\tby=integrate"])
        outdated = start_of(root)
        journal_of(root, base + ["outdated\tdocument.md\tby=integrate", "gate\tdocument\texit=0\tby=runner"])
        passed = start_of(root)
        expectations.append(("pass order: an outdated document.md is an earlier pass's until it is written again or its "
                             "gate passes it",
                             "document.md not written yet" in outdated and "document.md is written" in passed,
                             outdated + "|" + passed))
    for root in throwaway():
        # a refusal is journaled with its checks, and a report counts form against substance, the runner's apart
        backlog_project(root, extra_sources=((".dca-factory/runs/STORY-1/plan.md", "# Plan\n"),))
        refused = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "test"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8")
        journal = open(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv")), encoding="utf-8").read()
        gate_line = next((l for l in journal.splitlines() if "\tgate\ttest\t" in l), "")
        with open(live_journal(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "journal.tsv")), "a", encoding="utf-8") as h:
            h.write("2026-10-10T10:00:00Z\tgate\tbuild\texit=1\tfail=files-listed\tby=runner\tseq=90\n"
                    "2026-10-10T10:01:00Z\tgate\tbuild\texit=1\tfail=files-listed,tests-red\tby=runner\tseq=91\n"
                    "2026-10-10T10:02:00Z\tgate\tbuild\texit=1\tby=runner\tseq=92\n")
        report = json.loads(subprocess.run([sys.executable, args.cli, "--refusals", "--story", "STORY-1", "--format",
                                            "json"], cwd=root, capture_output=True, text=True,
                                           encoding="utf-8").stdout or "{}")
        runner_counts = report.get("stories", {}).get("STORY-1", {}).get("runner", {})
        expectations.append(("refusals: a gate's refusal is journaled with its checks and who ran it; the report counts "
                             "the runner's form against substance, apart from the stages' own",
                             refused.returncode == 1 and re.search(r"\texit=1\tfail=[a-z,-]+\tby=session\tseq=\d+$",
                                                                 gate_line) is not None
                             and runner_counts.get("form") == 1 and runner_counts.get("substance") == 2
                             and "stages" in report["stories"]["STORY-1"], (gate_line, report)))

    for root in throwaway():
        # in git, the scratch copy is what git sees — a package named `tasks` comes along
        build_project(root, story=ADOPTED, profile=PACKAGED_PROFILE, tests=TESTS + CHARACTERIZED,
                      extra_sources=PACKAGED_SOURCES)
        write_file(root, ".gitignore", "build/\n")
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        code, output = run_gate(args.gate, root, "adopt")
        expectations.append(("adopt: in git, a break that changes nothing is refused where the code sits in a "
                             "package named `tasks`", code == 1 and "stays green under its break" in output,
                             output[-500:]))
    for root in throwaway():
        # in a story's worktree a tracked folder is a link to the checkout's own: the index still lists the files
        # below it, and the scratch copy takes the link alone
        build_project(root, story=ADOPTED, green=both_green, tests=TESTS + CHARACTERIZED,
                      extra_sources=((".dca-factory/runs/STORY-1/judge.md", "verdict: pass\n"),
                                     (".dca-factory/runs/STORY-1/breaks/com.example.WidgetPageTest--showsTheThing.patch",
                                      BREAK_THE_THING), ("tools/lib.txt", "a\n")))
        subprocess.run(["git", "init", "-q"], cwd=root, capture_output=True)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        shared = os.path.join(root, "..", os.path.basename(root) + "-shared")
        shutil.move(os.path.join(root, "tools"), shared)
        os.symlink(os.path.abspath(shared), os.path.join(root, "tools"))
        code, output = run_gate(args.gate, root, "adopt")
        shutil.rmtree(shared, ignore_errors=True)
        expectations.append(("adopt: in git, a tracked folder that is a link (a story's worktree) is copied as the link, "
                             "not file by file onto itself", code == 0 and "red under its break" in output,
                             output[-600:]))
    for home, tree in throwaway(2):
        # in a story's worktree the spec is the main checkout's: a test a story delivered there meanwhile is not
        # gone because the worktree, branched before it, lacks it — one gone from both is
        spec = ("product/spec/widgets/scenarios.md",
                "# Widgets\n\n- older-thing: An older thing holds.\nTest: com.example.LaterTest#older\n")
        later = ("src/test/java/com/example/LaterTest.java", "package com.example;\nclass LaterTest { void older() {} }\n")
        build_project(home, green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(spec, later))
        build_project(tree, green=both_green, ledger=both_green, document=DOCUMENT, extra_sources=(spec,))
        here = dict(os.environ, FACTORY_HOME=home)
        done = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "document"], cwd=tree,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env=here)
        kept = done.stdout + done.stderr
        os.remove(os.path.join(home, later[0]))
        done = subprocess.run([sys.executable, args.gate, "--story", "STORY-1", "--stage", "document"], cwd=tree,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env=here)
        gone = done.stdout + done.stderr
        expectations.append(("spec: in a worktree, a spec test the main line has and the worktree not yet is not gone; "
                             "one gone from both is",
                             "spec-tests" not in checks_by_verdict(kept)["fail"]
                             and "spec-tests" in checks_by_verdict(gone)["fail"],
                             [l for l in (kept + gone).splitlines() if "spec-tests" in l][:4]))
    for root in throwaway():
        # a program missing on the PATH is the environment, not the story
        build_project(root, profile=PROFILE.replace("compile: true", "compile: dca-no-such-tool --version"))
        code, output = run_gate(args.gate, root, "test")
        expectations.append(("environment: a command whose program is not on the PATH fails as `environment`, named",
                             code != 0 and "environment" in checks_by_verdict(output)["fail"]
                             and "dca-no-such-tool" in output, output[-600:]))
    for root in throwaway():
        # a refusal left from an earlier round does not undo a delivery
        backlog_project(root, story=delivered_story(STORY),
                        extra_sources=((".dca-factory/runs/STORY-1/document.md", "# Document\n"),
                                       (".dca-factory/runs/STORY-1/.gate-plan.txt", "gate:fail decisions — stale\n")))
        rows = schedule_of(args.gate, root)[0]
        expectations.append(("schedule: a delivered story stays delivered when an earlier round left a refusal behind",
                             rows.get("STORY-1", ("", ""))[0] == "delivered", rows))
    for root in throwaway():
        # an answer that changes a test resumes at the test stage, whichever stage asked
        backlog_project(root, extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", PLAN_APPLIED), (".dca-factory/runs/STORY-1/tests.md", TESTS),
            (".dca-factory/runs/STORY-1/build.md", "# Build\n\n## needs-human\ndecision: STORY-1-01\n"),
            ("product/epics/sample/STORY-1/decisions/01.md", CONFLICT.replace("stage: test", "stage: build")
             + ANSWER.replace("answer: b\n", "answer: b\napplies: test\n"))))
        rows = schedule_of(args.gate, root)[0]
        expectations.append(("decisions: an answer that says `applies: test` resumes the story at the test stage",
                             rows.get("STORY-1", ("", ""))[1] == "test", rows))
    for root in throwaway():
        # the plan asked, the answer changes a test: the plan runs again first and lists the tests that change
        backlog_project(root, extra_sources=(
            (".dca-factory/runs/STORY-1/plan.md", PLAN_ASKING),
            ("product/epics/sample/STORY-1/decisions/01.md", CONFLICT.replace("stage: test", "stage: plan")
             + ANSWER.replace("answer: b\n", "answer: b\napplies: test\n"))))
        rows = schedule_of(args.gate, root)[0]
        expectations.append(("decisions: a plan's question answered `applies: test` re-plans before the test stage",
                             rows.get("STORY-1", ("", ""))[1] == "plan", rows))
    for root in throwaway():
        # a journey: after its test it goes to the judge, and an epic delivered with an open journey is named
        journey = (story("JOURNEY-1", ("STORY-1",)).replace("status: approved\n", "status: approved\nkind: journey\n")
                   .replace(" (happy path):", ":"))
        backlog_project(root, epic=EPIC + "\n## Journey\n\n- open: which flow must never break\n",
                        story=delivered_story(STORY), extra_sources=(
            ("product/epics/sample/JOURNEY-1/story.md", journey),
            (".dca-factory/runs/STORY-1/document.md", "# Document\n"),
            (".dca-factory/runs/JOURNEY-1/plan.md", "# Plan\n"), (".dca-factory/runs/JOURNEY-1/tests.md", "# Tests\n")))
        rows, _nxt, _wait, listing = schedule_of(args.gate, root)
        expectations.append(("schedule: a journey whose test is written goes to the judge — no build, no tidy",
                             rows.get("JOURNEY-1", ("", ""))[1] == "judge", listing))
    for root in throwaway():
        backlog_project(root, epic=EPIC + "\n## Journey\n\n- open: which flow must never break\n",
                        story=delivered_story(STORY), extra_sources=((".dca-factory/runs/STORY-1/document.md", "# Document\n"),))
        view = subprocess.run([sys.executable, args.cli, "--status", "--part", "backlog"], cwd=root,
                              capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("status: an epic delivered with its journey still open is named, with the skill",
                             "journey   sample: delivered, unguarded — its journey is still open — /factory-backlog"
                             in view, view[-600:]))
    # WP-84 V2: an epic without `## Journey` is no longer a silent decision against one; `- none: <why>` is
    for label, epic, want in (
            ("an epic delivered without a `## Journey` is named unguarded", EPIC,
             "journey   sample: delivered, unguarded — the epic names no journey — /factory-backlog journey sample"),
            ("a `### Journey` heading is no `## Journey` — the epic is still named unguarded",
             EPIC + "\n### Journey\n\n- none: not the section\n",
             "journey   sample: delivered, unguarded — the epic names no journey — /factory-backlog journey sample"),
            ("an epic that decided against a journey (`- none:`) is not named", 
             EPIC + "\n## Journey\n\n- none: a single page, the story's own end-to-end test walks it\n", None)):
        for root in throwaway():
            backlog_project(root, epic=epic, story=delivered_story(STORY),
                            extra_sources=((".dca-factory/runs/STORY-1/document.md", "# Document\n"),))
            view = subprocess.run([sys.executable, args.cli, "--status", "--part", "backlog"], cwd=root,
                                  capture_output=True, text=True, encoding="utf-8").stdout
            expectations.append((f"status: {label}",
                                 (want in view) if want else ("unguarded" not in view and "journey   sample" not in view),
                                 view[-600:]))
    for root in throwaway():
        # 0.63.0: the hint's action names the backlog skill's form with the epic — json, md and text alike
        backlog_project(root, epic=EPIC, story=delivered_story(STORY),
                        extra_sources=((".dca-factory/runs/STORY-1/document.md", "# Document\n"),))
        status = lambda *more: subprocess.run([sys.executable, args.cli, "--status", "--part", "backlog", *more],
                                              cwd=root, capture_output=True, text=True, encoding="utf-8").stdout
        try:
            hints = json.loads(status("--format", "json")).get("journeys", [])
        except ValueError:
            hints = []
        expectations.append(("status: the unguarded epic's action is `/factory-backlog journey <epic>` in json, md and text",
                             [h.get("action", {}).get("skill") for h in hints] == ["/factory-backlog journey sample"]
                             and "`/factory-backlog journey sample`" in status("--format", "md")
                             and "/factory-backlog journey sample" in status(),
                             (hints, status("--format", "md")[-300:])))
    for root in throwaway():
        # a draft waits for its release: the hint names the release form with the story
        backlog_project(root, story=STORY.replace("status: approved", "status: draft"))
        try:
            waiting = json.loads(subprocess.run([sys.executable, args.cli, "--status", "--format", "json"], cwd=root,
                                                capture_output=True, text=True, encoding="utf-8").stdout).get("waiting", [])
        except ValueError:
            waiting = []
        expectations.append(("status: a draft's hint is `/factory-backlog release <story>`",
                             [w.get("action", {}).get("skill") for w in waiting if w.get("story") == "STORY-1"]
                             == ["/factory-backlog release STORY-1"], waiting))
    for root in throwaway():
        # before anything is there: the runner's help explains the factory from the plugin's gate
        shown = subprocess.run([BASH, args.runner, "help", "--format", "json"], cwd=root, capture_output=True,
                               text=True, encoding="utf-8")
        try:
            fresh = json.loads(shown.stdout)
        except ValueError:
            fresh = {}
        expectations.append(("help: works before the pipeline is installed, the first step marked next",
                             shown.returncode == 0 and fresh
                             and [f["mark"] for f in fresh["flow"]] == ["next"] + ["none"] * 6
                             and fresh["next"]["action"]["skill"] == "/dca-new project"
                             and [p["part"] for p in fresh["parts"]] == ["foundation", "inflow", "cycle", "rules"]
                             and {f["step"]: f["shell"] for f in fresh["flow"]}["set up"] == "setup",
                             f"exit {shown.returncode}; {shown.stdout[:200]} {shown.stderr[:200]}"))
    for root in throwaway():
        build_project(root)
        brief = subprocess.run([sys.executable, args.cli, "--status", "--brief"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("status: the brief names a missing project description with /factory-setup",
                             "no project description" in brief and "/factory-setup" in brief, brief.strip()))
        write_file(root, "product/overview.md", PRODUCT)
        write_file(root, "product/tech.md", TECH)
        shutil.rmtree(os.path.join(root, "product", "epics"))
        brief = subprocess.run([sys.executable, args.cli, "--status", "--brief"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        expectations.append(("status: the brief names an empty backlog with /factory-backlog",
                             "backlog is empty" in brief and "/factory-backlog" in brief, brief.strip()))
    # --- the pipeline's texts carry no sample vocabulary ----------------------------------------------
    skills_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    vocabulary = re.compile(r"\b(cart|basket|timer|pricing|e-?commerce|breakstarted|work interval)\b", re.I)
    hits = []
    for folder, _, names in os.walk(skills_root):
        for name in names:
            if name.endswith((".md", ".tmpl")):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as handle:
                    for number, line in enumerate(handle, 1):
                        if vocabulary.search(line):
                            hits.append(f"{os.path.relpath(path, skills_root)}:{number}")
    expectations.append(("vocabulary: no skill, reference or template names a sample's domain",
                         not hits, ", ".join(hits[:5])))
    # the skills call only the runner's verbs, which mirror them (WP-62 item 11)
    verbs = {"setup", "backlog", "run", "status", "decisions", "discover", "follow", "help", "update", "verify", "check",
             "up", "down", "serve", "request", "requests", "rules", "brief", "lessons", "answer", "accept", "reopen",
             "confirm-owned", "release-claim"}
    called = []
    for folder, _, names in os.walk(skills_root):
        for name in names:
            if name.endswith((".md", ".tmpl")):
                path = os.path.join(folder, name)
                for number, line in enumerate(open(path, encoding="utf-8"), 1):
                    for verb in re.findall(r"factory\.sh\s+([a-z][a-z-]*)", line):
                        if verb not in verbs:
                            called.append(f"{os.path.relpath(path, skills_root)}:{number} {verb}")
    expectations.append(("verbs: every `factory.sh <verb>` a skill, reference or template names exists",
                         not called, ", ".join(called[:5])))
    backlog_skill = open(os.path.join(skills_root, "factory-backlog", "SKILL.md"), encoding="utf-8").read()
    expectations.append(("backlog: the question pass reads the three description files and asks about the "
                         "context, the surface and the technical fit",
                         all(w in backlog_skill for w in ("--project", "three files of the", "technical fit",
                                                          "designed map", "/factory-setup")), ""))
    for name, ok, detail in drain(expectations):
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok:
            print(f"          {detail}")
            schedule_failures.append(name)
    failures += [(name, [], "") for name in schedule_failures]

    return run_runner_groups(args, failures, "all" if args.group == "all" else "checks")


#: A stand-in tool for the worktree cases (WP-92): it logs where each stage ran, writes each stage's file, and
#: writes code — a file of its own per story and a line in one file every story touches, so two stories meet.
STAND_IN_WORKTREE = """#!/bin/sh
echo "$FACTORY_STORY $FACTORY_STAGE $(pwd -P)" >> "$FIXTURE_LOG"
# FIXTURE_AWAIT="<story>:<other> …": <story>'s plan waits (a minute at most) until <other> has begun — two slots shown
# to overlap by what they did, not by how fast a machine ran them
for pair in ${FIXTURE_AWAIT:-}; do
  if [ "$FACTORY_STORY" = "${pair%%:*}" ] && [ "$FACTORY_STAGE" = plan ]; then
    i=0; while ! grep -q "^${pair#*:} " "$FIXTURE_LOG" && [ $i -lt 600 ]; do sleep 0.1; i=$((i+1)); done
  fi
done
[ "$FACTORY_STAGE" = plan ] && printf '%s' "$FACTORY_PROMPT" > "$FIXTURE_LOG.prompt"
d=".dca-factory/runs/$FACTORY_STORY"
e=".dca-factory/evidence/$FACTORY_STORY"
rec="product/epics/sample/$FACTORY_STORY/decisions/01.md"
mkdir -p "$d"
case "$FACTORY_STAGE" in
  review:*) mkdir -p "$d/reviews"
    printf '# Review\\n\\n## Findings\\n\\n### must-fix (0)\\n\\n### should-fix (0)\\n\\n### nits (0)\\n' > "$d/reviews/${FACTORY_STAGE#review:}.md" ;;
  plan) printf '## Context\\n## Changes\\n## Acceptance criteria\\n' > "$d/plan.md" ;;
  test) cat "$FIXTURE_DIR/tests.md" > "$d/tests.md" ;;
  build)
    mkdir -p src/main
    printf '%s\\n' "$FACTORY_STORY" > "src/main/$FACTORY_STORY.txt"
    if [ "${FIXTURE_SHARED:-1}" = 1 ]; then
      grep -qx "line from $FACTORY_STORY" src/main/shared.txt 2>/dev/null || printf 'line from %s\\n' "$FACTORY_STORY" >> src/main/shared.txt
    fi
    printf '## Changed\\n\\n## Files\\n- `src/main/%s.txt` — changes\\n' "$FACTORY_STORY" > "$d/build.md"
    [ "${FIXTURE_SHARED:-1}" = 1 ] && printf -- '- `src/main/shared.txt` — changes\\n' >> "$d/build.md"
    # a later round adapts the story to what the main line brought: the profile's compile wants it
    if [ -f "$d/.gate-integrate.txt" ] || ls "$e"/gate-integrate.* >/dev/null 2>&1; then
      : > src/main/adapted; printf -- '- `src/main/adapted` — changes\\n' >> "$d/build.md"
    fi
    if [ "$FACTORY_STORY" = "${FIXTURE_ASKS:-}" ] && [ ! -f "$rec" ]; then
      mkdir -p "$(dirname "$rec")"
      sed "s/STORY-1/$FACTORY_STORY/g; s/stage: plan/stage: build/" "$FIXTURE_DIR/decision.md" > "$rec"
      printf '\\n## needs-human\\ndecision: %s-01\\n' "$FACTORY_STORY" >> "$d/build.md"
    elif [ -f "$rec" ]; then
      printf '\\nDecision %s-01 answered b: archived things are hidden.\\n' "$FACTORY_STORY" >> "$d/build.md"
    fi ;;
  tidy) printf '## Moves\\n\\n## Files\\n' > "$d/tidy.md" ;;
  judge) printf '## Verdict\\nverdict: pass\\n' > "$d/judge.md" ;;
  document) printf '## Glossary\\n' > "$d/document.md" ;;
  integrate)
    for f in $(cat "$e/conflicts"); do
      grep -v -e '^<<<<<<< ' -e '^=======$' -e '^>>>>>>> ' "$f" > "$f.resolved"; mv "$f.resolved" "$f"
    done
    printf '# Integrate\\n\\n| File | The story changed | The main line changed | How both hold |\\n|---|---|---|---|\\n' > "$d/integrate.md" ;;
esac
exit 0
"""


def verify_worktrees(runner, verbose=False):
    """WP-92: every story in a worktree of its own — a story that waits holds nothing, several run at once, and a
    story reaches the main line as one commit once every gate passed on the main line as it is."""
    results = []

    def check(name, ok, detail=""):
        results.append((name, ok, detail))
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok and detail:
            print(f"          {detail}")

    def fixture(root, stories, asks="", profile=None, extra=()):
        backlog_project(root, *stories, extra_sources=(
            ("fixture/tests.md", TESTS), ("fixture/decision.md", DECISION), (".gitignore", "build/\n")) + tuple(extra))
        if profile:
            write_file(root, "dca-factory.profile.yaml", profile)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(STAND_IN_WORKTREE)
        copy_scripts(runner, root)
        for command in (["init", "-q", "-b", "main"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        log = os.path.join(root, ".git", "stand-in.log")
        return log, {"FACTORY_TOOL_CMD": f"sh '{shell_path(os.path.join(root, 'stand-in.sh'))}'",
                     "FIXTURE_LOG": shell_path(log), "FIXTURE_DIR": shell_path(os.path.join(root, "fixture")),
                     "FIXTURE_ASKS": asks, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                     "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

    def lines(log):
        return open(log, encoding="utf-8").read().splitlines() if os.path.isfile(log) else []

    def git_out(root, *args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                              encoding="utf-8", errors="replace").stdout

    def read(root, rel):
        path = os.path.join(root, rel)
        return open(path, encoding="utf-8").read() if os.path.isfile(path) else ""

    # a stage in a worktree that rewrites the gate through the worktree's link changes the main checkout's pipeline:
    # the runner's hash sees it before the next gate, whatever tool the stage ran in
    for root in throwaway():
        log, env = fixture(root, [])
        with open(os.path.join(root, ".agents", "factory", "gate.installed"), "w", encoding="utf-8") as handle:
            handle.write(f"plugin: dca-factory\nsha256: {pipeline_sha(root)}\n")
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "stamp"], cwd=root,
                       capture_output=True)
        with open(os.path.join(root, "stand-in.sh"), "a", encoding="utf-8", newline="\n") as handle:
            handle.write("")
        script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            "  test) cat \"$FIXTURE_DIR/tests.md\" > \"$d/tests.md\" ;;",
            "  test) cat \"$FIXTURE_DIR/tests.md\" > \"$d/tests.md\"; echo '# kinder' >> .agents/factory/story-gate.py ;;", 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        check("worktree: a stage that rewrites the gate through the worktree's link stops the run before the next gate",
              "# kinder" in script and code == 7 and "changed during STORY-1's run, before its test gate" in output
              and "# kinder" in read(root, ".agents/factory/story-gate.py"),
              f"exit {code}; {output.strip()[-300:]}")

    # the story's commit holds what the stages changed and listed: an untracked file the gates' own commands left
    # (a report nobody ignored) stays out of it and is named
    for root in throwaway():
        log, env = fixture(root, [], profile="compile: touch gate-output.junk\n")
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        committed = git_out(root, "show", "--name-only", "--format=", "main~1").split()   # main: the delivery's own commit
        check("integrate: the story's commit takes the files its stages listed, not an untracked file a gate's "
              "command left, and names what it left out",
              code == 0 and "src/main/STORY-1.txt" in committed and "gate-output.junk" not in committed
              and "left out of STORY-1's commit" in output and "gate-output.junk" in output,
              f"exit {code}; {committed}; {output.strip()[-300:]}")

    # 0.85.2: a test file the test stage made reaches the main line's commit — though the tool that wrote it exited
    # non-zero (the window's changes are recorded however it ends) — and the spec's Test line names a test main holds
    flow_test = "src/test/java/com/example/WidgetFlowTest.java"
    new_test_stage = (
        '  test) mkdir -p src/test/java/com/example\n'
        f'    printf \'class WidgetFlowTest {{ void showsTheThing() {{}} }}\\n\' > {flow_test}\n'
        '    sed "s/com.example.WidgetPageTest#showsTheThing/com.example.WidgetFlowTest#showsTheThing/; '
        's#src/test-pages/java/com/example/WidgetPageTest.java#' + flow_test + '#" "$FIXTURE_DIR/tests.md" > "$d/tests.md"\n'
        '    if [ ! -f "$FIXTURE_DIR/../.git/failed-once" ]; then : > "$FIXTURE_DIR/../.git/failed-once"; exit 1; fi ;;\n')

    def new_test_fixture(root, ignore=False):
        log, env = fixture(root, [], extra=((".gitignore", "build/\n" + (flow_test + "\n" if ignore else "")),))
        script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            '  test) cat "$FIXTURE_DIR/tests.md" > "$d/tests.md" ;;\n', new_test_stage, 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                       capture_output=True)
        return log, env

    for root in throwaway():
        log, env = new_test_fixture(root)
        first, out1 = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        made = read(root, ".dca-factory/evidence/STORY-1/stages-made.txt")
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        committed = git_out(root, "show", "--name-only", "--format=", "main~1").split()
        check("integrate: a new test file the test stage made is in the story's commit on main, though the tool that "
              "made it exited non-zero — its window's changes are recorded however it ends",
              first != 0 and flow_test in made and code == 0 and story_delivered(root, "STORY-1")
              and flow_test in committed and "WidgetFlowTest#showsTheThing" in git_out(
                  root, "show", "main:product/spec/widgets/scenarios.md")
              and "tests-committed" in read(root, ".dca-factory/evidence/STORY-1/" + next(
                  (n for n in sorted(os.listdir(os.path.join(root, ".dca-factory/evidence/STORY-1")))
                   if n.startswith("gate-integrate.")), "none")),
              f"first exit {first}; made {made!r}; exit {code}; {committed}; {output.strip()[-400:]}")

    # ... and the delivery refuses a commit that lacks a file a test the story maps sits in (here: ignored), rather than
    # delivering a spec whose Test line names a class the main line does not have
    for root in throwaway():
        log, env = new_test_fixture(root, ignore=True)
        run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        reports = os.path.join(root, ".dca-factory/evidence/STORY-1")
        refused = "".join(read(root, ".dca-factory/evidence/STORY-1/" + n) for n in sorted(os.listdir(reports))
                          if n.startswith("gate-integrate.")) if os.path.isdir(reports) else ""
        check("integrate: a story's commit without the file its mapped test sits in is refused (`tests-committed`), "
              "the story is not delivered and the main line has neither its commit nor its spec lines",
              code != 0 and "gate:fail tests-committed" in refused and flow_test in refused
              and not story_delivered(root, "STORY-1")
              and "WidgetFlowTest" not in git_out(root, "show", "main:product/spec/widgets/scenarios.md"),
              f"exit {code}; {refused.strip()[-500:]}; {output.strip()[-400:]}")

    # #149: integrate commits what the delivery wrote on main — the story's folder and the spec it merged — beside the
    # story's commit, and nothing else of the main checkout; the next story's worktree starts with that spec (WP-112)
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", ["STORY-1"])])
        script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            'case "$FACTORY_STAGE" in\n',
            '[ "$FACTORY_STAGE" = plan ] && grep -qs shows-the-thing product/spec/widgets/scenarios.md '
            '&& echo "$FACTORY_STORY plan sees the spec" >> "$FIXTURE_LOG"\n'
            'case "$FACTORY_STAGE" in\n', 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                       capture_output=True)
        write_file(root, "notes.txt", "a person's own change\n")
        code, output = run_runner(runner, root, "run", env=env)
        status = git_out(root, "status", "--porcelain")
        subjects = git_out(root, "log", "--format=%s", "main")
        check("integrate: the delivery's own files — the story's folder and the spec it merged — are committed on main "
              "with the story; nothing else of the main checkout is, and the next story's worktree has the spec",
              code == 0 and story_delivered(root, "STORY-1") and story_delivered(root, "STORY-2")
              and "product/" not in status and "notes.txt" in status
              and "shows-the-thing" in git_out(root, "show", "main:product/spec/widgets/scenarios.md")
              and "status: delivered" in git_out(root, "show", "main:product/epics/sample/STORY-1/story.md")
              and "STORY-2 plan sees the spec" in lines(log),
              f"exit {code}; status {status!r}; {subjects!r}; {lines(log)[-3:]}; {output.strip().splitlines()[-6:]}")

    # #149: the main line moves while the integrate gate runs the suite (a person's commit): the fast-forward fails,
    # the integrate step merges the main line again, holds it to the gate once more and delivers — no round spent
    # (WP-112)
    for root in throwaway():
        moves = ('git log -1 --format=%s | grep -q "^feat(" && [ -n "${FACTORY_HOME:-}" ] '
                 '&& [ ! -f "$FACTORY_HOME/.git/moved" ] && { : > "$FACTORY_HOME/.git/moved"; '
                 'echo by-hand > "$FACTORY_HOME/by-hand.txt"; git -C "$FACTORY_HOME" add by-hand.txt; '
                 'git -C "$FACTORY_HOME" commit -qm "a commit by hand" -- by-hand.txt; }\nexit 0\n')
        log, env = fixture(root, [], profile="compile: sh moves.sh\n", extra=(("moves.sh", moves),))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        subjects = git_out(root, "log", "--format=%s", "main")
        check("integrate: the main line moves between the integrate gate and the fast-forward — the runner merges it "
              "again, the gate holds the story once more, and the story is delivered without a round",
              code == 0 and story_delivered(root, "STORY-1") and "a commit by hand" in subjects
              and "feat(widgets): A sample story" in subjects and read(root, "src/main/STORY-1.txt") == "STORY-1\n"
              and "merged again" in output
              and not os.path.isfile(os.path.join(root, ".dca-factory/evidence/STORY-1/.rounds")),
              f"exit {code}; {subjects!r}; {[l for l in output.splitlines() if 'fail' in l or 'moved' in l]}")

    # #149: while the runner itself works — the integrate gate with the suite — the journal holds its step as running:
    # the status (text and JSON) shows "integrate" with its clock, and nothing advises taking the story up (WP-112)
    for root in throwaway():
        peek = ('git log -1 --format=%s | grep -q "^feat(" && [ -n "${FACTORY_HOME:-}" ] '
                '&& [ ! -f "$FACTORY_HOME/.git/peeked" ] && { : > "$FACTORY_HOME/.git/peeked"; h="$FACTORY_HOME"; '
                f'( cd "$h" && unset FACTORY_HOME && "{shell_path(sys.executable)}" .agents/factory/factory-cli.py '
                '--status --format json > .git/status.json; '
                f'"{shell_path(sys.executable)}" .agents/factory/factory-cli.py --status > .git/status.txt; '
                f'"{shell_path(sys.executable)}" .agents/factory/factory-cli.py --schedule > .git/schedule.txt ); }}\n'
                'exit 0\n')
        log, env = fixture(root, [], profile="compile: sh peek.sh\n", extra=(("peek.sh", peek),))
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        try:
            status = json.loads(read(root, ".git/status.json") or "{}")
        except ValueError:
            status = {}
        running = [r for r in status.get("running", []) if r.get("story") == "STORY-1"]
        text, listing = read(root, ".git/status.txt"), read(root, ".git/schedule.txt")
        check("status: while the runner runs its integrate step, `status --format json` names it running with its "
              "clock, the text status shows it, and neither the schedule nor the status advises taking the story up",
              code == 0 and story_delivered(root, "STORY-1") and len(running) == 1
              and running[0].get("stage") == "integrate" and running[0].get("since") and not running[0].get("interrupted")
              and re.search(r"STORY-1\s+integrate", text) is not None
              and "STORY-1  running" in listing and "takes it up" not in listing + text,
              f"exit {code}; running {status.get('running')}; {text[-400:]!r}; {listing[-300:]!r}")

    # #170: the delivery commit holds the story's whole record — no journal line of the delivery is left behind
    for root in throwaway():
        log, env = fixture(root, [])
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=env)
        journal = ".dca-factory/evidence/STORY-1/journal.tsv"
        committed = git_out(root, "show", f"HEAD:{journal}")
        dirty = git_out(root, "status", "--porcelain", "--untracked-files=no", "--", ".dca-factory/evidence")
        check("integrate: the delivery commit holds the story's whole record — the gate's verdict and the end of the "
              "integrate step journaled before it, nothing of the delivery left in the checkout after it",
              code == 0 and story_delivered(root, "STORY-1") and not dirty.strip()
              and "\tgate\tintegrate\texit=0" in committed and "\tstep-end\tintegrate\texit=0" in committed
              and committed.count("\tstep-end\tintegrate\t") == 1,
              f"exit {code}; dirty {dirty!r}; tail {committed.splitlines()[-3:]}")
        check("integrate: the journal is the story's record in the delivery commit — no later update writes the "
              "`record` line into a delivered story's journal", "\trecord\t1" in committed,
              f"tail {committed.splitlines()[-3:]}")

    # one slot: a story that waits with code in its worktree does not stop the next; answered, it resumes there,
    # meets the other story's change in a file both touched, and the integrate step makes both hold
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", [])], asks="STORY-1")
        code, output = run_runner(runner, root, "run", env=env)
        ran = lines(log)
        worktrees = git_out(root, "worktree", "list")
        subjects = git_out(root, "log", "--format=%s%n%b", "main")
        rows, _nxt, _w, _listing = schedule_of(os.path.join(root, ".agents", "factory", "story-gate.py"), root)
        check("worktree: every stage of a story runs in its own worktree under .dca-factory/worktrees/",
              ran and all(f".dca-factory/worktrees/{l.split()[0]}" in l for l in ran), ran[:3])
        asked_left = git_out(root, "status", "--porcelain", "--", "product")
        check("worktree: the question a stage wrote is committed on main when the run stops for it — nothing of it "
              "waits in the person's checkout", "chore(STORY-1): ask" in subjects and not asked_left.strip(),
              f"{subjects[:300]!r} {asked_left!r}")
        prompt = read(root, ".git/stand-in.log.prompt")
        check("worktree: the stage's prompt names the cli as the allow-list does — relative, through the worktree's "
              "link — and says the stage works in its worktree",
              " .agents/factory/factory-cli.py --contract" in prompt and shell_path(root) + "/.agents" not in prompt
              and "own worktree" in prompt, prompt[-600:])
        check("worktree: with one slot, a story that waits for an answer with its code in its worktree does not stop "
              "the next story — that one is integrated: one commit on main, delivered, its worktree and branch gone",
              code == 0 and rows.get("STORY-1", ("",))[0] == "waiting" and story_delivered(root, "STORY-2")
              and not story_delivered(root, "STORY-1")
              and "feat(widgets): A sample story" in subjects and "Story: STORY-2" in subjects
              and read(root, "src/main/STORY-2.txt") == "STORY-2\n"
              and "STORY-1" in worktrees and "STORY-2" not in worktrees
              and not git_out(root, "branch", "--list", "story/STORY-2").strip()
              and os.path.isfile(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"))
              and "src/" not in git_out(root, "status", "--porcelain"),
              f"exit {code}; {rows}; {worktrees}; {subjects}; {output.strip().splitlines()[-6:]}")
        with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
            handle.write(ANSWER)
        cli = cli_of(os.path.join(root, ".agents", "factory", "story-gate.py"))
        session = subprocess.run([sys.executable, cli, "--schedule"], cwd=root, capture_output=True, text=True,
                                 encoding="utf-8").stdout
        named = subprocess.run([sys.executable, cli, "--story", "STORY-1", "--start"], cwd=root, capture_output=True,
                               text=True, encoding="utf-8").stdout
        runner_view = subprocess.run([sys.executable, cli, "--story", "STORY-1", "--start", "--slots", "1"], cwd=root,
                                     capture_output=True, text=True, encoding="utf-8").stdout
        check("worktree: a session does not take up a story whose code is in its worktree — the schedule and the "
              "story's start name the runner; the runner's own view resumes it at the stage that asked",
              "next: none — STORY-1 has its code in its worktree" in session
              and "start: none" in named and "factory.sh run --story STORY-1" in named
              and "start: build" in runner_view,
              f"{session.strip()[-200:]} | {named.strip()} | {runner_view.strip()}")
        code, output = run_runner(runner, root, "run", env=env)
        ran = lines(log)
        shared = read(root, "src/main/shared.txt")
        check("worktree: answered, the waiting story resumes in its worktree; the merge with the main line stops on "
              "the file both stories touched, the integrate stage resolves it, and the story lands as one more commit",
              code == 0 and story_delivered(root, "STORY-1") and "STORY-1 integrate" in " ".join(ran)
              and "line from STORY-1" in shared and "line from STORY-2" in shared and "<<<<<<<" not in shared
              and git_out(root, "log", "--format=%s", "main").count("feat(widgets)") == 2
              and git_out(root, "worktree", "list").count("\n") == 1
              and not git_out(root, "branch", "--list", "story/*").strip()
              and os.path.isfile(os.path.join(root, ".dca-factory/runs/STORY-1/integrate.md")),
              f"exit {code}; shared {shared!r}; {git_out(root, 'log', '--oneline', 'main')}; "
              f"{output.strip().splitlines()[-8:]}")

    # #135: a story that waits gains a dependency; answered, the schedule holds it until the dependency is delivered,
    # and it resumes on the main line as it is then — merged, where its own change is in the way, with the integrate
    # stage resolving the file both touched — so its next stage sees the dependency's code (WP-111)
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", [])], asks="STORY-1")
        script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            'case "$FACTORY_STAGE" in\n',
            '[ -f src/main/STORY-2.txt ] && echo "$FACTORY_STORY $FACTORY_STAGE sees STORY-2" >> "$FIXTURE_LOG"\n'
            'case "$FACTORY_STAGE" in\n', 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                       capture_output=True)
        second = os.path.join(root, "product/epics/sample/STORY-2/story.md")
        first = os.path.join(root, "product/epics/sample/STORY-1/story.md")
        def set_field(path, old, new):
            text = open(path, encoding="utf-8").read()
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text.replace(old, new, 1))
        set_field(second, "status: approved", "status: draft")
        run_runner(runner, root, "run", env=env)
        waited = "STORY-1" in git_out(root, "worktree", "list") and not story_delivered(root, "STORY-2")
        set_field(first, "depends_on: []", "depends_on: [STORY-2]")
        set_field(second, "status: draft", "status: approved")
        with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
            handle.write(ANSWER)
        rows, nxt, _w, listing = schedule_of(os.path.join(root, ".agents", "factory", "story-gate.py"), root)
        named = subprocess.run([sys.executable, cli_of(os.path.join(root, ".agents", "factory", "story-gate.py")),
                                "--story", "STORY-1", "--start", "--slots", "1"], cwd=root, capture_output=True,
                               text=True, encoding="utf-8").stdout
        check("schedule: an answered story that gained a dependency while it waited is held until the dependency is "
              "delivered — the dependency is next",
              waited and rows.get("STORY-1", ("",))[0] == "blocked" and nxt.startswith("STORY-2")
              and "start: none" in named, f"{rows} {nxt!r} | {named.strip()}")
        code, output = run_runner(runner, root, "run", env=env)
        ran = lines(log)
        shared = read(root, "src/main/shared.txt")
        check("worktree: a resumed story whose own change is in the way is merged with the main line before its next "
              "stage — the integrate stage resolves the file both touched, the stage sees the dependency's code",
              code == 0 and story_delivered(root, "STORY-1") and story_delivered(root, "STORY-2")
              and "STORY-1 build sees STORY-2" in ran
              and min(i for i, l in enumerate(ran) if l.startswith("STORY-1 integrate ")) < ran.index("STORY-1 build sees STORY-2")
              and "line from STORY-1" in shared and "line from STORY-2" in shared and "<<<<<<<" not in shared
              and git_out(root, "log", "--format=%s", "main").count("feat(widgets)") == 2,
              f"exit {code}; {[l.split()[0:2] + l.split()[3:] for l in ran][-12:]}; shared {shared!r}; "
              f"{output.strip().splitlines()[-8:]}")

    # while a story waits, the main line changes a test that existed before the story and a file git tracks
    # although .gitignore names it; resumed, the story takes the main line in (fast-forward; merged where its own
    # change is in the way; through the integrate stage where both changed the same lines) and what the main line
    # brought counts as base — its build gate passes tests-kept and
    # files-listed. A story that weakens an existing test itself, before the merge (committed by the runner's merge)
    # or after it, is still refused.
    kept = ("class KeptTest {\n  void one() {\n    assertEquals(1, one());\n  }\n"
            "  void two() {\n    assertEquals(2, two());\n  }\n}\n")
    kept_rel = "src/test/java/com/example/KeptTest.java"
    shared = "top\none\ntwo\nthree\n"
    for way, weaken in (("fast-forward", ""), ("merge", ""), ("conflict", ""), ("merge", "before"), ("merge", "after")):
        for root in throwaway():
            log, env = fixture(root, [], asks="STORY-1", extra=((kept_rel, kept),)
                               + ((("src/main/shared.txt", shared),) if way == "merge" else ()))
            script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
                'case "$FACTORY_STAGE" in\n',
                'if [ "$FACTORY_STAGE" = build ] && [ -n "${FIXTURE_WEAKEN:-}" ]; then\n'
                '  if { [ "$FIXTURE_WEAKEN" = before ] && [ ! -f "$rec" ]; } || '
                '{ [ "$FIXTURE_WEAKEN" = after ] && [ -f "$rec" ]; }; then\n'
                f'    grep -v "assertEquals(1, one());" {kept_rel} > kept.tmp && mv kept.tmp {kept_rel}\n'
                '  fi\nfi\n'
                'case "$FACTORY_STAGE" in\n', 1).replace(
                'esac\nexit 0\n',
                'esac\n[ "$FACTORY_STAGE" = build ] && [ -n "${FIXTURE_WEAKEN:-}" ] && '
                f'printf -- \'- `{kept_rel}` — changes\\n\' >> "$d/build.md"\nexit 0\n', 1)
            with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(script)
            with open(os.path.join(root, ".gitignore"), "a", encoding="utf-8", newline="\n") as handle:
                handle.write(".vscode/\n")
            write_file(root, ".vscode/settings.json", "{}\n")
            subprocess.run(["git", "add", "-f", ".vscode/settings.json"], cwd=root, capture_output=True)
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                           capture_output=True)
            env = dict(env, FIXTURE_WEAKEN=weaken)
            run_runner(runner, root, "run", env=env)
            waited = "STORY-1" in git_out(root, "worktree", "list") and not story_delivered(root, "STORY-1")
            write_file(root, kept_rel, kept.replace("assertEquals(2, two());", "assertEquals(3, two());"))
            write_file(root, ".vscode/settings.json", '{ "editor.tabSize": 2 }\n')
            if way != "fast-forward":
                write_file(root, "src/main/shared.txt", shared.replace("top", "top from main") if way == "merge"
                           else "line from main\n")
            subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "main moves on"],
                           cwd=root, capture_output=True)
            with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
                handle.write(ANSWER)
            code, output = run_runner(runner, root, "run", env=env)
            evidence = os.path.join(root, ".dca-factory/evidence/STORY-1")
            gates = "".join(read(root, os.path.join(".dca-factory/evidence/STORY-1", name))
                            for name in sorted(os.listdir(evidence)) if name.startswith("gate-build"))
            moved = {"fast-forward": "STORY-1 moved onto main as it is now", "merge": "STORY-1 merged with main as it is now",
                     "conflict": "STORY-1 meets main in src/main/shared.txt"}[way] in output
            if not weaken:
                check(f"worktree: a resumed story takes in ({way}) a main line that changed an existing test and a "
                      f"tracked file .gitignore names — its build gate counts neither as the story's, it is delivered",
                      waited and moved and code == 0 and story_delivered(root, "STORY-1")
                      and "assertEquals(3, two());" in read(root, kept_rel)
                      and "fail files-listed" not in gates and "fail tests-kept" not in gates,
                      f"waited {waited}; moved {moved}; exit {code}; "
                      f"{[l for l in gates.splitlines() if 'fail' in l][:4]}; {output.strip().splitlines()[-6:]}")
            else:
                check(f"worktree: a resumed story that weakens an existing test itself, {weaken} the merge with the main "
                      f"line, is still refused by tests-kept",
                      waited and moved and not story_delivered(root, "STORY-1")
                      and f"fail tests-kept — {kept_rel} existed before this story" in gates
                      and "fail files-listed" not in gates,
                      f"waited {waited}; moved {moved}; exit {code}; "
                      f"{[l for l in gates.splitlines() if 'fail' in l][:4]}; {output.strip().splitlines()[-6:]}")

    # #150: while a story waits, the main line changes one of the story's own mapped test files; resumed, the merge
    # leaves the red proof about the earlier version — the runner sends the story to its test stage, which records
    # the test as it now is, before the stage that asked runs again: no question, no round. A main line that changed
    # another file leaves the red proof as it was, and the story resumes where it asked.
    ledger_py = ("import hashlib\nfor s, p in ((\"com.example.WidgetPageTest#showsTheThing\", "
                 "\"src/test-pages/java/com/example/WidgetPageTest.java\"), (\"com.example.WidgetUnitTest#"
                 "showsNothingWhenEmpty\", \"src/test/java/com/example/WidgetUnitTest.java\")):\n"
                 "    print(s + \"\\t\" + hashlib.sha256(open(p, \"rb\").read()).hexdigest())\n")
    for changed, shared_builder in (("src/test-pages/java/com/example/WidgetPageTest.java", "0"), ("README.md", "0"),
                                    ("src/test-pages/java/com/example/WidgetPageTest.java", "1")):
        for root in throwaway():
            log, env = fixture(root, [], asks="STORY-1", extra=(("fixture/ledger.py", ledger_py),))
            script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
                '  test) cat "$FIXTURE_DIR/tests.md" > "$d/tests.md" ;;',
                '  test) cat "$FIXTURE_DIR/tests.md" > "$d/tests.md"; mkdir -p "$e"\n'
                '    "$FIXTURE_PY" "$FIXTURE_DIR/ledger.py" > "$e/.tests-red"\n'
                '    printf \'%s\' "$FACTORY_PROMPT" > "$FIXTURE_LOG.test-prompt" ;;\n'
                '  builder) printf \'%s\' "$FACTORY_PROMPT" > "$FIXTURE_LOG.builder-prompt" ;;', 1)
            with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(script)
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                           capture_output=True)
            env = dict(env, FIXTURE_PY=shell_path(sys.executable))
            run_runner(runner, root, "run", env=env)
            evidence = os.path.join(root, ".dca-factory/evidence/STORY-1")
            recorded = read(root, ".dca-factory/evidence/STORY-1/.tests-red")
            waited = "STORY-1" in git_out(root, "worktree", "list") and not story_delivered(root, "STORY-1") \
                and recorded.count("\n") == 2
            write_file(root, changed, read(root, changed) + "// main's line\n")
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "main moves on"],
                           cwd=root, capture_output=True)
            with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
                handle.write(ANSWER)
            before = len(lines(log))
            code, output = run_runner(runner, root, "run", *(["--story", "STORY-1", "--max-stages", "1"]
                                                             if shared_builder == "1" else []),
                                      env=dict(env, FACTORY_SHARED_BUILDER=shared_builder))
            resumed = [l.split()[1] for l in lines(log)[before:]]
            if shared_builder == "1":
                # the stand-in carries no shared session: what counts is what the runner hands the builder
                prompt = read(root, ".git/stand-in.log.builder-prompt")
                check("worktree: shared, the builder of a resumed story whose own mapped test the main line changed "
                      "starts at the test stage and is told which tests to record on the merged files",
                      waited and resumed[:1] == ["builder"]
                      and "this one session: test, build." in prompt
                      and "the main line was merged into the story's branch" in prompt and "WidgetPageTest.java" in prompt,
                      f"waited {waited}; resumed {resumed}; prompt {prompt[:300]!r}")
                continue
            prompt = read(root, ".git/stand-in.log.test-prompt")
            journal = read(root, os.path.relpath(live_journal(os.path.join(root, ".dca-factory/evidence/STORY-1/journal.tsv")), root))
            records = os.listdir(os.path.join(root, "product/epics/sample/STORY-1/decisions"))
            if changed.endswith(".java"):
                check("worktree: a resumed story whose own mapped test the main line changed goes to its test stage "
                      "first — the red proof is recorded on the merged file, then build runs again; no question, no "
                      "round, and the story is delivered",
                      waited and code == 0 and story_delivered(root, "STORY-1") and resumed[:2] == ["test", "build"]
                      and "changed after the test stage saw it fail" in output and "WidgetPageTest.java" in output
                      and "the main line was merged into the story's branch" in prompt
                      and "\tred-stale\ttest\tfrom=build" in journal and records == ["01.md"]
                      and not os.path.isfile(os.path.join(evidence, ".rounds"))
                      and read(root, ".dca-factory/evidence/STORY-1/.tests-red") != recorded,
                      f"waited {waited}; exit {code}; resumed {resumed}; records {records}; "
                      f"{output.strip().splitlines()[-8:]}")
            else:
                check("worktree: a resumed story whose tests the main line left alone keeps its red proof and resumes "
                      "at the stage that asked",
                      waited and code == 0 and story_delivered(root, "STORY-1") and resumed[:1] == ["build"]
                      and "test" not in resumed and "red-stale" not in journal
                      and read(root, ".dca-factory/evidence/STORY-1/.tests-red") == recorded,
                      f"waited {waited}; exit {code}; resumed {resumed}; {output.strip().splitlines()[-8:]}")

    # #138: `run --keep-going` — a story that stops is skipped with what depends on it, the run goes on with what can
    # start and ends when nothing more can; without the flag the stop ends the run; a stop file still ends it (WP-111)
    for mode in ("plain", "keep-going", "parallel", "stop-file"):
        for root in throwaway():
            log, env = fixture(root, [("STORY-2", ["STORY-1"]), ("STORY-3", [])])
            script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
                'case "$FACTORY_STAGE" in\n',
                'if [ "$FACTORY_STORY" = STORY-1 ] && [ "$FACTORY_STAGE" = plan ]; then\n'
                '  [ -n "${FIXTURE_STOP:-}" ] && : > "$FACTORY_HOME/.dca-factory/stop"; exit 1\nfi\n'
                'case "$FACTORY_STAGE" in\n', 1)
            with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(script)
            subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                           capture_output=True)
            if mode == "stop-file":
                env["FIXTURE_STOP"] = "1"
            code, output = run_runner(runner, root, "run", *(["--keep-going"] if mode != "plain" else []),
                                      *(["--parallel", "2"] if mode == "parallel" else []), env=env)
            delivered = [s for s in ("STORY-1", "STORY-2", "STORY-3") if story_delivered(root, s)]
            if mode == "plain":
                ok = code == 1 and delivered == [] and "the backlog run ends here" in output
                name = "keep going: without --keep-going a stopped story ends the backlog run"
            elif mode in ("keep-going", "parallel"):
                ok = code == 1 and delivered == ["STORY-3"] and "--keep-going skips it" in output \
                    and "skipped: STORY-1 (exit 1)" in output and not any(l.startswith("STORY-2 ") for l in lines(log))
                name = ("keep going: with --keep-going" + (" --parallel 2" if mode == "parallel" else "")
                        + " a stopped story is skipped with what depends on it, the run delivers what can start and "
                        "ends when nothing more can, with the stop's exit")
            else:
                ok = delivered == [] and "exists — the backlog run stops here" in output
                name = "keep going: a stop file from the guard still ends a --keep-going run"
            check(name, ok, f"exit {code}; delivered {delivered}; {output.strip().splitlines()[-6:]}")
    # the schedule's side: a story named under --skip reads as stopped, and what depends on it is blocked
    for root in throwaway():
        backlog_project(root, ("STORY-2", ["STORY-1"]), ("STORY-3", []))
        cli = cli_of(os.path.join(os.path.dirname(runner), "story-gate.py"))
        listing = subprocess.run([sys.executable, cli, "--schedule", "--slots", "1", "--skip", "STORY-1"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8").stdout
        check("schedule: `--skip` reads a story that stopped in this run as stopped, blocks what depends on it, and "
              "names the next story that can start",
              "STORY-1  stopped" in listing and "STORY-2  blocked" in listing and "next: STORY-3 plan" in listing, listing)

    # #141: the integrate stage's resolution goes through the profile's formatter before the merge is committed and
    # gated — a resolution the formatter would correct costs no round (WP-111)
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", [])], asks="STORY-1",
                           profile="compile: true\nformat: sh fmt-check.sh\nformatFix: sh fmt-fix.sh\n",
                           extra=(("fmt-check.sh", "! grep -rq UNFORMATTED src/main\n"),
                                  ("fmt-fix.sh", 'for f in src/main/*.txt; do grep -v UNFORMATTED "$f" > "$f.fmt"; '
                                                 'mv "$f.fmt" "$f"; done\n')))
        script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            "grep -v -e '^<<<<<<< ' -e '^=======$' -e '^>>>>>>> ' \"$f\" > \"$f.resolved\"; mv \"$f.resolved\" \"$f\"",
            "grep -v -e '^<<<<<<< ' -e '^=======$' -e '^>>>>>>> ' \"$f\" > \"$f.resolved\"; mv \"$f.resolved\" \"$f\"; "
            "echo UNFORMATTED >> \"$f\"", 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                       capture_output=True)
        run_runner(runner, root, "run", env=env)
        with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
            handle.write(ANSWER)
        code, output = run_runner(runner, root, "run", env=env)
        shared = read(root, "src/main/shared.txt")
        check("integrate: the files the integrate stage resolved go through the profile's `formatFix:` before the "
              "merge is committed — the format check passes, no round is spent",
              "echo UNFORMATTED" in script and code == 0 and story_delivered(root, "STORY-1")
              and "UNFORMATTED" not in shared and "line from STORY-1" in shared and "line from STORY-2" in shared
              and "formatFix" in output and not os.path.isfile(os.path.join(root, ".dca-factory/evidence/STORY-1/.rounds")),
              f"exit {code}; shared {shared!r}; {output.strip().splitlines()[-8:]}")

    # #151: the integrate stage's resolution takes the story's side of a test both stories added a case to, dropping
    # the main line's case: the runner names the lost line and starts the integrate stage again — no round, no person,
    # and no stage gate after it calls the dropped case the story's
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", [])], asks="STORY-1")
        shared_test = "src/test/java/com/example/SharedTest.java"
        script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            '  test) cat "$FIXTURE_DIR/tests.md" > "$d/tests.md" ;;',
            '  test) cat "$FIXTURE_DIR/tests.md" > "$d/tests.md"; mkdir -p src/test/java/com/example; '
            f'[ -f {shared_test} ] || echo "class SharedTest {{" > {shared_test}; '
            f'printf \'  @Test void caseFrom%s() {{}}\\n\' "$FACTORY_STORY" >> {shared_test}; '
            f'printf -- \'- {shared_test}\\n\' >> "$d/tests.md" ;;', 1).replace(
            '    for f in $(cat "$e/conflicts"); do\n',
            '    case "$FACTORY_PROMPT" in *"main line\'s side back"*)\n'
            f'      git show main:{shared_test} | while IFS= read -r l; do grep -qxF "$l" {shared_test} || '
            f'printf \'%s\\n\' "$l" >> {shared_test}; done; echo "$FACTORY_STORY integrate repaired" >> "$FIXTURE_LOG" ;;\n'
            '    esac\n'
            '    for f in $(cat "$e/conflicts" 2>/dev/null); do\n'
            f'      [ "$f" = {shared_test} ] && {{ awk \'/^<<<<<<< /{{s=0;next}} /^=======$/{{s=1;next}} /^>>>>>>> /{{s=0;next}} !s\' '
            '"$f" > "$f.resolved"; mv "$f.resolved" "$f"; continue; }\n', 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                       capture_output=True)
        run_runner(runner, root, "run", env=env)
        with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
            handle.write(ANSWER)
        code, output = run_runner(runner, root, "run", env=env)
        kept = read(root, shared_test)
        check("integrate: a resolution that drops the main line's case from a test both stories changed goes back to the "
              "integrate stage with the lost line named — both cases land, no round is spent, no stage gate refuses",
              "awk" in script and code == 0 and story_delivered(root, "STORY-1")
              and "caseFromSTORY-1" in kept and "caseFromSTORY-2" in kept and "<<<<<<<" not in kept
              and "STORY-1 integrate repaired" in lines(log)
              and "changed a test the main line holds" in output and "caseFromSTORY-2" in output
              and "tests-kept" not in " ".join(l for l in output.splitlines() if "fail" in l)
              and not os.path.isfile(os.path.join(root, ".dca-factory/evidence/STORY-1/.rounds")),
              f"exit {code}; kept {kept!r}; {lines(log)[-4:]}; {output.strip().splitlines()[-10:]}")

    # a waiting story the person sets superseded: the next run removes its worktree and branch, nothing of it on main
    for root in throwaway():
        log, env = fixture(root, [], asks="STORY-1")
        run_runner(runner, root, "run", env=env)
        story = os.path.join(root, "product/epics/sample/STORY-1/story.md")
        waited = "STORY-1" in git_out(root, "worktree", "list")
        text = read(root, "product/epics/sample/STORY-1/story.md")
        with open(story, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(re.sub(r"(?m)^status: .*$", "status: superseded", text, count=1))
        code, output = run_runner(runner, root, "run", env=env)
        check("worktree: a waiting story set superseded loses its worktree and its branch when the runner next "
              "starts; nothing of it reaches the main line",
              waited and code == 0 and "STORY-1" not in git_out(root, "worktree", "list")
              and not git_out(root, "branch", "--list", "story/*").strip()
              and not os.path.exists(os.path.join(root, "src/main/STORY-1.txt"))
              and "STORY-1 — superseded" in output,
              f"waited {waited}; exit {code}; {git_out(root, 'worktree', 'list')}; {output.strip().splitlines()[-6:]}")

    # two slots: two independent stories at once, each in its worktree, every line named by its story; the one that
    # depends on another starts once that one is on the main line
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", []), ("STORY-3", ["STORY-1"])])
        env["FIXTURE_AWAIT"] = "STORY-1:STORY-2 STORY-2:STORY-1"
        code, output = run_runner(runner, root, "run", "--parallel", "2", env=env)
        ran = lines(log)
        first = lambda story: next((i for i, l in enumerate(ran) if l.startswith(story + " ")), -1)
        last = lambda story, stage: max((i for i, l in enumerate(ran) if l.startswith(f"{story} {stage}")), default=-1)
        check("parallel: with --parallel 2 two independent stories run at once, each line of the run named by its "
              "story; the dependent one starts after the story it needs is integrated; all three on main",
              code == 0 and all(story_delivered(root, s) for s in ("STORY-1", "STORY-2", "STORY-3"))
              and first("STORY-2") < last("STORY-1", "document") and first("STORY-1") < last("STORY-2", "document")
              and first("STORY-3") > last("STORY-1", "document")
              and "[STORY-1] " in output and "[STORY-2] " in output
              and git_out(root, "log", "--format=%s", "main").count("feat(widgets)") == 3
              and "<<<<<<<" not in read(root, "src/main/shared.txt")
              and git_out(root, "worktree", "list").count("\n") == 1,
              f"exit {code}; {ran}; {git_out(root, 'log', '--oneline', 'main')}; {output.strip().splitlines()[-6:]}")

    # a story that waits with code nobody else touched moves onto the main line before it resumes: its next stage
    # sees what the other story delivered, and the integration needs no hand
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", [])], asks="STORY-1")
        env["FIXTURE_SHARED"] = "0"
        run_runner(runner, root, "run", env=env)
        with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
            handle.write(ANSWER)
        code, output = run_runner(runner, root, "run", env=env)
        ran = lines(log)
        check("worktree: a resumed story with nothing in the way moves onto the main line first — the other story's "
              "code is in its worktree before its next stage, and the integration needs no agent",
              code == 0 and story_delivered(root, "STORY-1") and "STORY-1 moved onto main as it is now" in output
              and not any(l.startswith("STORY-1 integrate") for l in ran)
              and read(root, "src/main/STORY-2.txt") and read(root, "src/main/STORY-1.txt"),
              f"exit {code}; {output.strip().splitlines()[-6:]}")

    # the integrate gate holds the merged tree to the checks: where the main line's change breaks the story, the gate
    # refuses, the build stage runs again in the worktree as a round, and the story is integrated after it
    for root in throwaway():
        check_sh = ("#!/bin/sh\n[ -f src/main/STORY-1.txt ] && grep -qx STORY-2 src/main/STORY-2.txt 2>/dev/null "
                    "&& [ ! -f src/main/adapted ] && { echo 'STORY-1 does not fit STORY-2 yet'; exit 1; }\nexit 0\n")
        log, env = fixture(root, [], asks="STORY-1", profile="compile: sh check.sh\n",
                           extra=(("check.sh", check_sh),))
        env["FIXTURE_SHARED"] = "0"
        run_runner(runner, root, "run", env=env)
        with open(os.path.join(root, "product/epics/sample/STORY-1/decisions/01.md"), "a", encoding="utf-8") as handle:
            handle.write(ANSWER)
        # the main line moves after STORY-1 resumed, while its build runs: only the integration meets it
        script = open(os.path.join(root, "stand-in.sh"), encoding="utf-8").read().replace(
            '    elif [ -f "$rec" ]; then\n',
            '    elif [ -f "$rec" ]; then\n'
            '      if [ ! -f "$FACTORY_HOME/.git/moved" ]; then : > "$FACTORY_HOME/.git/moved"; '
            'mkdir -p "$FACTORY_HOME/src/main"; printf "STORY-2\\n" > "$FACTORY_HOME/src/main/STORY-2.txt"; '
            'git -C "$FACTORY_HOME" add src/main/STORY-2.txt; git -C "$FACTORY_HOME" commit -qm "the main line moves"; fi\n', 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "stand-in"], cwd=root,
                       capture_output=True)
        code, output = run_runner(runner, root, "run", env=env)
        ran = lines(log)
        builds = [l for l in ran if l.startswith("STORY-1 build")]
        check("integrate: the gate on the merged tree refuses what the main line broke — the build stage runs again in "
              "the worktree as a round, and the story is integrated after it",
              code == 0 and story_delivered(root, "STORY-1") and len(builds) == 3
              and "gate 'integrate' refused the story on the main line" in output
              and read(root, ".dca-factory/evidence/STORY-1/.rounds").strip() == "1"
              and os.path.isfile(os.path.join(root, "src/main/adapted")),
              f"exit {code}; builds {len(builds)}; {output.strip().splitlines()[-8:]}")

    # how many at once: the profile's `parallel:`, FACTORY_PARALLEL over it, and a value that is no number stops the run
    for root, second, third in throwaway(3):
        log, env = fixture(root, [], profile="compile: true\nparallel: 2\n")
        _c, out_profile = run_runner(runner, root, "run", env=env)
        log, env = fixture(second, [], profile="compile: true\nparallel: 2\n")
        _c, out_env = run_runner(runner, second, "run", env=dict(env, FACTORY_PARALLEL="3"))
        log, env = fixture(third, [], profile="compile: true\nparallel: two\n")
        code_bad, out_bad = run_runner(runner, third, "run", env=env)
        check("parallel: the profile's `parallel:` sets the slots, FACTORY_PARALLEL overrides it, and one that is no whole "
              "number stops the run",
              "(slots: 2)" in out_profile and "(slots: 3)" in out_env
              and code_bad == 2 and "parallel takes a whole number" in out_bad,
              f"{out_profile.strip()[-200:]} | {out_env.strip()[-200:]} | {code_bad}: {out_bad.strip()[-200:]}")

    # the schedule with slots: what this runner runs counts, and between stories of one epic the one whose context
    # no running story changes goes first
    for root in throwaway():
        backlog_project(root, ("STORY-2", []), ("STORY-4", []))
        path = os.path.join(root, "product/epics/sample/STORY-4/story.md")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text.replace("context: Widgets", "context: Gadgets"))
        cli = cli_of(os.path.join(os.path.dirname(runner), "story-gate.py"))
        listing = subprocess.run([sys.executable, cli, "--schedule", "--slots", "2", "--busy", "STORY-1"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8").stdout
        nexts = [l[6:] for l in listing.splitlines() if l.startswith("next: ")]
        check("schedule: with slots, a story this runner runs takes a slot, and the next is the one whose context no "
              "running story changes — STORY-4 before STORY-2",
              nexts == ["STORY-4 plan"] and "STORY-1  running" in listing, listing)
        listing = subprocess.run([sys.executable, cli, "--schedule", "--slots", "3"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8").stdout
        nexts = [l[6:] for l in listing.splitlines() if l.startswith("next: ")]
        check("schedule: with three slots and three ready stories, one `next:` line for each",
              nexts == ["STORY-1 plan", "STORY-4 plan", "STORY-2 plan"], listing)

    # #161: a stage that runs into the tool's usage limit waits for the reset and runs again — no round, the story
    # delivered; the limited process's output kept beside the stage's, its wait in the journal
    for root in throwaway():
        log, env = fixture(root, [])
        script = read(root, "stand-in.sh").replace(
            'mkdir -p "$d"\n',
            'mkdir -p "$d"\n'
            'if [ "$FACTORY_STAGE" = plan ] && [ ! -f "$FIXTURE_LOG.limited" ]; then\n'
            '  : > "$FIXTURE_LOG.limited"\n'
            "  printf '%s\\n' '{\"type\":\"system\",\"subtype\":\"init\",\"model\":\"m\",\"session_id\":\"s\"}' "
            "'{\"type\":\"result\",\"subtype\":\"success\",\"is_error\":true,\"api_error_status\":429,"
            "\"api_error\":\"usage_limit_reached\",\"result\":\"You have hit your session limit\",\"session_id\":\"s\"}'\n"
            '  exit 1\n'
            'fi\n', 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=dict(env, FACTORY_LIMIT_WAIT="1"))
        journal = read(root, os.path.relpath(live_journal(os.path.join(root, ".dca-factory/evidence/STORY-1/journal.tsv")), root))
        kept = glob.glob(os.path.join(root, ".dca-factory", "evidence", "STORY-1", "plan.*-limit1.out"))
        plans = [l for l in lines(log) if l.split()[1:2] == ["plan"]]
        check("limit: a stage that hit the tool's usage limit waits, runs again with a note, and the story is "
              "delivered without a round",
              code == 0 and story_delivered(root) and len(plans) == 2 and "\tlimit\tplan\t" in journal
              and len(kept) == 1 and "reached its usage limit during plan" in output
              and "usage limit" in read(root, ".git/stand-in.log.prompt")
              and not read(root, ".dca-factory/evidence/STORY-1/.rounds").strip(),
              f"exit {code}; plans {len(plans)}; kept {kept}; {output.strip()[-400:]}")

    # #161: the stop file ends the wait; the stage did not finish and the run says so
    for root in throwaway():
        log, env = fixture(root, [])
        script = read(root, "stand-in.sh").replace(
            'mkdir -p "$d"\n',
            'mkdir -p "$d"\n'
            'if [ "$FACTORY_STAGE" = plan ]; then\n'
            '  : > "${FACTORY_HOME:-.}/.dca-factory/stop"\n'
            "  printf '%s\\n' '{\"type\":\"result\",\"is_error\":true,\"api_error_status\":429,"
            "\"api_error\":\"usage_limit_reached\",\"result\":\"limit\"}'\n"
            '  exit 1\n'
            'fi\n', 1)
        with open(os.path.join(root, "stand-in.sh"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(script)
        code, output = run_runner(runner, root, "run", "--story", "STORY-1", env=dict(env, FACTORY_LIMIT_WAIT="1h"))
        plans = [l for l in lines(log) if l.split()[1:2] == ["plan"]]
        check("limit: the stop file ends the wait for the reset — the stage is not run again, the story not delivered",
              code != 0 and len(plans) == 1 and not story_delivered(root) and "the wait for the usage limit ends" in output,
              f"exit {code}; plans {len(plans)}; {output.strip()[-300:]}")

    # #162: the runner starts a story from the main line's commit — a story the checkout holds uncommitted, or changed
    # since its commit, is not taken; a session's schedule names it and lets it run in the checkout
    for root in throwaway():
        log, env = fixture(root, [("STORY-2", [])])
        write_file(root, "product/epics/sample/STORY-3/story.md", STORY.replace("STORY-1", "STORY-3"))
        with open(os.path.join(root, "product/epics/sample/STORY-2/story.md"), "a", encoding="utf-8") as handle:
            handle.write("\nA line the person added.\n")
        cli = cli_of(os.path.join(root, ".agents", "factory", "story-gate.py"))
        slotted = subprocess.run([sys.executable, cli, "--schedule", "--slots", "3"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8").stdout
        plain = subprocess.run([sys.executable, cli, "--schedule"], cwd=root,
                               capture_output=True, text=True, encoding="utf-8").stdout
        row = lambda listing, sid: next((l for l in listing.splitlines() if l.startswith(sid + "  ")), "")
        check("schedule: with slots, a story not committed and one changed since its commit are blocked and named; "
              "the committed one is next",
              [l[6:] for l in slotted.splitlines() if l.startswith("next: ")] == ["STORY-1 plan"]
              and "blocked" in row(slotted, "STORY-3") and "STORY-3/story.md is not committed" in row(slotted, "STORY-3")
              and "blocked" in row(slotted, "STORY-2") and "changed since its last commit" in row(slotted, "STORY-2"),
              slotted)
        check("schedule: without slots the same stories stay ready, with a note that the runner waits for the commit",
              "ready" in row(plain, "STORY-3") and "the runner takes it once it is committed" in row(plain, "STORY-3"),
              plain)
        code, output = run_runner(runner, root, "run", "--story", "STORY-3", env=env)
        check("run --story: a story that is not committed starts nowhere and says why",
              code == 1 and "is not committed" in output and not lines(log), f"exit {code}; {output.strip()[-300:]}")

    # #162: a story that left the main line while its worktree ran is named at the integrate step, not tested there
    for root in throwaway():
        log, env = fixture(root, [])
        gate = os.path.join(root, ".agents", "factory", "story-gate.py")
        # the runner's own steps, called in a process of their own as the runner calls them in its own
        step = lambda call: subprocess.run(
            [sys.executable, "-c", PACKAGE_PROBE + "import os, sys\n"
             "pkg.set_places(pkg.read_profile(pkg.resolve_profile(None, os.getcwd())))\n"
             f"sys.exit({call})", gate], cwd=root, capture_output=True, text=True, encoding="utf-8")
        made = step('pkg.worktree_prepare(os.getcwd(), pkg.place("runs"), "STORY-1")')
        subprocess.run(["git", "rm", "-q", "--cached", "product/epics/sample/STORY-1/story.md"], cwd=root,
                       capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "drop"], cwd=root,
                       capture_output=True)
        done = step('pkg.integrate_prepare(os.getcwd(), pkg.place("runs"), pkg.place("epics"), "STORY-1")')
        check("integrate: a story the main line does not hold stops the integrate step with the reason and the way on",
              made.returncode == 0 and done.returncode == 1 and "STORY-1/story.md is not committed on main" in done.stderr
              and "--from integrate" in done.stderr, f"{made.returncode}; exit {done.returncode}; {done.stderr[-300:]}")

    failures = [name for name, ok, _ in results if not ok]
    print(f"\nverify: {len(results) - len(failures)}/{len(results)} worktree cases behaved as specified")
    return failures


UNIT_DIR = os.path.join(HERE, "unit")


#: A request's process in the fixtures (WP-91): logged, asking once where FIXTURE_REQ_ASK says so, failing where
#: FIXTURE_REQ_FAIL does — every other stage goes to the worktree stand-in. The plan stage of the story named in
#: FIXTURE_REQ_DURING writes two requests while it runs: one about nothing, one about that story.
STAND_IN_REQUESTS = """#!/bin/sh
case "$FACTORY_STAGE" in
  request:*)
    echo "REQ $FACTORY_STAGE" >> "$FIXTURE_LOG"
    printf '%s\\n' "$FACTORY_PROMPT" >> "$FIXTURE_LOG.request-prompts"
    # a fake agent that reads what was handed over (WP-184): each file the prompt lists, opened from the project
    # and kept beside the log, so the case compares what the agent could read with what the person handed over
    if [ -n "${FIXTURE_REQ_READ:-}" ]; then
      printf '%s\\n' "$FACTORY_PROMPT" | sed -n 's/^- \\(\\.dca-factory\\/requests\\/files\\/[^ ]*\\) (.*/\\1/p' |
        while read -r handed; do cp "$handed" "$FIXTURE_LOG.read-$(basename "$handed")" && echo "READ $handed" >> "$FIXTURE_LOG.request-reads"; done
    fi
    [ -n "${FIXTURE_REQ_FAIL:-}" ] && exit 3
    # an answer the first run writes, as factory-decisions would, before its own question
    if [ -n "${FIXTURE_REQ_ANSWERS:-}" ] && [ ! -f "$FIXTURE_REQ_ANSWERS.done" ]; then
      printf '\n## Answer\nanswer: b\nby: Ann\nat: 2026-10-24T11:00:00Z\n' >> "$FIXTURE_REQ_ANSWERS"; : > "$FIXTURE_REQ_ANSWERS.done"
    fi
    if [ -n "${FIXTURE_REQ_WRITE_FAIL:-}" ]; then mkdir -p product; printf 'half\\n' > product/half.md; exit 3; fi
    [ -n "${FIXTURE_REQ_WRITE_FAIL+x}" ] && { mkdir -p product; printf 'whole\\n' > product/half.md; }
    rid=$(printf '%s' "$FACTORY_PROMPT" | sed -n 's/.*This is request \\([^ ]*\\) of the factory.*/\\1/p' | head -1)
    if [ -n "${FIXTURE_REQ_ASK:-}" ] && ! printf '%s' "$FACTORY_PROMPT" | grep -q 'ran before and asked'; then
      mkdir -p product/decisions
      printf -- '---\\nid: %s-q\\nrequest: %s\\nstage: request\\nasked: 2026-10-24T10:00:00Z\\n---\\n\\n# Which epic?\\n\\n## Question\\nq\\n\\n## Options\\n- a: sample\\n- b: a new one\\n\\n## Recommendation\\na\\n' "$rid" "$rid" > "product/decisions/$rid-q.md"
    else
      notes="${FIXTURE_REQ_NOTES:-product/notes.md}"; mkdir -p "$(dirname "$notes")"
      printf '%s %s\\n' "$FACTORY_STAGE" "$rid" >> "$notes"
      [ -n "${FIXTURE_REQ_SPEC:-}" ] && { mkdir -p product/spec/sample; printf 'x\\n' > product/spec/sample/scenarios.md; }
    fi
    exit 0 ;;
esac
if [ "$FACTORY_STAGE" = plan ] && [ "$FACTORY_STORY" = "${FIXTURE_REQ_STOP_DURING:-}" ]; then
  ( cd "$FACTORY_HOME" && "$FIXTURE_PY" "$FIXTURE_CLI" --request stop ) >/dev/null
fi
if [ "$FACTORY_STAGE" = plan ] && [ "$FACTORY_STORY" = "${FIXTURE_REQ_DURING:-}" ]; then
  ( cd "$FACTORY_HOME" && "$FIXTURE_PY" "$FIXTURE_CLI" --request wish "written while $FACTORY_STORY runs" \\
      && "$FIXTURE_PY" "$FIXTURE_CLI" --request release "$FACTORY_STORY" ) >/dev/null
fi
exec sh "$FIXTURE_STAND_IN"
"""


def verify_requests(runner, verbose=False):
    """WP-91: the factory as a process of its own — a person's requests worked before the next story and between the
    stages of a running one, a skill's question kept as a record, `up` and `down`, and the page that writes requests."""
    results = []

    def check(name, ok, detail=""):
        results.append((name, ok, detail))
        print(f"  {'ok   ' if ok else 'FAIL '} {name}")
        note_result(name, ok, detail)
        if not ok and detail:
            print(f"          {detail}")

    cli = os.path.join(os.path.dirname(runner), "factory-cli.py")

    def fixture(root, stories=(), status="approved", hook=False, **env):
        backlog_project(root, *stories, extra_sources=(
            ("fixture/tests.md", TESTS), ("fixture/decision.md", DECISION), (".gitignore", "build/\n.dca-factory/\n")))
        if status != "approved":
            write_file(root, "product/epics/sample/STORY-1/story.md", story("STORY-1", status=status))
        for name, text in (("stand-in.sh", STAND_IN_WORKTREE), ("requests-stand-in.sh", STAND_IN_REQUESTS)):
            with open(os.path.join(root, name), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        copy_scripts(runner, root)
        if hook:                                    # the pipeline's own commit hook, as the install sets it up
            shutil.copy(runner, os.path.join(root, ".agents", "factory", "factory.sh"))
            shutil.copytree(os.path.join(os.path.dirname(runner), "..", "templates", "githooks"),
                            os.path.join(root, ".githooks"))
        for command in (["init", "-q", "-b", "main"], ["add", "-A"],
                        ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]) \
                + ((["config", "core.hooksPath", ".githooks"],) if hook else ()):
            subprocess.run(["git", *command], cwd=root, capture_output=True)
        log = os.path.join(root, ".git", "stand-in.log")
        base = {"FACTORY_TOOL_CMD": f"sh '{shell_path(os.path.join(root, 'requests-stand-in.sh'))}'",
                "FIXTURE_STAND_IN": shell_path(os.path.join(root, "stand-in.sh")),
                "FIXTURE_LOG": shell_path(log), "FIXTURE_DIR": shell_path(os.path.join(root, "fixture")),
                "FIXTURE_PY": shell_path(sys.executable), "FIXTURE_CLI": shell_path(cli),
                "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        base.update(env)
        return log, base

    def lines(path):
        return open(path, encoding="utf-8").read().splitlines() if os.path.isfile(path) else []

    def requests_of(root):
        folder = os.path.join(root, ".dca-factory", "requests")
        return sorted(n for n in os.listdir(folder) if n.endswith(".md")) if os.path.isdir(folder) else []

    def requests_json(root, env):
        code, out = run_runner(runner, root, "requests", "--format", "json", env=env)
        try:
            return json.loads(out[out.index("{"):])
        except ValueError:
            return {"requests": [], "error": out}

    def git_log(root):
        return subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True).stdout

    # a request is checked when it is written, and refused with its reason
    for root in throwaway():
        log, env = fixture(root)
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md", DECISION)
        refused = [run_runner(runner, root, "request", *args, env=env) for args in (
            ("release", "NOPE"), ("wish",), ("answer", "STORY-1-01", "c"), ("stories", "nope"),
            ("accept", "STORY-1"), ("run", "STORY-1", "--from", "nowhere"))]
        check("requests: a request naming no story, no words, no option of its record, no epic, nothing to accept or "
              "no stage is refused with its reason, and nothing is written",
              all(code == 2 and "request refused" in out for code, out in refused) and not requests_of(root),
              [out.strip()[-120:] for code, out in refused if code != 2 or "refused" not in out])
        first = run_runner(runner, root, "request", "answer", "STORY-1-01", "b", "--by", "Ann", env=env)
        again = run_runner(runner, root, "request", "answer", "STORY-1-01", "b", env=env)
        text = open(os.path.join(root, ".dca-factory", "requests", requests_of(root)[0]), encoding="utf-8").read() \
            if requests_of(root) else ""
        check("requests: an answer naming an option is written with the option and who asked; the same request "
              "twice is one",
              first[0] == 0 and again[0] == 0 and "queued already" in again[1] and len(requests_of(root)) == 1
              and "option: b" in text and "by: Ann" in text and "state: queued" in text, f"{first} {again} {text}")
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md", DECISION + ANSWER)
        code, out = run_runner(runner, root, "request", "answer", "STORY-1-01", "a", env=env)
        check("requests: an answered record takes no second answer", code == 2 and "never overwritten" in out, out)

    # worked before the next story, in a process of its own, its result committed alone
    for root in throwaway():
        log, env = fixture(root)
        run_runner(runner, root, "request", "wish", "show the newest first", "--by", "Ann", env=env)
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        order = [l.split()[0] if l.startswith("REQ") else l.split()[1] for l in lines(log)]
        journal = open(os.path.join(root, ".dca-factory", "requests", "journal.tsv"), encoding="utf-8").read() \
            if os.path.isfile(os.path.join(root, ".dca-factory", "requests", "journal.tsv")) else ""
        check("requests: a queued wish is worked before the next story, and gone once done",
              order[:2] == ["REQ", "plan"] and not requests_of(root) and "state=done" in journal,
              f"exit {code}; order {order[:4]}; {out.strip()[-300:]}")
        check("requests: what a request wrote is committed on its own, named after the request",
              "chore(backlog): wish show the newest first" in git_log(root), git_log(root))
        prompts = open(log + ".request-prompts", encoding="utf-8").read() if os.path.isfile(log + ".request-prompts") else ""
        check("requests: the request's prompt names the skill with the session's arguments, the person's words in "
              "their frame, the person, the headless rules and where a question goes",
              "Apply the factory-backlog skill with the arguments: the person's words below" in prompts
              and "<<<the person's words>>>\nshow the newest first\n<<<end of the person's words>>>" in prompts
              and "written by Ann" in prompts and os.path.join("factory-run", "reference", "requests.md") in prompts
              and "request: " in prompts and "product/decisions/" in prompts, prompts[:400])

    # a wish carries a file to the agent, end to end with a fake agent (WP-184): the cli hands it over, the use case
    # keeps it, the runner names it in the prompt after the framed words, the agent reads the same bytes
    for root in throwaway():
        log, env = fixture(root)
        picture = os.path.join(root, "the page today.png")
        with open(picture, "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\n" + bytes(range(64)))
        written = run_runner(runner, root, "request", "wish", "the desk sees the queue", "--file", picture, "--by", "Ann",
                             env=env)
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=dict(env, FIXTURE_REQ_READ="1"))
        prompts = open(log + ".request-prompts", encoding="utf-8").read() if os.path.isfile(log + ".request-prompts") else ""
        reads = open(log + ".request-reads", encoding="utf-8").read() if os.path.isfile(log + ".request-reads") else ""
        read_back = log + ".read-the-page-today.png"
        same = os.path.isfile(read_back) and open(read_back, "rb").read() == open(picture, "rb").read()
        journal = open(os.path.join(root, ".dca-factory", "requests", "journal.tsv"), encoding="utf-8").read() \
            if os.path.isfile(os.path.join(root, ".dca-factory", "requests", "journal.tsv")) else ""
        check("requests: a wish's file reaches the agent — named in the prompt after the framed words, read from the "
              "project with the bytes the person handed over, never committed",
              written[0] == 0 and "<<<end of the person's words>>>" in prompts and "the-page-today.png (image/png" in prompts
              and prompts.index("<<<end of the person's words>>>") < prompts.index("the-page-today.png")
              and "READ .dca-factory/requests/files/" in reads and same and "state=done" in journal
              and "the-page-today.png" not in subprocess.run(["git", "log", "--all", "--name-only", "--format="], cwd=root,
                                                            capture_output=True, text=True).stdout,
              f"{written} exit {code}; reads {reads!r}; {prompts[-500:]}")

    # a request never commits the spec
    for root in throwaway():
        log, env = fixture(root, status="draft", FIXTURE_REQ_SPEC="1")
        run_runner(runner, root, "request", "wish", "touches the spec", env=env)
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        committed = subprocess.run(["git", "show", "--name-only", "--format=", "HEAD"], cwd=root, capture_output=True,
                                   text=True).stdout.split()
        check("requests: a request's commit never takes the spec — it stays in the checkout and is named",
              "product/notes.md" in committed and not any(p.startswith("product/spec/") for p in committed)
              and os.path.isfile(os.path.join(root, "product", "spec", "sample", "scenarios.md"))
              and "product/spec/sample/scenarios.md" in out, f"{committed} {out.strip()[-300:]}")

    # a request's commit goes through the hook: refused there, what it wrote stays in the checkout, unstaged
    for root in throwaway():
        log, env = fixture(root, status="draft")
        hook = os.path.join(root, ".git", "hooks", "pre-commit")
        with open(hook, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("#!/bin/sh\necho 'backlog check refused' >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        run_runner(runner, root, "request", "wish", "refused by the hook", env=env)
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=root, capture_output=True,
                                text=True).stdout.split()
        check("requests: a commit the hook refuses leaves what the request wrote in the checkout, unstaged, and says so",
              "chore(backlog)" not in git_log(root) and not staged
              and os.path.isfile(os.path.join(root, "product", "notes.md"))
              and "could not be committed" in out and "unstaged" in out, f"{staged} {out.strip()[-300:]}")
        failed = requests_json(root, env)["requests"]
        os.remove(hook)                              # the person fixed what the hook refused
        prompts = lines(log).count("REQ request:wish")
        run_runner(runner, root, "requests", "--retry", failed[0]["id"] if failed else "-", env=env)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        check("requests: a request whose commit was refused is failed with the reason, and its retry commits what it "
              "wrote — the skill is not run again",
              len(failed) == 1 and failed[0]["state"] == "failed" and "could not be committed" in failed[0]["error"]
              and "chore(backlog): wish refused by the hook" in git_log(root) and not requests_of(root)
              and lines(log).count("REQ request:wish") == prompts, f"{failed} {git_log(root)} {lines(log)}")

    # what the checks may read is no backlog: a commit of `docs/` runs the full check, as any other
    for root in throwaway():
        log, env = fixture(root, status="draft", hook=True)
        write_file(root, "docs/context-map.md", "# the map\n")
        write_file(root, "product/epics/sample/STORY-1/decisions/02.md", DECISION)
        outs = []
        for path in ("product/epics/sample/STORY-1/decisions/02.md", "docs/context-map.md"):
            subprocess.run(["git", "add", path], cwd=root, capture_output=True)
            done = subprocess.run([sys.executable, os.path.join(root, ".agents", "factory", "story-gate.py"), "--change",
                                   "--staged"], cwd=root, capture_output=True, text=True, encoding="utf-8")
            outs.append(done.stdout + done.stderr)
        check("requests: a commit of the backlog alone is scoped to `checks.backlog`; one that stages `docs/` too is "
              "checked in full",
              "the backlog alone" in outs[0] and "only the backlog" in outs[0]
              and "only the backlog" not in outs[1] and "compile" in outs[1], [o[-300:] for o in outs])

    # every press a view offers is the factory's: its label, whether it is the one to press, and the request it writes
    for root in throwaway():
        log, env = fixture(root, (("STORY-2", ""),), status="draft")
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md", DECISION)
        code, out = run_runner(runner, root, "status", "--format", "json", env=env)
        try:
            model = json.loads(out[out.index("{"):])
        except ValueError:
            model = {}
        rows = {r["story"]: r for r in model.get("rows", [])}
        pressed = lambda actions: [(a["label"], a["request"]["kind"], a["primary"]) for a in actions or []]
        epic = next((e for e in model.get("epics", []) if e["epic"] == "sample"), {})
        code, out = run_runner(runner, root, "decisions", "--format", "json", env=env)
        try:
            records = json.loads(out[out.index("{"):])["records"]
        except (ValueError, KeyError):
            records = []
        check("requests: the views' actions come from the factory — a draft's release, a ready story's run, an epic's "
              "next stories and drafts, the places to start in words, and an open record's options",
              pressed(rows.get("STORY-2", {}).get("actions")) == [("run now", "run", False)]
              and ("suggest stories", "stories", False) in pressed(epic.get("actions"))
              and {k: a["request"]["open"] for k, a in model.get("entries", {}).items()}
              == {"wish": "words", "describe": "words", "discover": "words"}
              and records and [a["label"] for a in records[0]["actions"]][-1] == "answer"
              and all(a["request"]["kind"] == "answer" for a in records[0]["actions"])
              and rows.get("STORY-2", {}).get("tokens_text") is not None,
              f"{pressed(rows.get('STORY-2', {}).get('actions'))} {pressed(epic.get('actions'))} "
              f"{[pressed(r.get('actions')) for r in records]}")
        run_runner(runner, root, "request", "release", "STORY-1", env=env)
        run_runner(runner, root, "request", "answer", "STORY-1-01", "b", env=env)
        code, out = run_runner(runner, root, "status", "--format", "json", env=env)
        row = next((r for r in json.loads(out[out.index("{"):])["rows"] if r["story"] == "STORY-1"), {}) if "{" in out else {}
        later = next((e for e in json.loads(out[out.index("{"):])["epics"] if e["epic"] == "sample"), {}) if "{" in out else {}
        code, out = run_runner(runner, root, "decisions", "--format", "json", env=env)
        answers = json.loads(out[out.index("{"):])["records"][0]["actions"] if "{" in out else []
        check("requests: an action whose request is written already says so (`queued`) — a view offers it no second time; "
              "of a record's choices only the one taken, the others wait on it",
              [bool(a.get("queued")) for a in row.get("actions", [])] == [True]
              and [(a["label"], bool(a.get("queued")), bool(a.get("waits_on"))) for a in answers]
              == [("a", False, True), ("b", True, False), ("answer", False, True)], f"{row.get('actions')} {answers}")
        check("requests: an epic offers to release only the drafts whose release is not asked for yet — none left, no "
              "button; before, it offered its one draft",
              ("release 1 draft", "release", False) in pressed(epic.get("actions"))
              and not any(a["request"]["kind"] == "release" for a in later.get("actions", [])) and later.get("drafts") == 1,
              f"{pressed(epic.get('actions'))} → {pressed(later.get('actions'))}")

    # the pipeline's own hook: a person's unrelated change in the checkout refuses no request's commit
    for root in throwaway():
        log, env = fixture(root, status="draft", hook=True, FIXTURE_REQ_NOTES="product/discovery/notes.md")
        with open(os.path.join(root, "fixture", "tests.md"), "a", encoding="utf-8") as handle:
            handle.write("a person's change, not staged\n")
        run_runner(runner, root, "request", "wish", "beside a hand edit", env=env)
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        check("requests: through the pipeline's hook, a request's commit is not refused over a person's unrelated change "
              "— the backlog alone runs `checks.backlog`, which reads nothing else",
              "chore(backlog): wish beside a hand edit" in git_log(root) and not requests_of(root)
              and " M fixture/tests.md" in subprocess.run(["git", "status", "--porcelain"], cwd=root,
                                                           capture_output=True, text=True).stdout,
              f"{git_log(root)} {out.strip()[-400:]}")

    # a request that failed after writing: its files are its own, and its retry commits them
    for root in throwaway():
        log, env = fixture(root, status="draft", FIXTURE_REQ_WRITE_FAIL="1")
        run_runner(runner, root, "request", "wish", "written then failed", env=env)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        failed = requests_json(root, env)["requests"]
        text = open(os.path.join(root, ".dca-factory", "requests", requests_of(root)[0]), encoding="utf-8").read() \
            if requests_of(root) else ""
        env2 = dict(env, FIXTURE_REQ_WRITE_FAIL="")
        run_runner(runner, root, "requests", "--retry", failed[0]["id"] if failed else "-", env=env2)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env2)
        committed = subprocess.run(["git", "show", "--name-only", "--format=", "HEAD"], cwd=root, capture_output=True,
                                   text=True).stdout.split()
        check("requests: a request that fails after writing keeps what it wrote as its own (`wrote:`) — its retry "
              "commits it, never leaves it as a person's",
              len(failed) == 1 and failed[0]["state"] == "failed" and "wrote: product/half.md" in text
              and "product/half.md" in committed and not requests_of(root), f"{failed} {text} {committed}")

    # a stop written while a story runs ends the run before that story's next stage
    for root in throwaway():
        log, env = fixture(root, FIXTURE_REQ_STOP_DURING="STORY-1")
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        steps = [l.split()[1] for l in lines(log) if not l.startswith("REQ")]
        check("requests: a stop written while a story runs ends the run before the story's next stage — the story "
              "stays where its files say",
              code == 0 and steps == ["plan"] and not requests_of(root) and "stops the factory" in out,
              f"exit {code}; {steps}; {out.strip()[-300:]}")

    # written while a story runs: worked between its stages — one about that story only after it
    for root in throwaway():
        log, env = fixture(root, FIXTURE_REQ_DURING="STORY-1")
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        steps = [l.split()[1] if not l.startswith("REQ") else l for l in lines(log)]
        wish = steps.index("REQ request:wish") if "REQ request:wish" in steps else -1
        release = steps.index("REQ request:release") if "REQ request:release" in steps else -1
        check("requests: one written while a story runs is worked before that story's next stage",
              wish > 0 and steps[wish - 1] == "plan" and "test" in steps[wish + 1:], f"exit {code}; {steps}")
        check("requests: one about the running story waits until the story's run ended",
              release > wish and "document" in steps[:release], f"{steps}")

    # a skill that has to ask: the request waits under its record, and runs again once it is answered
    for root in throwaway():
        log, env = fixture(root, status="draft", FIXTURE_REQ_ASK="1")
        run_runner(runner, root, "request", "wish", "something unclear", env=env)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        listed = requests_json(root, env)["requests"]
        records = os.listdir(os.path.join(root, "product", "decisions")) if os.path.isdir(os.path.join(root, "product", "decisions")) else []
        check("requests: a skill's question becomes a project record named by the request, which waits on it",
              len(listed) == 1 and listed[0]["state"] == "waiting" and listed[0]["record"].startswith("product/decisions/")
              and len(records) == 1, f"{listed} {records}")
        code, out = run_runner(runner, root, "decisions", "--format", "json", env=env)
        check("requests: the inbox lists the project's record beside the stories'",
              records and f'"id": "{records[0][:-3]}"' in out and '"state": "open"' in out, out[:300])
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        check("requests: a waiting request is not run again while its record is open",
              lines(log).count("REQ request:wish") == 1, lines(log))
        if records:
            with open(os.path.join(root, "product", "decisions", records[0]), "a", encoding="utf-8") as handle:
                handle.write("\n## Answer\nanswer: a\nby: Ann\nat: 2026-10-24T11:00:00Z\n")
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        prompts = open(log + ".request-prompts", encoding="utf-8").read() if os.path.isfile(log + ".request-prompts") else ""
        record_text = open(os.path.join(root, "product", "decisions", records[0]), encoding="utf-8").read() if records else ""
        check("requests: answered, the request runs again with the answer named, and the record is stamped applied",
              lines(log).count("REQ request:wish") == 2 and "ran before and asked" in prompts and not requests_of(root)
              and "## Applied" in record_text, f"{lines(log)} {requests_of(root)}")

    # an answer whose skill asks a follow-up: answered, it runs again although its own record is answered by now
    for root in throwaway():
        record = os.path.join(root, "product", "epics", "sample", "STORY-1", "decisions", "01.md")
        log, env = fixture(root, status="draft", FIXTURE_REQ_ASK="1", FIXTURE_REQ_ANSWERS=shell_path(record))
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md", DECISION)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "record"], cwd=root,
                       capture_output=True)
        run_runner(runner, root, "request", "answer", "STORY-1-01", "b", env=env)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        asked = sorted(os.listdir(os.path.join(root, "product", "decisions"))) \
            if os.path.isdir(os.path.join(root, "product", "decisions")) else []
        for name in asked:
            with open(os.path.join(root, "product", "decisions", name), "a", encoding="utf-8") as handle:
                handle.write("\n## Answer\nanswer: a\nby: Ann\nat: 2026-10-24T11:00:00Z\n")
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        check("requests: an answer that asked a follow-up runs again once that is answered — its own record, answered "
              "by its first run, does not fail it",
              len(asked) == 1 and lines(log).count("REQ request:answer") == 2 and not requests_of(root),
              f"{asked} {lines(log)} {requests_json(root, env)['requests']}")
        left = subprocess.run(["git", "status", "--porcelain", "--", "product/epics/sample/STORY-1/decisions/01.md"],
                              cwd=root, capture_output=True, text=True).stdout
        check("requests: a story's decision record a request answered is committed with it, never left behind",
              not left and "answer: b" in subprocess.run(["git", "show", "HEAD:product/epics/sample/STORY-1/decisions/01.md"],
                                                         cwd=root, capture_output=True, text=True).stdout, left)

    # what the factory settles itself: an option for a request's own question is written and committed, no tool
    for root in throwaway():
        log, env = fixture(root, status="draft")
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md",
                   DECISION.replace("stage: plan\n", "stage: backlog\nrequest: 20261024T100000000Z-wish\n"))
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "record"], cwd=root,
                       capture_output=True)
        run_runner(runner, root, "request", "answer", "STORY-1-01", "b", "--by", "Ann", env=env)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        committed = subprocess.run(["git", "show", "HEAD:product/epics/sample/STORY-1/decisions/01.md"], cwd=root,
                                   capture_output=True, text=True).stdout
        journal = os.path.join(root, ".dca-factory", "requests", "journal.tsv")
        ended = open(journal, encoding="utf-8").read() if os.path.isfile(journal) else ""
        check("requests: an option for a request's own question is settled by the factory — written, committed, the "
              "request gone — and no tool runs for it",
              "REQ request:answer" not in lines(log) and not requests_of(root) and "option: b" in committed
              and "by: Ann" in committed and "by=factory" in ended, f"{lines(log)} {requests_of(root)} {ended[-300:]!r}")

    # the same shortcut on a press in a session's view: `request … --settle` settles at once, or writes nothing
    for root in throwaway():
        log, env = fixture(root, status="draft")
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md",
                   DECISION.replace("stage: plan\n", "stage: backlog\nrequest: 20261024T100000000Z-wish\n"))
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "record"], cwd=root,
                       capture_output=True)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout
        code, out = run_runner(runner, root, "request", "answer", "STORY-1-01", "b", "--by", "Ann", "--settle",
                               "--format", "json", env=env)
        committed = subprocess.run(["git", "show", "HEAD:product/epics/sample/STORY-1/decisions/01.md"], cwd=root,
                                   capture_output=True, text=True).stdout
        moved = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout != head
        check("requests: --settle settles an option for a request's own question at once — committed, no request "
              "written, no tool",
              code == 0 and '"settled": true' in out and moved and "option: b" in committed and "by: Ann" in committed
              and not requests_of(root) and not lines(log), f"exit {code}; {out.strip()[-200:]} {requests_of(root)}")
    for root in throwaway():
        log, env = fixture(root, status="draft")
        write_file(root, "product/epics/sample/STORY-1/decisions/01.md", DECISION)
        subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "record"], cwd=root,
                       capture_output=True)
        code, out = run_runner(runner, root, "request", "answer", "STORY-1-01", "b", "--settle", "--format", "json",
                               env=env)
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "product"], cwd=root, capture_output=True,
                               text=True).stdout
        check("requests: --settle on a stage's question writes nothing and exits 3 — its skill must work it",
              code == 3 and '"settled": false' in out and not dirty and not requests_of(root),
              f"exit {code}; {out.strip()[-200:]} {dirty!r} {requests_of(root)}")

    # a tool that fails: failed, not taken again; retry and drop
    for root in throwaway():
        log, env = fixture(root, status="draft", FIXTURE_REQ_FAIL="1")
        run_runner(runner, root, "request", "wish", "this fails", env=env)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        run_runner(runner, root, "run", "--tool", "stand-in", env=env)
        listed = requests_json(root, env)["requests"]
        check("requests: a request whose tool fails stays failed with the reason, and is not taken again",
              len(listed) == 1 and listed[0]["state"] == "failed" and "exit 3" in listed[0]["error"]
              and lines(log).count("REQ request:wish") == 1, f"{listed} {lines(log)}")
        rid = listed[0]["id"] if listed else "none"
        retried = run_runner(runner, root, "requests", "--retry", rid, env=env)
        state = (requests_json(root, env)["requests"] or [{}])[0].get("state")
        dropped = run_runner(runner, root, "requests", "--drop", rid, env=env)
        check("requests: a failed request is queued again on --retry, and gone on --drop",
              retried[0] == 0 and state == "queued" and dropped[0] == 0 and not requests_of(root),
              f"{retried} {state} {dropped}")

    # the runner's own kinds: a story run now, the factory stopped
    for root in throwaway():
        log, env = fixture(root, stories=(("STORY-2", ()),))
        run_runner(runner, root, "request", "run", "STORY-2", env=env)
        code, out = run_runner(runner, root, "run", "--tool", "stand-in", "--max-stages", "1", env=env)
        first = [l.split()[0] for l in lines(log) if not l.startswith("REQ")][:1]
        check("requests: a run request starts its story before the schedule's next one",
              first == ["STORY-2"] and not requests_of(root), f"{first} {out.strip()[-200:]}")
    for root in throwaway():
        log, env = fixture(root, status="draft")
        run_runner(runner, root, "request", "stop", env=env)
        switch = os.path.join(root, ".dca-factory", "backlog")
        os.makedirs(os.path.dirname(switch), exist_ok=True)
        with open(switch, "w", encoding="utf-8") as handle:
            handle.write("on by a person\n")
        started = time.time()
        code, out = run_runner(runner, root, "run", "--watch", "--stay", "--lane", "--interval", "30", "--tool", "stand-in",
                               env=env)
        check("requests: a stop request ends a watching factory at once, is gone, and turns the backlog off — a later "
              "start, the page's included, works only what is asked",
              code == 0 and time.time() - started < 20 and "stops the factory" in out and not requests_of(root)
              and not os.path.isfile(switch), f"exit {code}; backlog {os.path.isfile(switch)}; {out.strip()[-200:]}")

    # several stories at once: a request takes a slot of its own, before any story
    for root in throwaway():
        log, env = fixture(root, stories=(("STORY-2", ()),))
        run_runner(runner, root, "request", "wish", "beside the stories", env=env)
        code, out = run_runner(runner, root, "run", "--parallel", "2", "--tool", "stand-in", env=env)
        check("requests: in a parallel run a request takes a slot before any story, and the stories still run",
              "REQ request:wish" in lines(log)[:1] and not requests_of(root)
              and any(l.startswith("STORY-2 ") for l in lines(log)) and any(l.startswith("STORY-1 ") for l in lines(log)),
              f"exit {code}; {lines(log)[:6]}")

    # up and down: one factory, in the background, ended between stages
    for root in throwaway():
        log, env = fixture(root, status="draft")
        code, out = run_runner(runner, root, "up", env=env)
        claim = os.path.join(root, ".git", "dca-factory-worker.lock")
        owner = (json.load(open(claim, encoding="utf-8")) if os.path.isfile(claim) else {}).get("owner", "")
        started = (json.load(open(os.path.join(root, ".dca-factory", "factory.json"), encoding="utf-8"))
                   if os.path.isfile(os.path.join(root, ".dca-factory", "factory.json")) else {})
        backlog = os.path.join(root, ".dca-factory", "backlog")
        check("lifecycle: `up` starts the factory in the background; it holds the checkout under its own pid",
              code == 0 and owner.endswith(f":{started.get('pid')}") and "factory.sh down" in out, f"{code} {out} {owner}")
        check("lifecycle: `up` turns the backlog on, and its worker runs on the lane (WP-177)",
              os.path.isfile(backlog) and "--lane" in open(os.path.join(root, started.get("log", "")), encoding="utf-8").read()
              if started.get("log") and os.path.isfile(os.path.join(root, started.get("log", ""))) else False,
              f"{os.path.isfile(backlog)} {started}")
        upped = read_or_empty(os.path.join(root, started.get("log", ""))) if started.get("log") else ""
        check("lifecycle: `up` keeps going past a story that stops — it is set aside with what depends on it, the "
              "factory goes on", "--keep-going" in upped, upped[-300:])
        second = run_runner(runner, root, "up", env=env)
        check("lifecycle: a second `up` names the worker that runs and starts no second one",
              second[0] == 0 and "the backlog is on" in second[1] and owner in second[1], second[1])
        code, out = run_runner(runner, root, "status", "--format", "json", "--live", env=env)
        try:
            model = json.loads(out[out.index("{"):])
        except ValueError:
            model = {}
        check("lifecycle: the status names the worker — who, since when, and that `up` started it",
              (model.get("worker") or {}).get("how") == "up" and (model.get("worker") or {}).get("owner") == owner
              and "requests" in model, str(model.get("worker"))[:200])
        code, out = run_runner(runner, root, "down", env=env)
        check("lifecycle: `down` without a page ends it, gives the checkout back and removes its stop file, pid file "
              "and the backlog's",
              code == 0 and "down" in out and not os.path.isfile(claim) and not os.path.isfile(backlog)
              and not os.path.isfile(os.path.join(root, ".dca-factory", "stop"))
              and not os.path.isfile(os.path.join(root, ".dca-factory", "factory.json")), f"{code} {out}")
        code, out = run_runner(runner, root, "down", env=env)
        check("lifecycle: `down` with nothing up says so", code == 0 and "nobody holds the checkout" in out, out)

    # the page: this machine alone, this start's token, writes from the page alone — and each checkout its own port
    if os.name != "nt":
        for first_root, second_root in throwaway(2):
            _log, env = fixture(first_root)
            fixture(second_root)
            servers, said = [], []
            try:
                for root in (first_root, second_root):
                    code, out = run_runner(runner, root, "serve", "--background", env=env)
                    page_log = os.path.join(root, ".dca-factory", "serve.log")
                    said.append(f"exit {code}: {out.strip()[-300:]}"
                                + (f" — serve.log: {open(page_log, encoding='utf-8').read()[-600:]!r}"
                                   if code and os.path.isfile(page_log) else ""))
                    servers.append(json.load(open(os.path.join(root, ".dca-factory", "serve.json"), encoding="utf-8"))
                                   if os.path.isfile(os.path.join(root, ".dca-factory", "serve.json")) else {})
                served = servers[0]
                port, token = served.get("port"), served.get("url", "").split("t=")[-1]
                both = all(server.get("port") for server in servers)
                check("serve: two checkouts get two ports, each bound to 127.0.0.1 alone",
                      both and servers[0].get("port") != servers[1].get("port")
                      and served.get("url", "").startswith(f"http://127.0.0.1:{port}/?t="), f"{servers} {said}")
                if not both:
                    continue                                # no page to ask — the cases below would only crash
                import urllib.request
                import urllib.error

                def call(path, token=token, host=None, origin=None, body=None, kind="application/json"):
                    headers = {"X-Factory-Token": token} if token else {}
                    if host:
                        headers["Host"] = host
                    if origin:
                        headers["Origin"] = origin
                    data = None
                    if body is not None:
                        data = json.dumps(body).encode("utf-8")
                        headers["Content-Type"] = kind
                    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers)
                    try:
                        with urllib.request.urlopen(request, timeout=30) as response:
                            return response.status, json.loads(response.read() or b"{}")
                    except urllib.error.HTTPError as error:
                        return error.code, json.loads(error.read() or b"{}")
                own = f"http://127.0.0.1:{port}"
                refusals = [call("/api/view/status", token=""), call("/api/view/status", token="x" * 32),
                            call("/api/view/status", host=f"evil.example:{port}"),
                            call("/api/request", body={"kind": "wish", "words": "x"}),
                            call("/api/request", origin="http://evil.example", body={"kind": "wish", "words": "x"}),
                            call("/api/request", origin=own, body={"kind": "wish", "words": "x"}, kind="text/plain"),
                            call("/api/view/story?id=--help")]
                check("serve: refuses a missing or wrong token, a foreign Host, a write without its Origin or from "
                      "another, a write that is no JSON, and an id that is an option",
                      [c for c, _ in refusals] == [403, 403, 403, 403, 403, 415, 400] and not requests_of(first_root),
                      [c for c, _ in refusals])
                # a refused write closes its connection: its unread body is never read as the next request
                body = b'{"kind":"wish","words":"x"}'
                with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
                    raw.sendall((f"POST /api/request HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: "
                                 f"application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body
                                + f"GET /api/meta HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-Factory-Token: {token}\r\n\r\n"
                                .encode())
                    answered = b""
                    with contextlib.suppress(OSError):
                        while True:
                            chunk = raw.recv(65536)
                            if not chunk:
                                break
                            answered += chunk
                check("serve: a refused write closes its connection — its body is never read as a request",
                      answered.count(b"HTTP/1.1 ") == 1 and b"Connection: close" in answered
                      and b"501" not in answered, answered[:300])
                code, view = call("/api/view/status")
                check("serve: the page reads the factory's own status view", code == 200 and view.get("project") and
                      "requests" in view, str(view)[:200])
                code, made = call("/api/request", origin=own, body={"kind": "release", "story": "STORY-1", "by": "Ann"})
                pressed = open(os.path.join(first_root, ".dca-factory", "requests", requests_of(first_root)[0]),
                               encoding="utf-8").read() if requests_of(first_root) else ""
                run_runner(runner, first_root, "requests", "--drop", made.get("id", "none"), env=env)
                run_runner(runner, first_root, "request", "release", "STORY-1", "--by", "Ann", env=env)
                typed = open(os.path.join(first_root, ".dca-factory", "requests", requests_of(first_root)[0]),
                             encoding="utf-8").read() if requests_of(first_root) else ""
                strip = lambda text: [l for l in text.splitlines() if not l.startswith("asked:")]
                check("serve: a press writes exactly the request `factory.sh request` writes",
                      code == 201 and pressed and strip(pressed) == strip(typed), f"{code} {made}\n{pressed}\n{typed}")
                code, page = 0, ""
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/?t={token}", timeout=10) as response:
                        code, page = response.status, response.read().decode("utf-8")
                        policy = response.headers.get("Content-Security-Policy", "")
                except urllib.error.HTTPError as error:
                    code, policy = error.code, ""
                script = re.search(r"<script>(.*?)</script>", page, re.S)
                digest = "sha256-" + base64.b64encode(hashlib.sha256(script.group(1).encode("utf-8")).digest()).decode() \
                    if script else ""
                check("serve: the page is one HTML file whose policy allows its own script alone, by its hash, and no "
                      "style, font or connection from elsewhere",
                      code == 200 and script and "<script src" not in page
                      and not re.search(r"""(?:src|href|url)\s*[=(]\s*["']?(?:https?:)?//""", page)
                      and "default-src 'none'" in policy and "connect-src 'self'" in policy and "font-src 'self'" in policy
                      and f"script-src '{digest}'" in policy and "unsafe-inline'; style" not in policy, f"{code} {policy}")
                # what the page is drawn with comes from the page's own server, without the token: no project's data in it
                faces = re.findall(r"url\((/fonts/[a-z0-9.-]+)\)", page)
                drawn = []
                for path in faces + ["/favicon.svg"]:
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as response:
                            drawn.append((path, response.status, response.headers.get("Content-Type", ""),
                                          len(response.read())))
                    except urllib.error.HTTPError as error:
                        drawn.append((path, error.code, "", 0))
                check("serve: the page's faces and its icon are its own server's, served without the token",
                      len(faces) == 3 and all(status == 200 and size > 200 for _p, status, _t, size in drawn)
                      and all(kind == "font/woff2" for p, _s, kind, _n in drawn if p.startswith("/fonts/")), drawn)
                # a follow still streaming when the page ends: its process ends with the page, not later
                def pid_alive(pid):
                    try:
                        os.kill(pid, 0)
                    except OSError:
                        return False
                    return True
                with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
                    raw.sendall((f"GET /api/follow?story=STORY-1 HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                                 f"X-Factory-Token: {token}\r\n\r\n").encode("ascii"))
                    head = raw.recv(4096).decode("ascii", errors="replace")

                    def children():
                        listed = subprocess.run(["pgrep", "-P", str(served["pid"])], capture_output=True, text=True)
                        return [int(pid) for pid in listed.stdout.split()]
                    deadline = time.time() + 10
                    while not children() and time.time() < deadline:
                        time.sleep(0.1)
                    following = children()
                    os.kill(served["pid"], signal.SIGTERM)
                    deadline = time.time() + 10
                    while time.time() < deadline and any(pid_alive(pid) for pid in following):
                        time.sleep(0.1)
                check("serve: a follow still streaming ends with the page — its process does not outlive it",
                      "200" in head.splitlines()[0] and following and not any(pid_alive(pid) for pid in following),
                      f"{head.splitlines()[:1]} children {following}, alive {[p for p in following if pid_alive(p)]}")
            finally:
                for served in servers:
                    if served.get("pid"):
                        try:
                            os.kill(served["pid"], signal.SIGTERM)
                        except OSError:
                            pass
    # WP-177: the page works a person's requests while it is open; `up` and `down` are the backlog's alone
    if os.name != "nt":
        for root in throwaway():
            _log, env = fixture(root, status="draft")
            claim = os.path.join(root, ".git", "dca-factory-worker.lock")
            backlog = os.path.join(root, ".dca-factory", "backlog")
            owner = lambda: (json.load(open(claim, encoding="utf-8")) if os.path.isfile(claim) else {}).get("owner", "")

            def until(test, seconds=25):
                deadline = time.time() + seconds
                while time.time() < deadline and not test():
                    time.sleep(0.25)
                return test()
            code, out = run_runner(runner, root, "serve", "--background", env=env)
            try:
                check("requests: the page starts the factory's worker for a person's requests, the backlog left off",
                      code == 0 and until(lambda: bool(owner())) and not os.path.isfile(backlog), f"{code} {out} {owner()}")
                worker = owner()
                up = run_runner(runner, root, "up", env=env)
                check("requests: `up` with the page's worker running turns the backlog on and starts no second worker",
                      up[0] == 0 and os.path.isfile(backlog) and owner() == worker, f"{up} {owner()}")
                down = run_runner(runner, root, "down", env=env)
                check("requests: `down` with the page open turns the backlog off and leaves the worker to its requests",
                      down[0] == 0 and "the backlog is off" in down[1] and not os.path.isfile(backlog) and owner() == worker,
                      f"{down} {owner()}")
            finally:
                stop = run_runner(runner, root, "serve", "--stop", env=env)
            check("requests: `serve --stop` ends the page, and its worker ends once idle with the backlog off",
                  stop[0] == 0 and "ended" in stop[1] and until(lambda: not owner()), f"{stop} {owner()}")
    failures = [name for name, ok, _ in results if not ok]
    print(f"\nverify: {len(results) - len(failures)}/{len(results)} request cases behaved as specified")
    return failures


def verify_unit(verbose):
    """The package's functions called directly — the contract parsers, the story state on synthetic journals, the
    schedule, the report readers: `unit/test_*.py`, plain unittest, in this process and in the first shard only.
    A case marked as a known defect passes while the defect stands and fails once it is gone."""
    if SHARD[0] != 0:
        return []
    import unittest
    import warnings
    sys.dont_write_bytecode = True                              # the repository carries no __pycache__

    def cases(suite):
        for item in suite:
            yield from cases(item) if isinstance(item, unittest.TestSuite) else (item,)

    failed, count = [], 0
    for case in cases(unittest.TestLoader().discover(UNIT_DIR, top_level_dir=UNIT_DIR)):
        count += 1
        module, _, method = case.id().rpartition(".")
        name = f"unit: {module.split('.')[0].removeprefix('test_')} — {method.removeprefix('test_').replace('_', ' ')}"
        result = unittest.TestResult()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            case.run(result)
        problems = [text for _case, text in result.failures + result.errors]
        problems += ["passes, though marked as a known defect — the defect is gone, drop the mark"
                     for _case in result.unexpectedSuccesses]
        # the last lines of each: an assertion's message, and a diff's lines with the marker under them
        detail = "; ".join(" ⏎ ".join(p.strip().splitlines()[-4:]) for p in problems)
        note_result(name, not problems, detail)
        if problems:
            failed.append(name)
            print(f"  FAIL  {name}\n          {detail}")
            if verbose:
                for line in "\n".join(problems).splitlines():
                    print(f"        {line}")
        else:
            print(f"  ok    {name}" + ("  (known defect)" if result.expectedFailures else ""))
    print(f"\nverify: {count - len(failed)}/{count} unit cases behaved as specified")
    return failed


def run_runner_groups(args, failures, group):
    runner_failures = []
    if group in ("checks", "unit"):
        pass
    elif os.path.isfile(args.runner):
        if group in ("all", "runner"):
            print()
            CURRENT_GROUP[0] = "runner"
            runner_failures = verify_runner(args.runner, args.verbose)
        if group in ("all", "worktree"):
            print()
            CURRENT_GROUP[0] = "worktree"
            runner_failures += verify_worktrees(args.runner, args.verbose)
            runner_failures += verify_requests(args.runner, args.verbose)
        if group in ("all", "setup"):
            print()
            CURRENT_GROUP[0] = "setup"
            runner_failures += verify_setup(args.runner, args.verbose)
    else:
        print(f"verify: no runner at {args.runner} — its cases were skipped")
    if group in ("all", "unit"):
        print()
        CURRENT_GROUP[0] = "unit"
        runner_failures += verify_unit(args.verbose)

    if failures or runner_failures:
        print(f"\nverify: FAILED — {len(failures)} gate case(s), {len(runner_failures)} runner case(s)")
        return 1
    print("\nverify: the factory behaves as specified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
