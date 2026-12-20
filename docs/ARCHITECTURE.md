# NexTurn: Architecture

Status: **approved 2026-12-19 and implemented**. Related: `DATABASE_DESIGN.md`, `API_DOCUMENTATION.md`, `DEPLOYMENT.md`, `ASSUMPTIONS.md`.

## 1. Overview

```
React + Vite site  --HTTPS/JSON-->  Django REST API  -->  PostgreSQL
(Cloudflare Workers)                 (Render)               (Neon)
                                     |- /admin  Super Admin panel (Django Unfold)
                                     |- /api/docs  Swagger UI
                                     |- Brevo HTTP API (email)
                                     '- Cloudinary (business photos)
```

One Django application with clear internal modules. Microservices would add cost and failure points with no benefit at this size. The API knows nothing about React; it only needs to know the site's address, set by environment variables.

## 2. Technology choices

| Choice | Version | Why |
|---|---|---|
| Python | 3.13 | Minimum required by current Django Unfold; supported by all other packages. |
| Django | 5.2 LTS | Security fixes until April 2028. Django 6.1 is newer, but the sign-in library (Simple JWT) does not yet declare support for 6.x. |
| Django REST Framework | 3.18 | Project requirement. |
| PostgreSQL + psycopg 3 | 17 | Needed for the rule that makes double booking impossible in the database itself. |
| Simple JWT | 5.5 | Token sign-in with rotation and revocation. |
| drf-spectacular | 0.30 | Generates OpenAPI and Swagger from the code. |
| Django Unfold | 0.112 | Super Admin panel. |
| django-filter, django-cors-headers, django-environ, WhiteNoise, Gunicorn | current | Filtering, CORS, settings, static files, web server. |
| django-axes | 9.1 | Locks out password guessing on both the API and the admin panel. |
| django-anymail | 15.3 | Sends through Brevo over HTTPS; Render's free plan blocks SMTP ports. |
| cloudinary | current | Photo storage; Render's free disk is wiped on restart. Local disk is used in development. |
| uv, Ruff, pytest, pytest-django, Docker | current | Project requirement. time-machine is used in tests to control the clock. |

**Not used:** Redis, Celery, WebSockets, Django Channels. Sections 6 and 7 explain why.

## 3. Folder structure

```
NexTurn/
  NEXTURN.mp4, NexTurn_Mobile_Project_Proposal.pdf   (originals, not in any repository)
  Nexturn-react/       the website, its own repository
  backend/             this repository
    README.md  docs/
    manage.py  pyproject.toml  uv.lock  Dockerfile  compose.yaml  .env.example
    config/            settings/{base,local,production,test}.py, urls.py, wsgi.py
    apps/
      common/          shared base models, errors, pagination, permissions
      accounts/        users, sign-in, profile, password reset, email verification
      businesses/      businesses, categories, hours, breaks, closures, settings, members, saved, ratings
      services/        services, service types, professionals, shifts
      appointments/    slots, booking, cancel, reschedule, customers
      queues/          queue days, calls, check-in, walk-ins, wait estimate, tracking
      notifications/   inbox, templates, deliveries, email
      reports/         dashboard, reports, CSV (no tables)
      audit/           activity log
    static/, templates/  admin panel icon and start page
    tests/
```

Each app uses `models.py`, `serializers.py`, `views.py`, `urls.py`, `admin.py`. **Writes with business rules go in `services.py`** (booking, queue actions); complex reads go in `selectors.py`. Simple create/update screens use plain DRF views, with no extra layer.

## 4. Sign-in and permissions

**Sign-in:** email and password. The API returns a 15-minute access token and a 14-day refresh token. Refresh tokens are single-use and are revoked on sign-out and password change.

*Why not cookies?* On free hosting, the site (`*.workers.dev`) and the API (`*.onrender.com`) are different sites. Safari and others block such third-party cookies, so sign-in would break. The trade-off is that a script injection on the site could read tokens, so the access token is short and the frontend should keep it in memory. If both later share one domain, cookies become the better choice.

**Roles:** Super Admin is a platform flag on the user. Other roles are per business, through a membership, so one person can own a salon and be a customer elsewhere.

| Action | Customer | Staff | Reception | Owner |
|---|---|---|---|---|
| Own bookings, saved businesses, ratings | yes | yes | yes | yes |
| View queue and appointments | own booking | own line | all | all |
| Call, recall, start, complete, skip, no-show | - | own line | all | all |
| Check in, walk-in, priority, move to another professional | - | - | yes | yes |
| Start, pause, close queue; post delay | - | - | yes | yes |
| Create, confirm, reject, cancel, reschedule for a customer | - | - | yes | yes |
| Customers, dashboard | - | - | yes | yes |
| Profile, hours, services, staff, settings, templates, members | - | - | - | yes |
| Reports, CSV, full activity log | - | - | - | yes |

Every management URL includes the business. The server first checks membership, then loads records **only through that business**. A record from another business returns 404, so its existence is not revealed.

## 5. Booking rules

A slot is offered when it is within opening hours and the professional's shift, outside breaks and closures, not overlapping another booking, after the minimum lead time (30 min) and within the maximum advance (30 days). Slots are spaced by service duration, as in the video.

Double booking is prevented twice: the server rechecks the slot inside a locked transaction, and a PostgreSQL exclusion constraint rejects overlapping bookings even if code has a bug.

Times are stored in UTC; hours and "today" use the business's time zone.

## 6. Live queue

**Status flow**

