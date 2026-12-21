The virtual machine
===================

The dsPIC runs a small accumulator machine driven by ASCII opcodes. Two pieces
of state matter: a **data register** and an **address pointer**.

.. note::

   BitScope's own Virtual Machine documentation --- the command table, the
   register table and the mode enumerations --- is archived verbatim in
   ``reference/bitscope-vm-docs/``, taken before the vendor's remaining web
   presence could follow the rest of it offline. It is the primary reference
   for anything on this page. Note that it carries its own licence,
   **CC BY-NC-ND 4.0**, rather than this project's MIT; see
   ``THIRD_PARTY_NOTICES.md``.

Opcodes
-------

.. list-table::
   :widths: 12 88
   :header-rows: 1

   * - Opcode
     - Effect
   * - ``!``
     - Resynchronise the interpreter. Does **not** clear the register file.
   * - ``hh``
     - Load the data register with the literal byte ``0xhh``.
   * - ``[``
     - Load the data register with zero. Shorthand for ``00``.
   * - ``@``
     - Copy the data register into the address pointer.
   * - ``n``
     - Increment the address pointer.
   * - ``s``
     - Store the data register at the address pointer.
   * - ``z``
     - Store the data register at the address pointer, then increment it.
   * - ``p``
     - Transmit the byte at the address pointer as a reply.
   * - ``?``
     - Transmit the firmware revision as a reply.

Echo discipline
---------------

The device echoes every byte written to it. After issuing a command you must
consume exactly ``len(command)`` bytes and compare them with what was sent.

.. danger::

   **Consume the echo with an exact-length read.** The reply follows the echo
   with no gap, so a "read at least N bytes" loop will happily return echo tail
   and reply together, silently swallowing the reply. The symptom --- a
   perfectly correct command that appears to return nothing --- points nowhere
   near the cause.

Observed on hardware, ``21@p`` came back as two chunks:

.. code-block:: text

   --> b'21@p'
   <-- b'2'
   <-- b'1@p\r00\r'

Reply framing
-------------

Replies are ``\r``-delimited, and arrive as ``\r<payload>\r``. Splitting the
post-echo stream on ``\r`` therefore yields an **empty first field** and the
payload second.

.. code-block:: text

   ? -> \rBS001003\r     fields: ['', 'BS001003']
   p -> \r00\r           fields: ['', '00']

:meth:`~bitscope.transport.Transport.read_replies` stays faithful to the raw
framing; :meth:`~bitscope.transport.Transport.read_payload` applies the
convention and rejects a non-empty leading field.

Reading a register
------------------

Seek once, then walk. Multi-byte registers are little-endian.

.. code-block:: text

   2e@p    seek to 0x2e and transmit          -> '14'
   np      step to 0x2f and transmit          -> '00'
                                     decode -> 0x0014 = 20

.. figure:: uml/sequence-register-read.svg
   :alt: Sequence diagram of a multi-byte register read
   :width: 100%

   Reading a multi-byte register, showing where the echo is consumed.

Writing registers
-----------------

Writes are compiled by a small peephole pass: the address pointer is seeded
once and then walked, and a value is emitted only when it differs from what the
data register already holds. Zero uses the ``[`` shorthand.

.. code-block:: text

   ClockTicks = 20            ->  2e@14z[s
   ClockTicks = 0x1414        ->  2e@14zs      (second byte already staged)
   TraceOption=1, TraceMode=14 ->  20@01z0es   (adjacent: walk, do not re-seed)

Beyond three steps, re-seeding with ``<addr>@`` costs three characters --- the
same as ``nnn`` --- so an absolute seek is never worse.

.. figure:: uml/activity-encode-writes.svg
   :alt: Activity diagram of the opcode compiler
   :width: 100%

   How :func:`~bitscope.vm.encode_writes` decides what to emit.

Fixed-point register types
--------------------------

A dtype is a sign character followed by a width, optionally split by a point.

.. list-table::
   :widths: 15 15 70
   :header-rows: 1

   * - dtype
     - Bytes
     - Range
   * - ``U8``
     - 1
     - 0 .. 255
   * - ``U16``
     - 2
     - 0 .. 65535
   * - ``U24``
     - 3
     - 0 .. 16777215
   * - ``U32``
     - 4
     - 0 .. 4294967295
   * - ``U0.16``
     - 2
     - 0 .. 0.99998
   * - ``U16.16``
     - 4
     - 0 .. 65535.99998
   * - ``S0.16``
     - 2
     - -0.5 .. 0.49998

.. caution::

   ``S0.16`` is 16 bits **total**, not 16 fractional bits plus a sign, so its
   range is [-0.5, 0.5) rather than the [-1, 1) the name suggests. Inherited
   from upstream and not yet verified against hardware.

Provenance of the register map
------------------------------

The ~70-entry register table is **derived data**, inherited from
``jonathanhogg/scopething`` (BSD-2-Clause). Every semantic was established
against a BitScope BS05 and is **provisional for the BS10U**. Phase 0 confirmed
that the transport and addressing layers match; it did not confirm that any
individual register means what its description says.
