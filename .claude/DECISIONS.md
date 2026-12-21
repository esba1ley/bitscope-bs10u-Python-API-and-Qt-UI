# Decision Record

Newest first. Each entry: context, decision, consequences. Status is one of
`accepted`, `proposed`, `open`, `superseded`.

---

## D-0037 — Publish the documentation to GitHub Pages from main

**Status:** Accepted · 2026-12-21

**Context:** The Sphinx documentation was built only locally, with
`make -C docs html`. The repository is public, and v1.0.0 is released.

**Decision:** A GitHub Actions workflow, `.github/workflows/docs.yml`, builds
the docs on every push to `main` and deploys them to GitHub Pages, at
<https://esba1ley.github.io/bitscope-bs10u-Python-API-and-Qt-UI/>. The bench owner chose `main` over `develop`, so the site matches the
latest release and changes only when one is made.

The build is the strict one: `-n -W --keep-going`, as in
`make -C docs strict`. It calls `sphinx-build` directly against the
committed UML SVGs, rather than make, whose `uml` target needs PlantUML and a
macOS-pinned Graphviz.

**Consequences:**
- Docs written for unreleased work are not published until the next
  release.
- Because releases are the only commits on `main`, the workflow itself first
  reached `main` in a patch release (v1.0.1).
- A docs build that fails strictly blocks the publish rather than shipping
  broken pages.
- Pages must be enabled once in the repository settings (Source: GitHub
  Actions).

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

## D-0035 — Mixed capture ships what the hardware allows, with L6 and L7 limited

**Status:** Accepted · 2026-12-20

**Context:** The bench owner wanted both analog channels and all eight logic
inputs captured together, triggered on either analog channel or any logic
input. In analog modes the comparator triggers use bits 7 and 6 of the same
trigger pattern that selects L7 and L6 in logic mode. What those bits meant
in mixed mode was unknown until measured.

**Decision:** The bench owner ruled on 2026-12-19, before the measurements:
if bits 6 and 7 are the comparators in mixed mode, refuse L6 and L7 as
triggers there; and if the bench blocks anything, ship what works and record
the limit. The bench then showed (ARCHITECTURE, "Mixed capture, measured"):
- bits 6 and 7 are the comparators for triggering;
- in the captured data, under an analog trigger, they also hold the
  comparator outputs.

So:
- `capture_mixed` refuses L6 and L7 triggers by name;
- after an analog trigger, `LogicTrace.unavailable_pins` lists L6 and L7,
  and `pin()` and VCD export refuse them;
- a logic trigger or free-running captures all eight.

**Consequences:**
- A mixed capture can trigger on CHA, CHB or L0..L5, and loses L6 and L7
  only when the trigger is analog.
- Code that reads a pin from a mixed trace must expect a `ValueError` for
  L6 or L7 after an analog trigger, rather than receiving comparator bits
  as if they were pins.

---

## D-0034 — 5 V logic on D0..D3 (L0..L3) needs no divider

**Status:** Accepted · 2026-12-19

**Context:** PLAN Phase 9 required a divider on L0..L3 for any 5 V source
"until 5 V on them is confirmed". The pin map's `ANALG` option (D0..D3 only)
suggested those inputs reach analog-capable pins on the dsPIC. Nothing had
exercised them at 5 V: the UART fixture uses L4.

**Decision:** The pinout card shipped with the unit (a vendor source,
RESEARCH_RESULTS §7) rates every logic pin "Do not exceed 12V". The bench
owner ruled on 2026-12-19 that this settles it. 5 V sources go to any of
D0..D7 directly, keeping the 1 kΩ series resistor, which protects against a
pin that is accidentally an output and is not a level shifter.

