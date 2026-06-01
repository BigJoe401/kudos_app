# Design Document: Kudos Feed

## Overview

The Kudos Feed is an internal web application feature enabling employees to publicly recognize colleagues. The system consists of a submission form, a real-time public feed, a content moderation layer, and an abuse-prevention subsystem.

### Key Design Goals

- **Simplicity**: A lightweight REST API backed by a relational database; no event-streaming infrastructure required for the initial version.
- **Correctness**: All business rules (rate limits, duplicate detection, prohibited terms, proxy relationships) are enforced server-side so they cannot be bypassed by a client.
- **Auditability**: Every moderation action and abuse-detection event is persisted with actor identity and timestamp.
- **Extensibility**: The schema and API are designed so that new moderation states or abuse rules can be added without breaking existing clients.

---

## Architecture

### High-Level Component Diagram

```mermaid
graph TD
    subgraph Browser
        A[Kudos Form UI]
        B[Feed UI]
        C[Admin Moderation UI]
    end

    subgraph API Layer
        D[Kudos API Service]
    end

    subgraph Data Layer
        E[(PostgreSQL Database)]
        F[Rate-Limit Store\nRedis / DB table]
    end

    A -->|POST /kudos| D
    B -->|GET /kudos/feed| D
    C -->|PATCH /kudos/:id/moderate\nDELETE /kudos/:id| D
    D --> E
    D --> F
    B <-->|Polling every 5 s| D
```

### Data Flow — Kudos Submission

```mermaid
sequenceDiagram
    participant U as User (Browser)
    participant API as Kudos API
    participant DB as PostgreSQL
    participant RL as Rate-Limit Store

    U->>API: POST /kudos {recipient_id, message}
    API->>API: Verify JWT / session
    API->>DB: Check proxy_relationships
    API->>RL: Check rate limit (sender, 60-min window)
    API->>DB: Check duplicate (sender, recipient, message, 5-min window)
    API->>DB: Check prohibited_terms
    API->>DB: Check coordinated pattern (sender, 10-min window)
    API->>DB: INSERT INTO kudos
    API->>RL: Increment submission counter
    API-->>U: 201 Created
```

### Technology Choices

| Concern | Choice | Rationale |
|---|---|---|
| Database | PostgreSQL | Strong ACID guarantees; window-function queries for duplicate/pattern detection |
| Rate-limit store | Redis (fallback: DB table) | Sub-millisecond counter increments; TTL-based expiry |
| Real-time feed | Short-poll (5 s interval) | Simpler than WebSockets; acceptable latency per Req 4.4 |
| Auth | JWT (Bearer token) | Stateless; integrates with existing SSO |
| API style | REST/JSON | Familiar; easy to version |

> **WebSocket vs. Polling decision**: The requirement is that new kudos appear within 5 seconds (Req 4.4). Short-polling at a 5-second interval satisfies this with no additional infrastructure. WebSockets would reduce latency further but add operational complexity (connection management, load-balancer sticky sessions). The polling approach is recommended for the initial release; WebSockets can be adopted later if the polling load becomes significant.

---

## Components and Interfaces

### 1. Kudos Form UI

Responsibilities:
- Render the recipient selector (populated from `GET /employees/active`).
- Enforce 280-character limit client-side with live character counter (≤ 100 ms update per Req 2.3).
- Disable submit button during in-flight requests (Req 3.7).
- Display validation errors, confirmation messages, and retry prompts.
- Preserve form state on submission failure (Req 3.6, 3.8).

### 2. Feed UI

Responsibilities:
- Poll `GET /kudos/feed` every 5 seconds.
- Render entries in reverse-chronological order.
- Truncate messages exceeding 280 characters with a "show more" indicator.
- Display empty-state message when no kudos exist.
- Provide a "Load more" control that appends the next page of results.

### 3. Admin Moderation UI

Responsibilities:
- Display all kudos regardless of status, with status labels.
- Provide "Hide" and "Delete" actions per entry.
- Display in-app notifications when a kudos reaches the pending-review threshold.

### 4. Kudos API Service

REST endpoints (detailed in the API Design section):

| Method | Path | Description |
|---|---|---|
| POST | `/kudos` | Submit a new kudos |
| GET | `/kudos/feed` | Fetch paginated feed (public, auth required) |
| GET | `/kudos/feed/admin` | Fetch all kudos including moderated (admin only) |
| POST | `/kudos/:id/report` | Report a kudos entry |
| PATCH | `/kudos/:id/moderate` | Hide a kudos (admin only) |
| DELETE | `/kudos/:id` | Delete a kudos (admin only) |
| GET | `/employees/active` | List active employees for recipient selector |

