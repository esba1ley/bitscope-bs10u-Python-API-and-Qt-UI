"""UART decoding, against ideal waveforms built from the protocol definition."""

from __future__ import annotations

import numpy as np
import pytest

from tests.uart_signals import frame_bits, sliced, trace_from_bits, uart_trace

BAUD = 115200
RATE = 10 * BAUD  # ten samples per bit, the recipe's rate


def _decode(trace, **kwargs):
    from bitscope.uart import decode_uart

    kwargs.setdefault("baud", BAUD)
    return decode_uart(trace, "L4", **kwargs)


def _bytes(frames):
    from bitscope.uart import frames_to_bytes

    return frames_to_bytes(frames)


def _clean(frames):
    return not any(f.parity_error or f.framing_error for f in frames)


@pytest.mark.parametrize(
    ("data_bits", "parity", "stop_bits"),
    [
        (8, "none", 1),
        (8, "even", 1),
        (8, "odd", 1),
        (8, "none", 2),
        (7, "none", 1),
        (5, "none", 1),
    ],
)
def test_every_byte_round_trips(data_bits, parity, stop_bits):
    payload = bytes(v & ((1 << data_bits) - 1) for v in range(256))
    trace, _ = uart_trace(
        payload,
        baud=BAUD,
        rate_hz=RATE,
        data_bits=data_bits,
        parity=parity,
        stop_bits=stop_bits,
        gap_s=1.5 / BAUD,
    )
    frames = _decode(trace, data_bits=data_bits, parity=parity, stop_bits=stop_bits)
    assert _bytes(frames) == payload
    assert _clean(frames)


def test_back_to_back_frames_all_decode():
    payload = bytes(range(64, 128))
    trace, _ = uart_trace(payload, baud=BAUD, rate_hz=RATE, gap_s=0.0)
    assert _bytes(_decode(trace)) == payload


@pytest.mark.parametrize("error", [-0.03, 0.03])
def test_a_baud_error_within_the_tolerance_decodes(error):
    payload = bytes(range(256))
    trace, _ = uart_trace(payload, baud=BAUD, rate_hz=RATE, baud_error=error)
    frames = _decode(trace)
    assert _bytes(frames) == payload
    assert _clean(frames)


@pytest.mark.parametrize("error", [-0.08, 0.08])
def test_a_baud_error_beyond_it_does_not(error):
    """Proves the tolerance is centre sampling, not a decoder that cannot fail."""
    payload = bytes(range(256))
    trace, _ = uart_trace(payload, baud=BAUD, rate_hz=RATE, baud_error=error)
    frames = _decode(trace)
    assert _bytes(frames) != payload or not _clean(frames)


def test_a_glitch_shorter_than_half_a_bit_is_not_a_byte():
    trace, _ = uart_trace(b"Z", baud=BAUD, rate_hz=RATE, lead_s=4 * 10 / BAUD)
    samples = trace.samples.copy()
    glitch = int(10 / BAUD * RATE)  # one frame time in, inside the quiet lead
    samples[glitch : glitch + 3] = 0  # 0.3 bit low
    glitched = type(trace)(**{**trace.__dict__, "samples": samples})
    frames = _decode(glitched)
    assert _bytes(frames) == b"Z"


def test_a_record_starting_low_mid_frame_drops_it():
    trace, _ = uart_trace(b"\x00AB", baud=BAUD, rate_hz=RATE, gap_s=3 * 10 / BAUD)
    first = int(2 * 10 / BAUD * RATE) + 25  # inside the low run of the 0x00 frame
    frames = _decode(sliced(trace, first))
    assert _bytes(frames) == b"AB"


def test_a_record_starting_high_on_a_data_bit_drops_it():
    """0xF0 is high from bit 5 to its stop bit: a record starting there begins high."""
    trace, _ = uart_trace(b"\xf0\x0f", baud=BAUD, rate_hz=RATE, gap_s=0.0)
    first = int((2 * 10 + 6) / BAUD * RATE)  # inside the 0xF0 frame's high bits
    assert sliced(trace, first).pin("L4")[0] == 1
    frames = _decode(sliced(trace, first))
    assert _bytes(frames) == b""  # 0x0F follows with no idle gap: not trusted


def test_a_record_ending_mid_frame_drops_it():
    trace, starts = uart_trace(b"ABC", baud=BAUD, rate_hz=RATE, gap_s=0.0)
    end = int((starts[2] + 5 / BAUD) * RATE)  # half-way through "C"
    frames = _decode(sliced(trace, 0, end))
    assert _bytes(frames) == b"AB"


def test_a_record_starting_inside_a_run_decodes_from_the_first_gap():
    first_run = [frame_bits(b) for b in b"xxxxxx"]
    second_run = [frame_bits(b) for b in b"hello"]
    gap = [[1] * 20]  # two frame times of idle
    trace, _ = trace_from_bits(first_run + gap + second_run, baud=BAUD, rate_hz=RATE)
    inside = int((2 * 10 + 13) / BAUD * RATE)  # inside the second "x"
    frames = _decode(sliced(trace, inside))
    assert _bytes(frames) == b"hello"


def test_a_parity_error_is_flagged_with_its_value():
    bits = frame_bits(0x41, parity="even")
    bits[9] ^= 1  # flip the parity bit
    trace, _ = trace_from_bits([bits], baud=BAUD, rate_hz=RATE)
    (frame,) = _decode(trace, parity="even")
    assert frame.value == 0x41
    assert frame.parity_error
    assert not frame.framing_error


