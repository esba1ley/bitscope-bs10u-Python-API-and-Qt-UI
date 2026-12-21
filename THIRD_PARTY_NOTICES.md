# Third-Party Notices

This project is a **permissive derivation** of prior open-source work on the
BitScope virtual-machine protocol, not a clean-room implementation — see
D-0002 in `.claude/decisions/`. Material derived from the projects below carries
the required notices here, and each derived module names its source in its
docstring.

## This project's licence

`bitscope` is licensed **MIT** (see `LICENSE`). That covers work original to this
project. It does not, and cannot, relicense the material below — each upstream
licence continues to govern the portions derived from it, and MIT is compatible
with carrying them.

Practically: `bitscope/registers.py` contains BSD-2-Clause material and says so
in its module docstring. Every other module is MIT throughout.

## Scope of derivation

| Upstream | What is derived | What is not |
|---|---|---|
| `jonathanhogg/scopething` | The VM register table (addresses, widths, fixed-point types) and the documented meaning of trace/buffer/dump mode enumerations, used as **data**. Since 2026-09-13 the addresses and widths are independently confirmed against the vendor's own documentation (`reference/bitscope-vm-docs/`), which agrees on all 70 registers the two have in common. The notice stands: the table was inherited, and confirmation afterwards does not change where it came from. | Transport, opcode encoder, capture sequencing and calibration are written for this project. Its asyncio control flow is deliberately not carried over (D-0008). |
| `rveen/bitscope` | Consulted to cross-check individual register encodings. | No code carried over at time of writing; the notice is retained because the project is used as a reference. |

The vendor header `reference/bitlib.h` is used as a **specification of intent**
only (D-0004). No BitScope Designs code is incorporated. Its licence travels with
it in `reference/BITSCOPE-LIBRARY-LICENCE-V1.1.txt`.

## Archived vendor documentation — CC BY-NC-ND 4.0

`reference/bitscope-vm-docs/` holds a verbatim archive of BitScope's own
Virtual Machine documentation, taken because the vendor's web presence went
dark after 2025-09.

> Copyright © 1999~2020 MetaChip Pty. Ltd. T/A BitScope Designs.
> Licensed **CC BY-NC-ND 4.0** —
> <https://creativecommons.org/licenses/by-nc-nd/4.0/>

**That directory is not under this project's MIT licence, and the difference
matters in two ways a reader should not have to discover for themselves:**

- **NonCommercial.** A commercial user of this repository may not redistribute
  that directory, though the driver itself remains MIT to them.
- **NoDerivatives.** The licence permits redistributing the *unmodified* work,
  which is what the archive is: the original bytes, byte-for-byte. The
  plain-text rendition beside it is a mechanical format conversion produced by
  a committed script, regenerable and diffable, not a rewrite.

This is **different terms from the rest of `reference/`.** The BitScope Library
Software Licence V1.1 covering `bitlib.h` is an Ms-PL reword that does permit
derivative works; it does not cover the documentation. The two are not
interchangeable.

Nothing in `bitscope/` is derived from that archive. It is consulted, and
`tests/test_registers_match_vendor_docs.py` checks our register table against
it, but no text is copied into the package.

---

## sigrok wiki photographs — CC BY-SA 3.0

Photographs by **Bert** (sigrok wiki user `Bert`), uploaded 2013-08-11 to the
[BitScope BS10](https://sigrok.org/wiki/BitScope_BS10) page and licensed
**Creative Commons Attribution-ShareAlike 3.0**
(<https://creativecommons.org/licenses/by-sa/3.0/>). Retrieved 2026-11-14.

| File here | Source |
|---|---|
| `reference/pcb_pics/BitScope_BS10_PCB_top.jpg` | [File:BitScope_BS10_PCB_top.jpg](https://sigrok.org/wiki/File:BitScope_BS10_PCB_top.jpg), original, unmodified |
| `reference/pcb_pics/BitScope_BS10_PCB_bottom.jpg` | [File:BitScope_BS10_PCB_bottom.jpg](https://sigrok.org/wiki/File:BitScope_BS10_PCB_bottom.jpg), original, unmodified |
| `docs/_static/BitScope_BS10_sigrok.png` | [File:BitScope_BS10.png](https://sigrok.org/wiki/File:BitScope_BS10.png), the wiki's own 799-pixel rendition |
| `docs/_static/BitScope_BS10_PCB_top_sigrok.jpg` | [File:BitScope_BS10_PCB_top.jpg](https://sigrok.org/wiki/File:BitScope_BS10_PCB_top.jpg), the wiki's own 800-pixel rendition |

**ShareAlike applies to these image files**, including the scaled
renditions: anyone redistributing them must keep them under CC BY-SA 3.0 with
this attribution. It does not extend to the documentation that displays them,
which stays MIT; an image shown unmodified alongside other material is not an
adaptation of it. Each figure caption carries the attribution as well.

The board photographed is Bert's unit, a Rev 2.1 board, not necessarily the
revision of the units on this bench.

---

## Distributor specification sheet — no licence stated

`reference/BS10_Specifications_PS4SV_datadynamics.html` is a copy of
<https://www.datadynamics.co.jp/Bitscope/images/BS10Specifications.htm>, saved
2026-11-14 (SHA-256
`ea6375776e7e43dc6e82e36f3f18ebcac56f63fd0af23c50c060f75d0f0131a2`). The page
states no licence; copyright remains with its owner, presumed to be Data
Dynamics or BitScope Designs. It is archived unmodified, for reference only,
because the vendor's own specification pages are offline. Nothing in `bitscope/`
is derived from it; figures taken from it are cited, not copied.

---

## jonathanhogg/scopething — BSD 2-Clause

<https://github.com/jonathanhogg/scopething>

```
Copyright (c) 2016, Jonathan Hogg
All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

---

## rveen/bitscope — ISC

<https://github.com/rveen/bitscope>

```
Copyright (c) 2014, Rolf Veen and contributors.

Permission to use, copy, modify, and/or distribute this software for any purpose 
with or without fee is hereby granted, provided that the above copyright notice 
and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH 
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT,
OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, 
DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS 
ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

--
Note: This license is is functionally equivalent to the Simplified BSD License. 
      See http://en.wikipedia.org/wiki/ISC_license.
```