### 5. Rate-Limit Store

A Redis sorted-set per sender stores submission timestamps. The service counts entries in the `[now - 3600s, now]` range to enforce the 10-per-60-minute limit. If Redis is unavailable, the service falls back to a `rate_limit_events` table in PostgreSQL (slightly higher latency but still correct).

---

## Data Models

### Schema Overview

```mermaid
erDiagram
    employees ||--o{ kudos : "sends"
    employees ||--o{ kudos : "receives"
    kudos ||--o{ kudos_reports : "has"
    employees ||--o{ kudos_reports : "files"
    employees ||--o{ proxy_relationships : "is_principal"
    employees ||--o{ proxy_relationships : "is_proxy"
    employees ||--o{ abuse_suspension_log : "is_suspended"
    employees ||--o{ kudos : "moderates"
```

---

### Table: `kudos`

The central table. Moderation state is encoded in four concrete columns rather than an abstract status enum, making it directly queryable.

```sql
CREATE TABLE kudos (
    id                    SERIAL          PRIMARY KEY,
    sender_id             INT             NOT NULL REFERENCES employees(id),
    recipient_id          INT             NOT NULL REFERENCES employees(id),
    message               VARCHAR(280)    NOT NULL,
    created_at            TIMESTAMP       NOT NULL DEFAULT NOW(),

    -- Moderation tracking fields
    is_visible            BOOLEAN         NOT NULL DEFAULT true,
    moderated_by          INT             NULL REFERENCES employees(id),
    moderated_at          TIMESTAMP       NULL,
    reason_for_moderation TEXT            NULL,

    -- Soft-delete support
    deleted_at            TIMESTAMP       NULL,

    CONSTRAINT chk_no_self_kudos CHECK (sender_id <> recipient_id)
);

CREATE INDEX idx_kudos_feed
    ON kudos (created_at DESC)
    WHERE deleted_at IS NULL AND is_visible = true;

CREATE INDEX idx_kudos_sender_created
    ON kudos (sender_id, created_at DESC);

CREATE INDEX idx_kudos_admin_feed
    ON kudos (created_at DESC)
    WHERE deleted_at IS NULL;
```

#### Status Mapping

| Logical Status | `is_visible` | `moderated_by` | `deleted_at` | Notes |
|---|---|---|---|---|
| **published** | `true` | `NULL` | `NULL` | Normal, visible entry |
| **hidden** | `false` | `<admin_id>` | `NULL` | Admin-hidden; `moderated_at` and `reason_for_moderation` are set |
| **pending review** | `true` | `NULL` | `NULL` | Still visible; flagged by report threshold; detected via `kudos_reports` count ≥ 5 |
| **deleted** | — | — | `<timestamp>` | Soft-deleted; excluded from all feeds via `deleted_at IS NULL` filter |

> **Soft-delete rationale**: Permanently removing a row (hard delete) satisfies Req 6.2 literally, but soft-delete preserves the audit trail and allows accidental-deletion recovery. The `deleted_at` column achieves logical deletion while keeping the record. If regulatory requirements demand hard delete, the service can issue a physical `DELETE` and the schema supports both approaches — the API layer decides which to use.

---

### Table: `kudos_reports`

Tracks user-submitted reports against kudos entries.

```sql
CREATE TABLE kudos_reports (
    id            SERIAL      PRIMARY KEY,
    kudos_id      INT         NOT NULL REFERENCES kudos(id) ON DELETE CASCADE,
    reporter_id   INT         NOT NULL REFERENCES employees(id),
    reported_at   TIMESTAMP   NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_one_report_per_user UNIQUE (kudos_id, reporter_id)
);

CREATE INDEX idx_kudos_reports_kudos_id ON kudos_reports (kudos_id);
```

The `UNIQUE` constraint on `(kudos_id, reporter_id)` enforces the one-report-per-user rule at the database level (Req 6.7), making the HTTP 409 response trivially reliable.

When the count of rows for a given `kudos_id` reaches 5, the service sets the kudos to "pending review" and dispatches admin notifications (Req 6.8). This count is computed with:

```sql
SELECT COUNT(*) FROM kudos_reports WHERE kudos_id = $1;
```

---

### Table: `prohibited_terms`

