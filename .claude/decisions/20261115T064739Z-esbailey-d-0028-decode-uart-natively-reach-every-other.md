---
date: 2026-11-14
author: esbailey
supersedes: []
superseded_by: []
---

## D-0028 — Decode UART natively; reach every other protocol through VCD

**Status:** Accepted · 2026-11-14

**Context:** Logic capture is being brought up, and the bench owner wants
serial messages decoded. sigrok's `libsigrokdecode` has over a hundred
decoders, but it and they are **GPL-3**; this package is MIT.

**Decision:** Write a UART decoder in `bitscope` from the protocol definition
alone --- sigrok's decoders are not consulted --- and add VCD export, so
PulseView and `sigrok-cli` can decode anything else **as separate programs**.

**Consequences:** UART decoding is available from Python and testable against
an Arduino sending known bytes; every other protocol costs one file export.
Importing `libsigrokdecode`, or adapting any decoder from it, is ruled out: it
would bring GPL terms into the package. A native decoder for a second protocol
is a new decision, not an extension of this one. Rejected: export only (no
decoding from a REPL or a test); native UART, I²C and SPI at once (three
decoders before one has met the bench).

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 477f6d08563b). Body unchanged.*
