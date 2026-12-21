Hardware test benches
=====================

Everything needed to wire up the hardware tests and the calibration benches,
so they can be reproduced on another unit. The diagrams are drawn from one
table, ``docs/wiring/benches.py``. A test checks that table against the test
suite's own options, so a new bench without a diagram fails the build.

The header
----------

.. figure:: wiring/header.svg
   :alt: The BitScope's 2 by 13 front-panel header. Top row from the left:
         +5V USB, CHA, CHB, GPI, D7 to D0, GND. Bottom row: +3V3, AGND, AGND,
         GPO, eight GND pins, GEN.
   :width: 100%

   The front-panel header, redrawn from the pinout card that ships with the
   unit. Columns are counted from the ``+5V USB`` end.

The card names the logic inputs **D0 to D7**; this driver calls the same
inputs **L0 to L7**. Bit *k* of a logic sample is D\ *k*, so D4 on the card is
``"L4"`` in :meth:`~bitscope.scope.Scope.capture_logic` and
:func:`~bitscope.uart.decode_uart`. **GEN** is the waveform generator's
output. Every signal on the top row has its ground directly below it, so each
lead can be a two-pin jumper.

.. warning::

   **Ratings, from the card:** CHA and CHB are 1 MΩ / 10 pF, **50 V
   maximum**. D0 to D7 are 100 kΩ / 20 pF, and **must not exceed 12 V**, so
   5 V logic needs no divider on any of them (D-0034). +3V3 supplies at most
   **50 mA**. The benches below put a 1 kΩ resistor in series with every
   logic input, so a pin that is accidentally an output cannot short a
   source.

Running the hardware tests
--------------------------

The hardware tier runs only when asked, and only for the benches you declare.
A bench is declared, not detected, because a miswired rig is otherwise
indistinguishable from an empty one:

.. code-block:: sh

   pytest -q -m hardware --serial <serial>                          # generator loopback on CHA
   pytest -q -m hardware --loopback-channel=B                       # ... on CHB
   pytest -q -m hardware --both-grounded                            # both inputs grounded
   pytest -q -m hardware --logic-bench                              # logic bench
   pytest -q -m hardware --uart-bench=/dev/cu.usbmodem<NNNN>        # UART bench

Benches that share no pins combine: the loopback, the logic bench and the UART
bench all run together. ``--both-grounded`` excludes the loopback, since CHA
cannot be driven and grounded at once. Calibrated runs add
``BITSCOPE_UNITS=bench/units.yaml``; see :doc:`calibration`.

Generator loopback
------------------

.. figure:: wiring/loopback.svg
   :alt: GEN jumpered to CHA.
   :width: 100%

The default bench for most of the hardware tier: the generator drives an
analog input. ``--loopback-channel=B`` moves the jumper to CHB.

.. _bench-both-grounded:

Both inputs grounded
--------------------

.. figure:: wiring/both_grounded.svg
   :alt: CHA jumpered to the AGND below it, CHB to the AGND below it.
   :width: 100%

For ``--both-grounded``: the cross-channel calibration checks, with both
inputs at zero volts.

Logic bench
-----------

.. figure:: wiring/logic.svg
   :alt: GEN through 1 kilohm to D0; +3V3 through 1 kilohm to D1 and through
         another 1 kilohm to D6.
   :width: 100%

For ``--logic-bench``: one toggling input and two static highs in different
nibbles, from the unit's own sources. It settles packing, bit order, the
trigger and the rates in a few captures. Use a separate resistor for each
pin, and leave every other D input open.

UART bench
----------

.. figure:: wiring/uart.svg
   :alt: Arduino Uno D1 (TX) through 1 kilohm to D4; Uno GND to the GND below D4.
   :width: 100%

For ``--uart-bench``: an Arduino Uno running ``bench/arduino/uart_burst``
sends known bytes on command. Upload the sketch first (``bench/README.md``).
The tests fail, naming the upload command, if the Uno is running anything
else. The Uno's USB cable goes to the same host.

Mixed bench
-----------

.. figure:: wiring/mixed.svg
   :alt: Arduino Uno D1 (TX) through 1 kilohm to CHB; Uno GND to the AGND below CHB.
   :width: 100%

For ``--mixed-bench``: analog and logic captured together. It adds one wire
to three benches wired at once: the loopback on CHA, the logic bench and the
UART bench. The Uno's TX then reaches D4 and CHB, each through its **own**
1 kΩ. CHA and CHB carry different signals, so a swapped pair of channels
shows up, and one UART edge seen on both CHB and D4 measures how the analog
and logic paths line up in time.

Clock reference
---------------

.. figure:: wiring/clock.svg
   :alt: Arduino Uno D9 through 1 kilohm to CHA; Uno GND to the AGND below CHA.
   :width: 100%

For ``bench/clock_transfer.py`` and ``bench/measure_reference.py``: an Uno
running ``bench/arduino/reference_clock`` puts a 10 kHz timer output on CHA.
Its rate is transferred from the host's clock. The method is in :doc:`clock`.

Absolute volts
--------------

.. figure:: wiring/absolute_volts.svg
   :alt: An Arduino's 3.3 V pin through 1 kilohm to CHB; its GND to the AGND
         below CHB.
   :width: 100%

For ``spike/calibrate_absolute.py``: a known DC source on CHB, then moved to
CHA (:doc:`calibration`, steps 5 and 6). Unit 1 used an Arduino's 3.3 V regulator
rail through 1 kΩ, read by a multimeter **at the channel pin**: the 1 kΩ drops
about 2 mV, so read the voltage after it, not at the Arduino. Disconnect every
other bench first, since other circuitry on the header shifted the result by
0.45 %. The channel zeros (step
4) need each input tied to the AGND below it, as in
:ref:`both-grounded <bench-both-grounded>`.
