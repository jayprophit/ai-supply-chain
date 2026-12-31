# WP-004 candidate v3 — review PR handoff

- Production main: `72f670c` (unchanged; CI #8 passed; Pages v1.7.0)
- Review branch: `review/wp004-candidate-v3` at `d48b1e1` (53 files)
- Compare / open PR: https://github.com/jayprophit/ai-supply-chain/compare/main...review/wp004-candidate-v3

## Hosted qualification blocker (2026-12-30)

The app's GitHub token can create branches, blobs and commits, but **cannot create a pull request**:

- `github_api` tool: HTTP 422 because the tool forwards `body` as a JSON string, not an object (generic tool defect).
- Extension runtime (`gh_pr` tool, proper JSON object body): HTTP **403 "Resource not accessible by personal access token"** (token lacks Pull requests: write).

With no PR, the branch does not trigger CI: `.github/workflows/ci.yml` runs on `push` to `main` and on `pull_request` only. No hosted run exists for `d48b1e1`.

## How to trigger hosted qualification (no code change needed)

Open the compare link above and create the PR (or grant the token `Pull requests: write`). CI will then run on Ubuntu with Node available:

1. `python3 -m unittest discover -s tests -v` — 240 Python tests
2. `node tools/test_lifecycle_view.js` — 23 lifecycle assertions (not runnable on the authoring device: no Node)

Local evidence already recorded: 240/240 Python tests OK, 113/113 in-app JS checks OK, panel rebuilt.

## Until then

- Do not claim hosted qualification for `d48b1e1`.
- Main stays at `72f670c`; no merge without CI, browser test of the lifecycle view and independent acceptance.
- Next engineering batch: Track B — commitment-accounting model (explicit warehouse holds vs lot reservations, reconciliation report; see docs/DISPATCH_AND_RETURNS.md boundary notes).
