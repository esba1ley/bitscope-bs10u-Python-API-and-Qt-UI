---
date: 2026-09-21
author: esbailey
corrects: []
---

### C-22 · A 26 % scale error diagnosed from a browned-out board

Channel A showed a 5 V logic high reading 3.89 V. That is the exact signature
of a correct zero with a wrong scale — `zero_volt_counts` is measured and solid
while `counts_per_volt` is provisional — so it was reported as preliminary
evidence that the BS10's analog scale differs from the BS05's by 26 %, far more
than the ~1 % the constants' notes imply.

It was a wiring fault. The 3.3 V rail had been jumpered to ground, and since
both boards already share ground through the host's USB, that was a dead short
across the Arduino's LDO. The supply sagged, and with it the logic high. Rewired,
the same channel read 4.94 V and the provisional constants were vindicated.

The inference was mechanically correct and the conclusion was wrong, because it
rested on an unexamined assumption — that the *source* was behaving. The
correct reading of the evidence was available at the time and was ignored: the
**other** channel was flat, which is not a scale error at all. One channel
anomalous is a device question; two channels anomalous at once is a wiring
question. Check the thing you are measuring *with* before concluding anything
about the thing you are measuring.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit a305a2036539). Body unchanged.*