Configurable list of blocked terms and regex patterns.

```sql
CREATE TABLE prohibited_terms (
    id          SERIAL          PRIMARY KEY,
    term        VARCHAR(500)    NOT NULL,
    is_regex    BOOLEAN         NOT NULL DEFAULT false,
    created_by  INT             NOT NULL REFERENCES employees(id),
    created_at  TIMESTAMP       NOT NULL DEFAULT NOW(),
    is_active   BOOLEAN         NOT NULL DEFAULT true
);

CREATE INDEX idx_prohibited_terms_active ON prohibited_terms (is_active) WHERE is_active = true;
```

The service loads active terms into an in-process cache (refreshed every 60 seconds) to avoid a database round-trip on every submission. Regex patterns are compiled once at cache load time.

---

### Table: `proxy_relationships`

Admin-configured pairs of employee accounts where one is considered a proxy for the other.

```sql
CREATE TABLE proxy_relationships (
    id              SERIAL      PRIMARY KEY,
    principal_id    INT         NOT NULL REFERENCES employees(id),
    proxy_id        INT         NOT NULL REFERENCES employees(id),
    created_by      INT         NOT NULL REFERENCES employees(id),
    created_at      TIMESTAMP   NOT NULL DEFAULT NOW(),
    is_active       BOOLEAN     NOT NULL DEFAULT true,

    CONSTRAINT uq_proxy_pair UNIQUE (principal_id, proxy_id),
    CONSTRAINT chk_no_self_proxy CHECK (principal_id <> proxy_id)
);

CREATE INDEX idx_proxy_relationships_lookup
    ON proxy_relationships (principal_id, proxy_id)
    WHERE is_active = true;
```

The check query at submission time:

```sql
SELECT 1
FROM proxy_relationships
WHERE is_active = true
  AND (
      (principal_id = $sender_id AND proxy_id = $recipient_id)
   OR (principal_id = $recipient_id AND proxy_id = $sender_id)
  )
LIMIT 1;
```

---

### Table: `abuse_suspension_log`

Persisted record of coordinated-pattern detections and resulting suspensions (Req 7.12).

```sql
CREATE TABLE abuse_suspension_log (
    id                  SERIAL          PRIMARY KEY,
    sender_id           INT             NOT NULL REFERENCES employees(id),
    detected_at         TIMESTAMP       NOT NULL DEFAULT NOW(),
    suspended_until     TIMESTAMP       NOT NULL,
    recipient_ids       INT[]           NOT NULL,  -- array of recipient IDs involved
    is_reviewed         BOOLEAN         NOT NULL DEFAULT false,
    reviewed_by         INT             NULL REFERENCES employees(id),
    reviewed_at         TIMESTAMP       NULL
);

CREATE INDEX idx_suspension_log_sender ON abuse_suspension_log (sender_id, suspended_until DESC);
```

Active suspension check:

```sql
SELECT suspended_until
FROM abuse_suspension_log
WHERE sender_id = $1
  AND suspended_until > NOW()
ORDER BY suspended_until DESC
LIMIT 1;
```

---

### Table: `admin_notifications`

In-application notifications delivered to admin users (Req 6.8).

```sql
CREATE TABLE admin_notifications (
    id              SERIAL      PRIMARY KEY,
    recipient_id    INT         NOT NULL REFERENCES employees(id),
    kudos_id        INT         NOT NULL REFERENCES kudos(id) ON DELETE CASCADE,
    report_count    INT         NOT NULL,
    created_at      TIMESTAMP   NOT NULL DEFAULT NOW(),
    read_at         TIMESTAMP   NULL
);

CREATE INDEX idx_admin_notifications_recipient
    ON admin_notifications (recipient_id, read_at)
    WHERE read_at IS NULL;
```

---

### Table: `employees` (reference — assumed pre-existing)

The service assumes an existing `employees` table with at minimum:

```sql
-- Assumed pre-existing; shown for reference
CREATE TABLE employees (
    id          SERIAL          PRIMARY KEY,
    name        VARCHAR(255)    NOT NULL,
    email       VARCHAR(255)    NOT NULL UNIQUE,
    is_active   BOOLEAN         NOT NULL DEFAULT true,
    role        VARCHAR(50)     NOT NULL DEFAULT 'employee'  -- 'employee' | 'admin'
);
```

---

## API Design

All endpoints require a valid JWT Bearer token unless noted. The token payload includes `employee_id` and `role`.

