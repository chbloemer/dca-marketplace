---
name: factory-decisions
description: The decision inbox of a delivery run, questions, acceptances and lessons alike, and the one-time class of the findings from before the classes — lists the questions stages could not answer, the delivered stories that wait for a human's look and the lessons (what repeats across the stories, and where its correction belongs), explains one from its record and the story it blocks, and writes the human's answer into the record on their explicit confirmation (an acceptance delivers the story, a correction goes back into it); for a structural question (a new bounded context, a new relationship, a surface an actor lacks) it also brings the designed context map and the product description in line. Use when a run stopped with needs-human, when someone asks what is waiting on them, to answer a question from a second session, or on "/factory-decisions". Answers nothing itself and implements nothing.
license: PolyForm-Shield-1.0.0 — complete terms in LICENSE.md, what is yours in NOTICE.md
---

# Read, explain and record a decision

`/factory-decisions` lists what waits; `/factory-decisions <story>` explains that story's open record and takes
the answer. The same words from a person, a view that sends them, or another tool.

Input: the records under `<story>/decisions/` in each story's folder, the story and the stage file each one
names, and what the human says. Output: at most one answer per record, on their say-so, written by the
factory's verbs — `factory.sh answer`, `accept`, `reopen`, `confirm-owned`, `backlog supersede|prove` (*The verbs*,
below). You never write a record's `## Answer` or a story's `status:` yourself, no plan, no test and no code, and
you never answer what was not given to you.

The record's contract is in `factory-run/reference/file-contracts.md`, *Decision records*; read it
once per project. The state of a record is read off the file: no `## Answer` is **open**; one with
`answer:`, `by:` and `at:` is **answered**; a gate-written `## Applied` is **applied**; an
`## Answer` missing the name or the time is a **draft**, and a draft unblocks nothing. When the gate stamps
`## Applied`, it also writes the answer into the story — `- answered: <the chosen option's text, or the answer
verbatim> (<record id>)` under `## Assumptions`; write neither yourself.

## The verbs

Each writes, commits what it wrote alone and lands its event in the journal; a refusal is one `refused: …` line on
stderr, exit 1, and nothing written — show it as it is. `bash .agents/factory/factory.sh <verb>`:

| Verb | Does |
|---|---|
| `answer <record> (<option> [--why <words>] \| --own "<words>") [--by <who>] [--applies <stage>]` | a question's or a lesson's answer: the option, who, now, why, the stage it applies at. `<record>` is the record's id as `decisions` lists it (`CTX-22-01`), never its file path |
| `accept <story> [--correct "<code>: <words>"] [--by <who>]` | the open acceptance: accepted, or the correction — which the story then carries |
| `reopen <story>` | a delivered story taken back for its answered correction |
| `confirm-owned <story>` | the person's word that the story or answer a stage changed is as they want it |
| `backlog supersede <story> [--for <story>]` · `backlog prove <story>` | a story taken out of the backlog · adopted: the code has it |

## Do

1. **List what is waiting.** Run `bash .agents/factory/factory.sh decisions` (add `--story <id>` for
   one story, `--format md` in a session; `python3 .agents/factory/factory-cli.py --list-decisions` where there is no runner copy). It prints one row per record — id, state, story and
   stage, when it was asked, the question — open ones first. Show it as it is — do not retell it as a
   table of your own, do not drop its lines, do not add after its *Next*. Where the
   gate is not installed, read the directory yourself and say that you did.
2. **Explain one from its files, not from memory.** Read the record: the question, the options,
   the evidence the stage cited, its recommendation. Read the story it names and the stage file
   that asked (`.dca-factory/runs/<story>/<stage file>`, ending in `## needs-human`). Say what is asked, why
   the stage could not decide it, what each option costs, and what the stage recommended —
   **marked as the stage's recommendation**, never blended into your own reading. Where the record
   cites a file and line, read it before you repeat the claim.
3. **Discuss without touching the file.** The human may weigh the options, ask what a term means,
   reject the premise, want a third option, or defer. All of that changes nothing on disk. A
   question you cannot answer from the files is a question back to them, said as one.