**Consequences:** The divider requirement is retired; PLAN is amended in place.
5 V on L0..L3 is now permitted, not measured. The first bench that puts 5 V
there is still worth one glance at the readings. The `ANALG` path on D0..D3
(Phase 6's unexplored 12-bit input) is untouched by this ruling.

---

## D-0033 — Reference clock transfers to `time.monotonic()`, its rate measured by an NTP bracket

**Status:** Accepted · 2026-11-21

**Context:** The clock-transfer method used `time.time()` as the host reference,
because it is NTP-disciplined and `time.monotonic()` is not (JOURNAL C-21).
On 2026-11-21, while validating the rebuilt fixture on unit 1, a ten-minute run
on `time.time()` implied a clock 55 ppm low, outside the stored ±25 ppm. The two
host clocks disagreed by 58 ppm, and the wall clock's residuals were ten times
monotonic's. The 30-minute rerun recorded raw marks and showed the cause: NTP
stepped `time.time()` by ~12 ms in the middle of the run. Disciplined is not
the same as steady; the discipline is applied in steps and slews at moments the
measurement does not choose.

**Decision:** Fit the marks on `time.monotonic()`, which is never adjusted, and
correct that fit by monotonic's rate against NTP, measured by five `sntp`
queries before the run and five after (`clock_transfer.py --reference monotonic
--ntp-server <server>`). Both host clocks are still fitted and recorded. The
bench owner chose monotonic; the bracket is what makes it traceable.

**Consequences:** The host link is good to ~2.4 ppm over 30 minutes, from the
queries' stated errors, and ~1.2 ppm over an hour. It no longer depends on when NTP
chooses to act. `sntp` is read-only and needs no privileges. Monotonic alone
ran 4.32 ppm slow over the run, so dropping the bracket would leave an unbounded
bias of that size; the bracket is required, not optional polish. Rejected:
`time.time()` alone (shown unsafe); monotonic alone (unbounded, which is C-21's
point); `time.time()` with step detection (needs a model of how the system
applies NTP corrections, and discards data). A network path asymmetry constant
across the run cancels in the bracket and is not covered. Evidence and budget:
ARCHITECTURE, "Primary clock, re-measured (2026-11-21)"; `docs/clock.rst`.

---

## D-0032 — ~~A channel's volts are absolute only if its gain and offset are both trusted~~ Volts are absolute only if every constant carrying them is trusted *(amended 2026-11-15)*

**Status:** Accepted · 2026-11-14 · amended 2026-11-15

**Context:** `corrections_for` set a channel's `is_absolute` from its gain
alone. With per-unit constants (D-0029), a unit whose entry has a measured
scale and gains but no measured offsets would report absolute volts while
applying another unit's offsets, about 5 mV.

**Decision:** A channel reports `is_absolute` only when its gain **and** its
offset are trusted.

**Consequences:** "Absolute" now vouches for zero as well as scale. No change
for unit 1, whose offsets are `derived`. Bringing up a unit needs the grounded
`channel --zero` pass on each channel before its volts read absolute. Rejected:
keeping the gain-only rule and documenting that "absolute" does not cover the
offset --- a flag whose meaning needs a footnote is the problem D-0020 exists
to prevent. Spec: `.claude/specs/2026-11-14-per-unit-calibration-design.md`.

**Amendment (2026-11-15, after the final review): the converter too.** The
rule above stopped at the channel. ~~`calibration_for` sets
`ConverterCalibration.is_absolute` from `converter_scale_v` alone.~~ It now
requires `converter_scale_v`, `converter_offset_v` **and**
`converter_bottom_limit_v` all trusted --- every converter constant that carries
volts; `converter_lo_min` and `converter_hi_max` are register codes. A unit
whose entry measured the scale but left the offset `TYPICAL` would otherwise
report absolute volts with another unit's offset in them, the same gap the
channel rule closed. No change for unit 1, whose three are all trusted. The
hardware tier computes its expectation by the same three-constant rule.

---

## D-0031 — Resolve unit identity through the link; cache the model on the VM

**Status:** Accepted · 2026-11-14

**Context:** `capture()` and `start_waveform()` read constants through
`vm.model()` on every call (`capture.py:647`, `generator.py:185`), bypassing
`Scope`. Per-unit constants resolved in `Scope` alone would leave the clock
wrong on exactly the paths that use it.

**Decision:** The FTDI serial travels with the link: `SerialLink`,
`Transport`, and `FakeLink`/`RecordingLink` all expose `serial_number`.
`VirtualMachine.model()` resolves revision, serial and units file once and
caches the result; `model(refresh=True)` re-identifies. Discovery excludes
FTDI devices whose manufacturer string is present and not `METACHIP`, and more
than one BitScope with no port or serial named raises `AmbiguousDeviceError`.

**Consequences:** `capture.py` and `generator.py` need no change, and each
capture saves a `?` round trip. An edit to the units file is not seen until
the device is reopened or refreshed. ~~Every scripted test that encodes one `?`
per `model()` call changes.~~ *(Corrected below.)* Rejected: passing constants
explicitly into `capture()` and `start_waveform()` (widens two public
signatures to fix a lookup); resolving in `Scope` only (leaves the clock
wrong).

**Amendment (2026-11-15), as implemented.**

- **No scripted test changed.** Every scripted exchange encodes at most one
  `?`, and the first `model()` call still sends it; the ~35 the plan counted
  were literals in `test_transport.py`, not repeated identifications.
- **`Scope(port, serial=...)` is a `ValueError`**, as is `serial` with `vm`.
  Choosing a unit two ways either ignores one or contradicts it; refusing is
  the same reasoning as refusing to guess between two units.
  `AmbiguousDeviceError` subclasses `NoDeviceError`, so existing handlers,
  the GUI worker's included, still catch it.
- **`SerialLink` looks the serial up before opening the port**, best-effort
  and matching device nodes by `os.path.realpath`. Looking it up after the
  open leaked an open port when enumeration raised, which pyserial does on
  Linux when a sysfs attribute vanishes mid-scan; a failed lookup now yields
  `None`, never a failed open.

---

## D-0030 — `Provenance.TYPICAL` for constants not established on this unit

**Status:** Accepted · 2026-11-14

**Context:** An unrecognised unit should still convert counts and ticks, but
nothing about it has been measured. `PROVISIONAL` already means a caveat on
*this unit's own* measurement.

**Decision:** Add `Provenance.TYPICAL`, "representative of the model, not
established on this unit", not in `TRUSTED`. Every unit-level constant in
`models.py` becomes `TYPICAL`: the clock at the vendor's nominal 40 MHz, the
rest at unit 1's values with a note saying so. A units file may not use it.

**Consequences:** Both "absolute" flags read `False` for a unit with no entry,
through the existing `.trusted` checks. Code can tell "measured elsewhere"
from "measured here with a caveat", which the units-file validator and the
"unknown serial" tests depend on. Cross-reference D-0020, whose `MEASURED`
means "on this unit". Rejected: reusing `PROVISIONAL`.

---

## D-0029 — Per-unit constants live in a units file keyed by FTDI serial

**Status:** Accepted · 2026-11-14

**Context:** A second BS10U is arriving. Constants are keyed by the revision
string alone (`MODELS = {"BS001003": ...}`), and both units report `BS001003`,
so the second would silently inherit the first's `MEASURED` clock and voltage
constants and report both "absolute" flags `True`. D-0020 defines `MEASURED` as
"on this unit"; the storage never could say which unit. The only per-unit
identity the device exposes is the FTDI serial (the `<serial>` in
`/dev/cu.usbserial-<serial>`); the `?` reply is identical across units, and the
EEPROM is unprobed (D-0012).

**Decision:** Unit-level constants (clock, converter scale and window, channel
gains and offsets) move out of `models.py` into a YAML **units file keyed by
FTDI serial**, read from `$BITSCOPE_UNITS`, falling back to
`~/.config/bitscope/units.yaml`. The bench owner's units are versioned in the
repository at `bench/units.yaml` and selected with the environment variable.
`models.py` keeps model-level values only. An unrecognised unit still works, but
reports both flags `False`. The calibration spike writes the file rather than
printing lines to paste. Detailed design is Phase 8's spec.

**Amendment (2026-11-14), the same day.** The library is **ruamel.yaml**
(`>=0.18`, `YAML(typ="rt")` only), not PyYAML as first written below. The file
is curated by hand and edited by the calibration spike, and PyYAML's dump drops
every comment on a rewrite; ruamel.yaml round-trips them, and rejects duplicate
keys by default (`DuplicateKeyError`), which PyYAML silently resolves to the
last value. The loader converts its `CommentedMap`/`ScalarFloat` results to
plain types before building constants, so no ruamel type reaches
`DeviceModel`. Comments are welcome in the file, but evidence the driver
checks still belongs in fields. Verified on 0.18.14 and 0.19.1, the versions in
the three test environments.

**Consequences:** ~~PyYAML~~ ruamel.yaml (see the amendment) becomes a dependency. Evidence that today lives in
free-text notes gains structured fields, and stays in git. A user without a
units file --- including the bench owner without the variable set --- sees
uncalibrated axes, which is correct and must be documented rather than worked
around. Rejected: an in-repo dict keyed by serial (everyone else's unit falls
back to uncalibrated with no way to fix it short of editing the package);
package data plus a user override (a precedence rule nobody needs yet); reading
calibration from device EEPROM (unprobed, and D-0012 stands).

---

## D-0028 — Decode UART natively; reach every other protocol through VCD

**Status:** Accepted · 2026-11-14

**Context:** Logic capture is being brought up, and the bench owner wants
serial messages decoded. sigrok's `libsigrokdecode` has over a hundred
decoders, but it and they are **GPL-3**; this package is MIT.

**Decision:** Write a UART decoder in `bitscope` from the protocol definition
alone --- sigrok's decoders are not consulted --- and add VCD export, so
PulseView and `sigrok-cli` can decode anything else **as separate programs**.

**Consequences:** UART decoding is available from Python and testable against
an Arduino sending known bytes; every other protocol costs one file export.
Importing `libsigrokdecode`, or adapting any decoder from it, is ruled out: it
would bring GPL terms into the package. A native decoder for a second protocol
is a new decision, not an extension of this one. Rejected: export only (no
decoding from a REPL or a test); native UART, I²C and SPI at once (three
decoders before one has met the bench).

---

## D-0027 — v1.1 sequencing, and where it is tracked

**Status:** Accepted · 2026-11-14

**Context:** Four pieces of work arrived together: per-unit calibration,
logic capture with UART decode, GPI/GPO probing, and two-unit capture. The
second unit is about a week out, and per-unit calibration must be in place
before it is plugged in. The repository has no remote, so the commit
convention's `#<issue>` has nowhere to point.

**Decision:** Order the work as PLAN Phases 8 (per-unit calibration), 9 (logic
capture, UART decode, VCD export), 10 (GPI/GPO and pin-map investigation) and 11
(two-unit capture). Logic capture surfaces in the driver API first; a GUI logic
view is a later milestone. Issues are numbered in a local `.claude/ISSUES.md`,
and branches cite them (`ft/esbailey/issue-N-...`).

**Consequences:** Phase 8 needs no bench and can finish before the unit
arrives. Phase 10 depends on Phase 9's capture to observe pins; Phase 11
depends on 8 and on 9's logic trigger. Issue numbers are local and would need
re-mapping if the repository is ever published with a tracker.

---

## D-0026 — Two units synchronise by shared trigger only; no hardware mods

**Status:** Accepted · 2026-11-14

**Context:** Two units cannot share a sample clock or a trigger line: there is
no clock input, and the trigger source is CHA or CHB only. A hardware
modification (feeding both from one oscillator) might be possible, depending on
whether the primary reference is a crystal or a can, which the board photographs
cannot resolve.

**Decision:** No teardown and no modification. Two-unit operation is
**shared-trigger capture**: one edge into both units, each triggering on its
own comparator and sampling on its own clock, with each unit's measured clock
giving its own time axis.

**Consequences:** Alignment is to about one sample, and the units drift by
their clock difference --- up to 200 ppm against the 100 ppm rating each, so
both clocks must be measured. Phase-coherent sampling across units is out of
reach on this hardware. If Phase 10 finds the comparator output (`C1OUT`) can be
routed to a pin, the shared edge can come from unit 1 itself rather than an
external source; that is still this decision, not a reversal of it.

**Amendment (2026-11-14), the same day.** The context above was written from
photographs of the wrong board. Sigrok's photographs of a BS10U Rev 2.1 settle
it: the reference is a **20.000 MHz crystal** (Y1) on the dsPIC's oscillator
pins, not an oscillator module. A shared clock would mean driving the
oscillator input from outside and depends on how the firmware configures the
oscillator --- harder than swapping a can, and still declined.

---

## D-0025 — Persistence lives per view, and fades by half-life

**Status:** Accepted · 2026-10-14

**Context:** `XYView` had persistence with its depth and opacity baked into the
source --- `GHOSTS = 24` and a flat 0.25, neither reachable from the UI --- and
the scope view, where jitter and a glitch that fires once in fifty captures are
exactly what a trail is for, had none. Putting it on all three curve views
raised two questions with real alternatives: where the controls live, and how
the trail fades. Cursors were added to the same milestone at the bench owner's
request (2026-09-28) because they land in the same place: each view's control
bar.

**Decision:** Each curve view owns its own `PersistenceTrail` and
`CursorOverlay` and carries their controls in a second row of its own control
bar. The trail fades exponentially, by a **half-life in captures**, rather than
as a linear ramp to zero across the depth.

**Consequences:** The depth and the fade rate become independent. A half-life
says how fast a trace dims however many are kept, whereas a ramp is defined over
the whole trail, so changing the depth would re-scale the brightness of
everything already on screen --- a control that silently reaches into a
measurement already being looked at. The cost is that the curve asymptotes: the
oldest frame is never quite invisible, and what removes it is the depth. Fade
*off* sets every ghost to the flat 0.25.

**Amendment (2026-10-14).** The sentence above originally continued "...so the
display this replaced is still reachable", comparing the new flat opacity only
to its own default rather than to what `XYView._add_ghost` actually drew
before persistence became configurable: `pg.mkPen(..., alpha=40)` *and*
`setOpacity(0.25)` together, an effective opacity near 0.039
(`(40 / 255) * 0.25`). Fade off is about six times brighter than that, not a
reproduction of it. The brighter trail is almost certainly the better choice
--- 0.039 was barely visible --- but the record must not assert a
non-regression that was never checked.

Nothing went into `ThrottledView`, which stays a small contract that does not
import pyqtgraph --- the waterfall would otherwise inherit machinery it must not
use. **Rejected: a single shared persistence panel in the side column.** It
contradicts the per-view control bars every other display uses, would fight the
column's 300 px fixed width, and would have to name which view it was acting on;
the control belongs beside the plot it changes.

**Persistence and cursors were both kept off the waterfall** (2026-09-28, bench
owner). It is already a history display, so a trail there would stack a history
on a history, and its data is an image rather than a curve, so a cursor on it
needs a second implementation against pixels. Recorded here rather than left as
an omission; `PLAN.md`'s M5 outcome carries it as a criterion deliberately unmet.

**The drag cursors never snap to samples and the hover readout always does**,
which is one rule, not two. A cursor is the operator's instrument placed
deliberately: snapping would quantise the measurement to the sample grid and
make Δ a function of the sample rate, so the same gap between the same two
features would read differently at 2 MSa/s and at 200 kSa/s. Hover is the
opposite --- it names a measurement that was actually taken, so it must land on
one. **Rejected: snap-to-curve drag cursors**, the familiar behaviour on some
bench scopes, for that reason. The two readouts share one label, joined by a
separator, rather than occupying two: a view has one thing to say about where
the pointer and the cursors are, and two labels would compete for the same
glance.

## D-0024 — The GUI opens on a usable window, not the widest one

**Status:** Accepted

**Context:** `ChannelPanel.set_limits` ended by calling `select_widest`, so
connecting an instrument replaced the panel's own `-1 … +4.5 V` default with the
widest window the device can reach. That window's bottom sits in the converter's
saturation knee, where the affine model in `ConverterCalibration` is a straight
line through a curve — the case ARCHITECTURE records under "Converter
saturation" and CLAUDE.md summarises as "never calibrate at the widest input
window". The GUI was therefore opting every fresh session into the least
accurate setting the instrument offers, without saying so. Reading a unipolar
0 … 3.3 V source through it, the displayed trace ran −0.247 … +3.146 V: a signal
that cannot go below ground, shown going a quarter of a volt below ground, with
its span 2.9 % wide.

**Decision:** `set_limits` bounds the window and nothing else. The spin boxes'
`setRange` still pulls a selection that has become unreachable back inside,
which is the only adjustment connecting justifies. Reaching the widest window
stays available through the **Widest** button, which is now the only thing that
selects it.

**Consequences:** The default view is accurate to the ~2 % the voltage reference
contributes rather than to 5 %, and a unipolar signal reads as unipolar. It can
clip: the default window is narrower than the device's range, so a signal
outside `-1 … +4.5 V` is flat-topped until the user widens it. That is the
intended trade — clipping is visible and self-explaining, whereas a 0.15 V shift
is neither, and it took bench measurement against a known source to notice.

Rejected: keeping the widest default and correcting for the knee in
`ConverterCalibration`. The knee is a curve; modelling it means a second fit and
a second set of measured constants, for a window whose resolution is the
coarsest available anyway. Also rejected: warning in the UI while leaving the
default alone — a warning that fires on every connect is one nobody reads.

## D-0023 — A channel this device lacks raises `KeyError`, not `ValueError`
**Status:** accepted · 2026-09-21

**Context.** D-0022 moved what a bad channel name meets first. `Scope.capture`
now unapplies the window through each captured channel's correction *before*
anything reaches `bitscope.capture.capture`, so the descriptive
`ValueError("channels must be from 'A', 'B'; got ['C']")` that layer raises is
no longer reachable from the instrument API: a mistyped channel hit a dict and
came back as a bare `KeyError: 'C'`, naming nothing.

**Decision.** Route those lookups through the existing `Scope.correction`
accessor and keep its error type. At the `Scope` layer a channel that does not
exist raises **`KeyError`**, naming the channels that do; a channel that exists
but is used wrongly — not among those captured, named twice, or no channel at
all — keeps raising **`ValueError`**. Both are pinned by tests in
`tests/test_scope.py`.

**Alternative rejected: translate back to `ValueError`** to preserve the type
this call raised before the branch. It needs either a second copy of
`capture()`'s channel validation inside `Scope`, or a catch-and-retype around
the lookups — two places to keep in step for a cosmetic match. It would also
make one mistake answer differently depending on which method saw it:
`scope.correction("C")` raises `KeyError` and always has, as does
`TraceSet["C"]`. A channel name indexes a per-channel mapping everywhere else
at this layer.

**Consequences.** A caller catching `ValueError` around `capture()` for a
mistyped channel now sees `KeyError` — a real behaviour change, small and
deliberate. The distinction is worth having on its own: "no such channel"
and "that channel cannot be used this way" are different mistakes with
different fixes. `KeyError`'s `repr` quotes the whole message at a REPL, which
is uglier than `ValueError`'s; `TraceSet.__getitem__` already accepted that.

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

## D-0021 — Anchor the voltage scale on the regulator rail, not the 5 V logic high
**Status:** accepted · 2026-09-20

**Context.** The bench Arduino offers two candidate voltage references: a 3.3 V
regulator rail and a nominally 5 V logic high. They disagree by **2.09 %**, so
at most one can be right, and which one is chosen skews every voltage this
driver reports.

**Decision.** Anchor on the 3.3 V regulator rail, with ground confirming the
offset. Record the resulting scale as `MEASURED` with the reference and its
~2 % uncertainty named in the note.

**Why the rail wins, on evidence rather than preference.** The converter is
linear to 1.1 % (established in Phase 4 without needing any voltage reference),
so three known points must be collinear. Ground, the rail and a true 5.000 V
logic high are not: the slopes are 0.99641 and 0.93777. Ground is certain and
the rail is actively regulated, so the pair stands and the logic high is the odd
one out — its true level is 4.905 V, which is what an AVR output high on
USB-derived V_CC actually is. A nominal rating is not a measurement.

**Consequences.** Every reported voltage is ~2 % different from what anchoring
on the nominal 5 V would have given, and the driver now reports that logic high
as 4.88 V rather than 5.00 V. Anyone expecting 5.00 V there will think the
driver is wrong; it is the board that is not at 5 V.

~~The scale is good to about 2 %, entirely the rail's tolerance~~ *(superseded
2026-12-21 by D-0036: re-anchored to a meter; the rail was 0.64 % off)* — this is an
anchor, not a precision calibration, and `is_absolute` should be read as "tied
to something outside the instrument", never as "accurate". One meter reading
replaces the 2 % with the meter's accuracy and changes nothing structural: the
model is fitted and only `k` moves.