### `POST /kudos` — Submit a Kudos

**Auth**: Required (any authenticated employee)

**Request body**:
```json
{
  "recipient_id": 42,
  "message": "Great work on the Q3 launch!"
}
```

**Validation pipeline** (executed in order; first failure short-circuits):

1. JWT valid → else 401
2. `recipient_id` exists and is active → else 422
3. `recipient_id ≠ sender_id` → else 422
4. `message` non-empty and ≤ 280 chars → else 422
5. Proxy relationship check → else 403
6. Active suspension check → else 429
7. Rate limit check (10 / 60 min) → else 429 with `Retry-After` seconds
8. Duplicate check (same sender/recipient/message within 5 min) → else 409
9. Prohibited terms check → else 422
10. Coordinated pattern check (5+ distinct recipients in 10 min) → else 429 + trigger suspension

**Success response** `201 Created`:
```json
{
  "id": 101,
  "sender_id": 7,
  "recipient_id": 42,
  "message": "Great work on the Q3 launch!",
  "created_at": "2024-01-15T10:30:00Z"
}
```

**Error responses**:

| HTTP | Condition |
|---|---|
| 401 | Unauthenticated |
| 403 | Proxy relationship violation |
| 409 | Duplicate submission |
| 422 | Validation failure (empty message, too long, prohibited term, invalid recipient) |
| 429 | Rate limit exceeded or coordinated pattern detected; body includes `retry_after_seconds` |

---

### `GET /kudos/feed` — Public Feed

**Auth**: Required (any authenticated employee)

**Query parameters**:

| Param | Type | Default | Description |
|---|---|---|---|
| `limit` | int | 50 | Max entries per page (max 100) |
| `before_id` | int | — | Cursor: return entries with `id < before_id` |

**Behavior**: Returns kudos where `deleted_at IS NULL AND is_visible = true`, ordered by `created_at DESC`.

**Response** `200 OK`:
```json
{
  "data": [
    {
      "id": 101,
      "sender_name": "Alice Smith",
      "recipient_name": "Bob Jones",
      "message": "Great work on the Q3 launch!",
      "created_at": "2024-01-15T10:30:00Z"
    }
  ],
  "next_cursor": 85
}
```

---

### `GET /kudos/feed/admin` — Admin Feed

**Auth**: Required (`role = admin`)

**Query parameters**: Same as public feed, plus optional `status` filter (`published` | `hidden` | `pending_review`).

**Behavior**: Returns all kudos where `deleted_at IS NULL` (includes hidden and pending-review entries). Each entry includes a computed `status` field:

```
status =
  CASE
    WHEN is_visible = false THEN 'hidden'
    WHEN (SELECT COUNT(*) FROM kudos_reports WHERE kudos_id = k.id) >= 5 THEN 'pending_review'
    ELSE 'published'
  END
```

---

### `POST /kudos/:id/report` — Report a Kudos

**Auth**: Required (any authenticated employee)

**Request body**: *(empty or optional reason field)*

**Success response** `201 Created`:
```json
{ "message": "Report received." }
```

**Error responses**:

| HTTP | Condition |
|---|---|
| 401 | Unauthenticated |
| 404 | Kudos not found or deleted |
| 409 | User has already reported this kudos |

**Side effect**: After inserting the report, the service counts total reports for the kudos. If the count reaches 5, it sets the kudos to pending-review status (no schema change needed — the count itself drives the status) and inserts rows into `admin_notifications` for all admin users.

---

### `PATCH /kudos/:id/moderate` — Hide a Kudos

**Auth**: Required (`role = admin`)

**Request body**:
```json
{
  "reason": "Contains inappropriate language."
}
```

**Behavior**: Sets `is_visible = false`, `moderated_by = <admin_id>`, `moderated_at = NOW()`, `reason_for_moderation = <reason>`.

**Success response** `200 OK`:
```json
{ "message": "Kudos hidden successfully." }
```

**Error responses**:

| HTTP | Condition |
|---|---|
| 401 | Unauthenticated |
| 403 | Not an admin |
| 404 | Kudos not found or deleted |
| 409 | Kudos already hidden or deleted (Req 6.9) |

---

### `DELETE /kudos/:id` — Delete a Kudos

**Auth**: Required (`role = admin`)

**Behavior**: Sets `deleted_at = NOW()` (soft delete). The kudos is excluded from all feed queries via the `deleted_at IS NULL` filter.

