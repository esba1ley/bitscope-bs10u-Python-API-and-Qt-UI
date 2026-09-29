The real-time GUI
=================

An optional Qt front end: a live oscilloscope, and --- once later milestones
land --- spectrum, waterfall and persistence displays. It is an **extra**, not
part of the driver. Importing ``bitscope`` does not import Qt, so the
headless driver keeps working on a machine with no GUI stack at all.

.. code-block:: sh

   pip install -e '.[gui]'
   bitscope-scope                      # discovers the instrument
   bitscope-scope /dev/cu.usbserial-BSVXIUHK --samples 2000

.. figure:: _static/gui_m3_scope.png
   :alt: The oscilloscope window showing a 2 kHz triangle wave on channel A
   :width: 100%

   The generator looped back to channel A, producing a 2 kHz triangle, with
   channel B enabled and grounded. Both axes are anchored, so neither carries
   the qualifier the GUI shows while a scale is referred to nothing and the
   status bar carries no badge; see :ref:`gui-honesty`.

What is built
-------------

The GUI is being delivered in milestones, listed in ``.claude/PLAN.md``. A
usable oscilloscope is there now: both channels, timebase and sample count,
input window, trigger source, level, edge and position, the built-in generator,
and per-channel measurements --- plus three optional displays. The persistence
display follows.

The input window opens on ``-1 … +4.5 V`` and stays there when an instrument
connects; **Widest** stretches it to the device's full range. That is worth
knowing before reading a number off the screen: the widest window cannot clip,
but its bottom sits in the converter's saturation knee and it reads several
percent out --- enough to show a signal that never leaves the positive rail
dipping below zero. :doc:`using` has the measurements.

Optional displays
-----------------

Spectrum, waterfall and X/Y each live in a dock, hidden until switched on from
the **View** menu. Docks rather than tabs, because a spectrum is most useful
*while* watching the waveform it came from and tabs would make the two mutually
exclusive; hidden by default because each costs an FFT or a raster update per
frame, and a first window full of empty plots explains nothing.

.. figure:: _static/gui_m4_views.png
   :alt: The oscilloscope with the waterfall dock open
   :width: 100%

   The waterfall, with the generator stepped from 1 kHz to 3 kHz partway
   through. History runs newest-first from the top, so the step appears about
   25 captures ago; the fainter stripes at 2x and 3x the fundamental are its
   harmonics, moving with it.

**Spectrum** shows one channel as either a single FFT or a Welch PSD. Both are
offered rather than one being chosen, because they answer different questions
--- see :doc:`analysis`. DC is dropped: the generator is unipolar and the front
end has an offset, so bin zero towers over everything.

.. figure:: _static/gui_m4_spectrum.png
   :alt: The spectrum dock showing a 3 kHz tone and its harmonics
   :width: 100%

   The spectrum, with the log frequency axis labelled only at powers of ten and
   the peak marker on the fundamental. The intermediate ticks are still drawn,
   unlabelled --- they are what makes a log axis read as logarithmic.

**Waterfall** stacks one spectrum per capture, newest at the top, and shows what
a single spectrum cannot: whether a peak is steady, drifting or intermittent.
Its frequency axis is logarithmic by default, like the spectrum's. **Detail**
zero-pads the transform, which interpolates between bins.

Both frequency displays take an explicit **Range**, a low and a high in hertz,
rather than always showing the whole band --- a few-kilohertz tone inside a
300 kHz Nyquist is one pixel wide at full span. The spin boxes step
adaptively, because a fixed step across five decades is an endurance test
rather than a control.

.. note::

   The waterfall's columns are **resampled** onto a log grid rather than simply
   drawn against a log axis. An image's columns are uniform by construction, so
   putting linearly spaced FFT bins under a logarithmic axis would misplace
   every one of them --- plausibly, and wrongly. See :doc:`analysis`.

   One welcome consequence: the log grid is defined by the selected range
   rather than by the transform's length, so changing the timebase no longer
   throws the history away. On the linear scale it still must, because there
   the columns *are* the FFT's own bins.

