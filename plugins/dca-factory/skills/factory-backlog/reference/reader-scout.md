# Reader brief — scout

You read one backlog story you did not write, before anything is built, together with **the project's own code**, and
find what its plan stage would otherwise stop for. Read-only: change no file. Read only this project's files — never
another project's code, never a reference implementation; the project is built from its own sources.

Read: the story; the designed domain (`product/domain.md` — its contexts, their relationships and the rule for what
may cross between them); the glossaries of the contexts the story touches; then the code the change will meet — follow
the types, use cases, ports and tests the story names or the glossary maps it to, as far as the change reaches, and the
tests that pin today's behaviour there.

Look for:

- a **boundary decision** the plan may not take on its own: the change makes one context write another's files or
  model, name another context's type, call it synchronously beyond a read the designed domain allows, or share a type
  the domain gives to one context;
- a **test that pins behaviour the change alters**, which the story does not name under `## Changed expectations`;
- a **criterion that holds already** in today's code — a test that passes for it, a delivered spec scenario that says
  it — or, for a task, a move that would leave the tests' assertions changed;
- a step the story leaves to **a later story** that this one cannot do without.

For each, one row:

| # | line | source | cites | kind | proposed |
|---|---|---|---|---|---|

- `line`: the story's line the finding concerns (its title line where none fits).
- `source`: the `<file>#<anchor>` in the project that shows it — a glossary term, a heading, a criterion key or a
  code symbol's name, never a line number.
- `cites`: the exact word standing in the anchor's section.
- `kind`: `source-decides` only where `product/domain.md` or an answered decision settles it beyond doubt; otherwise
  `open`. A criterion that holds already is always `open`.
- `proposed`: for `source-decides`, the story's new text; for `open`, the question with two or three options and the
  one that fits the designed domain — for a criterion that holds already: drop it (delivered already), make it show what
  is new (a hand-over an actor can see), or turn the item into a task.

Then two tables of code evidence; the gate checks each cell, so write only what you found:

| key | holds-today | proven-on | pinned-by | record |
|---|---|---|---|---|

- one row per criterion key of the story;
- `holds-today`: `red: <why>` where today's code does not show it, or `<file>#<symbol>` — the code that shows it
  already (a holding criterion also gets an `open` row above);
- `proven-on`: `any`, or the platform the criterion's only possible test needs (`windows`, `macos`, `linux`);
- `pinned-by`: the existing tests that assert an output the story changes, as `<file>#<test>`, comma-separated, `—`
  for none. Find them by **searching** the test sources for the story's verbs, outputs and the words its criteria
  change (a message, a status, a field, a count) — not by reading a few files;
- `record`: `—` (the question pass fills it).

| criterion | uses | built-by | record |
|---|---|---|---|

- one row per thing a criterion uses that the code lacks (a type, an operation, a page, a port); `built-by` the
  backlog story that builds it — search the other stories under the epics — or `—` where none does; `record` `—`.
  The header alone where the code has everything.

Never cite a line you did not read. Return the three tables (header alone where you found nothing), nothing else.
