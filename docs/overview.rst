Overview
========

Installation
------------

.. code-block:: sh

   pip install -e ".[dev]"

Requires Python 3.11 or newer and |pyserial|. The compatibility matrix is 3.11,
3.12 and 3.13.

.. |pyserial| replace:: ``pyserial``

Quick start
-----------

.. code-block:: python

   from bitscope import SerialLink, Transport, VirtualMachine

   port, = SerialLink.discover()          # finds 0403:6001; skips /dev/tty.* and
                                          # FTDI devices not made by METACHIP.
                                          # SerialLink.ports() adds each serial,
                                          # to choose between two units
   vm = VirtualMachine(Transport(SerialLink(port)))

   vm.reset()                             # resynchronises framing
   print(vm.revision())                   # 'BS001003' -> model 0010, revision 03
   print(vm.get_register("ClockTicks"))   # 20

Register writes are compiled into a single command, because each round trip
costs a USB frame. Batch them when they belong together:

.. code-block:: python

   with vm.transaction():
       vm.set_registers(TraceOption=0x01)
       vm.set_registers(TraceMode=0x0E)
   # one command issued on exit: b'20@01z0es'

Testing without hardware
------------------------

The protocol tier runs against :class:`~bitscope.transport.FakeLink`, which
replays byte transcripts recorded from a real BS10U --- **preserving their
original fragmentation**, which is what exercises the exact-length echo read.

.. code-block:: sh

   pytest -q                  # protocol tier; no instrument needed
   pytest -q -m hardware      # hardware-in-the-loop; needs a BS10U attached
   ruff check . && ruff format --check .

To capture a new transcript from a live session, wrap the link:

.. code-block:: python

   from bitscope import RecordingLink, SerialLink, Transport, VirtualMachine

   link = RecordingLink(SerialLink("/dev/cu.usbserial-<serial>"))
   vm = VirtualMachine(Transport(link))
   vm.reset()
   vm.revision()
   link.save("transcript.txt", header="my session")

The saved file is in the same format the bench spikes produced and is directly
consumable as a test script.

Provenance
----------

``RESEARCH_RESULTS.md`` in the repository root records the evidence behind the
claims above: the USB identification, the architecture of the vendor binaries,
the licence position, and what survives of the vendor's own documentation.
