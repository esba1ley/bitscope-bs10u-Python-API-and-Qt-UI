# Per-channel calibration — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each analog channel its own gain, offset and zero, so channel B's
volts are never produced by a calibration measured on channel A.

**Architecture:** One shared `ConverterCalibration` keeps describing the single
ADC window — `ConverterLo`/`ConverterHi` are single registers, so a per-channel
difference cannot live there. A new per-channel `ChannelCorrection` sits after
it, mapping converter volts to input volts. Identity until measured.

**Tech Stack:** Python 3.11–3.13, numpy, pytest, ruff, numpydoc, Sphinx.

**Spec:** `.claude/specs/2026-09-20-per-channel-calibration-design.md`

## Global Constraints

- Docstrings are **numpydoc**; ruff's `D` rules are on with `convention = "numpy"`. A docstring containing a backslash must be a raw string or `D301` fires.
- Test names are their documentation; `D103`/`D102` are waived in `tests/` only.
- Line length 96. Run `ruff format .` before every commit.
- `import bitscope` must not import Qt. Three tests enforce this; do not import from `bitscope.gui` anywhere under `bitscope/`.
- The Sphinx build runs `-n -W` and must stay warning-free: `make -C docs strict`.
- Protocol suite must stay green on all three environments: `for e in esb311 esb312 esb313; do QT_QPA_PLATFORM=offscreen ~/miniforge3/envs/$e/bin/python3 -m pytest -q; done`
- Hardware tier needs the AWG jumpered to CHA and CHB grounded, and **the GUI closed** — two processes on `/dev/cu.*` interleave reads and surface as `ReplyTimeoutError`.
- `is_absolute` on any channel means "referred to a reference outside the instrument", **never** "accurate". The reference in use contributes ~2 %.

---

### Task 1: `ChannelCorrection` and `corrections_for`

**Files:**
- Modify: `bitscope/calibrate.py`
- Modify: `bitscope/__init__.py`
- Test: `tests/test_calibrate.py`

**Interfaces:**
- Consumes: `bitscope.models.DeviceModel` (`model.get(name)`, `model.constants[name].trusted`).
- Produces: `ChannelCorrection(gain: float = 1.0, offset_v: float = 0.0, is_absolute: bool = False)` with `apply(volts: Iterable[float]) -> list[float]` and `unapply(volt: float) -> float`; `corrections_for(model) -> dict[str, ChannelCorrection]` keyed `"A"` and `"B"`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_calibrate.py`:

```python
# -- per-channel correction -----------------------------------------------


def test_a_correction_defaults_to_identity():
    """An unmeasured channel must pass volts through unchanged, not guess."""
    correction = ChannelCorrection()
    assert correction.apply([0.0, 1.0, -2.5]) == [0.0, 1.0, -2.5]
    assert correction.is_absolute is False


def test_a_correction_applies_gain_then_offset():
    correction = ChannelCorrection(gain=2.0, offset_v=0.5)
    assert correction.apply([0.0, 1.0]) == [0.5, 2.5]


def test_apply_and_unapply_round_trip():
    """``unapply`` exists for trigger levels and window bounds, which travel
    the other way: the caller names a voltage at the input and the device
    wants it in converter terms."""
    correction = ChannelCorrection(gain=1.0008, offset_v=-0.0049)
    for volt in (-5.0, 0.0, 1.65, 9.9):
        assert correction.unapply(correction.apply([volt])[0]) == pytest.approx(volt)


def test_corrections_are_built_for_both_channels():
    corrections = corrections_for(identify("BS001003"))
    assert sorted(corrections) == ["A", "B"]
    assert corrections["A"].gain == pytest.approx(1.00080)
    assert corrections["B"].gain == pytest.approx(1.0)


def test_an_unknown_model_gets_identity_corrections():
    """An unfamiliar BitScope stays usable; it just cannot claim to be absolute."""
    corrections = corrections_for(identify("BS999999"))
    assert corrections["A"].gain == 1.0
    assert corrections["A"].offset_v == 0.0
    assert corrections["A"].is_absolute is False
```

Add to the imports at the top of `tests/test_calibrate.py`:

```python
from bitscope.calibrate import (
    ChannelCorrection,
    ConverterCalibration,
    CalibrationError,
    calibration_for,
    corrections_for,
)
```

(keep whatever names are already imported there; add only the two new ones)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python3 -m pytest -q tests/test_calibrate.py`
Expected: FAIL — `ImportError: cannot import name 'ChannelCorrection'`

- [ ] **Step 3: Implement**

In `bitscope/calibrate.py`, after the `ConverterCalibration` class:

```python
@dataclass(frozen=True)
class ChannelCorrection:
    """Maps converter volts to true input volts, for one channel.

    ``ConverterLo`` and ``ConverterHi`` are single registers: one ADC window,
    chopped between channels. A per-channel difference therefore cannot live in
    :class:`ConverterCalibration`, which describes that shared converter. It
    lives here, in the channel's own analog front end ahead of the ADC.

    Identity by default, so an unknown model still converts and simply reports
    ``is_absolute = False`` for that channel rather than refusing.

    Parameters
    ----------
    gain : float
        Multiplies the converter's volts.
    offset_v : float
        Added after the gain. Established by grounding the channel.
    is_absolute : bool
        Whether this channel's gain was referred to a reference outside the
        instrument. Never means "accurate" --- the reference contributes its
        own uncertainty, recorded in the constant's note.
    """

    gain: float = 1.0
    offset_v: float = 0.0
    is_absolute: bool = False

    def apply(self, volts) -> list[float]:
        """Convert converter volts to input volts.

        Parameters
        ----------
        volts : iterable of float

        Returns
        -------
        list of float
        """
        return [self.gain * value + self.offset_v for value in volts]

    def unapply(self, volt: float) -> float:
        """Convert one input voltage back to converter volts.

        Scalar rather than a sequence because the callers are a trigger level
        and two window bounds, never a record.

        Parameters
        ----------
        volt : float

        Returns
        -------
        float
        """
        return (volt - self.offset_v) / self.gain


def corrections_for(model) -> dict[str, ChannelCorrection]:
    """Build the per-channel corrections for a device model.

    A channel with no constants established gets the identity correction and
    ``is_absolute = False``, so an unrecognised BitScope stays usable.

    Parameters
    ----------
    model : bitscope.models.DeviceModel

    Returns
    -------
    dict of str to ChannelCorrection
        Keyed ``"A"`` and ``"B"``.
    """
    corrections = {}
    for name in ("A", "B"):
        prefix = f"channel_{name.lower()}_"
        gain = model.get(prefix + "gain")
        offset_v = model.get(prefix + "offset_v")
        entry = model.constants.get(prefix + "gain")
        corrections[name] = ChannelCorrection(
            gain=1.0 if gain is None else gain,
            offset_v=0.0 if offset_v is None else offset_v,
            is_absolute=bool(entry is not None and entry.trusted),
        )
    return corrections
```

In `bitscope/__init__.py`, add `ChannelCorrection` and `corrections_for` to both the
`from bitscope.calibrate import (...)` block and `__all__`, keeping both alphabetical.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python3 -m pytest -q tests/test_calibrate.py && ruff check . && ruff format --check .`
Expected: PASS, `All checks passed!`

Note: `test_corrections_are_built_for_both_channels` will still FAIL here — the
constants do not exist until Task 2. That is expected; it passes at the end of
Task 2. Leave it failing and commit the rest.

- [ ] **Step 5: Commit**

```bash
ruff format .
git add bitscope/calibrate.py bitscope/__init__.py tests/test_calibrate.py
git commit -m "feat(calibrate): add a per-channel gain and offset correction

ConverterLo and ConverterHi are single registers, so one ADC window is
chopped between channels and a per-channel difference cannot live in
ConverterCalibration. It lives in each channel's front end ahead of the
shared ADC, which is what ChannelCorrection models. Identity by default,
so an unknown model still converts and reports is_absolute False rather
than refusing.

Not yet consumed; the constants arrive next.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 2: Per-channel constants, and `zero_volt_counts` retired

**Files:**
- Modify: `bitscope/models.py`
- Test: `tests/test_models.py`

**Interfaces:**
- Consumes: `Constant`, `Provenance`, the `measured` / `derived` aliases already local to `models.py`.
- Produces: constants `channel_a_gain`, `channel_b_gain`, `channel_a_offset_v`, `channel_b_offset_v`, `channel_a_zero_counts`, `channel_b_zero_counts`. Removes `zero_volt_counts`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_models.py`, replace `test_the_measured_zero_is_trusted` with:

```python
def test_each_channel_carries_its_own_zero():
    """Each channel keeps its own measured zero.

    One constant stood in for both, and its note recorded two different
    measurements: 22496 on A, 22464 on B.
    """
    model = identify("BS001003")
    assert model.require("channel_a_zero_counts") == 22496
    assert model.require("channel_b_zero_counts") == 22464
    assert "zero_volt_counts" not in model.constants


