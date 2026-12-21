# Phased Plan

Ordered by **risk retirement**, not by architectural layer. Each phase states what
it must produce and what uncertainty it closes. A phase is not done until its exit
criteria hold.

~~Scope of v1.0 is **analog capture only** (D-0009). Logic capture, the waveform
generator as a first-class feature, clock generation and streaming are v1.1+.
v1.1 work (Phases 8--11) proceeds on branches while v1.0 stays untagged
(D-0009 amendment, D-0027).~~ *Amended 2026-12-21 (D-0009):* **v1.0.0 shipped
what was finished and bench-verified when it was tagged**:
- analog capture, calibrated per unit to an external meter (Phases 0--5, 8);
- logic capture, UART decoding, VCD export and mixed capture (Phase 9);
- the GUI as an optional extra, a **preview**, since Phase 7 is still open.

Phases 10--11 are the first v1.1 work.

---

## Phase 0 — Bench contact  ✅ COMPLETE (2026-09-12)

**Entry:** a BS10U plugged into the arm64 host.

**Work.** A throwaway spike, not packaged code:

1. `ls /dev/cu.usbserial-*` — confirm the in-kernel FTDI VCP enumerates the device.
2. Open the port with `pyserial` (baud is irrelevant; the FT245RL is a USB FIFO,
   not a UART — the VCP setting is inert).
3. Write `!`, read until the stream ends with `!`.
4. Write `?`, read two `\r`-terminated replies. The second is the revision string.
5. Log every byte in and out, verbatim, to a file.

### Exit criteria

- The device's revision string is known. `scopething` hard-fails at `scope.py:89`
  on anything but `BS000501`, so this string is the key to the entire per-model
  constant table and nothing downstream can be written without it.
- Echo behaviour is confirmed: every byte written comes back before any reply.
- A byte transcript is committed as protocol test fixture #1.

**Why first.** Highest information per unit effort in the whole project, and it
gates every later phase. Do nothing else until it is done.

### Outcome

All exit criteria met on the first run. Revision `BS001003`; echo and reply
framing confirmed; transcripts committed as
`tests/fixtures/phase0_bench_contact.txt` and
`tests/fixtures/phase0b_register_read.txt`.

A read-only register probe was added beyond the original scope
(`spike/probe_registers.py`) because it validates the `<addr>@p` / `np`
addressing that all of Phase 1 rests on. It works — so the BS10 shares the
addressing idiom with the BS05, and the Phase 1 encoder can be written against
the upstream register table with more confidence than was assumed.

---

## Phase 1 — Transport and virtual machine  ✅ COMPLETE (2026-09-12)

**Entry:** Phase 0 transcript in hand.

### Work

- `bitscope/transport.py` — open `/dev/cu.*` (never `/dev/tty.*`, which blocks on
  carrier detect); write-then-verify-echo; `\r` reply framing with a carry-over
  buffer for partial replies; `!` reset. Synchronous (D-0008). A `FakeTransport`
  replaying recorded transcripts lives beside it.
- `bitscope/vm.py` — register table (addresses, widths, fixed-point types);
  codecs for `U8/U16/U24/U32/U0.16/S0.16/U16.16`; the opcode encoder including the
  peephole optimisation (set address once, walk with `n`, emit a value only when it
  differs from the data register); transaction batching.

The register table is derived from `scopething` as data, with attribution
(D-0002, `THIRD_PARTY_NOTICES.md`). The encoder and transport are written here.

### Exit criteria

- Round-trip property test: every register encodes and decodes to itself across
  its full representable range.
- Encoder output for known register writes matches the Phase 0 transcript
  byte-for-byte.
- Full suite green with no instrument attached.

### Outcome

344 protocol tests and 8 hardware tests pass; `ruff check` and `ruff format`
clean. Delivered `bitscope/{errors,registers,transport,vm}.py`, a `FakeLink`
that replays recorded transcripts preserving their original chunk boundaries,
and a `RecordingLink` for capturing new ones.

**Exit criterion 2 had to be split.** Phase 0 recorded only *reads*, so no
transcript could validate the write encoder. The read path is verified
byte-for-byte against the recorded bytes; the write path is verified instead by
hardware round-trip in `tests/test_hardware.py`, which writes a register and
reads it back. Single-byte, multi-byte pointer-walk and batched transaction
writes all round-trip correctly on `BS001003`.

**A protocol assumption was falsified.** `!` does not clear the register file --
see JOURNAL C-8. Anything downstream that wanted "reset to a known state" must
write that state explicitly.

---

## Phase 2 — Identification and per-model constants  ✅ COMPLETE (2026-09-12)

**Entry:** Phase 1 VM layer working against the fake transport.

**Work.** Port the vendor's discovery idiom from `reference/examples/report.c`:
probe rather than assume. For each candidate source, attempt selection and keep
only what the device acknowledges.

Establish for this unit: primary clock rate, capture buffer size, AWG wavetable
and sample-buffer sizes, minimum AWG clock, logic thresholds, which sources
respond, and how many ranges each reports.

Perform a **read-only** EEPROM sweep (`EepromAddress` / `EepromData`) to settle
whether per-unit calibration constants live on the device. Do not write.

### Exit criteria

- A model table keyed on the revision string, populated from measurement rather
  than from `scopething`'s `BS000501` block.
- The EEPROM question is answered either way and recorded in DECISIONS.md.
- Every constant is annotated with how it was determined: measured, probed, or
  inherited-unverified.

### Outcome

`bitscope/models.py` holds a model table keyed on the revision string, with 21
constants each carrying a `Provenance` — measured, derived, documented,
inherited-unverified, or unknown. Nine are honestly marked untrustworthy.
`DeviceModel.require()` refuses to hand out anything not established for the
unit in hand, so a wrong number cannot silently reach a calculation. A test
asserts that every constant declares its provenance and that every untrusted one
explains itself.

