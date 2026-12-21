---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Phase 2: identification and per-model constants

`bitscope/models.py` replaces upstream's fused identify-and-configure block with
a model table where every constant carries its provenance. The distinction that
matters is between *measured on this unit* and *inherited from a BS05*:
`DeviceModel.require()` refuses to hand out anything untrusted, so an unverified
number cannot silently reach a calculation. Nine of twenty-one constants are
marked untrustworthy, which is the honest count.

The design fixes the specific failure this project began with. `scopething`
welds constants to identification — `if revision == 'BS000501'` ... `else:
raise` — so an unrecognised BitScope is not merely under-configured but
unusable. Here `identify()` always returns a model; an unknown revision yields
one where everything is `UNKNOWN`. The device stays usable at the register
level.

**The register table survived contact with silicon.** All 41 allowlisted
capture-path registers proved full-width read/write at exactly the addresses and
widths inherited from the BS05 — written with `0x55..` and `0xAA..`, read back,
restored. Nothing masked, nothing read-only. That retires the addressing half of
the divergence question; what remains is semantic, and needs capture.

**A structural finding fell out of the survey.** There is no source-select and
no range-select register anywhere in the map. Combined with this model having no
BNC and no attenuator, that is strong evidence bitlib's `BL_SOURCE` set and its
four POD ranges are host-side abstractions over `ConverterLo`/`ConverterHi`
rather than hardware settings — which also explains why upstream models the
analog path as a continuous converter window and never mentions ranges at all.
Two apparently contradictory views of the hardware turn out to be a library
abstraction and the thing it abstracts.

**One exit criterion was deliberately not met.** The EEPROM sweep was dropped
(D-0012) and the `w` opcode guarded instead. It is the only irreversible
operation in the phase, no specification for it survives, and it is not on the
critical path. Recording it as unmet rather than quietly dropping it is the
point; `eeprom_contents` stays `UNKNOWN` in the table with the reason attached.

**Two planned items moved rather than completed.** Source and range probing is
not answerable at register level, per the finding above. The primary clock rate
stays inherited: `PrimaryClockN` and `PrimaryClockM` are measured (3 and 40),
but the oscillator input frequency is not, so the rate cannot yet be derived and
needs a known-frequency signal in Phase 3.

**A repeat offence.** The first attempt at the transport guard used a multi-step
patch script that asserted late and wrote once at the end — so a failed anchor
discarded every earlier edit. That is C-6 exactly, already in this log. The
rewrite persists after each step and prints what it did. Compounding it, running
`ruff check --fix` between steps deleted the new import as unused, because the
code using it did not exist yet.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 688fc882bd57). Body unchanged.*
