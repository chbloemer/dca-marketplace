---
id: GATE-FIX-CAUSE
title: A fix names its cause
part: check
reports:
- fix-cause
pass: the build hand-over's block names a cause (`causes:`) for the round's fixes
fail: the judge sent the story back with blocking defects and the build hand-over names no cause
skip: no round — the judge's last verdict passed, or there is none, or it names no blocking defect; the profile's contract is older than 42
---

# GATE-FIX-CAUSE

**When:** the build gate runs while the judge's last verdict sent the story back

**Why:** a fix that cannot say why the failure could happen hides its cause, and the same failure comes back elsewhere

That `causes:` names one is the gate's to check; whether it names the cause and the change fixes it there is the
judge's (a symptom fix is a `major`, `Type` symptom-fix).
