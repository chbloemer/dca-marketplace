"""What a stage is told before it starts — its contract text and the skeleton of every hand-over file.

The gate's own shape per stage, said as `--contract` prints it, and the skeletons the runner writes before a stage:
plan, the files lists of the builder stages, the clauses and invariants tables and the document.
"""

from __future__ import annotations

from ....domain.model.stage import Role
from ..pipeline.stage_rows import stage_of

import os
import sys
import typing
from .....sharedkernel.adapter.outgoing.markdown.front_matter import GateError
from .hand_over_patterns import MAPPING_ROW, SELECTOR
from ..pipeline.stage_rows import stage_named, stage_files, stage_order
from .....sharedkernel.adapter.outgoing.markdown.front_matter import read_front_matter, read_text
from .....sharedkernel.adapter.outgoing.profile.profile_files import evidence_dir, place, read_profile, resolve_profile
from .....sharedkernel.adapter.outgoing.platform.files import write_utf8
from .....sharedkernel.adapter.outgoing.platform.paths import posix
from .....spec.api import derived, placement_lines, story_entries
from ....domain.service.design_checks import CLAUSES_MARKER, INVARIANTS_MARKER
from ....domain.service.test_checks import HANDOVER_BUDGET
from .criteria_files import criteria_of
from .delivery_files import plan_proposals
from .design_files import plan_invariants, read_clause_rows, read_invariant_rows, scenario_clauses
from .hand_over_files import carried
from ....domain.service.stage_brief import FIELD_SAID
from ....domain.model.stage import StageName
from .brief_files import skeleton_head
from .red_ledger_files import proven_digests, red_record, RED_LEDGER
from .story_layout import file_digest
from .snapshots import listed_files
from .change_sets import stage_change, story_change
from .stage_evidence_files import contract_of
from .plan_fact_files import rendered_facts
from .review_report_files import KEPT_FILE, review_form
from .story_layout import journeys_hold, find_story, story_kind
from ..spec.story_spec_files import story_spec


CONTRACT_HEAD = ("What the gate checks in this stage's file — the exact shape, from the gate's own code. A stage that "
                 "wants certainty reads this, not the gate.")


def contract_text(stage: str, runs: str) -> typing.Optional[str]:
    """The stage's contract, with the hand-over's measure appended: what the file has to say fits in a base plus a
    share per criterion (the gate notes a larger file, never refuses it)."""
    text = contract_body(stage, runs)
    if text is None:
        return None
    for name in (stage_files()[stage],) if stage in stage_files() else ():
        base, per = HANDOVER_BUDGET[name]
        text += (f"\n- size: what {name} has to say fits in {base / 1000:.1f} kB"
                 + (f" plus {per} bytes per criterion" if per else "")
                 + " — keys and levels, not the story's text; one citation per row; nothing a reader has elsewhere. "
                   "Larger is a `gate:note size`, never a refusal, and never a reason to edit the file after the gate "
                   "ran; a reason is one line"
                 + (" (the pipeline's `## Paths` does not count)" if name == "document.md" else ""))
    return text