**Success response** `200 OK`:
```json
{ "message": "Kudos deleted successfully." }
```

**Error responses**:

| HTTP | Condition |
|---|---|
| 401 | Unauthenticated |
| 403 | Not an admin |
| 404 | Kudos not found |

---

## Content Moderation Flow

### State Transitions

```mermaid
stateDiagram-v2
    [*] --> published : POST /kudos (is_visible=true, deleted_at=NULL)
    published --> pending_review : report count reaches 5
    pending_review --> hidden : admin hides (PATCH /moderate)
    pending_review --> published : admin clears (future: PATCH /restore)
    published --> hidden : admin hides (PATCH /moderate)
    hidden --> [*] : admin deletes (DELETE)
    published --> [*] : admin deletes (DELETE)
    pending_review --> [*] : admin deletes (DELETE)
```

### How Status Is Derived

Status is **not stored as an enum column**. It is derived at query time from the concrete schema fields:

```sql
-- Compute status for a single kudos row k
SELECT
    k.id,
    k.message,
    CASE
        WHEN k.deleted_at IS NOT NULL THEN 'deleted'
        WHEN k.is_visible = false     THEN 'hidden'
        WHEN (
            SELECT COUNT(*) FROM kudos_reports r WHERE r.kudos_id = k.id
        ) >= 5                        THEN 'pending_review'
        ELSE                               'published'
    END AS status
FROM kudos k
WHERE k.id = $1;
```

### Moderation Actions

| Action | Schema Change | HTTP |
|---|---|---|
| Hide | `is_visible=false`, `moderated_by`, `moderated_at`, `reason_for_moderation` set | 200 |
| Delete | `deleted_at = NOW()` | 200 |
| Auto-pending | No schema change; report count ≥ 5 drives status | — |

### Admin Notification Delivery

When a kudos transitions to "pending review" (report count hits 5), the service:

1. Queries `SELECT id FROM employees WHERE role = 'admin' AND is_active = true`.
2. Inserts one row per admin into `admin_notifications`.
3. The Admin UI polls `GET /notifications` (or the admin feed endpoint) and surfaces unread notifications.

---

## Abuse Prevention Design

### Rate Limiting (Req 7.1–7.3)

**Strategy**: Sliding-window counter using Redis sorted sets.

```
Key:   rate_limit:{sender_id}
Value: sorted set of submission timestamps (Unix ms)
TTL:   3600 seconds
```

On each submission:
1. `ZREMRANGEBYSCORE key 0 (now_ms - 3_600_000)` — remove entries older than 60 min.
2. `ZCARD key` — count remaining entries.
3. If count ≥ 10 → reject with 429; compute `retry_after_seconds` as `3600 - (now - oldest_entry_in_set)`.
4. `ZADD key now_ms now_ms` — record this submission.
5. `EXPIRE key 3600`.

**Fallback** (Redis unavailable): Use a `rate_limit_events` PostgreSQL table:

```sql
CREATE TABLE rate_limit_events (
    id          BIGSERIAL   PRIMARY KEY,
    sender_id   INT         NOT NULL REFERENCES employees(id),
    occurred_at TIMESTAMP   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_rle_sender_time ON rate_limit_events (sender_id, occurred_at DESC);
```

Count query: `SELECT COUNT(*) FROM rate_limit_events WHERE sender_id=$1 AND occurred_at > NOW() - INTERVAL '60 minutes'`.

---

### Duplicate Detection (Req 7.4–7.6)

Executed as a single indexed query before INSERT:

```sql
SELECT 1
FROM kudos
WHERE sender_id   = $1
  AND recipient_id = $2
  AND message      = TRIM(REGEXP_REPLACE($3, '\s+', ' ', 'g'))
  AND created_at  > NOW() - INTERVAL '5 minutes'
  AND deleted_at  IS NULL
LIMIT 1;
```

Whitespace normalization (`TRIM` + collapse runs of whitespace to a single space) is applied to the incoming message before both the check and the INSERT, ensuring consistent comparison.

---

### Prohibited Terms Check (Req 7.7–7.9)

1. On service startup (and every 60 seconds), load all active rows from `prohibited_terms` into an in-process cache.
2. Compile regex patterns once at cache load time.
3. For each submission, normalize the message (lowercase, trim) and test against:
   - Exact substring match for non-regex terms.
   - Compiled regex match for regex terms.
4. If any term matches → reject with 422.

This avoids a database round-trip per submission while keeping the term list configurable.

