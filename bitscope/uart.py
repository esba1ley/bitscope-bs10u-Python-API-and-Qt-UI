"""Decode UART frames from a logic capture.

Written from the protocol definition alone (D-0028): nothing here is read or
adapted from sigrok's decoders, which are GPL-3.

The line idles high. A frame is a low start bit, ``data_bits`` data bits
least significant first, an optional parity bit, then ``stop_bits`` high stop
bits, each ``1 / baud`` long. The decoder finds each start bit's falling
edge and reads every bit at its centre, re-locking on every frame, so a
transmitter whose baud is off by a few percent decodes cleanly: an Arduino
Uno at a nominal 115200 actually sends about 117,600.

Bits are timed on the trace's ``seconds`` axis, not by sample index, so a
LogicShot record --- sampled at one rate before its rate switch and another
after --- decodes across the switch.

Example
-------
Capture a burst so that the first byte is not cut off: trigger on the pin
falling, after the line has been quiet for two frames::

    frame_s = 10 / baud
    trace = scope.capture_logic(
        trigger="L4", trigger_falling=True, trigger_idle_s=2 * frame_s,
        trigger_position=0.02, duration_s=12000 / (10 * baud), samples=12000,
        timeout_s=0.25,  # the counter spans this wait plus the record, ~0.41 s;
                         # below 9600 baud use at most 0.4 - 12000 / (10 * baud)
    )
    frames = decode_uart(trace, "L4", baud)
    print(frames_to_bytes(frames))
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Iterable

    from bitscope.scope import LogicTrace

#: Fewest samples per bit the decoder accepts. Centre sampling needs margin for
#: the start edge, which is found up to one sample late.
MIN_SAMPLES_PER_BIT = 4

PARITIES = ("none", "even", "odd")


@dataclass(frozen=True)
class UartFrame:
    """One decoded UART frame.

    Parameters
    ----------
    value : int
        The data bits, assembled least significant first.
    start_s : float
        Time of the start bit's falling edge, on the trace's ``seconds`` axis:
        the first sample that reads low, so up to one sample period late.
    end_s : float
        Nominal end of the last stop bit, ``start_s`` plus one frame time.
    start_index : int
        Sample index of the start bit's falling edge.
    parity_error : bool
        The parity bit disagreed with the data. Always false without parity.
    framing_error : bool
        A stop bit read low. With ``value`` 0 this is a break.
    """

    value: int
    start_s: float
    end_s: float
    start_index: int
    parity_error: bool
    framing_error: bool


def decode_uart(
    trace: LogicTrace,
    pin: str,
    baud: float,
    data_bits: int = 8,
    parity: str = "none",
    stop_bits: int = 1,
) -> list[UartFrame]:
    """Decode the UART frames on one logic pin.

    Parameters
    ----------
    trace : bitscope.scope.LogicTrace
        A logic capture.
    pin : str
        The input carrying the serial line, ``"L0"`` to ``"L7"``.
    baud : float
        Nominal bits per second.
    data_bits : int
        5 to 8.
    parity : str
        ``"none"``, ``"even"`` or ``"odd"``.
    stop_bits : int
        1 or 2.

    Returns
    -------
    list of UartFrame
        Complete frames in time order. Frames with parity or framing errors
        are included and flagged; a frame cut off by either end of the record
        is not returned.

    Raises
    ------
    KeyError
        If ``pin`` is not ``L0`` to ``L7``.
    ValueError
        If a framing argument is out of range, or the trace has fewer than
        four samples per bit at its slowest rate.

    Notes
    -----
    The first falling edge is trusted only after the line has been high for
    at least one frame time. A record that begins mid-frame, low or on a high
    data bit, would otherwise yield a wrong byte with no error. The cost: a
    record that starts inside a run of back-to-back frames loses that run up
    to its first one-frame gap. The same rule applies again after a framing
    error, since a low stop bit can hide the next frame's start: the rest of
    that run is dropped, not decoded wrongly.

    Tolerance: each frame re-locks on its own start edge, so baud error
    accumulates over one frame only, and reading each bit at its centre
    leaves about half a bit of margin by the last one. Measured on ideal 8N1
    waveforms of all 256 values sent back to back (2026-12-19), the
    transmitter may run slow by up to 5.25% and fast by up to 4.0% at 10
    samples per bit, or 2.5% at 4 samples per bit. An Uno at 115200 runs
    about 2.1% fast.
    """
    levels = trace.pin(pin)  # validates the pin name
    if not baud > 0:
        raise ValueError(f"baud must be positive; got {baud}")
    if data_bits not in range(5, 9):
        raise ValueError(f"data_bits must be 5 to 8; got {data_bits}")
    if parity not in PARITIES:
        raise ValueError(f"parity must be one of {PARITIES}; got {parity!r}")
    if stop_bits not in (1, 2):
        raise ValueError(f"stop_bits must be 1 or 2; got {stop_bits}")
    slowest_hz = min(
        rate for rate in (trace.sample_rate_hz, trace.pre_trigger_sample_rate_hz) if rate
    )
    if slowest_hz < MIN_SAMPLES_PER_BIT * baud:
        needed = MIN_SAMPLES_PER_BIT * baud
        raise ValueError(
            f"{slowest_hz:.6g} Sa/s gives {slowest_hz / baud:.3g} samples per bit at "
            f"{baud:g} baud; decoding needs at least {MIN_SAMPLES_PER_BIT}, so capture at "
            f"{needed / 1e3:.4g} kSa/s or faster (about 10 per bit is recommended)"
        )

    n = len(levels)
    if n < 2:
        return []
    seconds = np.asarray(trace.seconds, dtype=float)
    bit_s = 1.0 / baud
    frame_len = 1 + data_bits + (parity != "none") + stop_bits
    frame_s = frame_len * bit_s
    centres = (np.arange(frame_len) + 0.5) * bit_s

    falling = np.flatnonzero((levels[:-1] == 1) & (levels[1:] == 0)) + 1
    # For each index, the most recent low sample at or before it (-1: none),
    # counting only low runs of at least half a bit: a shorter glitch is not a
    # start bit, and must not restart the count of idle time before one.
    low = levels == 0
    rising = np.flatnonzero(~low[1:] & low[:-1]) + 1
    run_starts = np.flatnonzero(low & np.concatenate(([True], ~low[:-1])))
    run_ends = np.concatenate((rising[rising > run_starts[0]], [n])) if len(run_starts) else []
    for start, end in zip(run_starts, run_ends, strict=False):
        lasted = seconds[min(end, n - 1)] - seconds[start]
        if end < n and lasted < 0.5 * bit_s:
            low[start:end] = False
    last_low = np.maximum.accumulate(np.where(low, np.arange(n), -1))

    frames: list[UartFrame] = []
    synced = False
    resume = 0
    for edge in falling:
        if edge < resume:
            continue
        if not synced:
            run_start = last_low[edge - 1] + 1
            if seconds[edge] - seconds[run_start] < frame_s:
                continue
            synced = True
        t0 = seconds[edge]
        # Timed from the first low sample. Timing from the midpoint with the
        # last high one was tried: it narrowed the slow-transmitter margin and
        # left the fast one unchanged (2026-12-19).
        times = t0 + centres
        if times[-1] > seconds[-1]:
            break  # cut off by the end of the record
        right = np.searchsorted(seconds, times).clip(1, n - 1)
        left = right - 1
        nearest = np.where(times - seconds[left] <= seconds[right] - times, left, right)
        bits = levels[nearest]
        if bits[0] != 0:
            continue  # a glitch, not a start bit
        data = bits[1 : 1 + data_bits]
        value = int(sum(int(b) << k for k, b in enumerate(data)))
        parity_error = False
        if parity != "none":
            ones = int(data.sum()) + int(bits[1 + data_bits])
            parity_error = (ones % 2) != (0 if parity == "even" else 1)
        framing_error = bool((bits[-stop_bits:] == 0).any())
        frames.append(
            UartFrame(
                value=value,
                start_s=float(t0),
                end_s=float(t0 + frame_s),
                start_index=int(edge),
                parity_error=parity_error,
                framing_error=framing_error,
            )
        )
        resume = int(nearest[-1]) + 1
        if framing_error:
            # A low stop bit can mask the next start bit, so the next falling
            # edge may lie inside a frame. Re-wait for a frame of idle, as at
            # the start of the record: lose bytes rather than invent them.
            synced = False
    return frames


def frames_to_bytes(frames: Iterable[UartFrame]) -> bytes:
    """Join frames' values into bytes, flagged frames included.

    Filter on :attr:`UartFrame.parity_error` and :attr:`UartFrame.framing_error`
    first if they matter.
    """
    return bytes(frame.value for frame in frames)
