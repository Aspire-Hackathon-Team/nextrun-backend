# NexTurn: API Documentation

For the frontend developer. It lists every endpoint with access, input and errors (sections 1-9), how to use the API from React (section 10), all fixed values (section 11) and real example replies (section 12).

You can try every endpoint on the Swagger page at `/api/docs/` (OpenAPI file: `/api/schema/`).

| | Local | Online |
|---|---|---|
| Base address | `http://localhost:8000/api/v1` | `https://<name>.onrender.com/api/v1` |

**Quick start**
```bash
curl -X POST http://localhost:8000/api/v1/auth/login/ -H "Content-Type: application/json" \
     -d '{"email": "you@example.com", "password": "your-password"}'
curl http://localhost:8000/api/v1/me/ -H "Authorization: Bearer <access>"
```

## 1. Conventions

- Every address ends with a slash: `/appointments/`, not `/appointments`. Fields marked * are required.
- Base URL `/api/v1/`. JSON, `snake_case`. Photos use `multipart/form-data`.
- Sign-in header: `Authorization: Bearer <access>`.
- Times are ISO 8601 with offset. Money is a string (`"45.00"`) plus the business currency.
- Lists: `?page=1&page_size=20` (max 100) returns `{count, next, previous, results}`. These are plain arrays without pages: categories, neighborhoods, professionals of a service, opening hours and message templates.
- **Who:** P public, C signed-in user, T staff (own line only), R reception, O owner. R includes O.
- Success codes: 200 read/update/action, 201 created, 204 deleted.

Errors always look like this:
```json
{"error": {"code": "slot_unavailable", "message": "This time is no longer available.", "fields": {}}}
```

| Status | Meaning |
|---|---|
| 400 | `validation_error`, with messages per field |
| 401 | `not_authenticated`, `token_invalid` (invalid or expired: call refresh), `invalid_credentials` |
| 403 | `permission_denied` (member, but role not allowed) |
| 404 | `not_found`, also used for another business's data |
| 409 | conflict with current state; codes are listed per endpoint. `business_not_active`: pending, rejected or suspended. `changed_meanwhile`: reload and try again |
| 429 | `rate_limited`, with `Retry-After` |

These apply everywhere; tables list only extra errors.

## 2. Accounts

| Endpoint | Purpose | Who | Input | Returns / errors |
|---|---|---|---|---|
| POST `/auth/register/` | Create account | P | full_name*, email*, phone, password* (min 10 characters) | 201 message. The same reply is given if the email exists (the owner is emailed instead) |
| POST `/auth/login/` | Sign in | P | email*, password* | access, refresh, user (with memberships); 401; 429 when locked |
| POST `/auth/refresh/` | New tokens | P | refresh* | access, refresh; 401 if used or revoked |
| POST `/auth/logout/` | Sign out | C | refresh* | 204 |
| POST `/auth/verify-email/` | Confirm email | P | token* | 200; 400 |
| POST `/auth/resend-verification/` | Send again | C | - | 200 |
| POST `/auth/password/forgot/` | Request reset | P | email* | Always 200 |
| POST `/auth/password/reset/` | Set new password | P | uid*, token*, new_password* | 200; 400 |
| POST `/auth/password/change/` | Change password | C | current_password*, new_password* | new tokens; other sessions end |
| GET, PATCH `/me/` | Profile and alert settings | C | full_name, phone, notify_* | user, memberships |
| POST `/me/email/` | Change email | C | new_email*, password* | 200; applies after the new address is confirmed |
| GET `/me/saved-businesses/` | Saved locations | C | - | business cards |
| PUT, DELETE `/me/saved-businesses/{slug}/` | Save / remove | C | - | 204 |
| POST `/invitations/accept/` | Join a business | C | token* | membership; 400; 403 `wrong_account` if the account email differs |

## 3. Public directory

