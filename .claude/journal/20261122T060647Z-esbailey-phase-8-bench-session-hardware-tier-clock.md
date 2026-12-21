---
date: 2026-11-21
author: esbailey
corrects: []
---

## 2026-11-21 — Phase 8 bench session: hardware tier, clock fixture validated

**Hardware tier, unit 1, both ways.** With CHA on the generator, CHB grounded
and the Uno attached on USB, `BITSCOPE_UNITS=bench/units.yaml ... --expect-absolute yes`
passed (65 passed, 2 skipped for `--both-grounded`). Without the units file,
two tests failed. Both predated Phase 8 and asserted unit 1's calibrated state
outright (C-43). With their expectations taken from the units file, both runs
passed. The Uno clone enumerates as `2341:0043` (ATmega16U2), not FTDI, so it
never collides with a BitScope in discovery.

**Merged the fixture branch** into the per-unit branch (bench owner's decision),
so Phase 8's evidence, tooling and documentation land together.

**Validating the clock fixture took three runs.**
- *First transfer:* lost when the Uno dropped off USB during rewiring. The
  script died with a traceback; it now reports and exits.
- *Second, ten minutes on `time.time()`:* implied a clock 55 ppm low, outside
  the stored ±25 ppm. The host clocks disagreed by 58 ppm, and the wall clock's
  residuals were 10× monotonic's. The evidence held no raw marks (C-44), so
  the cause could not be shown.
- *Third, thirty minutes:* the bench owner chose `time.monotonic()` as the
  reference. Five `sntp` queries either side bounded it, and the BitScope log
  was started with the transfer. The raw marks show NTP stepping `time.time()`
  ~12 ms at 6.5 minutes. Over the run, monotonic was −4.32 ppm against NTP.
  Unit 1's clock came out at **−1.3 ppm** from the stored value, inside a
  ~15 ppm budget, so the stored value stands. D-0033 records the method;
  ARCHITECTURE, "Primary clock, re-measured", has the numbers; `docs/clock.rst`
  has the figures.

**Also seen in the data:**
- single BitScope readings fall in two clusters about 48 ppm apart, because D9
  lasts almost exactly 20 samples at that capture rate;
- the host timestamps carry a ~4 ms sawtooth, attributed to the USB bridge;
- the first 11 captures were flat while the Uno restarted after its port opened.

**Smaller things.**
- The series resistor first fitted was 10 kΩ (brown-black-*orange*), read as
  1 kΩ. Harmless for frequency; it would matter for edge timing.
- A 6 ppm difference between a reading through 10 kΩ and later ones through
  1 kΩ cannot be separated from crystal drift.

**Plan.** Phase 11 gained the bench owner's methods for comparing two units'
clocks: cross-generator, one shared Uno source, and a coded (PWM-sweep or
pseudo-random) edge source for skew and drift. Two-unit work cannot start
before 2026-11-25, when the second USB cable arrives. Single-unit bring-up of
unit 2 can start before then.

### Methods that paid off

- **Keeping every raw sample.** The second run's summary numbers pointed at
  the cause and could not prove it; the third run's raw marks showed the NTP
  step in one plot.
- **Running both halves over the same minutes.** The Uno drifted −2.5 ppm in
  30 minutes; logged on both sides, the drift is common and cancels.

**Next:** re-measure "Throughput" and re-shoot the GUI figures; then the Phase 8
outcome and the merge to `develop`. Unit 2's power-on snapshot on its first
power-up.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 7b996fd72455). Body unchanged.*
