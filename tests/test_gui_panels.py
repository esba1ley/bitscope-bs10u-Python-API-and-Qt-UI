"""The control panels.

Each panel turns widget state into a frozen settings object and nothing else,
so it can be tested by moving a widget and comparing a dataclass --- no window,
no worker, no instrument.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from bitscope.generator import Waveform
from bitscope.gui.acquisition import AcquisitionSettings, InstrumentInfo
from bitscope.gui.panels import (
    ChannelPanel,
    GeneratorPanel,
    MeterPanel,
    TimebasePanel,
    TriggerPanel,
)
from bitscope.gui.panels.timebase import DURATIONS
from bitscope.gui.panels.trigger import AUTO_TIMEOUT_S

pytestmark = pytest.mark.gui

INFO = InstrumentInfo(
    revision="BS001003",
    port="/dev/fake",
    widest_window_v=(-5.22, 8.03),
)


@pytest.fixture
def timebase(qtbot):
    """Return a TimebasePanel owned by qtbot."""
    panel = TimebasePanel()
    qtbot.addWidget(panel)
    return panel


@pytest.fixture
def channels(qtbot):
    """Return a ChannelPanel owned by qtbot."""
    panel = ChannelPanel()
    qtbot.addWidget(panel)
    return panel


@pytest.fixture
def trigger(qtbot):
    """Return a TriggerPanel owned by qtbot."""
    panel = TriggerPanel()
    qtbot.addWidget(panel)
    return panel


@pytest.fixture
def generator(qtbot):
    """Return a GeneratorPanel owned by qtbot."""
    panel = GeneratorPanel()
    qtbot.addWidget(panel)
    return panel


class TestClickTargets:
    """Every toggle must respond to a click where it looks clickable.

    Reported from the bench: the generator's "On" control did nothing. It was a
    QCheckBox, which accepts clicks only within ``SE_CheckBoxClickRect`` --- its
    indicator and text --- while a QFormLayout stretches the field widget across
    the whole row. Some 160 of its 190 pixels looked like the control and
    silently swallowed clicks.

    ``setChecked()`` cannot catch this: it bypasses hit testing entirely, which
    is why every existing test passed against the bug. These use real mouse
    events at the widget's centre.
    """

    @staticmethod
    def _click(widget):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.mouseClick(widget, Qt.MouseButton.LeftButton)

    def test_the_generator_output_toggles_when_clicked(self, generator, qtbot):
        generator.show()
        qtbot.waitExposed(generator)
        self._click(generator.enabled)
        assert generator.enabled.isChecked(), (
            "a click at the centre of the output control did nothing"
        )
        assert generator.settings().enabled is True

    @pytest.mark.parametrize("name", ["falling", "auto"])
    def test_the_trigger_toggles_respond_to_a_click(self, trigger, qtbot, name):
        trigger.show()
        qtbot.waitExposed(trigger)
        box = getattr(trigger, name)
        before = box.isChecked()
        self._click(box)
        assert box.isChecked() is not before, f"clicking {name} at its centre did nothing"

    def test_enabling_a_channel_by_clicking_works(self, channels, qtbot):
        channels.show()
        qtbot.waitExposed(channels)
        self._click(channels.channel_b)
        assert channels.channels == ("A", "B"), "clicking B at its centre did nothing"

    def test_disabling_a_channel_by_clicking_works(self, channels, qtbot):
        """Channel A can only be switched off while B is on, so enable B first."""
        channels.show()
        qtbot.waitExposed(channels)
        channels.channel_b.setChecked(True)
        self._click(channels.channel_a)
        assert channels.channels == ("B",), "clicking A at its centre did nothing"


class TestTimebase:
    """Window and sample count."""

    def test_the_default_selection_is_a_real_duration(self, timebase):
        assert timebase.duration_s in [seconds for _label, seconds in DURATIONS]

    def test_selecting_a_window_changes_the_settings(self, timebase):
        timebase.duration.setCurrentIndex(0)
        applied = timebase.apply_to(AcquisitionSettings())
        assert applied.duration_s == DURATIONS[0][1]

    def test_the_sample_count_is_carried_through(self, timebase):
        timebase.samples.setValue(4096)
        assert timebase.apply_to(AcquisitionSettings()).samples == 4096

    def test_changing_a_control_announces_it(self, timebase, qtbot):
        with qtbot.waitSignal(timebase.changed, timeout=1000):
            timebase.samples.setValue(2000)

    def test_apply_to_leaves_the_original_untouched(self, timebase):
        original = AcquisitionSettings(samples=7)
        timebase.samples.setValue(2000)
        assert timebase.apply_to(original).samples == 2000
        assert original.samples == 7


class TestChannels:
    """Channel enables and the input window."""

    def test_channel_a_is_on_by_default(self, channels):
        assert channels.channels == ("A",)

    def test_enabling_b_captures_both_in_order(self, channels):
        channels.channel_b.setChecked(True)
        assert channels.channels == ("A", "B")
        assert channels.apply_to(AcquisitionSettings()).channels == ("A", "B")

    def test_the_last_channel_cannot_be_turned_off(self, channels):
        """Zero channels is rejected by the driver; the run would stop on a click."""
        channels.channel_a.setChecked(False)
        assert channels.channels == ("A",), "the only enabled channel stayed on"
        assert channels.channel_a.isChecked()

    def test_either_channel_may_be_the_last_one(self, channels):
        channels.channel_b.setChecked(True)
        channels.channel_a.setChecked(False)
        assert channels.channels == ("B",)
        channels.channel_b.setChecked(False)
        assert channels.channels == ("B",)

    def test_the_window_is_bounded_by_what_the_device_can_select(self, channels):
        channels.set_limits(INFO)
        assert channels.low_v.minimum() == pytest.approx(INFO.widest_window_v[0])
        assert channels.high_v.maximum() == pytest.approx(INFO.widest_window_v[1])

    def test_limits_leave_the_window_where_it_was(self, channels):
        """Connecting must not drag the window into the converter's knee.

        ``set_limits`` once ended by selecting the widest window, so the panel
        discarded its own default the moment an instrument appeared. The widest
        window is the *least* accurate one the device offers: its bottom sits in
        the converter's saturation knee, where the affine model is a straight
        line through a curve. Measured on a 0--3.3 V source, the widest window
        read the span 2.9% wide and shifted it down 0.15 V, which put a rail
        that genuinely sits at ground a quarter of a volt below zero --- a
        unipolar signal displayed as bipolar. See JOURNAL C-34 and D-0024.
        """
        before = channels.window_v
        channels.set_limits(INFO)
        assert channels.window_v == pytest.approx(before)

    def test_a_window_the_device_cannot_reach_is_pulled_inside(self, channels):
        """Narrower limits must still capture a window that now lies outside."""
        channels.low_v.setValue(-1.0)
        channels.high_v.setValue(4.5)
        channels.set_limits(InstrumentInfo("BS001003", "/dev/fake", widest_window_v=(0.0, 3.0)))
        low, high = channels.window_v
        assert (low, high) == pytest.approx((0.0, 3.0))

    def test_the_widest_button_still_reaches_the_widest(self, channels):
        """Accuracy is the default; maximum headroom stays one click away."""
        channels.set_limits(INFO)
        channels.select_widest()
        assert channels.window_v == pytest.approx(INFO.widest_window_v)

    def test_a_rounded_limit_never_widens_the_window(self, qtbot, monkeypatch):
        """Found on hardware: the UI offered a window the device cannot select.

        The real top of range is not a round number. A spin box showing two
        decimals rounds its range outwards to the nearest hundredth, offering a
        top the driver then rejects --- so the capture fails and the run stops
        over a value the UI itself put in front of the user.

        Both halves must mirror production or the guard is theatre. The limit
        is :attr:`~bitscope.scope.Scope.widest_window_v`, which is the
        intersection over the channels rather than the raw converter window;
        acceptance is :meth:`~bitscope.scope.Scope.capture`'s own computation,
        which unapplies each captured channel's correction and takes the union
        before calling ``settings_for`` (D-0022). Driving ``settings_for``
        directly tested a pipeline that no longer exists.
        """
        from bitscope.scope import Scope
        from bitscope.transport import FakeLink, Transport
        from bitscope.vm import VirtualMachine

        scope = Scope(vm=VirtualMachine(Transport(FakeLink([(b"?", [b"?\rBS001003\r"])]))))
        widest = scope.widest_window_v

        panel = ChannelPanel()
        qtbot.addWidget(panel)
        panel.set_limits(InstrumentInfo("BS001003", "/dev/fake", widest_window_v=widest))
        # Reach the edge deliberately: set_limits no longer moves the window
        # there, but the Widest button does, and that is where rounding bites.
        panel.select_widest()

        low, high = panel.window_v
        assert low >= widest[0] and high <= widest[1], (
            f"the panel offers {low}..{high}, outside the device's {widest}"
        )

        # And the driver must accept what the panel offers. Stop at the point
        # the window has been computed, since there is no instrument behind it.
        class _WindowComputedError(Exception):
            """Raised once the window has been computed, in place of a capture."""

        def _stop(*_args, **_kwargs):
            raise _WindowComputedError

        monkeypatch.setattr("bitscope.scope.capture", _stop)
        with pytest.raises(_WindowComputedError):
            scope.capture(channels=("A", "B"), volts=(low, high))

    def test_an_inverted_window_is_pushed_apart(self, channels):
        """An inverted window raises on the worker thread and stops the run."""
        channels.set_limits(INFO)
        channels.low_v.setValue(5.0)
        channels.high_v.setValue(1.0)
        low, high = channels.window_v
        assert high > low, f"window collapsed to {low}..{high}"

    def test_the_window_reaches_the_settings(self, channels):
        channels.set_limits(INFO)
        channels.low_v.setValue(-1.0)
        channels.high_v.setValue(4.5)
        assert channels.apply_to(AcquisitionSettings()).volts == pytest.approx((-1.0, 4.5))


class TestTrigger:
    """Source, level, edge, position and the auto timeout."""

    def test_defaults_reach_the_settings(self, trigger):
        applied = trigger.apply_to(AcquisitionSettings())
        assert applied.trigger == "A"
        assert applied.trigger_falling is False
        assert applied.trigger_position == pytest.approx(0.25)
        assert applied.timeout_s == AUTO_TIMEOUT_S

    def test_the_position_slider_is_a_percentage(self, trigger):
        trigger.position.setValue(75)
        assert trigger.apply_to(AcquisitionSettings()).trigger_position == pytest.approx(0.75)

    def test_the_edge_can_be_inverted(self, trigger):
        trigger.falling.setChecked(True)
        assert trigger.apply_to(AcquisitionSettings()).trigger_falling is True

    def test_turning_auto_off_waits_indefinitely(self, trigger):
        trigger.auto.setChecked(False)
        assert trigger.apply_to(AcquisitionSettings()).timeout_s is None

    def test_the_level_is_bounded_by_the_window(self, trigger):
        """A level outside the window can never be crossed."""
        trigger.set_window(-1.0, 4.5)
        trigger.level_v.setValue(99.0)
        assert trigger.level_v.value() == pytest.approx(4.5)

    def test_narrowing_the_window_does_not_announce_a_change(self, trigger, qtbot):
        """Re-bounding is bookkeeping; it must not trigger a settings push."""
        with qtbot.assertNotEmitted(trigger.changed):
            trigger.set_window(-1.0, 4.5)

    def test_only_captured_channels_are_offered_as_sources(self, trigger):
        trigger.restrict_sources(("B",))
        assert [trigger.source.itemText(i) for i in range(trigger.source.count())] == ["B"]
        assert trigger.apply_to(AcquisitionSettings()).trigger == "B"

    def test_restricting_keeps_the_current_source_when_it_survives(self, trigger):
        trigger.source.setCurrentText("B")
        trigger.restrict_sources(("A", "B"))
        assert trigger.source.currentText() == "B"

    def test_restricting_announces_a_forced_change(self, trigger, qtbot):
        trigger.source.setCurrentText("B")
        with qtbot.waitSignal(trigger.changed, timeout=1000):
            trigger.restrict_sources(("A",))
        assert trigger.source.currentText() == "A"

    def test_restricting_to_the_same_set_is_a_no_op(self, trigger, qtbot):
        with qtbot.assertNotEmitted(trigger.changed):
            trigger.restrict_sources(("A", "B"))


class TestGenerator:
    """Shape, frequency and output range."""

    def test_it_starts_switched_off(self, generator):
        assert generator.settings().enabled is False

    def test_enabling_announces_the_settings(self, generator, qtbot):
        with qtbot.waitSignal(generator.changed, timeout=1000) as blocker:
            generator.enabled.setChecked(True)
        settings = blocker.args[0]
        assert settings.enabled is True
        assert settings.frequency_hz == pytest.approx(1000.0)

    def test_every_built_in_shape_is_offered(self, generator):
        offered = {generator.waveform.itemData(i) for i in range(generator.waveform.count())}
        assert offered == set(Waveform)

    def test_the_selected_shape_reaches_the_settings(self, generator):
        index = generator.waveform.findData(Waveform.SQUARE)
        generator.waveform.setCurrentIndex(index)
        assert generator.settings().waveform is Waveform.SQUARE

    def test_the_output_cannot_be_asked_to_swing_below_ground(self, generator):
        """The generator is unipolar; a negative request would silently clip."""
        generator.low_v.setValue(-2.0)
        assert generator.settings().low_v >= 0.0

    def test_an_inverted_output_range_is_pushed_apart(self, generator):
        generator.low_v.setValue(3.0)
        generator.high_v.setValue(1.0)
        settings = generator.settings()
        assert settings.high_v > settings.low_v

    def test_the_actual_frequency_is_displayed(self, generator):
        generator.frequency_hz.setValue(1000.0)
        generator.show_actual(generator.settings().replace(enabled=True, frequency_hz=1005.4))
        assert "1,005.4" in generator.actual.text()

    def test_a_quantised_frequency_shows_its_error(self, generator):
        """The wavetable quantises the frequency, sometimes visibly."""
        generator.frequency_hz.setValue(1000.0)
        generator.show_actual(generator.settings().replace(enabled=True, frequency_hz=1005.4))
        assert "+5.4" in generator.actual.text()

    def test_an_exact_frequency_shows_no_error(self, generator):
        generator.frequency_hz.setValue(1000.0)
        generator.show_actual(generator.settings().replace(enabled=True, frequency_hz=1000.0))
        assert "(" not in generator.actual.text()

    def test_switching_off_says_so(self, generator):
        generator.show_actual(generator.settings().replace(enabled=False))
        assert generator.actual.text() == "off"


class TestMeters:
    """Numeric readouts, on their own slower timer."""

    @pytest.fixture
    def meters(self, qtbot):
        """Return a MeterPanel refreshing fast enough for a test to wait on."""
        panel = MeterPanel(refresh_hz=60.0)
        qtbot.addWidget(panel)
        return panel

    @staticmethod
    def _traces(**kwargs):
        from tests.test_gui_views import make_traces

        return make_traces(**kwargs)

    def test_readings_appear_for_each_channel(self, meters, qtbot):
        meters.show_traces(self._traces(channels=("A", "B")))
        qtbot.waitUntil(lambda: meters.updates >= 1, timeout=2000)
        assert meters.reading("A")[0] == "CHA"
        assert meters.reading("B")[0] == "CHB"

    def test_the_measurements_match_the_trace(self, meters, qtbot):
        # Several cycles: the FFT bin spacing is 1/span, so the default
        # sub-cycle fixture cannot resolve a frequency at all.
        traces = self._traces(n=2000, span_s=1e-2)
        meters.show_traces(traces)
        qtbot.waitUntil(lambda: meters.updates >= 1, timeout=2000)
        _name, vpp, mean, rms, frequency = meters.reading("A")
        assert vpp == f"{traces['A'].peak_to_peak_v:.3f} V"
        assert mean == f"{traces['A'].mean_v:.3f} V"
        assert rms == f"{traces['A'].rms_v:.3f} V"
        # The fixture generates a 1 kHz sinusoid.
        assert float(frequency.removesuffix(" Hz").replace(",", "")) == pytest.approx(
            1000.0, rel=0.02
        )

    def test_a_channel_that_stops_being_captured_loses_its_row(self, meters, qtbot):
        meters.show_traces(self._traces(channels=("A", "B")))
        qtbot.waitUntil(lambda: meters.updates >= 1, timeout=2000)
        meters.show_traces(self._traces(channels=("A",)))
        qtbot.waitUntil(lambda: meters.updates >= 2, timeout=2000)
        with pytest.raises(KeyError):
            meters.reading("B")

    def test_only_the_newest_trace_is_measured(self, meters, qtbot):
        """Meters throttle like the plot; an FFT per capture would be wasted."""
        for _ in range(10):
            meters.show_traces(self._traces())
        qtbot.waitUntil(lambda: meters.updates >= 1, timeout=2000)
        assert meters.updates == 1

    def test_clearing_removes_every_row(self, meters, qtbot):
        meters.show_traces(self._traces())
        qtbot.waitUntil(lambda: meters.updates >= 1, timeout=2000)
        meters.clear()
        with pytest.raises(KeyError):
            meters.reading("A")

    def test_the_frequency_uses_only_the_evenly_sampled_part(self, meters, qtbot):
        """A shot-mode record is sampled at two rates; estimating across both lies.

        The pre-trigger tone here is the louder, so reading the whole record
        reports it instead of the signal after the trigger. JOURNAL C-30.
        """
        import numpy as np

        traces = self._traces(n=4000, span_s=2e-2)
        trace = traces["A"]
        rate = trace.sample_rate_hz
        split = 2000
        seconds = np.arange(4000) / rate
        volts = 1.65 + 0.4 * np.sin(2 * np.pi * 3200.0 * seconds)
        volts[:split] = 1.65 + 1.6 * np.sin(2 * np.pi * 800.0 * seconds[:split])
        object.__setattr__(trace, "volts", volts)
        object.__setattr__(trace, "trigger_index", split)
        object.__setattr__(trace, "pre_trigger_sample_rate_hz", rate / 2)

        meters.show_traces(traces)
        qtbot.waitUntil(lambda: meters.updates >= 1, timeout=2000)
        cell = meters.reading("A")[4]
        reading = float(cell.removesuffix(" Hz").replace(",", ""))
        assert reading == pytest.approx(3200.0, rel=0.05)

    def test_a_flat_channel_reports_no_frequency(self, meters, qtbot):
        """Estimating a frequency from noise always succeeds, and always lies.

        Seen on hardware: a grounded channel read 1,950.6 Hz, which looks like
        a measurement rather than the absence of one.
        """
        import numpy as np

        traces = self._traces(n=2000, span_s=1e-2)
        flat = traces["A"]
        object.__setattr__(flat, "volts", np.full(len(flat.volts), 1.65))
        meters.show_traces(traces)
        qtbot.waitUntil(lambda: meters.updates >= 1, timeout=2000)
        assert meters.reading("A")[4] == "--"

    def test_a_nonpositive_refresh_is_refused(self):
        with pytest.raises(ValueError, match="must be positive"):
            MeterPanel(refresh_hz=0)
