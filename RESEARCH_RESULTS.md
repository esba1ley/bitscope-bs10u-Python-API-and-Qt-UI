# BitScope BS10U — Salvage Research Results

**Date of investigation:** 2026-09-10/11
**Question:** BitScope Designs' web presence is dead. Can a BS10U Pocket Analyzer be
driven from an arm64 (Apple Silicon) host, and if not, what would it take?

**Conclusion:** Yes, but not by porting the vendor library. There is no USB driver
to port — the device is a plain FTDI serial port — and the vendor library is a
32-bit closed binary that cannot run on Apple Silicon under any compatibility
layer. The productive path is a native implementation of the device's documented
ASCII "Virtual Machine" protocol.

---

## 1. Hardware findings

| Property | Value | Source |
|---|---|---|
| USB bridge | FTDI FT245RL, VID `0x0403` / PID `0x6001` | sigrok `lsusb` capture |
| USB manufacturer string | `METACHIP` | sigrok `lsusb` capture |
| USB product string | `BA10U BitScope Pocket Analyzer` | sigrok `lsusb` capture |
| MCU | Microchip dsPIC33FJ128GP804 | sigrok wiki |
| Endpoints | 2 × bulk, 64 B (EP1 IN, EP2 OUT) | sigrok `lsusb` capture |
| Channels | 8 logic + 2 analog | vendor spec |
| Max sample rate | 40 MSa/s | vendor spec |
| Capture buffer | 12 KiB shared | vendor spec |

**Consequence:** macOS has shipped an in-kernel FTDI VCP driver (`AppleUSBFTDI`)
since 10.9. The device enumerates as `/dev/cu.usbserial-<serial>` with no kext, no
DriverKit extension, and no vendor driver. Anything that can open a serial port
can drive this instrument. `libusb`/`libftdi` are an alternative but unnecessary.

Verify on the host:

```sh
ls /dev/cu.usbserial-*
system_profiler SPUSBDataType | grep -A8 -i bitscope
```

## 2. The vendor library (`bitlib` / `libBitLib`) is a dead end

The library packages survive on GitHub in
`codenio/python3-bindings-2.0-DC01L/src/`. Version 2.0.FE26B, dated 2015-06-23.
I downloaded and inspected them directly.

**Architectures ever shipped:** `i386`, `amd64`, `armhf`, `x86_64` (RPM), and an
i386 macOS framework. **No `aarch64`/`arm64` build has ever existed.**

```
$ file bitscope-library.framework/Versions/A/bitscope-library
Mach-O dynamically linked shared library i386

$ file usr/lib/libBitLib.so.2.0
ELF 32-bit LSB shared object, ARM, EABI5 version 1 (SYSV), stripped
```

Rosetta 2 does not execute 32-bit code, so the macOS framework is unusable on
Apple Silicon regardless of translation. It has in fact been unusable on *any*
Mac since macOS 10.15 Catalina dropped 32-bit support.

**Implementation language — this is the key discovery:**

```
$ strings -a libBitLib.so.2.0 | grep -i 'FPC .* for'
FPC 2.7.1 [2013/05/26] for arm - Linux

$ strings -a bitscope-library | grep -i 'FPC .* for'
FPC 2.6.2 [2013/02/03] for i386 - Darwin
```

`bitlib` is **Free Pascal**, not C. The published `bitlib.h` is only a C-callable
facade. The companion GUI apps (`bitscope-dso` et al.) depend on GTK2
(`libpango`, `libgdk-pixbuf`), so they are Lazarus builds.

This matters: modern FPC (3.2.2+) targets `aarch64-darwin` and `aarch64-linux`.
If the source were released, an arm64 rebuild is plausibly close to a straight
recompile.

**The author's build tree leaks through the Mach-O install name:**

```
$ otool -L bitscope-library
  /Users/bruce/Development/metachip/master/src/Library/build/bitscope-library-mac-32
```

So the source lives (or lived) at `metachip/master/src/Library` on Bruce
Tulloch's machine. That is the precise thing to ask for.

**API surface is small** — 28 exported functions, preserved in `reference/bitlib.h`:

```
BL_Acquire  BL_Close    BL_Count    BL_Coupling BL_Delay    BL_Enable
BL_Error    BL_Halt     BL_ID       BL_Index    BL_Initialize BL_Intro
BL_Log      BL_Mode     BL_Name     BL_Offset   BL_Open     BL_Range
BL_Rate     BL_Receive  BL_Select   BL_Send     BL_Size     BL_State
BL_Time     BL_Trace    BL_Trigger  BL_Version
```