**Alternative rejected.** Anchoring on the 5 V rail, as originally asked for.
It would have been self-consistent and wrong by 2 %, and nothing in the driver's
own output would ever have revealed it — the error is a pure gain, so every
ratio, shape and relative measurement would still have looked perfect.

**Confirmed by measurement, not left as inference.** The 5 V rail was then put
on a channel directly. It reads 4.8151 V against the logic high's 4.8217 V, a
difference of 7 mV: the logic high merely follows that rail and was never a
separate reference. The rail is also 90x noisier than the regulator (18 mV
against 0.2 mV) and drifted 71 mV, 1.5 %, within one session, while the
regulator held to 3 mV. For it to be a true 5.000 V the regulator would have to
sit at 3.427 V, about 4 % out of spec. The linearity argument alone was enough
to decide this; the direct measurement now agrees with it. Numbers in
ARCHITECTURE, "Absolute voltage scale".

---

## D-0020 — Broaden `Provenance.MEASURED` to cover an external reference
**Status:** accepted · 2026-09-20

**Context.** `MEASURED` was documented as "read directly off this unit's
registers". The primary clock rate cannot be read off any register --- the PLL
prescale and multiplier can, but the oscillator *input* frequency cannot --- so
it is establishable only against an external standard. That is stronger
evidence than a register read, not weaker, but it did not fit the stated
meaning, and stretching the meaning silently is how a provenance system stops
being worth having.

