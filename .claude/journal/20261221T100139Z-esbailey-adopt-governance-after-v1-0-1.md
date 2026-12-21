---
date: 2026-12-21
author: esbailey
corrects: []
---

# Phase 4, v1.0.0 and v1.0.1, then governance adopted

This session's earlier work was recorded at the time, in the legacy journal,
and is now in these migrated entries; each lists its own changes and checks:

- `20261220T065345Z-esbailey-bench-wiring-diagrams-and-capture-figures`,
  `20261220T071229Z-esbailey-vcd-export`,
  `20261220T074542Z-esbailey-sigrok-reads-the-vcd-files`,
  `20261220T084238Z-esbailey-mixed-analog-and-logic-capture` and
  `20261220T085823Z-esbailey-phase-9-closed`: the end of Phase 9.
- `20261220T180024Z-esbailey-capture-s-dual-channel-warm-up-fixed` and
  `20261221T073632Z-esbailey-the-warm-up-s-record-corrected-after`, with
  corrections C-47 and C-48.
- `20261221T085853Z-esbailey-phase-4-closed-against-a-meter`, with C-49:
  Phase 4 completed against a multimeter
  (`20261221T085853Z-esbailey-d-0036-anchor-the-voltage-scale-to-a`).
- `20261221T091101Z-esbailey-v1-0-0`: v1.0.0 released as `develop` stood,
  the GUI a preview (D-0009, amended in place before the split).
- `20261221T092028Z-esbailey-documentation-on-github-pages`: the docs
  published from `main`
  (`20261221T092028Z-esbailey-d-0037-publish-the-documentation-to-github-pages`),
  and v1.0.1 released to carry the workflow there.

After those, not yet recorded anywhere:

- **v1.0.1 went live.** `main`, `develop` and the tag were pushed; the docs
  workflow's first run built strictly and deployed, so the Linux Qt
  libraries guessed for PySide6 were right. GitHub warned that four of the
  actions target Node.js 20 and are being run on Node.js 24.
- **Governance adopted** (`/governance:init code`, then
  `/governance:split-legacy`). The bench owner chose three things the split's
  rules left open:
  - migrated filenames keep the D- and C-numbers in their slugs, so the ~500
    citations by number still resolve by search;
  - each correction (C-1 to C-49) became its own journal entry, and the
    preamble, "Corrections log" introduction, "Standing practices",
    "Resolved" and "Open questions" sections one entry each;
  - governance's convention replaces the project's amend-in-place one. A
    merged decision is now superseded, never edited; migrated entries keep
    the amendments they already had.

  The split commit (`03df0cd`) holds only the 129 entries, the READMEs and
  the two deletions. One supersession was explicit in the text and was
  recorded: D-0036 supersedes D-0021. One cross-entry "entry below" was
  resolved in its file's footer. A follow-up commit (`0d6eb42`) committed
  the rules and STATUS.md, rewrote CLAUDE.md's conventions to match, and
  repointed every path reference to the deleted files.

Changed (governance work, `0251038..fb5efb5`):
- `.claude/DECISIONS.md`, `.claude/JOURNAL.md` — deleted, split into
  40 files in `.claude/decisions/` and 89 in `.claude/journal/`.
- `.claude/decisions/README.md`, `.claude/journal/README.md`,
  `.claude/rules/governance.md`, `.claude/STATUS.md` — created by
  `/governance:init`.
- `.claude/CLAUDE.md` — imports `@STATUS.md`; the "One fact, one home"
  table, the corrections paragraph and "Finishing a phase" steps 4–5 follow
  governance.
- `.claude/ARCHITECTURE.md`, `.claude/PLAN.md`, `README.md`,
  `THIRD_PARTY_NOTICES.md`, `reference/README.md`, `docs/gui.rst`,
  `bitscope/capture.py`, `bitscope/generator.py`, `bitscope/registers.py`,
  `bitscope/transport.py` — references to the deleted files repointed to the
  directories, keeping D- and C-numbers.
- This entry, and `.claude/STATUS.md` rewritten.

Verified:
- Every non-blank, non-heading line of both legacy files at `HEAD` was found
  in some new file: 935 decision lines and 2538 journal lines, none missing.
- The suite passed on 3.11, 3.12 and 3.13 (1447 passed, 1 skipped) after the
  follow-up and again after the merge into `develop`; `ruff check` and
  `ruff format --check` clean; `make -C docs strict` clean.
- The live site returned HTTP 200 for its index, status, calibration and GUI
  API pages and a screenshot, and showed version 1.0.1.
- Not checked: the historical specs in `.claude/specs/` still name
  `DECISIONS.md` and `JOURNAL.md`; they were left as written.

Still open:
- Update the docs workflow's actions off Node.js 20; it reaches the site only
  in the next release. The bench owner's call when.
- Which v1.1 phase comes next (10, GPI/GPO; or 11, two-unit capture), and
  when to finish the GUI preview (Phase 7). The bench owner's call.
- Re-measuring Phase 3's analog results on CHA, an open item in Phase 6.