def contract_body(stage: str, runs: str) -> typing.Optional[str]:
    """The shape the gate holds a stage's file to, in a page: the table columns, the selector form, the
    path rule, the section names — taken from the constants the checks read, so the two cannot drift apart
    without this text changing with them."""
    folder = f"{runs}/<story>"
    evidence = posix(f"{evidence_dir(runs)}/<story>")
    if stage == stage_of(Role.PLANS):
        return f"""{CONTRACT_HEAD}

plan — {folder}/plan.md (gate before the stage: story, epic, context map, decisions, rounds; the test gate reads the plan)
- `## Acceptance criteria`: one line per criterion, the story's key verbatim and its level — not the story's text:
  `- <key>  →  level: e2e | integration | browser-only (<why>)`
  `factory-cli.py --plan-skeleton <story>` writes the file's headings and these lines with the keys: give each its level.
  The test gate reads `level: browser-only` here (`levels`); a key is `[a-z0-9][a-z0-9-]*`
- `## Invariants`: one line per aggregate, entity, value object or domain service `## Changes` names —
  `- <Element>: <rule>; <rule>` with its guards (required, trimmed, in range), or `- <Element>: none — <why>`.
  The plan gate refuses a domain type of `## Changes` without its line (`invariants`); the test gate holds each
  named rule to a unit test of its own in tests.md's `gate:invariants` table.
  An adopted story names the domain types its scenarios exercise instead, or `- none — <why>`: the line is required
- `## Spec delta`: the story against its context's spec (`product/spec/<context>/scenarios.md`) — the skeleton writes
  `- adds <key>` / `- holds <key>` / `- changes <key>` as the comparison says; add `- removes <key>: <why>` for a
  criterion the story takes away and `- rule "<old>" → "<new>"` for a renamed rule (the criteria under it follow it;
  a rule `## Changed expectations` quotes that the story no longer writes needs one). The test gate reads it (`spec-delta`): a change or removal of what holds needs the story's
  `## Changed expectations` or an answered decision — where neither says it, ask (`needs_human:`). A task's delta
  only moves criteria (`- moves <key>: <from> → <to>`, `- adds feature <name>`; from one context to another
  `- moves <key>: <context>/<feature> → <context>/<feature>`, `- adds feature <context>/<name>`); the plan gate refuses any
  other line
- `## Changed tests` (only when the story contradicts an existing test): `| <path from the project root> | <backing line or decision id> |`
- `## Files`: `- <path from the project root> — <changes|read>: <why>` (the path in backticks) — the next stages open these first
- `## Glossary proposals`: a table `| Term | Context | Definition |`, one row per term (`Context` empty for the story's own, else the context whose glossary takes it) — the document gate reads the term from its cell and checks it landed in a glossary or is named open
{block_contract(stage)}
- to stop: `needs_human:` names `<story>-<nn>`, the record `<story>/decisions/<nn>.md` in the story's folder
  (`id:`, `story:`, `stage: plan`, `asked:`; `## Question`, `## Options`, `## Recommendation`)
- A citation is a path from the project root, `src/main/java/…/Thing.java:12`; a bare `Thing.java:12` resolves to nothing.
  A catalog node is cited by its path inside the catalog (`recipe/add-an-aggregate.md`), as the knowledge skill cites it —
  never by a path into a skill folder"""
    if stage == stage_of(Role.TESTS):
        return f"""{CONTRACT_HEAD}

test — {folder}/tests.md (gate after the stage: tests-mapped, tests-exist, compiles, tests-red, levels, test-titles, tests-assert-then, invariants, invariant-breaks, files-listed)
{block_contract(stage)}
- the table, right after the marker `<!-- gate:tests -->`, one row per criterion (a criterion may have several rows):
  `| criterion | test |` then `| <key> | <selector> |`
  row pattern: {MAPPING_ROW.pattern!r}
- selector: `<fully.qualified.Class>#<method>` — pattern {SELECTOR.pattern!r}; the class resolves to a file named after it
  (`WidgetTest.java`), or to a module path (`tests.test_widgets#test_shows` → `tests/test_widgets.py`)
- levels: a test the profile's `e2eTest:` command runs belongs to the story's `(happy path)` scenario or to a key the
  plan gave `level: browser-only`; every other scenario's test lives in a `test.<name>:` source set
- titles: an end-user test's display name is the scenario's `Title:` line verbatim, else its key in words
  (`shows-empty-state` → "Shows empty state"); never the key itself in a name, display name or comment
- `## Moved tests` (a spec test the story renamed, of a key it does not carry): `| <key> | <new selector> |` (`spec-tests`)
- one process per test command; each selector is read from its report by name
- red: every selector in the table fails before any production code — the gate appends to `{evidence}/{RED_LEDGER}`
  (`<selector>\t<sha256 of the test file>`); the build gate refuses a test changed after it was seen red (`red-proof`)
- a round sent here for a `weak-test`: a test you strengthen is already green and cannot be seen red — write its
  break, `{folder}/breaks/<fully.qualified.Class>--<method>.patch`, a `git apply` patch against the production code that
  turns it red; the gate applies it on a scratch copy (`break-proof`) and records the test's new version
- `## Files`: every file this stage wrote or changed, one per line, as a path from the project root — the pipeline's:
  the gate adds what the changed-files record holds and the list does not, before `files-listed` checks;
  `factory-cli.py --files-skeleton <story> test` writes it earlier, with the invariant rows below
- `## Invariants`: `<!-- gate:invariants -->`, a row per plan rule `| <Element> | <n> | <rule> | <Class>#<method> |`:
  each its own test, not a criterion's (`invariants`), a green one its break (`invariant-breaks`)
- `## Clauses` (contract 15): `<!-- gate:clauses -->`, per `Then`/`And` `| <key> | <n> | <clause> | <File>:<line> | <level> |`
  — the line asserting it, level `unit|port|adapter|e2e`; a stored-state clause never `adapter` (`clauses`)
- `## Notes`: `- uncovered: <key> — <why>` only when unavoidable — not what a test fails on: the red run records it
- stubs: a type with nothing a criterion observes (a record and its fields, an enum, an interface, an exception type) is
  written whole here; a method whose outcome a criterion asserts throws — whatever a criterion observes, throws"""
    if stage in FILES_SECTIONS and stage_named()[stage].suite:
        table, name = ("## Changed", stage_of(Role.BUILDS)) if stage == stage_of(Role.BUILDS) else ("## Moves", stage_of(Role.TIDIES))
        return f"""{CONTRACT_HEAD}

{name} — {folder}/{stage_files()[stage]} (gate after the stage: tests-green, red-proof{', red-reproof' if stage == 'tidy' else ''}, files-listed, existing tests, architecture, lint, format)
{block_contract(stage)}
- `{table}`: `| File | Why |` — the first cell is a path from the project root, in backticks or bare; the other cells
  are prose. The rows' first column is the pipeline's: the gate adds a row for every file the pipeline recorded as
  changed that no row names, before `files-listed` checks — never type the list, write the rest of each row; a
  listed file that did not change is a note. A stage that changed no file needs no rows (tidy) — say so and why
- a test file put back to the version the test stage saw red is a restoration, not a change to list
- tests: every selector of the `gate:tests` table green, and its file's digest as `{RED_LEDGER}` holds it (`red-proof`)
- {'`## Deviations from the plan`: `- <element>: <what differed and why>`, or nothing when the plan held. No `## Criteria` (the judge re-checks each one) and no `## Checks`: the gate\'s report is the evidence, and a stage edits no hand-over after the gate ran — the gate is the stage\'s test run' if stage == 'build' else '`## Left alone`: what you saw and did not change, and why. No `## Checks`: the gate\'s report is the evidence, and a stage edits no hand-over after the gate ran — the gate is the stage\'s test run'}
- to stop: `needs_human:` names `<story>-<nn>`, the record beside the story (`stage: {name}`)
- {'a finding whose class the stage table sends to another stage (the brief\'s `## Where a finding goes`): `back: <class>` in the block, and what is wrong in the prose; a change to what a test asserts is a decision (`needs_human:`)' if stage == 'build' else 'the story\'s tests take moves that keep what each asserts — a copy lifted into the shared support, a page object instead of a raw locator, a name after its display name, a dead helper deleted —, each a row under `## Moves`; `red-reproof` runs every moved mapped test on the tree the test stage left and refuses one green there or not compiling. Never an assertion, an expected value, a selector or a scope: a defect in what a test asserts is a finding for the judge'}
- no criterion key in code, a comment or a test name; no `TODO` for the criterion delivered"""
    if stage == stage_of(Role.JUDGES):
        return f"""{CONTRACT_HEAD}

judge — {folder}/judge.md (the runner reads the verdict; the document gate reads `story-pass`)
{block_contract(stage)}
- `verdict:` in the block — exactly one of the three
  (pass: deliverable; changes-requested: back one round; story-conflict: a human, never build)
- `back:` in the block — the class of the confirmed defect whose stage comes first in the run order, where it is no
  code defect (`weak-test`, `test-defect`); the stage table routes it, without it a `code-defect`
- `## Perspectives covered`: `- <perspective>: reviews.md (<rule set>) | in-session — <why no report> | not covered — <why>`
- `## Confirmed defects`: `| Perspective | File:line | Severity | In plain words | Defect | Fix |` — file as a path from
  the project root with its line; severity blocker | major | minor; only blocker and major prevent `pass`; `In plain
  words` is one short sentence a person understands at once, no code name or line ("the checkout controller checks
  the step twice"), `Defect` the reviewer's precise account
- `## Considered and dropped`, `## Criteria re-checked`: `- <key>: met | met only nominally — <what the test does not assert>`
- `## Previous round` in a repeat round: every defect the previous verdict confirmed — fixed (file:line) | withdrawn (why) | still open
- a `story-conflict` names a decision record: `needs_human:` with `<story>-<nn>`, the record's `stage:` is the one
  that applies the answer (plan or test)"""
    if stage == stage_of(Role.DELIVERS):
        return f"""{CONTRACT_HEAD}

document — {folder}/document.md (gate after the stage: story-pass, outcome, documented, glossary, architecture)
{block_contract(stage)}
- `## Glossary`: `| Term | Context | Added or changed | Definition source |` — the last cell names where the definition
  came from; a row without it is an unsourced claim
- `documents:` in the block: each document updated as a path from the project root that exists — never a bare
  `Thing.java` or a package-relative `example/Thing.java` (`documented`) — with the file read or the command run to
  verify it; nothing updated: `none: <what you read>`. `document.md` itself is never listed
- `undocumented:` in the block: each term left open with what it waits for
- `## Paths`, when the pipeline wrote the file's skeleton (`factory-cli.py --document-skeleton <story>`): the story's
  changed files and the run's files in exactly that form — cite from there, do not retype
- every term the plan proposed under `## Glossary proposals` is in a glossary now, or named as still open under
  `undocumented:` (`glossary`). The skeleton pre-fills a `## Glossary` row per proposal — write the entry from it
{GLOSSARY_RULE}
- to stop: `needs_human:` names `<story>-<nn>`, record `stage: document`"""
    if stage == "review":
        return f"""{CONTRACT_HEAD}

review — {folder}/reviews/review.md (one review process per story), sifted into {folder}/{KEPT_FILE}
(`story-gate.py --reviews --story <id>`, `review-anchors`)
- written by the `review` skill with the project's rule sets loaded beside it — the skills plan, test, build and tidy
  carry whose rules carry ids `{{#<skill>/<slug>}}`, a project's own as much as a published one, so what is checked is
  what was loaded —, each as its rule index (`{evidence}/brief/rules/<rule set>.md`, written by the runner from the
  skill as installed: one line per rule id, `applies_to:` at its top, a rule a check this project runs holds left out
  and counted there, one a check could hold marked `(checkable: <how>)`; the skill itself opened only to understand
  one rule), in the review skill's report format, which the gate reads as:
{review_form()}
- the reviewer reads the diff (`{evidence}/story.diff`), the story, plan.md, tests.md, build.md and the product and
  technical description; it opens a file only where the diff's context does not carry the question; it changes nothing
- the gate keeps the findings that hold in {KEPT_FILE} — each with its rule set, the skill a `rule:<skill>/<slug>`
  anchor names, `project` for the project's own rules — and journals every finding kept or dropped with its reason
  (`signal reviews`); a report not in the form is refused and goes back to the reviewer once
- tidy and the judge read {KEPT_FILE} alone: the judge confirms each kept finding in the code, drops what it cannot point
  at, and names under `## Perspectives covered` what came of each pass
- no report — none written, or refused twice — is a note at the document gate (the judge ran its passes itself and
  says so)"""
    if stage == "glossary":
        return f"""{CONTRACT_HEAD}

glossary — how the document gate matches a proposed term (`glossary`), and the entry the glossary skill writes
{GLOSSARY_RULE}
- an entry: `### <Term>` — the heading carries the term as the plan proposed it, the domain word with the code word in
  parentheses where they differ (`### Titel (TaskTitle)`) — then `**Definition:**` and `**Type:**` (the glossary skill's
  format; `Type` is one of Aggregate Root, Entity, Value Object, Domain Event, Integration Event, Domain Service,
  Specification, Concept); `Identity`, `Synonyms (avoid)`, `Related terms`, `Operations` where they apply"""
    return None