**Decision.** Broaden the docstring to "established by direct measurement on
this unit", covering both a register read and a measurement against an external
reference, and require the note to say which. Where an external reference was
involved the note must also carry the uncertainty, because unlike a register
read the value is not exact.

**Alternatives rejected.**

- *A new `TRACEABLE` provenance.* More precise, but it adds an enum member and
  touches every consumer and its tests for the sake of one constant. Worth
  revisiting if a second externally-referenced constant appears --- the voltage
  scale will be one, so this may not survive long.
- *Use `DERIVED`.* It means "computed or inferred from measured values", which
  describes derivation from the device's own constants. It would misdescribe a
  measurement against an outside standard.

**Consequences.** `MEASURED` now spans two kinds of evidence, so the note
carries more weight than before. `TRUSTED` membership is unchanged, so
`require()` and the `volts_are_absolute` / `seconds_are_absolute` flags behave
exactly as they did. See ARCHITECTURE, "Primary clock, measured".

**Cross-reference (2026-11-15).** "On this unit" is now enforced by storage:
unit-level constants live per serial in a units file (D-0029), and a value
measured on another unit is `TYPICAL` (D-0030), not `MEASURED`.

---

## D-0019 — Estimate calibration frequencies from crossings, not an FFT peak
**Status:** accepted · 2026-09-20

