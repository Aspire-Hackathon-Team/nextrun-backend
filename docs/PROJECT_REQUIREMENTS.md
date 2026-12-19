# NexTurn: Project Requirements

Source: `NexTurn_Mobile_Project_Proposal.pdf` (12 pages, 22 sections, no embedded images). Section numbers are given as (§8).
Items marked **[UI]** come from the video, not the PDF. Status: questions answered on 2026-12-19; decisions are in `ASSUMPTIONS.md` (D1-D10).

## 1. Product summary

NexTurn is a multi-business platform for appointment booking and live queue management at clinics, hospitals, salons and other service businesses (§1, §6). Customers book, get a token, follow their position and estimated wait, and are alerted as their turn approaches. Businesses manage staff, services, schedules, bookings, walk-ins and queues. It improves visibility; it never promises an exact service time (§2).

## 2. User roles (§10)

| Role | Can do |
|---|---|
| Customer | Register and sign in, manage contact details, find businesses, book, cancel, reschedule, track the queue, receive alerts, see history |
| Business Admin / Reception | See today's activity; manage profile, services, staff, hours, breaks, holidays; add walk-ins; run the queue; check customers in; handle priority cases; trigger notifications; view and export reports |
| Staff / Service Provider | See own appointments and schedule, see the relevant queue, update serving/completed where permitted, see only the customer data needed for the service |
| Super Admin | Manage users, businesses and categories; review business status and support issues; platform settings; monitor activity |

The PDF groups Business Admin and Reception as one section but names owners and receptionists as separate users (§ cover table).

## 3. Functional requirements

### Accounts (§8)
- FR-A1 Customer registration.
- FR-A2 Business registration.
- FR-A3 Secure login and logout.
- FR-A4 Sign in by phone or email.
- FR-A5 Password recovery.
- FR-A6 Role-based access.
- FR-A7 Profile management.
- FR-A8 Optional biometric unlock (a device feature; no backend work beyond secure tokens).

### Business, staff and services (§8, §10.2)
- FR-B1 Create and update business profile, category, location, contact details, settings.
- FR-B2 Manage working hours, breaks, holidays and exceptions for the business and its providers.
- FR-B3 Add staff, assign roles, set availability and schedules, link staff to services.
- FR-B4 Create services with description, duration, optional price and eligible providers.
- FR-B5 Search or browse businesses by category, name or nearby location.
- FR-B6 View business details, services, providers and open slots.

### Appointments (§8, §11)
- FR-C1 View available slots.
- FR-C2 Create, confirm, reject, cancel and reschedule appointments.
- FR-C3 Track status and history.
- FR-C4 Issue a booking reference, and a queue token "when appropriate".
- FR-C5 Confirmation follows each business's policy.

### Queue (§8, §11)
- FR-Q1 Generate unique tokens.
- FR-Q2 Add walk-ins by authorized staff.
- FR-Q3 Call next; mark serving and completed; skip and recall.
- FR-Q4 Start, pause and resume the queue.
- FR-Q5 Record authorized priority changes, with reasons for manual queue changes (§10.2).
- FR-Q6 QR-code check-in.
- FR-Q7 Keep an audit trail of calls, skips, recalls, pauses, priority changes and completions (§15).

### Live tracking and wait estimate (§8, §12)
- FR-T1 Show token, currently serving token, people ahead, queue status, progress and estimated range.
- FR-T2 Update without a manual refresh.
- FR-T3 First-release formula: people ahead x average service duration.
- FR-T4 Show a range labelled approximate, e.g. 25-35 minutes.
- FR-T5 Calculate on the server so every device shows the same value; recalculate on meaningful queue events.
- FR-T6 A better estimate should consider recent actual durations, service and provider differences, breaks, delays, no-shows, parallel providers and priority cases.

### Notifications (§8)
- FR-N1 Send booking confirmation, cancellation, reschedule, queue-position and approaching-turn alerts, and an alert when called (§11).
- FR-N2 In-app notification inbox.
- FR-N3 Respect the customer's notification settings (§11).
- FR-N4 Track delivery status; the in-app status is the source of truth (§20).
- FR-N5 SMS / WhatsApp are optional and subject to cost (§13).

