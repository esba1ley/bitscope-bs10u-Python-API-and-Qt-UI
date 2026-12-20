# Render the wiring diagrams: the header and every hardware-test setup.
#
#   make          -- redraw every SVG from benches.py
#   make check    -- fail if any committed SVG differs from a fresh render,
#                    or if the render itself fails
#
# All diagrams come from one table in benches.py, so they are redrawn together.
# Needs schemdraw (in the [dev] extra). The SVGs are committed and the docs
# build does not redraw them, so building the docs needs no schemdraw; the test
# suite runs `check` whenever schemdraw is installed, so drift still fails.

PYTHON ?= python3

.PHONY: all check
# One script draws them all in under a second, so it simply runs every time
# (macOS's make 3.81 has no grouped targets to express "one recipe, N files").
all:
	$(PYTHON) benches.py .

# Renders into a fresh temporary directory (left for the OS to clear) and
# compares every file it produces, so a new setup is checked without being
# listed here. Any failure, including the render's, fails the check.
check:
	@set -e; out=$$(mktemp -d); \
	$(PYTHON) benches.py "$$out"; \
	ls "$$out"/*.svg >/dev/null; \
	for f in "$$out"/*.svg; do \
		name=$$(basename "$$f"); \
		cmp -s "$$name" "$$f" || { echo "STALE: $$name differs from benches.py; run make -C docs/wiring"; exit 1; }; \
	done; \
	echo "wiring diagrams up to date"
