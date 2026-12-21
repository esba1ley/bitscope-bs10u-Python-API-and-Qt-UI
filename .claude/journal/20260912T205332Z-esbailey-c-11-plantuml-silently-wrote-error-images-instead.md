---
date: 2026-09-12
author: esbailey
corrects: []
---

### C-11 · PlantUML silently wrote error images instead of diagrams

**Symptom.** `plantuml -tsvg` exited with a Graphviz stack trace but still
produced a plausible-looking `.svg` of reasonable size.

**Cause.** The `dot` on `PATH` came from the miniforge environment
(Graphviz 13.1.2); PlantUML rejects it -- *"dot generates unreadable SVG file"* --
and falls back to writing the exception text into the output file. MacPorts'
`dot` (12.2.1) works. Exactly the shadowed-toolchain failure mode as the
LaTeX/MacPorts rule, and equally quiet.

**Lesson.** Pin the binary rather than trusting `PATH`, and make the build
*verify its own output*: `docs/uml/Makefile` greps each rendered file for
`data-diagram-type=` so a broken diagram fails the build instead of being
committed. Note also that `plantuml -testdot` ignores `-graphvizdot` and
resolves from `PATH`, so the check needs `GRAPHVIZ_DOT` exported or it will
cheerfully test the wrong binary.

**Related.** PlantUML reads `\r` in a label as a right-aligned line break, so
byte strings containing carriage returns were silently split across lines. All
diagrams now write a literal carriage return as `<CR>`.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 71a096e2583c). Body unchanged.*
