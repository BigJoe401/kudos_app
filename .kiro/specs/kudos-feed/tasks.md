# Implementation Plan: Kudos Feed

## Overview

Implement the Kudos Feed feature end-to-end: database schema, API service with full validation pipeline, abuse-prevention subsystem, content moderation, frontend form/feed/admin UI, auth middleware, property-based tests for all 22 design properties, and integration tests. Each task builds incrementally so every step produces runnable, integrated code.

## Tasks

- [ ] 1. Database migrations and schema setup
  - [ ] 1.1 Create migration for the `kudos` table
    - Create `kudos` table with all columns: `id`, `sender_id`, `recipient_id`, `message` (VARCHAR 280), `created_at`, `is_visible`, `moderated_by`, `moderated_at`, `reason_for_moderation`, `deleted_at`
    - Add `CONSTRAINT chk_no_self_kudos CHECK (sender_id <> recipient_id)`
    - Create indexes: `idx_kudos_feed` (partial, `deleted_at IS NULL AND is_visible = true`), `idx_kudos_sender_created`, `idx_kudos_admin_feed` (partial, `deleted_at IS NULL`)
    - _Requirements: 3.1, 6.1, 6.2_

  - [ ] 1.2 Create migration for `kudos_reports`, `prohibited_terms`, and `proxy_relationships` tables
    - `kudos_reports`: columns `id`, `kudos_id` (FK ON DELETE CASCADE), `reporter_id`, `reported_at`; UNIQUE constraint `(kudos_id, reporter_id)`; index `idx_kudos_reports_kudos_id`
    - `prohibited_terms`: columns `id`, `term`, `is_regex`, `created_by`, `created_at`, `is_active`; partial index on `is_active = true`
    - `proxy_relationships`: columns `id`, `principal_id`, `proxy_id`, `created_by`, `created_at`, `is_active`; UNIQUE `(principal_id, proxy_id)`; CHECK `principal_id <> proxy_id`; partial index on `is_active = true`
    - _Requirements: 6.5, 6.7, 7.4, 7.7, 7.13_

  - [ ] 1.3 Create migration for `abuse_suspension_log`, `admin_notifications`, and `rate_limit_events` tables
    - `abuse_suspension_log`: columns `id`, `sender_id`, `detected_at`, `suspended_until`, `recipient_ids` (INT[]), `is_reviewed`, `reviewed_by`, `reviewed_at`; index `idx_suspension_log_sender (sender_id, suspended_until DESC)`
    - `admin_notifications`: columns `id`, `recipient_id`, `kudos_id` (FK ON DELETE CASCADE), `report_count`, `created_at`, `read_at`; partial index on `read_at IS NULL`
    - `rate_limit_events`: columns `id`, `sender_id`, `occurred_at`; index `idx_rle_sender_time (sender_id, occurred_at DESC)`
    - _Requirements: 7.1, 7.12, 6.8_

- [ ] 2. Auth middleware
  - [ ] 2.1 Implement JWT verification middleware
    - Parse and verify Bearer token from `Authorization` header; extract `employee_id` and `role` into request context
    - Return HTTP 401 with `{ "error": "Authentication required" }` for missing or invalid tokens
    - _Requirements: 5.1, 5.2_

  - [ ] 2.2 Implement role-based guard middleware for admin endpoints
    - Reject non-admin callers on `PATCH /kudos/:id/moderate`, `DELETE /kudos/:id`, and `GET /kudos/feed/admin` with HTTP 403
    - _Requirements: 5.1, 6.1, 6.2_

  - [ ]* 2.3 Write property test for unauthenticated request rejection (Property 10)
    - **Property 10: Unauthenticated Requests Are Rejected**
    - Generate arbitrary requests to all protected endpoints without a valid token; assert HTTP 401 and no kudos data in response body
    - Tag: `// Feature: kudos-feed, Property 10`
    - **Validates: Requirements 5.1, 5.4, 6.6**

