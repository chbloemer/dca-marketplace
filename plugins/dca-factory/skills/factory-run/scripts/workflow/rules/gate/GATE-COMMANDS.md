---
id: GATE-COMMANDS
title: The architecture and format commands pass
part: check
reports:
- architecture
- format
pass: the command exits 0
fail: the command fails — its output is quoted
skip: the profile declares no such command
---

# GATE-COMMANDS

**When:** a gate runs whose stage names profile commands (build, tidy, integrate: architecture and format; document: architecture)

**Why:** the architecture suite and the formatter hold every change. A refused `architecture` names the rules of the
failing cases in the test reports its run wrote (`dca_tac_025`, `DCA-ADV-001` → `DCA-TAC-025`, `DCA-ADV-001`), so a
refusal counts by the rule that refused; linters run under `lint:` (`GATE-LINT`), never chained into it
