---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Waveform generation and spectral behaviour

Extended the generator from "produce a sine for loopback testing" to something
that can be trusted to produce known signals, after a prompt that the custom
wavetable path added earlier **had no test at all** --- it had been validated
only by a throwaway spike. That is precisely the gap that lets a regression
through months later, and it was a fair catch.

Added pure wavetable builders (sine, triangle with adjustable symmetry,
sawtooth, square with adjustable duty, and a sum-of-tones builder) with 36
protocol tests, plus 8 hardware tests covering the shapes on the instrument.

**Shape is tested spectrally, not sample-by-sample.** A harmonic signature is
invariant to phase, trigger position, gain and offset --- and two of those this
driver cannot pin down at all until Phase 4. Comparing samples would have
coupled the shape tests to trigger timing and an uncalibrated voltage scale,
making them fragile for reasons having nothing to do with shape.

**Tolerances were measured, not guessed.** The sequence was: build the shapes,
measure their harmonics on hardware, *then* write assertions with a margin
around what the Fourier series predicts. Agreement turned out to be about
0.1 dB on every harmonic of every shape, so the +/-2 dB tolerance is generous by
a factor of twenty and will not flake.

The two tests that carry the most weight assert something sharper than "the
shape looks right": a **written** triangle and square reproduce the device's own
**built-in** synthesis to within 0.1 dB. That is evidence the wavetable write
path is correct, rather than evidence it produces something plausible.

**A limit discovered by hitting it.** Superimposed tones need a table holding
one period of their greatest common divisor. `[1000, 1500]` gives a comfortable
500 Hz, but adding 225 Hz drops the divisor to 25 Hz and forces 60 cycles of the
1.5 kHz component into 1024 points --- about 17 per cycle. SFDR falls from
58.6 dB for one tone to 24.0 dB for three. The single-tone noise floor of
-91 dB, roughly 15 bits, shows this is the generator's limit and not the capture
path's.

**A hardware disconnect mid-run** produced six failures that looked like real
regressions. Re-running after reconnection passed all 31. Worth noting the tell:
the device came back reporting `ClockTicks` = 20, its power-on idle value, which
confirms a power cycle rather than a driver fault. Checking that the instrument
is present and sane before believing a hardware-tier failure is cheap.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 446179be394b). Body unchanged.*
