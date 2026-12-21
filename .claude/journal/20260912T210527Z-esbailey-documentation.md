---
date: 2026-09-12
author: esbailey
corrects: []
---

## 2026-09-12 — Documentation

Sphinx with the ReadTheDocs theme, built from numpydoc docstrings via
`sphinx.ext.napoleon`. Guide pages (overview, hardware, protocol, architecture,
status) are reStructuredText; the API reference is autodoc against the package.
The UML set from `docs/uml/` is embedded in the architecture and protocol pages.

The build runs `-n -W` (nitpicky, warnings as errors) and is **warning-free**.
Getting there meant fixing causes rather than suppressing symptoms: autosummary
entries had to be named relative to `currentmodule`; napoleon's `Attributes`
handling had to move to `:ivar:` fields to stop colliding with autodoc's own
documentation of the same `NamedTuple` fields; and our own types are resolved
through `napoleon_type_aliases` so docstrings can say `Transport` and still
link. Only genuinely prose numpydoc types -- `mapping`, `callable`, `iterable`,
`sequence` -- are in `nitpick_ignore`, listed one by one rather than by regex,
so a real broken reference still fails the build.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 31e2931420d8). Body unchanged.*
