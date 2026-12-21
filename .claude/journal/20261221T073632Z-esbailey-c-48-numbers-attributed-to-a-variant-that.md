---
date: 2026-12-21
author: esbailey
corrects: []
---

### C-48 · Numbers attributed to a variant that did not ship, and a baseline that depended on history

**What happened.** Two errors:
- **Numbers moved with the wrong design.** The dual warm-up was measured as
  a hand-built variant with `TraceIntro` 0. Finding `TraceIntro` 0 slow, the
  shipped warm-up became 32 + 32, but the docs kept the first variant's
  swap counts and timings as if they described it. One user page, never
  re-read, still described the warm-up before that.
- **A baseline was read as a property of the mode.** Re-measuring showed the
  no-warm-up swap rate depends on the previous capture's timeout: 0 of 20
  or 20 of 20 for the same mode. Three earlier "rates" disagreed for that
  reason. The mixed bench test entered from a non-swapping history, so it
  had no power.

**How it surfaced.** A fresh reviewer, given the code but not the author's
conclusions, traced each number to its evidence file. Re-measuring the
shipped warm-up then produced a baseline that contradicted the record.

**The fix.** Each number now names its variant and its history. The shipped
warm-up has its own evidence. The entry tests use a history that swaps, and
fail with the warm-up disabled.

**The reusable part.**
- When a design changes after a measurement, re-measure what ships, or
  label the number with what it measured.
- When a rate varies between runs, look for a hidden condition before
  averaging.
- For a test of a workaround, check that it fails without the workaround.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 760d79c0d04f). Body unchanged.*
