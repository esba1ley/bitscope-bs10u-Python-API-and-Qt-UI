"""Qt front end for the BitScope driver.

Importing ``bitscope`` must **not** import this package, and nothing here is
re-exported from the top level. The driver stays headless so its three-way
Python matrix keeps working with no Qt installed; a test enforces that.

Install the dependencies with the ``gui`` extra::

    pip install -e '.[gui]'

Then run the instrument::

    bitscope-scope
"""

from __future__ import annotations

__all__ = ["main"]


def main(argv: list[str] | None = None) -> int:
    """Run the oscilloscope application.

    Imported lazily so that ``bitscope.gui`` can be imported --- by the console
    entry point, or by a test --- without constructing a ``QApplication``.

    Parameters
    ----------
    argv : list of str, optional
        Command-line arguments. Defaults to :data:`sys.argv`.

    Returns
    -------
    int
        Process exit status: 2 when the GUI's dependencies are missing.
    """
    import sys

    try:
        from bitscope.gui.app import main as run
    except ImportError as err:
        # The console script is always installed; PySide6 and pyqtgraph only
        # with the extra. Say so, rather than end in a traceback.
        missing = getattr(err, "name", None) or "a GUI dependency"
        print(
            f"bitscope-scope needs the GUI extra ({missing} is not installed):\n"
            "    pip install 'bitscope[gui]'",
            file=sys.stderr,
        )
        return 2
    return run(argv)