def block_contract(stage: str) -> str:
    """The block the stage's hand-over begins with, as the stage table declares it — what the gate and the runner read of
    the file, and nothing else."""
    fields = carried(StageName(stage))
    if not fields:
        return "- no block: the factory reads nothing of this file"
    return ("- the block, first in the file — front matter between two `---` lines; the factory reads these fields and no "
            "prose, an absent field is empty, a field not listed is refused:\n"
            + "\n".join(f"  - {FIELD_SAID[field]}" for field in fields))


#: How `check_proposals_landed` finds a proposed term, said once for `--contract document` and `--contract glossary`.
GLOSSARY_RULE = ("- a term is found in a glossary by any of its words: the term as written, the word before a parenthesis or "
                 "the word inside it (`Titel (title)` is found by `titel` or by `title`), case aside; the whole glossary "
                 "file counts, a heading is the place to put it. A term not landed is named open in the block's "
                 "`undocumented:`, nowhere else — a pre-filled `## Glossary` row does not account for it")


#: The section each builder hand-over lists its files in, and the row shape the gate's `listed_files` reads.
FILES_SECTIONS = {
    "test": ("## Files", None, "- `{path}`"),
    "build": ("## Changed", "| File | Why |\n|---|---|", "| `{path}` | |"),
    "tidy": ("## Moves", "| File | Move | Why it reads better |\n|---|---|---|", "| `{path}` | | |"),
}


