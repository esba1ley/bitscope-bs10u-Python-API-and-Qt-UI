---
date: 2026-12-21
author: esbailey
corrects: []
---

## 2026-12-21 — Phase 4 closed against a meter

The bench owner asked what completing Phase 4 would take. The answer had
three parts:
- its exit criteria were already met, and its PARTIAL label was stale;
- the per-channel spec's own bench work had never been done: CHB's gain was
  1.0 by construction, its zero inferred from a sine;
- whether ±2 % was enough was the bench owner's call.

The bench owner chose a multimeter (Dick Smith Electronics Q-1450, ±0.5 %)
and the per-channel work. The session followed `docs/calibration.rst`'s
bring-up steps 4–6.

**Results:**
- The rail anchor was **0.64 % off**, larger than the meter's ±0.5 %, so a
  real correction, though inside the rail's ±2 %.
- Both channels now read within −4 to +14 mV of the meter across four
  windows.
- Both gains and both offsets are measured.

**Two mistakes, caught mid-session** (C-49):
- The meter first read the source on the Arduino side of the 1 kΩ.
- The first anchor ran with the logic and UART benches still attached, and
  came out 0.45 % different from the bare-header one.

The units file was reset to `develop`'s version and every step redone on a
bare header, so nothing from the mistaken runs survives, not even as
history.

**What the session showed about the model:**
- Corrections only partly reach the readings: each one moves the selected
  window, and the reading partly follows it. CHA's zero would not converge.
- Grounded readings move ~10 mV across windows.

That's the shared-map approximation Phase 4 measured (slopes 1.1 % apart)
showing up as a ~10–15 mV floor. Fixing it would need a model change, which
is recorded in PLAN as not done.

The hardware tier's calibration tests pass with the units file. The loopback
tests need GEN back on CHA, and were run once the bench was rewired.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 13e9f4a59acf). Body unchanged.*
