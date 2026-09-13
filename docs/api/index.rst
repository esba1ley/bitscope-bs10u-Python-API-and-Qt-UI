API reference
=============

.. currentmodule:: bitscope

Everything in the table below is re-exported from the top-level ``bitscope``
package.

.. autosummary::
   :nosignatures:

   scope.Scope
   analysis.spectrum
   analysis.psd
   analysis.PersistenceAccumulator
   analysis.WaterfallBuffer
   scope.Trace
   scope.TraceSet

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
   capture.capture
   capture.plan_capture
   calibrate.ConverterCalibration
   calibrate.calibration_for
   generator.start_waveform

.. toctree::
   :maxdepth: 2

   scope
   analysis
   vm
   capture
   generator
   calibrate
   transport
   models
   registers
   errors