- [ ] 3. Core data-access layer and repository interfaces
  - [ ] 3.1 Implement `KudosRepository` with insert, soft-delete, and feed query methods
    - `insert(kudos)`: INSERT returning full row; apply whitespace normalization (`TRIM` + collapse runs) to message before insert
    - `findFeed(limit, beforeId)`: SELECT where `deleted_at IS NULL AND is_visible = true` ORDER BY `created_at DESC` with cursor pagination
    - `findAdminFeed(limit, beforeId, statusFilter)`: SELECT where `deleted_at IS NULL` with computed `status` CASE expression; support optional status filter
    - `softDelete(id)`: SET `deleted_at = NOW()`
    - `findById(id)`: single row lookup
    - _Requirements: 3.1, 4.2, 4.7, 6.2, 6.3, 6.4_

  - [ ] 3.2 Implement `ModerationRepository` with hide and report methods
    - `hideKudos(id, adminId, reason)`: SET `is_visible=false`, `moderated_by`, `moderated_at=NOW()`, `reason_for_moderation`
    - `insertReport(kudosId, reporterId)`: INSERT into `kudos_reports`; return new report count
    - `getReportCount(kudosId)`: COUNT from `kudos_reports`
    - `notifyAdmins(kudosId, reportCount)`: query active admins, bulk-insert into `admin_notifications`
    - _Requirements: 6.1, 6.5, 6.7, 6.8_

  - [ ] 3.3 Implement `EmployeeRepository` with active-employee and proxy-relationship queries
    - `findActiveEmployees()`: SELECT where `is_active = true`
    - `findById(id)`: check existence and active status
    - `checkProxyRelationship(senderId, recipientId)`: bidirectional lookup in `proxy_relationships`
    - _Requirements: 1.1, 1.4, 7.13_

- [ ] 4. Abuse-prevention subsystem
  - [ ] 4.1 Implement Redis sliding-window rate limiter with DB fallback
    - On each call: `ZREMRANGEBYSCORE`, `ZCARD`, reject if ≥ 10 with 429 + `retry_after_seconds`; `ZADD` + `EXPIRE 3600`
    - Fallback path: when Redis is unavailable, use `rate_limit_events` table with `COUNT(*) WHERE occurred_at > NOW() - INTERVAL '60 minutes'`
    - Expose `checkAndRecord(senderId): { allowed: boolean, retryAfterSeconds?: number }`
    - _Requirements: 7.1, 7.2_

  - [ ]* 4.2 Write property test for rate limit enforcement (Property 18)
    - **Property 18: Rate Limit Enforced Across Rolling Window**
    - Generate sequences of up to 11 submissions within a 60-minute window; assert submissions 1–10 succeed and submission 11 is rejected with HTTP 429 and `retry_after_seconds > 0`
    - Tag: `// Feature: kudos-feed, Property 18`
    - **Validates: Requirements 7.1, 7.2**

  - [ ] 4.3 Implement duplicate-detection query
    - Normalize incoming message (TRIM + collapse whitespace) before query
    - Query: `SELECT 1 FROM kudos WHERE sender_id=$1 AND recipient_id=$2 AND message=$3 AND created_at > NOW() - INTERVAL '5 minutes' AND deleted_at IS NULL LIMIT 1`
    - Return boolean `isDuplicate`
    - _Requirements: 7.4, 7.5_

  - [ ]* 4.4 Write property test for duplicate submission rejection (Property 19)
    - **Property 19: Duplicate Submission Is Rejected**
    - Generate (sender, recipient, message) tuples; submit once successfully, then submit identical kudos within 5 minutes; assert HTTP 409 on second attempt
    - Tag: `// Feature: kudos-feed, Property 19`
    - **Validates: Requirements 7.4, 7.5**

  - [ ] 4.5 Implement prohibited-terms cache and checker
    - On startup and every 60 seconds, load active rows from `prohibited_terms` into in-process cache; compile regex patterns once at load time
    - `checkMessage(message): { blocked: boolean }`: normalize to lowercase/trim, test exact substring and compiled regex matches
    - _Requirements: 7.7, 7.8_

  - [ ]* 4.6 Write property test for prohibited terms rejection (Property 20)
    - **Property 20: Prohibited Terms Cause Rejection**
    - Generate messages containing at least one active prohibited term and messages containing none; assert the former are rejected with HTTP 422 and the latter pass this check
    - Tag: `// Feature: kudos-feed, Property 20`
    - **Validates: Requirements 7.7, 7.8**

  - [ ] 4.7 Implement coordinated-pattern detector and suspension logic
    - Query: `SELECT COUNT(DISTINCT recipient_id) FROM kudos WHERE sender_id=$1 AND created_at > NOW() - INTERVAL '10 minutes' AND deleted_at IS NULL`
    - If `distinct_recipients + 1 >= 5`: reject with HTTP 429, compute `suspended_until = NOW() + INTERVAL '60 minutes'`, insert into `abuse_suspension_log`
    - Active-suspension check: `SELECT suspended_until FROM abuse_suspension_log WHERE sender_id=$1 AND suspended_until > NOW() ORDER BY suspended_until DESC LIMIT 1`
    - _Requirements: 7.10, 7.11, 7.12_

  - [ ]* 4.8 Write property test for coordinated pattern suspension (Property 21)
    - **Property 21: Coordinated Pattern Triggers Suspension and Audit Record**
    - Generate a sender submitting to 4 distinct recipients within 10 minutes, then attempt a 5th distinct recipient; assert HTTP 429 and verify `abuse_suspension_log` row has correct `sender_id`, `suspended_until ≈ detected_at + 60 min`, and `recipient_ids` array
    - Tag: `// Feature: kudos-feed, Property 21`
    - **Validates: Requirements 7.10, 7.11, 7.12**

  - [ ] 4.9 Implement proxy-relationship check
    - Call `EmployeeRepository.checkProxyRelationship(senderId, recipientId)`; return HTTP 403 with `{ "error": "Submission not permitted" }` if active relationship found
    - _Requirements: 7.13, 7.14_

  - [ ]* 4.10 Write property test for proxy relationship blocking (Property 22)
    - **Property 22: Proxy Relationship Blocks Submission**
    - Generate (sender_id, recipient_id) pairs that exist as active rows in `proxy_relationships` in either direction; assert HTTP 403 for all such pairs
    - Tag: `// Feature: kudos-feed, Property 22`
    - **Validates: Requirements 7.13**