.. note::

   Detail does not add resolution. Frequency resolution is **1/duration** ---
   a 5 ms window gives 200 Hz bins, so a 10 kHz span holds only 50 real bins
   however many samples are taken. To resolve finer, lengthen the capture
   window; Detail only stops the result looking blocky.

   There is a trade-off in the timebase, and it is unavoidable rather than a
   shortcoming: a long window gives a fine spectrum and an unreadably dense
   time-domain trace, and a short one does the reverse.

**X/Y** plots channel A against channel B with time eliminated, which makes the
*relationship* between them visible: a straight line means they are in phase, an
ellipse that they are not, and a closed figure with lobes that their frequencies
are in a small integer ratio. It needs both channels, and says so rather than
showing an empty box if only one is captured.

.. figure:: _static/gui_m4_xy.png
   :alt: The X/Y view with the generator on channel A and channel B grounded
   :width: 100%

   Honest but undramatic: with the generator on A and B jumpered to ground, B
   is constant and the figure is a vertical line. A Lissajous needs a signal on
   *both* channels --- feed the generator to both, or bring in an external
   source, and the phase relationship becomes the shape of the figure.

   Each axis is labelled from its own channel, so one may carry the
   uncalibrated qualifier while the other does not.

.. note::

   pyqtgraph's log mode transforms the data to log10 and lets the axis show
   exponents. Combining that with ``units=`` and an automatic SI prefix gives
   ticks reading 10\ :sup:`-227` and an axis labelled "frequency (e27Hz)", and
   places any marker positioned by raw frequency far off-screen. The spectrum
   view therefore keeps its peak frequency in hertz and converts when placing
   the marker, and puts the unit in the label text where nothing can scale it.

Controls
--------

Each control panel does one thing and knows nothing about the others: it turns
its widget state into a settings object, and that is all. The window folds them
together and sends the result to the worker in a single message.

That leaves two places where controls genuinely interact, and both are resolved
in the window rather than between the panels:

- The **trigger level** is bounded by the input window. A level outside the
  window can never be crossed, so the trigger would never fire --- which looks
  like a broken instrument rather than a setting.
- The **trigger source** is restricted to channels actually being captured. The
  driver rejects triggering on a channel it was not asked to capture, and a
  rejection mid-run stops acquisition over a setting.

Two more invalid states are refused where they arise: the last enabled channel
cannot be switched off, and an inverted voltage window is pushed apart rather
than sent to the driver.

.. note::

   Controls that a user actuates are tested with real mouse events, not with
   ``setChecked()``. The generator's output control was originally a
   ``QCheckBox``, which accepts clicks only within its indicator and text while
   a form layout stretches it across the row --- so most of what looked like
   the control was dead. Every test passed, because every test set the state
   rather than clicking it. See ``.claude/JOURNAL.md`` C-16.

.. note::

   Limits that come from the instrument are rounded **inwards** to the
   precision the control displays. A spin box showing two decimals rounds its
   range to the nearest hundredth, so a true limit of 9.9555 V would become a
   selectable 9.96 V --- which the device cannot reach. The first run of the
   finished window failed exactly that way, on a value the interface itself had
   offered.

Measurements
------------

Peak-to-peak, mean, RMS and frequency, per channel, updated at 5 Hz rather than
the plot's 30 Hz --- frequency estimation costs an FFT per channel, and a
four-digit readout changing thirty times a second is unreadable anyway.

A channel whose peak-to-peak is under 1 % of the selected window reads ``--``
for frequency rather than a number. Estimating a frequency from noise always
*succeeds* --- the FFT has a largest bin either way --- and a grounded channel
confidently reporting 1,950.6 Hz is worse than no reading, because it looks
like a measurement.