| Endpoint | Purpose | Who | Input | Returns / errors |
|---|---|---|---|---|
| GET `/stats/` | Home page counters | P | - | active_locations, guests_in_queue |
| GET `/categories/` | Categories with counts and service types | P | - | list |
| GET `/businesses/` | Search | P | search, category, neighborhood, city, service_type, ordering (rating, waiting, name) | cards: photo, rating (null = show "New"), rating_count, and `live`: is_open, queue_state, waiting_count, wait (shortest line, or null), serving_tokens |
| GET `/businesses/neighborhoods/` | Filter options | P | category | list |
| GET `/businesses/{slug}/` | Details | P | - | profile, hours, services, professionals, live summary |
| GET `/businesses/{slug}/services/{id}/professionals/` | Who offers a service | P | - | professionals with shifts |
| GET `/businesses/{slug}/slots/` | Times for one day | P | service*, professional*, date* | slots with `available` and `reason` (PASSED, BOOKED, BREAK, TOO_SOON); day `closed_reason` |

Only APPROVED businesses appear.

## 4. Customer bookings

| Endpoint | Purpose | Who | Input | Returns / errors |
|---|---|---|---|---|
| GET `/appointments/` | My bookings | C | tab (upcoming, completed, cancelled), search | list |
| POST `/appointments/` | Book | C | business*, service*, professional*, starts_at*, full_name*, phone*, notes | 201 booking with reference, token, tracking_url; 409 `slot_unavailable`, `business_closed`, `outside_booking_window` |
| GET `/appointments/{reference}/` | One booking | C | - | booking, can_change (cancel or reschedule), can_rate |
| POST `/appointments/{reference}/cancel/` | Cancel | C | reason | 409 `cancel_window_passed`, `invalid_status` |
| POST `/appointments/{reference}/reschedule/` | Move | C | starts_at*, professional | 409 as for Book, plus `cancel_window_passed`, `invalid_status` |
| PUT `/appointments/{reference}/rating/` | Rate 1-5 | C | rating* | 409 `visit_not_completed` |

Confirmation and contact emails use the account's email; it is not typed per booking.

## 5. Tracking

| Endpoint | Purpose | Who | Input | Returns / errors |
|---|---|---|---|---|
| GET `/track/lookup/` | Typed token, today only | P | token* | token, business name, status, queue_state, people_ahead, wait, serving_token. Never name, service or phone |
| GET `/track/{secret}/` | Full tracker | P | `If-None-Match` | booking, stage, progress, wait range, queue state, delay, anonymous snapshot, updated_at; `ETag`; 304 if unchanged |
| PATCH `/track/{secret}/preferences/` | Alerts for this visit | P | notify_email, notify_sms, notify_whatsapp | preferences and `simulated_channels`. The phone number is shown but cannot be changed through a shared link |

Before check-in, `people_ahead` means "if you checked in now". For a future day, only the appointment time is shown.

## 6. Notifications (customer)

| Endpoint | Purpose | Who | Input | Returns |
|---|---|---|---|---|
| GET `/notifications/` | Inbox | C | event, unread | list, unread_count |
| POST `/notifications/{id}/read/` | Mark one read | C | - | 204 |
| POST `/notifications/read-all/` | Mark all read | C | - | 204 |

## 7. Business registration

| Endpoint | Purpose | Who | Input | Returns / errors |
|---|---|---|---|---|
| POST `/business-applications/` | Apply; applicant becomes owner | C, verified email | name*, category*, phone*, email*, city*, address*, timezone*, currency*, token_prefix*, specialty, description, neighborhood | 201, status PENDING; 403 `email_not_verified` |
| GET `/business-applications/` | My applications | C | - | status and reason |

An owner can set up a pending business. It is hidden and cannot take bookings until approved in the admin panel.

## 8. Business management: `/manage/{slug}/...`

