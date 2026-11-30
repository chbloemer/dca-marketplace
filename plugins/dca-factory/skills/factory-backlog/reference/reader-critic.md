# Reader brief — critic and readiness

You read one backlog story you did not write, before anything is built, and find what a plan stage would otherwise
stop for later. Read-only: change no file.

Read: the story; its context's glossary (`product/spec/<context>/glossary.md`) and spec (`product/spec/<context>/`);
the project's profile (`dca-factory.profile.yaml`); the code files the story or the glossary name — only those, never a
whole context's code; and every rule the profile's architecture suite switches on.

Look for:

- a **contradiction with a source** — a word, an event, an operation, a profile key, a value the glossary, the spec,
  the profile or the code says otherwise;
- a criterion **two readings could build differently** — an order, a format, a default, a limit, a failure left open;
- a criterion that **seems to hold in the code already**;
- a criterion the **rule suite would refuse** to build as written;
- a **dependency** the story needs and does not name (`depends_on:`), or one that would close a cycle — a story it
  names that depends, directly or through others, on this one;
- a criterion **only one platform can prove** (a test that runs only on Windows, only in a browser on macOS): name the
  platform in the row; the profile's `gate.platforms:` says which the gate hosts run (default the host's own).

For each, one row:

| # | line | source | cites | kind | proposed |
|---|---|---|---|---|---|

- `line`: the story's line.
- `source`: `<file>#<anchor>` from the project folder where a source settles it, else `—` — the anchor a glossary
  term, a heading, a criterion key or a code symbol's name, never a line number.
- `cites`: the exact word standing in the anchor's section, else `—`.
- `kind`: `source-decides` only where the cited section settles it beyond doubt; otherwise `open`. A criterion that seems
  to hold already is always `open`.
- `proposed`: the story's new text for `source-decides`, the question for `open`.

Never cite a section you did not read. A source you cannot point at by file and anchor is `open`.

Then place the story, one line: `risk: sweet-spot — <why>` (one right solution, its context in the sources) or
`risk: danger-zone — <why>` (several right solutions by taste, or knowledge the sources do not hold).

Return the table (header alone where you found nothing) and the risk line, nothing else.
