---
id: GATE-ROUND-SCOPE
title: A round is counted against what the verdict named
part: check
reports:
- round-scope
note: the files the build changed in a round, within and beyond the files of the blocking defects the judge's verdict named
skip: no round — the judge's last verdict passed, or there is none; the verdict names no blocking defect's file; the stage's changes were not observed
---

# GATE-ROUND-SCOPE

**When:** the build gate runs while the judge's last verdict sent the story back

**Why:** a round asked to fix what the verdict named may reach beyond it, and nothing counted how often

The gate compares the files the build changed with the files of the blocking defects the verdict confirmed, by file
name, and names those beyond. It never refuses and costs no round: a fix may need the file beside the one named. The
count decides whether more than a note is due.