FILES_SKELETONS = {
    "test": "# Tests — {story}\n\n<!-- gate:tests -->\n| criterion | test |\n| --- | --- |\n\n## Files\n{rows}\n\n## Notes\n",
    "build": "# Build — {story}\n\n## Changed\n| File | Why |\n|---|---|\n{rows}\n\n## Deviations from the plan\n",
    "tidy": "# Tidy — {story}\n\n## Moves\n| File | Move | Why it reads better |\n|---|---|---|\n{rows}\n\n"
            "## Left alone\n",
}


def changed_for_skeleton(cwd: str, runs: str, story_id: str, stage: str) -> typing.Optional[typing.List[str]]:
    """The files the stage has to list — what `files-listed` reads and no other: the change of the window that answers
    for the stage (`change_sets.stage_change`); a shared window's minus what the story's other hand-overs list (the
    gate checks their union). `None` when nothing was observed — the list is then the stage's, as the gate's skip
    says."""
    found = stage_change(cwd, runs, story_id, stage)
    if found.change is None:
        return None
    changed = [p.value for p in found.change.places()]
    if found.window == stage:
        return changed
    # the gate checks the union of the hand-overs against the shared window's change: a file another hand-over lists
    # is not this stage's to list (inside the open window only the earlier ones exist)
    listed: typing.Set[str] = set()
    for name in FILES_SECTIONS:
        if name != stage:
            listed |= listed_files(os.path.join(runs, story_id, stage_files()[name])) or set()
    return [path for path in changed if path not in listed and not any(path.endswith("/" + n) for n in listed)]


