# NexTurn: Feature Matrix

Priority: **P1** needed for the core booking and queue flow, **P2** needed for a complete first release, **P3** later.
Entity and API names here are summaries; `DATABASE_DESIGN.md` and `API_DOCUMENTATION.md` are the detailed versions.
Roles: C customer, P public (no login), B business admin, R reception, S staff, SA super admin.

| # | Feature | Description | Roles | Entities | APIs | Depends on | Priority |
|---|---|---|---|---|---|---|---|
| 1 | Accounts | Register, sign in, sign out, refresh, password reset | All | User | auth | - | P1 |
| 2 | Profile | Name, email, phone | C | User | me | 1 | P1 |
| 3 | Roles and access | Per-business roles; one user may belong to several businesses | All | Membership | (applies to all) | 1 | P1 |
| 4 | Business directory | Search, filter, sort, live queue summary | P, C | Business, Category, Service | businesses, categories | 6 | P1 |
| 5 | Business details | Profile, services, staff, hours | P, C | Business, Service, Staff | business detail | 6 | P1 |
| 6 | Business profile | Details, opening hours, breaks, holidays | B | Business, OpeningHours, Break, Closure | business management | 3 | P1 |
| 7 | Services | Type, duration, price, status, assigned staff | B | Service, ServiceType | services | 6 | P1 |
| 8 | Staff | Title, role, shift, services | B | StaffMember, Shift | staff | 6 | P1 |
| 9 | Slots | Open times, with reasons for blocked ones | P, C, B, R | (calculated) | availability | 6, 7, 8 | P1 |
| 10 | Booking | Create with reference; no double booking | C, B, R | Appointment | appointments | 9 | P1 |
| 11 | Manage booking | Cancel, reschedule, history, search | C, B, R | Appointment | appointments | 10 | P1 |
| 12 | Confirm / reject | When auto-confirm is off | B, R | Appointment | appointment actions | 10 | P1 |
| 13 | Tokens and check-in | Issue token, join the day's queue | C, R | Queue, QueueEntry | check-in | 10 | P1 |
| 14 | Walk-ins | Add a visitor without an account | B, R | QueueEntry, Appointment | walk-ins | 13 | P1 |
| 15 | Queue control | Call, recall, serve, complete, skip, no-show | B, R, S | QueueEntry, QueueEvent | queue actions | 13 | P1 |
| 16 | Queue state | Start, pause, resume, post delay | B, R | Queue, QueueEvent | queue actions | 13 | P1 |
| 17 | Priority | Authorized, with recorded reason | B, R | QueueEntry, QueueEvent | queue actions | 15 | P1 |
| 18 | Live tracker | Position, range, snapshot, secure link and QR | P, C | QueueEntry | tracking | 13, 19 | P1 |
| 19 | Wait estimate | Server-calculated range | All | QueueEntry, Service | (inside other responses) | 15 | P1 |
| 20 | Business settings | Queue, booking and notification rules | B | BusinessSettings | settings | 6 | P1 |
| 21 | In-app notifications | Inbox, unread count, mark read, filters | C, B, R, S | Notification | notifications | 10, 15 | P1 |
| 22 | Alert preferences | Channels per customer or booking | P, C | NotificationPreference | preferences | 21 | P2 |
| 23 | External messages | Email, SMS, WhatsApp, push | C | Notification | (sent by the server) | 21 | P1 (email real, SMS/WhatsApp simulated, no push) |
| 24 | Message templates | Editable text with variables | B | MessageTemplate | templates | 21 | P2 |
| 25 | Saved locations | Favourite businesses | C | SavedBusiness | saved businesses | 4 | P2 |
| 26 | Overview dashboard | Counters, trends, staff, activity | B, R | (calculated), QueueEvent | dashboard | 15 | P2 |
| 27 | Reports and CSV | Volume, source, waits, staff performance | B | (calculated) | reports | 15 | P2 |
| 28 | Customers | List, visit history, add, edit, internal notes | B, R | User, Appointment | customers | 10 | P2 |
| 29 | Calendar | Appointments by date range | B, R, S | Appointment | appointments (date filter) | 10 | P2 |
| 30 | Admin search | Find booking, token or customer | B, R | Appointment | search | 10 | P2 |
| 31 | Activity and audit log | Who did what and when | B, SA | QueueEvent, ActivityLog | activity | 15 | P1 |
| 32 | Business registration | Sign-up with Super Admin approval | B, SA | Business | business-applications | 1 | P1 |
| 33 | Super Admin panel | Users, businesses, categories, monitoring | SA | All | Django Unfold (no API) | 3 | P1 |
| 34 | Business photo | Cover image on cards | B | Business | business management | 6 | P2 |
| 35 | Nearby search | Sort by distance (PDF only, not in video) | P, C | Business | businesses | 4 | P3 |
| 36 | Ratings | Shown in video, "future" in PDF | P, C | Review | rating | 11 | P2 |

**Not planned:** payments, subscriptions, medical records, AI prediction, waiting-room display (PDF §7, §21), and the demo-only controls "Simulate next update", "Auto-advance" and "Reset demo data".
