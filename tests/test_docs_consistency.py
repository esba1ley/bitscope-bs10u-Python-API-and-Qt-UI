"""Guard the published docs against drifting from the project's actual state.

The Sphinx site is written by hand while ``.claude/PLAN.md`` is updated
commit-by-commit, so the two drift silently. They had: the landing page still
announced "Phase 1 of 5 --- analog capture is not built yet" three phases after
analog capture worked, and ``status.rst`` listed as open three questions that
had since been answered.

A reviewer will not catch that reliably. These checks will, because they fail.
"""

from __future__ import annotations

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLAN = ROOT / ".claude" / "PLAN.md"
STATUS = ROOT / "docs" / "status.rst"
DOCS = ROOT / "docs"

#: Words used in PLAN.md headings, mapped to the wording docs use.
STATES = ("complete", "partial", "in progress", "unscheduled")


def _state_from(text: str) -> str:
    """Reduce a status phrase to one of :data:`STATES`."""
    lowered = text.lower()
    # Order matters: "in progress" must be tested before "progress" appears in
    # any longer prose, and "partial" before "complete" for a phrase naming both.
    for state in ("in progress", "partial", "complete"):
        if state in lowered:
            return state
    return "unscheduled"


def plan_phases() -> dict[int, tuple[str, str]]:
    """Return ``{number: (title, state)}`` from the plan, the source of truth."""
    phases = {}
    for line in PLAN.read_text().splitlines():
        match = re.match(r"^## Phase (\d+) — (.+)$", line)
        if not match:
            continue
        number, rest = int(match.group(1)), match.group(2)
        title = re.split(r"\s+[✅◑]", rest)[0].strip()
        phases[number] = (title, _state_from(rest))
    return phases


def docs_phases() -> dict[int, tuple[str, str]]:
    """Return ``{number: (title, state)}`` from the published status page."""
    text = STATUS.read_text()
    table = text[text.index(".. list-table::") :]
    rows = re.findall(r"\* - (\d+)\n     - (.+?)\n     - (.+?)(?=\n   \* -|\n\n)", table, re.S)
    return {int(number): (title.strip(), _state_from(state)) for number, title, state in rows}


def test_the_plan_declares_at_least_one_phase():
    """A parser returning nothing would make every other check vacuous."""
    assert len(plan_phases()) >= 5


def test_the_docs_list_every_phase_the_plan_does():
    missing = sorted(set(plan_phases()) - set(docs_phases()))
    assert not missing, (
        f"phases {missing} are in .claude/PLAN.md but not in docs/status.rst; "
        "the published status page is behind the plan"
    )


def test_the_docs_invent_no_phases():
    extra = sorted(set(docs_phases()) - set(plan_phases()))
    assert not extra, f"phases {extra} are in docs/status.rst but not in the plan"


@pytest.mark.parametrize("number", sorted(plan_phases()))
def test_phase_state_agrees_between_plan_and_docs(number):
    plan_title, plan_state = plan_phases()[number]
    docs_title, docs_state = docs_phases()[number]
    assert docs_state == plan_state, (
        f"Phase {number} ({plan_title!r}) is {plan_state!r} in .claude/PLAN.md "
        f"but reads as {docs_state!r} in docs/status.rst ({docs_title!r})"
    )


def test_the_docs_quote_no_exact_test_counts():
    """A number that changes every commit should not be written into prose.

    Removing the class of staleness beats policing it. Counts belong in the
    journal, which is explicitly a historical record, not in pages claiming to
    describe the project now.
    """
    offenders = []
    for page in sorted(DOCS.glob("*.rst")):
        for match in re.finditer(
            r"\b\d{2,}\s+(?:protocol|hardware|unit|GUI)\s+tests\b", page.read_text()
        ):
            offenders.append(f"{page.relative_to(ROOT)}: {match.group(0)!r}")
    assert not offenders, (
        "exact test counts go stale within a commit; describe coverage instead:\n  "
        + "\n  ".join(offenders)
    )


def test_no_page_claims_unbuilt_features_that_now_exist():
    """Catches the specific failure that prompted these checks."""
    stale = [
        "analog capture is not built",
        "Phase 1 of 5",
        "Phase 5 of 5",
        "The persistence display follows",
    ]
    offenders = [
        f"{page.relative_to(ROOT)}: {phrase!r}"
        for page in sorted(DOCS.glob("*.rst"))
        for phrase in stale
        if phrase.lower() in page.read_text().lower()
    ]
    assert not offenders, "stale status claims:\n  " + "\n  ".join(offenders)
