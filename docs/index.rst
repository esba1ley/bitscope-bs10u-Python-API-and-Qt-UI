bitscope
========

A Python driver for the **BitScope BS10U Pocket Analyzer**, replacing the
defunct vendor library (``bitlib`` / ``libBitLib``).

BitScope Designs' web presence went dark after September 2025. The vendor
library was written in Free Pascal and shipped only as 32-bit binaries; no
arm64 build ever existed, and Rosetta 2 cannot run 32-bit code. There is also
no USB driver to write --- the BS10U is an FTDI FT245RL in front of a
dsPIC33FJ128GP804, and macOS already presents it as ``/dev/cu.usbserial-*``.
This package speaks the device's published ASCII virtual-machine protocol over
that serial port.

.. warning::

   **Triggered analog capture works on both channels** and returns volts and
   seconds. Two axes are self-consistent but **not yet traceable**: the voltage
   scale rests on an assumed generator amplitude, and the time base on an
   inherited clock rate. ``v1.0.0`` is not tagged until both are measured
   against a reference. See :doc:`status`.

.. toctree::
   :maxdepth: 2
   :caption: Guide

   overview
   using
   hardware
   protocol
   capture
   generator
   calibration
   analysis
   gui
   architecture
   status

.. toctree::
   :maxdepth: 2
   :caption: Reference

   api/index

Two facts that otherwise cost an afternoon
------------------------------------------

.. important::

   ``!`` does **not** clear the register file. It resynchronises the command
   interpreter and framing only; registers keep their values across a reset.
   Confirmed on hardware against a one-second settle and a second reset. To
   obtain a known state, write it.

.. important::

   Use ``/dev/cu.*``, never ``/dev/tty.*``. On macOS the ``tty.`` node blocks on
   open waiting for carrier detect and will hang a capture.

Indices
-------

* :ref:`genindex`
* :ref:`modindex`
