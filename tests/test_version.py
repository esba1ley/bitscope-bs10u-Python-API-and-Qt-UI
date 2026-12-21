"""The version lives in three files; bump2version must move them together.

``pyproject.toml`` (what packaging reports), ``bitscope.__version__`` (what the
running code and VCD headers report) and ``.bumpversion.cfg`` (what the tool
believes) drifted once already: the config rewrote only itself, so a bump would
have left the package claiming its old version.
"""

from __future__ import annotations

import configparser
import pathlib
import tomllib

import bitscope

REPO = pathlib.Path(__file__).resolve().parent.parent


def _config() -> configparser.ConfigParser:
    config = configparser.ConfigParser()
    config.read(REPO / ".bumpversion.cfg")
    return config


def test_every_version_string_agrees():
    project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
    tool = _config()["bumpversion"]["current_version"]
    assert project == bitscope.__version__ == tool


def test_bump2version_rewrites_the_package_version_not_just_itself():
    sections = _config().sections()
    assert "bumpversion:file:pyproject.toml" in sections
    assert "bumpversion:file:bitscope/__init__.py" in sections


def test_each_file_pattern_matches_exactly_once():
    """A pattern matching twice would rewrite an unrelated line too."""
    config = _config()
    current = config["bumpversion"]["current_version"]
    for section in config.sections():
        if not section.startswith("bumpversion:file:"):
            continue
        path = REPO / section.removeprefix("bumpversion:file:")
        search = (
            config[section].get("search", "{current_version}").format(current_version=current)
        )
        assert path.read_text().count(search) == 1, section


def test_bumping_does_not_tag():
    """Releases are tagged by hand on main's --no-ff merge commit, annotated.

    bump2version's own tag would land on the bump commit on develop, and be
    lightweight unless configured otherwise --- both against the release rule.
    """
    assert _config()["bumpversion"].getboolean("tag") is False
