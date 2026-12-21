---
date: 2026-12-21
author: esbailey
corrects: []
---

### C-49 · A calibration that measured the wrong point, on a cluttered bench

**What happened.** Two errors in the 2026-12-21 meter calibration:
- **The meter was on the Arduino side of the 1 kΩ.** It read 3.286 V; the
  BitScope's pin was at 3.284 V. A 0.06 % error, written into the units
  file.
- **The first anchor ran with the logic and UART benches still wired.** Only
  the analog inputs had been changed. It gave k = 0.99813; the bare header
  gave 0.99356. The 0.45 % gap first looked like the instrument drifting
  over an hour.

**How it surfaced.**
- The first, because the bench owner checked their own probe placement.
- The second, because a re-run in a supposedly identical state read 13 mV
  high. A repeatability log ruled out drift on the minute scale. The bench
  owner then pointed out what had been removed between the runs.

**The fix.** The units file was reset and every step redone on a bare
header, with the meter at the channel pin.

**The reusable part.**
- **Measure a reference where the instrument sees it**, after any series
  element.
- **Calibrate with nothing else connected.** "The rest can stay" was my
  instruction, and it was wrong for an analog calibration.
- **When an instrument disagrees with itself, list what changed on the
  bench before suspecting drift.**

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 13e9f4a59acf). Body unchanged.*
