#!/usr/bin/env python3
r"""Render the archived BitScope VM documentation to plain text.

The HTML alongside this script is the archive; this is a convenience rendition
so the material can be grepped and read in a terminal. It is **mechanical and
regenerable** on purpose: nothing here is retyped by hand, so a register value
in the text cannot differ from the original except through a bug in this
script, which anyone can re-run and diff.

Requires ``beautifulsoup4``. Not part of the driver or its test suite --- run
it by hand if the rendition ever needs rebuilding::

    python3 render_text.py the-bitscope-virtual-machine.html \\
        > the-bitscope-virtual-machine.txt
"""

from __future__ import annotations

import sys

from bs4 import BeautifulSoup, NavigableString, Tag

#: Block elements handled individually; anything else is recursed into.
HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}


def flatten(node: Tag) -> str:
    """Return a node's text with runs of whitespace collapsed to one space."""
    return " ".join(node.get_text(" ", strip=True).split())


def render_table(table: Tag) -> list[str]:
    """Render a table as aligned, pipe-delimited rows.

    Column widths are computed from the content, so register tables stay
    readable in a terminal without a markdown viewer.
    """
    rows: list[list[str]] = []
    header_rows = 0
    # Every <tr> in the table, wherever it sits. Reading <thead> and stopping
    # there drops the body of every table that has one -- which silently
    # emptied the command and register tables, the two worth having.
    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"])
        if not cells:
            continue
        rows.append([flatten(cell) for cell in cells])
        if all(cell.name == "th" for cell in cells):
            header_rows = max(header_rows, len(rows))
    if not rows:
        return []

    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    sizes = [max(len(row[i]) for row in rows) for i in range(width)]

    lines = []
    for index, row in enumerate(rows):
        lines.append(
            "  " + " | ".join(cell.ljust(sizes[i]) for i, cell in enumerate(row)).rstrip()
        )
        if index + 1 == header_rows:
            lines.append("  " + "-+-".join("-" * size for size in sizes))
    return lines


def render(node: Tag, out: list[str], depth: int = 0) -> None:
    """Append a rendition of *node* and its descendants to *out*."""
    for child in node.children:
        if isinstance(child, NavigableString):
            text = " ".join(str(child).split())
            if text:
                out.append(text)
            continue
        if not isinstance(child, Tag):
            continue

        name = child.name.lower()
        if name in HEADINGS:
            level = HEADINGS[name]
            out += ["", "#" * level + " " + flatten(child), ""]
        elif name == "table":
            out += ["", *render_table(child), ""]
        elif name in ("pre",):
            out += ["", *("    " + line for line in child.get_text().splitlines()), ""]
        elif name == "p":
            out += [flatten(child), ""]
        elif name in ("ul", "ol"):
            ordered = name == "ol"
            for number, item in enumerate(child.find_all("li", recursive=False), start=1):
                bullet = f"{number}." if ordered else "-"
                out.append(f"{'  ' * depth}{bullet} {flatten(item)}")
            out.append("")
        elif name == "dl":
            for element in child.find_all(["dt", "dd"], recursive=False):
                prefix = "" if element.name == "dt" else "    "
                out.append(prefix + flatten(element))
            out.append("")
        elif name in ("script", "style", "nav", "footer"):
            continue
        else:
            render(child, out, depth + 1)


def main(argv: list[str]) -> int:
    """Render the archived page named on the command line to stdout."""
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as handle:
        soup = BeautifulSoup(handle, "html.parser")
    content = soup.find("div", id="content") or soup.body
    if content is None:
        print("no content container found", file=sys.stderr)
        return 1

    out: list[str] = []
    title = soup.title.get_text(strip=True) if soup.title else "BitScope documentation"
    out += [title, "=" * len(title), ""]
    render(content, out)

    # Collapse runs of blank lines left by nested containers.
    lines: list[str] = []
    for line in out:
        if line.strip() or (lines and lines[-1].strip()):
            lines.append(line.rstrip())
    print("\n".join(lines).strip() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