Unlike upstream, an unrecognised revision does not raise: `identify()` returns a
model with everything `UNKNOWN`, so an unfamiliar BitScope stays usable at the
register level. That is precisely the failure this project started from.

**Register table validated on silicon.** 41 capture-path registers proved
full-width read/write at the declared addresses and widths.

**One exit criterion deliberately unmet.** The EEPROM question is *not* answered.
The `w` opcode writes non-volatile memory irreversibly and no specification for
it survives, so probing was deferred and the opcode guarded instead — D-0012.
`eeprom_contents` stays `UNKNOWN` with the reason recorded.

**Two planned items moved rather than completed.** Source and range probing
turned out to be unanswerable at the register level, because no source-select or
range-select register exists; they are host-side abstractions, so the voltages
need capture (Phase 4). The primary clock rate likewise stays inherited: the PLL
prescale and multiplier are measured, but the oscillator input frequency is not,
so verification needs a known-frequency signal (Phase 3).

---

## Phase 3 — Triggered analog capture  ✅ COMPLETE (2026-09-12)

**Entry:** Phase 2 constants established.

**Work.** Trace mode selection, sample-clock divider, pre/post-trigger counts
(`TraceIntro`/`TraceOutro`), trigger configuration, and dump decode. Output is
**raw counts** — no voltage conversion yet, deliberately, so that capture bugs and
calibration bugs cannot be confused for one another.

This is where BS05/BS10 register divergence will surface if it exists.

### Exit criteria

- A triggered capture returns the requested number of samples in the correct
  order, with the trigger point where it was asked for.
- Sample rate verified against a known-frequency input — the internal waveform
  generator is sufficient and needs no external gear.
- Hardware-in-the-loop tests marked `@pytest.mark.hardware`.

### Outcome

`bitscope/capture.py` and `bitscope/generator.py`. Planning is separated from
execution so the timebase arithmetic is testable with no instrument; 405
protocol tests and 19 hardware tests pass.

Verified on the bench with the generator looped back to channel A: 1000 samples
returned in order, triggered rather than timed out, trigger at the requested
position, residual 0.46 % of span. Figure in `docs/_static/phase3_loopback.png`.

**The residual was characterised rather than waved at.** It correlates at
r = +0.87 across repeat captures and peaks at exactly twice the fundamental, so
it is second-harmonic distortion in the analog chain — not capture noise, and
not the wavetable quantisation that was the obvious suspect, which would have
contributed ~17 counts RMS broadband against the 69 counts at 2f measured. The
random floor is ~25 counts RMS.

**Exit criterion 2 was unachievable as written, and was not met in Phase 3.** It said the
sample rate could be verified against the internal waveform generator, "which
needs no external gear". That is wrong in principle: the generator derives its
output frequency from the same primary clock as the sampler, so the measurement
is self-referential — the observed samples-per-cycle equals the programmed ratio
however wrong the absolute clock rate is. The 0.001 % agreement obtained is a
consistency check only. `primary_clock_rate_hz` stayed inherited-unverified and
`Capture.sample_rate_is_verified` reported `False`. Settling it needs a frequency
reference external to the device.

**Met 2026-09-20**, against an Arduino's crystal-derived 10 kHz square wave:
**40,002,700 Hz ± 1000 Hz**, confirming the inherited 40 MHz to +67 ppm.
`Capture.sample_rate_is_verified` and `Trace.seconds_are_absolute` now report
`True`. Detail and the uncertainty budget in ARCHITECTURE, "Primary clock,
measured"; the two traps that nearly corrupted it are there too, and in
JOURNAL C-20 and C-21.

**A calibration datum for Phase 4.** A 0–3.3 V input spans 14960 of 65535
counts, about 22.8 % of the converter range, implying a full-scale input near
14.5 V at the power-on converter window. Consistent with the BS05 reporting
ranges up to 9.20 V, but not yet a measurement of this unit's ranges.

---

## Phase 4 — Calibration to volts  ✅ COMPLETE (2026-12-21)

**Entry:** trustworthy raw counts from Phase 3.

**The central question.** The two references model the analog path
incompatibly, and reconciling them is the substance of this phase:

- **bitlib** exposes four discrete ranges on `POD` (a BS05 reports
  9.20 / 5.20 / 3.50 / 1.10 V) plus an offset via `BL_Offset`.
- **scopething** has no discrete ranges at all. It programs `ConverterLo` and
  `ConverterHi` (both `U0.16`) as a continuous ADC window clamped to
  `analog_lo_min = 0.07` / `analog_hi_max = 0.88`, and carries an 11-coefficient
  parameter tuple to map that window to volts.

Almost certainly two views of one mechanism — probably a PGA plus an offset DAC,
where bitlib publishes four calibrated presets over the same registers scopething
drives directly. This is empirically decidable: sweep `ConverterLo`/`ConverterHi`
and check whether the four bitlib range values fall out at specific settings.

Calibration is by self-measurement through the AWG, as upstream does; it does not
depend on decoding vendor EEPROM layout even if Phase 2 finds constants there.

### Exit criteria

- Documented mapping between the two range models, or evidence that they are
  genuinely different mechanisms.
- Counts → volts across the working input range, with stated accuracy.
- Absolute accuracy cross-checked against a bench scope or a known DC reference.
  Self-calibration proves self-consistency, not correctness.

### Outcome

**Criterion 1 met, and the answer is definite: there are no discrete ranges.**
`ConverterLo` and `ConverterHi` each select one end of a *continuous* window, and
both pass through the **same** affine map. Sweeping them and measuring where the
generator's rails land gives slopes agreeing within 1.1 % and offsets within
0.3 %, with cross-coupling below 0.2 %. bitlib's four "ranges" must therefore be
host-side presets over these two registers, consistent with Phase 2 finding no
range-select register anywhere in the map.

