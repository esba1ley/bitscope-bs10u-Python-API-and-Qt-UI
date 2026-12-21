# Vendor reference material

Extracted from `bitscope-library_2.0.FE26B` (BitScope Designs / MetaChip Pty Ltd,
2015-06-23), mirrored at
<https://github.com/codenio/python3-bindings-2.0-DC01L/tree/master/src>.

| File | Origin |
|---|---|
| `bitlib.h` | `bitscope-library.framework/Versions/A/Headers/bitlib.h` (macOS i386 build) |
| `BITSCOPE-LIBRARY-LICENCE-V1.1.txt` | `usr/share/doc/bitscope-library/LICENSE.txt` (armhf `.deb`) |
| `examples/report.c` | `usr/share/doc/bitscope-library/examples/c/report.c` (armhf `.deb`) |
| `examples/capture.c` | `usr/share/doc/bitscope-library/examples/c/capture.c` (armhf `.deb`) |

Redistributed under the BitScope Library Software Licence V1.1, which permits
distribution of the Software and derivative works provided a verbatim copy of the
licence accompanies it (clause 2). Nothing here has been modified.

This header documents the API the vendor library exposed. It is kept as a
specification of required capability, **not** as an ABI to reproduce — see
D-0004 in `.claude/decisions/`.

`examples/report.c` is the vendor's own capability-discovery routine: it probes
each source with `BL_Select(BL_SELECT_SOURCE, j)` and keeps only what the device
acknowledges, rather than assuming the enum describes the hardware. Phase 2 of
`.claude/PLAN.md` ports that idiom. `examples/capture.c` shows the intended
capture call sequence.