def files_list(runs: str, story_id: str, stage: str, cwd: str = ".") -> int:
    """The stage's hand-over with its file list written by the pipeline: created with the stage's headings
    when the file is missing, or the missing paths added to its list when the stage wrote the file first —
    the gate after a listing stage runs it before `files-listed`. The stage fills in the why; it never types
    the list. A test file a later stage put back to its red version is left out: a restoration, not a change.
    Idempotent: a path already listed is not added twice."""
    if stage not in FILES_SECTIONS:
        print(f"factory: --files-skeleton takes {', '.join(FILES_SECTIONS)}, not {stage!r}", file=sys.stderr)
        return 2
    changed = changed_for_skeleton(cwd, runs, story_id, stage)
    if changed is None:
        print(f"factory: nothing observed — no observation of the {stage} window of {story_id}; the {stage} "
              f"stage lists its files itself", file=sys.stderr)
        return 1
    if stage != stage_of(Role.TESTS):
        # a test file put back to the version the test stage saw red is a restoration, not this stage's change
        red = proven_digests(red_record(runs, story_id))
        changed = [path for path in changed if not (red and os.path.isfile(os.path.join(cwd, path))
                                                    and file_digest(os.path.join(cwd, path)) in red)]
    heading, header, row = FILES_SECTIONS[stage]
    folder = os.path.join(runs, story_id)
    target = os.path.join(folder, stage_files()[stage])
    os.makedirs(folder, exist_ok=True)
    if not os.path.isfile(target):
        rows = "\n".join(row.format(path=path) for path in changed)
        write_utf8(target, skeleton_head(runs, story_id, stage) + FILES_SKELETONS[stage].format(story=story_id, rows=rows))
        print(f"factory: {runs}/{story_id}/{stage_files()[stage]} — the skeleton with {len(changed)} path(s) under `{heading}`")
        return 0
    already = listed_files(target) or set()
    missing = [path for path in changed if path not in already and not any(path.endswith("/" + n) for n in already)]
    if not missing:
        print(f"factory: {runs}/{story_id}/{stage_files()[stage]} lists every changed file already — nothing added")
        return 0
    lines = read_text(target).splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip().lower() == heading.lower()), None)
    addition = [row.format(path=path) for path in missing]
    if start is None:
        lines += ["", heading] + ([header] if header else []) + addition
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        body = lines[start + 1:end]
        while body and not body[-1].strip():
            body.pop()
        if header and not any(line.lstrip().startswith("|") for line in body):
            body += header.split("\n")
        lines = lines[:start + 1] + body + addition + [""] + lines[end:]
    write_utf8(target, "\n".join(lines).rstrip("\n") + "\n")
    print(f"factory: {runs}/{story_id}/{stage_files()[stage]} — {len(missing)} path(s) added under `{heading}`")
    return 0


