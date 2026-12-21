---
date: 2026-09-22
author: esbailey
corrects: []
---

### C-31 · A warning written into a plan, and the trap committed two lines below it

The per-channel calibration plan's bench-script task carries an explicit
warning: `measure_dc` reads through `Scope.capture`, which has already applied
the channel's correction, so computing a new **gain** from that reading without
backing the stored one out multiplies the old correction into the new one. The
gain branch does exactly that, correctly.

Two lines above the warning, the `--zero` **offset** branch computed
`-reported` and backed nothing out.

With stored correction `(g0, o0)` and a grounded channel's fixed physical
reading `e`, the channel reports `g0·e + o0`. The offset that zeroes it is
`-g0·e = o0 - reported`. Printing `-reported` is right only when `o0` is zero,
and both of this device's channels carry non-zero offsets. Worse, it fails the
"run, paste, run again" convergence test the same plan prescribes for the gain
path: run 2 recovers the original `o0`, so it oscillates between two wrong
values and never settles.

This is C-28's reciprocal trap — `counts_per_volt` scaling as `1/k` where the
volts-valued constants scale as `k` — reproduced the same day C-28 was written
up, by the same process, in a different branch of the same script.

**What it says about warnings.** Writing the trap down in prose did not prevent
committing it eight lines later. The warning was attached to the branch that got
it right, and nothing carried it to the branch that did not. A rule stated once,
next to the code that already obeys it, does not generalise on its own. *Two
branches doing the same kind of arithmetic need the same check applied to each,
not a note above one of them.*

It was caught by a reviewer working the algebra from the constants rather than
reading the prose — which is the only method that would have caught it, since
the prose was correct and the code beneath it was not.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit d6972ec2a569). Body unchanged.*