- [ ] 5. Checkpoint — Ensure all abuse-prevention and auth tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 6. `POST /kudos` — 10-step validation pipeline and submission handler
  - [ ] 6.1 Wire the full validation pipeline in order
    - Step 1: JWT valid (middleware) → 401
    - Step 2: `recipient_id` exists and is active → 422
    - Step 3: `recipient_id ≠ sender_id` → 422
    - Step 4: message non-empty and ≤ 280 chars → 422
    - Step 5: proxy relationship check → 403
    - Step 6: active suspension check → 429
    - Step 7: rate limit check → 429 + `retry_after_seconds`
    - Step 8: duplicate check → 409
    - Step 9: prohibited terms check → 422
    - Step 10: coordinated pattern check → 429 + trigger suspension
    - On all checks passing: INSERT kudos, increment rate-limit counter, return 201 with full kudos object
    - _Requirements: 3.1, 5.2, 7.1–7.14_

  - [ ]* 6.2 Write property test for message length validation (Property 2)
    - **Property 2: Message Length Validation**
    - Generate strings of varying lengths (0 to 300+ chars); assert service accepts 1–280 chars and rejects 0 or >280 with HTTP 422
    - Tag: `// Feature: kudos-feed, Property 2`
    - **Validates: Requirements 2.2, 2.4, 2.5**

  - [ ]* 6.3 Write property test for kudos persistence round-trip (Property 4)
    - **Property 4: Kudos Persistence Round-Trip**
    - Generate valid (sender, recipient, message) tuples; submit and then query the stored record; assert `sender_id`, `recipient_id`, normalized `message` match, and `created_at` is within a reasonable delta of submission time
    - Tag: `// Feature: kudos-feed, Property 4`
    - **Validates: Requirements 3.1, 5.2**

