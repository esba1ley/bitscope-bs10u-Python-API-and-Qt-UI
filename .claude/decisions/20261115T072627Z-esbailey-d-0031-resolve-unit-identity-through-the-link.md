---
date: 2026-11-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0031 — Resolve unit identity through the link; cache the model on the VM

**Status:** Accepted · 2026-11-14

**Context:** `capture()` and `start_waveform()` read constants through
`vm.model()` on every call (`capture.py:647`, `generator.py:185`), bypassing
`Scope`. Per-unit constants resolved in `Scope` alone would leave the clock
wrong on exactly the paths that use it.

**Decision:** The FTDI serial travels with the link: `SerialLink`,
`Transport`, and `FakeLink`/`RecordingLink` all expose `serial_number`.
`VirtualMachine.model()` resolves revision, serial and units file once and
caches the result; `model(refresh=True)` re-identifies. Discovery excludes
FTDI devices whose manufacturer string is present and not `METACHIP`, and more
than one BitScope with no port or serial named raises `AmbiguousDeviceError`.

**Consequences:** `capture.py` and `generator.py` need no change, and each
capture saves a `?` round trip. An edit to the units file is not seen until
the device is reopened or refreshed. ~~Every scripted test that encodes one `?`
per `model()` call changes.~~ *(Corrected below.)* Rejected: passing constants
explicitly into `capture()` and `start_waveform()` (widens two public
signatures to fix a lookup); resolving in `Scope` only (leaves the clock
wrong).

**Amendment (2026-11-15), as implemented.**

- **No scripted test changed.** Every scripted exchange encodes at most one
  `?`, and the first `model()` call still sends it; the ~35 the plan counted
  were literals in `test_transport.py`, not repeated identifications.
- **`Scope(port, serial=...)` is a `ValueError`**, as is `serial` with `vm`.
  Choosing a unit two ways either ignores one or contradicts it; refusing is
  the same reasoning as refusing to guess between two units.
  `AmbiguousDeviceError` subclasses `NoDeviceError`, so existing handlers,
  the GUI worker's included, still catch it.
- **`SerialLink` looks the serial up before opening the port**, best-effort
  and matching device nodes by `os.path.realpath`. Looking it up after the
  open leaked an open port when enumeration raised, which pyserial does on
  Linux when a sysfs attribute vanishes mid-scan; a failed lookup now yields
  `None`, never a failed open.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 66cf7aa9c916). Body unchanged.*
