"""Ideal UART waveforms as LogicTraces, for testing the decoder without a bench.

Written from the protocol definition: the line idles high; a frame is a low
start bit, the data bits LSB first, an optional parity bit, then high stop
bits, each ``1 / baud`` long. Each sample reads the ideal line level at its
own time, so the trace's sampling --- uniform, or LogicShot's two rates ---
is applied to the signal exactly as the instrument would.
"""

from __future__ import annotations

import numpy as np

from bitscope.capture import LOGIC_PINS, TraceStatus
from bitscope.scope import LogicTrace


def frame_bits(value: int, data_bits: int = 8, parity: str = "none", stop_bits: int = 1):
    """Return one frame's line levels, start bit first."""
    data = [(value >> k) & 1 for k in range(data_bits)]
    bits = [0, *data]
    if parity == "even":
        bits.append(sum(data) % 2)
    elif parity == "odd":
        bits.append(1 - sum(data) % 2)
    return bits + [1] * stop_bits


def trace_from_bits(
    frames,
    *,
    baud: float,
    rate_hz: float,
    pin: str = "L4",
    lead_s: float | None = None,
    gap_s: float = 0.0,
    tail_s: float | None = None,
    baud_error: float = 0.0,
    pre_rate_hz: float | None = None,
    switch_index: int | None = None,
    phase: float = 0.0,
) -> tuple[LogicTrace, list[float]]:
    """Sample ideal frames into a LogicTrace; return it and each frame's start time.

    ``baud_error`` makes the *sent* baud ``baud * (1 + baud_error)``, as a
    transmitter whose clock is off. With ``pre_rate_hz`` and ``switch_index``
    the trace is a triggered LogicShot record: samples before the switch at
    ``pre_rate_hz``, after it at ``rate_hz``, trigger four samples before the
    switch. ``phase`` delays the signal by that fraction of a sample period, so
    edges fall between samples rather than on them. Start times are on the
    returned trace's ``seconds`` axis.
    """
    bit_s = 1.0 / (baud * (1 + baud_error))
    frame_s = max((len(f) for f in frames), default=10) * bit_s
    lead_s = (2 * frame_s if lead_s is None else lead_s) + phase / rate_hz
    tail_s = 2 * frame_s if tail_s is None else tail_s
    starts, t = [], lead_s
    for bits in frames:
        starts.append(t)
        t += len(bits) * bit_s + gap_s
    total_s = t + tail_s

    if pre_rate_hz is None:
        absolute = np.arange(0.0, total_s, 1.0 / rate_hz)
    else:
        pre = np.arange(switch_index) / pre_rate_hz
        post_start = switch_index / pre_rate_hz
        post = post_start + np.arange(0.0, total_s - post_start, 1.0 / rate_hz)
        absolute = np.concatenate([pre, post])

    level = np.ones(len(absolute), dtype=np.uint8)
    for start, bits in zip(starts, frames, strict=True):
        offset = absolute - start
        inside = (offset >= 0) & (offset < len(bits) * bit_s)
        level[inside] = np.asarray(bits, dtype=np.uint8)[(offset[inside] / bit_s).astype(int)]

    bit = LOGIC_PINS.index(pin.upper())
    samples = (level << bit).astype(np.uint8)
    if pre_rate_hz is None:
        trigger_index = None
        origin = 0.0
    else:
        trigger_index = switch_index - 4
        origin = absolute[trigger_index]
    trace = LogicTrace(
        samples=samples,
        seconds=absolute - origin,
        sample_rate_hz=rate_hz,
        trigger_index=trigger_index,
        cause=TraceStatus.Done if trigger_index is not None else TraceStatus.Auto,
        pre_trigger_sample_rate_hz=pre_rate_hz,
        rate_switch_index=switch_index,
    )
    return trace, [s - origin for s in starts]


def uart_trace(
    payload: bytes,
    *,
    baud: float,
    rate_hz: float,
    data_bits: int = 8,
    parity: str = "none",
    stop_bits: int = 1,
    **kwargs,
) -> tuple[LogicTrace, list[float]]:
    """Encode ``payload`` as UART frames and sample them; see :func:`trace_from_bits`."""
    frames = [frame_bits(b, data_bits, parity, stop_bits) for b in payload]
    return trace_from_bits(frames, baud=baud, rate_hz=rate_hz, **kwargs)


def sliced(trace: LogicTrace, start: int = 0, stop: int | None = None) -> LogicTrace:
    """Return the samples ``start:stop`` of an untriggered trace, axis kept."""
    return LogicTrace(
        samples=trace.samples[start:stop],
        seconds=trace.seconds[start:stop],
        sample_rate_hz=trace.sample_rate_hz,
        trigger_index=None,
        cause=trace.cause,
    )