---

### Coordinated Pattern Detection (Req 7.10–7.12)

**Detection query** (run after rate-limit and duplicate checks pass):

```sql
SELECT COUNT(DISTINCT recipient_id) AS distinct_recipients
FROM kudos
WHERE sender_id  = $1
  AND created_at > NOW() - INTERVAL '10 minutes'
  AND deleted_at IS NULL;
```

If `distinct_recipients + 1 >= 5` (adding the current submission would reach the threshold):
1. Reject the submission with HTTP 429.
2. Compute `suspended_until = NOW() + INTERVAL '60 minutes'`.
3. Collect the list of recipient IDs from the window query.
4. Insert into `abuse_suspension_log`.
5. Future submissions from this sender check the suspension log before the rate-limit check.

---

### Proxy Relationship Check (Req 7.13–7.14)

Checked early in the validation pipeline (before rate-limit checks) to avoid consuming rate-limit quota on blocked submissions:

```sql
SELECT 1
FROM proxy_relationships
WHERE is_active = true
  AND (
      (principal_id = $sender_id AND proxy_id = $recipient_id)
   OR (principal_id = $recipient_id AND proxy_id = $sender_id)
  )
LIMIT 1;
```

The relationship is bidirectional: if A is a proxy for B, then B cannot send kudos to A either.

---

## Correctness Properties


*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Colleague List Filters Correctly

*For any* employee dataset and any authenticated user in that dataset, the colleague list returned by the service should contain only active employees (`is_active = true`) and should never include the authenticated user themselves.

**Validates: Requirements 1.1, 1.4**

---

### Property 2: Message Length Validation

*For any* string submitted as a kudos message, the service should accept it if and only if its length is between 1 and 280 characters (inclusive) after trimming leading/trailing whitespace; any message of length 0 (empty or whitespace-only) or length > 280 should be rejected.

**Validates: Requirements 2.2, 2.4, 2.5**

---

### Property 3: Character Counter Accuracy

*For any* message string of length n (where 0 ≤ n ≤ 280), the displayed remaining character count should equal exactly `280 - n`.

**Validates: Requirements 2.3**

---

### Property 4: Kudos Persistence Round-Trip

