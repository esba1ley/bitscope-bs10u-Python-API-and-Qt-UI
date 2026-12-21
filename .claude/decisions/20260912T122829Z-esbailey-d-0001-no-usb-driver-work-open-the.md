---
date: 2026-09-12
author: esbailey
supersedes: []
superseded_by: []
---

## D-0001 — No USB driver work; open the serial port
**Status:** accepted · 2026-09-12 · evidence in `RESEARCH_RESULTS.md` §1

**Context.** The original framing was "recompile the USB driver for arm64."

**Decision.** There is nothing to recompile. The BS10U is an FTDI FT245RL
(`0403:6001`) behind which sits a dsPIC33 speaking ASCII. macOS's in-kernel
`AppleUSBFTDI` already provides `/dev/cu.usbserial-<serial>`.

**Consequences.** No kext, no DriverKit extension, no code signing, no libusb or
libftdi dependency, no root privileges. Use `/dev/cu.*` and not `/dev/tty.*` —
the latter blocks on open waiting for carrier detect.

**Superseded framing.** "Port `bitlib` to arm64" is not viable independently of
this: the only macOS build is 32-bit i386 Mach-O, which Rosetta 2 cannot execute,
and no aarch64 build was ever produced.

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 9f8b08a550dc). Body unchanged.*
