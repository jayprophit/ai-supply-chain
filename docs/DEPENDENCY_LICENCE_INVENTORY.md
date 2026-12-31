# Dependency licence inventory — preliminary, 30 December 2026

Scope: repository main `72f670c6949cb6830855721925c016b1fbe6be2d` and private lifecycle candidate. This is a technical inventory, not a legal opinion or grant.

**OD-001 remains pending.** The repository itself has no declared licence. The licences of upstream components do not establish the rights to the repository's own code, artwork, data, or documentation. No publication or licence change was made.

| Component | Observed evidence | Upstream terms / action |
|---|---|---|
| Python runtime and stdlib | Dockerfile uses `python:3.12-slim`, CI uses Python 3.12; AST scan of backend Python shows no third-party import roots. Local 3.12.16. | PSF and incorporated-component notices; see [Python 3.12 licence](https://docs.python.org/3.12/license.html). Retain applicable runtime notices on redistribution; exact binary package audit remains required. |
| SQLite runtime | `sqlite3` standard library dependency, local SQLite 3.55.0. | SQLite core is public domain per [SQLite copyright](https://www.sqlite.org/copyright.html); separate terms may apply to extensions, ancillary files and some jurisdictions. |
| GitHub checkout CI | `actions/checkout@v4`; fetched v4 LICENSE blob `a67dca8b4f65d6bd351f6b1e333ce2cd84d843a5`. | MIT, [upstream v4 licence](https://github.com/actions/checkout/blob/v4/LICENSE). CI tooling; audit any redistributed action package separately. |
| GitHub setup-python CI | `actions/setup-python@v5`; fetched v5 LICENSE blob `a426ef259d6c5d705e9c1405075c3b318093c65e`. | MIT, [upstream v5 licence](https://github.com/actions/setup-python/blob/v5/LICENSE). CI tooling; transitive notices not audited. |
| Container base | `python:3.12-slim` floating tag. Exact image digest and installed OS package manifest not verified. | [Docker Official Image metadata](https://github.com/docker-library/python); multiple underlying package licences. Review image notices/manifest at an exact digest before distribution, not a single blanket licence. No image pulled or deployed. |
| Browser frontend | Relative local scripts/styles, embedded data, inline SVG; no package manifest or declared library installation. | No external frontend package declared or loaded by the main frontend index. Original/third-party artwork, icons and data provenance not independently established; audit those separately. Browser/OS code not redistributed by this application. |
| Node | Existing syntax checks and new built-in `node:assert/strict`, `node:fs`, `node:path`, `node:vm` test harness. No app package manifest or Node runtime requirement for ordinary usage. | Development tooling only; [Node licence notices](https://github.com/nodejs/node/blob/main/LICENSE). |

No requirements.txt, pyproject.toml, package.json, package lockfile or licence file was tracked. This absence is not proof that all assets are original or that the bundled image is dependency-free.
Resolve OD-001; verify contribution and asset provenance; pin and inventory any distributed container image; review applicable terms and required notices with the selected licence before publication.
