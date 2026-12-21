---
date: 2026-09-13
author: esbailey
corrects: []
---

### C-14 · Four Qt threading mistakes, none of which announced itself

Building the acquisition worker (M2) hit four bugs of one family: code that
looks right, runs, and is wrong about *which thread* does the work. Recorded
together because the lesson is shared --- in Qt, thread affinity is invisible at
the call site, so it has to be asserted rather than assumed.

**1. `QMetaObject.invokeMethod` failed silently.** Control was routed through
`invokeMethod(worker, "shutdown", QueuedConnection)`. The slot name is resolved
at run time; when resolution fails the call returns `False` and delivers
nothing. No exception, no warning. The symptom was three steps away: `shutdown`
never arrived, so the thread never quit, so `wait()` timed out, so `terminate()`
ran --- and the crash landed in an unrelated event loop. Replaced throughout
with signals, which are checked when the connection is made.

**2. A queued `quit()` deadlocked against `wait()`.** `worker.finished` was
connected to `thread.quit()`. The QThread *object* lives on the GUI thread, so
that connection is queued to the GUI thread --- which `shutdown()` was blocking
inside `thread.wait()`. The quit request could never be delivered. Diagnosed by
a minimal script outside pytest that printed `shutdown ok=False` five times in a
row. Now an explicit `Qt.ConnectionType.DirectConnection`, which is safe because
`QThread.quit()` is thread-safe.

**3. A pending `QTimer.singleShot` outlived its thread.** Free-running re-armed
with `QTimer.singleShot(0, ...)`. Such a timer is parented to nothing and lives
until it fires; one still pending when the thread exits gets destroyed later
from another thread, which Qt reports as *"QObject::killTimer: Timers cannot be
stopped from another thread"*. Replaced by timers the worker owns, created on
its own thread in `start()` and stopped in `shutdown()`.

**4. Emitting `finished` from `start()` crashed on the failure path.** When the
instrument could not be opened, `start()` emitted `failed` then `finished`.
`start()` runs from the thread's `started` signal, which fires *before* `exec()`
begins --- so this quit a loop that had not started and deleted the worker while
its own method was on the stack. Segfault, reproducible only when that one test
ran alone. Now deferred onto the worker's own timer.

**The test that was wrong about its own subject.** A test asserted that a
callback connected to `traceReady` would run on the GUI thread. It does not: Qt
chooses the connection type from the *receiver*, and a bare callable has no
receiver to place, so it is connected **directly** and runs on the emitting
thread. The test was rewritten to assert the real behaviour, and a companion
test covers the QObject case --- because `traceReady -> ScopeView.show_traces`
is safe precisely because the view is a QObject, and that is worth pinning down
rather than inheriting by luck.

**Lessons.**

- *Prefer the API that fails at connection time.* Signals are validated when
  connected; string-named slot invocation is validated never. The first bug
  cost the most and was the least visible.
- *Take the crash out of pytest.* A twenty-line script that started and stopped
  the controller five times turned an opaque segfault during teardown into
  `shutdown ok=False` printed five times --- which named the deadlock directly.
- *Run each test alone as well as together.* Two of these only manifested in
  isolation, because the file as a whole happened to keep an object alive. A
  loop running every test in its own process took seconds and found both.
- *Object lifetime is part of the contract.* A controller dropped while its
  QThread is alive takes the interpreter with it, and the crash lands in
  whichever test runs next. Ownership was given to a fixture; the first test to
  violate that rule was one this author wrote immediately after stating it.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 51e43fd064da). Body unchanged.*
