#!/usr/bin/env python3
"""Probe mixed analog-and-logic capture: what the vendor leaves open (Phase 9).

Throwaway bench tooling, not a driver. Every capture keeps its raw dump bytes
in the evidence file, so a conclusion can be re-checked without the bench
(JOURNAL C-44).

**Bench setup** (``docs/bench.rst``, "Mixed bench"):

- GEN directly to **CHA**, and through 1 kohm to **D0**;
- +3.3 V through 1 kohm each to **D1** and **D6**;
- the Uno running ``uart_burst``, its TX through separate 1 kohm resistors
  to **D4** and **CHB**, and its GND to the AGND below CHB.

A free-running capture then holds:
- a square wave on CHA and L0;
- static highs on L1, L4 (UART idle) and L6;
- a steady high on CHB (UART idle, about 5 V).

So which dump returns analog or logic data is plain from the data.

**Safety.** As ``probe_logic.py``: ``LogicControl`` and the ``Map`` registers
are read, never written, and the probe refuses unless every pin is a plain
input. No EEPROM opcode is issued.

Subcommands
-----------
``state``   read ``LogicControl`` and ``Map0..7``; no capture
``dump``    per mixed mode, free-running, dump with each ``DumpChan``
``rates``   per mode and tick value, the analog and logic rates and how the
            CHA and L0 edges line up (GEN drives both)
``align``   the Uno's TX on CHB and L4: how the two paths line up (``--uno``)
``trigger`` CHA, CHB and L0 triggers in every mode: does each fire on its own
            signal, where does the edge land, and the shot rates (``--uno``)
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from _port import add_port_arguments, resolve_port

from bitscope import SerialLink, Transport, VirtualMachine
from bitscope.capture import (
    BufferMode,
    DumpMode,
    KitchenSinkA,
    KitchenSinkB,
    SpockOption,
    TraceMode,
    TraceStatus,
)
from bitscope.generator import Waveform, start_waveform, stop_waveform
from bitscope.transport import RecordingLink

EVIDENCE = Path(__file__).resolve().parent.parent / "bench" / "evidence"

#: Bytes in the capture buffer.
BUFFER = 12288

#: Each mixed slot is a ring of this many samples: one analog channel, two
#: chopped (3072 each) or the logic inputs. Measured 2026-12-20: dumps wrapped
#: at 12288 or 3072 are spliced; at 6144 they are continuous.
SLOT = 6144

#: Mixed modes: (trace mode, buffer mode, analog channels, ticks to probe at).
#: Ticks sit inside each mode's documented range, slow enough to see the AWG.
MODES = {
    "Mixed": (TraceMode.Mixed, BufferMode.Dual, 1, 40),
    "MixedFast": (TraceMode.MixedFast, BufferMode.Dual, 1, 14),
    "MixedShot": (TraceMode.MixedShot, BufferMode.Dual, 1, 5),
    "MixedChop": (TraceMode.MixedChop, BufferMode.ChopDual, 2, 40),
    "MixedFastChop": (TraceMode.MixedFastChop, BufferMode.ChopDual, 2, 40),
    "MixedShotChop": (TraceMode.MixedShotChop, BufferMode.ChopDual, 2, 5),
}


def square(vm, frequency_hz, args):
    """Start the AWG as a 0 to 3.3 V square wave and return its plan."""
    return start_waveform(
        vm, frequency_hz, Waveform.SQUARE, 0.0, 3.3, min_samples=args.min_samples
    )


def arm(
    vm,
    *,
    mode,
    buffer_mode,
    analog_enable,
    ticks,
    nsamples,
    intro=None,
    trigger_logic=0x00,
    trigger_mask=0xFF,
    spock=0x00,
    kitchen_a=0x00,
    trigger_level=0.5,
    trigger_intro=2,
    trigger_outro=2,
    timeout_s=0.05,
    clock_scale=1,
):
    """Configure and run one capture; return ``(cause, timestamp, address)``.

    ``TriggerMask`` 0xFF compares nothing, so the default is a free-running
    (timeout) capture.
    """
    model = vm.model()
    clock_hz = model.get("primary_clock_rate_hz")
    intro = nsamples // 4 if intro is None else intro
    outro = nsamples - intro
    tail_s = (2 * (trigger_intro + trigger_outro) + outro + 2) * ticks * clock_scale / clock_hz
    timeout_ticks = min(0xFFFF, math.ceil((tail_s + timeout_s) / (256 / clock_hz)))
    registers = {
        "TraceMode": mode,
        "BufferMode": buffer_mode,
        "SampleAddress": 0,
        "ClockTicks": ticks,
        "ClockScale": clock_scale,
        "TriggerLevel": trigger_level,
        "TriggerLogic": trigger_logic,
        "TriggerMask": trigger_mask,
        "TraceIntro": intro,
        "TraceOutro": outro,
        "TraceDelay": 0,
        "Timeout": timeout_ticks,
        "TriggerIntro": trigger_intro,
        "TriggerOutro": trigger_outro,
        "Prelude": 0,
        "SpockOption": spock,
        "ConverterLo": model.get("converter_lo_power_on", 0.0757598876953125),
        "ConverterHi": model.get("converter_hi_power_on", 0.924224853515625),
        "KitchenSinkA": kitchen_a,
        "KitchenSinkB": KitchenSinkB.WaveformGeneratorEnable | KitchenSinkB.AnalogFilterEnable,
        "AnalogEnable": analog_enable,
        "DigitalEnable": 0xFF,
    }
    with vm.transaction(then=b">UD"):
        vm.set_registers(**registers)
    while True:
        code, timestamp = vm.trace_status()
        if code != TraceStatus.Wait:
            break
    return TraceStatus(code), timestamp, vm.read_reply_int()


def dump(vm, *, start, count, dump_chan, dump_mode=DumpMode.Raw, ring=BUFFER):
    """Dump ``count`` units from ``start``; return whatever bytes arrive.

    Short or long replies are findings, so the read is tolerant. A mismatch
    is followed by a ``!`` resync.
    """
    with vm.transaction(then=b">"):
        vm.set_registers(
            SampleAddress=start % ring,
            DumpMode=dump_mode,
            DumpChan=dump_chan,
            DumpCount=count,
            DumpRepeat=1,
            DumpSend=1,
            DumpSkip=0,
        )
    vm.analog_dump_binary()
    transport = vm._transport
    data = transport._read_exact(count, 2.0)
    time.sleep(0.2)
    extra = bytes(transport._buffer) + transport._link.read(transport._link.in_waiting)
    transport._buffer.clear()
    if len(data) != count or extra:
        print(
            f"      dump returned {len(data)} of {count} bytes, {len(extra)} extra; resyncing"
        )
        vm.reset()
    return data + extra


def describe(data: bytes) -> str:
    """Summarise a dump: commonest values, and per-bit edges if it looks logical."""
    if not data:
        return "(no data)"
    arr = np.frombuffer(data, dtype=np.uint8)
    values, counts = np.unique(arr, return_counts=True)
    order = np.argsort(-counts)[:5]
    common = ", ".join(f"0x{values[k]:02x}x{counts[k]}" for k in order)
    bits = (arr[:, None] >> np.arange(8)) & 1
    edges = np.abs(np.diff(bits.astype(int), axis=0)).sum(axis=0)
    means = bits.mean(axis=0)
    return (
        f"{len(arr)} B, {len(values)} distinct; {common}\n"
        f"        bit means {' '.join(f'{m:.2f}' for m in means)}\n"
        f"        bit edges {' '.join(f'{int(e)}' for e in edges)}"
    )


def cmd_state(vm, args, log):
    """Read the pin-direction and pin-map registers."""
    state = {name: int(vm.get_register(name)) for name in ("LogicControl", "DigitalEnable")}
    state.update({f"Map{k}": int(vm.get_register(f"Map{k}")) for k in range(8)})
    for name, value in state.items():
        print(f"  {name:13s} 0x{value:02x}")
    log["state"] = state
    return state


def safe_to_probe(state):
    """Refuse unless every L pin is an input with no peripheral mapped."""
    if state["LogicControl"] & 0x80:
        return "LogicControl bit 7 is set: the logic buffer is driving outbound"
    mapped = [k for k in range(8) if state[f"Map{k}"]]
    if mapped:
        return f"peripherals mapped onto L{mapped}: pins may be outputs"
    return None


def cmd_dump(vm, args, log):
    """Free-run each mixed mode and dump with every candidate ``DumpChan``."""
    plan = square(vm, args.awg_hz, args)
    print(f"  AWG square {plan.actual_frequency_hz:.3f} Hz on CHA and L0")
    log["awg_hz"] = plan.actual_frequency_hz
    log["dump"] = []
    names = args.modes or list(MODES)
    for name in names:
        mode, buffer_mode, analog, ticks = MODES[name]
        enable = 0x01 if analog == 1 else 0x03
        cause, timestamp, address = arm(
            vm,
            mode=mode,
            buffer_mode=buffer_mode,
            analog_enable=enable,
            ticks=ticks,
            nsamples=args.samples,
        )
        print(f"\n  {name} ticks {ticks}: cause {cause.name}, address {address}")
        entry = {
            "mode": name,
            "ticks": ticks,
            "nsamples": args.samples,
            "cause": cause.name,
            "address": address,
            "timestamp": timestamp,
            "dumps": [],
        }
        for chan in args.chans:
            data = dump(vm, start=address - args.count, count=args.count, dump_chan=chan)
            print(f"    DumpChan {chan}: {describe(data)}")
            entry["dumps"].append({"dump_chan": chan, "data_hex": data.hex()})
        log["dump"].append(entry)


def rising(signal: np.ndarray) -> np.ndarray:
    """Return the indices where a 0/1 sequence rises."""
    return np.flatnonzero(np.diff(signal.astype(int)) == 1) + 1


def per_period(edges: np.ndarray) -> float | None:
    """Return samples per period, from whole periods between the first and last edge."""
    if edges.size < 3:
        return None
    return (edges[-1] - edges[0]) / (edges.size - 1)


#: Tick values per mode for ``rates``: the documented bounds and a middle.
RATE_TICKS = {
    "Mixed": (15, 24, 40),
    "MixedFast": (8, 11, 14),
    "MixedShot": (2, 3, 5),
    "MixedChop": (15, 24, 40),
    "MixedFastChop": (8, 20, 40),
    "MixedShotChop": (4, 5),
}


def mixed_dumps(vm, name, ticks, nsamples, address):
    """Dump each analog channel and the logic slot; return ``(analog, logic)``.

    Analog follows the analog driver: the end address aligned even for two
    channels, ``nsamples`` back, ``nsamples / channels`` per channel. Logic
    is dumped from the same start, ``nsamples`` long.
    """
    _mode, _buf, analog, _t = MODES[name]
    end = address - (address % 2 if analog == 2 else 0)
    per = nsamples // analog
    channels = [
        np.frombuffer(
            dump(vm, start=end - nsamples, count=per, dump_chan=k, ring=SLOT), np.uint8
        )
        for k in range(analog)
    ]
    logic = np.frombuffer(
        dump(vm, start=end - nsamples, count=nsamples, dump_chan=128, ring=SLOT), np.uint8
    )
    return channels, logic


def cmd_rates(vm, args, log):
    """Measure each mode's analog and logic rate and the CHA-to-L0 alignment."""
    clock_hz = vm.model().get("primary_clock_rate_hz")
    log["rates"] = []
    for name in args.modes or list(MODES):
        mode, buffer_mode, analog, _t = MODES[name]
        for ticks in RATE_TICKS[name]:
            # Aim for about 10 AWG periods in the record at the nominal rate;
            # shot modes free-run at their pre-trigger rate, so aim lower.
            nominal = clock_hz / ticks
            awg = min(args.max_awg_hz, nominal / analog * analog / args.samples * 10)
            plan = square(vm, awg, args)
            awg_hz = plan.actual_frequency_hz
            cause, _ts, address = arm(
                vm,
                mode=mode,
                buffer_mode=buffer_mode,
                analog_enable=0x01 if analog == 1 else 0x03,
                ticks=ticks,
                nsamples=args.samples,
            )
            channels, logic = mixed_dumps(vm, name, ticks, args.samples, address)
            cha = channels[0]
            a_edges = rising(cha >= 0x78)
            l_edges = rising(logic & 1)
            a_pp, l_pp = per_period(a_edges), per_period(l_edges)
            a_rate = a_pp * awg_hz if a_pp else None
            l_rate = l_pp * awg_hz if l_pp else None
            offset = None
            if a_rate and l_rate and a_edges.size and l_edges.size:
                # Time of each rising edge before the record's end, analog
                # minus logic, folded into one AWG period.
                t_a = (len(cha) - a_edges) / a_rate
                t_l = (len(logic) - l_edges) / l_rate
                d = t_a[:, None] - t_l[None, :]
                offset = float(d.flat[np.abs(d).argmin()])
            others = [float(np.median(c)) for c in channels[1:]]
            print(
                f"  {name:13s} ticks {ticks:3d} {cause.name:4s} awg {awg_hz:9.1f} Hz: "
                f"analog {a_rate or 0:11.1f} Sa/s/ch ({nominal / analog:11.1f} nominal), "
                f"logic {l_rate or 0:11.1f} Sa/s; CHA-L0 "
                + (f"{offset * 1e6:+8.3f} us" if offset is not None else "   n/a")
                + (f"; CHB median 0x{int(others[0]):02x}" if others else "")
            )
            log["rates"].append(
                {
                    "mode": name,
                    "ticks": ticks,
                    "cause": cause.name,
                    "awg_hz": awg_hz,
                    "address": address,
                    "analog_rate": a_rate,
                    "logic_rate": l_rate,
                    "cha_minus_l0_s": offset,
                    "analog_hex": [c.tobytes().hex() for c in channels],
                    "logic_hex": logic.tobytes().hex(),
                }
            )


