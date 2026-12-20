# Render the wiring diagrams: the header and every hardware-test setup.
#
#   make          -- redraw every SVG from benches.py
#   make check    -- fail if any committed SVG differs from a fresh render
#
# All diagrams come from one table in benches.py, so they are redrawn together.
# Needs schemdraw (in the [dev] extra); the SVGs are committed, so building the
# docs from a clean checkout does not.

PYTHON ?= python3
SETUPS := header loopback both_grounded logic uart clock absolute_volts
SVG := $(addsuffix .svg,$(SETUPS))

.PHONY: all check
# One script draws them all in under a second, so it simply runs every time
# (macOS's make 3.81 has no grouped targets to express "one recipe, N files").
all:
	$(PYTHON) benches.py .

check:
	@tmp=$$(mktemp -d); \
	$(PYTHON) benches.py $$tmp && \
	for f in $(SVG); do \
		cmp -s $$f $$tmp/$$f || { echo "STALE: $$f differs from benches.py; run make -C docs/wiring"; rm -rf $$tmp; exit 1; }; \
	done; rm -rf $$tmp; echo "wiring diagrams up to date"
