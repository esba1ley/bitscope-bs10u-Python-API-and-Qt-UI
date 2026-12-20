# Sphinx documentation build.
#
#   make html     -- build HTML into _build/html
#   make strict   -- build with warnings as errors (use before committing)
#   make clean
#
# The UML diagrams have their own build; see uml/Makefile. So do the wiring
# diagrams; see wiring/Makefile.

SPHINXBUILD ?= python3 -m sphinx
SOURCEDIR    = .
BUILDDIR     = _build

.PHONY: help html strict uml wiring clean
help:
	@$(SPHINXBUILD) -M help "$(SOURCEDIR)" "$(BUILDDIR)"

html: uml wiring
	@$(SPHINXBUILD) -M html "$(SOURCEDIR)" "$(BUILDDIR)"

strict: uml wiring
	@$(SPHINXBUILD) -M html "$(SOURCEDIR)" "$(BUILDDIR)" -W --keep-going -n

uml:
	@$(MAKE) -C uml

wiring:
	@$(MAKE) -C wiring

clean:
	@$(SPHINXBUILD) -M clean "$(SOURCEDIR)" "$(BUILDDIR)"
