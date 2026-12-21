---
date: 2026-09-13
author: esbailey
supersedes: []
superseded_by: []
---

## D-0016 — GUI control travels by signal, never by named-slot invocation
**Status:** accepted · 2026-09-13

**Context.** The GUI thread has to ask the worker thread to do things:
reconfigure, capture, run, stop, shut down. Qt offers two ways to cross that
boundary --- `QMetaObject.invokeMethod` with the slot's name, or a signal
connected to the slot.

**Decision.** Signals, exclusively.
`AcquisitionController` declares one private signal per control path and
connects each to the worker's slot in its constructor.

**Why.** `invokeMethod` resolves the slot by name at run time. When it fails ---
a rename, an argument type it cannot marshal --- it returns `False` and delivers
nothing, raising nothing. That happened here: `shutdown` was never delivered,
the thread never quit, `wait()` timed out, `terminate()` followed, and the
observable symptom was a segfault in an unrelated event loop. A signal
connection is validated where it is written.

**Consequences.**

- `AcquisitionController` is a `QObject` rather than a dataclass, since only a
  QObject can declare signals. It also parents the `QThread`, so the thread
  cannot be collected while the worker still has affinity to it.
- One connection is deliberately **direct**: `worker.finished -> thread.quit()`.
  The QThread object lives on the GUI thread, so a queued connection would post
  `quit()` to a loop that `shutdown()` is blocking inside. `QThread.quit()` is
  thread-safe, so a direct call from the worker is correct.
- Timers are owned by the worker and created on its thread, not
  `QTimer.singleShot`, so that none is left pending when the thread exits.

See `JOURNAL.md` C-14.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 51e43fd064da). Body unchanged.*