```
PENDING -> CONFIRMED -> CHECKED_IN -> CALLED -> IN_SERVICE -> COMPLETED
PENDING -> REJECTED
PENDING / CONFIRMED / CHECKED_IN -> CANCELLED
CALLED / IN_SERVICE -> SKIPPED -> CHECKED_IN (recall) or IN_SERVICE (start)
CALLED -> COMPLETED (when Start was not pressed)
CONFIRMED / CALLED / IN_SERVICE / SKIPPED -> NO_SHOW
SKIPPED -> CANCELLED (by the business)
```
Walk-ins start at CHECKED_IN. Any other change is rejected with a clear error.

**Safe under pressure.** Every queue action locks that business's queue row for the day. If two receptionists press "Call next" together, the second waits, then sees the updated queue. A database rule also allows only one called or in-service customer per professional.

**Order (D5).** At check-in the server stores `queue_at`: for a booking, the later of appointment time and arrival; for a walk-in, the arrival time. The line is sorted by priority, then `queue_at`, then id.

**Wait estimate.** Calculated on the server for each professional's line:
`time left for current customer + service durations ahead + buffer per person + posted delay`.
A booking is never shown a wait that ends before its appointment time. The result is shown as a range (about -15% to +25%, rounded to 5 minutes) and marked approximate. It is never stored, so it cannot go stale.

**Live updates: polling every 10 seconds, with ETag.** Each queue has a version number that rises on every change. If nothing changed, the API replies `304 Not Modified` with no body. *Why not WebSockets?* They need Redis and an always-open server process; the free server has 0.1 CPU and sleeps. WebSockets can be added later without changing the data model.

**Timed rules without workers.** Auto-skip (10 min after a call) is applied when the queue is next read or changed. Queues left open on earlier days are settled when the next queue is started or when an affected customer opens their bookings; `manage.py close_stale_queues` does the same on demand.

## 7. Notifications

| Event | In-app | Email |
|---|---|---|
| Booking confirmed, rejected, rescheduled, cancelled | yes | yes |
| Turn approaching | yes | yes |
| Token called | yes | no (too slow to be useful) |
| Joined the queue (walk-in) | - | yes, if an email was given |
| Queue position updated (at 10 and 5 people ahead) | yes | no |

The notification and its delivery records are saved in the same transaction as the event. Email is sent after the transaction succeeds, with a 5-second limit. **An email failure never fails a booking**; it is recorded and can be resent from the admin panel or with `manage.py resend_failed_emails`. SMS and WhatsApp deliveries are stored as `SIMULATED` and never shown as sent.

## 8. Security

- Object-level checks on the server for every request; frontend checks are never trusted.
- Passwords use Django's hashing and validators; repeated failed sign-ins lock out.
- Rate limits on sign-in, registration, password reset, booking and token lookup.
- Password reset and registration do not reveal whether an email exists.
- Tracking links contain a 256-bit random secret. 24 hours after a visit ends, they show status only.
- CORS allows only listed origins. HTTPS, HSTS and secure admin cookies in production.
- Secrets live only in environment variables. Production refuses to start without them.
- Uploads: JPEG, PNG or WebP, 5 MB maximum, content checked and re-encoded.
- CSV exports neutralize cells that spreadsheet programs would run as formulas.
- Message templates allow only a fixed list of variables.
- Notes may contain symptoms: never emailed, logged, or shown on tracking pages.

## 9. Performance

- List queries load related data up front; tests check query counts on key lists.
- Directory queue summaries come from one grouped query, not one per card.
- Indexes match the real queries (see `DATABASE_DESIGN.md`).
- All lists are paginated.
- One Gunicorn process with 8 threads fits 512 MB and lets rate limits use local memory. Running more than one process later needs a shared cache.

## 10. Free deployment (checked against provider pages, 2026-12-19)

| Part | Choice | Free limits | What it means |
|---|---|---|---|
| API | Render | 512 MB RAM, 0.1 CPU, 750 h/month, 5 GB outbound/month | Sleeps after 15 idle minutes; the next visit takes about a minute |
| Database | Neon | 1 GB, 100 CU-hours (about 400 h active), 5 GB transfer/month; no card; 6 h restore window; no scheduled backups | Sleeps after 5 idle minutes. We need our own backups (`pg_dump`) |
| Website | Cloudflare Workers | 500 builds/month | Good for React + Vite |
| Email | Brevo | 300 emails/day, no card; account needs approval | Without your own domain, the sender is replaced by a Brevo address and mail may reach spam |
| Photos | Cloudinary | 25 credits/month, no card | 1 credit = 1 GB storage or bandwidth |

**Rejected**

| Option | Reason |
|---|---|
| Render Postgres | Free database is deleted after 30 days (plus 14 days' grace) |
| PythonAnywhere | Free web app expires monthly, outbound access is restricted, no PostgreSQL |
| Supabase | Free project pauses after 1 week idle; 500 MB |
| Netlify | 300 credits: about 15 GB or 20 deploys |
| Vercel | Workable backup; check its terms for business use first |
| Resend | Requires a domain you own |

**Honest limit:** this is right for a demo, pilot or portfolio, not for a busy clinic. A queue open on many screens all month can exhaust Neon's hours or Render's 5 GB. Do not keep the server awake with a ping service: it would use up Neon's hours. The first worthwhile paid upgrade is the API server, then the database.

## 11. Risks

| Risk | Handling |
|---|---|
| Frontend source may expect different field names | Screens not in the video will be checked against it; the API is versioned (`/api/v1/`) |
| Cold start of about a minute | Frontend should show a "waking up" message |
| Email in spam | In-app stays the source of truth; invitation links can also be copied; Super Admin can reset passwords |
| Health information in notes | Restricted access; get local legal advice before real patient use |