### 2.1 Licensing — more permissive than expected

The bundled `LICENSE.txt` is the **BitScope Library Software Licence V1.1**
(MetaChip Pty Ltd, 2015-05-26). It is a reworded Microsoft Public Licence:

> Subject to the terms of this license you may use the Software for any purpose,
> or distribute the Software or derivative works in any form.

and it governs the Software "whether in object or source form". Conditions are
attribution, verbatim licence inclusion, marking modified files, copyleft-on-
derivatives, and the usual warranty/liability disclaimers.

Two consequences:

1. The existing binary mirrors (`codenio`, `pbek`) are legitimate redistribution.
2. **Releasing the source requires no relicensing.** The licence the author
   already wrote permits source distribution and derivative works. The ask to him
   is purely "publish the tree", which removes the usual objection.

Verbatim copy preserved at `reference/BITSCOPE-LIBRARY-LICENCE-V1.1.txt`.

## 3. The protocol is open and already reimplemented

sigrok's own summary: BitScope's "product range is very open with all protocol
information and hardware schematics freely available." The device runs a small
ASCII-driven virtual machine over the serial link.

### 3.0 The vendor documented it, and that documentation is now archived here

`docs.bitscope.com` outlived the rest of BitScope's web presence, and was still
serving **"The BitScope Virtual Machine"** --- the vendor's own description of
the command set, the register map and the mode enumerations --- when this
project went looking. It is archived verbatim at
[`reference/bitscope-vm-docs/`](reference/bitscope-vm-docs/), with provenance,
checksum and retrieval date in the README beside it (D-0017).

That changes the standing of everything below. The opcode and register
summaries in this section were originally *derived from prior art* and marked
provisional; they have since been checked against the vendor's own statement,
and `tests/test_registers_match_vendor_docs.py` re-checks on every test run.
The result of that comparison lives in `.claude/ARCHITECTURE.md` under
"Register map" and is deliberately not repeated here.

Two caveats travel with the archive:

- It is **CC BY-NC-ND 4.0**, not this project's MIT. See
  `THIRD_PARTY_NOTICES.md` before copying anything out of it.
- Like `bitlib.h`, it is **family-wide** documentation rather than a BS10U
  datasheet, so per-model capability is still probed at run time (D-0004).

**Wire protocol characteristics** (originally derived from
`jonathanhogg/scopething`, since confirmed against the vendor archive above):

- Commands are ASCII opcodes written to the serial port.
- **The device echoes every byte it receives.** The client reads back exactly what
  it wrote to stay in sync; a mismatch is a framing error.
- Replies are `\r`-terminated ASCII.
- Reset is `!`, repeated until the read stream ends with `!`.

Opcode vocabulary observed:

| Opcode | Meaning |
|---|---|
| `!` | reset |
| `hh` | push hex byte into the data register |
| `@` | load address pointer from the data register |
| `s` | store data register at the address pointer |
| `p` | print (read) the byte at the address pointer |
| `n` | increment address pointer |
| `z` | clear/advance between register writes |
| `[` | set data register to zero |
| `?` | report firmware revision |
| `<` / `>` | capture / program "Spock" register bank |
| `U` | configure device hardware |
| `T` | streaming trace |
| `D` | triggered trace |
| `K` | terminate trace |
| `.` | stop command sequence |

Roughly 70 VM registers are mapped, covering trigger logic/mask/level, sample
clock divider and period, trace mode and pre/post-trigger counts, buffer and dump
modes, analog/digital/snoop channel enables, waveform generator level/offset/
ratio, three clock generators, EEPROM access, and PLL prescale/multiplier. The
vendor's own table --- addresses, widths and descriptions --- is in the archive;
`bitscope/registers.py` is the machine-readable copy this project uses.

### 3.1 Prior art

