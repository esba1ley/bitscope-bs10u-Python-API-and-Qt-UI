---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## Open questions


- **The absolute voltage scale.** The converter model's *structure* is settled
  (see Resolved), but `converter_scale_v` and `converter_offset_v` are referred
  to a generator amplitude assumed to be exactly 3.3 V. A single known DC source
  converts them from `PROVISIONAL` to `MEASURED`; nothing else is missing.
- **BS10 vs BS05 register divergence.** Narrowed twice. Phase 0 confirmed the
  transport and addressing layers; Phase 2 confirmed that 41 capture-path
  registers are full-width read/write at exactly the addresses and widths the
  inherited table declares (`tests/fixtures/register_writability.txt`). What
  remains unverified is purely *semantic* — what each register makes the
  hardware do — which needs capture. Phase 3. Original note follows: the
  transport and addressing layers are confirmed identical — echo discipline, `\r<payload>\r`
  reply framing, `<addr>@p` / `np` walking and little-endian multi-byte registers
  all behave on `BS001003` exactly as upstream encodes them for `BS000501`. What
  remains unverified is *semantic*: whether individual registers mean the same
  thing, and the per-model constants. Phases 2–3.
- **Whether per-unit calibration lives in device EEPROM.** `scopething` does not
  use it — it self-calibrates through the AWG and stores results host-side. A
  read-only EEPROM sweep in Phase 2 settles this either way. Not on the critical
  path, since a viable calibration strategy exists regardless.
- **GPI / GPO and the 3.3 V / 50 mA rail.** No obvious representation in
  `bitlib.h`. May hang off `LogicControl` or the `Map0..Map7` peripheral
  pin-select registers. Unknown; needs investigation, not assumption. Phase 6.
  *Narrowed 2026-11-14:* the vendor's register table lists POD Tx `[12]`, POD Rx
  `[13]` and serial cell/baud registers `[3d]`--`[3f]`, and the distributor's
  spec lists "Serial I/O" on the control interface. Working hypothesis: GPO and
  GPI are that serial port's TX and RX. Scheduled as Phase 10.
- **Should `stop_waveform` park the output at 0 V?** It halts the clock, which
  freezes the pin at its last sample --- 3.3 V about half the time (ARCHITECTURE,
  "Stopping the waveform generator"). Driving it low changes driver behaviour,
  so it needs a decision. Raised 2026-12-18.
- **`STREAM` mode throughput ceiling in Python.** Unmeasured. May force a native
  inner loop for continuous capture; does not affect triggered capture, so it
  cannot block v1.0.
- **Source release from Bruce Tulloch.** Outstanding. If granted, the tree is
  `metachip/master/src/Library`, Free Pascal, buildable by FPC 3.2.2+ for
  `aarch64-darwin`. Would become a cross-check, per D-0002.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 9f8b08a550dc). Body unchanged.*
