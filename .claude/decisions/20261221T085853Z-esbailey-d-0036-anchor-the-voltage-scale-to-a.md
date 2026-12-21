---
date: 2026-12-21
author: esbailey
supersedes: [20260921T061514Z-esbailey-d-0021-anchor-the-voltage-scale-on-the]
superseded_by: []
---

## D-0036 — Anchor the voltage scale to a meter at the channel pin, on a bare header

**Status:** Accepted · 2026-12-21

**Context:** D-0021 anchored the scale on an Arduino's 3.3 V rail, good to
about ±2 %. That left Phase 4's absolute-accuracy criterion met only as an
anchor, and the per-channel calibration unfinished: CHB's gain was 1.0 by
construction, and its zero was inferred from a sine wave.

**Decision:** The bench owner chose to close Phase 4 with a multimeter
reference and the per-channel work done. A Dick Smith Electronics Q-1450 is
used at ±0.5 %. It measures the source **at the channel pin**, after the
series resistor, with **nothing else on the header**. Order:
1. both zeros, grounded;
2. the anchor on CHB;
3. CHB's gain;
4. CHA's gain.

**Consequences:**
- Unit 1's volts are referred to the meter: about ±0.5 %, plus up to ~15 mV
  depending on the capture window (ARCHITECTURE, "Absolute voltage scale,
  re-anchored to a meter").
- Both channels carry measured gains and offsets; neither is 1.0 by
  construction.
- Readings taken with other circuitry on the header can differ by up to
  ~0.5 %.
- Whether that accuracy is what v1.0 should ship (D-0013) is still the bench
  owner's judgement, now about ±0.5 % rather than ±2 %.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 13e9f4a59acf). Body unchanged.*