- [ ] 7. `GET /kudos/feed`, `GET /kudos/feed/admin`, and `GET /employees/active` endpoints
  - [ ] 7.1 Implement `GET /kudos/feed` — public paginated feed
    - Accept `limit` (default 50, max 100) and `before_id` cursor query params
    - Return kudos where `deleted_at IS NULL AND is_visible = true` ordered by `created_at DESC`
    - Response shape: `{ data: [...], next_cursor: number | null }`; each entry includes `id`, `sender_name`, `recipient_name`, `message`, `created_at`
    - _Requirements: 4.1, 4.2, 4.3, 4.7_

  - [ ]* 7.2 Write property test for feed ordering (Property 7)
    - **Property 7: Feed Ordering Is Reverse Chronological**
    - Generate kudos with random `created_at` timestamps; assert for any two adjacent entries i and i+1 in the response `entry[i].created_at >= entry[i+1].created_at`
    - Tag: `// Feature: kudos-feed, Property 7`
    - **Validates: Requirements 4.2**

  - [ ]* 7.3 Write property test for feed pagination page size (Property 8)
    - **Property 8: Feed Pagination Returns Correct Page Size**
    - Generate datasets with more than 50 entries; assert initial response (no cursor) contains exactly 50 entries, all among the most recent by `created_at`
    - Tag: `// Feature: kudos-feed, Property 8`
    - **Validates: Requirements 4.7**

  - [ ]* 7.4 Write property test for feed entry required fields (Property 9)
    - **Property 9: Feed Entry Contains All Required Fields**
    - Generate kudos entries; assert each response object includes `sender_name`, `recipient_name`, `message`, and `created_at`
    - Tag: `// Feature: kudos-feed, Property 9`
    - **Validates: Requirements 4.3**

  - [ ] 7.5 Implement `GET /kudos/feed/admin` — admin feed with status labels
    - Require `role = admin` (guard middleware); accept same pagination params plus optional `status` filter
    - Return all kudos where `deleted_at IS NULL`; compute `status` CASE expression per design
    - _Requirements: 6.4_

  - [ ]* 7.6 Write property test for admin feed status labels (Property 13)
    - **Property 13: Admin Feed Includes All Kudos with Correct Status Labels**
    - Generate kudos in all states (published, hidden, pending review); assert admin feed includes each and `status` field correctly reflects derived state
    - Tag: `// Feature: kudos-feed, Property 13`
    - **Validates: Requirements 6.4**

  - [ ] 7.7 Implement `GET /employees/active` — active employee list
    - Return all employees where `is_active = true`, excluding the authenticated user
    - _Requirements: 1.1, 1.4_

  - [ ]* 7.8 Write property test for colleague list filtering (Property 1)
    - **Property 1: Colleague List Filters Correctly**
    - Generate employee datasets with mixed active/inactive employees; assert response contains only `is_active = true` employees and never includes the authenticated user
    - Tag: `// Feature: kudos-feed, Property 1`
    - **Validates: Requirements 1.1, 1.4**

- [ ] 8. `POST /kudos/:id/report`, `PATCH /kudos/:id/moderate`, and `DELETE /kudos/:id` endpoints
  - [ ] 8.1 Implement `POST /kudos/:id/report`
    - Verify kudos exists and `deleted_at IS NULL` → 404 if not
    - Insert into `kudos_reports`; on UNIQUE constraint violation return HTTP 409 with message "You have already reported this kudos"
    - After insert, count total reports; if count reaches 5, call `ModerationRepository.notifyAdmins(kudosId, count)`
    - Return 201 `{ "message": "Report received." }`
    - _Requirements: 6.5, 6.6, 6.7, 6.8_

  - [ ]* 8.2 Write property test for report submission round-trip (Property 14)
    - **Property 14: Report Submission Round-Trip**
    - Generate authenticated user + existing kudos; submit report; assert `kudos_reports` contains exactly one row with correct `reporter_id`, `kudos_id`, and non-null `reported_at`
    - Tag: `// Feature: kudos-feed, Property 14`
    - **Validates: Requirements 6.5**

  - [ ]* 8.3 Write property test for duplicate report rejection (Property 15)
    - **Property 15: Duplicate Report Is Rejected**
    - Generate user + kudos; report twice; assert second attempt returns HTTP 409
    - Tag: `// Feature: kudos-feed, Property 15`
    - **Validates: Requirements 6.7**

  - [ ]* 8.4 Write property test for five reports triggering pending-review (Property 16)
    - **Property 16: Five Reports Trigger Pending-Review Status**
    - Generate kudos + 5 distinct users; submit one report per user; assert derived status is `pending_review` and `admin_notifications` contains one row per active admin
    - Tag: `// Feature: kudos-feed, Property 16`
    - **Validates: Requirements 6.8**

  - [ ] 8.5 Implement `PATCH /kudos/:id/moderate` — hide a kudos
    - Require admin role; verify kudos exists and `deleted_at IS NULL` → 404
    - If `is_visible = false` or `deleted_at IS NOT NULL` → 409 "Kudos has already been moderated"
    - Call `ModerationRepository.hideKudos(id, adminId, reason)`; return 200 `{ "message": "Kudos hidden successfully." }`
    - _Requirements: 6.1, 6.9_

  - [ ]* 8.6 Write property test for hide action setting all moderation fields (Property 11)
    - **Property 11: Hide Action Sets All Moderation Fields**
    - Generate kudos in published state + admin user; execute hide; assert `is_visible=false`, `moderated_by=adminId`, `moderated_at` non-null, `reason_for_moderation` equals provided reason
    - Tag: `// Feature: kudos-feed, Property 11`
    - **Validates: Requirements 6.1**

  - [ ]* 8.7 Write property test for re-hiding rejection (Property 17)
    - **Property 17: Re-Hiding an Already-Moderated Kudos Is Rejected**
    - Generate kudos where `is_visible=false` or `deleted_at IS NOT NULL`; attempt hide; assert HTTP 409
    - Tag: `// Feature: kudos-feed, Property 17`
    - **Validates: Requirements 6.9**

  - [ ] 8.8 Implement `DELETE /kudos/:id` — soft-delete a kudos
    - Require admin role; verify kudos exists → 404 if not
    - Call `KudosRepository.softDelete(id)`; return 200 `{ "message": "Kudos deleted successfully." }`
    - _Requirements: 6.2_

  - [ ]* 8.9 Write property test for non-published kudos excluded from public feed (Property 12)
    - **Property 12: Non-Published Kudos Are Excluded from the Public Feed**
    - Generate kudos with `is_visible=false` or `deleted_at IS NOT NULL`; assert public feed never includes them regardless of pagination cursor
    - Tag: `// Feature: kudos-feed, Property 12`
    - **Validates: Requirements 6.2, 6.3**

