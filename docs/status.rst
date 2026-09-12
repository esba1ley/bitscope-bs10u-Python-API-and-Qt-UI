Project status
==============

Phases are ordered by risk retirement rather than by architectural layer. Full
detail, including per-phase exit criteria, is in ``.claude/PLAN.md``.

.. list-table::
   :widths: 8 42 50
   :header-rows: 1

   * - Phase
     - Work
     - State
   * - 0
     - Bench contact
     - **Complete.** Revision ``BS001003``; echo and reply framing confirmed.
   * - 1
     - Transport and virtual machine
     - **Complete.** 344 protocol tests, 8 hardware tests.
   * - 2
     - Identification and per-model constants
     - Next.
   * - 3
     - Triggered analog capture
     - ---
   * - 4
     - Calibration to volts
     - ---
   * - 5
     - Instrument API, v1.0
     - ---

Scope of v1.0 is **analog capture only**. Logic capture, the waveform generator
as a user-facing feature, clock generation and GPI/GPO are v1.1 and later.

Open questions
--------------

.. todo::

   **How the analog range is actually implemented.** ``bitlib`` exposes four
   discrete ranges on ``POD``; upstream ``scopething`` exposes none and instead
   programs ``ConverterLo`` / ``ConverterHi`` as a continuous ADC window.
   Probably two views of one PGA-plus-offset-DAC mechanism. Decidable by
   sweeping the converter registers. Phase 4.

.. todo::

   **Register semantics on the BS10.** Confirmed identical at the transport and
   addressing layers; unverified register by register. Phases 2--3.

.. todo::

   **Does a USB power cycle restore register defaults?** ``!`` does not, so the
   only known route to a documented idle state is to write it.

.. todo::

   **GPI / GPO and the 3.3 V rail.** No obvious representation in ``bitlib.h``;
   may hang off ``LogicControl`` or the ``Map0..Map7`` pin-select registers.
