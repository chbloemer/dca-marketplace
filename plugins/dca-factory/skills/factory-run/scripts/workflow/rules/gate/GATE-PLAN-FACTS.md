---
id: GATE-PLAN-FACTS
title: The plan holds the facts the project's files state
part: check
stages:
- plan
reports:
- plan-facts
pass: every fact line the skeleton rendered stands in `## Context`, and every changed element carries the suffix declared for its kind
fail: a fact line the skeleton rendered is gone from `## Context`, or a `## Changes` element lacks the suffix the method declares for its kind
---

# GATE-PLAN-FACTS

**When:** the plan gate runs, for a plan that came about under contract 47 or later

**Why:** a fact the project's files state — the suffix per kind of element (`dca.profile.yaml`), the refusal style of
the story's context (`product/tech.md`), the bare types the rule suite refuses (the rule selection the profile's
`experimentalRules:` points at) — is computed, not told: the skeleton renders it into `## Context` and this check
holds it, so a plan the build would have to rename or re-type does not pass
