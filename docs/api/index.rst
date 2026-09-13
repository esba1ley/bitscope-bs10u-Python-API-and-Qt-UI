API reference
=============

.. currentmodule:: bitscope

Everything in the table below is re-exported from the top-level ``bitscope``
package.

.. autosummary::
   :nosignatures:

   vm.VirtualMachine
   vm.encode_writes
   vm.encode_read
   transport.Transport
   transport.Link
   transport.SerialLink
   transport.FakeLink
   transport.RecordingLink
   registers.Register
   registers.register
   models.DeviceModel
   models.identify

.. toctree::
   :maxdepth: 2

   vm
   transport
   models
   registers
   errors
