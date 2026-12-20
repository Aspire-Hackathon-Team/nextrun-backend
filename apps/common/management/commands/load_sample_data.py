import os
import random
import secrets
from datetime import UTC, datetime, time, timedelta
from functools import partial
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment, BusinessCustomer
from apps.appointments.services import REFERENCE_ALPHABET, add_walk_in, book
from apps.appointments.slots import closed_reason, day_slots
from apps.audit.models import ActivityLog
from apps.businesses.models import (
    Break,
    Business,
    Category,
    Closure,
    Membership,
    OpeningHours,
    Review,
    Role,
    SavedBusiness,
)
from apps.businesses.services import apply_for_business, set_photo
from apps.common import sample_data as data
from apps.queues import services as queue
from apps.queues.models import QueueDay
from apps.services.models import Professional, Service, ServiceType, Shift

Status = Appointment.Status
Source = Appointment.Source
PHOTOS = Path(data.__file__).parent / "sample_photos"
LUNCH = (time(14, 0), time(14, 30))
AHEAD_DAYS = 8
LOCK = 7391


def minutes(value):
    return timedelta(minutes=value)


def sample_businesses():
    prefixes = [item["fields"]["token_prefix"] for item in data.BUSINESSES]
    return Business.objects.filter(token_prefix__in=prefixes, email__endswith=".example")


