---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Phase 0: bench contact

First contact with real hardware. Both spikes are strictly read-only; no register
was written and no EEPROM touched.

**Result: passed on the first run.** The device reports **`BS001003`** — format is
`BS` + 4-digit model + 2-digit revision, so model 0010 revision 03. Upstream
`scopething` recognises only `BS000501` and raises on anything else, so it would
have refused this device outright.

Four assumptions became facts (details in `.claude/ARCHITECTURE.md`): reply
framing is `\r<payload>\r`; `<addr>@p` / `np` addressing matches upstream's
encoding; multi-byte registers are little-endian; and post-reset the device idles
at `ClockTicks` = 20, `ClockScale` = 1 — 2 MSa/s against a 40 MHz primary clock.

The framing discovery was retroactively explanatory. Upstream reads two replies
and uses index 1, which had looked like an unexplained magic number. It is not:
the first field is always empty, because every reply is `\r`-preceded.

**Scope note.** The register probe went beyond Phase 0 as written. It was
read-only and it validates the one assumption all of Phase 1 rests on, but it was
an in-flight judgement call rather than something the plan authorised.

### Commits

`712c064` Phase 0 spikes, transcripts and findings · `3b2de2d` follow-up for two
doc patches that silently failed

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 6fe2bbad0e03). Body unchanged.*
