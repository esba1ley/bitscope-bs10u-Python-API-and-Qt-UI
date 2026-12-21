Architecture
============

Components
----------

.. figure:: uml/component-layers.svg
   :alt: Component diagram
   :width: 100%

   From the consumer down to the dsPIC. Everything above the device node is
   ordinary userspace serial I/O --- there is no driver to install, port or sign.

Classes: the transport and virtual machine layer
------------------------------------------------

.. figure:: uml/class-structure.svg
   :alt: Class diagram of the transport and virtual machine layer
   :width: 100%

   The load-bearing seam is ``Link`` / ``Transport``: the transport owns the
   echo discipline and reply framing and knows nothing about registers, while
   the virtual machine owns the register map and knows nothing about serial
   ports. Keeping that seam clean is what makes the protocol testable with no
   instrument attached.

Link states
-----------

.. figure:: uml/state-link-framing.svg
   :alt: State machine diagram
   :width: 100%

   Recovery from a framing error is ``reset()``, which is framing-only.

Batched writes
--------------

.. figure:: uml/sequence-transaction-write.svg
   :alt: Sequence diagram of a batched write
   :width: 100%

   A transaction stages *values*, not commands, and compiles them once on exit
   so the address pointer is seeded once for the whole batch.

The GUI's threading contract
----------------------------

.. figure:: uml/sequence-acquisition-thread.svg
   :alt: Sequence diagram of the GUI acquisition worker thread
   :width: 100%

   The instrument is opened, driven and closed entirely on the worker thread.
   The GUI thread sends settings and receives traces, both by signal, and never
   touches ``Scope``, ``VirtualMachine`` or ``Transport``. See :doc:`gui`.

Regenerating the diagrams
-------------------------

.. code-block:: sh

   make -C docs/uml          # render every diagram to SVG
   make -C docs/uml check    # verify the Graphviz PlantUML will use

.. warning::

   **Pin Graphviz; do not trust** ``PATH``. A miniforge environment can shadow
   the MacPorts ``dot`` with a build PlantUML rejects, and the failure is quiet:
   PlantUML still writes an ``.svg``, containing the exception text rather than
   a diagram. The Makefile pins the binary and greps each render for
   ``data-diagram-type=`` so a broken diagram fails the build.