def crossings(signal: np.ndarray, threshold: float, falling: bool) -> np.ndarray:
    """Return indices where ``signal`` crosses ``threshold`` in one direction."""
    high = signal >= threshold
    step = np.diff(high.astype(int))
    return np.flatnonzero(step == (-1 if falling else 1)) + 1


def pair_offsets(t_analog: np.ndarray, t_logic: np.ndarray, within_s: float) -> np.ndarray:
    """Return analog-minus-logic times for each logic edge's nearest analog edge."""
    if not t_analog.size or not t_logic.size:
        return np.array([])
    d = t_analog[None, :] - t_logic[:, None]
    nearest = d[np.arange(len(t_logic)), np.abs(d).argmin(axis=1)]
    return nearest[np.abs(nearest) <= within_s]


def cmd_align(vm, args, log):
    """Time the Uno's TX edges on CHB against L4, per mode and tick value."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench"))
    from uart_burst import UartBurst

    if not args.uno:
        raise SystemExit("align needs --uno <port> (bench/arduino/uart_burst)")
    clock_hz = vm.model().get("primary_clock_rate_hz")
    uno = UartBurst(args.uno)
    log["align"] = []
    try:
        for name in args.modes or list(MODES):
            mode, buffer_mode, analog, _t = MODES[name]
            shot = name.startswith("MixedShot")
            for ticks in RATE_TICKS[name]:
                # Untriggered shot modes run at clock / 8 (measured above).
                logic_rate = clock_hz / (8 if shot else ticks)
                analog_rate = logic_rate / analog
                chb = 1 if analog == 2 else 0
                uno.send(115200, "8N1", 0x55, 600, delay_ms=30)
                cause, _ts, address = arm(
                    vm,
                    mode=mode,
                    buffer_mode=buffer_mode,
                    analog_enable=0x03 if analog == 2 else 0x02,
                    ticks=ticks,
                    nsamples=args.samples,
                    timeout_s=0.06,
                )
                channels, logic = mixed_dumps(vm, name, ticks, args.samples, address)
                uno.wait_done()
                b = channels[chb].astype(float)
                threshold = (b.min() + b.max()) / 2
                l4 = ((logic >> 4) & 1).astype(float)
                row = {"mode": name, "ticks": ticks, "cause": cause.name, "address": address}
                text = []
                for falling in (True, False):
                    t_a = crossings(b, threshold, falling) / analog_rate
                    t_l = crossings(l4, 0.5, falling) / logic_rate
                    off = pair_offsets(t_a, t_l, 10e-6)
                    key = "falling" if falling else "rising"
                    row[key] = off.tolist()
                    if off.size:
                        text.append(
                            f"{key} {np.median(off) * 1e6:+7.3f} us "
                            f"({np.median(off) * logic_rate:+5.2f} logic Sa, "
                            f"spread {np.ptp(off) * 1e6:5.3f} us, n {off.size})"
                        )
                    else:
                        text.append(f"{key}: no pairs")
                rng = f"0x{int(b.min()):02x}-0x{int(b.max()):02x}"
                print(f"  {name:13s} ticks {ticks:3d} range {rng}: " + "; ".join(text))
                row["analog_hex"] = [c.tobytes().hex() for c in channels]
                row["logic_hex"] = logic.tobytes().hex()
                log["align"].append(row)
    finally:
        uno.close()


#: Per mode for ``trigger``: (ticks, AWG Hz) giving several periods each side.
TRIGGER_SETUP = {
    "Mixed": (24, 5000.0),
    "MixedFast": (11, 10000.0),
    "MixedShot": (2, 50000.0),
    "MixedChop": (24, 5000.0),
    "MixedFastChop": (20, 5000.0),
    "MixedShotChop": (4, 25000.0),
}

#: Trigger kinds: registers, and which signals locate the edge.
#: TriggerIntro/Outro are register units (sample pairs): the analog driver's
#: 8/8 samples for comparators, the logic driver's 4/4 for patterns.
TRIGGERS = {
    "CHA": dict(
        spock=SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceA,
        trigger_logic=0x80,
        trigger_mask=0x7F,
        kitchen_a=KitchenSinkA.ChannelAComparatorEnable,
        trigger_level=0.46,
        trigger_intro=4,
        trigger_outro=4,
    ),
    "CHB": dict(
        spock=SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceB,
        trigger_logic=0x40,
        trigger_mask=0xBF,
        kitchen_a=KitchenSinkA.ChannelBComparatorEnable,
        trigger_level=0.52,
        trigger_intro=4,
        trigger_outro=4,
    ),
    # As CHB, but bit 6 asks for 0: if bit 6 is L6 (tied high) this cannot
    # become true; if it is the comparator, it selects the other edge.
    "CHB bit6=0": dict(
        spock=SpockOption.TriggerTypeHardwareComparator | SpockOption.TriggerSourceB,
        trigger_logic=0x00,
        trigger_mask=0xBF,
        kitchen_a=KitchenSinkA.ChannelBComparatorEnable,
        trigger_level=0.52,
        trigger_intro=4,
        trigger_outro=4,
    ),
    # Mixed modes compare logic bits only with the comparator trigger type
    # (SpockOption bit 0); with "sampled analog" (0) a pattern never fires.
    # Measured 2026-12-20. Comparators off, so bits 6 and 7 stay out of it.
    "L0": dict(
        spock=SpockOption.TriggerTypeHardwareComparator,
        trigger_logic=0x01,
        trigger_mask=0xFE,
        kitchen_a=0,
        trigger_intro=2,
        trigger_outro=2,
    ),
}


def nearest_edge(edges: np.ndarray, target: float) -> float | None:
    """Return the edge index nearest ``target``, or ``None``."""
    if not edges.size:
        return None
    return float(edges[np.abs(edges - target).argmin()])


def region_rate(edges: np.ndarray, lo: float, hi: float, awg_hz: float) -> float | None:
    """Return samples per second from the edges inside ``[lo, hi)``."""
    inside = edges[(edges >= lo) & (edges < hi)]
    pp = per_period(inside)
    return pp * awg_hz if pp else None


def cmd_trigger(vm, args, log):
    """Run each trigger kind in each mode; report cause and edge placement."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench"))
    from uart_burst import UartBurst

    if not args.uno:
        raise SystemExit("trigger needs --uno <port> (bench/arduino/uart_burst)")
    uno = UartBurst(args.uno)
    log["trigger"] = []
    n = args.samples
    intro = n // 4
    try:
        for name in args.modes or list(MODES):
            mode, buffer_mode, analog, _t = MODES[name]
            ticks, awg = TRIGGER_SETUP[name]
            plan = square(vm, awg, args)
            awg_hz = plan.actual_frequency_hz
            for kind in args.kinds or list(TRIGGERS):
                for _repeat in range(args.repeats):
                    uno_on = kind.startswith("CHB")
                    if uno_on:
                        uno.send(115200, "8N1", 0x55, 300, delay_ms=30)
                    cause, _ts, address = arm(
                        vm,
                        mode=mode,
                        buffer_mode=buffer_mode,
                        analog_enable=0x01
                        if analog == 1 and kind != "CHB" and kind != "CHB bit6=0"
                        else (0x02 if analog == 1 else 0x03),
                        ticks=ticks,
                        nsamples=n,
                        intro=intro,
                        timeout_s=0.2,
                        **TRIGGERS[kind],
                    )
                    channels, logic = mixed_dumps(vm, name, ticks, n, address)
                    if uno_on:
                        uno.wait_done()
                    # Edge indices in logic samples; analog index x channels.
                    if kind == "CHA" or kind == "L0":
                        a = channels[0].astype(float)
                        a_edges = crossings(a, 0x76, False) * analog
                        l_edges = rising(logic & 1)
                    else:
                        a = channels[-1].astype(float)
                        a_edges = crossings(a, 0x84, kind == "CHB bit6=0") * analog
                        l_edges = crossings(
                            ((logic >> 4) & 1).astype(float), 0.5, kind == "CHB bit6=0"
                        )
                    a_at = nearest_edge(a_edges, intro)
                    l_at = nearest_edge(l_edges, intro)
                    text = (
                        f"  {name:13s} {kind:10s} {cause.name:4s}: "
                        f"analog edge {'-' if a_at is None else f'{a_at - intro:+7.1f}'}, "
                        f"logic edge {'-' if l_at is None else f'{l_at - intro:+7.1f}'} "
                        "(logic samples from TraceIntro)"
                    )
                    row = {
                        "mode": name,
                        "kind": kind,
                        "ticks": ticks,
                        "awg_hz": awg_hz,
                        "cause": cause.name,
                        "address": address,
                        "intro": intro,
                        "analog_edge": a_at,
                        "logic_edge": l_at,
                    }
                    if name.startswith("MixedShot") and kind in ("CHA", "L0"):
                        l0 = rising(logic & 1)
                        pre = region_rate(l0, 0, intro, awg_hz)
                        post = region_rate(l0, intro + 16, n, awg_hz)
                        row["pre_rate"], row["post_rate"] = pre, post
                        text += f"; L0 rate pre {pre or 0:,.0f} post {post or 0:,.0f}"
                    print(text, flush=True)
                    row["analog_hex"] = [c.tobytes().hex() for c in channels]
                    row["logic_hex"] = logic.tobytes().hex()
                    log["trigger"].append(row)
    finally:
        uno.close()