That conclusion needs **no voltage reference**: both ends inherit the generator
amplitude assumption equally, so it cancels.

**Criterion 2 met as a self-consistent mapping.** `bitscope/calibrate.py`
implements the model with 23 tests, plus hardware tests that check it predicts
correctly at windows it was *not* fitted at.

**Criterion 3 NOT met, as anticipated.** `converter_scale_v` (18.490) and
`converter_offset_v` (-7.610) are referred to a generator amplitude assumed to be
exactly 3.3 V. They are recorded `PROVISIONAL`, `require()` refuses them, and
`ConverterCalibration.is_absolute` reports `False`. Upstream's BS05 figures
(18.333, -7.517) differ by 0.9 % and 1.2 % --- well inside that uncertainty, so
the data is consistent with the BS10 sharing the BS05 analog scale and cannot
establish a difference either way.

**Discovered, not inherited.** The window bottom saturates near -5.22 V: it is
fully pinned below `ConverterLo` ~0.08 and approaches the floor through a smooth
knee up to ~0.15. The model clamps at 0.1292, where the fitted line meets the
floor, keeping worst-case error near 0.08 V at the knee and under 0.03 V
elsewhere. Upstream's `analog_lo_min` of 0.07 sits inside our fully-pinned
region. At the top, `ConverterHi` of 0.95 works cleanly where upstream clamps a
BS05 at 0.88.

**Criterion 3 met 2026-09-20, to about 2 %.** The scale is referred to an
Arduino's 3.3 V regulator rail instead of the AWG's assumed amplitude; all five
`PROVISIONAL` constants are now `MEASURED` and
`ConverterCalibration.is_absolute` reports `True`. The correction was only
+0.11 %, so the assumed value was already inside the reference's own tolerance
--- this is an *anchor*, not a precision calibration. The 2 % is entirely the
rail's, and one meter reading replaces it with the meter's accuracy; the model
is fitted and only `k` moves. Numbers and the rejected 5 V reference in
ARCHITECTURE, "Absolute voltage scale"; the choice is D-0021.

**Complete 2026-12-21** (D-0036). The bench owner chose a meter-referenced
scale and the per-channel work, in one session on a bare header:
- the scale referred to a multimeter (±0.5 %) at the channel pin; the rail
  had been 0.64 % off;
- both channels' gains and offsets measured. CHB's gain had been 1.0 by
  construction and its zero inferred from a sine.

Accuracy: about ±0.5 %, plus up to ~15 mV that depends on the capture window.

**Not done:** a model with separate maps for the two window registers, which
the ~10–15 mV window dependence calls for; a single-point calibration cannot
remove it. Also, re-measuring Phase 3's analog results on CHA (the
per-channel spec's deferred "measurement campaign"), now an open item in
Phase 6. Numbers in ARCHITECTURE, "Absolute voltage scale, re-anchored to a
meter".

---

## Phase 5 — Instrument API, packaging, v1.0  ✅ COMPLETE (2026-12-21)

**Entry:** Phases 3 and 4 complete.

**Work.** `bitscope/scope.py`: the user-facing layer that turns "N samples over
T seconds at ±V" into mode, clock divider, buffer layout and trigger encoding.
Returns numpy arrays in volts and seconds. Then ruff, Sphinx/numpydoc, and the
3.11 / 3.12 / 3.13 compatibility matrix.

### Exit criteria

- A trace is obtainable from a cold start in under ten lines at a REPL.
- Docs build clean; lint clean; suite green on all three Python versions.
- Tagged `v1.0.0` on `main`.

### Outcome

`bitscope/scope.py` delivers the instrument-level API: `Scope`, `Trace` and
`TraceSet`, speaking volts and seconds. 486 protocol tests and 45 hardware
tests; docs build clean under `-n -W`; lint clean.

**Criterion 1 met.** A trace from a cold start takes four lines:

```python
from bitscope import Scope
with Scope.discover() as scope:
    trace = scope.capture(duration_s=4e-3, volts=(-1, 4.5))["A"]
    print(trace.volts[:10], trace.seconds[:10])
```

The time axis is zeroed at the trigger, so pre-trigger samples are negative.
`Scope(vm=...)` accepts an injected virtual machine, which keeps the API
testable against a fake transport rather than requiring hardware.

**Criterion 2 met.** Docs and lint are clean, and the full compatibility matrix
is green in dedicated environments:

| Environment | Python | Protocol tier | Hardware tier |
|---|---|---|---|
| `esb311` | 3.11.16 | 486 passed | 45 passed |
| `esb312` | 3.12.12 | 486 passed | 45 passed |
| `esb313` | 3.13.7 | 486 passed | 45 passed |

The hardware tier was run on the oldest and newest interpreters as well as the
default, since the serial and numpy paths are where a version difference would
actually show. Note that `numpy` is now a hard import dependency of the package
root via `scope.py`, so even the protocol-only tests need it --- relevant when
setting up any further environment.

**Criterion 3 still not met, but no longer blocked (D-0013).** `v1.0.0` is not
tagged. As of 2026-09-20 **both** axes are referred to references outside the
instrument: `seconds_are_absolute` and `volts_are_absolute` both report `True`,
at ~25 ppm and ~2 % respectively. What remains is a judgement rather than a
missing measurement --- ~~whether a voltage axis anchored to a nominal regulator
rail is what a 1.0 should ship. One meter reading would settle it.~~ *The meter
reading was taken 2026-12-21 (D-0036): volts are now about ±0.5 %.* Whether that
is what a 1.0 should ship is the bench owner's call, not a criterion this plan
can mark met on its own.

**Criterion 3 met 2026-12-21.** The bench owner judged about ±0.5 % in volts
good enough for 1.0, and chose to release `develop` as it stood (D-0009
amended).

