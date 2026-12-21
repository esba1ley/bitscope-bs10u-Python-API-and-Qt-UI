---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0005 — Hardware-in-the-loop tests are opt-in
**Status:** accepted · 2026-09-12

**Context.** Most of the risk in this project is in register semantics that can
only be confirmed against real hardware, but a suite that requires an instrument
is a suite nobody runs.

**Decision.** Two tiers under one pytest run: default tier uses a fake serial
transport that reproduces the echo contract; `-m hardware` selects tests needing a
BS10U on `/dev/cu.usbserial-*`.

**Consequences.** The transport seam must stay narrow enough to fake honestly — a
fake that does not echo would let a whole class of framing bugs through. The
internal waveform generator provides a known signal for calibration round trips
without external instruments.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 9f8b08a550dc). Body unchanged.*
