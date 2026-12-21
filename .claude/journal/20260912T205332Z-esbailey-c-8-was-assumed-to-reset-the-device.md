---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-8 · `!` was assumed to reset the device state

**Symptom.** A hardware test wrote `ClockTicks = 4321`, issued `!`, and expected
to read back the idle value of 20. It read 4321.

**Cause.** The name. `!` resynchronises the *command interpreter and framing*;
it does not touch the register file. Ruled out a timing artefact explicitly --
the written value survives `!`, a one-second settle, and a second `!`.

**Lesson.** This is the C-2 pattern once more: a plausible reading of a name
taken for a property of the hardware. Registers now have to be written to a
known state explicitly, which the hardware fixture does via `IDLE_STATE`. Note
that `TraceOption`'s power-on value was never measured, so it is deliberately
absent from that table rather than assumed to be zero. **Whether a USB power
cycle restores defaults remains untested.**

Two tests in the same batch were also written so they could not pass -- one
consumed a retained buffer and then asserted the echo would still match, the
other reached into `Transport._buffer` instead of demonstrating the behaviour
through the public interface. Both were rewritten to assert observable effects.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 71a096e2583c). Body unchanged.*
