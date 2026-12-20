"""Sphinx configuration for the bitscope driver documentation."""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bitscope import __version__

# -- Project information -----------------------------------------------------

project = "bitscope"
author = "Erik S. Bailey"
copyright = f"{date.today().year}, {author}"
version = __version__
release = __version__

# -- General configuration ---------------------------------------------------

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
    "sphinx.ext.viewcode",
    "sphinx.ext.todo",
]

# The UML directory is a build tree of its own; keep Sphinx out of it.
exclude_patterns = [
    "_build",
    "uml/README.md",
    "uml/Makefile",
    "uml/*.puml",
    "Thumbs.db",
    ".DS_Store",
]

templates_path = ["_templates"]
nitpicky = True

# numpydoc type fields are prose, not expressions: "mapping of str to float" is
# idiomatic and correct, but napoleon tries to cross-reference each word. These
# are listed explicitly rather than suppressed with a regex, so a genuinely
# broken reference still fails the strict build.
nitpick_ignore = [
    ("py:class", "optional"),
    ("py:class", "bytes-like"),
    ("py:class", "callable"),
    ("py:class", "iterable"),
    ("py:class", "iterator"),
    ("py:class", "file-like"),
    ("py:class", "mapping"),
    ("py:class", "sequence"),
    ("py:class", "array_like"),
    # Qt types. PySide6 publishes no objects.inv, so nothing can resolve these;
    # they are listed one by one rather than silenced by pattern, so a genuinely
    # broken cross-reference still fails the build.
    ("py:class", "PySide6.QtCore.QObject"),
    ("py:class", "PySide6.QtCore.QThread"),
    ("py:class", "PySide6.QtWidgets.QWidget"),
    ("py:class", "PySide6.QtWidgets.QGroupBox"),
    # pyqtgraph publishes no objects.inv either.
    ("py:class", "pyqtgraph.graphicsItems.AxisItem.AxisItem"),
    ("py:class", "pyqtgraph.PlotItem"),
    ("py:class", "PySide6.QtWidgets.QMainWindow"),
    ("py:class", "QObject"),
    ("py:class", "QThread"),
    ("py:class", "QWidget"),
    ("py:class", "Signal"),
]

# -- NumPy-style docstrings --------------------------------------------------
# The project uses the numpydoc convention throughout, enforced by ruff's
# pydocstyle rules (select = D, convention = numpy).

napoleon_google_docstring = False
napoleon_numpy_docstring = True
napoleon_include_init_with_doc = False
napoleon_include_private_with_doc = False
# Render an Attributes section as :ivar: fields rather than separate attribute
# directives, which would collide with autodoc's own documentation of the same
# NamedTuple fields and raise "duplicate object description".
napoleon_use_ivar = True
napoleon_use_param = True
napoleon_use_rtype = True
napoleon_preprocess_types = True

# Let docstrings name our own types plainly and still link correctly.
napoleon_type_aliases = {
    "Link": ":class:`~bitscope.transport.Link`",
    "Transport": ":class:`~bitscope.transport.Transport`",
    "VirtualMachine": ":class:`~bitscope.vm.VirtualMachine`",
    "Register": ":class:`~bitscope.registers.Register`",
    "DeviceModel": ":class:`~bitscope.models.DeviceModel`",
    "Constant": ":class:`~bitscope.models.Constant`",
    "Provenance": ":class:`~bitscope.models.Provenance`",
    "ConverterCalibration": ":class:`~bitscope.calibrate.ConverterCalibration`",
    "Trace": ":class:`~bitscope.scope.Trace`",
    "TraceSet": ":class:`~bitscope.scope.TraceSet`",
    "Scope": ":class:`~bitscope.scope.Scope`",
    "WaveformPlan": ":class:`~bitscope.generator.WaveformPlan`",
    "TraceStatus": ":class:`~bitscope.capture.TraceStatus`",
    "Waveform": ":class:`~bitscope.generator.Waveform`",
    "Capture": ":class:`~bitscope.capture.Capture`",
    "CapturePlan": ":class:`~bitscope.capture.CapturePlan`",
    "CaptureMode": ":class:`~bitscope.capture.CaptureMode`",
    "CaptureSet": ":class:`~bitscope.capture.CaptureSet`",
    "BufferMode": ":class:`~bitscope.capture.BufferMode`",
}

# -- autodoc -----------------------------------------------------------------

autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_typehints_description_target = "documented_params"
autodoc_default_options = {
    "members": True,
    "undoc-members": False,
    "show-inheritance": True,
}
autosummary_generate = False

# pyserial is imported lazily inside SerialLink so the protocol layer can be
# documented and tested without it; keep the docs build independent of it too.
autodoc_mock_imports = ["serial"]

# -- intersphinx -------------------------------------------------------------

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "numpy": ("https://numpy.org/doc/stable", None),
}

# -- HTML output -------------------------------------------------------------

html_theme = "sphinx_rtd_theme"
html_static_path = ["_static"]
html_title = f"{project} {release}"
html_theme_options = {
    "collapse_navigation": False,
    "navigation_depth": 3,
    "titles_only": False,
    "style_external_links": True,
}

todo_include_todos = True
