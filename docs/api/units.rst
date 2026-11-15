bitscope.units
==============

The units file: one physical unit's constants, keyed by its FTDI serial and
laid over the model's. :class:`~bitscope.vm.VirtualMachine` calls
:func:`~bitscope.units.load_units` and :func:`~bitscope.units.resolve_model`
for you when the instrument is opened, so most code never touches this module;
``spike/calibrate_absolute.py --write`` calls
:func:`~bitscope.units.write_unit_constants`. Which file is read, what it may
contain and what an uncalibrated unit reports are in :ref:`units-file`.

.. automodule:: bitscope.units
   :members:
   :show-inheritance:
