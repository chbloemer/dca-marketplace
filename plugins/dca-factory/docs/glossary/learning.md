# Glossary — Bounded Context: learning

What repeats across the stories, counted and never guessed, and what a person decided about it — so nothing decided is
asked again, unless the place it was put did not hold it. Learning reads delivery's facts through delivery's `api`
(`api/learning.py`) and files a lesson in delivery's decision inbox through the same api — and a cleanup task, a draft
that closes the open findings of one class, in delivery's backlog; delivery knows no lesson.

Code: `dca_factory/learning/` — `domain/model/` flat (`lesson.py`, `cleanup.py`, `maintainer_issue.py`, `words.py`),
`application/` the use cases (show, write, write an issue, show and write the cleanup tasks), `application/shared/` the
output ports, `adapter/outgoing/delivery/` what
it reads and files through delivery's api, `adapter/outgoing/files/` the issue texts, `adapter/incoming/cli/`
`factory.sh lessons`.

### Signal (Signal) · Signal key (SignalKey)

**Definition:** One counted occurrence of a kind of deviation, with the story and the record, row or line it stands in.
Its key is what makes two signals the same: `<context>/<tag>` for a question, a finding's class on a hierarchy —
`<target>/<type>`, within it `<perspective>/<target>/<type>/<qualifier>`, within that `<perspective>/<rule id>` (`within`)
—, the refused check, the reason code, the answered assumption without its cited source, the flagged term. Lower case.

**Type:** Value Object

### Lesson kind (LessonKind) · Threshold (THRESHOLDS)

**Definition:** What repeats — question, finding, refusal, correction, assumption, term — and in how many stories it
must repeat before it is a pattern: three for a question, a finding and a refusal, two for the rest.

**Type:** Enum · Concept

### Candidate (Candidate)

**Definition:** A pattern at its threshold, drawn at the finest level that repeats: its evidence (one per story, a
finding's with its outcome), a contrast — the last story of the same target without it —, its places, the recommended
one first (a finding's by its target), and the lesson it was placed as before where it came back.

**Type:** Value Object

**Operations:**
- draw (`Signals.candidates`) — the candidates the signals make against what was decided;
- bound (`Signals.bounded`) — at most `lessons.open` written at a time, the most stories first.

### Lesson · Place (LessonPlace) · Owner (Owner)

**Definition:** A candidate asked of a person, filed in delivery's inbox as a lesson record. A place is where its
correction goes — the description, the instructions, a project rule, a profile check, a criterion, the glossary, the
maintainers' (factory, rule suite, knowledge) — and its owner the skill that writes it; the factory writes none itself.
`not-now` and `never` write nothing.

**Type:** Concept · Enum

### Decided (Decided) · Back after (lessons.backAfter)

**Definition:** What a person said about a candidate — the memory. `never` stops it for good; `not now` lets it back on
more evidence; a place lets it back only when its signal came back in `lessons.backAfter` stories more (default 3) —
the place did not hold it; an open record is not asked again.

**Type:** Value Object

### Issue text (MaintainerIssue)

**Definition:** A lesson answered with a place of the maintainers', as an anonymised text a person sends: the kind of
signal, how many stories, the factory's own words of its key, the pipeline's version — no project, no story, no file.

**Type:** Value Object

### Open finding (OpenFinding) · Cleanup candidate (CleanupCandidate) · Bound (cleanup.after, cleanup.open)

**Definition:** A finding row nobody closed yet, with its class, counted in its story's context. Where the open findings
of one class in one context — rows no standing task closes already — reach `cleanup.after` (default 10), they are a
cleanup candidate; at most `cleanup.open` (default 3) are drafted at a time, the most findings first.

**Type:** Value Object

**Operations:**
- draw (`OpenFindings.candidates`) — the candidates the open findings make against the cleanup tasks that stand;
- bound (`OpenFindings.bounded`) — at most `cleanup.open` drafts standing at a time.

### Cleanup task (CleanupTask) · Standing (Standing)

**Definition:** A candidate written as a draft `kind: task` under the `cleanup` epic, marked `cleans: <class>`: it closes
the rows and names what the code follows — the lesson placed for the class itself (never one of a coarser key), and the
project's instruction lines that fit the class's type: for duplication always the lines that say a thing lives once, for
another class where its lesson was answered `instructions`. Draft or released it stands and stops another for its class
and context; delivered or superseded it stops nothing. A draft whose rows' files overlap an earlier one not yet
delivered depends on the latest such one (`waits_for`), so two tasks on the same files never run side by side.

**Type:** Value Object · Enum
