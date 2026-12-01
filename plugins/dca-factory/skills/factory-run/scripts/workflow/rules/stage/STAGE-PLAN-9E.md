---
id: STAGE-PLAN-9E
part: told
why: plans kept a concept with an identity, a lifecycle and a rule on every change as a value behind a store, story after story; the reviews took the code's marker as the answer and the aggregate was never made
origin: bb83e24e
held_by: none: whether a concept is an aggregate or recorded data is the plan's decision
stages:
- plan
section: Do
order: 15
---

# STAGE-PLAN-9E

9e. **What the story loads, changes and saves: its kind comes from the glossary.** For each such concept read its
   `Type` (an aggregate root, an entity, a value) in the context's glossary and plan its port by it — a repository for
   an aggregate root, a store for recorded data. A concept the glossary leaves open, or calls a value while the story
   changes its state over time, is asked before it is planned: does it keep one identity for its whole life, must a
   rule hold on every change, is it changed in a transaction of its own? Answered from the story and the glossary, the
   plan names the kind with its reason under `## Changes`; not answerable there, a decision record asks the person.
   Where it lies — one file, several, a row of a file — decides nothing. Never a store method that writes a whole
   state back, and never two ports that write the same concept.
