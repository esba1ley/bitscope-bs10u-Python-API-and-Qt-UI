#!/usr/bin/env python3
"""Probe logic capture: what the vendor documentation leaves open (Phase 9.0).

Throwaway bench tooling, not a driver. Every capture keeps its raw dump bytes
in the evidence file, so a conclusion can be re-checked without the bench
(JOURNAL C-44).

**Bench setup.** No Uno, no dividers --- every source is the BitScope's own
and stays at or below 3.3 V:

- AWG (square, 0 to 3.3 V) through 1 kohm to **L0**;
- the header's +3.3 V through 1 kohm to **L1**, and through another 1 kohm to
  **L6**;
- every other L input open (each has a ~100 kohm pulldown, so it reads low).

The asymmetric pattern (one toggling bit, two static highs in different
nibbles) settles bit order and packing from one capture.

**Safety.** Nothing here writes ``LogicControl`` or the ``Map`` registers. Both
are *read* first, and the probe refuses to run unless every pin is a plain
input: an L pin turned into an output would fight the 3.3 V tie. No EEPROM
opcode is issued.

Subcommands
-----------
``state``    read ``LogicControl``, ``Map0..7`` and ``DigitalEnable``; no capture
``scan``     one capture per ``DumpChan`` and ``DigitalEnable`` variant
``trigger``  ``TriggerLogic``/``TriggerMask`` combinations on the L0 edge
``rates``    the logic clock modes against the AWG's known frequency
``l4``       whether a running AWG takes L4 (leave L4 open)
"""

from __future__ import annotations

import argparse
import datetime
import itertools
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
    KitchenSinkB,
    TraceMode,
    TraceStatus,
)
from bitscope.generator import Waveform, start_waveform, stop_waveform
from bitscope.transport import RecordingLink

EVIDENCE = Path(__file__).resolve().parent.parent / "bench" / "evidence"

#: Samples in the single-slot logic buffer (vendor: bmSingle, 12k).
BUFFER = 12288


def square(vm, frequency_hz, args):
    """Start the AWG as a 0 to 3.3 V square wave and return its plan."""
    return start_waveform(
        vm, frequency_hz, Waveform.SQUARE, 0.0, 3.3, min_samples=args.min_samples
    )