### Setup
| Endpoint | Purpose | Who | Input | Extra errors |
|---|---|---|---|---|
| GET, PATCH `profile/` | Profile | R reads, O edits | business fields except status | |
| PUT, DELETE `photo/` | Cover photo | O | file* | 400 for wrong type or size |
| GET, PUT `opening-hours/` | Full week | R reads, O edits | list of weekday, opens_at, closes_at | |
| GET, POST `breaks/`; PATCH, DELETE `breaks/{id}/` | Breaks | R reads, O edits | professional, weekday, starts_at*, ends_at*, label | |
| GET, POST `closures/`; PATCH, DELETE `closures/{id}/` | Holidays, leave | R reads, O edits | professional, starts_on*, ends_on*, reason | Reply lists bookings affected; they are not cancelled silently |
| GET, PATCH `settings/` | Queue, booking, notification rules | R reads, O edits | settings fields | |
| GET, POST `services/`; GET, PATCH, DELETE `services/{id}/` | Services | R reads, O edits | name*, service_type*, duration_minutes*, price, description, is_active, professional_ids | 409 `in_use` on delete |
| GET, POST `professionals/`; GET, PATCH, DELETE `professionals/{id}/` | Staff page | R reads, O edits | display_name*, title, service_ids, shifts, is_active | 409 `in_use` on delete |
| GET `members/`; PATCH, DELETE `members/{id}/` | Logins and roles | O | role, is_active, professional (links a login to a line) | 409 `last_owner`, `already_linked`. DELETE removes access but keeps history |
| GET, POST `invitations/`; DELETE `invitations/{id}/` | Invite | O | email*, role*, professional | 201 includes a link the owner can copy, shown once; 409 `already_member`, `already_linked` |
| GET `message-templates/`; PUT, DELETE `message-templates/{event}/` | Message text | O | body* | 400 for unknown variables. DELETE restores the default |

### Appointments and customers
| Endpoint | Purpose | Who | Input | Extra errors |
|---|---|---|---|---|
| GET `appointments/` | Table and calendar | T, R | search, status, source, professional, date_from, date_to, ordering | |
| POST `appointments/` | Book for a customer | R | customer_id or full_name* and phone*; email, service*, professional*, starts_at*, notes | 409 as for Book |
| GET `appointments/{reference}/` | Details drawer | T, R | - | T gets no contact details and no tracking link |
| POST `appointments/{reference}/confirm/`, `reject/` | Decide a pending booking | R | reason (reject) | 409 `invalid_status` |
| POST `appointments/{reference}/cancel/`, `reschedule/` | On the customer's behalf | R | reason; starts_at*, professional | 409. The cancel window does not apply to the business |
| GET `customers/`, `customers/{id}/` | Customers; one customer also has `visits` | R | search | |
| POST `customers/` | Add a customer | R | full_name*, phone*, email, notes | |
| PATCH `customers/{id}/` | Edit | R | full_name, phone, email, notes | If `has_account` is true, only `notes` can change |

### Live queue
| Endpoint | Purpose | Who | Input | Extra errors |
|---|---|---|---|---|
| GET `queue/` | Today's board | T, R | source, professional, `If-None-Match` | state, counters, current token per professional, waiting rows; ETag / 304 |
| POST `queue/start/`, `pause/`, `resume/`, `close/` | Queue state | R | reason | 409 `invalid_queue_state`. Start also reopens a closed queue. Close: 409 `line_not_empty`, `bookings_remaining`; it marks missed bookings as no-show |
| POST `queue/delay/` | Post or clear delay | R | minutes*, message | |
| POST `queue/walk-ins/` | Add walk-in | R | full_name*, phone*, email, service*, professional*, is_priority, priority_reason, notes, notify_* | 409 `walk_ins_disabled`, `priority_disabled`, `business_closed` |
| POST `queue/check-in/` | Scan QR or press button | R | secret (or the full link from the QR code) or reference* | 409 `not_today`, `already_checked_in`, `invalid_status`, `queue_not_open` |
| POST `queue/call-next/` | Call next in one line | T, R | professional* | 409 `line_empty`, `professional_busy`, `queue_not_open` |
| POST `queue/{reference}/recall/` | Announce again, or return a skipped customer to the line | T, R | - | 409 `invalid_status` |
| POST `queue/{reference}/start/`, `complete/`, `skip/`, `no-show/` | Move the visit on | T, R | reason (skip, no-show) | 409 `invalid_status`, `professional_busy` (start), `too_early` (no-show before the appointment time) |
| POST `queue/{reference}/priority/` | Set or remove priority | R | is_priority*, reason* | 409 `priority_disabled` |
| POST `queue/{reference}/transfer/` | Move to another professional | R | professional*, reason* | 409 `invalid_status`, `same_professional`, `slot_unavailable`; 400 if they do not offer the service |

