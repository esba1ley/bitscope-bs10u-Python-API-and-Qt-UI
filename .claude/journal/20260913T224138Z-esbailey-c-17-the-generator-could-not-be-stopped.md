---
date: 2026-09-13
author: esbailey
corrects: []
---

### C-17 · The generator could not be stopped, and nothing had ever checked

**Symptom.** Reported from the bench: the application opened showing
"Output off" and a shape control reading "Sine", and on pressing Run displayed
a triangle wave --- the shape commanded in a *previous* session.

**Two faults, one hiding the other.**

*The GUI assumed a state it had not written.* Register state is volatile RAM
that survives a host disconnect; only a USB power cycle clears it. So whatever
the generator was last told to do, it keeps doing, across sessions. The panel
came up with its own defaults and never imposed them. This is the rule the
project already knew --- `!` resynchronises framing and does not clear
registers (C-8), so a known state must be *written*, never inferred --- applied
everywhere except here.

*And `stop_waveform` did not stop anything.* Fixing the first fault exposed it:
imposing "off" on open changed nothing at all. Measured directly:

```
after generate(1000)                3.298 V p-p
after stop_generator()              3.297 V p-p
after stop_waveform()               3.298 V p-p
```

`start_waveform` does two things: programs the clock generator (`Cmd = 2`, then
`Z`) and enables the output (`KitchenSinkB`, then `U`). `stop_waveform` undid
only the second. The clock generator kept clocking the buffer out to the pin at
full amplitude. `Cmd = 2` runs it; every other command vector tried --- 0, 1,
3, 4, 5 --- halts it. `Cmd = 0` is now written for symmetry with the staging
writes in `start_waveform`.

**Why the suite never noticed.** `test_closing_stops_the_generator` asserted
`not instrument.generator_running` --- the driver's own bookkeeping flag, set
by the very call under test. It could not have failed. Every other generator
test ran with the output *on* and checked that a signal was present; none ever
checked that one went away. The instrument was left driving a pin after every
single hardware run, for weeks, and the tests reported success throughout.

**A test had been depending on the bug.**
`test_the_converter_clamp_is_where_it_was_measured` passed `awg_running=True`
without ever starting a generator, and worked because whichever test ran before
it had left one running. With the fix in place it measured noise --- spans of
16 and 32 counts against a 2 % tolerance --- and failed. It now takes the
`loopback` fixture and brings its own signal. Worth noting the shape of this:
fixing a bug broke a test, and the test was wrong. An audit of every other
`awg_running=True` site found no others relying on a stray generator.

**Fix.** `stop_waveform` halts the clock generator as well as clearing the
enable, and the worker imposes its generator state when it opens. Three tests
now measure the pin rather than the flag: that stopping silences it, that the
generator still restarts afterwards, and that closing leaves it silent as seen
from a *new* session.

**Lessons.**

- *A test that asserts a flag set by the code under test asserts nothing.*
  `generator_running` is written by `stop_generator`; checking it afterwards
  verifies an assignment, not an effect. The question was always "is the pin
  still driven", and only a capture can answer it.
- *Symmetry is worth checking explicitly.* `start_waveform` had four numbered
  steps and `stop_waveform` undid one of them. Nothing in the code made that
  asymmetry visible, and the docstring claimed the full job.
- *Hardware state outlives the process.* Anything this driver leaves set is
  still set for the next session, and for whatever the user plugs in next.
- *The bench keeps finding what the suite cannot.* C-16 was a control that
  could not be clicked; this one is an instrument that could not be switched
  off. Both were invisible to a green test run and obvious within seconds of
  someone using the thing.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit c73199ed771d). Body unchanged.*
