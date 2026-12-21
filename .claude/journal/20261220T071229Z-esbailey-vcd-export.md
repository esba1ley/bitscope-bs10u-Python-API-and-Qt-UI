---
date: 2026-12-19
author: esbailey
corrects: []
---

## 2026-12-19 — VCD export

**Built test-first from the approved design**, with one refinement found
while working out the details. The time unit must be no larger than *half*
the shortest sample interval. At a whole interval, unit 1's slightly fast
clock (0.99993 µs at 1 MSa/s) would put two samples on one timestamp within
about 7000 samples, and an edge would vanish without any sign. A test pins
it.

The writer is checked by a reader written separately from the format, not by
reusing the writer's own logic. Every sample of every pin round-trips for
uniform, LogicShot and untriggered traces. On the bench, a real Uno burst
went to VCD, was read back, rebuilt and decoded, and gave the 64 bytes
sent.

**Open:** opening the files in PulseView and `sigrok-cli`. sigrok's macOS
downloads crash on the bench host, and the bench owner will build PulseView
from source as a separate project. Until then the sigrok command lines in
`docs/using.rst` are labelled untried.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 4b3079e0c99d). Body unchanged.*
