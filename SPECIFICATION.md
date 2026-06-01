# Kudos Feed - Technical Specification

> "The backend already has the models and repositories implemented. Let me check the existing views and URLs, then continue with the implementation. The backend services are already implemented. Now let me create the API views and URLs to complete the backend implementation. Now let me create the frontend components. First, let me check the frontend structure. Now let me create the database migrations and run them. Continue from where you stopped from here"

---

## Table of Contents

1. [Functional Requirements](#functional-requirements)
2. [Technical Design](#technical-design)
3. [Security Rules](#security-rules)
4. [Deployment Notes](#deployment-notes)

---

## Functional Requirements

### User Stories

| ID | User Story | Priority |
|---|---|---|
| US-001 | As an employee, I want to select a colleague from a list, so that I can direct my recognition to the right person. | High |
| US-002 | As an employee, I want to write a short message to accompany my kudos, so that I can express specific appreciation. | High |
| US-003 | As an employee, I want to submit my kudos, so that my recognition is recorded and shared with the team. | High |
| US-004 | As an employee, I want to view a public feed of kudos on the dashboard, so that I can celebrate my colleagues' recognition. | High |
| US-005 | As an admin, I want to moderate kudos content, so that I can maintain a respectful and appropriate recognition environment. | High |
| US-006 | As an admin, I want the kudos system to prevent abusive submission patterns, so that the feed remains authentic. | Medium |

### Validation Rules

| Rule | Field | Constraint | Error Message |
|---|---|---|---|
| V-001 | Message | Required, non-empty | "Message cannot be empty or whitespace only." |
| V-002 | Message | Max 280 characters | "Message exceeds 280 characters." |
| V-003 | Recipient | Must be active employee | "Recipient not found or inactive." |
| V-004 | Recipient | Cannot be self | "Cannot send kudos to yourself." |
| V-005 | Recipient | Cannot be proxy relationship | "Submission not permitted." |
| V-006 | Rate Limit | Max 10 submissions per 60 minutes | "Rate limit exceeded. Please wait X seconds and try again." |
| V-007 | Duplicate | Same sender/recipient/message within 5 minutes | "Duplicate submission." |
| V-008 | Prohibited Terms | Must not contain blocked terms | "Message contains inappropriate language." |
| V-009 | Coordinated Pattern | Max 5 distinct recipients per 10 minutes | "Too many requests. Please wait X seconds and try again." |

### Admin Moderation

| Action | Endpoint | Permission | Description |
|---|---|---|---|
| Hide Kudos | `PATCH /api/kudos/:id/moderate` | Admin only | Sets `is_visible=false`, records moderator info |
| Delete Kudos | `DELETE /api/kudos/:id` | Admin only | Soft-delete by setting `deleted_at` |
| Report Kudos | `POST /api/kudos/:id/report` | Authenticated users | Triggers admin notification at 5+ reports |

---

## Technical Design

### Database Schema

#### Main Tables

| Table | Description | Key Fields |
|---|---|---|
| `kudos` | Central kudos table with moderation tracking | `id`, `sender_id`, `recipient_id`, `message`, `created_at`, `is_visible`, `moderated_by`, `moderated_at`, `reason_for_moderation`, `deleted_at` |
| `kudos_reports` | Tracks user-submitted reports | `id`, `kudos_id`, `reporter_id`, `reported_at` |
| `prohibited_terms` | Configurable blocked terms/regex | `id`, `term`, `is_regex`, `created_by`, `created_at`, `is_active` |
| `proxy_relationships` | Admin-configured proxy pairs | `id`, `principal_id`, `proxy_id`, `created_by`, `created_at`, `is_active` |
| `abuse_suspension_log` | Coordinated pattern detection records | `id`, `sender_id`, `detected_at`, `suspended_until`, `recipient_ids`, `is_reviewed` |
| `admin_notifications` | Admin notifications for pending-review kudos | `id`, `recipient_id`, `kudos_id`, `report_count`, `created_at`, `read_at` |
| `rate_limit_events` | PostgreSQL fallback for rate limiting | `id`, `sender_id`, `occurred_at` |

#### Status Mapping

| Status | `is_visible` | `moderated_by` | `deleted_at` | Notes |
|---|---|---|---|---|
| published | `true` | `NULL` | `NULL` | Normal, visible entry |
| hidden | `false` | `<admin_id>` | `NULL` | Admin-hidden with reason |
| pending_review | `true` | `NULL` | `NULL` | Auto-flagged at 5+ reports |
| deleted | — | — | `<timestamp>` | Soft-deleted |

### API Endpoints

| Method | Endpoint | Auth | Permission | Description |
|---|---|---|---|---|
| POST | `/api/kudos` | Required | Any authenticated | Submit a new kudos (10-step validation) |
| GET | `/api/kudos/feed` | Required | Any authenticated | Public feed (paginated, 50 entries) |
| GET | `/api/kudos/feed/admin` | Required | Admin only | Admin feed with status labels |
| GET | `/api/employees/active` | Required | Any authenticated | Active employee list (excludes self) |
| POST | `/api/kudos/:id/report` | Required | Any authenticated | Report a kudos entry |
| PATCH | `/api/kudos/:id/moderate` | Required | Admin only | Hide a kudos |
| DELETE | `/api/kudos/:id` | Required | Admin only | Delete a kudos |

### Frontend Components

| Component | File | Description |
|---|---|---|
| `KudosForm` | `src/components/KudosForm.js` | Recipient selector, message input, validation, error handling |
| `KudosFeed` | `src/components/KudosFeed.js` | Feed display, 5-second polling, pagination, admin actions |
| `KudosDashboard` | `src/components/KudosDashboard.js` | Main layout, auth check, user info |
| `kudosService` | `src/services/kudosService.js` | API service layer with axios interceptors |

### Data Flow

```
User → KudosForm → API Validation Pipeline → Database
                    ↓
            [10 validation steps]
                    ↓
            Abuse Prevention Service
                    ↓
            Moderation Repository
```

---

## Security Rules

### Authentication

- All endpoints require JWT Bearer token in `Authorization` header
- Token must be valid and not expired
- User must be active (`is_active = true`)

### Authorization

| Endpoint | Required Role | Error on Failure |
|---|---|---|
| Admin endpoints | `is_staff = true` | HTTP 403 Forbidden |
| User endpoints | Any authenticated | HTTP 401 Unauthorized |

### Input Validation

- All user inputs are validated server-side
- SQL injection prevention via Django ORM
- XSS prevention via Django template escaping
- Rate limiting prevents brute-force attacks

### Content Moderation

- Admins can hide kudos with a reason (stored in `reason_for_moderation`)
- Hidden kudos are invisible to regular users
- Admins can see all kudos with status badges
- Auto-pending-review at 5+ reports triggers admin notification

---

## Deployment Notes

### Prerequisites

- Python 3.11+
- PostgreSQL 14+
- Redis 6+ (for rate limiting)
- Node.js 18+ (for frontend)

### Database Setup

```bash
# Create database and user
psql -U postgres
CREATE DATABASE kudos_db;
CREATE USER kudos_user WITH PASSWORD 'your_password';
GRANT ALL PRIVILEGES ON DATABASE kudos_db TO kudos_user;

# Run migrations
cd backend
python manage.py makemigrations kudos
python manage.py migrate
```

### Environment Variables

```bash
# Backend (.env)
SECRET_KEY=your-secret-key
DEBUG=False
DB_NAME=kudos_db
DB_USER=kudos_user
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=5432
REDIS_URL=redis://localhost:6379/0
CORS_ALLOWED_ORIGINS=http://localhost:3000

# Frontend (.env)
REACT_APP_API_URL=http://localhost:8000/api
```

### Running the Application

```bash
# Backend
cd backend
python manage.py runserver

# Frontend
cd frontend
npm install
npm start
```

### Current Status

> **Note:** Database migrations have been created but cannot be run without PostgreSQL credentials. All code is ready to be deployed once database access is available.

---

## Files Created

### Backend
- `backend/kudos/views.py` - API views (7 endpoints)
- `backend/kudos/urls.py` - URL routing
- `backend/kudos_project/urls.py` - Project URL configuration

### Frontend
- `frontend/package.json` - Dependencies
- `frontend/public/index.html` - HTML template
- `frontend/public/manifest.json` - PWA manifest
- `frontend/src/index.js` - Entry point
- `frontend/src/index.css` - Global styles
- `frontend/src/api.js` - API client with auth interceptors
- `frontend/src/services/kudosService.js` - Service layer
- `frontend/src/components/KudosForm.js` - Kudos submission form
- `frontend/src/components/KudosFeed.js` - Feed display component
- `frontend/src/components/KudosDashboard.js` - Main dashboard
- `frontend/src/App.js` - App component
- `frontend/src/App.css` - App styles

---

## Next Steps

1. Configure PostgreSQL with credentials
2. Run database migrations
3. Set up environment variables
4. Deploy backend to server
5. Deploy frontend to hosting
6. Configure CORS and SSL
7. Test all functionality
8. Configure admin users in database