def logic_capture(
    vm,
    *,
    mode=TraceMode.Logic,
    ticks=40,
    nsamples=4000,
    intro=None,
    digital_enable=0xFF,
    dump_chan=128,
    trigger_logic=0x00,
    trigger_mask=0x00,
    spock=0x00,
    trigger_filter=0,
    timeout_s=0.05,
    awg=True,
    trigger_intro=None,
    trigger_outro=None,
):
    """Run one logic capture with the registers given; return a result dict.

    The dump is requested as ``nsamples`` bytes. Whatever arrives is kept,
    short or not, because how many bytes a ``DumpChan`` value returns is one of
    the things being probed.
    """
    clock_hz = vm.model().get("primary_clock_rate_hz")
    intro = nsamples // 4 if intro is None else intro
    outro = nsamples - intro
    # Register units (samples / 2); both default to trigger_filter.
    t_intro = trigger_filter if trigger_intro is None else trigger_intro
    t_outro = trigger_filter if trigger_outro is None else trigger_outro
    tail_s = (2 * (t_intro + t_outro) + outro + 2) * ticks / clock_hz
    timeout_ticks = min(0xFFFF, math.ceil((tail_s + timeout_s) / (256 / clock_hz)))
    registers = {
        "TraceMode": mode,
        "BufferMode": BufferMode.Single,
        "SampleAddress": 0,
        "ClockTicks": ticks,
        "ClockScale": 1,
        "TriggerLogic": trigger_logic,
        "TriggerMask": trigger_mask,
        "TraceIntro": intro,
        "TraceOutro": outro,
        "TraceDelay": 0,
        "Timeout": timeout_ticks,
        "TriggerIntro": t_intro,
        "TriggerOutro": t_outro,
        "Prelude": 0,
        "SpockOption": spock,
        "KitchenSinkA": 0,
        "KitchenSinkB": KitchenSinkB.WaveformGeneratorEnable if awg else 0,
        "AnalogEnable": 0,
        "DigitalEnable": digital_enable,
    }
    with vm.transaction(then=b">UD"):
        vm.set_registers(**registers)
    while True:
        code, timestamp = vm.trace_status()
        if code != TraceStatus.Wait:
            break
    address = vm.read_reply_int()
    with vm.transaction(then=b">"):
        vm.set_registers(
            SampleAddress=(address - nsamples) % BUFFER,
            DumpMode=DumpMode.Raw,
            DumpChan=dump_chan,
            DumpCount=nsamples,
            DumpRepeat=1,
            DumpSend=1,
            DumpSkip=0,
        )
    vm.analog_dump_binary()
    # Read what arrives rather than demanding exactly nsamples: a DumpChan
    # value may return fewer or more bytes, and either is a finding. The
    # private reads are deliberate in a spike; the driver will not need them.
    transport = vm._transport
    data = transport._read_exact(nsamples, 2.0)
    time.sleep(0.2)
    extra = bytes(transport._buffer) + transport._link.read(transport._link.in_waiting)
    transport._buffer.clear()
    if len(data) != nsamples or extra:
        print(
            f"    dump returned {len(data)} of {nsamples} bytes, {len(extra)} extra; resyncing"
        )
        vm.reset()
    return {
        "mode": TraceMode(mode).name,
        "ticks": ticks,
        "rate_sa_per_s": clock_hz / ticks,
        "nsamples": nsamples,
        "intro": intro,
        "digital_enable": digital_enable,
        "dump_chan": dump_chan,
        "trigger_logic": trigger_logic,
        "trigger_mask": trigger_mask,
        "spock": spock,
        "trigger_filter": trigger_filter,
        "trigger_intro": t_intro,
        "trigger_outro": t_outro,
        "cause": TraceStatus(code).name,
        "timestamp_ticks": timestamp,
        "address": address,
        "received": len(data),
        "extra_bytes": len(extra),
        "data_hex": data.hex(),
    }


def bits_of(data: bytes) -> np.ndarray:
    """Return an ``(n, 8)`` array of bits, column k being bit k of each byte."""
    arr = np.frombuffer(data, dtype=np.uint8)
    return (arr[:, None] >> np.arange(8)) & 1


def bit_table(result):
    """Print per-bit mean level and transition count for one capture."""
    data = bytes.fromhex(result["data_hex"])
    if not data:
        print("    (no data)")
        return
    b = bits_of(data)
    values, counts = np.unique(np.frombuffer(data, dtype=np.uint8), return_counts=True)
    common = ", ".join(
        f"0x{v:02x}x{c}"
        for v, c in sorted(zip(values, counts, strict=True), key=lambda t: -t[1])[:4]
    )
    print(f"    {len(data)} bytes, cause {result['cause']}; commonest values: {common}")
    print("    bit:   " + " ".join(f"{k:>6d}" for k in range(8)))
    print("    mean:  " + " ".join(f"{m:6.3f}" for m in b.mean(axis=0)))
    print(
        "    edges: " + " ".join(f"{int(e):6d}" for e in np.abs(np.diff(b, axis=0)).sum(axis=0))
    )


def edge_indices(bit: np.ndarray) -> np.ndarray:
    """Return the indices where a 0/1 sequence changes."""
    return np.flatnonzero(np.diff(bit)) + 1


def measured_rate(result, bit, awg_hz):
    """Infer the true sample rate from the AWG's known frequency on ``bit``.

    Uses whole periods between the first and last rising edge, so it needs at
    least two. Returns ``(rate, n_periods)`` or ``(None, 0)``.
    """
    data = bytes.fromhex(result["data_hex"])
    if len(data) < 4:
        return None, 0
    col = bits_of(data)[:, bit]
    rising = np.flatnonzero(np.diff(col.astype(int)) == 1) + 1
    if rising.size < 3:
        return None, 0
    periods = rising.size - 1
    samples_per_period = (rising[-1] - rising[0]) / periods
    return samples_per_period * awg_hz, periods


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


