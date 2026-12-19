# NexTurn: UI Analysis

Source: `NEXTURN.mp4` (4:32, 1916x794, 30 fps). The audio track is silent. Reviewed at one frame per second, with extra frames around quick transitions.
The recorded site is an "interactive frontend demo using local state persistence": no real backend exists behind it, so its numbers are sample data.

## 1. Navigation

**Customer portal** (top bar): Explore, My Bookings, Live Queue, profile (shows the first name), Book Visit.
Footer: Explore Businesses, Doctors & Clinics, Salons & Beauty, My Bookings, Track Live Queue, Customer Sign In, Create Account, Profile & Preferences, Open Admin Console.

**Admin console** (sidebar):
- Operations: Overview, Live Queue
- Scheduling: Appointments, Calendar, Customers
- Management: Staff, Services, Business Profile
- Workspace: Notifications, Reports & Analytics, Settings
- Bottom: Customer Portal, Sign out

Admin top bar: queue status, Add Walk-in Customer, business switcher, search, notification bell with unread count, user menu ("Ops").

**Routes seen:** `/businesses?category=clinics`, `/businesses/{id}`, `/book/{id}`, `/my-bookings`, `/profile`, `/admin`, `/admin/appointments`, `/admin/business`, `/admin/notifications`.

## 2. Customer screens

### Home (0:00, 0:35)
- Search by clinic, salon, service or neighborhood.
- Counters: active locations, guests in live queues.
- Track by token number.
- Two categories with location counts: Doctors & Clinics, Salons & Beauty.
- Featured businesses.
- *Backend:* platform counters, categories with counts, featured list, token lookup.

### Explore businesses (1:08, 2:06)
- Search by name, specialty or service; category tabs; neighborhood and service-type filters; sort (only "Highest rated" seen); clear filters; result count.
- Service types seen: Aesthetics, Color, Cosmetic, Diagnostics, Hair, Medical Skin, Package, Pediatrics, Preventive, Primary Care, Restorative, Shave. The list scrolls, so there may be more.
- Card: photo, wait range or "No wait now", specialty, rating, name, neighborhood and city, number waiting, serving token or "Open for check-in", Book.
- *Backend:* filtered, sorted, paginated list that includes live queue summary without per-card queries.

### Booking wizard (2:10 - 2:39)
1. **Service:** name, description, type, duration, price.
2. **Staff:** professionals assigned to that service, with title, shift and availability.
3. **Date & time:** seven day buttons; slots marked Passed, Booked or Break; available count; "Closed on Sundays" message.
4. **Details:** full name*, email*, phone*, notes (optional; the placeholder mentions symptoms).
5. **Confirm:** review, then Confirm booking.

A summary panel with the price stays visible. No payment step.
*Backend:* services, eligible staff, slots with reasons, create booking with a server-side recheck.

Slot behaviour observed:
- For a 20-minute service, slots are 20 minutes apart.
- Slots overlapping a longer booking are blocked.
- For a shift ending 18:00, the last 20-minute slot is 5:40 PM.

### Confirmation (2:40)
Queue token (H-109), booking reference (NXT-CHDD32), details, status, QR code and copyable "no login required" tracking link.

### Live queue tracker (0:15, 1:33, 2:46)
- Token, source, customer name, service, currently serving, queue status, last synced.
- Status, people ahead, wait range, five stages (Checked In, Waiting, Called, Serving, Complete), progress %.
- Anonymous queue snapshot: others appear as "Guest" or "Waiting #2"; priority is labelled.
- Business card, QR and link.
- Alert preferences: phone, in-app, SMS (Demo), WhatsApp (Demo), browser push (future).
- "Simulate next update" is demo-only.
- *Backend:* public tracking read, preference update, live updates.

### My bookings (0:48, 1:49)
- Tabs: Upcoming, Completed, Cancelled. Search by reference or token.
- Confirmed: Live queue, Reschedule, Cancel. In service: Live queue only.
- Reschedule dialog: new date and slots. Cancel dialog asks for confirmation.

### Account & profile (1:42)
Full name*, email*, phone; saved locations with Remove; sign out.

## 3. Admin screens

### Overview (3:08, 4:20)
- Range: Today, 7 Days, 30 Days.
- Cards: appointments (online / walk-in), waiting, completed, cancellations, average wait.
- Charts: booked vs completed by day; check-ins by hour.
- Upcoming appointments, staff availability (shift, On Duty), recent activity with actor and time.

### Add walk-in dialog (3:16)
Customer name*, phone*, service*, assigned staff*, send tracking link via, priority checkbox, notes.
Errors seen: "Please enter the customer's full name." and "Please enter a valid phone number for queue updates."

### Live queue control (3:26, on screen about one second)
- Pause queue, Post delay, Add walk-in, Call next.
- Current token: Recall, Complete, Skip, No show, Show QR Pass, Open customer view.
- Cards: waiting, next wait, completed today, skipped / no-show with recallable count.
- Table with All / Online / Walk-in tabs; columns Token, Customer, Source, Service / Staff, Waiting, Est. wait, Status, Actions. Rows were not visible.

### Appointments (3:27)
- Search by customer, email, reference or token; filter by status, source and staff; sortable columns; 8 per page.
- Columns: Token / Ref, Customer, Source, Service / Staff, Date & Time, Status, Details.
- Statuses seen: Pending, Confirmed, Checked In, In Service, Cancelled (Completed appears elsewhere).
- References: `NXT-` for online, `WLK-` for walk-in.
- Details drawer: contact, service, staff, time, duration, notes, QR and share link. The bottom of the drawer was not shown.
- Pass dialog: link, Open live tracker, SMS (Demo), WhatsApp (Demo).

### Services (3:52)
Columns: service and type, duration, price, assigned staff count, status, edit, delete. New service button.

### Business profile (3:54)
Name*, specialty, phone, email, neighborhood, city, street address, public description; opening hours per day with Closed toggle. Breaks and closure holidays are mentioned but were not scrolled into view.

### Notifications (3:56)
- Filters: Booking Confirmed, Queue Position Updated, Turn Approaching, Token Called, Rescheduled, Cancelled; channel filter. Mark read, mark all read.
- Channel switches: SMS, WhatsApp.
- Editable templates: confirmation `{business} {token} {source} {link}`; turn approaching `{business} {token} {wait}`.

### Reports & analytics (4:02)
- Cards: total visits, online, walk-in, completion rate, average waiting time.
- Online vs walk-in by day, peak hours by source, channel summary, average wait by hour, completed visits per staff member. Export CSV.

### Settings (4:08)
Queue settings, booking rules and notification rules (values are in PROJECT_REQUIREMENTS.md, BR-9). "Auto-advance" and "Reset demo data" are demo-only.

## 4. Never shown in the video

The backend for these will follow the PDF and needs checking against the frontend source:
- Customer sign in, create account, password reset
- Business sign-up and admin sign in
- Business details page
- Admin Calendar, Customers and Staff pages
- New appointment and New/Edit service forms
- Post delay dialog, search results, breaks and holidays form
- Completed and Cancelled booking tabs

## 5. Demo behaviour the backend must not copy

1. A booking was rescheduled to Sunday, Dec 20 while the dialog said "Closed on Sundays" (0:57). The server must reject this.
2. A token booked for Dec 21 appeared as "Waiting" in the Dec 19 queue with 4 people ahead (2:46). Future bookings must not join today's queue.
3. Wait estimates were inconsistent: 4 people ahead gave 4-13 min while 1 ahead gave 12-21 min.
4. Anyone could open another customer's tracker by typing a short token, revealing name, service and phone number.
5. The staff performance chart showed more completed visits than the whole report (9).
