"""The headless driver must not drag Qt in.

This is the one GUI-related test that carries **no** ``gui`` marker, because it
has to run everywhere --- including on a machine with no Qt installed, which is
precisely the configuration it protects. A stray ``from PySide6 import ...`` at
the top of a driver module would make ``import bitscope`` fail there, and the
three-way Python matrix would stop meaning anything.
"""

from __future__ import annotations

import subprocess
import sys

#: Modules that must not be imported as a side effect of importing the driver.
FORBIDDEN = ("PySide6", "PyQt6", "PyQt5", "pyqtgraph", "shiboken6")


def _imports_after(statement: str) -> set[str]:
    """Return the top-level modules loaded by running one statement.

    A subprocess, not :func:`importlib.reload`: this test is about what a fresh
    interpreter ends up with, and the parent process has already imported half
    the package by the time any test runs.
    """
    code = (
        "import sys\n"
        f"{statement}\n"
        "print('\\n'.join(sorted({name.split('.')[0] for name in sys.modules})))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    return set(result.stdout.split())


def test_importing_the_driver_does_not_import_qt():
    loaded = _imports_after("import bitscope")
    intruders = sorted(set(FORBIDDEN) & loaded)
    assert not intruders, (
        f"importing bitscope pulled in {intruders}; the driver must stay headless "
        "so it keeps working with no Qt installed"
    )


def test_importing_the_gui_package_does_not_import_qt_either():
    """``bitscope.gui`` is the entry point, so it must stay importable too.

    ``main()`` imports the application lazily. Without that, installing the
    console script would make Qt a hard dependency of merely *listing* it.
    """
    loaded = _imports_after("import bitscope.gui")
    intruders = sorted(set(FORBIDDEN) & loaded)
    assert not intruders, f"importing bitscope.gui pulled in {intruders} eagerly"


def test_the_driver_does_not_mention_qt_outside_the_gui_package():
    """Catches an import hidden inside a function, which the checks above miss."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1] / "bitscope"
    offenders = [
        f"{path.relative_to(root.parent)}:{number}"
        for path in sorted(root.rglob("*.py"))
        if "gui" not in path.relative_to(root).parts
        for number, line in enumerate(path.read_text().splitlines(), start=1)
        if any(name in line for name in ("PySide6", "PyQt", "pyqtgraph"))
    ]
    assert not offenders, "Qt referenced outside bitscope/gui:\n  " + "\n  ".join(offenders)


def test_the_gui_command_without_qt_says_how_to_install_it():
    """``bitscope-scope`` installed without the extra must not die in a traceback.

    Found installing the wheel into a clean environment for v1.0: the entry
    point is always installed, the GUI's dependencies only with ``[gui]``.
    Blocking PySide6 in a fresh interpreter stands in for not having it.
    """
    code = (
        "import sys\n"
        "sys.modules['PySide6'] = None\n"
        "sys.modules['pyqtgraph'] = None\n"
        "from bitscope.gui import main\n"
        "sys.exit(main([]))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert "bitscope[gui]" in result.stderr