### Insight
| Endpoint | Purpose | Who | Input |
|---|---|---|---|
| GET `dashboard/` | Counters, charts, upcoming, staff availability, recent activity | R | range (today, 7d, 30d) |
| GET `reports/` | Visits, source, completion rate, average wait and service time, peak hours, per professional | O | date_from*, date_to* (max 366 days) |
| GET `reports/export/` | Same period as CSV | O | date_from*, date_to* |
| GET `activity/` | Activity log | O | action, actor, date_from, date_to |
| GET `notifications/`; POST `notifications/{id}/read/`, `notifications/read-all/` | Business inbox with delivery status | R | event, channel, unread |

### Using the live queue correctly
1. `call-next` sets the visit to CALLED and starts the auto-skip timer (10 minutes by default).
2. Press `start` when the customer arrives. **The video shows no Start button.** Without it, a customer being served for longer than the timer would be skipped.
3. `complete` ends the visit. It also works directly from CALLED. If a visit was skipped while the customer was there, `start` brings it back.

## 9. System

| Endpoint | Purpose | Who |
|---|---|---|
| GET `/health/` | Server and database check | P |
| GET `/api/schema/`, `/api/docs/` | OpenAPI and Swagger | P |
| `/admin/` | Django Unfold panel | Super Admin |

**Super Admin panel:** approve, reject or suspend businesses with a reason; manage users, categories and service types; search appointments; view deliveries and the activity log; platform dashboard.

## 10. Connecting the React website

- Keep the API address in one variable, for example `VITE_API_URL=https://your-api.onrender.com/api/v1`.
- Its address must be listed in the API's `CORS_ALLOWED_ORIGINS` and `FRONTEND_BASE_URL`.
- Keep the access token in memory. On 401 `token_invalid`, call refresh once, **save the new refresh token**, and repeat the request. Let only one refresh run at a time, because each refresh token works once.
- For the tracker and the queue board, ask every 10 seconds while the page is visible. Browsers send `If-None-Match` by themselves when the normal cache is on.
- Show `message` to the user and use `code` in the program. Place `fields` next to form inputs.
- Times include their offset. Show them in the business's `timezone`.
- These pages receive links from emails and QR codes: `/track/{secret}`, `/verify-email?token=`, `/reset-password?uid=&token=`, `/invitations/accept?token=`. The paths can be changed with environment variables.
- Show a "waking up" message if the first request takes long (free hosting sleeps).
- Create the QR code in the browser from `tracking_url`.
- Hide what a role cannot use, but do not rely on it: the API checks every request again.
- Take the business slug, role, time zone and currency from `user.memberships`. One person can have several.

The website already does this. Look here first:

| File in `Nexturn-react` | Job |
|---|---|
| `src/api/client.ts` | Base address, sign-in header, one shared refresh, repeat after 401 |
| `src/api/session.ts` | Keeps the tokens |
| `src/api/errors.ts` | `errorText(error)` and `fieldErrors(error)` |
| `src/api/customer.ts` | Hooks for the customer pages |
| `src/api/workspace.ts` | `useManage('services/')` reads and `useManageAction()` writes under `/manage/{slug}/` |

## 11. Fixed values

