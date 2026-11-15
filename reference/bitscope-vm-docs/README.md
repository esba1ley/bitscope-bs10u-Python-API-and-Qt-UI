# Archived vendor documentation: The BitScope Virtual Machine

A verbatim copy of BitScope's own Virtual Machine documentation, kept here
because the vendor's web presence went dark after 2025-09 and this page is the
only authoritative description of the protocol this driver speaks. See
`RESEARCH_RESULTS.md` for how that situation arose.

## Provenance

| | |
|---|---|
| Source URL | <https://docs.bitscope.com/LYK5QKSL/> |
| Retrieved | 2026-09-13 |
| HTTP `Last-Modified` | Thu, 06 Aug 2020 00:33:03 GMT |
| HTTP `ETag` | `"4dc16c0a41e0dec53352381ab689aac9"` |
| Served by | AmazonS3 via CloudFront |
| Size | 135762 bytes |
| SHA-256 | `eb0417cff115ff3413023d36b03d71552fc603a688b02a51295ee3349f968d91` |

The page was self-contained: no images, and every hyperlink in it was an
in-page anchor, so nothing else had to be fetched to make the archive complete.

## Copyright and licence

> Copyright © 1999~2020 MetaChip Pty. Ltd. T/A BitScope Designs.
> Licensed **CC BY-NC-ND 4.0** — <https://creativecommons.org/licenses/by-nc-nd/4.0/>

**This directory is not covered by the MIT licence that covers the rest of this
repository.** Three consequences worth stating plainly:

- **NC — NonCommercial.** The licence permits non-commercial use only. A
  commercial user of this repository cannot redistribute this directory, even
  though the driver itself is MIT.
- **ND — NoDerivatives.** The licence permits redistribution of the *unmodified*
  work. That is exactly what this archive is, which is why the HTML below is
  the original bytes and not a rewrite.
- **BY — Attribution.** The copyright notice above travels with the material.

Note the distinction from the rest of `reference/`: the vendor's **BitScope
Library Software Licence V1.1**, which covers `bitlib.h`, is an Ms-PL reword
that does permit derivative works. It does not cover this documentation. The
two are under different terms and are not interchangeable.

## Contents

| File | What it is |
|---|---|
| `the-bitscope-virtual-machine.html` | The archive. Original bytes, unmodified. |
| `the-bitscope-virtual-machine.txt` | A plain-text rendition, for grepping and terminal reading. |
| `render_text.py` | Produces the `.txt` from the `.html`. |

The text rendition is **mechanical and regenerable**, deliberately. Nothing in
it was retyped: a register address in the text cannot differ from the vendor's
except through a bug in `render_text.py`, which anyone can re-run and diff.
Given that this project's corrections log is largely a history of register-map
and encoding errors, hand-transcribing 90 rows of register table would have
been the single worst way to create this reference.

Rebuild it with:

```sh
python3 render_text.py the-bitscope-virtual-machine.html \
    > the-bitscope-virtual-machine.txt
```

Requires `beautifulsoup4`. That is a tool-only dependency; the driver and its
test suite do not use it.

## Why this matters to the project

Until now the register map came from `jonathanhogg/scopething`, inherited *as
data* with attribution (D-0002) and marked provisional throughout, because it
was written against a BS05 and had never been checked against a vendor
statement. This page is that vendor statement. Anything here outranks an
inference — but note it is still **family-wide** documentation, not a BS10U
datasheet, so per-model capability still has to be probed at runtime rather
than read off a table (D-0004).