def files_skeleton(runs: str, story_id: str, stage: str, cwd: str = ".") -> int:
    """The stage's file list (below), and at the test stage the `gate:invariants` table with one row per rule the
    plan names — element, number, the rule's text — so the stage fills in only each row's test."""
    code = files_list(runs, story_id, stage, cwd)
    if code == 0 and stage == stage_of(Role.TESTS):
        invariants_skeleton(runs, story_id)
        clauses_skeleton(runs, story_id, cwd)
    return code


def clauses_skeleton(runs: str, story_id: str, cwd: str = ".") -> None:
    """Contract 15: tests.md's `## Clauses` table from the story's scenarios — one row per `Then` and each `And` after
    it, the clause's text written by the pipeline; the stage fills in only `<File>:<line>` and the level. Rows already
    there are kept, missing ones added."""
    if contract_of(read_profile(resolve_profile(None, cwd))) < 15:
        return
    target = os.path.join(runs, story_id, "tests.md")
    try:
        story_path = find_story(place("epics"), story_id)
        wanted = scenario_clauses(read_front_matter(story_path)[1])
    except GateError:
        return
    if not wanted or not os.path.isfile(target):
        return
    text = read_text(target)
    present = {(key, n) for key, n, _loc, _lvl in (read_clause_rows(text) or [])}
    rows = [f"| {key} | {n} | {clause.replace('|', '/')} | | |" for key, clauses in wanted.items()
            for n, clause in clauses if (key, n) not in present]
    if not rows:
        return
    if CLAUSES_MARKER not in text:
        text = text.rstrip("\n") + "\n\n## Clauses\n" + CLAUSES_MARKER + \
            "\n| criterion | n | clause | assertion | level |\n| --- | --- | --- | --- | --- |\n" + "\n".join(rows) + "\n"
    else:
        lines = text.splitlines()
        at = next(i for i, line in enumerate(lines) if CLAUSES_MARKER in line)
        end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        while end > at + 1 and not lines[end - 1].strip():
            end -= 1
        lines = lines[:end] + rows + lines[end:]
        text = "\n".join(lines).rstrip("\n") + "\n"
    write_utf8(target, text)
    print(f"factory: {runs}/{story_id}/tests.md — {len(rows)} clause row(s) under `## Clauses`; fill in each "
          "`<File>:<line>` and level (unit, port, adapter, e2e)")


def invariants_skeleton(runs: str, story_id: str) -> None:
    """tests.md's `## Invariants` table from plan.md's `## Invariants`: one row per rule, the test cell empty for the
    stage to fill; rows already there are kept, missing ones added. A row the plan no longer holds — its element's line
    now says `none`, or the element has fewer rules than the row names — is dropped: a plan changed after the table was
    written leaves no row the gate refuses. Nothing added when the plan names no rule."""
    plan_path, target = os.path.join(runs, story_id, "plan.md"), os.path.join(runs, story_id, "tests.md")
    if not os.path.isfile(plan_path) or not os.path.isfile(target):
        return
    named = plan_invariants(read_text(plan_path)) or {}
    wanted = [(element, n, rule) for element, rules in named.items() for n, rule in enumerate(rules, 1)]
    text, dropped = without_stale_rows(read_text(target), named)
    present = {(e, n) for e, numbers, _sel in (read_invariant_rows(text) or []) for n in numbers}
    rows = [f"| {e} | {n} | {rule.replace('|', '/')} | |" for e, n, rule in wanted if (e, n) not in present]
    if not rows and not dropped:
        return
    if rows and INVARIANTS_MARKER not in text:
        text = text.rstrip("\n") + "\n\n## Invariants\n" + INVARIANTS_MARKER + \
            "\n| element | rule | invariant | test |\n| --- | --- | --- | --- |\n" + "\n".join(rows) + "\n"
    elif rows:
        lines = text.splitlines()
        at = next(i for i, line in enumerate(lines) if INVARIANTS_MARKER in line)
        end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        while end > at + 1 and not lines[end - 1].strip():
            end -= 1
        lines = lines[:end] + rows + lines[end:]
        text = "\n".join(lines).rstrip("\n") + "\n"
    write_utf8(target, text)
    if dropped:
        print(f"factory: {runs}/{story_id}/tests.md — {dropped} invariant row(s) the plan no longer holds dropped")
    if rows:
        print(f"factory: {runs}/{story_id}/tests.md — {len(rows)} invariant row(s) under `## Invariants`; fill in each test")