def cmd_scan(vm, args, log):
    """Settle packing, bit order and DigitalEnable from the static pattern."""
    plan = square(vm, args.awg_hz, args)
    print(f"  AWG square {plan.actual_frequency_hz:.3f} Hz on L0")
    log["awg_hz"] = plan.actual_frequency_hz
    runs = [("DumpChan", c, dict(dump_chan=c)) for c in (128, 129, 130, 134, 135, 0, 1)]
    runs += [("DigitalEnable", d, dict(digital_enable=d)) for d in (0x00, 0x01, 0x0F, 0xF0)]
    log["scan"] = []
    for label, value, kw in runs:
        print(f"\n  {label} = {value} (0x{value:02x})")
        r = logic_capture(vm, ticks=args.ticks, nsamples=args.samples, **kw)
        bit_table(r)
        log["scan"].append(r)


def cmd_trigger(vm, args, log):
    """Try TriggerLogic/TriggerMask/SpockOption combinations on the L0 edge."""
    plan = square(vm, args.awg_hz, args)
    print(f"  AWG square {plan.actual_frequency_hz:.3f} Hz on L0")
    log["awg_hz"] = plan.actual_frequency_hz
    combos = []
    for spock in (0x00, 0x01):
        for logic in (0x00, 0x01):
            for mask in (0x01, 0xFE, 0x00, 0xFF):
                combos.append((spock, logic, mask))
    log["trigger"] = []
    intro = args.samples // 4
    print("\n  spock logic mask   cause  L0 around intro (-8..+8)")
    for spock, logic, mask in combos:
        r = logic_capture(
            vm,
            ticks=args.ticks,
            nsamples=args.samples,
            intro=intro,
            trigger_logic=logic,
            trigger_mask=mask,
            spock=spock,
            trigger_filter=args.filter,
            timeout_s=0.2,
        )
        data = bytes.fromhex(r["data_hex"])
        window = ""
        if len(data) > intro + 8:
            window = "".join(str(int(x)) for x in bits_of(data)[intro - 8 : intro + 9, 0])
        print(f"  0x{spock:02x}  0x{logic:02x}  0x{mask:02x}  {r['cause']:5s}  {window}")
        log["trigger"].append(r)


def cmd_rates(vm, args, log):
    """Measure each logic clock mode's true rate against the AWG on L0."""
    clock_hz = vm.model().get("primary_clock_rate_hz")
    cases = [(TraceMode.Logic, t) for t in (16384, 4000, 400, 40, 8, 6, 5, 4)]
    cases += [(TraceMode.LogicFast, t) for t in (4, 5)]
    cases += [(TraceMode.LogicShot, t) for t in (3, 2, 1)]
    log["rates"] = []
    print(
        "\n  mode       ticks  nominal Sa/s   AWG Hz     measured Sa/s  ratio     periods cause"
    )
    for mode, ticks in cases:
        nominal = clock_hz / ticks
        n = BUFFER if nominal > 1e6 else 4000
        target = max(20.0, min(args.max_awg_hz, 20 * nominal / n))
        plan = square(vm, target, args)
        awg = plan.actual_frequency_hz
        # Trigger on L0 rising: an untriggered Shot capture may never leave
        # its pre-trigger rate (JOURNAL C-30), so a timeout measures nothing.
        r = logic_capture(
            vm,
            mode=mode,
            ticks=ticks,
            nsamples=n,
            trigger_logic=0x01,
            trigger_mask=0xFE,
            trigger_filter=args.filter,
            timeout_s=0.2,
        )
        rate, periods = measured_rate(r, 0, awg)
        r["awg_hz"] = awg
        r["measured_rate_sa_per_s"] = rate
        ratio = f"{rate / nominal:9.6f}" if rate else "      ---"
        rate_s = f"{rate:14.1f}" if rate else "           ---"
        print(
            f"  {mode.name:10s} {ticks:5d}  {nominal:12.1f}  {awg:9.2f}  {rate_s}  {ratio} "
            f"{periods:6d}  {r['cause']}"
        )
        if mode is TraceMode.LogicShot and rate:
            # Shot modes may sample the pre-trigger region at another rate.
            data = bytes.fromhex(r["data_hex"])
            col = bits_of(data)[:, 0]
            pre = edge_indices(col[: r["intro"]])
            post = edge_indices(col[r["intro"] :])
            if pre.size > 2 and post.size > 2:
                print(
                    f"      half-period samples: pre-trigger {np.diff(pre).mean():.2f}, "
                    f"post-trigger {np.diff(post).mean():.2f}"
                )
        log["rates"].append(r)


