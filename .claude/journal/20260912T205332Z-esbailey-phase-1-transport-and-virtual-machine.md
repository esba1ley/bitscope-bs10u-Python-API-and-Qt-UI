---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Phase 1: transport and virtual machine

Delivered `bitscope/{errors,registers,transport,vm}.py` with 344 protocol tests
and 8 hardware tests, lint and format clean. The register table was generated
programmatically from upstream rather than transcribed, so all 72 entries are
faithful by construction.

**What the design got right.** Splitting `Link` (raw bytes) from `Transport`
(echo discipline and framing) made the whole protocol testable with no
instrument. `FakeLink` replays recorded transcripts *preserving their original
chunk boundaries*, which is the detail that matters: fragmentation is what
provoked C-5, so a fake that returned whole responses would have tested nothing.

**What the bench falsified.** `!` does not clear the register file (C-8). That
invalidated a docstring, an opcode-table row, a test and the hardware fixture's
teardown.

**A plan correction.** Phase 1's second exit criterion -- "encoder output matches
the Phase 0 transcript byte-for-byte" -- was only half satisfiable, because
Phase 0 recorded reads and no writes. The read path is verified against the
recorded bytes; the write path needed a hardware round-trip instead. Worth
noting for later phases: an exit criterion written before the evidence exists can
quietly assume evidence that does not.

**UML.** A six-diagram UML 2.0 set now lives in `docs/uml/`, rendered by
PlantUML with a pinned Graphviz (C-11).

### Commits

`712c064`, `3b2de2d` Phase 0 · Phase 1 implementation and diagrams

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 71a096e2583c). Body unchanged.*
