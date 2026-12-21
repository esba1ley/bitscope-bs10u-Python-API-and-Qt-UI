---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Salvage investigation

**Starting question.** "BitScope appears to have gone out of business. Find the
source to the USB driver library so I can recompile it for arm64."

**Where it landed.** The premise did not survive contact with the evidence. There
is no USB driver: the BS10U is an FTDI FT245RL and macOS's in-kernel
`AppleUSBFTDI` already presents it as `/dev/cu.usbserial-*`. The vendor library is
a userspace wrapper, written in Free Pascal, shipped only as 32-bit i386 on macOS
— unusable on Apple Silicon under any compatibility layer, and unusable on *any*
Mac since Catalina. "Recompile for arm64" was the wrong goal; the right one is a
native implementation of the device's published ASCII protocol.

### Methods that paid off

- **Wayback CDX API, not the Wayback UI.** Querying
  `web.archive.org/cdx/search/cdx` with `matchType=prefix` and MIME filters
  enumerates a dead site's *assets* — `.deb`, `.rpm`, `.tgz`, PDFs — rather than
  just rendering pages. This is how the vendor download inventory was
  reconstructed, and how it was established that the library packages themselves
  were never archived.
- **Separating DNS from HTTP liveness.** `bitscope.com` fails to connect over
  HTTP, which reads like a dead company. But `whois` shows the domain renewed
  through 2027-06-21 and `dig MX` shows live Google Workspace records. The web
  tier is down; the mail is not. That distinction produced the single best contact
  route.
- **Binary forensics on the shipped artifacts.** Three commands did most of the
  work: `file` and `lipo -archs` established i386-only; `strings | grep 'FPC'`
  revealed Free Pascal rather than C, which changes what a source release would
  even mean; and `otool -L` leaked the author's build path,
  `/Users/bruce/Development/metachip/master/src/Library/build/...`, naming the
  exact tree to ask for.
- **GitHub as an accidental archive.** The vendor's own download server is gone,
  but every `bitscope-library` package survives in a third party's Python-bindings
  repository. Mirrors of dead vendors tend to live in dependency repos, not in
  archives.
- **Cross-checking a mirror's integrity by hashing across packages.** `bitlib.h`
  from the macOS framework and from the armhf `.deb` — two independently built
  distributions — hash identically (`ad517a64…`). That corroborates the mirror
  internally. It does *not* authenticate against BitScope, and nothing can: there
  is no vendor signature and the origin server is gone.

### Commits

`9f8b08a` scaffolding and research capture · `975fe81`, `c5417e9` corrections ·
`5be5a2a` decisions and plan · `e055dd5` vendor examples

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
