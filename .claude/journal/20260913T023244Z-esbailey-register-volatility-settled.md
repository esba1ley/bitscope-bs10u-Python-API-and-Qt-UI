---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Register volatility settled

Raised as a safety question before starting Phase 2: could anything brick the
device? Auditing the opcode set found one genuinely sharp edge and one unproven
assumption.

**The sharp edge.** The VM has `r` (read EEPROM) and `w` (write EEPROM) as
single-character opcodes. Neither reference implementation ever calls them --
`scopething` defines both and uses neither, `rveen/bitscope` ignores EEPROM
entirely -- so there is no worked example and no vendor specification for this
generation. Because `EepromAddress`/`EepromData` survive `!`, a stray `w` would
write EEPROM at a stale address with stale data, silently and irreversibly.
Structurally we are safe by construction: `encode_writes` can only emit hex
digits and `@ n z s [`, and `w` is not a hex digit. The EEPROM sweep is deferred
out of Phase 2 regardless; it is the one irreversible operation in the phase and
it is not on the critical path, since Phase 4 calibrates by self-measurement.

**The unproven assumption.** We had been treating register writes as volatile
without ever demonstrating it. Settled by experiment: eight distinctive sentinel
values written across the address space, then a physical unplug/replug. **None
survived**, and the known idle values returned. Register state is volatile RAM;
a power cycle is the only true reset.

**The unexpected dividend.** A freshly power-cycled device is the only condition
under which power-on values are observable, since `!` cannot recover them once
anything has been written. So the whole register file was snapshotted while the
unit was pristine, and read three times to confirm no value was a free-running
counter sampled mid-flight — all three reads were byte-identical. That file,
`tests/fixtures/power_on_registers.txt`, is now the ground truth Phase 2 was
going to have to establish anyway.

Four values stand out. `TraceIntro` is 12288, exactly the 12 KiB buffer.
`PrimaryClockN`/`M` are 3 and 40, which bear directly on establishing the clock
rate rather than inheriting the BS05's assumed 40 MHz. `ConverterLo`/`Hi` power
up at 0.0758 and 0.9242, the latter outside the 0.88 upper bound upstream clamps
a BS05 to — the first concrete hint of BS05/BS10 divergence in the analog path.
And `TraceOption` is 70, not zero; it had been an explicit open question, and
guessing would have got it wrong.

**Lesson.** The safety question was worth asking for its own sake, but it also
turned an assumption into a measurement and produced the single most useful
dataset in the project so far. "How would I know?" is cheap to ask and was
answered in ten minutes with a piece of hardware and a paperclip's worth of
effort.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit e852b0011c8d). Body unchanged.*
