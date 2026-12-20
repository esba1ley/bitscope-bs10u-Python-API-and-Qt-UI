# UART decoder --- implementation plan

> **Implemented 2026-12-19.** ARCHITECTURE, "UART decoding", now carries
> what was built; kept until Phase 9 closes.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Decode Arduino serial bursts captured on one logic pin into bytes with timestamps, proven against an Uno at 9600--115200 baud in 8N1, 8E1 and 8N2.

**Architecture:** A pure decoder in a new `bitscope/uart.py`, which works on any `LogicTrace` through its `seconds` axis. A bench fixture (an Uno sketch and a host driver in `bench/`) feeds hardware tests behind a new `--uart-bench` option. The capture recipe uses `capture_logic` with an idle-qualified falling-edge trigger.

**Tech Stack:** Python 3.11--3.13, numpy, pyserial, pytest; `arduino-cli` (`arduino:avr:uno`); ruff; Sphinx `-n -W`.

**Spec:** `.claude/specs/2026-12-19-uart-decoder-design.md`

## Global Constraints

- Nothing read or adapted from `libsigrokdecode` or its decoders (D-0028).
- `bitscope/uart.py` imports no Qt and stays synchronous.
- Frames: start bit low, `data_bits` LSB first, optional parity, `stop_bits` high; idle high.
- First edge trusted only after one full frame time of continuous high.
- Bits read at their centre, `t0 + (k + 0.5) / baud`, on `trace.seconds`.
- Fewer than 4 samples per bit at the trace's slowest rate: `ValueError` naming the rate needed.
- The tests never upload to the Uno; a wrong banner under `--uart-bench` fails with the upload command.
- Wiring: Uno D1 → 1 kΩ → BitScope L4; GND to GND.
- Commits: `<type>(<scope>): [#2] <imperative>`, ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- Back-to-back frames with no idle between them (one `Serial.print` line) --- expect every byte, resyncing on each start edge.
- A frame whose stop bit is the trace's last sample --- expect it decoded if the stop bit's centre is inside the record, dropped if not.
- A trace with an `Auto` cause (no trigger_index) --- expect decoding to work on its uniform axis.
- 8E1 and 8N2 bursts in a record sized for 10-bit frames --- expect fewer bytes per capture, still exact.
- A pin that never toggles --- expect `[]`, not an error.

---

### Task 1: The decoder

**Files:**

- Create: `bitscope/uart.py`
- Create: `tests/uart_signals.py` (synthetic waveform encoder, test helper)
- Create: `tests/test_uart.py`
- Modify: `bitscope/__init__.py` (export `UartFrame`, `decode_uart`, `frames_to_bytes`)

**Interfaces:**

- Produces:
  - `UartFrame` (frozen dataclass): `value: int`, `start_s: float`, `end_s: float`, `start_index: int`, `parity_error: bool`, `framing_error: bool`.
  - `decode_uart(trace: LogicTrace, pin: str, baud: float, data_bits: int = 8, parity: str = "none", stop_bits: int = 1) -> list[UartFrame]`.
  - `frames_to_bytes(frames: Iterable[UartFrame]) -> bytes`.
  - Test helper `uart_trace(payload: bytes, *, baud, rate_hz, pin="L4", data_bits=8, parity="none", stop_bits=1, lead_s=None, gap_s=0.0, tail_s=None, baud_error=0.0, start_level=1, pre_rate_hz=None, switch_index=None) -> LogicTrace` --- builds samples by evaluating the ideal line level at each sample time; `lead_s` defaults to two frame times of idle.

- [ ] **Step 1: Failing tests** in `tests/test_uart.py`:
  - `test_every_byte_round_trips` --- parametrized over `(data_bits, parity, stop_bits)` in `(8,"none",1)`, `(8,"even",1)`, `(8,"odd",1)`, `(8,"none",2)`, `(7,"none",1)`, `(5,"none",1)`; payload `bytes(range(256))` masked to `data_bits`; 115200 baud at 1.152 MSa/s (10 per bit); `frames_to_bytes(frames) == payload`, no error flags.
  - `test_back_to_back_frames_all_decode` --- `gap_s=0`, 64 bytes.
  - `test_a_baud_error_within_the_tolerance_decodes` --- `baud_error` ±0.03 → exact; `test_a_baud_error_beyond_it_does_not` --- ±0.08 → payload not reproduced or errors flagged.
  - `test_a_glitch_shorter_than_half_a_bit_is_not_a_byte` --- a 0.3-bit low pulse after idle, then one byte: exactly one frame.
  - `test_a_record_starting_low_mid_frame_drops_it`, `test_a_record_starting_high_on_a_data_bit_drops_it`, `test_a_record_ending_mid_frame_drops_it` --- only the complete frames are returned.
  - `test_a_record_starting_inside_a_run_decodes_from_the_first_gap` --- two runs separated by a 2-frame gap, record starting inside the first: frames equal the second run.
  - `test_a_parity_error_is_flagged_with_its_value` and `test_a_low_stop_bit_is_a_framing_error`; `test_a_break_is_zero_with_a_framing_error`.
  - `test_frames_carry_their_start_time` --- `start_s` within one sample period of the encoder's edge time; `start_index` is that edge's index; `end_s - start_s == frame_bits / baud`.
  - `test_decoding_across_a_logic_shot_rate_switch` --- `pre_rate_hz=10e6`, `rate_hz=40e6`, `switch_index` mid-burst: exact payload.
  - `test_an_untriggered_trace_decodes` --- `trigger_index=None`.
  - `test_a_quiet_pin_gives_no_frames` --- `[]`.
  - Validation: `baud<=0`, `data_bits` 4 and 9, `parity="mark"`, `stop_bits=3` → `ValueError`; bad pin → `KeyError`; 115200 baud at 300 kSa/s → `ValueError` matching `"460.8 kSa/s"` (4 × baud).