def test_each_channel_carries_its_own_gain():
    """Each channel keeps its own gain, and they are not equally evidenced.

    Channel B's 1.0 is by construction, not by measurement: the regulator
    anchor was taken on B, so the shared scale is already B's. Channel A's
    1.00080 came from substitution --- the same source on each channel in turn.
    """
    model = identify("BS001003")
    assert model.require("channel_a_gain") == pytest.approx(1.00080)
    assert model.require("channel_b_gain") == pytest.approx(1.0)
    assert model.constants["channel_a_gain"].provenance is Provenance.MEASURED
    assert model.constants["channel_b_gain"].provenance is Provenance.DERIVED
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python3 -m pytest -q tests/test_models.py`
Expected: FAIL — `KeyError: 'channel_a_zero_counts'`

- [ ] **Step 3: Implement**

In `bitscope/models.py`, delete the whole `"zero_volt_counts": Constant(...)` entry
and add in its place:

```python
            "channel_a_gain": Constant(
                1.00080,
                measured,
                "channel A's gain relative to the shared converter scale, by "
                "substitution 2026-09-20: the same 3.3 V regulator on each "
                "channel in turn, 40 s apart against a rail drifting ~0.25 mV "
                "in that span. Inherits the ~2% of converter_scale_v's "
                "reference. See ARCHITECTURE, 'Absolute voltage scale'",
            ),
            "channel_b_gain": Constant(
                1.0,
                derived,
                "1.0 **by construction, not by measurement**: the regulator "
                "anchor was taken on channel B, so the shared converter scale "
                "is already B's and its correction is definitionally identity. "
                "A bench pass measuring both channels against one reference "
                "would give both a non-trivial gain and privilege neither",
            ),
            "channel_a_zero_counts": Constant(
                22496,
                measured,
                "channel A tied to its adjacent ground pin",
            ),
            "channel_b_zero_counts": Constant(
                22464,
                derived,
                "inferred from a sine minimum, **not** a grounded input. "
                "Re-measure in the next bench pass",
            ),
            "channel_a_offset_v": Constant(
                -0.0049,
                derived,
                "from channel_a_zero_counts: a grounded channel A read "
                "+0.0049 V, so the correction removes it. Taken at a different "
                "moment and calibration state from the gains, against a "
                "reference that drifts 0.35% over half an hour (JOURNAL C-29)",
            ),
            "channel_b_offset_v": Constant(
                0.0063,
                derived,
                "from channel_b_zero_counts: a grounded channel B read "
                "-0.0063 V. Same caveat as channel_a_offset_v",
            ),
```

Check nothing else references the removed constant:

```bash
grep -rn "zero_volt_counts" bitscope/ tests/ docs/ spike/
```

Anything that turns up in `bitscope/` or `tests/` must be updated in this task.
Hits in `.claude/` are handled in Task 8.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python3 -m pytest -q && ruff check . && ruff format --check .`
Expected: PASS — including Task 1's `test_corrections_are_built_for_both_channels`

- [ ] **Step 5: Commit**

```bash
ruff format .
git add bitscope/models.py tests/test_models.py
git commit -m "feat(models): give each channel its own gain, offset and zero

zero_volt_counts was one constant whose own note recorded two different
measurements, 22496 on channel A and 22464 on B. It is replaced by a
per-channel pair rather than left alongside them, which would leave a
third value meaning neither channel.

channel_b_gain is 1.0 by construction and marked DERIVED, not MEASURED:
the regulator anchor was taken on B, so the shared scale is already B's.
Claiming a measurement there would be the same error this change exists
to remove.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 3: `Scope` applies the correction, per channel

**Files:**
- Modify: `bitscope/scope.py`
- Test: `tests/test_scope.py`

**Interfaces:**
- Consumes: `corrections_for`, `ChannelCorrection` from Task 1.
- Produces: `Scope.correction(channel: str) -> ChannelCorrection`; `Scope.volts_are_absolute -> bool`; `Trace.volts_are_absolute` now per channel.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_scope.py`:

```python
def test_a_scope_exposes_a_correction_per_channel():
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    assert scope.correction("A").gain == pytest.approx(1.00080)
    assert scope.correction("B").gain == pytest.approx(1.0)
    assert scope.correction("a").gain == scope.correction("A").gain


def test_one_uncalibrated_channel_does_not_speak_for_the_other(monkeypatch):
    """The flags are per trace, so a dual capture can return one of each.

    A device-level flag would have let one uncalibrated channel mark the other
    untraceable, or worse, let a calibrated one vouch for it.
    """
    from bitscope.calibrate import ChannelCorrection
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    scope._corrections["B"] = ChannelCorrection()      # as an unknown model would be
    assert scope.correction("A").is_absolute is True
    assert scope.correction("B").is_absolute is False
    assert scope.volts_are_absolute is False


def test_an_unknown_channel_names_what_exists():
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    with pytest.raises(KeyError, match="'C'"):
        scope.correction("C")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python3 -m pytest -q tests/test_scope.py -k correction`
Expected: FAIL — `AttributeError: 'Scope' object has no attribute 'correction'`

- [ ] **Step 3: Implement**

In `bitscope/scope.py`, change the import line to:

```python
from bitscope.calibrate import (
    ChannelCorrection,
    ConverterCalibration,
    calibration_for,
    corrections_for,
)
```

In `Scope.__init__`, after `self._calibration = calibration_for(self._model)`:

```python
        self._corrections = corrections_for(self._model)
```

Add these to `Scope`, next to the existing `calibration` property:

```python
    def correction(self, channel: str) -> ChannelCorrection:
        """Return one channel's correction.

        Parameters
        ----------
        channel : str
            ``"A"`` or ``"B"``, case-insensitive.

        Returns
        -------
        ChannelCorrection

        Raises
        ------
        KeyError
            If that channel does not exist, naming what does.
        """
        name = channel.upper()
        if name not in self._corrections:
            raise KeyError(
                f"no channel {channel!r}; this device has {sorted(self._corrections)}"
            )
        return self._corrections[name]

    @property
    def volts_are_absolute(self) -> bool:
        """Whether *every* channel's volts are referred to an outside reference.

        Deliberately conservative: one uncalibrated channel makes this False,
        because it is what a device-level readout such as an axis label should
        say. Per-channel truth is on each :class:`Trace`.
        """
        return self._calibration.is_absolute and all(
            correction.is_absolute for correction in self._corrections.values()
        )
```

In `Scope.capture`, replace the volts conversion and the `volts_absolute` line.
Find:

```python
        volts_absolute = cal.is_absolute
```

and delete it. Then inside the `for name in captured.channels:` loop, replace:

```python
            values = np.asarray(
                cal.counts_to_volts(
                    counts, converter_lo, converter_hi, full_scale=raw.full_scale
                ),
                dtype=float,
            )
```

with:

```python
            correction = self._corrections[name]
            # The shared converter gives converter volts; the channel's own
            # front end turns those into input volts. See D-0022.
            values = np.asarray(
                correction.apply(
                    cal.counts_to_volts(
                        counts, converter_lo, converter_hi, full_scale=raw.full_scale
                    )
                ),
                dtype=float,
            )
```

and change the `Trace(...)` argument `volts_are_absolute=volts_absolute` to:

```python
                volts_are_absolute=cal.is_absolute and correction.is_absolute,
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python3 -m pytest -q && ruff check . && ruff format --check .`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
ruff format .
git add bitscope/scope.py tests/test_scope.py
git commit -m "feat(scope): convert each channel through its own correction

Volts now pass through the shared converter and then the capturing
channel's own gain and offset, and volts_are_absolute is evaluated per
trace -- so a dual capture can return one True and one False rather than
letting one uncalibrated channel speak for both.

Scope.volts_are_absolute is the conservative device-level answer, for
callers such as an axis label that need one number for the instrument.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 4: Trigger level travels through `unapply`

**Files:**
- Modify: `bitscope/scope.py`
- Test: `tests/test_scope.py`

**Interfaces:**
- Consumes: `Scope.correction` from Task 3, the `_spying_scope` helper already in `tests/test_scope.py`.
- Produces: no new names; `trigger_level` passed to `capture()` is now corrected for the trigger channel.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_scope.py`:

```python
def test_the_trigger_level_is_corrected_for_the_triggering_channel(monkeypatch):
    """The comparator taps the signal after the channel's front end.

    A level named in input volts must travel back through that channel's
    correction before it becomes a converter register value.
    """
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A", "B"), volts=(-1.0, 4.5),
                      trigger="B", trigger_level_v=1.60)
    expected = scope.calibration.volts_to_register(scope.correction("B").unapply(1.60))
    assert seen["trigger_level"] == pytest.approx(expected)


