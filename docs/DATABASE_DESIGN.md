# NexTurn: Database Design

Status: **implemented**; the migrations are the exact definition.
Every table has `id` (bigint). Tables marked † also have `created_at` and `updated_at`. "Null" means optional. PROTECT = deletion refused while in use; CASCADE = deleted with the parent; SET NULL = link cleared.

## Relationships

```
User --< Membership >-- Business --1 BusinessSettings
                        Business --< OpeningHours, Break, Closure, Invitation, MessageTemplate
                        Business --< Professional >--< Service
                        Business --< BusinessCustomer --< Appointment
                        Business --< QueueDay --< Appointment --1 Review
Professional --< Shift, Break, Closure, Appointment
Appointment --< Notification --< NotificationDelivery
Business --< ActivityLog
```

## accounts

**User** †
| Field | Type | Rules |
|---|---|---|
| email | email | unique, case-insensitive; used to sign in |
| password | hash | |
| full_name | varchar 150 | |
| phone | varchar 20 | blank allowed |
| email_verified_at | datetime | null |
| notify_email, notify_sms, notify_whatsapp | bool | true, false, false |
| is_active, is_staff, is_superuser, last_login | Django | |

In-app notifications are always on. Users with history are deactivated, not deleted (PROTECT).
Simple JWT and django-axes add their own tables for revoked tokens and failed sign-ins.

## businesses

**Category**: name (unique), slug (unique), is_active, sort_order.

**Business** †
| Field | Type | Rules |
|---|---|---|
| name | varchar 150 | |
| slug | slug | unique |
| category | FK Category | PROTECT |
| specialty | varchar 100 | blank |
| description | text | blank |
| phone, email | varchar, email | |
| neighborhood, city, address | varchar | neighborhood may be blank |
| latitude, longitude | decimal | null; both or neither |
| photo | image | blank |
| timezone | varchar 50 | valid IANA name |
| currency | char 3 | ISO code |
| token_prefix | varchar 4 | unique, A-Z |
| status | enum | PENDING, APPROVED, REJECTED, SUSPENDED |
| status_reason | text | blank |
| reviewed_by, reviewed_at | FK User, datetime | null; SET NULL |

Indexes: (status, category), (status, city, neighborhood). Deletion: PROTECT when appointments exist; use SUSPENDED.

**BusinessSettings** (one per business, CASCADE)
| Field | Default | Range |
|---|---|---|
| buffer_minutes | 3 | 0-60 |
| auto_skip_minutes | 10 | 1-120 |
| allow_priority | true | |
| min_lead_minutes | 30 | 0-10080 |
| cancel_window_hours | 2 | 0-168 |
| max_advance_days | 30 | 1-365 |
| allow_walk_ins | true | |
| auto_confirm | true | |
| approaching_tokens | 2 | 1-20 |
| sms_enabled, whatsapp_enabled | false | simulated only |

**Membership** †: user (PROTECT), business (CASCADE), role (OWNER, RECEPTION, STAFF), is_active. Unique (user, business). The last active owner cannot be removed.

**Invitation** †: business (CASCADE), email, role, professional (null, CASCADE), token_hash (unique), invited_by (SET NULL), expires_at (7 days), accepted_at (null). One open invitation per business and email.

**OpeningHours**: business (CASCADE), weekday (0-6), opens_at, closes_at. Unique (business, weekday). Check closes_at > opens_at. No row = closed.

**Break**: business (CASCADE), professional (null = whole business, CASCADE), weekday (null = every day), starts_at, ends_at, label. Check ends_at > starts_at.

**Closure**: business (CASCADE), professional (null = whole business, CASCADE), starts_on, ends_on, reason. Check ends_on >= starts_on. Index (business, starts_on, ends_on).

**SavedBusiness**: user, business (both CASCADE), created_at. Unique (user, business).

**Review** †: appointment (one-to-one, PROTECT), business (CASCADE), rating. Check 1-5. Index (business). The customer is known through the appointment.

## services

**ServiceType**: category (PROTECT), name, is_active. Unique (category, name).

**Service** †: business (CASCADE), service_type (PROTECT), name, description, duration_minutes (check 5-480), price (decimal 10,2, null, >= 0), is_active. Unique (business, name). Index (business, is_active).

