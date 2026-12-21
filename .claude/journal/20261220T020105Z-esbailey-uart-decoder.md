---
date: 2026-12-19
author: esbailey
corrects: []
---

## 2026-12-19 — UART decoder

**Designed for the bench owner's use:** short bursts of Arduino serial debug
output, decoded to bytes with timestamps. A pure function in
`bitscope/uart.py` (owner's choice over a `LogicTrace` method), written from
the protocol definition (D-0028). A builder check settled three points:
- the sketch holds TX high across its baud switch, so the trigger never sees
  a false edge;
- uploads are manual, because the Uno also carries `reference_clock`;
- the first edge needs a frame of idle, so a record starting mid-frame
  cannot produce a wrong byte without an error flag.

**Tolerance was measured, not assumed.** The design said ±5%. Ideal
waveforms showed 5.25% slow and 4.0% fast at 10 samples per bit. My
explanation for the gap, edge lateness, predicted that timing from the
edge's midpoint would widen the fast side. It didn't; it narrowed the slow
side. Reverted, and the measured figures pinned by a test.

**On the bench**, after the owner approved replacing `reference_clock` on
the Uno, the first burst decoded A..Z exactly. The design's recipe was wrong,
though: `timeout_s=1.0` exceeds the device's counter, which spans the wait
and the post-trigger record together (~0.41 s). The error message, improved
in the morning's review fixes, said exactly that. All eleven Uno tests then
passed: 9600--115200 in 8N1, 8E1 and 8N2 at the ends, all 256 values. The
static-pins logic test had assumed L4 open, so it learnt about the Uno on it.

**Phase 9 exit criterion 1 met.** Next: VCD export, and PulseView decoding
an exported file (criterion 2).

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 8bc6bd96eab7). Body unchanged.*