- [ ] 9. Checkpoint — Ensure all API endpoint and moderation tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 10. Kudos Form UI
  - [ ] 10.1 Implement recipient selector component
    - On mount, call `GET /employees/active`; populate dropdown with active employees excluding self
    - On load failure, display error message and retry button; track retry count; after 3 failures replace retry with "contact support" message
    - Record selected employee as recipient; display selected name as confirmed recipient
    - _Requirements: 1.1, 1.2, 1.3, 1.4_

  - [ ] 10.2 Implement message input with live character counter
    - Render text input field; on each keystroke/input event update remaining character count within 100 ms (`280 - message.length`)
    - Enforce 280-character maximum (prevent or reject over-limit input)
    - _Requirements: 2.1, 2.2, 2.3_

  - [ ]* 10.3 Write property test for character counter accuracy (Property 3)
    - **Property 3: Character Counter Accuracy**
    - Generate strings of length 0–280; assert displayed remaining count equals `280 - n` for each
    - Tag: `// Feature: kudos-feed, Property 3`
    - **Validates: Requirements 2.3**

  - [ ] 10.4 Implement submit handler with disable/enable, validation, confirmation, and reset
    - Validate recipient selected and message non-empty before submit; display inline errors without submitting if invalid
    - Disable submit button on request start; re-enable on response or timeout (30 s)
    - On success: display confirmation message, reset recipient and message fields to initial empty state
    - On failure: display error message, suppress confirmation, retain entered recipient and message, allow retry
    - On timeout (30 s): re-enable submit, display timeout error, retain entered data
    - Display rate-limit message with remaining wait time when 429 received
    - Display duplicate message when 409 received
    - Display inappropriate-language validation error (preserving content) when 422 prohibited-terms received
    - Display proxy-relationship message when 403 received
    - _Requirements: 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 7.3, 7.6, 7.9, 7.14_

  - [ ]* 10.5 Write property test for submit button disabled during in-flight request (Property 5)
    - **Property 5: Submit Button Disabled During In-Flight Request**
    - Simulate in-flight state (request sent, response not yet received); assert submit button `disabled = true`
    - Tag: `// Feature: kudos-feed, Property 5`
    - **Validates: Requirements 3.7**

  - [ ]* 10.6 Write property test for form reset after successful submission (Property 6)
    - **Property 6: Form Resets After Successful Submission**
    - Generate valid submissions that succeed; assert recipient field and message field are both empty/reset after success response
    - Tag: `// Feature: kudos-feed, Property 6`
    - **Validates: Requirements 3.3**

- [ ] 11. Feed UI
  - [ ] 11.1 Implement feed polling and reverse-chronological render
    - Poll `GET /kudos/feed` every 5 seconds; merge new entries into the top of the rendered list without full page reload
    - Render entries in reverse-chronological order; display `sender_name`, `recipient_name`, `message`, `created_at` per entry
    - Truncate messages exceeding 280 characters with a "show more" indicator
    - Display empty-state message when feed data array is empty
    - On load failure, display error message and retry option that re-triggers the feed load
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6_

  - [ ] 11.2 Implement "Load more" pagination control
    - Render "Load more" button when `next_cursor` is present in the response
    - On click, fetch next page using `before_id=next_cursor` and append results to the existing list
    - _Requirements: 4.7_

  - [ ] 11.3 Implement unauthenticated redirect guard for feed access
    - Before rendering feed, verify authentication token is present; if not, redirect to login page and display no feed content
    - _Requirements: 5.3, 5.4_

