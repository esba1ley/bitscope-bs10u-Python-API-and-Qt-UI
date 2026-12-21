---
date: 2026-12-21
author: esbailey
supersedes: []
superseded_by: []
---

## D-0037 — Publish the documentation to GitHub Pages from main

**Status:** Accepted · 2026-12-21

**Context:** The Sphinx documentation was built only locally, with
`make -C docs html`. The repository is public, and v1.0.0 is released.

**Decision:** A GitHub Actions workflow, `.github/workflows/docs.yml`, builds
the docs on every push to `main` and deploys them to GitHub Pages, at
<https://esba1ley.github.io/bitscope-bs10u-Python-API-and-Qt-UI/>. The bench owner chose `main` over `develop`, so the site matches the
latest release and changes only when one is made.

The build is the strict one: `-n -W --keep-going`, as in
`make -C docs strict`. It calls `sphinx-build` directly against the
committed UML SVGs, rather than make, whose `uml` target needs PlantUML and a
macOS-pinned Graphviz.

**Consequences:**
- Docs written for unreleased work are not published until the next
  release.
- Because releases are the only commits on `main`, the workflow itself first
  reached `main` in a patch release (v1.0.1).
- A docs build that fails strictly blocks the publish rather than shipping
  broken pages.
- Pages must be enabled once in the repository settings (Source: GitHub
  Actions).

---

*Migrated 2026-12-21 from .claude/DECISIONS.md (introduced in commit 4d937d499b60). Body unchanged.*
