---
date: 2026-12-21
author: esbailey
corrects: []
---

## 2026-12-21 — Documentation on GitHub Pages

The repository is public, but nothing published its documentation. The bench
owner chose to publish from `main`, so the site tracks releases (D-0037).

`.github/workflows/docs.yml` builds strictly (`-n -W --keep-going`) and
deploys with GitHub's Pages actions. It calls `sphinx-build` directly: the
make target re-renders the UML with PlantUML and a macOS-pinned Graphviz,
and the SVGs are committed.

**Checked before any push.** I simulated the job locally:
- an export of only the committed files (`git archive`);
- a fresh virtual environment with `PYTHONPATH` unset;
- `pip install ".[dev,gui]"`;
- the workflow's exact build command.

It built clean. Not checkable here: whether the five Linux libraries the
workflow installs for PySide6 are the right set. A wrong set fails the build
before anything is published.

A test pins the workflow to `main` and to the strict flags.

Pages was enabled with `gh api` (source: GitHub Actions). **Released v1.0.1
as the session's final step**, to carry the workflow onto `main`: patch bump on
`develop`, `--no-ff` merge into `main`, annotated tag `v1.0.1`.

---

*Migrated 2026-12-21 from .claude/JOURNAL.md (introduced in commit 4d937d499b60). Body unchanged.*
