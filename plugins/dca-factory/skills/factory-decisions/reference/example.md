# A decision answered — the whole exchange


```
$ bash .agents/factory/factory.sh decisions
US-3-01  open      US-3/plan  asked 2026-09-22T20:40:00Z  Does an archived entry count?
US-2-01  applied   US-2/plan  asked 2026-09-21T09:12:00Z  Which currency does the total carry?  → b by the-expert
decisions: 2 record(s), 1 waiting for an answer — in each story's folder (<story>/decisions/)
```

Explained: "US-3 (plan stage) asks whether archived entries count as 'the thing' the reader
sees. The plan cites the glossary, `docs/glossary.md:41`, where *archived* is a state, and the
story's criterion `shows-the-thing`, which does not say. Options: a — shown and marked; b —
hidden. The stage recommends b. Nothing is decided until you say."

Human: "b. Archived is history, not inventory. Write it as mine."

Shown, then run on that confirmation:

```
$ bash .agents/factory/factory.sh answer US-3-01 b --why "archived is history, not inventory." --by "<the human's name>"
answered: US-3-01 — b
committed: 4f1c2ab
```

"Written to `product/epics/<epic>/US-3/decisions/01.md`. The plan stage asked; a running worker picks it
up by itself, otherwise `/factory-run US-3` resumes it at the plan stage — it re-plans with the
answer, and the gate stamps the record applied."
