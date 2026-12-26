# Third-party notices and integration boundaries

This repository currently contains no copied source files from the projects below.
The projects are research references; their licenses do not automatically license
this repository or remove the need to preserve notices if code is later reused.

| Project | Upstream | License observed during initial review | Current use |
|---|---|---|---|
| NautilusTrader | https://github.com/nautechsystems/nautilus_trader | LGPL-3.0 | Architecture reference only; no source copied |
| VeighNa | https://github.com/vnpy/vnpy | MIT | Architecture reference only; no source copied |
| QuantConnect LEAN | https://github.com/QuantConnect/Lean | Apache-2.0 | Architecture reference only; no source copied |

## Before reusing code

- Recheck the license at the exact tag/commit being reused; repositories can change.
- Preserve copyright, license, and NOTICE files required by that license.
- Record the upstream repository, exact commit, files reused, and local modifications.
- Review transitive dependencies and their licenses.
- Obtain a legal review before commercial distribution if a copyleft component is
  linked, modified, or bundled. This file is an engineering record, not legal advice.

## NautilusTrader compatibility note

The v1.231.0 tag inspected on 2026-12-26 declares `requires-python = ">=3.12,<3.15"`,
`LGPL-3.0-or-later`, and a Beta development-status classifier. The project remains
on Python >=3.10 for now, so this release is not a default dependency. Recheck the
latest tag, wheel availability for target operating systems, and licensing before
adding an optional adapter.

## Initial review sources

- NautilusTrader LICENSE: https://github.com/nautechsystems/nautilus_trader/blob/develop/LICENSE
- VeighNa LICENSE: https://github.com/vnpy/vnpy/blob/master/LICENSE
- LEAN LICENSE: https://github.com/QuantConnect/Lean/blob/master/LICENSE