| Field | Values |
|---|---|
| Visit `status` | `PENDING` (business must confirm), `CONFIRMED`, `CHECKED_IN` (waiting), `CALLED`, `IN_SERVICE`, `SKIPPED`, `COMPLETED`, `CANCELLED`, `REJECTED`, `NO_SHOW` |
| Visit `source` | `ONLINE`, `RECEPTION`, `WALK_IN` |
| Queue `state` / `queue_state` | `NOT_STARTED`, `OPEN`, `PAUSED`, `CLOSED` |
| `role` | `OWNER`, `RECEPTION`, `STAFF` |
| `business_status` | `PENDING`, `APPROVED`, `REJECTED`, `SUSPENDED` |
| Delivery `channel` | `IN_APP`, `EMAIL`, `SMS`, `WHATSAPP` |
| Delivery `status` | `PENDING`, `SENT`, `FAILED`, `SIMULATED` (SMS and WhatsApp: nothing was really sent) |
| Notification `event` | `BOOKING_RECEIVED`, `BOOKING_CONFIRMED`, `BOOKING_REJECTED`, `RESCHEDULED`, `CANCELLED`, `QUEUE_JOINED`, `QUEUE_POSITION`, `TURN_APPROACHING`, `TOKEN_CALLED` |
| `weekday` | 0 = Monday ... 6 = Sunday |

**Which action is possible in which status**

| Action | Allowed from |
|---|---|
| Confirm, reject | PENDING |
| Check in | CONFIRMED, today only |
| Recall, start | CALLED, SKIPPED |
| Complete | CALLED, IN_SERVICE |
| Skip | CALLED, IN_SERVICE |
| No-show | CONFIRMED (after the appointment time), CALLED, IN_SERVICE, SKIPPED |
| Priority, move to another professional | CONFIRMED, CHECKED_IN, SKIPPED |
| Reschedule | PENDING, CONFIRMED |
| Cancel by the customer | PENDING, CONFIRMED, inside the cancel window (`can_change` tells you) |
| Cancel by the business | PENDING, CONFIRMED, CHECKED_IN, SKIPPED |

**Limits of settings:** buffer_minutes 0-60, auto_skip_minutes 1-120, min_lead_minutes 0-10080, cancel_window_hours 0-168, max_advance_days 1-365, approaching_tokens 1-20. Photos: JPEG, PNG or WebP up to 5 MB, form field `file`.

## 12. Example replies

Field names are taken from the running API; the values are test data. Lists are shortened to one item, and secrets are replaced.

### POST `/auth/login/`
`PATCH /me/` returns the same `user` object.
```json
{
  "access": "<token>", "refresh": "<token>",
  "user": {
    "id": 2, "email": "owner@example.com", "email_verified": true, "full_name": "Olivia Owner",
    "phone": "+923001234567", "notify_email": true, "notify_sms": false, "notify_whatsapp": false,
    "memberships": [
      {
        "business": "smile-dental", "business_name": "Smile Dental", "business_status": "APPROVED",
        "role": "OWNER", "timezone": "Asia/Karachi", "currency": "PKR"
      }
    ]
  }
}
```

### GET `/categories/`
```json
[
  {
    "name": "Doctors & Clinics", "slug": "clinics", "business_count": 1,
    "service_types": [{"id": 1, "name": "Aesthetics"}]
  }
]
```

### GET `/businesses/` (one card)
`rating` null means: show "New". `wait` null means: no estimate. Saved businesses use the same card.
```json
{
  "slug": "smile-dental", "name": "Smile Dental", "category": "clinics",
  "specialty": "Family dentistry", "neighborhood": "Clifton", "city": "Karachi", "photo": null,
  "rating": null, "rating_count": 0,
  "live": {
    "is_open": true, "queue_state": "OPEN", "waiting_count": 2, "serving_tokens": ["SD-102"],
    "wait": {"min_minutes": 25, "max_minutes": 45}
  }
}
```