**Context.** `spike/calibrate_absolute.py` estimated frequency by interpolating
a parabola through an FFT peak. Swept across a full bin against synthetic
signals of known frequency, that estimator is wrong by up to **264 ppm**
depending on where the tone happens to fall within a bin. It is a *bias*, not
scatter, so repeating the capture cannot average it away. The constant being
derived from it is good to about 25 ppm, so the estimator would have dominated
the error --- and done so invisibly, since nothing in the output looks wrong.
On the bench the two estimators disagreed by 141 ppm on identical records.

**Decision.** Add `estimate_frequency_crossings` to `bitscope/analysis.py` and
use it for calibration. Leave `estimate_frequency` untouched for the GUI
readout and the spectrum view.

Fit *all* rising crossings rather than differencing the first and last: an
ideal square edge carries no slope to interpolate, so any single crossing is
known only to within a sample, and only averaging recovers the accuracy. That
choice alone cut per-capture scatter threefold on the bench.

**Alternatives rejected.**

- *Fix the FFT interpolator instead.* The exact three-point Hann formula was
  tried and measured **worse** (500 ppm worst case) as implemented here. A
  correct one exists, but it would still be bin-dependent and would need its own
  validation against known signals --- which is the work anyway.
- *Replace `estimate_frequency` outright.* Crossings are the worse estimator on
  a noisy or multi-tone record, which is precisely the live-display case. Two
  estimators with docstrings saying which is for what beats one that is wrong
  half the time.

**Consequences.** Two estimators to choose between, and a reader must pick
correctly --- mitigated by each docstring naming the other and the conditions.
The FFT estimator's bias is now documented rather than latent. Numbers in
ARCHITECTURE, "Primary clock, measured".

---

## D-0018 — Frequency-analysis defaults chosen against the obvious ones
**Status:** accepted · 2026-09-13

**Context.** Two defaults in `bitscope/analysis.py` differ from what a reader
would reasonably expect, and both look like oversights until the measurement is
seen. Recorded so that neither is "fixed" by someone who has not measured it.

**Decisions.**

*Baseline removal defaults to `"constant"`, not `"linear"`.* MATLAB's `detrend`
removes a linear trend by default, so the obvious choice is linear. It is wrong
here: a straight line fitted to an oscillating record has a non-zero slope
because it is fitting the *waveform*, not a trend, and subtracting it injects a
ramp --- which is broadband low-frequency energy. `"linear"` remains available
and genuinely wins when a baseline wanders.

*Log resampling uses peak-hold, not averaging.* High in the band many FFT bins
share one column of the waterfall. Averaging them buries a narrow line among
quiet neighbours, which is the one thing a spectrum display exists not to do.
Peak-hold is what a spectrum analyser's detector does.

**Consequences.**

- Both are exercised by tests that assert the *measured* difference, not the
  code path, so changing the default fails loudly rather than silently
  degrading a display.
- The numbers are in `ARCHITECTURE.md` under "Frequency analysis" and are not
  repeated here.

## D-0017 — Archive the vendor VM documentation verbatim, under its own licence
**Status:** accepted · 2026-09-13

**Context.** BitScope's web presence went dark after 2025-09, but
`docs.bitscope.com` was still serving "The BitScope Virtual Machine" --- the
authoritative description of the protocol this driver speaks, and the only
vendor statement of the register map. It could go at any time. The whole
project exists because vendor material became unavailable once already.

**Decision.** Archive it in `reference/bitscope-vm-docs/`, as the **original
bytes**, with a plain-text rendition generated by a committed script.

**Why bytes and not prose.** Two reasons that point the same way.

*Licence.* The page is CC BY-NC-ND 4.0, © MetaChip Pty. Ltd. The ND clause
permits redistributing the *unmodified* work; a rewrite or a hand-made summary
would be a derivative and would not be permitted. A verbatim copy with the
copyright notice is precisely what the licence allows.

*Accuracy.* This project's corrections log is largely a history of register-map
and encoding errors. Hand-transcribing 90 rows of register table would have
been the single worst way to create a reference. The text rendition is
mechanical and regenerable, so a value in it cannot differ from the vendor's
except through a bug in a script anyone can re-run and diff.

**Consequences.**

- **That directory is not MIT.** `THIRD_PARTY_NOTICES.md` states the NC and ND
  implications: a commercial user of this repository may not redistribute it,
  though the driver stays MIT to them. This is *different terms from the rest of
  `reference/`* --- the BitScope Library Software Licence covering `bitlib.h` is
  an Ms-PL reword that does permit derivatives, and does not cover the docs.
- **Nothing in `bitscope/` is derived from its text.** It is cited, not quoted.
- The archive is **load-bearing**, not decorative:
  `tests/test_registers_match_vendor_docs.py` checks the driver's register table
  against it on every run, so the two cannot drift and the archive cannot be
  deleted unnoticed.
- It supersedes `scopething` as the primary protocol reference, and confirms the
  register table inherited from it. The comparison and its numbers live in
  `ARCHITECTURE.md` under "Register map", where the other measured facts are;
  they are not repeated here. D-0002's attribution stands regardless --- where
  the table came from is a fact about history, not about correctness.
- It does **not** supersede D-0004. Like `bitlib.h`, the page is family-wide;
  per-model capability is still probed at runtime.

## D-0016 — GUI control travels by signal, never by named-slot invocation
**Status:** accepted · 2026-09-13

**Context.** The GUI thread has to ask the worker thread to do things:
reconfigure, capture, run, stop, shut down. Qt offers two ways to cross that
boundary --- `QMetaObject.invokeMethod` with the slot's name, or a signal
connected to the slot.

**Decision.** Signals, exclusively.
`AcquisitionController` declares one private signal per control path and
connects each to the worker's slot in its constructor.

**Why.** `invokeMethod` resolves the slot by name at run time. When it fails ---
a rename, an argument type it cannot marshal --- it returns `False` and delivers
nothing, raising nothing. That happened here: `shutdown` was never delivered,
the thread never quit, `wait()` timed out, `terminate()` followed, and the
observable symptom was a segfault in an unrelated event loop. A signal
connection is validated where it is written.

**Consequences.**

- `AcquisitionController` is a `QObject` rather than a dataclass, since only a
  QObject can declare signals. It also parents the `QThread`, so the thread
  cannot be collected while the worker still has affinity to it.
- One connection is deliberately **direct**: `worker.finished -> thread.quit()`.
  The QThread object lives on the GUI thread, so a queued connection would post
  `quit()` to a loop that `shutdown()` is blocking inside. `QThread.quit()` is
  thread-safe, so a direct call from the worker is correct.
- Timers are owned by the worker and created on its thread, not
  `QTimer.singleShot`, so that none is left pending when the thread exits.

See `JOURNAL.md` C-14.

## D-0015 — The persistence display draws lines, not a density heatmap
**Status:** accepted · 2026-09-13

**Context.** D-0014 planned the persistence display as a 2D density histogram
(`PersistenceAccumulator`) rendered as a heatmap. Producing the documentation
figures for it exposed what that costs in practice.

