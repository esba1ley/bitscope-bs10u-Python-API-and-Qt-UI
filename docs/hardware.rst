The instrument
==============

.. figure:: _static/BitScope_BS10_sigrok.png
   :alt: Front panel of the BitScope BS10U: a 26-pin header with the CHA and
         CHB LEDs to its left and the Logic LED to its right
   :width: 70%

   The BS10U. All I/O is on the front header. The panel labels the logic
   inputs D0..D7, which this documentation calls L0..L7. Photograph by Bert,
   from the `sigrok wiki <https://sigrok.org/wiki/File:BitScope_BS10.png>`__,
   CC BY-SA 3.0.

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

All I/O is on a single **26-pin header**; its layout, and how each hardware
test is wired to it, are in :doc:`bench`. There is no BNC connector and no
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

The board
---------

.. figure:: _static/BitScope_BS10_PCB_top_sigrok.jpg
   :alt: Top side of a BS10U circuit board, Rev 2.1, with the dsPIC
         microcontroller, FTDI USB chip, ADC, a 20 MHz crystal and two green
         trimmer capacitors
   :width: 90%

   A BS10U board, silkscreened Rev 2.1. Photograph by Bert, from the
   `sigrok wiki <https://sigrok.org/wiki/File:BitScope_BS10_PCB_top.jpg>`__,
   CC BY-SA 3.0. This is not necessarily the revision of every unit.

Identified from the markings in that photograph:

.. list-table::
   :widths: 12 38 50
   :header-rows: 1

   * - Ref
     - Part
     - Role
   * - U1
     - Microchip dsPIC33FJ128GP804
     - Runs the BitScope virtual machine
   * - U2
     - FTDI FT245RL
     - USB bridge
   * - U9
     - National Semiconductor ADC1173
     - 8-bit analog-to-digital converter
   * - Y1
     - 20.000 MHz crystal
     - Doubled by the microcontroller's PLL to the 40 MHz primary clock
   * - UC1, UC2
     - Trimmer capacitors
     - Input attenuator compensation; factory set, do not adjust

The 8-bit converter is why the fast capture modes return one byte per sample.
The primary clock comes from a crystal, not an oscillator module, so two units
cannot be driven from a shared clock without modifying the board.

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
