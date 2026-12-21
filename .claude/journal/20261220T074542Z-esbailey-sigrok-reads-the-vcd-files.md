---
date: 2026-12-19
author: esbailey
corrects: []
---

## 2026-12-19 — sigrok reads the VCD files

The bench owner built `sigrok-cli` and PulseView from source, at
`~/sr_macosx/bin`, because sigrok's macOS downloads crash here.

**`sigrok-cli` decodes exported captures.**
- A synthetic burst at the Uno's +2.1% baud decoded to all 79 bytes. It's
  now a test that runs when `SIGROK_CLI` is set.
- A real Uno burst decoded to its 64 bytes, plus the sketch's `DONE\r\n`,
  exactly as `decode_uart` sees it. The file is kept as evidence.
- **The docs' untried command was wrong.** sigrok prefixes the VCD scope to
  channel names, so the channel is `bitscope.uno_tx`, not `uno_tx`. The first
  run warned and decoded on a default channel by luck.

**The BitScope had to be power-cycled first.** It was found streaming `0xFF`
unprompted and ignoring the driver's reset, with no process holding its
port. A probe from sigrok's first run is the likely cause, but it is
unconfirmed. The docs advise importing files rather than scanning for
devices while a BitScope is attached.

**PulseView, the same day: criterion 2 met.** The bench owner imported the
evidence file into PulseView, started with `pulseview -D -c`, and added the
UART decoder on `bitscope.uno_tx` at 115200. It read 0x20 through 0x5F,
then `DONE`. Its `--help` shows it auto-scans for devices unless given `-D`,
which makes that scan the likely cause of the `0xFF` episode. The docs now
say to start it with `-D` while a BitScope is attached.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 073a2976b99c). Body unchanged.*