| Project | Language | Notes |
|---|---|---|
| [`jonathanhogg/scopething`](https://github.com/jonathanhogg/scopething) | Python (asyncio + pyserial) | **Best third-party reference**, and the source of this project's register table as data (D-0002). Full VM register map plus `VM registers.xlsx`. Written against a BS05; BS10 is the same BSNG VM family. Last touched 2021. Superseded as the *primary* reference by the vendor archive, §3.0. |
| [`rveen/bitscope`](https://github.com/rveen/bitscope) | Go, ISC-style | Explicitly targets BS10/BS05. Partial (6 commits, 2014), but an independent read of the same registers — useful as a cross-check. |
| [`kahache7/bitscope-micro-pulseview-proxy`](https://github.com/kahache7/bitscope-micro-pulseview-proxy) | Python | Bridges a BitScope into sigrok PulseView via an SCPI proxy. |
| [`codenio/python3-bindings-2.0-DC01L`](https://github.com/codenio/python3-bindings-2.0-DC01L) | C | Official `bitlibmodule.c` Python binding **source**, plus every `bitscope-library` binary package. |
| [`pbek/bitscope-mirror`](https://github.com/pbek/bitscope-mirror) | — | amd64 `.deb`s, Windows `.zip`s, mirrored docs. |
| [`Mi44Or30/BitScope-Micro-2026`](https://github.com/Mi44Or30/BitScope-Micro-2026) | — | Vendor apps repackaged with corrected dependency names for modern Debian. |

sigrok has a BS10 wiki page but the driver is **still only *planned*** — as of
March 2022 the protocol documentation had not been verified against firmware.

## 4. Vendor status and contact

- `www.bitscope.com` — TCP connect times out (AWS elastic IP `184.169.168.51`).
- `docs.bitscope.com` — **still serving** (separate object-store host).
- Domain `bitscope.com` — registered 1998-06-22, **renewed through 2027-06-21**,
  Network Solutions, AWS Route 53 nameservers. Not abandoned.
- **MX records still point at Google Workspace** (`aspmx.l.googlemail.com` et al.),
  so `bruce@bitscope.com` most likely still delivers even though the web tier is
  down.
- Last Wayback capture returning 200 for the site root: **2025-09-10**. The web
  server went dark some time after that.

**Author / rights holder:** Bruce Tulloch, co-founder, **MetaChip Pty Ltd**
(trading as BitScope Designs), NSW Australia. Currently Director of Intelligent
Systems at Mayman Aerospace and a senior technology advisor to JERA.

Contact routes, best first:

1. LinkedIn direct message — active professional presence, most likely read.
2. `bruce@bitscope.com` — live MX, zero cost to try.
3. `+61 2 9436 2955` — the old AU office line; already unanswered in the
   EEVblog "Is BitScope still with us?" thread (January 2022).
4. ASIC company register — check MetaChip Pty Ltd for deregistration status and
   current officeholders. If the company is deregistered the IP position gets
   murky, which argues for asking sooner rather than later.

**Suggested ask** (narrow, no relicensing required):

> Your macOS build of bitscope-library 2.0.FE26B records an install name of
> `/Users/bruce/Development/metachip/master/src/Library/build/bitscope-library-mac-32`
> and was built with FPC 2.6.2. Would you publish just that `src/Library` tree?
> Licence V1.1 already permits source distribution and derivative works, so
> nothing needs to change legally. Modern FPC targets aarch64-darwin and
> aarch64-linux, so I expect it is close to a recompile. I am happy to host it
> and to take over the download mirror.

## 5. Fallbacks that need no new code

- **Raspberry Pi on 32-bit Raspberry Pi OS** — the official `armhf` `.deb`s run
  unmodified. This was the vendor-supported configuration and is the fastest path
  to a working GUI. On 64-bit Pi OS, enable `armhf` multiarch.
- **x86 Linux VM with USB passthrough** (UTM/QEMU) running the `amd64` `.deb`s —
  keeps the OEM software; emulation is slow and it is a long-term dead end.
- **PulseView** via the SCPI proxy above, pending a real libsigrok driver.

## 6. Reproducing this investigation

```sh
# Vendor library packages (all architectures)
curl -sL -o bitlib-mac.tgz \
  https://raw.githubusercontent.com/codenio/python3-bindings-2.0-DC01L/master/src/bitscope-library_2.0.FE26B.app.tgz
tar xzf bitlib-mac.tgz
file bitscope-library.framework/Versions/A/bitscope-library   # -> i386
otool -L bitscope-library.framework/Versions/A/bitscope-library

curl -sL -o bitlib-armhf.deb \
  https://raw.githubusercontent.com/codenio/python3-bindings-2.0-DC01L/master/src/bitscope-library_2.0.FE26B_armhf.deb
ar x bitlib-armhf.deb && tar xf data.tar.gz
strings -a usr/lib/libBitLib.so.2.0 | grep -i 'FPC .* for'

# Domain / mail liveness
dig +short bitscope.com A MX
whois bitscope.com | grep -i 'expiry\|registrar'

# Archived vendor downloads
curl -s 'http://web.archive.org/cdx/search/cdx?url=bitscope.com/download/files/&matchType=prefix&fl=timestamp,original,mimetype&collapse=urlkey&filter=statuscode:200'
```

## 7. Sources

- **BitScope, "The BitScope Virtual Machine"**, <https://docs.bitscope.com/LYK5QKSL/>
  --- the vendor's own protocol documentation, archived at
  `reference/bitscope-vm-docs/` (retrieved 2026-09-13; CC BY-NC-ND 4.0)
- **BitScope, "BitScope Mini | BS10" product page** --- **the root vendor
  source for product claims** (bench owner, 2026-11-14),
  <https://web.archive.org/web/20250201190608/https://www.bitscope.com/product/BS10/>,
  © BitScope Designs; cited, not archived. It names the product **"BitScope
  Mini Model 10"**, which settles the BS10 / "BitScope Mini" / `VM10` naming.
  Claims used elsewhere:
  - 100 MHz analog bandwidth; 40 MSps logic capture (25 ns); 2 analog and 8
    logic channels; analog shown "sampled at 20 MHz".
  - "level adjustable logic comparators for two of its eight logic channels"
    --- the D6/D7 thresholds.
  - "provides both 5V & 3.3V, I/O & clock signals"; "serial control of
    connected devices"; the "Smart Port Interface" --- consistent with GPO/GPI
    being a serial port (Phase 10).
  - A/D with a "3ns aperture"; "multi-range analog channels with adjustable
    input offsets"; waveform and clock generation simultaneously, up to 1024
    steps per period.

  Its "Specifications" sub-page (`?p=specs`) could not be retrieved on
  2026-11-14 (archive offline); retry before relying on the distributor's
  figures.
- **BitScope Pocket Analyzer pinout card** --- the printed card shipped with
  the unit (photographed by the bench owner 2026-12-19; © BitScope, kept
  locally and not reproduced). A vendor source. It gives the header's
  physical pin order, analog inputs "1M / 10pF, 50V max", logic inputs
  "100K / 20pF", "Do not exceed 12V on any logic pin", and "+3V3 50mA". Its
  20 pF disagrees with the distributor's 10 pF. Redrawn as
  `docs/wiring/header.svg`.
- **BitScope, "BitScope Circuit Design"**,
  <https://web.archive.org/web/20250113122132/http://bitscope.com/design/hardware/>
  --- schematics (`Bs11-1..5.PDF`) and walkthrough of **the original BitScope**
  (BS300 era: RS-232 serial link, discrete logic analyzer), by the page's own
  statement. Not the BS10U's circuit, which is a dsPIC33 with an FT245RL and an
  ADC1173 (`.claude/ARCHITECTURE.md`, "The board"); family lineage only. Cited,
  not archived. The POD-interface sub-page (`?p=pod`) failed to load
  2026-11-14.
- **Data Dynamics (Japan), "BS10 Specifications (PS4SV)"**,
  <https://www.datadynamics.co.jp/Bitscope/images/BS10Specifications.htm> ---
  a distributor's page, itself saved from a published Google Sheet; undated.
  Archived at `reference/BS10_Specifications_PS4SV_datadynamics.html`
  (retrieved 2026-11-14; SHA-256 `ea637577…0131a2`; no licence stated). A
  secondary source: its figures are `DOCUMENTED`, and the ones used are in
  `.claude/ARCHITECTURE.md` under "Electrical ratings, documented".
- sigrok — [BitScope BS10](https://sigrok.org/wiki/BitScope_BS10),
  [BS10/Info (USB descriptors)](https://www.sigrok.org/wiki/BitScope_BS10/Info)
- [jonathanhogg/scopething](https://github.com/jonathanhogg/scopething)
- [rveen/bitscope](https://github.com/rveen/bitscope)
- [codenio/python3-bindings-2.0-DC01L](https://github.com/codenio/python3-bindings-2.0-DC01L)
- [pbek/bitscope-mirror](https://github.com/pbek/bitscope-mirror)
- [Mi44Or30/BitScope-Micro-2026](https://github.com/Mi44Or30/BitScope-Micro-2026)
- [kahache7/bitscope-micro-pulseview-proxy](https://github.com/kahache7/bitscope-micro-pulseview-proxy)
- [Bruce Tulloch — BitScope Designs](https://www.bitscope.com/bruce/) (archived)
- [EEVblog — Is BitScope still with us?](https://www.eevblog.com/forum/testgear/is-bitscope-still-with-us/)
- Internet Archive Wayback Machine CDX API, for `bitscope.com`, `my.bitscope.com`,
  `support.bitscope.com`, `docs.bitscope.com`