- [ ] **Step 2:** `pytest -q tests/test_uart.py` --- fails (no module).
- [ ] **Step 3:** Implement per the spec's algorithm; `numpy.searchsorted` on `seconds` for bit centres (nearest sample).
- [ ] **Step 4:** `pytest -q tests/test_uart.py` --- pass; full suite green; ruff clean. Commit: `feat(uart): [#2] decode UART frames from a logic trace`.

### Task 2: The Uno fixture

**Files:**

- Create: `bench/arduino/uart_burst/uart_burst.ino`
- Create: `bench/uart_burst.py`
- Modify: `bench/README.md`

**Interfaces:**

- Produces: `bench/uart_burst.py` with `class UartBurst` --- `UartBurst(port: str, *, banner_timeout_s: float = 3.0)` opens at 115200 and waits for `BITSCOPE-UART v1` (raises `RuntimeError` containing the `arduino-cli upload` command otherwise); `send(baud: int, config: str, first: int, count: int, delay_ms: int = 300) -> None` writes the command and returns on `OK`; `wait_done(timeout_s: float = 5.0) -> None` discards bytes until a line `DONE`; `close()`. Importable from tests by path (`bench/` on `sys.path` in the fixture).

- [ ] **Step 1:** Write the sketch per the spec's five-step sequence, with D1 held high across `Serial.end()/begin()`. Banner printed in `setup()`.
- [ ] **Step 2:** `arduino-cli compile -b arduino:avr:uno bench/arduino/uart_burst` --- Expected: compiles with no errors.
- [ ] **Step 3:** Write `bench/uart_burst.py`; `ruff check bench/uart_burst.py` clean.
- [ ] **Step 4: Upload** --- the bench owner's step (it replaces `reference_clock`): ask, then `arduino-cli upload -p /dev/cu.usbmodem313301 -b arduino:avr:uno bench/arduino/uart_burst` with their go-ahead. Smoke: `UartBurst(port).send(115200, "8N1", 0x41, 4)` then `wait_done()` returns.
- [ ] **Step 5:** README section: wiring, upload, protocol, the banner check, and restoring `reference_clock`. Commit: `feat(bench): [#2] add the Uno UART burst fixture`.

### Task 3: Hardware tests

**Files:**

- Modify: `tests/conftest.py` (`--uart-bench` option taking the Uno port; `uart_burst` fixture, module-scoped, failing on a wrong banner)
- Modify: `tests/test_hardware.py`

**Interfaces:**

- Consumes: Task 1's `decode_uart`, `frames_to_bytes`; Task 2's `UartBurst`.

- [ ] **Step 1: Tests** (`@pytest.mark.hardware`; `scope`, `uart_burst` fixtures; capture with the spec's recipe, adjusted per config: `frame_bits = 1 + 8 + parity + stop`):
  - `test_the_uno_burst_decodes_exactly` --- parametrized over `(9600|19200|38400|57600|115200, "8N1")` and `(9600|115200, "8E1"|"8N2")`; `send(baud, config, first=0x20, count=64)`, then capture, `wait_done()`; `frames_to_bytes(frames) == bytes(range(0x20, 0x60))`, no error flags.
  - `test_the_recipe_locks_onto_the_first_byte` --- 115200 8N1: `frames[0].start_index` within ±1 of `trace.trigger_index`.
  - `test_the_full_byte_range_crosses_the_wire` --- 115200 8N1, `first=0` / `0x80`, `count=128` each (two captures): all 256 values.
- [ ] **Step 2:** Run `BITSCOPE_UNITS=bench/units.yaml pytest -q -m hardware --uart-bench=/dev/cu.usbmodem313301 --serial BSVXIUHK -k uno` --- Expected: all pass. Then the whole hardware tier with `--logic-bench --uart-bench=... --loopback-channel=A` --- all pass.
- [ ] **Step 3:** Commit: `test(hardware): [#2] decode known bytes from the Uno across bauds and framings`.

### Task 4: Docs and phase records

**Files:**

- Create: `docs/api/uart.rst`; Modify: `docs/api/index.rst` (toctree)
- Modify: `docs/using.rst`, `docs/status.rst`, `.claude/ARCHITECTURE.md`, `.claude/PLAN.md`, `.claude/JOURNAL.md`, `.claude/CLAUDE.md` (hardware command gains `--uart-bench`)

- [ ] **Step 1:** `docs/using.rst` "Decoding serial (UART)": recipe, fields, tolerance (±5% total, centre sampling), first-edge rule and its cost, unsupported options. ARCHITECTURE: the decoder's design and measured results. PLAN Phase 9 outcome: the UART exit criterion's status. JOURNAL entry. Status row. Mark spec and plan implemented.
- [ ] **Step 2:** Matrix (`esb311`, `esb312`, `esb313`), `ruff check . && ruff format --check .`, `make -C docs strict` --- all green.
- [ ] **Step 3:** Commit: `docs(uart): [#2] document the UART decoder and its fixture`.
