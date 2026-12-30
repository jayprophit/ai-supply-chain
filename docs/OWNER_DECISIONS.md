# Owner decisions register

| ID | Decision | Status | Notes |
|---|---|---|---|
| OD-001 | Repository licence for `ai-supply-chain` | **PENDING — owner decision required** | No licence is currently declared. Do NOT infer a licence from sibling AGPL-3.0 repos (Genesis, Agent-Bridge, agent-bridge-comm). Options: proprietary, AGPL-3.0, Apache-2.0, MIT, or dual licensing. Must account for third-party/dependency licences before adoption. |
| OD-002 | External marketplace publication authorisation | Controlled by policy `allow_external_listings` (default **false**) | Only when owner enables it do listings get `published=1`; otherwise all recommerce listings are internal records. |
| OD-003 | Payment execution | **Not implemented** — refunds are recorded (`refund_execution = recorded_not_paid`), never paid | Integrating a governed payment provider (Financial AI System / tokenised PSP) is a future authorised decision. |
| OD-004 | Ecosystem endpoints & credentials | **Not configured** | Genesis / Agent-Bridge / agent-bridge-comm repositories verified via GitHub metadata; no live endpoints, authentication or cross-repo execution established. |
| OD-005 | Hosted backend deployment | **Not deployed** | GitHub Pages hosts the static frontend only; the backend runs locally (Python stdlib). |
