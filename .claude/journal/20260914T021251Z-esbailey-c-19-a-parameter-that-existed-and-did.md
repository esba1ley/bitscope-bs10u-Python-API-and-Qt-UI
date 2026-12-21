---
date: 2026-09-14
author: esbailey
corrects: []
---

### C-19 · A parameter that existed and did nothing

Asked to remove the bias before frequency analysis, the first useful finding
was that it was **already there**: `spectrum`, `estimate_frequency` and
`harmonics` all centred the record, and `psd` centred each Welch segment. The
right answer to the request was "this is done", with the measurement to show it
--- without mean removal DC sits at 0 dB and its neighbour at -6 dB; with it,
-94 dB and -91 dB.

What was added was an explicit `baseline` parameter, so the behaviour is
visible in the signature rather than buried, and `"linear"` and `"none"` become
available.

**The mistake.** Threading the parameter through four functions was done with a
patch script using `str.replace` --- and for `spectrum` the surrounding text did
not match, so the replacement silently did nothing. The parameter appeared in
the signature and in the documentation while the body still hard-coded
`values - values.mean()`. A caller passing `baseline="none"` would have been
quietly ignored.

Three of the four edits asserted their anchor; that one did not. This is C-6
again --- *patch scripts must assert before they write* --- and the only reason
it surfaced within minutes is that a test asserted the untreated case really
does leave DC at 0 dB. A test written to check the *disabled* path caught a bug
in the enabled one.

**A confident explanation that was wrong.** Measuring showed `"linear"`
detrending making the noise floor 40 dB *worse*, and the first explanation
written down was that the record did not span a whole number of sample-periods.
Checking that against synthetic signals showed the opposite: the damage is
worst at an **exactly** coherent record (-147 dB to -61 dB) and negligible at
40.5 cycles. The real mechanism is simpler --- a straight line fitted to a
sinusoid has a non-zero slope because it is fitting the waveform, not a trend,
and subtracting it injects a ramp. The docstring had already been written with
the wrong reason before the check was run.

**Lessons.**

- *Check whether the request is already satisfied before implementing it.* The
  useful deliverable here was a measurement and an explicit parameter, not the
  feature, which existed.
- *Assert every anchor, every time.* One unasserted `replace` in four produced a
  parameter that lied about what it did, in the one function most callers use.
- *Write the explanation after the experiment, not before.* The partial-cycle
  story was plausible, was written into a docstring, and was wrong; five minutes
  of synthetic signals replaced it with the real mechanism.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit ddc9229a3b66). Body unchanged.*
