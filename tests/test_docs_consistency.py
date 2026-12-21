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


# -- wiring diagrams ------------------------------------------------------------

WIRING = DOCS / "wiring"
HARDWARE_OPTIONS = (
    "--loopback-channel",
    "--both-grounded",
    "--logic-bench",
    "--uart-bench",
    "--mixed-bench",
)


def _benches():
    import importlib.util
    import sys

    if "benches" not in sys.modules:
        spec = importlib.util.spec_from_file_location("benches", WIRING / "benches.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["benches"] = module  # dataclasses look their module up by name
        spec.loader.exec_module(module)
    return sys.modules["benches"]


def test_the_hardware_options_are_the_ones_the_diagrams_cover():
    """A new wiring-dependent option needs a diagram; this list must grow with it."""
    conftest = (ROOT / "tests" / "conftest.py").read_text()
    registered = set(re.findall(r'addoption\(\s*"(--[a-z-]+)"', conftest))
    not_wiring = {"--port", "--serial", "--expect-absolute"}
    assert registered - not_wiring == set(HARDWARE_OPTIONS)


@pytest.mark.parametrize("option", HARDWARE_OPTIONS)
def test_every_hardware_option_has_a_wiring_diagram(option):
    pytest.importorskip("schemdraw")
    setups = _benches().SETUPS
    assert any(option in setup.needed_by for setup in setups.values()), option
    assert option in (DOCS / "bench.rst").read_text(), f"docs/bench.rst does not name {option}"


def test_every_setup_has_its_svg():
    pytest.importorskip("schemdraw")
    for name in ("header", *_benches().SETUPS):
        assert (WIRING / f"{name}.svg").is_file(), f"docs/wiring/{name}.svg missing"


def test_the_header_table_matches_the_card():
    pytest.importorskip("schemdraw")
    top, bottom = _benches().HEADER
    assert len(top) == len(bottom) == 13
    assert top[0] == "+5V USB"
    assert top[4:12] == ("D7", "D6", "D5", "D4", "D3", "D2", "D1", "D0")
    assert top[-1] == "GND"
    assert bottom[:4] == ("+3V3", "AGND", "AGND", "GPO")
    assert bottom[4:12] == ("GND",) * 8
    assert bottom[-1] == "GEN"


def test_the_wiring_check_fails_when_drawing_fails():
    """A check that cannot draw must not report the diagrams up to date."""
    import subprocess

    result = subprocess.run(
        ["make", "-s", "-C", str(WIRING), "check", "PYTHON=false"],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0, result.stdout
    assert "up to date" not in result.stdout


def test_building_the_docs_does_not_redraw_the_wiring():
    """The SVGs are committed so a docs build needs no schemdraw (dry run only)."""
    import subprocess

    plan = subprocess.run(
        ["make", "-n", "-C", str(DOCS), "html"], capture_output=True, text=True
    ).stdout
    assert "benches.py" not in plan


def test_the_wiring_svgs_are_current():
    """Every committed diagram matches a fresh render of docs/wiring/benches.py."""
    import subprocess
    import sys

    pytest.importorskip("schemdraw")
    result = subprocess.run(
        ["make", "-s", "-C", str(WIRING), "check", f"PYTHON={sys.executable}"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_published_docs_are_built_strictly_from_main():
    """The Pages workflow publishes from main, with the strict build.

    Its sphinx-build flags must match ``make -C docs strict`` (-n -W), or the
    published site could be built from docs that fail locally.
    """
    from ruamel.yaml import YAML

    workflow = YAML(typ="safe").load((ROOT / ".github" / "workflows" / "docs.yml").read_text())
    # YAML 1.1 readers turn the bare key `on` into True; ruamel's 1.2 does not.
    triggers = workflow.get("on", workflow.get(True))
    assert triggers["push"]["branches"] == ["main"]
    steps = workflow["jobs"]["build"]["steps"]
    build = next(s["run"] for s in steps if "sphinx" in s.get("run", ""))
    for flag in ("-n", "-W", "--keep-going"):
        assert f" {flag}" in build, flag
    makefile = (DOCS / "Makefile").read_text()
    assert "-W --keep-going -n" in makefile
