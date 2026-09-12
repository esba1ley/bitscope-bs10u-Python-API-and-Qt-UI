# Decision Record

Newest first. Each entry: context, decision, consequences. Status is one of
`accepted`, `proposed`, `open`, `superseded`.

---

## D-0007 — Vendor `bitlib.h` and licence vendored into `reference/`
**Status:** accepted · 2026-09-12

**Context.** The 28-function vendor API is the clearest statement of what a
BS10U driver is expected to do. The scratchpad copy is session-local and the
upstream mirror is one person's GitHub repo that could disappear like the vendor
site did.

**Decision.** Vendor `bitlib.h` and a verbatim `BITSCOPE-LIBRARY-LICENCE-V1.1.txt`
into `reference/`.

**Consequences.** Licence V1.1 clause 2 requires the verbatim licence to travel
with any redistribution, which is satisfied. The header is read as documentation;
see D-0004 for why it is not an ABI target. Delete `reference/` if the repo is
ever relicensed in a way that conflicts.

---

## D-0006 — GitFlow, semantic versioning, seeded at 0.1.0
**Status:** accepted · 2026-09-12

`main` carries tagged releases only; `develop` is the trunk. Feature branches are
`ft/esbailey/<short-kebab>`. `bump2version` drives `vX.Y.Z`. Nothing is pushed to
a remote yet.

**Note for a future push:** this is consumer test-and-measurement equipment with
no export-controlled content. No ITAR/EAR concern applies to the driver itself.

---

## D-0005 — Hardware-in-the-loop tests are opt-in
**Status:** accepted · 2026-09-12

**Context.** Most of the risk in this project is in register semantics that can
only be confirmed against real hardware, but a suite that requires an instrument
is a suite nobody runs.

**Decision.** Two tiers under one pytest run: default tier uses a fake serial
transport that reproduces the echo contract; `-m hardware` selects tests needing a
BS10U on `/dev/cu.usbserial-*`.

**Consequences.** The transport seam must stay narrow enough to fake honestly — a
fake that does not echo would let a whole class of framing bugs through. The
internal waveform generator provides a known signal for calibration round trips
without external instruments.

---

## D-0004 — Reimplement the instrument API; do not clone the `BL_*` ABI
**Status:** accepted · 2026-09-12

**Context.** `bitlib.h` exposes 28 C functions with a stateful, single-device,
select-then-act shape (`BL_Select`, `BL_Range`, `BL_Trace`, `BL_Acquire`). An
ABI-compatible replacement would let the vendor's Pascal GUI apps link against it
— but those apps are i386/amd64 GTK2 Lazarus builds that will not run on the
target host anyway.

**Decision.** Treat `bitlib.h` as a specification of required capability, not as
an interface to match. Expose a Python API shaped for the actual use case:
request a trace by time window, voltage range and approximate sample count, and
receive numpy arrays in volts and seconds.

**Consequences.** No binary compatibility with vendor software, which is worth
nothing on arm64. A C shared library exporting `BL_*` remains possible later if a
concrete consumer appears; sequencing it after the Python core is proven keeps the
protocol risk in one place. Revisit only on evidence of a real caller.

---

## D-0003 — Python 3.12, pytest, ruff, Sphinx/numpydoc
**Status:** accepted · 2026-09-12

**Context.** Three candidates were weighed: pure Python, C++/Meson/GTest, and a
Python core with a C ABI shim added later.

**Decision.** Python 3.12 (currently in security-patch phase), tested against 3.11
and 3.13. Runtime dependency is `pyserial`; `numpy` for sample handling, `scipy`
only for calibration fitting.

**Rationale.** The protocol is ASCII over a serial port — nothing here needs a
systems language. The best reference implementation is already pure-Python
asyncio. Traces land directly in the SciPy/Matplotlib environment where they will
actually be used. And a pure-Python driver has no binary artifact, so the
architecture problem that killed the vendor library cannot recur.

**Consequences.** Sustained 40 MSa/s streaming is not a Python strength; the
12 KiB capture buffer means normal triggered operation is bounded-burst, so this
only bites in `STREAM` mode. Defer until measured.

---

## D-0002 — Clean-room implementation of the VM protocol
**Status:** accepted · 2026-09-12

**Context.** Reaching the vendor library's functionality has two routes: obtain
and port the Free Pascal source, or implement the documented protocol directly.

**Decision.** Implement the protocol. Pursue the source request to Bruce Tulloch
in parallel, but do not block on it.

**Rationale.** The protocol is published, partially reimplemented twice already
(`scopething` in Python, `rveen/bitscope` in Go), and sigrok characterises the
product range as "very open with all protocol information and hardware schematics
freely available." The source request depends on one unreachable person and a
possibly-deregistered Australian company.

**Consequences.** Register semantics inherited from `scopething` were derived on a
BS05 and are provisional for the BS10 — every one needs bench confirmation. If the
Pascal source does arrive it becomes a cross-check on those semantics, not a
replacement for this work.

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

## Open questions

- **BS10 vs BS05 register divergence.** `scopething` is BS05-tested. Unknown which
  of the ~70 registers differ. Resolve on the bench; record findings here.
- **Analog calibration constants.** Whether per-unit gain/offset live in the
  device EEPROM (and at what addresses) or were held in host-side vendor config is
  unresolved. Affects whether absolute voltage accuracy is achievable without a
  reference source.
- **`STREAM` mode throughput ceiling in Python.** Unmeasured. May force a native
  inner loop for continuous capture; does not affect triggered capture.
- **Source release from Bruce Tulloch.** Outstanding. If granted, the tree is
  `metachip/master/src/Library`, Free Pascal, buildable by FPC 3.2.2+ for
  `aarch64-darwin`. Would become a cross-check, per D-0002.