- [ ] 12. Admin Moderation UI
  - [ ] 12.1 Implement admin feed view with status labels and moderation actions
    - Fetch from `GET /kudos/feed/admin`; display all kudos with status labels ("published", "hidden", "pending review") visually distinguishing moderated entries
    - Render "Hide" button per entry (calls `PATCH /kudos/:id/moderate`); render "Delete" button per entry (calls `DELETE /kudos/:id`)
    - On action success, update entry status label in place; on 409 display "already moderated" message
    - _Requirements: 6.1, 6.2, 6.4, 6.9_

  - [ ] 12.2 Implement in-app admin notification display
    - Poll for unread `admin_notifications` (or integrate with admin feed endpoint); surface unread notifications when a kudos reaches pending-review threshold
    - Notification must include kudos identifier and current report count
    - _Requirements: 6.8_

- [ ] 13. Checkpoint — Ensure all frontend and admin UI tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 14. Integration tests
  - [ ]* 14.1 Write integration test for feed polling latency
    - Submit a kudos and verify it appears in `GET /kudos/feed` within 5 seconds
    - _Requirements: 4.4_

  - [ ]* 14.2 Write integration test for admin notification delivery
    - Submit 5 distinct reports on a kudos; verify `admin_notifications` rows are created within 60 seconds
    - _Requirements: 6.8_

  - [ ]* 14.3 Write integration test for DB constraint enforcement
    - Attempt to insert duplicate `(kudos_id, reporter_id)` into `kudos_reports` directly; verify UNIQUE constraint rejects it
    - _Requirements: 6.7_

  - [ ]* 14.4 Write integration test for Redis failover to DB rate-limit table
    - Simulate Redis unavailability; submit kudos and verify rate-limit enforcement still works via `rate_limit_events` table
    - _Requirements: 7.1, 7.2_

- [ ] 15. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP; all 22 design properties are covered by the `*`-marked property-based test sub-tasks
- **Backend stack**: Python, Django + Django REST Framework, PostgreSQL
- **Frontend stack**: React (separate SPA)
- Each property-based test must run a minimum of 100 iterations using **Hypothesis** (Python PBT library) and be tagged `# Feature: kudos-feed, Property N`
- Checkpoints at tasks 5, 9, 13, and 15 ensure incremental validation at each major layer boundary
- The `employees` table is assumed pre-existing; migrations in task 1 only create the six new tables
- Soft-delete (`deleted_at`) is used for `DELETE /kudos/:id`; the API layer sets `deleted_at = NOW()` rather than issuing a physical DELETE
- The prohibited-terms cache (task 4.5) must be initialized before the `POST /kudos` handler is wired (task 6.1)
- Redis sliding-window rate limiter (task 4.1) must be initialized before the validation pipeline (task 6.1)
- Django migrations are used for all schema changes; models are defined in `kudos/models.py`
- DRF serializers handle request/response validation; DRF views/viewsets handle routing
- Redis client: `django-redis` or `redis-py`; JWT auth: `djangorestframework-simplejwt`

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1"] },
    { "id": 1, "tasks": ["1.2", "1.3"] },
    { "id": 2, "tasks": ["2.1", "3.1", "3.2", "3.3"] },
    { "id": 3, "tasks": ["2.2", "2.3", "4.1", "4.3", "4.5", "4.7", "4.9"] },
    { "id": 4, "tasks": ["4.2", "4.4", "4.6", "4.8", "4.10", "6.1"] },
    { "id": 5, "tasks": ["6.2", "6.3", "7.1", "7.5", "7.7", "8.1", "8.5", "8.8"] },
    { "id": 6, "tasks": ["7.2", "7.3", "7.4", "7.6", "7.8", "8.2", "8.3", "8.4", "8.6", "8.7", "8.9"] },
    { "id": 7, "tasks": ["10.1", "10.2", "11.3"] },
    { "id": 8, "tasks": ["10.3", "10.4", "11.1", "11.2", "12.1", "12.2"] },
    { "id": 9, "tasks": ["10.5", "10.6"] },
    { "id": 10, "tasks": ["14.1", "14.2", "14.3", "14.4"] }
  ]
}
```
