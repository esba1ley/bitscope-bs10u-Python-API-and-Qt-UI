# Issues

The repository has no remote, so issues are numbered here (D-0027). Branches
and commits cite them as `ft/esbailey/issue-N-<desc>` and `[#N]`. Each issue
points at its PLAN phase rather than restating it; close an issue by marking it
and naming the merge commit.

| # | Title | Phase | State |
|---|---|---|---|
| 1 | Per-unit calibration keyed by FTDI serial | 8 | open |
| 2 | Logic capture, UART decode and VCD export | 9 | open |
| 3 | GPI/GPO and pin-map investigation | 10 | open |
| 4 | Two-unit shared-trigger capture | 11 | open |

## 1 — Per-unit calibration keyed by FTDI serial

A second BS10U reports the same revision as the first and would inherit its
`MEASURED` constants. Scope, exit criteria and the arrival checklist:
PLAN.md, Phase 8. Decision: D-0029. Blocks using the second unit.

## 2 — Logic capture, UART decode and VCD export

PLAN.md, Phase 9. Decisions: D-0027, D-0028. Needs the Arduino Uno on the
bench.

## 3 — GPI/GPO and pin-map investigation

PLAN.md, Phase 10. Depends on 2 for observing pins.

## 4 — Two-unit shared-trigger capture

PLAN.md, Phase 11. Decision: D-0026. Depends on 1, on 2's logic trigger, and on
the second unit being calibrated.
