# Phase 5.2 — Syndicate & Wanted System Architecture

**Branch:** `feature/v15-foundation`  
**Starting Commit:** `043fb7c3d1c0223dc0f5f86e92077c99b4757374`  
**Protected Baseline (`main`):** `7b357c4ed8acff1866f7e4273e49d77ec3838608`

---

## 1. Syndicate Domain

- **Syndicate:** Player-founded organization with unique normalized name (`name_norm`), description, single `leader_id`, `level`, `reputation`, `member_capacity`, and `status` (`active`, `disbanded`).
- **Syndicate Member:** Active/former membership record linking `syndicate_id` and `user_id` with `role` (`leader`, `officer`, `member`), `status` (`active`, `left`, `kicked`), `contribution_rep`, and timestamps.
- **Syndicate Invitation:** Targeted invite from an authorized `leader`/`officer` to `target_user_id` with `status` (`pending`, `accepted`, `rejected`, `cancelled`, `expired`) and `expires_at` (UTC).
- **Syndicate Activity:** Append-only audit/progression log for creations, joins, leaves, kicks, leadership transfers, and verified reputation contributions (keyed by `idempotency_key`).

### Syndicate Invariants
1. A player can belong to at most **one** `active` syndicate at a time (enforced by partial/conditional uniqueness).
2. Every `active` syndicate has **exactly one** `leader`.
3. A leader cannot leave without transferring leadership first.
4. Members cannot promote themselves or kick the leader/themselves.
5. Reputation and level updates are server-authoritative and transactionally tied to verified gameplay events.

---

## 2. Wanted & Bounty Domain

- **Wanted Record:** Per-player server-authoritative heat state (`wanted_level` 0–5, `heat_points`, `bounty_amount`, `status`, `expires_at`, `updated_at`).
- **Crime Incident:** Immutable server-recorded incident (`incident_id`, `user_id`, `incident_type`, `severity`, `bounty_delta`, `ref_id` unique idempotency key). Client-submitted severity/bounty values are ignored.
- **Bounty Contract:** Hunter-accepted pursuit of a wanted target (`contract_id`, `target_user_id`, `hunter_user_id`, `offered_bounty`, `status` `active`/`claimed`/`expired`/`cancelled`, `expires_at`).
- **Bounty Claim Receipt:** Idempotent settlement receipt keyed by `contract_id` preventing duplicate payouts, ledger entries, or wanted-status clears.

### Wanted & Bounty Invariants
1. Wanted level (0–5) and bounty value are computed deterministically server-side from `heat_points` and UTC decay.
2. A player cannot accept or claim a bounty on themselves (`hunter_user_id != target_user_id`).
3. A hunter cannot hold multiple `active` contracts on the same target simultaneously.
4. Expired contracts cannot be claimed.
5. Reward settlement requires **server-verifiable combat/gameplay evidence** (gated when no live PvP combat evidence exists; atomic + idempotent when valid evidence is supplied).

---

## 3. State Transitions

```mermaid
stateDiagram-v2
    [*] --> Pending: Invite Created
    Pending --> Accepted: Target Accepts (not in another syndicate)
    Pending --> Rejected: Target Rejects
    Pending --> Cancelled: Leader/Officer Cancels
    Pending --> Expired: UTC > expires_at
```

```mermaid
stateDiagram-v2
    [*] --> Active: Contract Accepted
    Active --> Claimed: Verified Combat Evidence + Atomic Settlement
    Active --> Expired: UTC > expires_at
    Active --> Cancelled: Target Clean / Admin Cancel
```
