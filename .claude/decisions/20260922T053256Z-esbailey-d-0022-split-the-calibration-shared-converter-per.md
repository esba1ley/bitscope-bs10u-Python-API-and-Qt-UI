---
date: 2026-09-21
author: esbailey
supersedes: []
superseded_by: []
---

## D-0022 — Split the calibration: shared converter, per-channel correction
**Status:** accepted · 2026-09-21

**Context.** Both analog channels shared one `ConverterCalibration`, fitted with
the voltage reference on channel B — so channel A's volts came from a
calibration nothing had measured on channel A. `zero_volt_counts` had the same
shape of problem: one constant whose note recorded 22496 for A and 22464 for B.
Neither was a large error (the channels agree to 0.08 %, against a reference
contributing ~2 %), but a per-channel difference bounded by nothing measured is
invisible in output: a gain error leaves every ratio and shape looking perfect.

**Decision.** Keep one `ConverterCalibration` describing the shared converter,
and add a per-channel `ChannelCorrection` (gain, offset, `is_absolute`) applied
after it. Identity until measured, so an unknown model still converts and
reports `is_absolute = False` rather than refusing.

**The register-level fact that decided the shape, and is easiest to lose.**
`ConverterLo` (0x64) and `ConverterHi` (0x66) are **single registers**. There is
one ADC window, chopped between channels. A per-channel difference therefore
*cannot* live in the converter window; it lives in each channel's front end.

**Alternative rejected: one `ConverterCalibration` per channel.** It reads more
naturally — "each channel has a calibration" — and is wrong about the hardware.
It would imply per-channel windows the device cannot select, duplicate three
fields (`lo_min`, `hi_max`, `bottom_limit_v`) that cannot differ per channel,
and make `settings_for` genuinely ambiguous on a dual capture: asked for
`volts=(-1, 4.5)`, whose calibration picks `ConverterLo`? Any answer is
arbitrary, and the ambiguity would be a standing bug source.

**How that same ambiguity is answered within the chosen design.** Window
selection unapplies the request through *each captured channel* and takes the
union — lowest bottom, highest top — so nothing clips. `widest_window_v` takes
the intersection instead, because it is a bound offered to a caller and must be
achievable on every channel. The two directions are opposite on purpose.

**Consequences.** `Trace.volts_are_absolute` is now per trace, so a dual capture
may return one `True` and one `False`; `Scope.volts_are_absolute` is the
conservative device-level answer the GUI's axis label uses. `Trace.window_v` is
reported in that channel's input volts, so two traces of one capture may report
windows a few millivolts apart — intended, not a wart. The trigger level travels
through the trigger channel's `unapply`, which is unambiguous because a trigger
names exactly one channel.

**What this does not buy.** The channels differ by 0.08 % and the offsets are
resolvable only to ~±8 mV (see ARCHITECTURE, "A channel's zero is not a single
number"), both far inside the ~2 % the voltage reference contributes. This
removes an unbounded assumption; it does not improve any measurement anyone can
take today.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit d6972ec2a569). Body unchanged.*
