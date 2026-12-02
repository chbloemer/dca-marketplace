# The review by fresh readers

A story is read by three readers that did not write it, after it is drafted and before its question pass, while the
person is there. Every question it raises is asked now; a run asks no one.

## When

- After a story is drafted, before step 6 (the question pass).
- On `release <story>` where no `review.md` stands on the story's current digest, or `backlog --check` calls it
  stale because it cites a `<file>:<line>` whose word has moved to another line — run it first, anchors only.
- On `reread <story>` — a released story whose review is stale, which the runner asks for itself when the plan gate
  refuses the story for that alone — and on `release` of such a released story: *Read again* below.
- Again after the question pass or a correction changed the story: a new digest is read again, an unchanged one never.
  At most two rounds; what the second round still finds open is asked in that pass.

## The readers

Each runs in a context of its own — the tool's subagent, started fresh, never this conversation — and is read-only.
Start each with a prompt whose first line is `factory-reader: <name>` (the mark that books its tokens apart), then
its brief and the paths, nothing of what was said here:

- **comprehension** (`reader-comprehension.md`): the story alone, explained back.
- **critic and readiness** (`reader-critic.md`): the story, the context's glossary, its spec, the profile, the code files
  the story and the glossary name (never the whole context's code), and the rules the profile switches on — all of them.
- **scout** (`reader-scout.md`): the story, the designed domain and **the project's own code** as far as the change
  reaches — the boundary decisions the plan would stop for, the tests that pin behaviour the change alters, the
  criteria that hold already. Never another project's code: the project is built from its own sources.

Start all three at once. Compare the comprehension reader's paraphrase with the story yourself: what it says is built, for
whom and what is observable at the end — a difference is a row (`open`, the story is unclear there).

A reader that fails or returns no table is tried once more. Failing twice, it is `not run` — never clean. A tool that
cannot start a fresh context runs no reader: write `not run` for both and say so; a review in this conversation is no
review.

## The record

`<story folder>/review.md`, committed with the story:

```
---
story: <id>
digest: <the story's digest — python3 .agents/factory/the digest `backlog --check` names for the story>
readers:
  comprehension: ran | not run
  critic: ran | not run
  scout: ran | not run
risk: sweet-spot | danger-zone — <why, one line>
---

# Review of <id>

## Readings

| round | reader | paraphrase | verdict | differs | record |
|---|---|---|---|---|---|
| 1 | comprehension | A member sees, on their reservations page, … | differs | says „member“ — the story „reader“ | 02 |

## Findings

| # | round | reader | line | source | cites | kind | proposed | became | record |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | critic | 24 | product/spec/<context>/glossary.md#Story | StoryReleased | source-decides | `StoryReleased` | corrected | — |
| 2 | 1 | scout | 31 | — | — | open | Is an empty list shown or nothing? | answered | 01 |

## Criteria

| key | holds-today | proven-on | pinned-by | record |
|---|---|---|---|---|
| order-placed | red: no `OrderPlaced` is raised today | any | src/OrderTest.java#placesAnOrder | — |
| order-listed | src/OrderList.java#list | any | — | 03 |

## Uses

| criterion | uses | built-by | record |
|---|---|---|---|
| order-placed | the lesson path | LRN-04 | — |
```

`## Readings`: one row per round for the comprehension reader — its paraphrase as it returned it, `verdict` `same` or
`differs` from your comparison, `differs` what differs in one line, `record` the number of the decision record the
difference became (`—` where none). A second round adds its own row.

`## Findings`: `round` the round that found the row (`1`, or `2` for what the second reading found), `reader` the reader
that returned it (`critic`, `scout`, or `comprehension` for a difference turned into a row). `line` is the story's,
`source` an anchor `<file>#<anchor>` from the project folder — the anchor a name that stays when lines move: a glossary
term (its heading or its table row's first cell), a markdown heading, a story's criterion key, a code symbol's name —
never a line number; `cites` the word that stands in the anchor's section. `kind`: `source-decides` — a
source the project already has settles it — or `open`. `became`: `corrected`, `asked`, `answered`. `record`: the
number of the decision record an `open` row became (`01` for `decisions/01.md`), `—` otherwise. No findings: the table
with its header alone. A person's view of the wish reads both tables as they stand — write each row's round, reader
and record; nothing is inferred from them.

`## Criteria` (the scout's, contract 46 on): one row per criterion key of the story — facts of the code, checked by
the gate, never believed. `holds-today`: `red: <why>` where today's code does not show it, or the code anchor
`<file>#<symbol>` that shows it already. `proven-on`: the platform whose gate host proves it — `any`, or a word
`gate.platforms:` in the profile names (default the host's own); the critic names it where a criterion's only test is
a platform's. `pinned-by`: the existing tests that assert an output the story changes, `<file>#<test>` comma-separated,
`—` for none — found by searching the test sources for the story's verbs and outputs, never by reading alone.
`record`: the answered decision record that settles a holding criterion or a platform no gate host runs (`by hand`,
`in CI`), `—` otherwise.

`## Uses` (the scout's): one row per thing a criterion uses that the code lacks — `built-by` the story that builds
it, `record` an answered record where no story does. A builder the story's `depends_on:` does not name is a question
now — add the dependency, or answer how it is built.

## Sorting

1. Run `python3 .agents/factory/story-gate.py --check-backlog --story <id>` after writing the rows: a `source-decides`
   row whose file, anchor or cited word does not hold is named open there. Turn it into an `open` row — a question,
   never a correction.
2. `source-decides` that holds: change the story to what the source says, mark the row `corrected` and tell the person
   each change in one line. No question.
3. `open`: into the question pass, asked now; `asked`, then `answered` once the person answers and the answer is in
   the story (a rule, a scenario or an `answered:` assumption).
4. "A criterion already holds in the code" is always `open`: a reader can only suspect it; only an adoption proves it.
   Ask it with its three answers: drop it (delivered already), make it show what is new (a hand-over an actor can see),
   or turn the item into a task.
5. Contract 46 on, release refuses — and `backlog --check` names — a criterion whose `holds-today` is an anchor
   without an answered `record`; a `proven-on` no gate host runs without one; a `pinned-by` test not named under
   the story's `## Changed expectations`; a `## Uses` row whose builder `depends_on:` does not name and no record
   answers; and any `depends_on:` that closes a cycle in the backlog. Ask them in the question pass.
6. A scout's boundary row is asked now, all of them together, with the option that fits the designed domain — the
   plan stage then meets none of them.

The digest in the record is the one the story has when the last round ends — write it last. It leaves the
`- answered:` lines out: an answer applied afterwards settles a question and keeps the review standing.

## Risk

The critic places the story. **sweet-spot**: one right solution, and what it needs stands in its sources.
**danger-zone**: several right solutions by taste, or knowledge the sources do not hold. Tell the person the placement
with its reason when releasing; they may change it. Where the profile's `acceptance:` asks for a look, a sweet-spot
story is delivered without one and a danger-zone story waits for it.

## Release

The gate refuses a story stamped `approved_contract:` 40 or newer without a `review.md` on its digest, or with a row
not `corrected` or `answered`. Releasing: commit story and record together, then
`factory.sh backlog release <story>` — it stamps `approved_contract:` with `status: approved` and refuses a story whose
review is missing, stale or leaves a row open. A review whose readers did not run passes; say so to the person
before they release.

## Read again

A released story's review goes stale when the story changes after it (an answered decision moved a scenario out) or
when a source it cites by a line has grown around the cited word. The person's release stands; only the review is
redone, never by hand: the three readers read the story as it stands, the record is written again on its digest, every
row cited by anchor. No question pass and no release verb — the story is `approved` and stays so where the readers
leave nothing open, and the plan gate then lets it on. What they leave open is a question: in a session ask it now and
write the answer in; run for a request, each open row becomes a decision record beside the story (`stage: backlog`,
`request: <id>`), and the factory puts the story back to draft — the person answers, and releases it again.

## Headless

Run for a request there is no question pass: the readers run all the same, `source-decides` rows are corrected, every
`open` row becomes a decision record beside the story (`stage: backlog`, `request: <id>`), its number in the row's
`record`, and the story stays a draft until a person answers — in the wish's thread on the factory's page, where its
words, its readers' rows and these questions stand together.

## Measured

The readers' tokens are read from their own subagent logs inside the story's `backlog` window and shown apart as
`backlog-review`; open no window of your own for them.