### GET `/businesses/{slug}/`
All fields of the card, and:
```json
{
  "description": "A friendly place.", "phone": "+923011234567", "email": "shop@example.com",
  "address": "12 Main Road", "latitude": null, "longitude": null, "timezone": "Asia/Karachi",
  "currency": "PKR",
  "opening_hours": [{"weekday": 0, "opens_at": "09:00:00", "closes_at": "18:00:00"}],
  "services": [
    {
      "id": 1, "name": "Checkup", "description": "", "service_type": "Aesthetics",
      "duration_minutes": 30, "price": "1500.00"
    }
  ],
  "professionals": [
    {
      "id": 1, "display_name": "Dr. Ayesha", "title": "Dentist", "service_ids": [1],
      "shifts": [{"weekday": 0, "starts_at": "09:00:00", "ends_at": "17:00:00"}]
    }
  ],
  "booking_rules": {"min_lead_minutes": 0, "max_advance_days": 30, "cancel_window_hours": 2, "auto_confirm": true}
}
```

### GET `/businesses/{slug}/slots/?service=2&professional=1&date=2027-01-05`
Send `starts_at` of a free slot unchanged when you book. `closed_reason` is empty on open days.
```json
{
  "date": "2027-01-05", "timezone": "Asia/Karachi", "closed_reason": "", "available_count": 12,
  "slots": [
    {
      "starts_at": "2027-01-05T10:00:00+05:00", "ends_at": "2027-01-05T10:45:00+05:00",
      "available": true, "reason": ""
    }
  ]
}
```

### POST `/appointments/` and GET `/appointments/`: a visit of the customer
For walk-ins `starts_at` and `ends_at` are null.
```json
{
  "reference": "NXT-D3D5RW", "token": "SD-101", "status": "CONFIRMED", "source": "ONLINE",
  "date": "2027-01-05", "starts_at": "2027-01-05T05:00:00Z", "ends_at": "2027-01-05T05:30:00Z",
  "customer_name": "Cora Customer", "service": {"id": 1, "name": "Checkup"},
  "professional": {"id": 1, "display_name": "Dr. Ayesha", "title": "Dentist"},
  "duration_minutes": 30, "price": "1500.00", "notes": "", "cancel_reason": "",
  "tracking_url": "https://<site>/track/<secret>", "created_at": "2027-01-04T10:11:05Z",
  "business": {
    "slug": "smile-dental", "name": "Smile Dental", "address": "12 Main Road", "city": "Karachi",
    "phone": "+923011234567", "timezone": "Asia/Karachi", "currency": "PKR"
  },
  "rating": null, "can_change": true, "can_rate": false
}
```

### GET `/track/lookup/?token=SD-101`
Anonymous: no name, service or phone.
```json
{
  "token": "SD-101", "business": "Smile Dental", "business_slug": "smile-dental",
  "status": "CHECKED_IN", "queue_state": "OPEN", "serving_token": null, "people_ahead": 0,
  "wait": {"min_minutes": 25, "max_minutes": 45}
}
```

### GET `/track/{secret}/`
All fields of the lookup, and:
```json
{
  "date": "2027-01-05", "stage": "WAITING", "progress": 60, "delay_minutes": 0,
  "delay_message": "",
  "visit": {
    "reference": "NXT-D3D5RW", "source": "ONLINE", "customer_name": "Cora Customer",
    "phone": "+923001234567", "service": "Checkup", "professional": "Dr. Ayesha",
    "starts_at": "2027-01-05T05:00:00Z"
  },
  "location": {
    "slug": "smile-dental", "name": "Smile Dental", "address": "12 Main Road", "city": "Karachi",
    "phone": "+923011234567", "timezone": "Asia/Karachi"
  },
  "snapshot": [{"position": 1, "is_you": true, "is_priority": false, "status": "CHECKED_IN"}],
  "preferences": {
    "notify_email": true, "notify_sms": false, "notify_whatsapp": false,
    "simulated_channels": ["sms", "whatsapp"]
  },
  "updated_at": "2027-01-05T05:01:58Z"
}
```

