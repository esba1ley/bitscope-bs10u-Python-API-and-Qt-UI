---
date: 2026-09-21
author: esbailey
corrects: []
---

## 2026-09-21 — Per-channel calibration, executed by subagents

**The change.** Each analog channel now carries its own gain and offset instead
of sharing one calibration fitted on channel B. Detail in ARCHITECTURE,
"Per-channel calibration"; the shape and the rejected alternative are D-0022.
Verified on the instrument with both inputs grounded: the channels agree to
7.8 mV.

**Executed as nine planned tasks, seven of them by subagents** — one implementer
per task, a spec-and-quality review after each, a scoped re-review after every
fix. Two tasks needed a fix round. The process is worth recording because of
what it caught and where the defects came from.

**Every finding traced to the plan, not to an implementer.** All seven
implementations were faithful to their briefs. What the reviews found was that
several briefs were wrong:

- Six test docstrings that would trip `D205`/`D209`, swept once the first
  implementer hit one rather than three times over.
- A test whose docstring claimed to verify a dual capture and never called
  `capture()`, leaving the task's entire mechanism uncovered — C-25's shape, in
  a plan written the day after C-25 was recorded.
- A default trigger level silently corrected twice, because two tasks the
  pre-flight scan called "disjoint regions" shared local variables.
- An offset formula that oscillated forever between two wrong values (C-31).

**Two gaps in how the pre-flight scan was run**, both now written into the
ledger format: it checked which *functions* each task edits but never which
*variables* each reads, which is how the double-correction slipped through; and
it never asked whether existing tests carry literal expectations that a
behaviour change invalidates, which broke five tests in one task and would have
broken more.

**A constraint declared binding and checked by nobody.** The plan's Global
Constraints require `make -C docs strict` to stay warning-free. Every
implementer dispatch asked for pytest and ruff; none asked for the docs build,
and every reviewer was told not to re-run what the implementer had run. Seven
tasks and eleven review seats later, a clean build failed on an unresolvable
cross-reference. It survived partly because an *incremental* Sphinx build
passes — only a clean one re-parses the changed file. *A constraint nobody is
told to check is not a constraint.*

**The best review of the run rejected a fix rather than a bug.** An implementer
correctly found the double-corrected trigger default and repaired it using the
requested window's midpoint. The reviewer reproduced the original bug from the
constants to the digit, then showed the repair was worse in one respect: on a
window the calibration pins, it could clamp the comparator to the converter
floor — a trigger that fires on noise or never while the capture times out
silently, which is the C-26 symptom, in the code whose own comment cites C-26.
Its alternative cannot clamp, by construction.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit d6972ec2a569). Body unchanged.*
