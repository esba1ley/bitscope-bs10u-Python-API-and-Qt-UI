# UML 2.0 diagrams

Sources are `*.puml`; rendered `*.svg` are committed so the documentation reads
without a local toolchain. Regenerate with `make` in this directory.

| Diagram | Kind | Answers |
|---|---|---|
| `component-layers` | Component | Where does each layer sit, from the consumer down to the dsPIC? |
| `class-structure` | Class | What are the types, and which seam is load-bearing? |
| `sequence-register-read` | Sequence | What actually goes over the wire to read one register? |
| `sequence-transaction-write` | Sequence | How does a batched write compile to a single command? |
| `state-link-framing` | State machine | What states can the link be in, and how is framing recovered? |
| `activity-encode-writes` | Activity | How does the opcode peephole compiler decide what to emit? |

`00-common.puml` holds shared skinparams and is not rendered on its own.

## Graphviz

PlantUML needs Graphviz for every layout here except the sequence diagrams. Two
things to know:

1. **Pin the binary; do not trust `PATH`.** A miniforge environment can put its
   own `dot` ahead of the MacPorts one. PlantUML rejects it with
   *"dot generates unreadable SVG file"*.
2. **The failure is quiet.** PlantUML still writes a file with an `.svg`
   extension — it just contains the exception text rather than a diagram. The
   `Makefile` greps for `data-diagram-type=` after each render so a broken
   diagram fails the build instead of being committed.

Verify the toolchain with:

```sh
make check     # prints the dot in use and runs plantuml -testdot
```

## Conventions

- A literal carriage return is written `<CR>`, never `\r`: PlantUML interprets
  `\r` as a right-aligned line break and would silently split the label.
- Notes carry the *why*, especially where the protocol is counter-intuitive —
  the exact-length echo read, and `!` not clearing the register file.
- Components not yet built are marked `<<planned, Phase N>>` against
  `.claude/PLAN.md`.
