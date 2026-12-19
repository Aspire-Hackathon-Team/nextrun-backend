# NexTurn: Decisions and Assumptions

## Decided by the product owner (2026-12-19)

| # | Decision |
|---|---|
| D1 | NexTurn is a **website**: React + Vite frontend. The mobile app and Firebase in the PDF are dropped. The backend is Django REST Framework. |
| D2 | Booking needs a free account. Tracking does not. Walk-ins never need an account. |
| D3 | Anyone can apply to register a business; a Super Admin approves it before it is public. |
| D4 | One token list per business per day, but each professional has their own line. "People ahead" counts only people waiting for the same professional. |
| D5 | Order: priority first, then appointment time for bookings and arrival time for walk-ins. Late customers are placed by arrival time. |
| D6 | Reception checks customers in, by scanning their QR code or pressing a button. |
| D7 | A typed token (H-104) shows only queue position and wait. Details need the private link or QR code. |
| D8 | In-app notifications and email are real. SMS and WhatsApp are recorded as "simulated". Sign-in uses email and password. |
| D9 | Customers can give 1 to 5 stars after a completed visit. No written reviews. Businesses without ratings show as "New". |
| D10 | Super Admin works in the Django Unfold panel. Each business has its own time zone and currency. No payments. |

## Technical assumptions

| # | Assumption | Reason |
|---|---|---|
| A1 | Walk-ins do not block booking slots. | They have no appointment time; they join the line. |
| A2 | Opening hours do not cross midnight. | No example in the PDF or video. Closing must be later than opening. |
| A3 | A professional belongs to one business record. Someone working at two businesses has two records and one login. | Keeps business data separate. |
| A4 | Each professional serves one customer at a time. | Matches the UI's single "current token" panel. |
| A5 | Auto-skip runs when queue data is next read or changed, not at the exact second. | Free hosting has no background workers. |
| A6 | Booking, cancelling and rescheduling emails go only to verified addresses. Verification and password-reset emails are exempt. | Stops someone signing up with another person's email and spamming them. |
| A7 | Staff see customer name, service, time and notes for their own appointments, but not phone or email. | PDF §10.3: only what is needed for the service. |
| A8 | The business owner role covers everything reception can do. | PDF groups them together. |
| A9 | Queue history is kept. No automatic deletion period is set. | The PDF asks for history and audit but gives no retention period. Decide this before storing real patient data. |
| A10 | Completing a visit works without pressing "Start" first. | The video shows only Recall, Complete, Skip and No show. |
| A11 | Removing a closure, changing hours or adding a holiday never cancels bookings silently. The reply lists affected bookings. | The business should contact those customers. |
| A12 | A contact typed for a walk-in is never linked to an account with the same phone or email. | Neither proves identity; linking could expose visits to the wrong person. |
| A13 | Reception can add a customer, and edit name, phone and email of guests. Customers with an account change their own details; the business can only change its internal notes. | The website has add and edit forms. Contact details of an account belong to its owner. |

## Not included

| Item | Why |
|---|---|
| Payments, subscriptions, medical records, AI prediction, waiting-room display | Out of scope in the PDF |
| Real SMS, WhatsApp and push messages | Cost money or need a paid provider (D8) |
| Demo data from the first website version (example businesses, staff ratings, invented figures) | There is no real data behind it, so it was removed from the website |
| Sorting by distance | Lowest priority and not in the video. Coordinates are already stored, so it can be added later |
| Phone-number sign-in | Needs paid SMS (D8) |
| Self-service account deletion | Not in the PDF. A Super Admin can deactivate accounts. Decide this together with A9 |