.. _gui-threading:

Threading
---------

D-0008 chose a synchronous core, and said that if a Qt GUI ever materialised
the core should be wrapped in a worker thread rather than having asyncio
retrofitted through the stack. That is exactly what
:class:`~bitscope.gui.acquisition.AcquisitionWorker` does.

.. figure:: uml/sequence-acquisition-thread.svg
   :alt: Sequence diagram of the acquisition worker thread
   :width: 100%

   Opening, free-running and closing. Everything that touches the instrument
   happens on the worker thread; everything that touches a widget happens on
   the GUI thread; the boundary is crossed only by signals.

Three rules, each with a test behind it:

1. The :class:`~bitscope.scope.Scope` is **constructed inside the worker
   thread**, never handed across one.
2. The GUI thread never touches ``Scope``, ``VirtualMachine`` or
   ``Transport``. It sends settings and receives traces, both by signal.
3. A free run re-arms through a zero-delay timer rather than a ``while`` loop,
   so ``configure`` and ``stop`` are delivered *between* captures instead of
   waiting out a run that never ends.

.. warning::

   Qt chooses a connection type from the **receiver**. Connecting a QObject's
   slot that lives on the GUI thread gives a queued connection --- which is
   what makes ``traceReady -> ScopeView.show_traces`` safe. Connecting a bare
   callable gives a *direct* connection, and it runs on the thread that
   emitted: the worker. Anything connected that way must be as thread-safe as
   code written inside the worker itself.

Display rate is not acquisition rate
------------------------------------

The worker emits every trace it captures; each view keeps only the most recent
one and repaints on a 30 Hz timer, dropping the rest. Every display inherits
this from :class:`~bitscope.gui.views.base.ThrottledView`, so opening three
docks does not mean three times the work per capture --- it means three views
each drawing at most 30 times a second, whatever the instrument is doing. The two rates are
deliberately independent --- a backlog would grow without bound and show a
signal from ten seconds ago.

Dropped *frames* are not dropped *data*: the capture counter in the status bar
counts every capture, and the dropped-frame count is reported separately so the
distinction is visible rather than implied.

.. _gui-honesty:

Saying which numbers are trustworthy
------------------------------------

:attr:`~bitscope.scope.Trace.volts_are_absolute` and
:attr:`~bitscope.scope.Trace.seconds_are_absolute` both report ``True`` on this
unit today --- time to about ± 25 ppm, volts to ~2 %. Read either as "referred
to a reference outside the instrument", never as "accurate"; :doc:`calibration`
carries what each one is anchored to and what that anchor is worth.

The GUI surfaces whichever answer it gets rather than burying it. While a scale
is referred to nothing, the axis labels read ``volts (uncalibrated)`` and
``time from trigger (uncalibrated)`` and a badge sits in the status bar; once
it is anchored, the qualifier and the badge disappear with **no GUI change**,
because the constants are data, not structure. There is a test for exactly
that, and it is what made the change of state a no-op here.

Units are shown either way, and SI prefixes still applied --- the numbers
really are volts and seconds. What the qualifier speaks to is whether the scale
is referred to anything at all. On the scope view the volts answer is the
conservative one over every trace drawn, since each channel carries its own gain
(D-0022) and there is one Y axis for both. The X/Y view is the exception: its
axes *are* the channels, one each, so each is labelled from its own.

Running the tests
-----------------

.. code-block:: sh

   QT_QPA_PLATFORM=offscreen pytest -q -m gui                    # widgets, no instrument
   QT_QPA_PLATFORM=offscreen pytest -q -m "gui and hardware"     # needs a BS10U

The ``gui`` tier runs in the default suite, because PySide6 and pyqtgraph are
installed across the development matrix. Each test skips itself if they are
absent, and one test --- deliberately carrying no ``gui`` marker, since it
protects the no-Qt configuration --- asserts that importing the driver pulls in
no Qt at all.