class Command(BaseCommand):
    help = (
        "Add invented businesses, staff, customers and visits for a demonstration. It adds only "
        "what is missing, and fills today's live queues when the businesses are open, so it can "
        "run every day. Do not use it on a database with real customers."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default=os.environ.get("SAMPLE_DATA_PASSWORD"),
            help="For new sample logins. Default: SAMPLE_DATA_PASSWORD, or a random one.",
        )
        parser.add_argument("--days", type=int, default=35, help="Days of past visits.")
        parser.add_argument(
            "--remove", action="store_true", help="Delete the sample data instead of adding it."
        )

    def handle(self, *args, password, days, remove, **options):
        if remove:
            self.remove()
            return
        self.random = random.Random()  # noqa: S311 - sample data, not security
        self.now = timezone.now()
        new_password = password or secrets.token_urlsafe(9)
        call_command("load_categories", stdout=self.stdout)
        with transaction.atomic():
            self.wait_for_turn()
            self.accounts = [self.get_user(*item, new_password) for item in data.CUSTOMERS]
        added = []
        for item in data.BUSINESSES:
            # One transaction each: if the server stops halfway, the next run continues.
            with transaction.atomic():
                self.wait_for_turn()
                name = item["fields"]["name"]
                if self.load_business(item, new_password, days):
                    added.append(name)
                self.stdout.write(f"{name} is ready.")
        self.add_saved()
        if added:
            self.print_logins(added, None if password else new_password)

    @staticmethod
    def wait_for_turn():
        """Two copies of the app may start together. The second waits, then finds it all done."""
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [LOCK])

    def load_business(self, item, password, days):
        """Add one business, or what it is missing. True when it is new."""
        business = sample_businesses().filter(token_prefix=item["fields"]["token_prefix"]).first()
        is_new = business is None
        if is_new:
            business = self.add_business(item, password)
            self.add_history(business, days)
            with connection.cursor() as cursor:
                # Thousands of new rows: keep the next queries fast.
                cursor.execute("ANALYZE")
            people = business.professionals.all()
        else:
            people = self.add_staff(business, item, password)
        self.add_upcoming(business, people)
        self.fill_today(business)
        self.add_photo(business, item)
        return is_new

    @staticmethod
    def add_photo(business, item):
        online = bool(settings.CLOUDINARY_URL)
        if not online and not settings.DEBUG:
            return  # This server cannot show photos until Cloudinary is set up.
        # After a move from a local database, the photo is not on Cloudinary yet.
        if business.photo and (not online or business.photo.name.startswith("nexturn/")):
            return
        image = (PHOTOS / f"{item['photo']}.jpg").read_bytes()
        business.photo = None
        set_photo(business, SimpleUploadedFile("photo.jpg", image, "image/jpeg"))

    def add_saved(self):
        customer = self.accounts[0]
        if not customer.saved_businesses.exists():
            for business in sample_businesses()[:3]:
                SavedBusiness.objects.create(user=customer, business=business)

    def print_logins(self, added, password):
        shown = password or "the one you chose"
        self.stdout.write(f"\nPassword of the new sample logins: {shown}")
        self.stdout.write(f"Customer: {data.CUSTOMERS[0][1]}")
        for item in data.BUSINESSES:
            if item["fields"]["name"] in added:
                emails = [item["owner"][1], item["reception"][1], self.staff_email(item, 1)]
                self.stdout.write(f"{item['fields']['name']}: {', '.join(emails)}")

    @transaction.atomic
    def remove(self):
        """Delete the sample businesses with everything in them, and the sample people."""
        self.wait_for_turn()
        businesses = list(sample_businesses())
        Review.objects.filter(business__in=businesses).delete()
        ActivityLog.objects.filter(business__in=businesses).delete()
        Appointment.objects.filter(business__in=businesses).delete()
        QueueDay.objects.filter(business__in=businesses).delete()
        for business in businesses:
            if business.photo:
                photo = business.photo
                transaction.on_commit(partial(photo.storage.delete, photo.name))
            business.delete()
        emails = [email for _, email in data.CUSTOMERS]
        for item in data.BUSINESSES:
            emails += [item["owner"][1], item["reception"][1], self.staff_email(item, 1)]
        # Someone may have joined a real business with a sample login. That account stays.
        User.objects.filter(email__in=emails, memberships=None).delete()
        self.stdout.write(f"Removed {len(businesses)} sample businesses and their people.")

    # --- People and businesses -------------------------------------------------------------

    def next_phone(self):
        return f"+92 399 {self.random.randint(4_000_000, 9_999_999)}"

    def get_user(self, name, email, password):
        user = User.objects.filter(email=email).first()
        return user or User.objects.create_user(
            email,
            password,
            full_name=name,
            phone=self.next_phone(),
            email_verified_at=self.now,
            # .example addresses cannot receive anything.
            notify_email=False,
        )

    @staticmethod
    def staff_email(item, index):
        name = item["staff"][index][0].removeprefix("Dr. ").split()[0].lower()
        return f"{name}@{item['owner'][1].split('@')[1]}"

    def add_business(self, item, password):
        owner = self.get_user(*item["owner"], password)
        fields = {
            **item["fields"],
            "category": Category.objects.get(slug=item["fields"]["category"]),
            "timezone": "Asia/Karachi",
            "currency": "PKR",
        }
        business = apply_for_business(owner, **fields)
        business.status = Business.Status.APPROVED
        business.reviewed_at = self.now
        business.save()
        for name, value in item["settings"].items():
            setattr(business.settings, name, value)
        business.settings.save()

        opens, closes = (time.fromisoformat(value) for value in item["hours"])
        days = [day for day in range(7) if day not in item["closed"]]
        OpeningHours.objects.bulk_create(
            OpeningHours(business=business, weekday=day, opens_at=opens, closes_at=closes)
            for day in days
        )
        Break.objects.create(
            business=business, starts_at=LUNCH[0], ends_at=LUNCH[1], label="Lunch & prayer"
        )

        Service.objects.bulk_create(
            Service(
                business=business,
                name=name,
                service_type=ServiceType.objects.get(category=business.category, name=kind),
                duration_minutes=duration,
                price=price,
                description=text,
            )
            for name, kind, duration, price, text in item["services"]
        )
        person = self.add_staff(business, item, password)[-1]
        Closure.objects.create(
            business=business,
            professional=person,
            starts_on=business.today() + timedelta(days=12),
            ends_on=business.today() + timedelta(days=14),
            reason="Family wedding",
        )
        desk = self.get_user(*item["reception"], password)
        Membership.objects.create(business=business, user=desk, role=Role.RECEPTION)

        names = set()
        while len(names) < 90:
            first, last = self.random.choice(data.FIRST_NAMES), self.random.choice(data.LAST_NAMES)
            names.add(f"{first} {last}")
        BusinessCustomer.objects.bulk_create(
            BusinessCustomer(
                business=business,
                full_name=name,
                phone=self.next_phone(),
                notes=self.random.choice(data.CUSTOMER_NOTES) if index % 9 == 0 else "",
            )
            for index, name in enumerate(sorted(names))
        )
        BusinessCustomer.objects.bulk_create(
            BusinessCustomer(
                business=business,
                user=user,
                full_name=user.full_name,
                phone=user.phone,
                email=user.email,
            )
            for user in self.accounts
        )
        return business

    def add_staff(self, business, item, password):
        """Add the staff who are missing. Returns them."""
        offered = {service.name: service for service in business.services.all()}
        existing = set(business.professionals.values_list("display_name", flat=True))
        added = []
        for index, (name, title, shift, indexes) in enumerate(item["staff"]):
            if name in existing:
                continue
            person = Professional(business=business, display_name=name, title=title)
            if name == item["owner"][0]:
                person.user = User.objects.get(email=item["owner"][1])
            elif index == 1:
                person.user = self.get_user(name, self.staff_email(item, index), password)
                Membership.objects.create(business=business, user=person.user, role=Role.STAFF)
            person.save()
            names = [item["services"][number][0] for number in indexes]
            person.services.set([offered[name] for name in names if name in offered])
            starts, ends = (time.fromisoformat(value) for value in shift)
            Shift.objects.bulk_create(
                Shift(professional=person, weekday=day, starts_at=starts, ends_at=ends)
                for day in range(7)
                if day not in item["closed"]
            )
            added.append(person)
        return added

    # --- Visits that are over --------------------------------------------------------------

    def add_history(self, business, days):
        today = business.today()
        for back in range(days, 0, -1):
            self.past_visits(business, today - timedelta(days=back))

    def past_visits(self, business, date, until=None):
        """Finished visits of one day, each professional working through their own line."""
        if closed_reason(business, date):
            return
        day = QueueDay.objects.get_or_create(business=business, date=date)[0]

        def at(value):
            return datetime.combine(date, value, tzinfo=business.tz).astimezone(UTC)

        guests = list(business.customers.filter(user=None))
        members = list(business.customers.exclude(user=None))
        visits = []
        for person in business.professionals.prefetch_related("services"):
            shift = person.shifts.filter(weekday=date.weekday()).first()
            offered = list(person.services.all())
            if not shift or not offered:  # added by hand and not finished
                continue
            start, end = at(shift.starts_at), min(at(shift.ends_at), until or at(time.max))
            free_from = start
            taken = list(
                person.appointments.filter(queue_day=day, holds_slot=True)
                .exclude(status__in=Appointment.SLOT_RELEASED)
                .values_list("starts_at", "ends_at")
            )
            while True:
                service = self.random.choice(offered)
                length = minutes(service.duration_minutes)
                if at(LUNCH[0]) < start + length and start < at(LUNCH[1]):
                    start = at(LUNCH[1])
                if start + length * 1.4 + minutes(25) > end:
                    break
                clash = any(start < ends and start + length > begins for begins, ends in taken)
                if clash or self.random.random() < 0.28:  # nobody came for this time
                    start += length
                    continue
                visit = self.finished_visit(day, person, service, start, free_from, guests, members)
                if until and visit.finished_at > until:
                    break
                visits.append(visit)
                if visit.status == Status.COMPLETED:
                    free_from = visit.finished_at
                start += length + minutes(5)
        visits.sort(key=lambda visit: visit.checked_in_at or visit.created_at)
        for number, visit in enumerate(visits, day.last_token_number + 1):
            visit.token_number = number
        created = {visit.reference: visit.created_at for visit in visits}
        visits = Appointment.objects.bulk_create(visits)
        for visit in visits:
            visit.created_at = created[visit.reference]
        Appointment.objects.bulk_update(visits, ["created_at"])
        Review.objects.bulk_create(
            Review(
                appointment=visit,
                business=business,
                rating=self.random.choices([5, 4, 3, 2], [62, 28, 8, 2])[0],
            )
            for visit in visits
            if visit.status == Status.COMPLETED
            and visit.customer.user_id
            and self.random.random() < 0.7
        )
        day.last_token_number += len(visits)
        if not until:
            hours = business.opening_hours.get(weekday=date.weekday())
            day.state = QueueDay.State.CLOSED
            day.opened_at, day.closed_at = at(hours.opens_at), at(hours.closes_at)
        day.save()

    def reference(self, prefix):
        # One of a billion. The database refuses a repeated one.
        return f"{prefix}-{''.join(self.random.choices(REFERENCE_ALPHABET, k=6))}"

    def finished_visit(self, day, person, service, start, free_from, guests, members):
        pick = self.random
        source = pick.choices([Source.ONLINE, Source.RECEPTION, Source.WALK_IN], [50, 18, 32])[0]
        online = source == Source.ONLINE
        customer = pick.choice(members if online else guests)
        status = Status.COMPLETED
        if source != Source.WALK_IN:
            status = pick.choices([Status.COMPLETED, Status.CANCELLED, Status.NO_SHOW], [86, 8, 6])[
                0
            ]
        length = minutes(service.duration_minutes)
        visit = Appointment(
            reference=self.reference("WLK" if source == Source.WALK_IN else "NXT"),
            tracking_secret=secrets.token_urlsafe(32),
            business=day.business,
            queue_day=day,
            customer=customer,
            service=service,
            professional=person,
            source=source,
            status=status,
            customer_name=customer.full_name,
            service_name=service.name,
            duration_minutes=service.duration_minutes,
            price=service.price,
            notify_email=False,
        )
        if source == Source.WALK_IN:
            arrived = start - minutes(pick.randint(2, 20))
            visit.created_at = visit.queue_at = arrived
            visit.holds_slot = False
        else:
            visit.starts_at, visit.ends_at = start, start + length
            visit.created_at = start - timedelta(hours=pick.randint(5, 150))
            visit.notes = pick.choice(data.VISIT_NOTES) if pick.random() < 0.12 else ""
            arrived = start - minutes(pick.randint(-4, 18))
            visit.queue_at = max(start, arrived)
        if status == Status.COMPLETED:
            visit.checked_in_at = arrived
            visit.called_at = max(free_from + minutes(2), visit.queue_at)
            visit.last_called_at = visit.called_at
            visit.service_started_at = visit.called_at + minutes(pick.randint(1, 3))
            visit.finished_at = visit.service_started_at + length * pick.uniform(0.85, 1.35)
        else:
            visit.queue_at = None
            visit.finished_at = start + minutes(30)
            if status == Status.CANCELLED:
                visit.finished_at = start - timedelta(hours=pick.randint(2, 4))
                visit.cancelled_by = customer.user
                visit.cancel_reason = pick.choice(data.CANCEL_REASONS)
        return visit

    # --- Bookings ahead and today's live queue ---------------------------------------------

    @staticmethod
    def not_yet_booked(business, date):
        visits = Appointment.objects.filter(business=business, queue_day__date=date)
        busy = set(visits.values_list("customer_id", flat=True))
        return [person for person in business.customers.all() if person.pk not in busy]

    def book_slots(self, business, person, date, count, after=None):
        """Book some free times through the normal booking rules."""
        made = []
        offered = list(person.services.all())
        for _ in range(count if offered else 0):
            service = self.random.choice(offered)
            slots = day_slots(business, person, date, service.duration_minutes).slots
            free = [
                slot
                for slot in slots
                if slot.available and (after is None or slot.starts_at >= after)
            ]
            # Someone has at most one booking with a business on one day.
            people = self.not_yet_booked(business, date)
            if not free or not people:
                break
            customer = self.random.choice(people)
            made.append(
                book(
                    business,
                    service,
                    person,
                    self.random.choice(free).starts_at,
                    full_name=customer.full_name,
                    phone=customer.phone,
                    user=customer.user,
                    actor=customer.user or self.desk(business),
                    by_reception=customer.user is None,
                )
            )
        return made

    @staticmethod
    def desk(business):
        return business.memberships.get(role=Role.RECEPTION).user

    def finish_earlier(self, day):
        """Bookings made on an earlier run whose time has passed today."""
        earlier = day.appointments.filter(
            status__in=[Status.CONFIRMED, Status.PENDING], starts_at__lt=self.now
        )
        for visit in earlier:
            over = visit.ends_at + minutes(6) <= self.now
            visit.status = Status.COMPLETED if over else Status.CHECKED_IN
            visit.checked_in_at = min(visit.starts_at - minutes(4), self.now)
            visit.queue_at = visit.starts_at
            if over:
                visit.called_at = visit.last_called_at = visit.starts_at + minutes(3)
                visit.service_started_at = visit.starts_at + minutes(4)
                visit.finished_at = visit.ends_at + minutes(5)
            visit.save()

    def add_upcoming(self, business, people):
        for ahead in range(1, AHEAD_DAYS + 1):
            date = business.today() + timedelta(days=ahead)
            for person in people:
                self.book_slots(business, person, date, max(1, 4 - ahead // 2))

    def fill_today(self, business):
        today = business.today()
        day = QueueDay.objects.filter(business=business, date=today).first()
        hours = business.opening_hours.filter(weekday=today.weekday()).first()
        local = self.now.astimezone(business.tz).time()
        if closed_reason(business, today) or (day and day.state != QueueDay.State.NOT_STARTED):
            return
        if not hours.opens_at <= local < hours.closes_at:
            return
        desk = self.desk(business)
        if day:
            self.finish_earlier(day)
        self.past_visits(business, today, until=self.now)
        queue.start_queue(business, desk)
        opened = datetime.combine(today, hours.opens_at, tzinfo=business.tz)
        QueueDay.objects.filter(business=business, date=today).update(opened_at=opened)

        for person in business.professionals.all():
            shift = person.shifts.filter(weekday=today.weekday()).first()
            offered = list(person.services.all())
            if not shift or not offered or not shift.starts_at <= local < shift.ends_at:
                continue
            for _ in range(self.random.randint(2, 4)):
                free = [
                    guest for guest in self.not_yet_booked(business, today) if not guest.user_id
                ]
                if not free:
                    break
                guest = self.random.choice(free)
                visit = add_walk_in(
                    business,
                    self.random.choice(offered),
                    person,
                    full_name=guest.full_name,
                    phone=guest.phone,
                    actor=desk,
                )
                arrived = self.now - minutes(self.random.randint(6, 38))
                Appointment.objects.filter(pk=visit.pk).update(
                    checked_in_at=arrived, queue_at=arrived, created_at=arrived
                )
            waiting = person.appointments.filter(
                business=business, queue_day__date=today, status=Status.CHECKED_IN
            )
            if not waiting.exists():
                continue
            current = queue.call_next(business, person, person.user or desk)
            queue.start_service(current, person.user or desk)
            begun = self.now - minutes(self.random.randint(2, 9))
            Appointment.objects.filter(pk=current.pk).update(
                called_at=begun, last_called_at=begun, service_started_at=begun
            )
            self.book_slots(business, person, today, 3)