Before tagging:
- **The wheel was built and installed into a clean environment.** That
  needed `PYTHONPATH` unset: the bench host's own setting put the repository
  on the path, so pip "found" the package without installing the wheel.
- **From that environment, the package imported without Qt and captured from
  the instrument.**
- **Two release defects were fixed**, test-first:
  - `.bumpversion.cfg` rewrote only itself, and would have tagged the wrong
    commit;
  - the `bitscope-scope` command, installed without the `[gui]` extra, died
    in a traceback instead of naming the extra.

**v1.0.0 released**: an annotated tag on the `--no-ff` merge of `develop` into
`main`.

### The bench session, when the gear is out

1. **Voltage.** Tie a DC source to a channel, measure it with a multimeter, then
   `python3 spike/calibrate_absolute.py voltage --applied <your reading>`.
   Several voltages across the range give a better estimate than one.
   ~~Paste the three corrected constants into `bitscope/models.py` and change
   their provenance from `PROVISIONAL` to `MEASURED`.~~ *Superseded 2026-11-15
   (Phase 8):* unit-level constants no longer live in `models.py`. Add
   `--write --reference "<meter>" --uncertainty-rel <fraction>` and the script
   records them, as `measured`, in the units file under the unit's serial.
   ~~then re-measure the other channel's gain, as the script's warning says.~~
   The channel gains survive a re-anchor and are not rewritten (JOURNAL C-42).
2. ~~**Time.**~~ **Done 2026-09-20.** The advice this step used to give was
   wrong and is worth keeping visible: it said an Arduino's crystal-derived
   output "is ample". It is not. The board used here ran **+635 ppm** fast ---
   ten times the effect being measured --- so its output must itself be
   calibrated against the host's NTP-disciplined clock first, and on macOS that
   means `time.time()`, not `time.monotonic()`. The estimator matters equally:
   see D-0019.
3. ~~Re-run the matrix, rebuild the docs, and tag `v1.0.0`. **Blocked on step 1
   only.**~~ **Done 2026-12-21.**

