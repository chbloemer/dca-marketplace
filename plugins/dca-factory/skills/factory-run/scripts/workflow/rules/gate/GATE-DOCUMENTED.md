---
id: GATE-DOCUMENTED
title: Every document claim is checkable against the code
part: check
reports:
- documented
pass: every path resolves and every line names its source
fail: a document path does not resolve, a document entry or a glossary row names no verification, or the stage asks a person (`needs_human:`)
---

# GATE-DOCUMENTED

**When:** the document gate runs

**Why:** a document claim is checkable against the code
