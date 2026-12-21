# Issues

The repository has no remote, so issues are numbered here (D-0027). Branches
and commits cite them as `ft/esbailey/issue-N-<desc>` and `[#N]`. Each issue
points at its PLAN phase rather than restating it; close an issue by marking it
and naming the merge commit.

| # | Title | Phase | State |
|---|---|---|---|
| 1 | Per-unit calibration keyed by FTDI serial | 8 | closed 2026-11-22 |
| 2 | Logic capture, UART decode and VCD export | 9 | closed 2026-12-20 |
| 3 | GPI/GPO and pin-map investigation | 10 | open |
| 4 | Two-unit shared-trigger capture | 11 | open |

## 1 — Per-unit calibration keyed by FTDI serial

A second BS10U reports the same revision as the first and would inherit its
`MEASURED` constants. Scope, exit criteria and the arrival checklist:
PLAN.md, Phase 8. Decision: D-0029. Blocks using the second unit.

**State, 2026-11-15:** code complete on `ft/esbailey/issue-1-per-unit-calibration`;
the reference-clock fixture on `ft/esbailey/issue-1-reference-clock-fixture`.
Neither is merged. Open until the bench session (PLAN, Phase 8 Outcome) and the
merge to `develop`.

**Closed 2026-11-22:** bench-verified on unit 1; the fixture branch merged into
`ft/esbailey/issue-1-per-unit-calibration`, and that branch merged into
`develop`.

## 2 — Logic capture, UART decode and VCD export

PLAN.md, Phase 9. Decisions: D-0027, D-0028. Needs the Arduino Uno on the
bench.

## 3 — GPI/GPO and pin-map investigation

PLAN.md, Phase 10. Depends on 2 for observing pins.

## 4 — Two-unit shared-trigger capture

PLAN.md, Phase 11. Decision: D-0026. Depends on 1, on 2's logic trigger, and on
the second unit being calibrated.