def test_a_low_stop_bit_is_a_framing_error():
    bits = frame_bits(0x41)
    bits[-1] = 0
    trace, _ = trace_from_bits([bits, [1] * 20], baud=BAUD, rate_hz=RATE)
    frames = _decode(trace)
    assert frames[0].value == 0x41
    assert frames[0].framing_error


def test_a_break_is_zero_with_a_framing_error():
    trace, _ = trace_from_bits([[0] * 12, [1] * 20], baud=BAUD, rate_hz=RATE)
    frames = _decode(trace)
    assert frames[0].value == 0
    assert frames[0].framing_error


def test_frames_carry_their_start_time():
    trace, starts = uart_trace(b"tick", baud=BAUD, rate_hz=RATE, gap_s=2 / BAUD)
    frames = _decode(trace)
    period = 1 / RATE
    for frame, start in zip(frames, starts, strict=True):
        assert start <= frame.start_s < start + period
        assert trace.seconds[frame.start_index] == frame.start_s
        assert frame.end_s - frame.start_s == pytest.approx(10 / BAUD)


def test_decoding_across_a_logic_shot_rate_switch():
    payload = b"across the switch"
    trace, _ = uart_trace(
        payload, baud=BAUD, rate_hz=40e6, pre_rate_hz=10e6, switch_index=300, gap_s=0.0
    )
    assert trace.rate_switch_index == 300
    assert _bytes(_decode(trace)) == payload


def test_an_untriggered_trace_decodes():
    trace, _ = uart_trace(b"auto", baud=BAUD, rate_hz=RATE)
    assert trace.trigger_index is None
    assert _bytes(_decode(trace)) == b"auto"


def test_a_quiet_pin_gives_no_frames():
    trace, _ = uart_trace(b"", baud=BAUD, rate_hz=RATE)
    assert _decode(trace) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"baud": 0},
        {"baud": -9600},
        {"data_bits": 4},
        {"data_bits": 9},
        {"parity": "mark"},
        {"stop_bits": 3},
    ],
)
def test_bad_framing_arguments_are_refused(bad):
    trace, _ = uart_trace(b"x", baud=BAUD, rate_hz=RATE)
    with pytest.raises(ValueError):
        _decode(trace, **bad)


def test_an_unknown_pin_is_a_key_error():
    from bitscope.uart import decode_uart

    trace, _ = uart_trace(b"x", baud=BAUD, rate_hz=RATE)
    with pytest.raises(KeyError, match="L7"):
        decode_uart(trace, "L9", baud=BAUD)


def test_too_few_samples_per_bit_names_the_rate_needed():
    trace, _ = uart_trace(b"x", baud=BAUD, rate_hz=300e3)
    with pytest.raises(ValueError, match=r"460\.8 kSa/s"):
        _decode(trace)


def test_frames_to_bytes_keeps_flagged_frames():
    from bitscope.uart import UartFrame, frames_to_bytes

    frames = [
        UartFrame(0x41, 0.0, 1.0, 0, False, False),
        UartFrame(0x42, 1.0, 2.0, 10, True, False),
    ]
    assert frames_to_bytes(frames) == b"AB"
    assert np.array_equal(np.frombuffer(frames_to_bytes([]), dtype=np.uint8), [])


@pytest.mark.parametrize("phase", [0.0, 0.33, 0.67])
@pytest.mark.parametrize(
    ("samples_per_bit", "slow", "fast"), [(10, -0.0525, 0.04), (4, -0.0525, 0.025)]
)
def test_the_measured_baud_tolerance_holds(samples_per_bit, slow, fast, phase):
    """The documented tolerance, pinned: back-to-back 8N1, all 256 values.

    Across edge phases too, so the start edge's up-to-one-sample lateness is
    exercised, not only edges that land exactly on samples.
    """
    payload = bytes(range(256))
    for error in (slow, fast):
        trace, _ = uart_trace(
            payload,
            baud=BAUD,
            rate_hz=samples_per_bit * BAUD,
            baud_error=error,
            phase=phase,
        )
        frames = _decode(trace)
        assert _bytes(frames) == payload, f"{error:+.2%} at {samples_per_bit}/bit"
        assert _clean(frames)


def test_after_a_framing_error_no_unflagged_wrong_byte_follows():
    """A low stop bit can mask the next start bit; the decoder must re-wait for idle.

    Before the fix, the bytes after "," in this back-to-back run came back as
    wrong values with no error flag: the decoder locked onto data edges.
    """
    run = [frame_bits(b) for b in b"Hello, world! The quick brown fox"]
    run[5][-1] = 0  # ","'s stop bit reads low, running into " "'s start bit
    gap = [[1] * 20]
    trace, _ = trace_from_bits(
        run + gap + [frame_bits(b) for b in b"OK"], baud=BAUD, rate_hz=RATE
    )
    frames = _decode(trace)
    assert _bytes(frames[:6]) == b"Hello,"
    assert frames[5].framing_error
    # Everything after the error is either the run's last bytes, resynced only
    # after a frame of idle, or nothing: here, only the run after the gap.
    assert _bytes(frames[6:]) == b"OK"
    assert _clean(frames[6:])


def test_a_glitch_in_a_short_idle_lead_does_not_cost_the_next_byte():
    """A sub-half-bit glitch is not a low run: it must not restart the idle count."""
    frame = 10 / BAUD
    trace, _ = uart_trace(b"Z", baud=BAUD, rate_hz=RATE, lead_s=1.5 * frame)
    samples = trace.samples.copy()
    glitch = int(0.8 * frame * RATE)
    samples[glitch : glitch + 3] = 0  # 0.3 bit low, 0.7 frames before "Z"
    glitched = type(trace)(**{**trace.__dict__, "samples": samples})
    assert _bytes(_decode(glitched)) == b"Z"