A histogram's fidelity depends on how its grid resolution compares with the
sample rate, and the comparison changes as the operator zooms. Two defects both
traced to that single coupling:

- Time was clipped to the window like voltage was, so a trace longer than the
  view piled 96 % of its samples into two edge columns. Since `normalised()`
  divides by the grid maximum, the real data rendered below 1 % brightness ---
  a black image.
- Spans were joined on the voltage axis but not the time axis, so zooming in
  until the grid outresolved the sample rate broke each trace into vertical
  stripes with gaps between them.

**Decision.** Draw every capture as a **line at low opacity** and let them
accumulate optically. Both approaches make brightness mean frequency of
occurrence; the line overlay keeps each capture continuous at any zoom, with no
dependence on grid geometry at all.

**Consequences.**

- `PersistenceAccumulator` stays in `bitscope/analysis.py`. Both defects above
  are fixed and covered by tests, and it remains the right tool when a *numeric*
  density is wanted rather than a picture. It is no longer what M5 renders.
- M5 becomes a line-overlay view with a configurable capture depth and opacity,
  which is also simpler: pyqtgraph draws N `PlotDataItem`s with alpha directly.
- The documentation figure is a line overlay, generated from real captures with
  the generator dithered +/-5 % in frequency and amplitude --- a static signal
  demonstrates nothing, since a persistence display exists to show variability.

## D-0014 — GUI stack, scope and threading
**Status:** accepted · 2026-09-13

**Context.** A real-time oscilloscope GUI (Phase 7) needs a toolkit, a plotting
layer, a concurrency model and a scope boundary. Each has a wrong answer that
would be expensive to undo later.

**Decisions.**

*Toolkit: **PySide6**.* It is LGPL, so the GUI stays MIT under D-0010. PyQt6 is
GPL-or-commercial and a distributed GUI built on it would have to be GPL. PyQt6
6.9.1 was already installed on the development machine and PySide6 was not,
so this cost an install --- accepted deliberately rather than drifting into a
licence change by convenience.

*Plotting: **pyqtgraph**.* matplotlib is a plotting library, not a real-time
display; it cannot drive a waterfall or a persistence accumulator at
interactive rates. Existing matplotlib code in `spike/` stays where it is, for
static analysis figures.

*Concurrency: **a worker thread**, exactly as D-0008 specified.* The `Scope` is
constructed *inside* the worker thread, never handed across one, and the GUI
thread never touches `Scope`, `VirtualMachine` or `Transport`. Free-run re-arms
via `QTimer.singleShot` rather than a loop, so settings changes can be delivered
between captures. No asyncio is retrofitted.

*Analysis lives **outside** the GUI package,* in `bitscope/analysis.py`, pure
numpy and free of Qt. It is the part worth testing hard, it is useful from a
REPL, and keeping it separate stops analysis logic accreting inside widgets.

*Scope: oscilloscope plus the three new displays.* Logic analyzer and protocol
decode need logic capture, deferred by D-0009.

*Eye display: **persistence only**.* A density heatmap of many triggered
captures, which needs no knowledge of the signal. A symbol-folded eye diagram is
the same histogram with a wrapped time axis and can be added later; it requires
a symbol rate the user must supply.

**Consequences.** `bitscope` gains an optional `[gui]` extra and must keep its
core import free of Qt --- asserted by a test. The GUI is built against a
pre-1.0 driver whose voltage and time axes are not yet traceable (D-0013), so it
must surface `volts_are_absolute` and `seconds_are_absolute` rather than
present provisional numbers as measurements.

---

## D-0013 — v1.0 is gated on both axes being traceable
**Status:** accepted · 2026-09-13

**Context.** Phase 5's remaining exit criterion is a `v1.0.0` tag. Everything
else is done: the API, the tests, the docs, and the 3.11/3.12/3.13 matrix. But
`Trace.volts_are_absolute` and `Trace.seconds_are_absolute` both report `False`
--- the voltage scale rests on an assumed generator amplitude and the time base
on a clock rate inherited from a BS05.

**Decision.** Do not tag `v1.0.0` until both report `True`. *Satisfied: both report `True` for unit 1 since 2026-09-20, volts to about ±0.5 % since 2026-12-21 (D-0036); v1.0.0 tagged 2026-12-21.*

**Rationale.** A 1.0 is a claim about fitness, and an instrument driver whose
volts and seconds are both explicitly uncalibrated does not meet it. The
alternative --- tagging now with the caveat documented --- puts the burden on
every future reader to notice a warning rather than on us to finish the work,
when the work is one bench session.

**Consequences.** The tag waits on hardware, not on code. Each axis needs one
measurement against a reference: a DC source read with a multimeter, and an
external frequency source. `spike/calibrate_absolute.py` reduces each to a
single command and prints the corrected constants, because in both cases the
model structure is already fitted and only a scalar is missing. Until then the
project stays on `develop` at 0.1.0 and the README states the position plainly.

---

## D-0012 — EEPROM is not probed; the write opcode is guarded
**Status:** accepted · 2026-09-12

**Context.** Phase 2 as planned included a read-only EEPROM sweep to settle
whether per-unit calibration constants live on the device. Auditing the opcode
set first turned up a hazard: `r` reads EEPROM and `w` writes it, both as
single characters, and `EepromAddress`/`EepromData` survive `!`. A stray `w`
therefore writes stale data to a stale address, irreversibly. Neither reference
implementation ever issues either opcode and no specification for this VM
generation survives, so there is no way to predict what a write would do.

**Decision.** Do not probe EEPROM. Guard the write opcode instead:
`Transport` refuses any command containing `w` unless constructed with
`allow_destructive=True`.

**Rationale.** It is the only irreversible operation in the phase and it is not
on the critical path — D-0002 already established that Phase 4 calibrates by
self-measurement regardless of what the device stores. Reading alone is
probably harmless, but "probably" is doing real work in a sentence about the
one action that cannot be undone.

**Consequences.** `eeprom_contents` stays `UNKNOWN` in the model table with the
reason recorded, so Phase 2's second exit criterion is **deliberately unmet**
rather than quietly dropped. The guard is a denylist of one known-destructive
opcode, not a proof of safety: we do not have the full opcode set, so an
undocumented destructive command could still exist. Separately, `encode_writes`
is *structurally* incapable of emitting `w` — it produces only hex digits and
`@ n z s [` — which is asserted by a test over every register.

---

## D-0011 — UML 2.0 in PlantUML, with a pinned Graphviz
**Status:** accepted · 2026-09-12

**Context.** The protocol has several counter-intuitive properties -- the
exact-length echo read, `\r`-framing with an empty leading field, `!` not
clearing registers -- that prose describes poorly and a diagram describes well.

**Decision.** Maintain a UML 2.0 set in `docs/uml/` as PlantUML sources with
committed SVG renders: component, class, two sequence, state machine, activity.