def without_stale_rows(text: str, named: typing.Dict[str, typing.List[str]]) -> typing.Tuple[str, int]:
    """<text> without the `gate:invariants` rows the plan's <named> no longer holds — an element whose line says
    `none`, a row whose every rule number is past the element's rules —, and how many were dropped. An element the plan
    does not name at all is the stage's to answer, and its row stays."""
    if not read_invariant_rows(text):
        return text, 0
    lines = text.splitlines()
    at = next(i for i, line in enumerate(lines) if INVARIANTS_MARKER in line)
    kept, dropped = lines[:at + 1], 0
    for i in range(at + 1, len(lines)):
        line = lines[i]
        if line.strip().startswith("##"):
            kept += lines[i:]
            break
        found = read_invariant_rows(INVARIANTS_MARKER + "\n" + line) or []
        if found:
            element, numbers, _selector = found[0]
            rules = named.get(element)
            if rules is not None and (not rules or (numbers and all(n > len(rules) for n in numbers))):
                dropped += 1
                continue
        kept.append(line)
    if not dropped:
        return text, 0
    return "\n".join(kept).rstrip("\n") + "\n", dropped


PLAN_SKELETON = ("# Plan — {story} · source: {source}\n\n## Context\n{facts}\n## Changes\n| Element | Kind | Location | New or changed | Evidence |\n"
                 "| --- | --- | --- | --- | --- |\n\n## Acceptance criteria\n{rows}\n\n## Spec delta\n{delta}\n\n## Invariants\n\n## Files\n\n## Glossary proposals\n| Term | Context | Definition |\n|---|---|---|\n\n"
                 "## Open assumptions\n")


#: A task's plan (WP-106): what changes in the code and where — no criteria, no levels; a spec delta only of criteria
#: moved between features, where the task regroups its context by feature.
TASK_PLAN_SKELETON = ("# Plan — {story} · source: {source}\n\n## Context\n{facts}\n## Changes\n| Element | Kind | Location | New or changed | Evidence |\n"
                      "| --- | --- | --- | --- | --- |\n\n## Spec delta\n\n## Invariants\n\n## Files\n\n## Glossary proposals\n| Term | Context | Definition |\n|---|---|---|\n\n"
                      "## Open assumptions\n")


def facts_block(cwd: str, front: typing.Mapping[str, typing.Any]) -> str:
    """The facts the project's files state for this story's plan, one `- ` line each — the plan gate holds them."""
    facts = rendered_facts(cwd, read_profile(resolve_profile(None, cwd)), str(front.get("context") or "").strip())
    return "".join(f"- {fact}\n" for fact in facts)


def source_word(story_path: str) -> str:
    """The story's `source:` as its plan's first line names it — `person` where the story names none."""
    return str(read_front_matter(story_path)[0].get("source") or "person").strip().lower() or "person"


