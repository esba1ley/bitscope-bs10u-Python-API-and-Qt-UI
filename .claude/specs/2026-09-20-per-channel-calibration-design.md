# Per-channel calibration — design

**Status:** **implemented 2026-09-21**, see D-0022 · proposed 2026-09-20
**Supersedes nothing.** Implements the principle "never infer one channel from
the other", raised after a substitution measurement found the two channels'
gains differing by 0.08 %.

## Diagram

`2026-09-20-per-channel-calibration.puml`, rendered beside it as `.svg`. Today
and the proposal side by side, with the register-level reason the converter
stays shared.

There is no Makefile here — `docs/uml/Makefile` renders the published set and
this directory is transient. Render it the same way that one does, pinning
Graphviz rather than trusting `PATH`, and check the result is a diagram rather
than an error image:

```sh
GRAPHVIZ_DOT=/opt/local/bin/dot \
  plantuml -graphvizdot /opt/local/bin/dot -tsvg 2026-09-20-per-channel-calibration.puml
grep -q 'data-diagram-type=' 2026-09-20-per-channel-calibration.svg \
  || echo "ERROR: error image, not a diagram"
```

The `@startuml` id must match the filename stem, or PlantUML names the output
after the id and the guard checks a file that was never written.

## Problem

Every volt this driver reports passes through a single `ConverterCalibration`
shared by both analog channels. That object was fitted with the reference on
**channel B**, so channel A's voltages are currently produced by a calibration
nothing measured on channel A.

The same conflation appears in `zero_volt_counts`, one constant whose own note
records two different measurements — 22496 counts from channel A tied to
ground, 22464 inferred from channel B's sine minimum. One value stands in for
both channels.

Neither is a large error today: the channels match to 0.08 %, well inside the
~2 % the voltage reference itself contributes. The objection is methodological.
A per-channel difference is not bounded by anything measured, may differ on
another unit or at another temperature, and is invisible in output — a gain
error leaves every ratio, shape and relative measurement looking perfect.

## What the hardware actually is

`ConverterLo` (0x64) and `ConverterHi` (0x66) are **single registers**. There is
one ADC with one window, chopped between channels: `_capture_once` writes the
window once and then loops the channels for the dump. A per-channel difference
therefore cannot live in the converter window. It lives in each channel's own
analog front end, ahead of the shared ADC.

```
count ──► shared converter window ──► converter volts ──► per-channel gain/offset ──► input volts
          scale, offset, lo_min,                          identity until measured
          hi_max, bottom_limit
```

This rules out the obvious design — one `ConverterCalibration` per channel —
which would imply per-channel windows the hardware cannot select, duplicate
three fields that cannot differ per channel (`lo_min`, `hi_max`,
`bottom_limit_v`), and make `settings_for` genuinely ambiguous on a dual
capture.

## Scope

In: per-channel **gain**, **offset**, and **zero** (the last as recorded
evidence for the offset).

Out: re-measuring on each channel the Phase 3 analog results currently taken on
one — frequency response, the capture-mode amplitude table, distortion. Those
are a measurement campaign, not a design change, and are tracked separately.

## Design

### Types

`ConverterCalibration` is unchanged in fields and behaviour. Its docstring
narrows to say it describes the shared converter, not a channel.

```python
@dataclass(frozen=True)
class ChannelCorrection:
    """Maps converter volts to true input volts for one channel."""

    gain: float = 1.0
    offset_v: float = 0.0
    is_absolute: bool = False

    def apply(self, volts): ...      # converter volts -> input volts
    def unapply(self, volts): ...    # inverse; needed for trigger levels
```

Identity by default, so an unknown model still converts and reports
`is_absolute=False` for that channel rather than refusing.

`unapply` is load-bearing, not symmetry for its own sake: the trigger
comparator taps the signal after the channel's front end, so a requested
trigger level in input volts must be mapped back through that channel's
correction before `volts_to_register`. The trigger names one channel, so this
is unambiguous.

### Window selection

`volts=` is in input volts; `ConverterLo`/`Hi` are in converter volts; the two
channels map between them differently. The rule:

> Unapply the requested window through **each captured channel's** correction,
> take the union — lowest bottom, highest top — and select a converter window
> covering that.

Guarantees no captured channel clips, and is well-defined for one channel or
two. `Trace.window_v` then reports the window in *that channel's* input volts,
so the two traces of a dual capture may report windows differing by ~12 mV.

### Model constants

Six flat constants, each with its own `Provenance`, matching how everything
else in `models.py` is shaped:

```
channel_a_gain         channel_b_gain
channel_a_offset_v     channel_b_offset_v
channel_a_zero_counts  channel_b_zero_counts
```

`*_zero_counts` is recorded evidence, not runtime input — the same standing as
today's `zero_volt_counts`, which nothing reads during conversion. It
establishes the corresponding `*_offset_v`.

`zero_volt_counts` is **removed**, not left alongside. Keeping it would leave a
third value meaning neither channel.

### Conversion path

Three sites in `Scope.capture` change:

