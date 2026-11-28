---
id: GATE-ONE-WRITER
title: The main line has one writer
part: decision
stages:
- commit
reports:
- main-line
pass: no other writer holds the main line's lock — the commit lands
fail: another writer (integrate, between its merge and its landing) held the main line's lock for the whole wait; the refusal names it
---

# GATE-ONE-WRITER

**When:** the commit hook runs (`--staged`), after the checks passed

**Why:** a commit that lands between integrate's merge and its landing moves the main line under a story held to the gate; every writer of the main line — the factory's commits and a person's — holds the one lock integrate takes