def cmd_l4(vm, args, log):
    """Compare L4 with the AWG stopped and running; L4 must be left open."""
    log["l4"] = []
    stop_waveform(vm)
    print("\n  AWG stopped:")
    r = logic_capture(vm, ticks=args.ticks, nsamples=args.samples, awg=False)
    bit_table(r)
    r["awg"] = "stopped"
    log["l4"].append(r)
    plan = square(vm, args.awg_hz, args)
    print(f"\n  AWG running, square {plan.actual_frequency_hz:.3f} Hz:")
    r = logic_capture(vm, ticks=args.ticks, nsamples=args.samples, awg=True)
    bit_table(r)
    r["awg"] = "running"
    log["l4"].append(r)


def edge_near(col, index, rising=True):
    """Return the index of the 0->1 (or 1->0) transition nearest ``index``."""
    d = np.diff(col.astype(int))
    hits = np.flatnonzero(d == (1 if rising else -1)) + 1
    if hits.size == 0:
        return None
    return int(hits[np.argmin(np.abs(hits - index))])


def rate_switch(col, awg_hz, pre_hz, post_hz):
    """Locate where the sample rate changes, from the generator's known period.

    For consecutive rising edges r_a < k < r_b straddling the switch at k,
    period = (k - r_a) / pre + (r_b - k) / post; solved for k on the pair whose
    spacing fits neither rate alone.
    """
    rising = np.flatnonzero(np.diff(col.astype(int)) == 1) + 1
    period = 1.0 / awg_hz
    for r_a, r_b in itertools.pairwise(rising):
        span = r_b - r_a
        if abs(span - period * pre_hz) > 2 and abs(span - period * post_hz) > 2:
            k = (period + r_a / pre_hz - r_b / post_hz) / (1 / pre_hz - 1 / post_hz)
            return float(k), int(r_a), int(r_b)
    return None


def cmd_edges(vm, args, log):
    """Where the triggering edge lands against TraceIntro, per filter setting."""
    clock_hz = vm.model().get("primary_clock_rate_hz")
    cases = [
        (TraceMode.Logic, 40, 5_000.0),
        (TraceMode.Logic, 8, 50_000.0),
        (TraceMode.LogicShot, 2, 50_000.0),
    ]
    log["edges"] = []
    print("\n  mode       ticks  intro outro  cause  TraceIntro  edge  edge-TraceIntro  switch")
    for mode, ticks, awg_target in cases:
        plan = square(vm, awg_target, args)
        awg = plan.actual_frequency_hz
        for t_in, t_out in ((1, 8), (8, 1), (2, 2)):
            n = 4000
            intro = 1000
            r = logic_capture(
                vm,
                mode=mode,
                ticks=ticks,
                nsamples=n,
                intro=intro,
                trigger_logic=0x01,
                trigger_mask=0xFE,
                trigger_intro=t_in,
                trigger_outro=t_out,
                timeout_s=0.2,
            )
            col = bits_of(bytes.fromhex(r["data_hex"]))[:, 0]
            edge = edge_near(col, intro)
            switch = None
            if mode is TraceMode.LogicShot:
                found = rate_switch(col, awg, clock_hz / 4, clock_hz / ticks)
                switch = found[0] if found else None
            r.update(awg_hz=awg, edge_index=edge, rate_switch_index=switch)
            offset = edge - intro if edge is not None else None
            sw = f"{switch:7.1f}" if switch is not None else "    ---"
            print(
                f"  {mode.name:10s} {ticks:5d}  {t_in:5d} {t_out:5d}  {r['cause']:5s}  "
                f"{intro:10d}  {edge}  {offset!s:>15}  {sw}"
            )
            log["edges"].append(r)


