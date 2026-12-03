# product-discovery — rule index

Generated from the skill's rule ids (SKILL.md) — never edit it: change the skill and generate it again.

applies_to: every part of a change (the skill names none)

One line per rule, `<id> | <the rule>`; a checklist's row keeps its cells. Cite a rule as `rule:<id>`. Read the skill's file a section is headed with only to understand one of its rules.

## SKILL.md

product-discovery/problem-without-solution | Problem — one paragraph in the words of those who have it, no solution, naming what it costs and whom. Not "users cannot export" but "the team rebuilds the monthly report by hand, four hours each month".
product-discovery/claim-cites-source | Users and evidence — who has it, what shows it (interview passage, ticket, support count, page). Each claim cites its source; one without is listed as an assumption, never a finding.
product-discovery/two-options | Options — ≥ 2, doing nothing included. Each: what changes for the user, rough cost, main risk (value, usability, feasibility, viability). Do not rank by preference; say what would decide.
product-discovery/outcome-is-a-recorded-fact | Outcome — per option worth pursuing, the business event the system records when the problem is solved for someone, not features shipped: the fact at the end of the flow, not an event at its start (intent). A target ("4 hours → 10 minutes a month") only where the person can measure it; else open.
product-discovery/unverified-said | Report what could not be verified: a page that would not open, numbers differing between sources.
product-discovery/anonymised-excerpt | Hand-over documents (interviews, tickets, exports) come by path, pasted text, or a folder of originals kept out of version control. Ask once per document: whole or excerpt? Default excerpt: only cited passages, names and identifying details removed. The original stays put; the report names who holds it, never a local path.
product-discovery/no-solution-first | Work backwards from a solution to a problem that fits it.
product-discovery/assumption-not-evidence | Present an assumption as evidence, or one interview as a pattern.
product-discovery/no-invented-target | Invent a metric or target the person cannot observe.
product-discovery/no-original-committed | Commit an original interview, or a name from it, without the person's explicit yes.