**Consequences.** Diagrams can drift from code; they are committed rendered so
documentation reads without a toolchain, which makes drift invisible until
someone looks. Mitigated only by habit for now. The build pins Graphviz rather
than resolving it from `PATH`, and verifies its own output, because PlantUML
fails *quietly* into a valid-looking file — see JOURNAL C-11.

---

## D-0010 — The project is licensed MIT
**Status:** accepted · 2026-09-12

**Context.** D-0002 obliges us to carry upstream notices; it does not constrain
our own licence. The BitScope Licence V1.1 copyleft clause binds derivatives of
*their* code, and we incorporate none — `bitlib.h` is read as specification
(D-0004), not compiled against.

**Decision.** MIT, in `LICENSE`, copyright Erik S. Bailey.

**Consequences.** MIT does not relicense the inherited material and does not
need to. The register table in `bitscope/registers.py` is derived from
`jonathanhogg/scopething` and that derived portion remains under BSD-2-Clause;
the combined work is distributed under MIT with the upstream notice retained, as
BSD-2-Clause clause 1 requires. `THIRD_PARTY_NOTICES.md` records which file
carries what, and `license-files` in `pyproject.toml` ships both documents in
the wheel. Anyone vendoring `bitscope/registers.py` on its own inherits the
BSD-2-Clause obligation, not merely the MIT one.

---

## D-0009 — v1.0 is analog capture only
**Status:** accepted · 2026-09-12

**Context.** The BS10U offers 2 analog channels, 8 logic channels, a waveform
generator, clock generation and GPI/GPO. Shipping all of it before anything works
end-to-end would leave every part half-verified.

**Decision.** v1.0 delivers triggered analog capture in volts. Logic capture, the
AWG as a user-facing feature, clock generation and GPI/GPO are v1.1+.

**Consequences.** The AWG is still built in v1.0, but only as far as calibration
requires (Phase 4) — a known signal source with no user-facing API. Logic capture
is the more distinctive capability of this instrument and its deferral is a
sequencing decision, not a judgement of value.

**Amendment (2026-11-14).** v1.1 work starts while v1.0 is still untagged. It
proceeds on feature branches off `develop`; tagging v1.0 stays a separate
judgement for the bench owner about the 2 % voltage axis (see `docs/status.rst`,
"Why v1.0 is not tagged"), and nothing in v1.1 changes the analog path that
judgement is about. Sequence and tracking: D-0027.

**Amendment (2026-12-21): ~~v1.0 is analog capture only~~ — v1.0 shipped what
was finished.** By the time the bench owner judged the voltage axis good enough
for 1.0 (about ±0.5 %, D-0036), `develop` also held per-unit calibration
(Phase 8) and logic capture, UART, VCD and mixed capture (Phase 9), each
complete and bench-verified, plus the GUI (Phase 7, open). Three options were
weighed:
- tag `develop` as v1.0.0;
- call it v1.1.0;
- tag an older, analog-only commit.

The last would have shipped without the meter calibration and the warm-up
fixes, so knowingly worse code to match a label.

**Decision:** v1.0.0 is `develop` as it stood. The GUI is an optional extra
labelled a preview, since Phase 7 is open. Phases 10–11 are the first v1.1
work.

**Consequence:** the 1.0 promise covers logic and mixed capture too, every
part of it tested on hardware.

---

## D-0008 — Synchronous core; no asyncio
**Status:** accepted · 2026-09-12

**Context.** `scopething` is built on asyncio because its author wanted to embed
it in GUI programs and network servers. Inheriting the register table does not
oblige us to inherit that control flow.

**Decision.** The driver is synchronous. One serial device, bounded-burst
captures into a 12 KiB buffer, consumed at a SciPy/Matplotlib prompt.

**Rationale.** An event loop buys nothing for a single blocking device and costs
REPL ergonomics — `await` at an interactive prompt, and colouring every call site
async for no concurrency. Synchronous code is also markedly easier to test against
a replay transport.

**Consequences.** Upstream control flow cannot be lifted verbatim, which is
acceptable since the register table is what we actually wanted (D-0002). If a Qt
GUI later materialises, wrap the sync core in a worker thread or add an async
facade then — do not retrofit asyncio through the stack.

---

## D-0007 — Vendor `bitlib.h` and licence vendored into `reference/`
**Status:** accepted · 2026-09-12

**Context.** The 28-function vendor API is the clearest statement of what a
BS10U driver is expected to do. The scratchpad copy is session-local and the
upstream mirror is one person's GitHub repo that could disappear like the vendor
site did.

**Decision.** Vendor `bitlib.h` and a verbatim `BITSCOPE-LIBRARY-LICENCE-V1.1.txt`
into `reference/`.

**Consequences.** Licence V1.1 clause 2 requires the verbatim licence to travel
with any redistribution, which is satisfied. The header is read as documentation;
see D-0004 for why it is not an ABI target. Delete `reference/` if the repo is
ever relicensed in a way that conflicts.

---

## D-0006 — GitFlow, semantic versioning, seeded at 0.1.0
**Status:** accepted · 2026-09-12

`main` carries tagged releases only; `develop` is the trunk. Feature branches are
`ft/esbailey/<short-kebab>`. `bump2version` drives `vX.Y.Z`. Nothing is pushed to
a remote yet.

**Note for a future push:** this is consumer test-and-measurement equipment with
no export-controlled content. No ITAR/EAR concern applies to the driver itself.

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

## D-0004 — Reimplement the instrument API; do not clone the `BL_*` ABI
**Status:** accepted · 2026-09-12

**Context.** `bitlib.h` exposes 28 C functions with a stateful, single-device,
select-then-act shape (`BL_Select`, `BL_Range`, `BL_Trace`, `BL_Acquire`). An
ABI-compatible replacement would let the vendor's Pascal GUI apps link against it
— but those apps are i386/amd64 GTK2 Lazarus builds that will not run on the
target host anyway.

**Decision.** Treat `bitlib.h` as a specification of required capability, not as
an interface to match. Expose a Python API shaped for the actual use case:
request a trace by time window, voltage range and approximate sample count, and
receive numpy arrays in volts and seconds.

**Consequences.** No binary compatibility with vendor software, which is worth
nothing on arm64. A C shared library exporting `BL_*` remains possible later if a
concrete consumer appears; sequencing it after the Python core is proven keeps the
protocol risk in one place. Revisit only on evidence of a real caller.

---

## D-0003 — Python 3.12, pytest, ruff, Sphinx/numpydoc
**Status:** accepted · 2026-09-12

**Context.** Three candidates were weighed: pure Python, C++/Meson/GTest, and a
Python core with a C ABI shim added later.

**Decision.** Python 3.12 (currently in security-patch phase), tested against 3.11
and 3.13. Runtime dependency is `pyserial`; `numpy` for sample handling, `scipy`
only for calibration fitting.

**Rationale.** The protocol is ASCII over a serial port — nothing here needs a
systems language. The best reference implementation is already pure-Python
asyncio. Traces land directly in the SciPy/Matplotlib environment where they will
actually be used. And a pure-Python driver has no binary artifact, so the
architecture problem that killed the vendor library cannot recur.

