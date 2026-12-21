# Render the UML 2.0 diagram set.
#
#   make            -- render every diagram to SVG
#   make png        -- also render PNG (handy for pasting into reviews)
#   make clean
#
# PlantUML needs Graphviz for class, component, state and activity layouts.
# **Do not rely on PATH.** A conda/miniforge environment can shadow the MacPorts
# graphviz with a build PlantUML rejects ("dot generates unreadable SVG file"),
# and the failure is quiet: PlantUML still writes an .svg, but it contains an
# error message rather than a diagram. Pin the binary instead, and verify with
# `make check`.

DOT ?= $(firstword $(wildcard /opt/local/bin/dot /usr/local/bin/dot /opt/homebrew/bin/dot))
PLANTUML ?= plantuml
PUML := $(filter-out 00-common.puml,$(wildcard *.puml))
SVG := $(PUML:.puml=.svg)
PNG := $(PUML:.puml=.png)

.PHONY: all png check clean
all: $(SVG)

png: $(PNG)

# -testdot ignores -graphvizdot and resolves from PATH, so export the variable
# as well; belt and braces keeps both the renders and the check on one binary.
export GRAPHVIZ_DOT = $(DOT)

%.svg: %.puml
	$(PLANTUML) -graphvizdot $(DOT) -tsvg $<
	@grep -q 'data-diagram-type=' $@ || \
		{ echo "ERROR: $@ is an error image, not a diagram. Run 'make check'."; exit 1; }

%.png: %.puml
	$(PLANTUML) -graphvizdot $(DOT) -tpng $<

check:
	@echo "Using dot: $(DOT)"
	@$(PLANTUML) -testdot

clean:
	rm -f $(SVG) $(PNG)
