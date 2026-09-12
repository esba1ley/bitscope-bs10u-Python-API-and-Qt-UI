The instrument
==============

Identification
--------------

.. list-table::
   :widths: 30 70
   :header-rows: 0

   * - USB bridge
     - FTDI FT245RL, VID ``0x0403`` / PID ``0x6001``
   * - USB manufacturer
     - ``METACHIP``
   * - USB product
     - ``BA10U BitScope Pocket Analyzer``
   * - Device node (macOS)
     - ``/dev/cu.usbserial-<serial>``
   * - Microcontroller
     - Microchip dsPIC33FJ128GP804
   * - Revision string
     - ``BS001003`` --- ``BS`` + 4-digit model + 2-digit revision

.. note::

   The retail name **BS10U** does not appear on the wire; the USB descriptor
   says ``BA10U``. Upstream ``scopething`` recognises only ``BS000501`` (the
   BS05 Micro) and raises on anything else.

Front panel
-----------

All I/O is on a single **26-pin header**. There is no BNC connector and no
switched attenuator on this model; the SP01A accessory is a passive adapter for
BNC-terminated probes.

.. list-table::
   :widths: 10 20 70
   :header-rows: 1

   * - Count
     - Pins
     - Function
   * - 2
     - CHA, CHB
     - analog inputs
   * - 8
     - L0..L7
     - logic inputs
   * - 1
     - AWG
     - waveform generator output
   * - 11
     - ---
     - one ground adjacent to each signal pin above
   * - 1
     - +5.0 V
     - USB power pass-through
   * - 1
     - +3.3 V
     - regulated source, rated 50 mA
   * - 2
     - GPI, GPO
     - general-purpose in / out

.. warning::

   **Do not infer this model's capabilities from** ``bitlib.h``. Its enums are
   family-wide and cover bench units this device has nothing in common with ---
   ``BL_SOURCE_{POD,BNC,X10,X20,X50,ALT,GND}`` describes the *library's*
   vocabulary, not the hardware. The vendor's own ``report.c`` discovers sources
   by attempting ``BL_Select(BL_SELECT_SOURCE, j)`` and keeping only what the
   device acknowledges. Probe; do not assume.

Specification
-------------

100 MHz analog bandwidth, 40 MSa/s, 12 kB capture buffer, 5.0 Mb/s link. The
bandwidth figure exceeds the sample rate because repetitive signals are captured
by equivalent-time sampling.

Observed idle state
-------------------

Read at first contact, before anything had been written to the unit:

.. code-block:: text

   TraceMode     0x21   0
   BufferMode    0x31   0
   DumpMode      0x1e   0
   KitchenSinkA  0x7b   0
   KitchenSinkB  0x7c   0
   SampleAddress 0x08   0
   ClockTicks    0x2e   20     -> 2 MSa/s against a 40 MHz primary clock
   ClockScale    0x14   1

``TraceOption`` was not among the registers probed, so its power-on value is
unknown and is deliberately not asserted anywhere in the codebase.

.. important::

   ``!`` does not restore these. A register written to a non-default value still
   reads that value after ``!``, after a one-second settle, and after a second
   ``!``. Whether a USB power cycle restores defaults is untested.