### GET `/notifications/`
The list also has `unread_count` next to `count`.
```json
{
  "id": 18, "event": "TURN_APPROACHING", "title": "Your turn is approaching",
  "body": "Smile Dental: your turn is approaching...", "business": "Smile Dental",
  "reference": "NXT-D3D5RW", "created_at": "2027-01-05T05:11:31Z", "read_at": null
}
```

### GET `/manage/{slug}/appointments/`: a visit seen by the business
The same visit fields as for the customer (without `business`, `rating`, `can_change`, `can_rate`), and these. For STAFF, `customer` and `tracking_url` are null.
```json
{
  "customer": {"id": 5, "full_name": "Cora Customer", "phone": "+923001234567", "email": "cust@example.com"},
  "is_priority": false, "priority_reason": "", "checked_in_at": null, "called_at": null,
  "service_started_at": null, "finished_at": null
}
```

### GET `/manage/{slug}/queue/`
`current`, `waiting`, `skipped` and `expected` hold visits as above. Waiting visits also have `people_ahead` and `wait`.
```json
{
  "queue": {
    "date": "2027-01-05", "state": "OPEN", "delay_minutes": 0, "delay_message": "",
    "delay_posted_at": null, "opened_at": "2027-01-05T04:00:14Z", "closed_at": null
  },
  "counts": {
    "waiting": 2, "waiting_booked": 1, "waiting_walk_in": 1, "expected": 0, "completed": 2,
    "skipped": 0, "no_show": 0
  },
  "lines": [
    {
      "professional": {"id": 1, "display_name": "Dr. Ayesha", "title": "Dentist"}, "waiting": 1,
      "next_wait": {"min_minutes": 25, "max_minutes": 45}
    }
  ],
  "current": [], "waiting": [], "skipped": [], "expected": []
}
```

### GET `/manage/{slug}/customers/`
```json
{
  "id": 5, "full_name": "Cora Customer", "phone": "+923001234567", "email": "cust@example.com",
  "notes": "", "has_account": true, "visit_count": 1, "last_visit": "2027-01-05"
}
```

### GET `/manage/{slug}/profile/`
`slug`, `photo`, `status`, `status_reason` and `created_at` cannot be changed here. `/business-applications/` returns the same object.
```json
{
  "slug": "smile-dental", "name": "Smile Dental", "category": "clinics",
  "specialty": "Family dentistry", "description": "", "phone": "+923011234567",
  "email": "shop@example.com", "neighborhood": "Clifton", "city": "Karachi",
  "address": "12 Main Road", "latitude": null, "longitude": null, "photo": null,
  "timezone": "Asia/Karachi", "currency": "PKR", "token_prefix": "SD", "status": "APPROVED",
  "status_reason": "", "created_at": "2027-01-01T08:00:00Z"
}
```

### GET `/manage/{slug}/settings/`
```json
{
  "buffer_minutes": 5, "auto_skip_minutes": 10, "allow_priority": true, "min_lead_minutes": 0,
  "cancel_window_hours": 2, "max_advance_days": 30, "allow_walk_ins": true, "auto_confirm": true,
  "approaching_tokens": 2, "sms_enabled": false, "whatsapp_enabled": false
}
```

### GET `/manage/{slug}/services/`
Send `service_type` as an id from `/categories/` that belongs to the category of the business.
```json
{
  "id": 1, "name": "Checkup", "description": "", "service_type": 1,
  "service_type_name": "Aesthetics", "duration_minutes": 30, "price": "1500.00", "is_active": true,
  "professional_ids": [1]
}
```

### GET `/manage/{slug}/professionals/`
```json
{
  "id": 1, "display_name": "Dr. Ayesha", "title": "Dentist", "is_active": true, "service_ids": [1],
  "shifts": [{"weekday": 0, "starts_at": "09:00:00", "ends_at": "17:00:00"}], "login_email": null
}
```

### PUT `/manage/{slug}/opening-hours/`
Send the whole week as a list. A missing day is closed.
```json
[{"weekday": 0, "opens_at": "09:00", "closes_at": "18:00"}]
```

