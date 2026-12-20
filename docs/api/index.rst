API reference
=============

.. currentmodule:: bitscope

Everything in the table below is re-exported from the top-level ``bitscope``
package, except the ``bitscope.gui`` entries --- the GUI is an optional extra
and is deliberately not importable from the driver.

.. autosummary::
   :nosignatures:

   scope.Scope
   analysis.spectrum
   analysis.psd
   analysis.PersistenceAccumulator
   analysis.WaterfallBuffer
   analysis.detrend
   analysis.log_resample
   scope.Trace
   scope.TraceSet
   scope.LogicTrace
   scope.MixedTrace
   uart.decode_uart
   uart.UartFrame
   vcd.write_vcd
   vcd.to_vcd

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
   units.load_units
   units.resolve_model
   units.write_unit_constants
   capture.capture
   capture.capture_logic
   capture.capture_mixed
   capture.plan_capture
   calibrate.ConverterCalibration
   calibrate.calibration_for
   generator.start_waveform

   gui.acquisition.AcquisitionWorker
   gui.acquisition.AcquisitionController
   gui.acquisition.AcquisitionSettings
   gui.views.scope.ScopeView
   gui.views.spectrum.SpectrumView
   gui.views.waterfall.WaterfallView
   gui.views.xy.XYView
   gui.acquisition.InstrumentInfo
   gui.acquisition.GeneratorSettings

.. toctree::
   :maxdepth: 2

   scope
   analysis
   vm
   capture
   uart
   vcd
   generator
   calibrate
   transport
   models
   units
   registers
   errors
   gui