### Reports (§8)
- FR-R1 Appointment totals, completion and cancellation trends, average service duration, waiting-time metrics, peak periods.
- FR-R2 Share or export summaries where supported (§10.2).

### Super Admin (§8, §10.4)
- FR-S1 Manage businesses, accounts, categories and platform configuration.
- FR-S2 Monitor system activity.

## 4. Business rules

- BR-1 Queue actions must be atomic: two staff members must never call or complete the same token (§15).
- BR-2 Appointment time and queue order are related but not identical. Each business defines how bookings, walk-ins, late arrivals, no-shows and priority cases are handled (§11).
- BR-3 In healthcare, urgent cases are prioritized by authorized clinical staff, never by an automatic token rule (§11).
- BR-4 Businesses are independent; data access is restricted by role and by business (§9).
- BR-5 Staff see only what they need to deliver the service (§10.3).
- BR-6 Estimates are never presented as guarantees (§12).
- BR-7 **[UI]** Breaks, holidays, past times, off-shift hours and booked slots cannot be booked.
- BR-8 **[UI]** Online bookings and walk-ins share one queue; priority tokens are served first.
- BR-9 **[UI]** Per-business settings with these example values:

| Setting | Value shown |
|---|---|
| Buffer between tokens | 3 min |
| Auto-skip grace period | 10 min |
| Allow authorized front-desk priority handling | on |
| Minimum lead time | 30 min |
| Cancel window | 2 hours |
| Maximum advance booking | 30 days |
| Allow walk-in queue tokens | on |
| Auto-confirm online bookings | on |
| "Turn approaching" alert | 2 tokens ahead |

- BR-10 **[UI]** Cancelling releases the slot immediately.

## 5. Non-functional requirements (§9)

| Area | Requirement |
|---|---|
| Performance | Screens open quickly |
| Real-time consistency | Queue changes reach devices reliably and within moments |
| Security | Secure authentication, role and business-level access, encrypted transport, input validation |
| Privacy | Collect only necessary data; stronger controls for health-related information |
| Scalability | Growth in businesses, customers and concurrent queue updates |
| Availability | Backups, crash reporting, recovery plan |
| Efficiency | Push and efficient listeners rather than constant polling |
| Maintainability | Modular code, documented data model, automated tests |

Testing expectations (§17): unit, integration, concurrency and security tests all apply to the backend.

## 6. Out of scope for the first release (§7, §21)

Medical records, prescriptions, diagnosis, hospital resource planning, advanced AI prediction, integrated payments, subscriptions and billing, written reviews (star ratings are included, D9), waiting-room display, extra languages, app-store publishing.

## 7. Conflicts and gaps

| # | Conflict or gap | Handling |
|---|---|---|
| 1 | PDF: mobile only, web app explicitly out of scope (§7). Video and brief: a website. | Decided: D1, website with React + Vite. |
| 2 | PDF: Firebase backend. Brief: Django and PostgreSQL. | Follow the brief; the PDF calls its stack "proposed rather than mandatory" (§13). |
| 3 | Check-in: the customer scans the business QR (§11) vs staff scan the customer QR (§8, §10.2). In the video the QR is a tracking link. | Decided: D6 |
| 4 | Ratings are a future feature (§21) but are shown on every business card and used for the default sort. | Decided: D9 |
| 5 | The PDF requires business registration; the video shows no such screen. | Decided: D3 |
| 6 | No Super Admin or limited Staff screens appear in the video. | Super Admin uses the Django Unfold panel. Staff permissions are enforced in the API. |
| 7 | Customers "request" a reschedule per policy (§10.1); in the video it is immediate. | Immediate, subject to business rules. |
| 8 | Queue order for bookings vs walk-ins and late arrivals is left undefined (§11). | Decided: D5 |
| 9 | Several providers work at once, but the UI shows a single "currently serving". | Decided: D4 |
| 10 | Phone sign-in, SMS and WhatsApp cost money; the project has no budget. | Decided: D8 |
| 11 | Unclear whether a customer can book without an account. | Decided: D2 |
| 12 | The public tracker shows full name and service, and a phone number field, to anyone who types a short token. This conflicts with the privacy rule (§9). | Decided: D7 |
