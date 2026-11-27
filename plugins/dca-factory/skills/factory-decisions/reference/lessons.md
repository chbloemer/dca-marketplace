# A lesson — where a repeated correction belongs

A lesson is a decision record of its own kind (`kind: lesson`), a record of the project's own at
`product/decisions/lesson-<kind>-<key>.md`. The factory wrote it because something repeated across the stories —
counted, never guessed: the same kind of question (`tag:`) in the same context, the same judge finding — by its rule,
else its class (target · type · qualifier), at the finest level that repeats —, the same gate refusal, the same coded
correction at acceptance, the same answered assumption — from different decisions: one decision copied into several
stories is one answer, and the answer to a question tagged `pipeline` is none —, the same flagged term. A finding's
place follows its class: a drifting word the glossary, a story the criterion, code a project rule only where a rule
could check its type, else the agent instructions. An assumption lesson carries `## Draft`, the sentence the
description would keep, and its description option names the file where the questions' tag says it. A lesson still
open whose candidate the factory no longer draws is withdrawn — its file removed — when it fills the inbox again. A record that says the lesson was
placed before and came back: the place did not hold it — say so, and weigh another place.
`factory.sh lessons` lists the candidates with their counts; `factory-run/reference/file-contracts.md`, *A lesson*,
holds the record's shape.
`factory.sh lessons --effect` measures what each answer did: its key's findings per thousand changed lines of code in
the stories before the answer and in those begun after it, and the run of all findings over the stories. Before a
lesson asked again, read its line there — an answer whose rate did not fall did not hold, whatever the count says.
A lesson stops new findings of a class; the old ones are removed by a cleanup task. Where the open findings of one class
in one context reach the profile's `cleanup.after` (10), `factory.sh lessons --write` drafts one `kind: task` under the
`cleanup` epic that closes them (`cleans: <class>`, `closes:` its open rows), naming the rule the class's lesson placed —
at most `cleanup.open` (3) drafts at a time, one per class and context while it stands. `factory.sh lessons --cleanup`
lists them without writing; a person releases a draft like any task.

## Explain it

Read the record's `## Evidence` and open what it names — the stories' decision records, the finding rows in
`<story>/findings.md` (with the row's outcome), the journal's refusals, the `## Assumptions` lines, and the
`contrast:` story — the same target done without this finding, what right looks like. Say what repeated, in how many stories, and what each place would
mean for the next story. For a finding, `factory.sh lessons` also names how many of its findings tidy fixed in its own
change (`tidy fixed: k of n`, `fixed_by_tidy` in the json): a high share says the agent makes the mistake and cleans it
itself — a lesson or a deterministic check saves the round trip. The recommendation is the factory's count, marked as such; it is never the answer.

## Take the answer

The answer is a place, `not now` or `never`, and only the person gives it (step 4 of the skill). Show the command
before it runs, as for every record:

```
bash .agents/factory/factory.sh answer <record> <the option's key> --by "<the person>" --why "written: <file>"
```

`--why` names the file the owning skill wrote, relative to the project; the verb writes `option:`, `by:`, `at:` and
`rationale:`, commits the record alone and lands `LessonAnswered`.

- **`not now`, `never`** — the verb alone, without `--why`; nothing else is written. A press on the page writes it without a
  session. `never` keeps the same candidate from coming back; `not now` lets it back once more stories show it.
- **A place in the project** — the factory writes no rule and no knowledge itself. Run the skill that owns the place
  with the lesson's evidence, and let it write in its own way, on the person's confirmation of what it writes:

  | Place | Owner |
  |---|---|
  | `description` — a statement of the description | the description skill (`/dca-describe <change>`) |
  | `instructions` — a line of the agent instructions | the description skill, which owns that line |
  | `glossary` — an entry of the glossary | the glossary skill (`carrier.glossary`, else `/ubiquitous-language`) |
  | `knowledge-node`, `project-rule` — the project's own node or architecture rule | the method's skills (`/dca-modelling`) |
  | `profile-check` — a check the profile names | `/factory-setup` |
  | `criterion` — a criterion the stories of this kind lack | `/factory-backlog` |

  Then run the verb with `--why "written: <files>"` naming each file the skill changed, so the record links what was
  written. The next story's brief carries it like any other part of the project: the plan reads the description and
  the glossary, the gate runs the profile's checks and the rule suite.
- **`factory`, `rule-library`, `knowledge-catalog`** — the correction is the maintainers', not the project's: nothing
  in the project changes. Run the verb, then `python3 .agents/factory/factory-cli.py --lessons --issue
  <record id>` (`factory.sh lessons --issue <record id>`): it writes the anonymised issue text under
  `.dca-factory/issues/` and prints it. Show it to the person as it is; they send it to the maintainers of the
  pipeline, the rule suite or the knowledge. Nothing leaves the machine by itself, and you send nothing. The verb
  takes no `--why` here: the issue text lies under `.dca-factory/issues/` by the record's id. The text's shape is a contract (`factory-run/reference/file-contracts.md`, *An issue text for the
  maintainers*).

## Do not

- Do not write the place yourself, nor choose it: the owning skill writes, the person chooses.
- Do not edit the record's evidence or options — a lesson asked on other evidence is a new record the factory writes.
- Do not answer a lesson to unblock a story: none waits for it.
