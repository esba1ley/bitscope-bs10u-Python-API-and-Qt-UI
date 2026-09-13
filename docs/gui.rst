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

.. figure:: _static/gui_m2_scope.png
   :alt: The oscilloscope window showing a 1 kHz sine on channel A
   :width: 100%

   The generator looped back to channel A, free-running with channel B
   enabled. Both axes and the status bar say plainly that the scales are not
   traceable; see :ref:`gui-honesty`.

What is built
-------------

The GUI is being delivered in milestones, listed in ``.claude/PLAN.md``. At
present the acquisition worker and the time-domain view are done: run, stop,
single, and a channel-B toggle. Timebase, trigger and window controls, the
generator panel and the meter readouts are the next milestone; the spectrum,
waterfall and persistence displays follow.

.. _gui-threading:

Threading
---------

D-0008 chose a synchronous core, and said that if a Qt GUI ever materialised
the core should be wrapped in a worker thread rather than having asyncio
retrofitted through the stack. That is exactly what
:class:`~bitscope.gui.acquisition.AcquisitionWorker` does.

.. code-block:: text

   GUI thread                        Worker QThread
   ----------                        --------------
   widgets, pyqtgraph                AcquisitionWorker
          |                            owns the Scope
          |   signals/slots            owns the serial port
          +---- configure() ---------->|
          |                            | capture()  (blocking)
          |<--- traceReady(TraceSet) --+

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

The worker emits every trace it captures; the view keeps only the most recent
one and repaints on a 30 Hz timer, dropping the rest. The two rates are
deliberately independent --- a backlog would grow without bound and show a
signal from ten seconds ago.

Dropped *frames* are not dropped *data*: the capture counter in the status bar
counts every capture, and the dropped-frame count is reported separately so the
distinction is visible rather than implied.

.. _gui-honesty:

Saying which numbers are trustworthy
------------------------------------

:attr:`~bitscope.scope.Trace.volts_are_absolute` and
:attr:`~bitscope.scope.Trace.seconds_are_absolute` are both ``False`` on this
unit today. The GUI surfaces that rather than burying it: the axis labels read
``volts (uncalibrated)`` and ``time from trigger (uncalibrated)``, and a badge
sits in the status bar.

Units are still shown, and SI prefixes still applied --- the numbers really are
volts and seconds. What is in doubt is whether the scale is traceable to a
reference. When the bench session closes that, the flags become ``True`` and
both the qualifier and the badge disappear with **no GUI change**: the
constants are data, not structure. There is a test for exactly that.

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