4. **Take the answer only from the human.** An answer is an option key from the record, the
   human's own words beside it going into `--why`. It is not the recommendation because nobody objected, not the option you
   find best, not a default, and not silence. If what they said is incomplete — "b, but only for
   archived ones older than a year" is an answer *and* a constraint the story must carry — say
   what you would write and where the rest goes (the story, via the backlog skill). Words that fit one option clearly
   are that option, the words in `--why`; words that fit none are the answer itself — `answer <record> --own
   "<their words>"`, unchanged, never an option they did not name. An acceptance takes words only as `accept --correct`.
4a. **Measure the answering.** Explaining and answering a story's questions is part of what the story
   cost. When you start on a record, run `python3 .agents/factory/factory-cli.py --window-start decisions
   --story <its story>`; once its answer is written (or the human defers), `--window-end decisions
   --story <its story>`. The window claims nothing and starts nothing.
5. **Show the exact command before it runs.** Present the verb you are about to run — `factory.sh answer
   <record> <option> --why "<their words>" --by "<who>"` — and the record it answers. Run it when the
   human confirms **that command**; the verb writes `answer:`, `by:`, `at:` (now, UTC) and `rationale:`. An instruction explicit enough to leave nothing open ("write
   answer b, by me, rationale: archived is history") is the confirmation; do not ask again once it
   is given. Ordinary discussion — "b sounds right" in the middle of weighing — is not.
5a. **An answer that changes a test goes back to the test stage.** Where the chosen option changes what
   a test expects or drops an assertion — whichever stage asked — add `applies: test` to the block. The
   story then resumes at the test stage, whose red check accepts an expectation changed on a decision;
   resumed at the stage that asked, the changed test no longer matches its red proof and the build gate
   refuses it round after round — `--applies test` on the verb. An answer that changes only production code needs
   no `--applies`. A task has no test stage: never `--applies test` for one — its build is where a test may change
   (`--applies build`), and nothing sends a task to test.

5d. **A run's question: did its sources show it?** Write `seen_at_writing: yes|no` into the record on the same
   confirmation, naming the source for a `yes` — lessons count a `yes` as a miss of the story's review.
5b. **An answer that sets the story's status is set by its verb too.** Where the chosen option is to set the story
   `superseded` or `adopted`, run `factory.sh backlog supersede <story>` (`--for <story>` where another carries its
   intent) or `factory.sh backlog prove <story>` in the same breath, on the same confirmation — show it beside the
   answer. Never edit the `status:` line. The status is the person's, never a stage's: left
   for a stage, the story would run its plan again for nothing. A superseded story runs no further; the runner
   removes its worktree when it next starts, and nothing of it reaches the main line.
5c. **An answer that changes the story's scenarios is written into the story too.** Where the chosen option moves a
   scenario out of the story, drops one, rewords one or a rule, or marks another scenario the happy path, write that
   change into its `story.md` in the same breath, on the same confirmation — show the changed lines beside the block,
   as for 5b. The story is the person's file; a stage that finds it out of line with an answer can only ask again,
   so the answer and the story move together. A scenario that moves to another story goes there through the backlog
   skill, on the same confirmation. Not while a stage of the story runs (`/factory-status` shows it): then write the
   answer alone and say that the story change waits until the stage has stopped.
6. **`--by` is the person.** Ask whose decision it is if it is not obvious from the session; the git `user.name`
   (the verb's default) is a suggestion to confirm, not an answer. The verb stamps `at:` itself. You are not the
   decider and your name goes nowhere in the record.
7. **Never overwrite an answer.** The verb refuses an answered record (`refused: <record> is answered already`);
   say so, show the answer, and stop. A change of mind is a new question — say that the stage would have to ask
   again, and why the old answer stays as history. A draft (an `## Answer` without `by:` or `at:`, written by hand
   before the verbs) is the person's to complete in the file.
8. **Say what happens next, and do not do it.** After writing: name the stage that applies the answer
   (the earlier of the stage that asked and `applies:`) and how the
   story continues — a worker that is running (a listening session, or the person's runner) picks
   it up by itself; otherwise `/factory-run <story>` resumes it at that stage. Answering a question is not taking over the story; the worker that asked
   applies the answer, and the gate stamps the record applied when it has. If the human wants to
   go on interactively in *this* session, they say so — then it is a hand-over, named as one.

## A structural question

Three questions no stage answers itself, and a plan that meets one writes a record for it like any
other: the behaviour needs a **bounded context** the designed map does not have; it needs a
**relationship between two contexts** that does not exist yet; its actor needs a **surface** — a
page, an endpoint, a consumer — the context does not have, and with it a decision about who may use
it. Explaining one takes more than the record:

1. **Try the map there is first.** Read the designed map (`domain:` in the stack profile,
   `product/domain.md` by default) and the one generated from the code. A new context is the
   expensive answer, and most questions do not need it: the behaviour may belong to a context that
   already owns the language, or be a second use case in one. Say why the existing contexts do
   *not* fit — a different lifecycle, a different language for the same word, a different team, an
   invariant that cannot span the boundary. "It feels separate" is not a reason.
2. **Name the subdomain type** a new context would have — core, supporting or generic — because it
   decides how much pattern the context earns, and **the relationship** in the project's own
   vocabulary, with a direction and a reason, and who owns the contract.
3. **For a surface, separate what it is from who may use it.** The second is an authorisation
   decision; say where its check belongs by the project's own rule. A guard nobody decided is a
   guard no test holds.
4. **"Not now" is an answer too**, recorded like any other: the behaviour waits, the story is
   dropped, or a smaller piece fits the map as it stands.

Once the human has answered and the verb has written it, bring the description in line **in the
same step** — this is the one place you write beyond the record: the designed map through the
skill the profile names as `carrier.domain:` (the context-map skill, where installed; by hand in its
format otherwise) — a new context with its glossary file, `product/spec/<context>/glossary.md`, through the
glossary skill, never words in the map —, a new surface in the product description's `## Surfaces`. A decision that is not
on the map is one the next plan cannot read: the plan gate checks the story's context against the
designed map first. Where the answer still waits on the domain contact, the map stays as it is —
say so, so it reads as a state and not as an oversight. Then say what changes for the story; the
story itself is `/factory-backlog`'s.

## An acceptance

A record with `kind: acceptance` was written by the document gate, not by a stage: every gate
passed and the profile's `acceptance:` asks a human to look before the story counts as delivered.
The record lists the criteria with their tests and how to start the application (`run:`). A human
accepts — no role is checked; the answer is theirs, on their confirmation, as always.

Show what holds before and after the story beside the record: `python3 .agents/factory/factory-cli.py --spec-delta <story>` —
per criterion its verb (added, changed, removed with the plan's reason, moved between features) and its lines before
and after, a new feature named. Show it as it prints; a person accepts what the spec will say, not only the story.

- **Accepted** — `factory.sh accept <story>`. The document gate then delivers the story in its next run,
  which starts there by itself — `/factory-run <story>` in a session, or the person's `factory.sh run
  --story <story>` in a shell; no stage runs again. Start neither from here: answering is not running
  the story (step 8). The story's commit follows — the code, the tests and `.dca-factory/runs/<story>/`.
- **A correction** — what the human wants different, in their words: `factory.sh accept <story> --correct
  "<code>: <their words>"`, which answers `correction: <code>: <their words>` and writes `- answered: correction —
  … (<record id>)` under the story's `## Assumptions`. The code says why, one of `structural`, `behavioural`, `domain-concept`, `domain-boundary`,
  `domain-invariant`, `domain-term`, `assumption` (a rule the code decided that neither the story nor an answer
  settled); propose the one their words point to and write it once they confirm it — never choose it alone. The
  status counts corrections by code; the bench reads them. Then bring it into **the same story** through the backlog
  skill's rules: changed or new criteria, and under `## Changed expectations` what the story had delivered that no
  longer holds — the `answered:` line the verb wrote stays. The story then runs
  again from plan — the schedule sees it changed — in its own `.dca-factory/runs/<story>/`, holding the checkout
  until it is accepted.
- **Before a story was accepted, every answer is a correction**, a changed criterion included; the
  rounds counter bounds how often. **After it was accepted**, adding what the story left unsaid is a
  correction; changing or taking back a criterion is a **new wish** — a new story through
  `/factory-backlog` with `## Changed expectations`. Say which it is and let the human decide; the
  gate refuses to reopen a story for a changed criterion after an acceptance.
- **A story already delivered** — the human looked after delivery: write a record for it yourself
  (`<story>-accept-<n>`, `kind: acceptance`, `stage: document`, `digest:` of the story now, no `## Answer`),
  answer it with `factory.sh accept <story> --correct "<code>: <words>"`, write the criteria into the story as
  above, then take it back with `factory.sh reopen <story>`. It refuses without an answered correction the story
  cites.

**Speak in skills.** You run the commands; the person gets the result and, for a next step, the
skill that does it (`/factory-status`, `/factory-decisions`, `/factory-run <story>`,
`/factory-backlog`) — never a shell command to type, unless the person asks how to do something
without a session. You may run `factory.sh` for everything that starts no tool — `setup`,
`backlog`, `status`, `decisions`, the verbs, `update`, `verify`, `check` — but never `run`: it starts a tool
process per stage (`claude -p` and the like) on top of this session, and the runner refuses it
inside one anyway.

## A lesson

A record with `kind: lesson` lies among the project's own records (`product/decisions/lesson-…`): the factory counted
the same deviation in several stories and asks where its correction belongs. No story waits for it. Explain it from
its `## Evidence`; the answer is a place, `not now` or `never`, the person's as always. A place is written by **the
skill that owns it** — the description skill for the description, the glossary skill for the glossary, the method's
skills for a project rule or node, `/factory-setup` for a profile check, `/factory-backlog` for a criterion — run with
the lesson's evidence; you write none of it yourself. Then `factory.sh answer <record> <place> --why "written:
<file>"`, so the record links what was written. The table of places and owners, and what goes up to the maintainers:
`reference/lessons.md`, beside this file.

## Findings without a class

`/factory-decisions findings classify` (also the request `classify-findings`): give every findings row from before
contract 39 its class once — the stories' `findings.md` and `product/findings/`. How, and what the factory checks
afterwards: `reference/classify-findings.md`, beside this file.

## Run for a request

When the factory runs you for a person's request — the prompt says *request `<id>` … you run headless* — follow
`factory-run/reference/requests.md`, *Run headless*. The request is the explicit confirmation of step 5: run the
verb it names without showing it first, `--by` the request's person, the request's words as `--why` where it gives
an option and words; words without an option are step 4's — the option they clearly name, else `--own` with them. Answer only the record the request names — a record of the project's own
(`product/decisions/`, no `story:`) like a story's. An acceptance correction without a reason code takes the one the
words point to where exactly one fits; else ask the code as a record beside the story, the seven codes as its
options. The structural follow-ups and the correction's way into the story are the same as on a person's say-so.

**Pictures and files** a record shows or a person hands over: `reference/pictures.md`, beside this file.

## Do not

- Do not answer from a recommendation, a timeout, a majority of options or your own judgement. The whole
  record exists so that a suggestion cannot be mistaken for a decision.
- Do not write a record's `## Answer` or a story's `status:` with the editor — the verbs write them, commit them
  and land the event a scan would otherwise have to find.
- Do not edit anything else — not the plan, not the code — apart from the project description after a structural
  answer, and the story's criteria after an acceptance correction or an answer that changes its scenarios (5c). The stage that asked propagates the
  answer; two writers on one plan is how an answer gets applied twice.
- Do not invent a record. A question that reached you as a sentence and has no file is the asking
  stage's omission; the next gate refuses it, and the fix is that stage writing the record. The one
  record you write is a human's acceptance correction for a story already delivered (above).
- Do not confirm a stage's change for the human. A story the schedule shows stopped because "the story or
  an answer changed under a stage" waits for the human to look at what changed (the story's `git diff`, the
  record); only on their word run `factory.sh confirm-owned <story>`.
- Do not summarise several records into one answer. Each is answered on its own, even when the
  same word settles them all.

## Example

A record listed, explained, answered through the verb: `reference/example.md`, beside this file.