def cmd_freerun(vm, args, log):
    """Test whether a level trigger on an always-true condition fires at once."""
    clock_hz = vm.model().get("primary_clock_rate_hz")
    log["freerun"] = []
    for mode, ticks, awg_target in (
        (TraceMode.Logic, 40, 5_000.0),
        (TraceMode.LogicShot, 1, 65_000.0),
    ):
        plan = square(vm, awg_target, args)
        awg = plan.actual_frequency_hz
        n = BUFFER if mode is TraceMode.LogicShot else 4000
        started = time.monotonic()
        r = logic_capture(
            vm,
            mode=mode,
            ticks=ticks,
            nsamples=n,
            intro=0,
            trigger_logic=0x00,
            trigger_mask=0xFF,
            trigger_intro=0,
            trigger_outro=1,
            timeout_s=0.2,
        )
        elapsed = time.monotonic() - started
        rate, periods = measured_rate(r, 0, awg)
        r.update(awg_hz=awg, elapsed_s=elapsed, measured_rate_sa_per_s=rate)
        print(
            f"  {mode.name:10s} ticks {ticks}: cause {r['cause']}, {elapsed * 1e3:.0f} ms, "
            f"measured {rate or 0:.0f} Sa/s over {periods} periods "
            f"(nominal {clock_hz / ticks:.0f})"
        )
        log["freerun"].append(r)


def cmd_idle(vm, args, log):
    """Test the idle qualifier: L0 must be low this long before rising."""
    plan = square(vm, 5_000.0, args)
    log["awg_hz"] = plan.actual_frequency_hz
    log["idle"] = []
    print("\n  TriggerIntro  idle_us  TraceIntro  cause  edge  edge-TraceIntro")
    for t_in in (75, 25):
        for intro in (1000, 10):
            r = logic_capture(
                vm,
                ticks=40,
                nsamples=4000,
                intro=intro,
                trigger_logic=0x01,
                trigger_mask=0xFE,
                trigger_intro=t_in,
                trigger_outro=2,
                timeout_s=0.2,
            )
            col = bits_of(bytes.fromhex(r["data_hex"]))[:, 0]
            edge = edge_near(col, intro) if r["cause"] == "Done" else None
            offset = edge - intro if edge is not None else None
            r.update(edge_index=edge)
            print(
                f"  {t_in:12d}  {2 * t_in:7d}  {intro:10d}  {r['cause']:5s}  {edge}  {offset}"
            )
            log["idle"].append(r)


COMMANDS = {
    "state": cmd_state,
    "scan": cmd_scan,
    "trigger": cmd_trigger,
    "rates": cmd_rates,
    "l4": cmd_l4,
    "edges": cmd_edges,
    "freerun": cmd_freerun,
    "idle": cmd_idle,
}


def main(argv=None):
    """Run one probe, keeping every raw byte in a bench evidence file."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_port_arguments(ap)
    ap.add_argument("command", choices=sorted(COMMANDS))
    ap.add_argument("--ticks", type=int, default=40, help="ClockTicks for scan/trigger/l4")
    ap.add_argument("--samples", type=int, default=4000)
    ap.add_argument("--awg-hz", type=float, default=5000.0)
    ap.add_argument("--max-awg-hz", type=float, default=100_000.0)
    ap.add_argument("--min-samples", type=int, default=8, help="AWG samples per cycle")
    # Not 0: the vendor requires TriggerOutro >= 1, and with 0 the trigger
    # never fires --- every capture ends on the timeout (2026-12-18).
    ap.add_argument(
        "--filter", type=int, default=2, help="TriggerIntro/Outro for trigger (>= 1)"
    )
    ap.add_argument("--record", type=Path, default=None, help="also save the byte transcript")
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
                / f"logic_probe_{args.command}_{started.strftime('%Y-%m-%dT%H%M%S')}.json"
            )
            with out.open("x") as fh:
                fh.write(json.dumps(log) + "\n")
            print(f"\nwrote {out}")
            if args.record:
                link.save(args.record, header=f"probe_logic {args.command} {log['started']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