def test_the_trigger_level_defaults_to_the_first_captured_channel(monkeypatch):
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A",), volts=(-1.0, 4.5), trigger_level_v=1.60)
    expected = scope.calibration.volts_to_register(scope.correction("A").unapply(1.60))
    assert seen["trigger_level"] == pytest.approx(expected)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python3 -m pytest -q tests/test_scope.py -k trigger_level_is_corrected`
Expected: FAIL — the level is computed without the correction, so it differs by
the channel's gain

- [ ] **Step 3: Implement**

In `Scope.capture`, replace:

```python
        level = cal.volts_to_register(trigger_level_v)
```

with:

```python
        # The comparator taps the signal after the channel's front end, so a
        # level named in input volts travels back through that channel's
        # correction before becoming a register value. The trigger names one
        # channel, so there is nothing ambiguous here. See D-0022.
        trigger_channel = (trigger or channels[0]).upper()
        level = cal.volts_to_register(
            self._corrections[trigger_channel].unapply(trigger_level_v)
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python3 -m pytest -q && ruff check . && ruff format --check .`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
ruff format .
git add bitscope/scope.py tests/test_scope.py
git commit -m "fix(scope): correct the trigger level for the triggering channel

The comparator taps the signal after the channel's front end, so a level
named in input volts has to travel back through that channel's correction
before becoming a ConverterLo/Hi register value. The trigger names one
channel explicitly, so unlike window selection there is nothing ambiguous
to resolve.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 5: Window selection as a union over captured channels

**Files:**
- Modify: `bitscope/scope.py`
- Test: `tests/test_scope.py`

**Interfaces:**
- Consumes: `Scope.correction`, `_spying_scope`.
- Produces: `converter_lo`/`converter_hi` passed to `capture()` now cover every captured channel; `Trace.window_v` is in that channel's input volts.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_scope.py`:

```python
def test_the_window_covers_every_captured_channel(monkeypatch):
    """The window must cover every channel being captured.

    ``volts=`` is in input volts; ConverterLo/Hi are in converter volts, and
    the channels map between them differently. Selecting for one channel could
    clip the other, so the window is the union over those captured.
    """
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("A", "B"), volts=(-1.0, 4.5))
    cal = scope.calibration
    lows = [scope.correction(n).unapply(-1.0) for n in ("A", "B")]
    highs = [scope.correction(n).unapply(4.5) for n in ("A", "B")]
    expected_lo, expected_hi = cal.settings_for(min(lows), max(highs))
    assert seen["converter_lo"] == pytest.approx(expected_lo)
    assert seen["converter_hi"] == pytest.approx(expected_hi)


def test_a_single_channel_window_uses_only_that_channel(monkeypatch):
    scope, seen = _spying_scope(monkeypatch)
    with pytest.raises(_CaptureReachedError):
        scope.capture(channels=("B",), volts=(-1.0, 4.5))
    cal = scope.calibration
    expected_lo, expected_hi = cal.settings_for(
        scope.correction("B").unapply(-1.0), scope.correction("B").unapply(4.5)
    )
    assert seen["converter_lo"] == pytest.approx(expected_lo)
    assert seen["converter_hi"] == pytest.approx(expected_hi)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python3 -m pytest -q tests/test_scope.py -k window_covers`
Expected: FAIL — the window is selected from the requested volts directly, with
no correction applied

- [ ] **Step 3: Implement**

In `Scope.capture`, replace:

```python
        low_v, high_v = self.widest_window_v if volts is None else volts
        converter_lo, converter_hi = cal.settings_for(low_v, high_v)
        bottom, top = cal.window(converter_lo, converter_hi)
```

with:

```python
        low_v, high_v = self.widest_window_v if volts is None else volts
        # volts= is in *input* volts and ConverterLo/Hi are in *converter*
        # volts, and the channels map between them differently. Take the union
        # over the captured channels so none of them clips; selecting for one
        # would quietly clip the other. See D-0022.
        names = [name.upper() for name in channels]
        lows = [self._corrections[name].unapply(low_v) for name in names]
        highs = [self._corrections[name].unapply(high_v) for name in names]
        converter_lo, converter_hi = cal.settings_for(min(lows), max(highs))
        bottom, top = cal.window(converter_lo, converter_hi)
```

Then inside the `for name in captured.channels:` loop, give each trace its own
window in that channel's input volts. Replace the `window_v=(bottom, top),`
argument of `Trace(...)` with:

```python
                window_v=tuple(correction.apply([bottom, top])),
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python3 -m pytest -q && ruff check . && ruff format --check .`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
ruff format .
git add bitscope/scope.py tests/test_scope.py
git commit -m "fix(scope): select the window as a union over captured channels

volts= is in input volts, ConverterLo/Hi are in converter volts, and the
two channels map between them differently. Unapplying through each
captured channel and taking the union guarantees none of them clips;
picking one channel's mapping would quietly clip the other, which is the
ambiguity that ruled out one ConverterCalibration per channel.

Trace.window_v is now in that channel's input volts, so the two traces of
a dual capture can report windows differing by a millivolt or so. That is
the honest answer rather than a wart.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 6: `widest_window_v` and the GUI's device-level flag

**Files:**
- Modify: `bitscope/scope.py`
- Modify: `bitscope/gui/acquisition.py:327`
- Test: `tests/test_scope.py`, `tests/test_gui_acquisition.py`

**Interfaces:**
- Consumes: `Scope.volts_are_absolute` from Task 3.
- Produces: `Scope.widest_window_v` is the intersection across channels.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_scope.py`:

```python
def test_the_widest_window_is_selectable_on_every_channel():
    """The offered window must be selectable on every channel.

    Each channel maps the converter window to slightly different input volts,
    so the bound has to be achievable on all of them: the intersection, being
    the highest bottom and the lowest top.
    """
    from bitscope.transport import FakeLink, Transport
    from bitscope.vm import VirtualMachine

    link = FakeLink([(b"?", [b"?\rBS001003\r"])])
    scope = Scope(vm=VirtualMachine(Transport(link)))
    cal = scope.calibration
    bottom, top = cal.window(cal.lo_min, cal.hi_max)
    lows = [scope.correction(n).apply([bottom])[0] for n in ("A", "B")]
    highs = [scope.correction(n).apply([top])[0] for n in ("A", "B")]
    assert scope.widest_window_v == (pytest.approx(max(lows)), pytest.approx(min(highs)))
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python3 -m pytest -q tests/test_scope.py -k widest_window_is_selectable`
Expected: FAIL — the property returns the converter window uncorrected

- [ ] **Step 3: Implement**

In `bitscope/scope.py`, replace the `widest_window_v` property body:

```python
    @property
    def widest_window_v(self) -> tuple[float, float]:
        """The largest input window selectable on *every* channel.

        The intersection rather than the union: each channel maps the shared
        converter window to slightly different input volts, and a bound offered
        to a caller has to be achievable on all of them.
        """
        cal = self._calibration
        bottom, top = cal.window(cal.lo_min, cal.hi_max)
        lows = [c.apply([bottom])[0] for c in self._corrections.values()]
        highs = [c.apply([top])[0] for c in self._corrections.values()]
        return max(lows), min(highs)
```

In `bitscope/gui/acquisition.py`, change:

```python
                volts_are_absolute=self._scope.calibration.is_absolute,
```

to:

```python
                volts_are_absolute=self._scope.volts_are_absolute,
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `QT_QPA_PLATFORM=offscreen python3 -m pytest -q && ruff check . && ruff format --check .`
Expected: PASS

If `tests/test_gui_acquisition.py`'s stand-in scope lacks `volts_are_absolute`,
add it to that fake alongside its existing `calibration` attribute — the stand-in
exists to model the contract, so the contract changing means it changes too.

- [ ] **Step 5: Commit**

```bash
ruff format .
git add bitscope/scope.py bitscope/gui/acquisition.py tests/test_scope.py tests/test_gui_acquisition.py
git commit -m "fix(scope): offer the window selectable on every channel

widest_window_v is now the intersection across channels rather than the
raw converter window: each channel maps that window to slightly different
input volts, and a bound offered to a caller has to be achievable on all
of them. It also bounds the GUI's channel panel, which must not offer a
window one channel cannot select.

The GUI's device-level volts_are_absolute now comes from
Scope.volts_are_absolute, which is False if any channel is uncalibrated.
Per-channel truth stays on each Trace.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 7: A `channel` mode for the calibration spike

**Files:**
- Modify: `spike/calibrate_absolute.py`

**Interfaces:**
- Consumes: `Scope.correction`, `Scope.calibration`, the existing `measure_dc`.
- Produces: `python3 spike/calibrate_absolute.py channel --applied V --channel A`
  printing that channel's `gain` and `offset_v`.

Spikes are exempt from the test suite by convention; the arithmetic it relies on
is covered in `tests/test_calibrate.py`. Keep it a reporting script.

- [ ] **Step 1: Add the mode**

In `spike/calibrate_absolute.py`, add `"channel"` to the `mode` choices:

```python
    ap.add_argument("mode", choices=("voltage", "time", "channel"))
```

Add a `--zero` flag, since a channel's offset needs a grounded reading:

```python
    ap.add_argument(
        "--zero",
        action="store_true",
        help="measure this channel's offset from a grounded input instead of its gain",
    )
```

- [ ] **Step 2: Implement the branch**

Add before the `--- paste into bitscope/models.py ---` block:

```python
    if args.mode == "channel":
        name = args.channel
        if args.zero:
            reported, spread = measure_dc(scope, name, 0.0)
            correction = scope.correction(name)
            # Back the stored offset out, exactly as the gain branch below backs
            # out the stored gain. measure_dc reads through Scope.capture, which
            # has already applied the correction: printing -reported would only
            # be right for a channel whose stored offset is zero, and would
            # oscillate between two wrong values across successive runs.
            print(f"\n  grounded {name}: {reported:+.4f} V (+/- {spread:.4f})")
            print("\n--- paste into bitscope/models.py ---\n")
            print(f'  "channel_{name.lower()}_offset_v": '
                  f"{correction.offset_v - reported:.4f}")
            return 0
        applied = args.applied[0]
        reported, spread = measure_dc(scope, name, applied)
        correction = scope.correction(name)
        # measure_dc reports through the *current* correction, so back it out
        # before computing the new one, or each run compounds the last.
        raw = correction.unapply(reported)
        print(f"\n  applied {applied:.4f} V   raw {raw:.4f} V   (+/- {spread:.4f})")
        print("\n--- paste into bitscope/models.py ---\n")
        print(f'  "channel_{name.lower()}_gain": '
              f"{(applied - correction.offset_v) / raw:.5f}")
        return 0
```

**Why the `unapply`:** `measure_dc` goes through `Scope.capture`, which already
applies the channel's correction. Computing a new gain from an already-corrected
reading would multiply the old correction into the new one, and every re-run
would drift further. This is the same reciprocal trap as `counts_per_volt` in
C-28, in a different place.

- [ ] **Step 3: Check it runs**

Run: `python3 spike/calibrate_absolute.py channel --applied 3.3 --channel A`
Expected: prints a gain near 1.0 for a 3.3 V source on channel A

Run: `python3 spike/calibrate_absolute.py channel --zero --applied 0 --channel B`
Expected: prints an offset of a few millivolts

- [ ] **Step 4: Lint**

Run: `ruff check spike/calibrate_absolute.py && ruff format --check spike/calibrate_absolute.py`
Expected: `All checks passed!`

- [ ] **Step 5: Commit**

```bash
ruff format .
git add spike/calibrate_absolute.py
git commit -m "feat(spike): add a per-channel calibration mode

Measures one channel's gain against a known source, or its offset from a
grounded input. Backs the channel's existing correction out of the
reading before computing the new one -- measure_dc goes through
Scope.capture, which already applies it, so a naive re-run would multiply
the old correction into the new one and drift further every time. Same
reciprocal trap as counts_per_volt in C-28, somewhere else.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 8: Hardware verification

**Files:**
- Test: `tests/test_hardware.py`

**Interfaces:**
- Consumes: everything above. Uses the existing `scope` and `loopback_channel` fixtures.

**Bench setup:** AWG jumpered to CHA, CHB grounded, GUI closed.

- [ ] **Step 1: Write the failing test**

Insert before `def test_stopping_the_generator_silences_the_pin` in
`tests/test_hardware.py`:

```python
def test_both_channels_report_the_same_voltage_for_one_source(scope):
    """The check this whole change exists for.

    A single source on both channels must read the same, whatever each
    channel's own gain turns out to be. Substitution measured the two within
    0.08% on 2026-09-20; this holds that. Ground both channels rather than
    driving them, so no jumper move is needed between the two readings.
    """
    traces = scope.capture(channels=("A", "B"), duration_s=2e-3, samples=1000,
                           volts=(-1.0, 4.5), timeout_s=0.3)
    a, b = traces["A"].mean_v, traces["B"].mean_v
    assert abs(a - b) < 0.05, (
        f"grounded channels disagree by {abs(a - b) * 1000:.1f} mV; "
        "one channel's correction is wrong"
    )


def test_a_grounded_channel_reads_zero_on_both_channels(scope):
    """A grounded channel reads zero on both channels, not just one.

    Each channel's offset comes from its own grounded reading, so each must
    read zero when grounded --- not only the one it was fitted from.
    """
    traces = scope.capture(channels=("A", "B"), duration_s=2e-3, samples=1000,
                           volts=(-1.0, 4.5), timeout_s=0.3)
    for name in ("A", "B"):
        assert abs(traces[name].mean_v) < 0.05, (
            f"grounded channel {name} reads {traces[name].mean_v:+.4f} V"
        )
```

**Before running:** move the AWG jumper off CHA and ground CHA as well, so both
channels are grounded. Restore AWG→CHA afterwards for the rest of the tier.

- [ ] **Step 2: Run the tests**

Run: `python3 -m pytest -q -m hardware -k "same_voltage or grounded_channel_reads_zero"`
Expected: PASS. A failure here means a correction is wrong, not that the test is.

- [ ] **Step 3: Restore the bench and run the whole tier**

Restore AWG→CHA, leave CHB grounded.

Run: `python3 -m pytest -q -m hardware`
Expected: every test passes

- [ ] **Step 4: Run the full matrix**

Run: `for e in esb311 esb312 esb313; do QT_QPA_PLATFORM=offscreen ~/miniforge3/envs/$e/bin/python3 -m pytest -q; done && make -C docs strict`
Expected: identical counts on all three, `build succeeded`

- [ ] **Step 5: Commit**

```bash
git add tests/test_hardware.py
git commit -m "test(hardware): check both channels agree on one source

The check the per-channel work exists for: a single source on both
channels must read the same, whatever each channel's own gain turns out
to be, and a grounded channel must read zero on both rather than only on
the one its offset was fitted from.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 9: Documentation and D-0022

**Files:**
- Modify: `.claude/ARCHITECTURE.md`
- Modify: `.claude/DECISIONS.md`
- Modify: `.claude/JOURNAL.md`
- Modify: `.claude/CLAUDE.md`
- Modify: `.claude/specs/2026-09-20-per-channel-calibration-design.md`

- [ ] **Step 1: ARCHITECTURE**

Under "Absolute voltage scale", add a subsection recording that the converter
calibration is shared and the correction is per channel, with the six constants
and their provenance. State plainly that `channel_b_gain` is 1.0 by construction
and that a bench pass measuring both channels against one reference would give
both non-trivial gains.

- [ ] **Step 2: DECISIONS — D-0022**

Record the two-layer split. The entry must carry the register-level fact that
makes the alternative false, because that is what is easy to lose:
`ConverterLo` (0x64) and `ConverterHi` (0x66) are single registers, so one
`ConverterCalibration` per channel would imply per-channel windows the hardware
cannot select and would make `settings_for` ambiguous on a dual capture. Record
the window-union rule as the answer to the same ambiguity within the chosen
design.

- [ ] **Step 3: JOURNAL**

A session entry. Note what the change does *not* buy: the channels differ by
0.08 % against a reference contributing ~2 %, so this removes an unbounded
assumption rather than an error anyone could measure today.

- [ ] **Step 4: CLAUDE.md**

Add to "Facts that are expensive to rediscover": the converter is shared and one
window is chopped between channels, so per-channel differences live in
`ChannelCorrection`; anything converting counts needs the channel's correction as
well as the calibration.

- [ ] **Step 5: Mark the spec superseded and commit**

Add a line at the top of the design spec: `**Status:** implemented 2026-09-21,
see D-0022` — per the `.claude/specs/` row in CLAUDE.md's table, a spec describes
an intention and stops being the truth once the work lands.

```bash
make -C docs strict
git add .claude/
git commit -m "docs: record the per-channel calibration split as D-0022

Carries the register-level fact that decided the shape: ConverterLo and
ConverterHi are single registers, so one ADC window is chopped between
channels and a ConverterCalibration per channel would imply per-channel
windows the hardware cannot select.

Also records what the change does not buy. The channels differ by 0.08%
against a reference contributing ~2%, so this removes an unbounded
assumption rather than an error anyone could measure today.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```