### `/manage/{slug}/breaks/`
`professional` null: everybody. `weekday` null: every day.
```json
{
  "id": 1, "professional": null, "weekday": null, "starts_at": "13:00:00", "ends_at": "14:00:00",
  "label": "Lunch"
}
```

### `/manage/{slug}/closures/`
`affected_bookings` lists references that are not cancelled by themselves: tell the user.
```json
{
  "id": 1, "professional": null, "starts_on": "2027-01-01", "ends_on": "2027-01-01",
  "reason": "Holiday", "affected_bookings": ["NXT-D3D5RW"]
}
```

### `/manage/{slug}/members/`
Send `professional` (id or null) to link a login to a queue line.
```json
{
  "id": 1, "email": "owner@example.com", "full_name": "Olivia Owner", "role": "OWNER",
  "is_active": true, "professional_id": null
}
```

### POST `/manage/{slug}/invitations/`
`invitation_url` is filled only in this reply.
```json
{
  "id": 1, "email": "new@example.com", "role": "RECEPTION", "professional": null,
  "expires_at": "2027-01-12T22:13:08Z", "accepted_at": null,
  "invitation_url": "https://<site>/invitations/accept?token=<token>"
}
```

### GET `/manage/{slug}/notifications/`
```json
{
  "id": 22, "event": "TOKEN_CALLED", "title": "It is your turn",
  "body": "Smile Dental: token SD-103 is being called now...", "customer_name": "Walky Two",
  "reference": "WLK-95273G", "created_at": "2027-01-05T05:13:38Z", "read_at": null,
  "deliveries": [{"channel": "EMAIL", "status": "SENT", "sent_at": "2027-01-05T05:13:39Z"}]
}
```

### GET `/manage/{slug}/message-templates/`
```json
[
  {
    "event": "BOOKING_CONFIRMED", "label": "Booking confirmed",
    "body": "{business}: ... Token {token}. {link}", "is_default": true,
    "variables": ["business", "token", "source", "link", "wait", "customer", "service", "time"]
  }
]
```

### GET `/manage/{slug}/reports/`
Averages and `completion_rate` are null when there is nothing to measure. `by_hour` counts check-ins.
```json
{
  "date_from": "2027-01-01", "date_to": "2027-01-05",
  "totals": {
    "total": 5, "booked": 2, "walk_in": 3, "completed": 2, "cancelled": 1, "no_show": 0,
    "completion_rate": 66.7, "average_wait_minutes": 12.5, "average_service_minutes": 24.0
  },
  "by_day": [{"date": "2027-01-05", "total": 5, "booked": 2, "walk_in": 3, "completed": 2, "cancelled": 1}],
  "by_hour": [{"hour": 10, "total": 4, "booked": 1, "walk_in": 3, "average_wait_minutes": 12.5}],
  "by_professional": [
    {
      "professional_id": 1, "name": "Dr. Ayesha", "total": 3, "completed": 2,
      "average_wait_minutes": 12.5, "average_service_minutes": 24.0
    }
  ]
}
```

### GET `/manage/{slug}/dashboard/`
All fields of the report, and these. `upcoming` holds at most 6 visits.
```json
{
  "live": {
    "is_open": true, "queue_state": "OPEN", "waiting_count": 2, "serving_tokens": ["SD-102"],
    "wait": {"min_minutes": 25, "max_minutes": 45}
  },
  "upcoming": [],
  "professionals": [
    {
      "professional_id": 1, "name": "Dr. Ayesha", "title": "Dentist", "shifts": ["09:00-17:00"],
      "on_duty": true, "current_token": null
    }
  ],
  "recent_activity": [
    {
      "id": 43, "action": "completed", "message": "SD-103 completed", "reason": "",
      "actor_name": "Sara Staff", "created_at": "2027-01-05T05:13:39Z"
    }
  ]
}
```

### Error 400
```json
{
  "error": {
    "code": "validation_error", "message": "Enter a valid email address.",
    "fields": {"email": ["Enter a valid email address."], "password": ["This field is required."]}
  }
}
```