While the gear is out, this is also the session that unblocks all eight logic
channels (Phase 6), since the external source removes the constraint that L4 is
lost to the generator. *Corrected 2026-12-18:* there was no such constraint. A
running generator does not appear on L4 (ARCHITECTURE, "Logic capture,
measured"); the claim was never measured.

---

## Phase 6 — Beyond v1.0

Not scheduled. In rough order of expected value:

- ~~**Logic capture** (8 channels) — the distinctive capability of this instrument;
  adds trace modes and a second decode path.~~ Scheduled as Phase 9 (D-0027).
- **Waveform generator** as a first-class feature rather than a calibration aid.
- ~~**GPI / GPO and the 3.3 V rail.** These have no obvious representation in
  `bitlib.h`. They may hang off `LogicControl` or the `Map0..Map7` peripheral
  pin-select registers. Genuinely unknown — needs investigation, not assumption.~~
  Scheduled as Phase 10.
- **`STREAM` mode**, pending a throughput measurement that may or may not
  justify a native inner loop.
- **sigrok / PulseView** driver or bridge, once the protocol layer is proven.
  *Partly met by Phase 9's VCD export (D-0028); a live driver remains here.*
- **A `bitscope-calibrate` command**, promoting `spike/calibrate_absolute.py`
  once Phase 8 makes it write the units file --- anyone with a unit needs it.
- **The 12-bit path on D0..D3.** The pin map offers `ANALG` on D0..D3 only, and
  the distributor's spec says resolution is "8/12 bits (switchable)": a slow,
  high-resolution input the driver does not know exists. Unexplored.
- **A GUI logic view**, once Phase 9's driver API exists (D-0027).

- **Re-measure Phase 3's analog results on CHA.** Frequency response, the
  capture-mode amplitude table and distortion were measured on one channel.
  The per-channel calibration spec deferred this as a measurement campaign
  "tracked separately", and nothing tracked it until 2026-12-21.

---

## Phase 7 — Real-time GUI  ◑ IN PROGRESS (2026-09-13)

*Shipped in v1.0.0 (2026-12-21) as a **preview**:* the `[gui]` extra, usable but
with this phase still open. **Entry:** a driver that captures in volts and seconds (Phase 5). Deliberately
**not** gated on v1.0: the GUI reads whatever the driver reports and surfaces
`volts_are_absolute` / `seconds_are_absolute`, so calibration lands as data
without a GUI change.

**Work.** A PySide6 + pyqtgraph application giving what the vendor's
`bitscope-dso` did, plus three displays it never had: FFT/PSD, a waterfall, and
a persistence display accumulating many triggers. Scope and stack decisions are
D-0014.

*Amended.* Persistence was planned here as a **density heatmap**; D-0015
replaced that with a line overlay at low opacity after the heatmap was built and
found to couple its fidelity to the zoom level. The original intent is left
visible rather than rewritten away --- the M5 row and outcome below are what was
actually built.

Not covered: logic analyzer and protocol decode, both of which need logic
capture (D-0009, ~~Phase 6~~ Phase 9; the GUI view is a later milestone, D-0027);
and chart/logging, which is straightforward but widens the first milestone.

### Milestones

| | | |
|---|---|---|
| **M0** | Measure throughput before designing the interaction model | ✅ complete |
| **M1** | `bitscope/analysis.py` --- pure numpy, no Qt, fully tested | ✅ complete |
| **M2** | Acquisition worker thread + minimal scope view; proves the threading contract | ✅ complete |
| **M3** | A usable oscilloscope: both channels, timebase, trigger, window, generator, meters | ✅ complete |
| **M4** | Spectrum, waterfall and X/Y | ✅ complete |
| **M5** | Persistence and cursors on the curve views --- line overlay at low opacity, not a heatmap (D-0015) | ✅ complete |
| **M6** | `[gui]` extra, `bitscope-scope` entry point, docs | next |

### M5 outcome

Persistence landed as D-0015 specified --- overlaid lines at low opacity, not a
density heatmap --- on all three curve views, with the depth and the fade rate
exposed as controls rather than baked into `XYView`'s source. Cursors were added
to the milestone at the bench owner's request (2026-09-28) because they belong
in the same control bar. The shape of both, and what the trail costs per frame,
are in `ARCHITECTURE.md` under "Displays"; the two choices that had real
alternatives are D-0025.

**Exit criteria not met, deliberately.** The waterfall has neither persistence
nor cursors: it is already a history display, and its data is an image rather
than a curve, so a cursor there needs a second implementation against pixels.
Recorded in D-0025 rather than left as an omission.

**A known limitation, left in.** A capture already in flight when the settings
change is still drawn after the views have been cleared, because
`AcquisitionWorker._capture_once` reads the settings once and then blocks for
the whole capture. One frame at the old scale lands, and with persistence on it
becomes one ghost that lingers until it ages out. Fixing it needs a settings
generation stamped onto each capture and checked by the views, which changes the
`traceReady` contract all four views depend on --- too much structure to move
for one stale frame out of a trail of twenty-four, and it is left for whoever
next has reason to touch that contract.

### M4 outcome

Spectrum, waterfall and X/Y, each in a dock hidden until switched on from a
**View** menu. Driven against the instrument with all three open: 65 captures,
no errors, no dropped frames, every view painting every frame.

**X/Y was not in the plan.** It was asked for during the milestone and is a
good fit: plotting A against B with time eliminated makes the *relationship*
between two signals the visible thing, and it falls straight out of
dual-channel capture. It needs both channels and says so in the pane rather
than showing an empty box, because "why is this blank" otherwise has its answer
in a different panel.

**A shared base was worth extracting first.** Three more views would have meant
three more copies of the pending-trace/refresh-timer/frame-counter pattern, so
it moved to `ThrottledView`. `ScopeView` was refactored onto it with no test
changes, which is the useful evidence that the base kept the behaviour.

**Three defects, all found by looking at the picture rather than the tests.**
The unit tests passed throughout:

- The spectrum's log frequency axis read `10^-227` to `10^173` and was labelled
  "frequency (e27Hz)". pyqtgraph's log mode transforms the *data* to log10 and
  the axis shows exponents; an automatic SI prefix on top of that is nonsense.
- The peak marker was positioned with a raw frequency --- 1000 on an axis
  running 2 to 5, so far off-screen, while the readout beside it still showed
  the right number. Nothing would have looked wrong.
- The waterfall sized its image rectangle by the *filled* row count while the
  buffer is always `depth` rows with the newest last and unfilled rows as
  `-inf` at the top. The result was mostly empty, upside down, and labelled
  "captures ago" from the oldest end.

Each now has a test that fails against the old behaviour. A fourth issue was
usability rather than correctness: at full span a few-kilohertz tone inside a
300 kHz Nyquist is one pixel wide, so the waterfall gained a span control and
defaults to 10 kHz.

### M3 outcome

A usable oscilloscope. Both channels, timebase and sample count, input window,
trigger source/level/edge/position, the built-in generator, and per-channel
measurements. Driven against the instrument end to end: 67 captures with no
errors while changing waveform, timebase, window, trigger position and channel
count mid-run.

**The panels are independent by construction.** Each turns widget state into a
settings object and knows nothing about the others, which is what makes them
testable by moving one widget and comparing a dataclass. The two places where
controls genuinely interact are resolved in the window, visibly, rather than
spread between panels: the trigger level is bounded by the input window, and
the trigger source is restricted to channels actually being captured. Both are
combinations the driver rejects, and a rejection mid-run stops acquisition over
a setting.

**A UI limit that rounds outwards is a bug, not a cosmetic issue.** The first
run of the finished window failed on its own first capture:
`9.96 V needs ConverterHi 0.950, above the usable maximum 0.95`. The device's
top of range is 9.9555 V; a spin box showing two decimals rounds its range to
the *nearest* hundredth, offering 9.96 V --- which cannot be selected. Limits
taken from the instrument are now rounded inwards. Worth noting what it was
not: the first guess was a round-trip defect in `ConverterCalibration`, and
checking rather than assuming showed that round-trip to be exact.

**A readout that cannot fail is not a measurement.** A grounded channel B
reported 1,950.6 Hz, because estimating a frequency from noise always succeeds
--- the FFT has a largest bin either way. A channel whose peak-to-peak is under
1 % of the window now reads `--`.

### M2 outcome

The threading contract holds, and is covered by tests at three levels: a
stand-in scope for the contract itself, widgets under
``QT_QPA_PLATFORM=offscreen``, and the worker driving the real instrument.
Measured end to end against hardware: 50 captures in 4.7 s with no errors, no
untriggered traces and no dropped frames, including a mid-run switch from one
channel to two.

**Four Qt failure modes were hit building it,** all of the same family --- code
that looks correct, runs, and is wrong about *which thread* something happens
on. They are written up in `JOURNAL.md` C-14 because none of them announced
itself:

- `QMetaObject.invokeMethod` with a slot name resolves at run time and returns
  `False` on failure. Nothing was delivered and nothing was raised. Replaced
  throughout by signals, which are checked when connected.
- `worker.finished -> thread.quit()` is a *queued* connection, because the
  QThread object lives on the GUI thread --- which `shutdown()` was blocking
  inside `thread.wait()`. Deadlock. Now an explicit direct connection.
- A `QTimer.singleShot` still pending when a thread exits is destroyed later
  from another thread. Replaced by timers owned by the worker and stopped in
  `shutdown()`.
- Qt picks a connection type from the *receiver*: a bare callable is connected
  **directly** and runs on the emitting thread. A test asserts this rather than
  assuming it, because the safety of `traceReady -> ScopeView.show_traces`
  depends on the view being a QObject.

**Deliberately not met.** M2 was specified as "one channel"; a channel-B toggle
went in anyway, because the single-to-dual transition is exactly the path that
C-13 showed to be fragile and it was worth covering while the fix was fresh.
`AcquisitionWorker.set_generator` also went in without a UI --- the generator
shares the instrument, so without a slot for it nothing on the GUI side can
reach the AWG at all, and the hardware tests could not have produced a signal
to look at. Its panel remains M3.

### M0 outcome

Measuring first was worth it: it found a **4.7x performance bug in this driver**
rather than a hardware limit. Full numbers in `ARCHITECTURE.md` under
"Throughput, measured"; in summary 3.0 -> 7.5 -> 14.1 captures per second, via
sizing reply reads to what has arrived and then batching opcodes into fewer
exchanges.

Two results constrain the UI design:

- **Sample count is nearly free.** 100 samples costs 67 ms, 4000 costs 77 ms.
  Capture generous records; there is no speed argument for small ones.
- **Dual-channel costs roughly double** (151 ms against 71 ms), because the dump
  repeats per channel. Two channels at ~6.6/s is visibly less fluid than one at
  ~14/s and the UI should not pretend otherwise.

### Exit criteria

- A live trace from a real signal, with timebase and trigger controls that work.
- FFT/PSD, waterfall and persistence displays, each fed from `analysis.py`.
- Analysis tier green on 3.11/3.12/3.13; GUI tier green offscreen; hardware tier
  green. Docs build clean.
- `import bitscope` still pulls in no Qt.

---

## Phase 8 — Per-unit calibration  ✅ COMPLETE (2026-11-22)

**Entry:** `develop` current (merged 2026-11-14). No bench needed. **Must land
before the second unit is plugged in.** Issue 1.

**Work.** Constants keyed by FTDI serial in a units file (D-0029): a
`bitscope/units.py` loader, validator, resolver and writer; identity carried
from `SerialLink` through `Transport` into a model the `VirtualMachine` caches,
so `capture.py` and `generator.py` --- which read constants through
`vm.model()` --- see the right unit with no change of their own; a fallback
provenance for an unrecognised unit that is not trusted; ambiguous discovery
raising instead of taking `found[0]`; unit 1 migrated to `bench/units.yaml`;
`calibrate_absolute.py --write`; the serial in the GUI status bar. Also rebuild
the Arduino clock-reference sketch and transfer script, which were never
committed. Design and task list: `.claude/specs/`, written and approved first.

### Exit criteria

- A test proves unit 1's migrated constants are identical in value, provenance
  and note to the ones they replace.
- An unrecognised serial reports `volts_are_absolute` and `seconds_are_absolute`
  both `False`, and still captures.
- The hardware tier on unit 1 passes with the units file selected (flags
  `True`) and without it (flags `False`).
- No test, spike or page names unit 1's port as a default.
- Matrix, lint and `make -C docs strict` green.

### When the second unit arrives

1. Not before this phase is on `develop`.
2. Snapshot its registers immediately after power-up and diff against unit 1's
   `tests/fixtures/power_on_registers.txt`. Any model-level constant that
   differs becomes unit-level.
3. Record the `?` reply and `python -m serial.tools.list_ports -v`; photograph
   the board.
4. Add a stub entry; confirm the GUI and the hardware tier report it
   uncalibrated.
5. Calibrate grounded zeros, the rail on B, A by substitution, and the clock,
   each written to the units file. Clock with the reference-clock fixture
   (ARCHITECTURE, "Primary clock, measured"), cross-checked by Phase 11's
   cross-generator ratio against unit 1. Run the
   hardware tier against it.

### Outcome

**Complete** (2026-11-22). Code complete 2026-11-15; bench-verified on unit 1
2026-11-21 and 2026-11-22; merged into `develop` from
`ft/esbailey/issue-1-per-unit-calibration`. Built as designed in
`.claude/specs/2026-11-14-per-unit-calibration-design.md`, with two amendments
made after the final review and recorded there: voltage mode writes no channel
gain (C-42), so a new unit's gains stay `typical` until bring-up step 6 measures
them. The structure is in ARCHITECTURE, "Unit identity", and the narrative in
JOURNAL, 2026-11-15 to 2026-11-22. Every exit criterion is met; on the closing
day the matrix gave 1218 passed on each of 3.11, 3.12 and 3.13, and the
hardware tier 65 passed, 2 skipped both with and without the units file.

Not done here, and not a criterion: unit 2 itself. Its arrival checklist above
is the next use of this phase's work. "Unit identity" stays Open in
ARCHITECTURE until unit 2's power-on registers confirm which constants are
truly model-level.

- **Criterion 1 met.** `tests/fixtures/unit_BSVXIUHK_constants.json` froze
  unit 1's constants before migration, and a test resolves them through
  `bench/units.yaml` and requires value, provenance and note to be identical.
- **Criterion 2 met in the protocol tier.** An unrecognised serial resolves to
  `TYPICAL` and reports both flags `False`
  (`test_an_unknown_serial_is_absolute_on_neither_axis`). The capture evidence
  uses serial-less links: every scripted capture runs on an unidentified
  `FakeLink`, and an unrecognised serial takes the same `resolve_model` branch
  (no entry, base constants). On the instrument it is the no-units-file run of
  criterion 3.
- **Criterion 3 met** on 2026-11-21. Unit 1 passed both runs: with
  `BITSCOPE_UNITS=bench/units.yaml --expect-absolute yes`, and with no units
  file and `--expect-absolute no`. Each gave 65 passed, 2 skipped for
  `--both-grounded`. That took a fix to two tests that predated this phase and
  assumed unit 1 was calibrated (JOURNAL C-43).
- **Criterion 4 met.** No test, spike or page defaults to unit 1's port;
  spikes share `spike/_port.py`, the hardware tier takes `--serial`.
- **Criterion 5 met.** Matrix, lint and `make -C docs strict` green.

Also waiting on that bench session, beyond the criteria:

- ~~**The rebuilt clock-reference fixture** must reproduce unit 1's clock
  within its uncertainty before it is trusted on unit 2.~~ **Done 2026-11-21:**
  −1.3 ppm from the stored value, against a ~15 ppm budget. The host
  reference is now `time.monotonic()`, its rate measured by an NTP bracket
  (D-0033). ARCHITECTURE, "Primary clock, re-measured"; `docs/clock.rst`. The
  fixture branch is merged into this one.
- ~~**"Throughput, measured"** is not re-measured. The cached model removes one
  `?` exchange per capture; the saving is unquantified.~~ **Done 2026-11-22:**
  16 ms per capture, one exchange; 14.1 -> 18.2 captures/s on one channel,
  9.7 -> 11.5 on two. ARCHITECTURE, "Throughput, measured".
- ~~**The GUI figures** (`spike/shoot_gui_figures.py`) still show the old status
  bar, which now names the unit and its serial.~~ **Done 2026-11-22:** all
  five re-shot on unit 1 with the units file; only the status bar changed.

---

## Phase 9 — Logic capture, UART decode and VCD export  ✅ COMPLETE (2026-12-20)

**Entry:** Phase 8. The Arduino Uno on the bench. Issue 2.

**Work.** A first bench session answers what the vendor documentation leaves
open --- the logic dump's bit order, `DigitalEnable`'s effect, `TriggerMask`
polarity in logic mode (the code's encoding matches the vendor's example and
contradicts its prose), the logic clock limits, and whether a running AWG
really takes L4 (asserted in Phase 5's bench notes, never measured). Then: logic
modes in the capture planner, only those measured; `Scope.capture_logic`
returning a `LogicTrace`; a UART decoder written from the protocol definition
(D-0028); VCD export; the Uno as an automated fixture, its sketch committed and
uploaded with `arduino-cli`. Mixed analog-and-logic capture last, after its
trigger-bit overlap is understood. Every Uno line passes a 1 kΩ series
resistor; ~~L0..L3 also get a divider until 5 V on them is confirmed, since the
pin map's `ANALG` (D0..D3 only) suggests those reach analog-capable pins.~~
*Ruled 2026-12-19 (D-0034):* the vendor's pinout card rates every logic pin to
12 V, so no divider; the 1 kΩ stays.

### Exit criteria

- Hardware tests decode exact known bytes from the Uno at 9600--115200 baud in
  8N1, 8E1 and 8N2.
- PulseView decodes UART from an exported VCD (manual; recorded in JOURNAL).
- Each logic mode admitted to the planner has its rate measured.
- Matrix, lint and docs green.

### Outcome

**Complete 2026-12-20. All four exit criteria are met:**
- UART decodes exactly at 9600–115200 baud in 8N1, 8E1 and 8N2.
- PulseView decodes an exported VCD.
- Every logic and mixed mode in the planner has its rate measured.
- Matrix, lint and docs are green; the hardware tier passes with every
  bench wired.

**Shipped as recorded limits** (D-0035):
- L6 and L7 cannot trigger a mixed capture, and an analog trigger leaves
  them uncaptured.
- Only the ClockScale values 2, 10 and 100 were measured in mixed modes.

**Not done, and handed on:**
- ~~`capture()`'s own dual-channel warm-up arms with the caller's trigger and
  dumps the whole record. It can miss a one-shot event, as the mixed one
  did (JOURNAL C-47). It needs its own bench check.~~ *Done 2026-12-20:* the
  bench check showed it, and `capture()` now uses the mixed warm-up's shape
  (ARCHITECTURE, "Dual-channel capture").
- Switching between two-channel mixed modes skips the warm-up, unmeasured.
- A GUI logic view stays a later milestone (D-0027).

The history follows.

**9.0, the first bench session, done 2026-12-18** with the unit's
own sources rather than the Uno: the questions the vendor documentation left
open are answered, one of them against its prose (`TriggerMask` is
active-low). Each logic mode's rate and tick limits are measured; L4 is not
taken by the generator. Details: ARCHITECTURE, "Logic capture, measured".
Raised: whether a timed-out *analog* shot capture also stays at its
pre-trigger rate --- it does, and the driver mislabelled such captures; fixed
the same day (JOURNAL C-46) --- and whether `stop_waveform` should park the
output at 0 V (DECISIONS, open questions). The three logic modes are in the
planner, within their measured limits; ~~mixed modes are not~~ (mixed modes
followed 2026-12-20, below).
`Scope.capture_logic` landed 2026-12-19, with pin-pattern triggers, an idle
qualifier in the device and a host-side hold-off across repeated captures
(`capture_logic_repeatedly`); its bench checks found the edge lands *before*
`TraceIntro` and LogicShot switches rate after the edge, not at it
(ARCHITECTURE). Hardware tests run with `--logic-bench`.

The UART decoder (`bitscope/uart.py`, D-0028) landed 2026-12-19, with the Uno
as an automated fixture (`bench/arduino/uart_burst`, `--uart-bench`). **Exit
criterion 1 is met:** known bytes decode exactly from the Uno at 9600,
19200, 38400, 57600 and 115200 in 8N1, and at 9600 and 115200 in 8E1 and
8N2. L0..L3 were never exercised at 5 V, because the fixture uses L4.
~~Whether 5 V on them is safe is still open.~~ Settled by the bench owner
from the card's 12 V rating (D-0034). VCD export (`bitscope/vcd.py`) landed
2026-12-19: a real Uno burst exported, read back by an independent reader
and decoded gives the bytes sent. `sigrok-cli` (built from source by the
bench owner) decodes a real exported Uno burst to the bytes sent, and
**criterion 2 is met**: PulseView, started with `-D` and importing that
file, decodes 0x20..0x5F then `DONE` (the bench owner, 2026-12-19). ~~Criterion 2
(PulseView decodes an exported VCD) waits on PulseView: sigrok's macOS
downloads crash on the bench host, and the bench owner will build it from
source as a separate project.~~ *Superseded the same day:* built and checked.

**Mixed capture landed 2026-12-20**: `Scope.capture_mixed`, with all six mixed
modes measured first (ARCHITECTURE, "Mixed capture, measured"). Both trigger
kinds work: analog on CHA or CHB, and logic on L0..L5. A logic pattern fires
only with the comparator trigger type. Limits shipped and recorded, as the
bench owner ruled (ship what works):
- L6 and L7 cannot trigger a mixed capture;
- with an analog trigger they are not captured at all, because their bits
  carry the comparators;
- the analog record lags the logic by 3 samples, which the driver corrects
  to ±1.

The bench found a warm-up capture consuming the trigger (JOURNAL C-47), and
the fix went in test-first. Hardware tests run with `--mixed-bench`.

---

## Phase 10 — GPI/GPO and pin-map investigation

**Entry:** Phase 9's logic capture, to observe pins. Issue 3.

**Work.** An investigation; it may produce no product code. Test the hypothesis
that GPO and GPI are the POD serial port (vendor registers `[12]`, `[13]`,
`[3d]`--`[3f]`; DECISIONS open questions). Route `OC1`, then `C1OUT`/`C2OUT`
and `OC4` through `vpMap` to a logic pin and see what appears. If the
comparator output reaches a pin, unit 1 has a trigger-out and Phase 11's shared
edge can come from it (D-0026). Measure the D6/D7 adjustable threshold. Never
`w` or `~`; one register at a time, restored; every exchange recorded.

### Exit criteria

- An ARCHITECTURE section on GPI/GPO and the pin map, with evidence, including
  what did *not* work.
- `docs/status.rst` moves the GPI/GPO question to Settled.

### Outcome

Not started.

---

## Phase 11 — Two-unit shared-trigger capture

**Entry:** Phase 8; the second unit calibrated in the units file; Phase 9's
logic trigger. Issue 4.

**Work.** Shared-trigger capture (D-0026): a helper arming both units, one
thread per unit, then firing the shared edge; the device's trace timestamps
exposed on each trace; each trace on its own unit's clock. Measure the skew
between units and the drift across a buffer, and cross-check unit 2's clock by
the ratio of the two units' timestamps over a shared periodic edge.

Three further ways to compare the two clocks, added 2026-11-21. Each measures
the same thing --- the ratio of the two clocks --- so they cross-check one
another rather than add precision. None is absolute: unit 2's clock comes out
`derived` from unit 1's, carrying unit 1's ~25 ppm.

- **Cross-generator.** Each unit's AWG drives one input on *both* units (A's
  generator to CHA of each, B's to CHB of each), grounds joined. A unit
  measuring its own generator learns nothing, since generator and sampler share
  its clock. Measuring the other unit's tone gives the ratio. The two units' readings
  are reciprocals, so their product equalling 1 is a consistency check, not a
  second measurement. No fixture needed. Use **sines** with
  `estimate_frequency_crossings`, not squares. A square's edge is located only to
  the nearest sample, and with two clocks tens of ppm apart that error drifts
  slowly across the record. It is a bias, which repetition does not average away.
- **One shared Arduino source.** A timer-driven Uno output, through 1 kΩ, into
  the same input on both units. The output comes from Timer1 hardware, never
  toggled in software, where interrupt jitter would land on the edges. Each unit
  measures the same signal; the ratio of the two readings is the clock ratio,
  and the Uno's own crystal error cancels. The same source also gives each unit
  its own reference-clock measurement, once the host clock is transferred onto it.
- **A coded timing source, for skew and drift.** The Uno emits a pattern of
  edges that does not repeat within a capture, from Timer1 hardware:
  - either PWM whose duty cycle steps every period (OCR1A, double-buffered by
    the timer, updated from the overflow interrupt),
  - or a maximal-length pseudo-random sequence.

  A periodic source cannot tell the units which cycle each one triggered on.
  Here every edge is identifiable by its place in the pattern, so the two
  units' edge lists match one to one. Fit unit B's edge times against unit A's:
  - the **slope** is the clock ratio;
  - the **intercept** is the trigger skew;
  - the **residual** is the jitter.

  All three come out of one capture pair, with the Uno's clock cancelling.
  Expected [unconfirmed]: the Uno's 16 MHz bears no simple ratio to the
  sampler, so edge quantisation varies from edge to edge and the fit resolves
  better than one sample. Analog CHA first; logic inputs once Phase 9 lands.

### Exit criteria

- Skew and drift measured and recorded in ARCHITECTURE with their evidence.
- The clock ratio from the cross-generator, shared-source and coded-source
  methods, and from each unit's own reference-clock measurement, agree within their stated
  uncertainties --- or the disagreement is recorded and explained.
- The helper refuses an uncalibrated unit unless told otherwise.
- Hardware tests run against two named units.
- Matrix, lint and docs green.

### Outcome

Not started.

---

## Parallel, non-blocking

Outreach to Bruce Tulloch for the Free Pascal source of `metachip/master/src/Library`
(see `RESEARCH_RESULTS.md` §4). Blocks nothing. If it lands it becomes a
cross-check on Phases 2–4, not a replacement for them.