def plan_skeleton(runs: str, story_id: str, cwd: str = ".") -> int:
    """`plan.md` before the plan stage runs: the file's headings and, under `## Acceptance criteria`, one line per
    criterion of the story with its key — the stage gives each its level and never retypes the story's text.
    Idempotent: an existing file (a refused round's, a stage's own) is left as it is."""
    folder = os.path.join(runs, story_id)
    target = os.path.join(folder, "plan.md")
    if os.path.isfile(target):
        print(f"factory: {runs}/{story_id}/plan.md exists — left as it is")
        return 0
    try:
        story_path = find_story(place("epics"), story_id)
        criteria = criteria_of(story_path, read_front_matter(story_path)[1], read_front_matter(story_path)[0])
    except GateError as error:
        print(f"factory: {error}", file=sys.stderr)
        return 1
    if story_kind(read_front_matter(story_path)[0]) == "task":
        os.makedirs(folder, exist_ok=True)
        write_utf8(target, skeleton_head(runs, story_id, stage_of(Role.PLANS))
                     + TASK_PLAN_SKELETON.format(story=story_id, source=source_word(story_path),
                                                 facts=facts_block(cwd, read_front_matter(story_path)[0])))
        print(f"factory: {runs}/{story_id}/plan.md — a task's skeleton: no criteria; a spec delta only of moves")
        return 0
    rows = "\n".join(f"- {key}  →  level: " for key, _text in criteria)
    # The spec delta as far as it follows from the story and the spec: added, held, changed by key. A removal and
    # a renamed rule are the plan stage's to add — and a change it finds that the story does not say, its question.
    front, body = read_front_matter(story_path)
    target_spec, held, features, feature = story_spec(front)
    story = story_entries(body)
    found = derived(story, held) if target_spec else {}
    delta = "\n".join(f"- {verb} {key}" for key, verb in found.items())
    # Where the story's criteria go (WP-105): a feature the context does not have yet is born, a criterion that stands
    # under another feature moves — both follow from the story and the spec, so the skeleton writes them.
    if target_spec and not journeys_hold(front):
        delta = "\n".join([line for line in (delta,) if line] + placement_lines(story, held, feature, features))
    os.makedirs(folder, exist_ok=True)
    write_utf8(target, skeleton_head(runs, story_id, stage_of(Role.PLANS))
                 + PLAN_SKELETON.format(story=story_id, rows=rows, delta=delta, source=source_word(story_path),
                                      facts=facts_block(cwd, front)))
    print(f"factory: {runs}/{story_id}/plan.md — the skeleton with {len(criteria)} criterion key(s) under `## Acceptance criteria`")
    return 0


def document_skeleton(runs: str, story_id: str, cwd: str = ".") -> int:
    """`document.md` before the document stage runs: the file's headings, and under `## Paths` every file the
    story changed and every run file, as they resolve from the project root. A path the model never types
    cannot be package-relative — the one refusal that cost the document stage its rounds. Idempotent: an
    existing file (a refused round's, a stage's own) is left as it is."""
    folder = os.path.join(runs, story_id)
    target = os.path.join(folder, "document.md")
    if os.path.isfile(target):
        return 0
    found = story_change(cwd, runs, story_id)
    paths = [p.value for p in found.change.present() if os.path.isfile(os.path.join(cwd, p.value))] \
        if found.change is not None else []
    for name in stage_order():
        run_file = os.path.join(folder, stage_files()[name])
        if os.path.isfile(run_file):
            paths.append(f"{runs}/{story_id}/{stage_files()[name]}")
    # the plan's proposals as the glossary table's rows: the term as the plan wrote it — the word the gate
    # looks for — the story's context, and the plan line as the definition's source; the stage writes the
    # glossary entry from the row and never retypes the term (the refusal that cost the bench a second run)
    glossary_rows = ""
    plan_file = os.path.join(folder, "plan.md")
    if os.path.isfile(plan_file):
        context = ""
        try:
            story_path = find_story(place("epics"), story_id)
            context = str(read_front_matter(story_path)[0].get("context", "")).strip()
        except GateError:
            pass
        for proposal in plan_proposals(read_text(plan_file), contract_of(read_profile(resolve_profile(None, cwd)))).proposals:
            glossary_rows += f"| {proposal.term} | {proposal.context or context} | added | `{runs}/{story_id}/plan.md` `## Glossary proposals` |\n"
    os.makedirs(folder, exist_ok=True)
    write_utf8(target, skeleton_head(runs, story_id, stage_of(Role.DELIVERS)) + f"# Document — {story_id}\n\n## Glossary\n| Term | Context | Added or changed | Definition source |\n"
               f"|---|---|---|---|\n{glossary_rows}\n## Paths\n"
               "The files this story changed and the run's files, as they resolve from the project root — cite them in "
               "exactly this form (with `:<line>` where a line matters); the pipeline wrote this list, leave it in place.\n"
               + "".join(f"- `{path}`\n" for path in paths))
    terms = glossary_rows.count("\n")
    print(f"factory: {runs}/{story_id}/document.md — the skeleton with {len(paths)} path(s) under `## Paths`"
          + (f" and {terms} proposed term(s) under `## Glossary`" if terms else ""))
    return 0
