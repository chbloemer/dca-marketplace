---
id: RUN-BACK-1
title: A test that cannot pass for its own code goes where the stage table routes it
part: decision
stages:
- build
fail: a test cannot pass for its own code — the build stage names the class (`back: test-defect`), a round is spent and the run goes where the stage table routes the class for the story's kind
goes.fail: test-defect
---

# RUN-BACK-1

**When:** the build stage writes `back: test-defect`

**Why:** a test that cannot pass for its own code goes to the stage that may repair it, without a person