COMMANDS = {
    "state": cmd_state,
    "dump": cmd_dump,
    "rates": cmd_rates,
    "align": cmd_align,
    "trigger": cmd_trigger,
}


def main(argv=None):
    """Run one probe, keeping every raw byte in a bench evidence file."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_port_arguments(ap)
    ap.add_argument("command", choices=sorted(COMMANDS))
    ap.add_argument("--modes", nargs="*", choices=sorted(MODES), default=None)
    ap.add_argument("--samples", type=int, default=3000, help="TraceIntro + TraceOutro")
    ap.add_argument("--count", type=int, default=2000, help="DumpCount per dump")
    ap.add_argument("--chans", type=int, nargs="*", default=[0, 1, 2, 128, 129, 130])
    ap.add_argument("--awg-hz", type=float, default=5000.0)
    ap.add_argument("--min-samples", type=int, default=8, help="AWG samples per cycle")
    ap.add_argument("--max-awg-hz", type=float, default=50_000.0)
    ap.add_argument("--uno", default=None, help="the uart_burst Uno's port, for align")
    ap.add_argument("--kinds", nargs="*", choices=sorted(TRIGGERS), default=None)
    ap.add_argument("--repeats", type=int, default=2)
    args = ap.parse_args(argv)

    link = RecordingLink(SerialLink(resolve_port(ap, args)))
    vm = VirtualMachine(Transport(link))
    started = datetime.datetime.now()
    log = {
        "probe": args.command,
        "started": started.isoformat(timespec="seconds"),
        "serial": link.serial_number,
        "args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
    }
    try:
        print(f"revision {vm.revision()}, serial {link.serial_number}")
        state = cmd_state(vm, args, log)
        refusal = safe_to_probe(state)
        if refusal:
            print(f"\nREFUSING: {refusal}. Power-cycle the unit to restore defaults.")
            return 1
        if args.command != "state":
            COMMANDS[args.command](vm, args, log)
    finally:
        try:
            stop_waveform(vm)
        finally:
            link.close()
            EVIDENCE.mkdir(exist_ok=True)
            out = (
                EVIDENCE
                / f"mixed_probe_{args.command}_{started.strftime('%Y-%m-%dT%H%M%S')}.json"
            )
            with out.open("x") as fh:
                fh.write(json.dumps(log) + "\n")
            print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