*For any* valid kudos submission (authenticated sender, valid recipient, valid message), the record stored in the database should contain exactly the submitted `sender_id` (matching the authenticated user's employee identifier), `recipient_id`, normalized `message`, and a `created_at` timestamp that is within a reasonable delta of the submission time.

**Validates: Requirements 3.1, 5.2**

---

### Property 5: Submit Button Disabled During In-Flight Request

*For any* kudos submission that is currently in progress (request sent, response not yet received), the submit button's disabled state should be `true`.

**Validates: Requirements 3.7**

---

### Property 6: Form Resets After Successful Submission

*For any* valid kudos submission that succeeds, the form's recipient field and message field should both be empty/reset to their initial state after the success response is received.

**Validates: Requirements 3.3**

---

### Property 7: Feed Ordering Is Reverse Chronological

*For any* collection of kudos entries returned by the public feed endpoint, the entries should be sorted by `created_at` in descending order — that is, for any two adjacent entries i and i+1 in the response, `entry[i].created_at >= entry[i+1].created_at`.

**Validates: Requirements 4.2**

---

### Property 8: Feed Pagination Returns Correct Page Size

*For any* kudos dataset containing more than 50 entries, the initial feed response (no cursor) should contain exactly 50 entries, and all 50 should be among the most recent entries in the dataset by `created_at`.

**Validates: Requirements 4.7**

---

### Property 9: Feed Entry Contains All Required Fields

*For any* kudos entry returned by the public feed, the response object should include `sender_name`, `recipient_name`, `message`, and `created_at`. If the message exceeds 280 characters, it should be truncated with a truncation indicator present.

**Validates: Requirements 4.3**

---

### Property 10: Unauthenticated Requests Are Rejected

*For any* request to a protected endpoint (kudos submission, feed access, report submission) that does not include a valid authentication token, the service should respond with HTTP 401 and return no kudos data in the response body.

**Validates: Requirements 5.1, 5.4, 6.6**

---

### Property 11: Hide Action Sets All Moderation Fields

*For any* kudos in "published" state and any admin user, after a successful hide action, the kudos record should have `is_visible = false`, `moderated_by` set to the admin's employee ID, `moderated_at` set to a non-null timestamp, and `reason_for_moderation` set to the provided reason.

**Validates: Requirements 6.1**

---

### Property 12: Non-Published Kudos Are Excluded from the Public Feed

*For any* kudos where `is_visible = false` OR `deleted_at IS NOT NULL`, the public feed endpoint should never include that kudos in its response, regardless of pagination cursor or query parameters.

**Validates: Requirements 6.2, 6.3**

---

### Property 13: Admin Feed Includes All Kudos with Correct Status Labels

*For any* kudos in any state (published, hidden, pending review, deleted), the admin feed endpoint should include that kudos (excluding hard-deleted records if hard delete is used) and the `status` field in the response should correctly reflect the derived status based on `is_visible`, `deleted_at`, and the report count.

**Validates: Requirements 6.4**

---

### Property 14: Report Submission Round-Trip

*For any* authenticated user and any existing kudos, after a successful report submission, the `kudos_reports` table should contain exactly one row with the correct `reporter_id`, `kudos_id`, and a non-null `reported_at` timestamp.

**Validates: Requirements 6.5**

---

### Property 15: Duplicate Report Is Rejected

*For any* user who has already successfully reported a kudos, any subsequent report attempt by the same user on the same kudos should be rejected with HTTP 409.

**Validates: Requirements 6.7**

---

### Property 16: Five Reports Trigger Pending-Review Status

*For any* kudos, after exactly 5 distinct users have reported it, the derived status of that kudos should be `pending_review`, and the `admin_notifications` table should contain one row per active admin user referencing that kudos.

**Validates: Requirements 6.8**

---

### Property 17: Re-Hiding an Already-Moderated Kudos Is Rejected

*For any* kudos where `is_visible = false` or `deleted_at IS NOT NULL`, a hide request should be rejected with HTTP 409.

**Validates: Requirements 6.9**

---

### Property 18: Rate Limit Enforced Across Rolling Window

*For any* authenticated user, after exactly 10 successful kudos submissions within a 60-minute rolling window, the next submission attempt should be rejected with HTTP 429, and the response body should include a `retry_after_seconds` value greater than 0.

**Validates: Requirements 7.1, 7.2**

---

### Property 19: Duplicate Submission Is Rejected

*For any* kudos submission where an identical kudos (same `sender_id`, same `recipient_id`, same message after whitespace normalization) was successfully submitted by the same sender within the preceding 5 minutes, the new submission should be rejected with HTTP 409.

**Validates: Requirements 7.4, 7.5**

---

### Property 20: Prohibited Terms Cause Rejection

*For any* kudos message that contains at least one active prohibited term (exact match or regex match, case-insensitive), the submission should be rejected with HTTP 422. For any message that contains no prohibited terms, this check should pass.

**Validates: Requirements 7.7, 7.8**

---

### Property 21: Coordinated Pattern Triggers Suspension and Audit Record

*For any* sender who submits kudos to 4 distinct recipients within a 10-minute window, the submission to a 5th distinct recipient within that same window should be rejected with HTTP 429, and the `abuse_suspension_log` table should contain a new record with the correct `sender_id`, a `suspended_until` value approximately 60 minutes after `detected_at`, and a `recipient_ids` array containing all involved recipient IDs.

**Validates: Requirements 7.10, 7.11, 7.12**

---

### Property 22: Proxy Relationship Blocks Submission

*For any* (sender_id, recipient_id) pair that exists as an active row in `proxy_relationships` (in either direction), a kudos submission from that sender to that recipient should be rejected with HTTP 403.

**Validates: Requirements 7.13**

---

## Error Handling

### Client Errors (4xx)

| Code | Scenario | Response Body |
|---|---|---|
| 400 | Malformed request JSON | `{ "error": "Bad request" }` |
| 401 | Missing or invalid JWT | `{ "error": "Authentication required" }` |
| 403 | Proxy relationship violation; non-admin accessing admin endpoint | `{ "error": "Submission not permitted" }` |
| 404 | Kudos not found or soft-deleted | `{ "error": "Not found" }` |
| 409 | Duplicate submission; duplicate report; re-hiding moderated kudos | `{ "error": "<specific message>" }` |
| 422 | Validation failure (empty message, too long, prohibited term, invalid recipient) | `{ "error": "<field>: <reason>" }` |
| 429 | Rate limit exceeded; coordinated pattern detected; active suspension | `{ "error": "Too many requests", "retry_after_seconds": N }` |

### Server Errors (5xx)

- **503 Service Unavailable**: Database or Redis unreachable. The API returns 503 with a `Retry-After` header. The client should surface a generic "service unavailable" message and offer a retry.
- **500 Internal Server Error**: Unexpected errors. Logged with full stack trace and correlation ID. The response body includes only a correlation ID (no internal details exposed to the client).

### Colleague List Load Failure (Req 1.3)

The form tracks retry attempts client-side. On each failed `GET /employees/active` call, the attempt counter increments. After 3 failures, the retry button is replaced with a "contact support" message. The counter resets on a successful load.

### Submission Timeout (Req 3.8)

The form sets a 30-second client-side timeout on the submission request. On timeout, the form re-enables the submit button, displays a timeout error, and preserves the entered recipient and message.

---

## Testing Strategy

### Dual Testing Approach

Both unit/example-based tests and property-based tests are used. They are complementary:

- **Unit tests** verify specific examples, integration points, and error conditions.
- **Property tests** verify universal invariants across a wide range of generated inputs.

### Property-Based Testing

**Library**: [fast-check](https://github.com/dubzzz/fast-check) (TypeScript/JavaScript) or [Hypothesis](https://hypothesis.readthedocs.io/) (Python), depending on the backend language. Both support minimum 100 iterations per property.

Each property test must:
- Run a minimum of **100 iterations**.
- Be tagged with a comment in the format: `Feature: kudos-feed, Property N: <property_text>`
- Reference the design property it implements.

**Properties to implement as property-based tests** (from the Correctness Properties section):

| Property | Test Focus |
|---|---|
| P1: Colleague list filtering | Generate employee datasets; verify active-only and self-exclusion |
| P2: Message length validation | Generate strings of varying lengths; verify accept/reject boundary at 280 |
| P3: Character counter accuracy | Generate strings 0–280 chars; verify counter = 280 - len |
| P4: Kudos persistence round-trip | Generate valid (sender, recipient, message) tuples; verify stored record |
| P5: Submit button disabled | Simulate in-flight state; verify disabled=true |
| P6: Form reset after success | Generate valid submissions; verify form empty after success |
| P7: Feed ordering | Generate kudos with random timestamps; verify descending sort |
| P8: Feed pagination | Generate datasets > 50 entries; verify page size and recency |
| P9: Feed entry fields | Generate kudos; verify all required fields present in response |
| P10: Unauthenticated rejection | Generate any request without token; verify 401 |
| P11: Hide sets moderation fields | Generate kudos + admin; verify all four moderation fields set |
| P12: Non-published excluded from public feed | Generate hidden/deleted kudos; verify absent from public feed |
| P13: Admin feed status labels | Generate kudos in all states; verify correct status label |
| P14: Report round-trip | Generate user + kudos; verify kudos_reports row |
| P15: Duplicate report rejected | Generate user + kudos; report twice; verify 409 |
| P16: Five reports → pending review | Generate kudos + 5 distinct users; verify status and notifications |
| P17: Re-hide rejected | Generate hidden/deleted kudos; verify 409 on hide |
| P18: Rate limit enforced | Generate 11 submissions in window; verify 10th succeeds, 11th rejected |
| P19: Duplicate submission rejected | Generate identical kudos within 5 min; verify 409 |
| P20: Prohibited terms rejected | Generate messages with/without prohibited terms; verify accept/reject |
| P21: Coordinated pattern suspension | Generate 5 submissions to distinct recipients in 10 min; verify 429 + log |
| P22: Proxy relationship blocks | Generate proxy pairs; verify 403 |

### Unit / Example-Based Tests

Focus on:
- Specific UI interaction scenarios (form confirmation, error display, retry behavior, timeout handling).
- Integration points between components (API client ↔ form state, feed polling ↔ render).
- Edge cases not covered by property generators (e.g., exactly 280 characters, exactly 10 submissions).
- Auth redirect behavior (unauthenticated feed access → login redirect).

### Integration Tests

- Feed polling: verify new kudos appear within 5 seconds of submission.
- Admin notification delivery: verify notifications are created within 60 seconds of the 5th report.
- Database constraint enforcement: verify `UNIQUE (kudos_id, reporter_id)` rejects duplicate reports at the DB level.
- Rate-limit store failover: verify correct behavior when Redis is unavailable (fallback to DB table).

### Test Configuration

```
Property tests: minimum 100 iterations each
Tag format: // Feature: kudos-feed, Property N: <property_text>
```