**Professional** †: business (CASCADE), user (null, SET NULL; links a login), display_name, title, is_active, services (many-to-many to Service). Unique (business, user) when user is set.

**Shift**: professional (CASCADE), weekday, starts_at, ends_at. Unique (professional, weekday, starts_at). Check ends_at > starts_at.

Services and professionals with appointments are deactivated, not deleted.

## appointments

**BusinessCustomer** †: business (CASCADE), user (null, SET NULL), full_name, phone, email (blank), notes (internal, never shown to the customer). Unique (business, user) when user is set; unique (business, phone) when user is null and phone is not blank. Walk-ins are **not** linked to accounts by matching phone or email, because neither proves identity.

**Appointment** † (bookings and walk-ins)
| Field | Type | Rules |
|---|---|---|
| reference | varchar 12 | unique; `NXT-XXXXXX` or `WLK-XXXXXX`, random |
| tracking_secret | varchar 64 | unique, random 256-bit |
| business | FK | PROTECT |
| queue_day | FK QueueDay | PROTECT |
| token_number | int | unique with queue_day; displayed as `H-109` |
| customer | FK BusinessCustomer | PROTECT |
| service, professional | FK | PROTECT |
| source | enum | ONLINE, RECEPTION, WALK_IN |
| status | enum | see ARCHITECTURE section 6 |
| starts_at, ends_at | datetime | null for walk-ins only; ends_at > starts_at |
| holds_slot | bool | true for bookings; false for walk-ins, and once a checked-in customer moves to another line |
| customer_name, service_name, duration_minutes, price | copies | so later edits do not change history |
| notes | varchar 1000 | blank |
| is_priority, priority_reason | bool, varchar 200 | reason required when true |
| checked_in_at, queue_at, called_at, last_called_at, service_started_at, finished_at | datetime | null. `called_at` is the first call (for reports), `last_called_at` restarts the auto-skip timer |
| approaching_notified_at, notified_ahead | datetime, int | null; prevent duplicate alerts |
| notify_email, notify_sms, notify_whatsapp | bool | copied from the customer, editable on the tracker |
| cancelled_by, cancel_reason | FK User, varchar 200 | null / blank; SET NULL |

Constraints:
- **No double booking:** exclusion on (professional, time range starts_at-ends_at) while `holds_slot` is true, unless CANCELLED, REJECTED or NO_SHOW.
- **One at a time:** unique (professional) while CALLED or IN_SERVICE.
- starts_at is null if and only if source is WALK_IN.

Indexes: (queue_day, professional, status, is_priority, queue_at), (business, starts_at), (business, status), (customer, starts_at).

## queues

**QueueDay** †: business (PROTECT), date, state (NOT_STARTED, OPEN, PAUSED, CLOSED), last_token_number, delay_minutes (0-480), delay_message (varchar 200), delay_posted_at (the delay counts down from here), version, opened_at, closed_at. Unique (business, date). This is the row locked by every queue action; `version` drives live updates.

Numbering starts at 101 each day, matching the style in the video. Moving a booking to another day gives it a new token; moving it within the day keeps it.

## notifications

**Notification**: business (CASCADE), user (null, CASCADE), appointment (CASCADE), event, title, body, created_at, read_at (customer), business_read_at (business). Indexes (user, read_at, created_at), (business, created_at).

**NotificationDelivery** †: notification (CASCADE), channel (IN_APP, EMAIL, SMS, WHATSAPP), status (PENDING, SENT, FAILED, SIMULATED), attempts, error, sent_at. Unique (notification, channel). Index on status for pending and failed rows.

**MessageTemplate** †: business (CASCADE), event, body (max 500). Unique (business, event). No row = default text. Allowed variables: `{business} {token} {source} {link} {wait} {customer} {service} {time}`.

## audit

**ActivityLog** (append-only): business (null, PROTECT), actor (null = system, SET NULL), actor_name (copy), action, appointment (null, SET NULL), message, reason, metadata (JSON), created_at. Indexes (business, created_at), (appointment). Read-only in the admin panel. Notes and contact details are never written here.
