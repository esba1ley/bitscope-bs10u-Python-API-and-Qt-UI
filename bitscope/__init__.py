"""A driver for the BitScope BS10U Pocket Analyzer.

Replaces the defunct vendor library (``bitlib`` / ``libBitLib``), which was
shipped only as 32-bit binaries and never built for arm64. This package talks to
the device's published ASCII virtual-machine protocol over a plain serial port.

See ``RESEARCH_RESULTS.md`` for why this approach, and ``.claude/ARCHITECTURE.md``
for the layering.
"""

from bitscope.analysis import (
    WINDOWS,
    PersistenceAccumulator,
    WaterfallBuffer,
    estimate_frequency,
    estimate_frequency_crossings,
    fit_sinusoid,
    harmonics,
    psd,
    spectrum,
    window_of,
)
from bitscope.calibrate import (
    FULL_SCALE_COUNTS,
    CalibrationError,
    ChannelCorrection,
    ConverterCalibration,
    calibration_for,
    corrections_for,
)
from bitscope.capture import (
    CAPTURE_MODES,
    BufferMode,
    Capture,
    CaptureMode,
    CapturePlan,
    CaptureSet,
    ConfigurationError,
    DumpMode,
    KitchenSinkA,
    KitchenSinkB,
    SpockOption,
    TraceMode,
    TraceStatus,
    capture,
    decode_samples,
    plan_capture,
)
from bitscope.errors import (
    BitScopeError,
    EchoMismatchError,
    ReplyTimeoutError,
    ResetFailedError,
    UnknownRegisterError,
    UnsafeCommandError,
)
from bitscope.generator import (
    Waveform,
    WaveformError,
    WaveformPlan,
    intended_samples,
    plan_waveform,
    sawtooth_table,
    sine_table,
    square_table,
    start_waveform,
    stop_waveform,
    tone_sum_table,
    triangle_table,
)
from bitscope.models import MODELS, Constant, DeviceModel, Provenance, identify
from bitscope.registers import REGISTERS, Register, register
from bitscope.scope import NoDeviceError, Scope, Trace, TraceSet
from bitscope.transport import FakeLink, Link, RecordingLink, SerialLink, Transport
from bitscope.vm import VirtualMachine, encode_read, encode_writes

__version__ = "0.1.0"

__all__ = [
    "CAPTURE_MODES",
    "FULL_SCALE_COUNTS",
    "MODELS",
    "REGISTERS",
    "WINDOWS",
    "BitScopeError",
    "BufferMode",
    "CalibrationError",
    "Capture",
    "CaptureMode",
    "CapturePlan",
    "CaptureSet",
    "ChannelCorrection",
    "ConfigurationError",
    "Constant",
    "ConverterCalibration",
    "DeviceModel",
    "DumpMode",
    "EchoMismatchError",
    "FakeLink",
    "KitchenSinkA",
    "KitchenSinkB",
    "Link",
    "NoDeviceError",
    "PersistenceAccumulator",
    "Provenance",
    "RecordingLink",
    "Register",
    "ReplyTimeoutError",
    "ResetFailedError",
    "Scope",
    "SerialLink",
    "SpockOption",
    "Trace",
    "TraceMode",
    "TraceSet",
    "TraceStatus",
    "Transport",
    "UnknownRegisterError",
    "UnsafeCommandError",
    "VirtualMachine",
    "WaterfallBuffer",
    "Waveform",
    "WaveformError",
    "WaveformPlan",
    "calibration_for",
    "capture",
    "corrections_for",
    "decode_samples",
    "encode_read",
    "encode_writes",
    "estimate_frequency",
    "estimate_frequency_crossings",
    "fit_sinusoid",
    "harmonics",
    "identify",
    "intended_samples",
    "plan_capture",
    "plan_waveform",
    "psd",
    "register",
    "sawtooth_table",
    "sine_table",
    "spectrum",
    "square_table",
    "start_waveform",
    "stop_waveform",
    "tone_sum_table",
    "triangle_table",
    "window_of",
]
