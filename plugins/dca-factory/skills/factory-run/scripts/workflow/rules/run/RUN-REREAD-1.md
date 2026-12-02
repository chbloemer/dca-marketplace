---
id: RUN-REREAD-1
title: A released story whose review is stale is read again by the fresh readers
part: decision
stages:
- plan
wait: the plan gate refused the story for its review alone, made on an earlier text of the story or of a source it cites — the runner asks the readers to read it again (a `reread` request, journaled with the digest its review must name) and the run ends with exit 3; the factory works the request before the story runs again
fail: the readers read this text already and the review is still stale — the run stops for a person (exit 1)
goes.wait: stop
goes.fail: stop
---

# RUN-REREAD-1

**When:** the plan gate refuses a story released under the review's contract, and its only failing check is a review
made on an earlier text — the story changed after it (an answered decision moved a scenario out), or a source it cites
by a line has grown around the cited word

**Why:** a stale review is the readers' to read again, never a person's hand work (WP-243 #50, dcf 2026-12-01): the
person's release stands while the readers find nothing open; what they leave open is a question, and the story goes
back to draft beside its record until the person answers and releases it again. Once per text: readers that leave the
same text stale twice need a person, not a third request