**Consequences.** Sustained 40 MSa/s streaming is not a Python strength; the
12 KiB capture buffer means normal triggered operation is bounded-burst, so this
only bites in `STREAM` mode. Defer until measured.

---

## D-0002 — Permissive derivation of the VM protocol (not clean-room)
**Status:** accepted 2026-09-12 · **amended 2026-09-12**

**Context.** Reaching the vendor library's functionality has two routes: obtain
and port the Free Pascal source, or implement the documented protocol directly.

**Decision.** Implement the protocol. Pursue the source request to Bruce Tulloch
in parallel, but do not block on it.

**Rationale.** The protocol is published, partially reimplemented twice already
(`scopething` in Python, `rveen/bitscope` in Go), and sigrok characterises the
product range as "very open with all protocol information and hardware schematics
freely available." The source request depends on one unreachable person and a
possibly-deregistered Australian company.

**Amendment (2026-09-12).** This entry originally said "clean-room". That was
inaccurate: `scopething`'s `vm.py` had already been read before the entry was
written, and clean-room means no exposure to the reference implementation. The
honest description is **permissive derivation with attribution**.

Concretely: the register table is treated as **data** and inherited with
attribution; the transport, opcode encoder, capture sequencing and calibration are
written for this project. Copying upstream's control flow would silently import
BS05 assumptions into exactly the layers where BS10 divergence is expected.
`scopething` is BSD-2-Clause and `rveen/bitscope` is ISC, so this requires only
retention of the copyright notices and disclaimers — see `THIRD_PARTY_NOTICES.md`.
Each derived module names its source in its docstring.

**Consequences.** Register semantics inherited from `scopething` were derived on a
BS05 and are provisional for the BS10 — every one needs bench confirmation. If the
Pascal source does arrive it becomes a cross-check on those semantics, not a
replacement for this work.

---

## D-0001 — No USB driver work; open the serial port
**Status:** accepted · 2026-09-12 · evidence in `RESEARCH_RESULTS.md` §1

**Context.** The original framing was "recompile the USB driver for arm64."

**Decision.** There is nothing to recompile. The BS10U is an FTDI FT245RL
(`0403:6001`) behind which sits a dsPIC33 speaking ASCII. macOS's in-kernel
`AppleUSBFTDI` already provides `/dev/cu.usbserial-<serial>`.

**Consequences.** No kext, no DriverKit extension, no code signing, no libusb or
libftdi dependency, no root privileges. Use `/dev/cu.*` and not `/dev/tty.*` —
the latter blocks on open waiting for carrier detect.

**Superseded framing.** "Port `bitlib` to arm64" is not viable independently of
this: the only macOS build is 32-bit i386 Mach-O, which Rosetta 2 cannot execute,
and no aarch64 build was ever produced.

---

## Resolved

- **How the analog range is implemented?** *Settled 2026-09-13: there are no
  discrete ranges.* `ConverterLo` and `ConverterHi` each select one end of a
  continuous window through the **same** affine map --- slopes agree within
  1.1 %, offsets within 0.3 %, cross-coupling below 0.2 %. bitlib's four "ranges"
  are host-side presets, consistent with Phase 2 finding no range-select
  register. The conclusion is independent of the uncalibrated generator
  amplitude, because both ends inherit it equally.

- **Does a USB power cycle restore register defaults?** *Yes* (2026-09-12).
  Eight sentinel values written across the address space; none survived a
  replug, and the known idle values returned. Register state is volatile RAM.
  `!` resynchronises framing only; a power cycle is the only true reset.
- **`TraceOption`'s power-on value?** *70* (0x46), not zero (2026-09-12).
  Captured in the full power-on snapshot,
  `tests/fixtures/power_on_registers.txt`.
- **Does a timed-out analog shot capture keep its pre-trigger rate?** *Yes*
  (raised and settled 2026-12-18). Uniform at `primary_clock / 8` across the
  whole record at 8, 10 and 20 MSa/s. The driver had labelled such captures
  with the requested rate; it now reports the rate they had. ARCHITECTURE,
  "Shot modes sample the pre-trigger region at a fixed rate"; JOURNAL C-46.

## Open questions


- **The absolute voltage scale.** The converter model's *structure* is settled
  (see Resolved), but `converter_scale_v` and `converter_offset_v` are referred
  to a generator amplitude assumed to be exactly 3.3 V. A single known DC source
  converts them from `PROVISIONAL` to `MEASURED`; nothing else is missing.
- **BS10 vs BS05 register divergence.** Narrowed twice. Phase 0 confirmed the
  transport and addressing layers; Phase 2 confirmed that 41 capture-path
  registers are full-width read/write at exactly the addresses and widths the
  inherited table declares (`tests/fixtures/register_writability.txt`). What
  remains unverified is purely *semantic* — what each register makes the
  hardware do — which needs capture. Phase 3. Original note follows: the
  transport and addressing layers are confirmed identical — echo discipline, `\r<payload>\r`
  reply framing, `<addr>@p` / `np` walking and little-endian multi-byte registers
  all behave on `BS001003` exactly as upstream encodes them for `BS000501`. What
  remains unverified is *semantic*: whether individual registers mean the same
  thing, and the per-model constants. Phases 2–3.
- **Whether per-unit calibration lives in device EEPROM.** `scopething` does not
  use it — it self-calibrates through the AWG and stores results host-side. A
  read-only EEPROM sweep in Phase 2 settles this either way. Not on the critical
  path, since a viable calibration strategy exists regardless.
- **GPI / GPO and the 3.3 V / 50 mA rail.** No obvious representation in
  `bitlib.h`. May hang off `LogicControl` or the `Map0..Map7` peripheral
  pin-select registers. Unknown; needs investigation, not assumption. Phase 6.
  *Narrowed 2026-11-14:* the vendor's register table lists POD Tx `[12]`, POD Rx
  `[13]` and serial cell/baud registers `[3d]`--`[3f]`, and the distributor's
  spec lists "Serial I/O" on the control interface. Working hypothesis: GPO and
  GPI are that serial port's TX and RX. Scheduled as Phase 10.
- **Should `stop_waveform` park the output at 0 V?** It halts the clock, which
  freezes the pin at its last sample --- 3.3 V about half the time (ARCHITECTURE,
  "Stopping the waveform generator"). Driving it low changes driver behaviour,
  so it needs a decision. Raised 2026-12-18.
- **`STREAM` mode throughput ceiling in Python.** Unmeasured. May force a native
  inner loop for continuous capture; does not affect triggered capture, so it
  cannot block v1.0.
- **Source release from Bruce Tulloch.** Outstanding. If granted, the tree is
  `metachip/master/src/Library`, Free Pascal, buildable by FPC 3.2.2+ for
  `aarch64-darwin`. Would become a cross-check, per D-0002.