| Site | Now | Becomes |
|---|---|---|
| window selection | `cal.settings_for(low, high)` | unapply per captured channel, union, then `settings_for` |
| trigger level | `cal.volts_to_register(level_v)` | `cal.volts_to_register(corr[trigger].unapply(level_v))` |
| counts → volts | `cal.counts_to_volts(...)` | same, then `corr[name].apply(...)` |

`Trace.volts_are_absolute` becomes `cal.is_absolute and corr[name].is_absolute`,
evaluated per trace, so a dual capture may return one `True` and one `False`.

### API surface

`Scope` gains `_corrections: dict[str, ChannelCorrection]` and one accessor
`Scope.correction(channel)`. `Scope.calibration` keeps its name and type.

`calibrate.py` gains `corrections_for(model) -> dict[str, ChannelCorrection]`,
mirroring `calibration_for`.

### GUI

Two touch points, both small.

- `InstrumentInfo.volts_are_absolute` is device-level and feeds one axis label
  (`gui/app.py:227`). It becomes `all(...)` across channels — conservative, so
  the axis reads "uncalibrated" if any channel is.
- `InstrumentInfo.widest_window_v` bounds the channel panel's spin boxes and is
  `capture()`'s default window. It becomes the **intersection** across channels,
  so any selectable window is achievable on every channel. The difference is
  ~12 mV on a 15 V window, under the two-decimal rounding the panel already
  applies, but the intersection is the correct rule.

## Bench procedure

Per channel: ground the input to get zero counts → offset; apply a known DC
reference → gain. One reference moved once covers both channels.

**`converter_scale_v` stops being "channel B's".** It becomes an
arbitrary-but-fixed scale, with *both* channels carrying a measured gain
against the reference; neither is definitionally 1.0. This is the part that
actually delivers the principle — today's 1.0 and 1.00080 are 1.0 only because
the anchor happened to be taken on B.

`spike/calibrate_absolute.py` grows a `channel` mode for this. Its existing
`voltage` mode continues to set the shared scale.

## Today's values on implementation

Populated from measurements already taken, not from assumption:

| Constant | Value | Provenance | Evidence |
|---|---|---|---|
| `channel_b_gain` | 1.0 | `DERIVED` | **1.0 by construction, not by measurement**: the shared scale was fitted with the reference on B, so B's correction is definitionally identity. Marking this `MEASURED` would claim evidence that does not exist |
| `channel_a_gain` | 1.00080 | `MEASURED` | substitution: same regulator on each channel in turn, 40 s apart against a rail drifting ~0.25 mV in that span |
| `channel_a_zero_counts` | 22496 | `MEASURED` | channel A tied to its adjacent ground pin |
| `channel_b_zero_counts` | 22464 | `DERIVED` | inferred from a sine minimum, **not** a grounded input; re-measure |
| `channel_a_offset_v` | from +0.0049 V grounded reading | `DERIVED` | computed from `channel_a_zero_counts` |
| `channel_b_offset_v` | from −0.0063 V grounded reading | `DERIVED` | computed from `channel_b_zero_counts` |

Both gains inherit the ~2 % of the voltage reference itself. The zero readings
were taken at different moments under different calibration states, against a
reference that drifts 0.35 % over half an hour — that is a caveat for the
notes, not a reason to call them provisional, since the counts themselves were
measured. All six should be retaken in one session under one calibration state.

**`is_absolute` is determined by the shared scale and the channel's gain, not
by its offset.** The offset contributes ~5 mV on a 15 V window, 0.03 %, against
a gain uncertainty of 2 %. Gating the flag on the smaller term while calling the
larger one absolute would be incoherent. The offset's weaker standing lives in
its note.

## Testing

Protocol tier, no instrument:

- `apply`/`unapply` round-trip; identity by default
- window union — a channel with larger gain widens the selected converter
  window, checked against a hand-computed value
- trigger level uses the *trigger channel's* correction, via the `capture` spy
  already used for the C-26 tests
- per-channel `is_absolute` reaches `Trace.volts_are_absolute` independently:
  one `True` and one `False` in a single capture
- the six constants declare provenance, and `zero_volt_counts` is gone

Hardware tier:

- the same source on both channels reads the same volts within tolerance —
  mechanises the substitution measurement, and is the test that would catch a
  regression here
- a grounded channel reads ~0 V on both channels

## Risks

**The offsets are the weak part.** Both come from readings taken at different
moments under different calibration states, against a reference that drifts
0.35 % over half an hour (JOURNAL C-29). They are better than the single shared
value they replace, and worse than the gains beside them. The notes must say so
rather than letting six constants look equally solid.

**A single calibration state is assumed across a session.** Nothing detects
gain drift in the BitScope itself; the substitution argument holds only because
a steady reference was connected at the time. Simultaneous dual-channel
measurement makes instrument drift common-mode, and the bench procedure should
prefer it.

## Decision record

Implementation carries a `DECISIONS.md` entry recording the two-layer split and
why one `ConverterCalibration` per channel was rejected — the register-level
fact that makes it false, which is easy to lose.
