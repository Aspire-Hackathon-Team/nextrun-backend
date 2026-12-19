import io
import re

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.businesses.models import Business, Category, Membership
from apps.businesses.services import review_business

from .conftest import SUNDAY, TOMORROW, at, book, client_for, code, make_user

pytestmark = pytest.mark.django_db

APPLICATION = {
    "name": "Glow Salon",
    "category": "clinics",
    "phone": "042 1234567",
    "email": "g@example.com",
    "city": "Lahore",
    "address": "2 Road",
    "timezone": "Asia/Karachi",
    "currency": "PKR",
    "token_prefix": "GL",
}


def test_application_is_hidden_until_approved(customer, django_user_model):
    Category.objects.create(name="Clinics", slug="clinics")
    client = client_for(customer)
    response = client.post("/api/v1/business-applications/", {**APPLICATION, "status": "APPROVED"})
    assert response.status_code == 201, response.data
    assert response.data["status"] == "PENDING"
    slug = response.data["slug"]
    assert client.get(f"/api/v1/businesses/{slug}/").status_code == 404
    assert client.get(f"/api/v1/manage/{slug}/settings/").status_code == 200

    admin = make_user("root@example.com")
    review_business(Business.objects.get(slug=slug), admin, "APPROVED")
    assert client.get(f"/api/v1/businesses/{slug}/").status_code == 200
    assert "approved" in mail.outbox[-1].body
    duplicate = client.post("/api/v1/business-applications/", APPLICATION)
    assert "token_prefix" in duplicate.data["error"]["fields"]


def test_application_needs_confirmed_email():
    Category.objects.create(name="Clinics", slug="clinics")
    client = client_for(make_user("new@example.com", verified=False))
    response = client.post("/api/v1/business-applications/", APPLICATION)
    assert response.status_code == 403
    assert code(response) == "email_not_verified"


def test_owner_cannot_approve_own_business(shop):
    shop.business.status = "PENDING"
    shop.business.save()
    client_for(shop.owner).patch(shop.url("profile/"), {"status": "APPROVED", "city": "Multan"})
    shop.business.refresh_from_db()
    assert shop.business.status == "PENDING"
    assert shop.business.city == "Multan"


# --- Roles and isolation -------------------------------------------------------------------

READS = {
    "profile/": "OR",
    "opening-hours/": "OR",
    "breaks/": "OR",
    "closures/": "OR",
    "settings/": "OR",
    "services/": "OR",
    "professionals/": "OR",
    "members/": "O",
    "invitations/": "O",
    "message-templates/": "O",
    "appointments/": "ORS",
    "customers/": "OR",
    "queue/": "ORS",
    "dashboard/": "OR",
    "notifications/": "OR",
    "activity/": "O",
    "reports/?date_from=2027-01-01&date_to=2027-01-04": "O",
    "reports/export/?date_from=2027-01-01&date_to=2027-01-04": "O",
}


@pytest.mark.parametrize(("path", "allowed"), READS.items())
def test_read_permissions(shop, rival, customer, path, allowed):
    for user, letter in ((shop.owner, "O"), (shop.reception, "R"), (shop.staff, "S")):
        expected = 200 if letter in allowed else 403
        assert client_for(user).get(shop.url(path)).status_code == expected, (path, letter)
    # Outsiders, even owners elsewhere, cannot tell that the page exists.
    for outsider in (customer, rival.owner):
        assert client_for(outsider).get(shop.url(path)).status_code == 404
    assert client_for().get(shop.url(path)).status_code == 401


@pytest.mark.parametrize(
    ("method", "path", "data"),
    [
        ("patch", "profile/", {"name": "X"}),
        ("patch", "settings/", {"buffer_minutes": 1}),
        ("post", "services/", {}),
        ("post", "professionals/", {}),
        ("post", "closures/", {}),
        ("post", "invitations/", {}),
        ("put", "opening-hours/", []),
        ("put", "message-templates/CANCELLED/", {"body": "x"}),
    ],
)
def test_only_owner_changes_setup(shop, method, path, data):
    for user in (shop.reception, shop.staff):
        assert getattr(client_for(user), method)(shop.url(path), data).status_code == 403


@pytest.mark.parametrize(
    ("path", "data"),
    [
        ("queue/start/", {}),
        ("queue/pause/", {}),
        ("queue/close/", {}),
        ("queue/delay/", {}),
        ("queue/walk-ins/", {}),
        ("queue/check-in/", {}),
        ("appointments/", {}),
    ],
)
def test_staff_cannot_run_the_front_desk(shop, path, data):
    assert client_for(shop.staff).post(shop.url(path), data).status_code == 403


def test_records_of_another_business_are_unreachable(shop, rival, customer):
    reference = book(rival, customer).data["reference"]
    owner = client_for(shop.owner)
    assert owner.get(shop.url(f"appointments/{reference}/")).status_code == 404
    assert owner.post(shop.url(f"appointments/{reference}/cancel/")).status_code == 404
    assert owner.patch(shop.url(f"services/{rival.service.pk}/"), {}).status_code == 404
    response = owner.patch(
        shop.url(f"professionals/{shop.doctor.pk}/"), {"service_ids": [rival.service.pk]}
    )
    assert response.status_code == 400
    response = shop.walk_in(professional=rival.doctor.pk)
    assert response.status_code == 400


def test_removed_member_loses_access(shop):
    Membership.objects.filter(user=shop.reception).update(is_active=False)
    assert client_for(shop.reception).get(shop.url("queue/")).status_code == 404


def test_suspended_business_is_read_only_and_hidden(shop):
    shop.business.status = "SUSPENDED"
    shop.business.save()
    owner = client_for(shop.owner)
    assert owner.get(shop.url("profile/")).status_code == 200
    assert code(owner.patch(shop.url("profile/"), {"name": "X"})) == "business_not_active"
    assert client_for().get("/api/v1/businesses/harborview/").status_code == 404


# --- Team ----------------------------------------------------------------------------------


def test_invitation_links_login_to_professional(shop):
    response = client_for(shop.owner).post(
        shop.url("invitations/"),
        {
            "email": "Two@example.com",
            "role": "STAFF",
            "professional": shop.other_doctor.pk,
        },
    )
    assert response.status_code == 201, response.data
    token = re.search(r"token=(\S+)", response.data["invitation_url"])[1]
    listed = client_for(shop.owner).get(shop.url("invitations/")).data["results"][0]
    assert listed["invitation_url"] is None

    stranger = make_user("stranger@example.com")
    accept = "/api/v1/invitations/accept/"
    assert code(client_for(stranger).post(accept, {"token": token})) == "wrong_account"
    invited = make_user("two@example.com")
    assert client_for(invited).post(accept, {"token": token}).data["role"] == "STAFF"
    shop.other_doctor.refresh_from_db()
    assert shop.other_doctor.user == invited
    assert client_for(invited).post(accept, {"token": token}).status_code == 400


def test_last_owner_cannot_be_removed(shop):
    member = Membership.objects.get(user=shop.owner)
    owner = client_for(shop.owner)
    assert code(owner.delete(shop.url(f"members/{member.pk}/"))) == "last_owner"
    assert code(owner.patch(shop.url(f"members/{member.pk}/"), {"role": "STAFF"})) == "last_owner"
    desk = Membership.objects.get(user=shop.reception)
    assert owner.patch(shop.url(f"members/{desk.pk}/"), {"role": "OWNER"}).status_code == 200
    assert owner.delete(shop.url(f"members/{member.pk}/")).status_code == 204


# --- Setup ---------------------------------------------------------------------------------


def test_service_validation_and_delete_rules(shop, customer):
    owner = client_for(shop.owner)
    data = {"name": "Checkup", "service_type": shop.service.service_type_id, "duration_minutes": 20}
    assert owner.post(shop.url("services/"), data).status_code == 400  # name already used
    bad = owner.post(shop.url("services/"), {**data, "name": "B", "duration_minutes": 1})
    assert "duration_minutes" in bad.data["error"]["fields"]
    good = owner.post(
        shop.url("services/"), {**data, "name": "B", "professional_ids": [shop.doctor.pk]}
    )
    assert good.status_code == 201
    assert owner.delete(shop.url(f"services/{good.data['id']}/")).status_code == 204
    book(shop, customer)
    assert code(owner.delete(shop.url(f"services/{shop.service.pk}/"))) == "in_use"


def test_shifts_are_replaced_and_must_not_overlap(shop):
    owner, url = client_for(shop.owner), shop.url(f"professionals/{shop.doctor.pk}/")
    shifts = [
        {"weekday": 0, "starts_at": "09:00", "ends_at": "12:00"},
        {"weekday": 0, "starts_at": "11:00", "ends_at": "13:00"},
    ]
    assert owner.patch(url, {"shifts": shifts}).status_code == 400
    response = owner.patch(url, {"shifts": shifts[:1]})
    assert len(response.data["shifts"]) == 1


def test_closure_reports_affected_bookings(shop, customer):
    reference = book(shop, customer, at(11, day=TOMORROW)).data["reference"]
    response = client_for(shop.owner).post(
        shop.url("closures/"),
        {
            "starts_on": str(TOMORROW),
            "ends_on": str(TOMORROW),
            "reason": "Holiday",
        },
    )
    assert response.status_code == 201, response.data
    assert response.data["affected_bookings"] == [reference]
    wrong = client_for(shop.owner).post(
        shop.url("closures/"), {"starts_on": str(SUNDAY), "ends_on": str(TOMORROW)}
    )
    assert wrong.status_code == 400


def test_photo_is_checked_and_re_encoded(shop):
    owner, url = client_for(shop.owner), shop.url("photo/")
    picture = io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "secret description"
    Image.new("RGB", (2000, 1000), "red").save(picture, "JPEG", exif=exif)
    upload = SimpleUploadedFile("a.jpg", picture.getvalue(), "image/jpeg")
    response = owner.put(url, {"file": upload}, format="multipart")
    assert response.status_code == 200, response.data
    shop.business.refresh_from_db()
    with Image.open(shop.business.photo) as stored:
        assert stored.size == (1600, 800)
        assert not stored.getexif()
    fake = SimpleUploadedFile("a.jpg", b"<script>alert(1)</script>", "image/jpeg")
    assert owner.put(url, {"file": fake}, format="multipart").status_code == 400


# --- Directory -----------------------------------------------------------------------------


def test_directory_search_filter_and_order(shop, rival, customer):
    client = client_for()

    def names(**params):
        response = client.get("/api/v1/businesses/", params)
        assert response.status_code == 200, response.data
        return [row["slug"] for row in response.data["results"]]

    assert names(search="harbor") == ["harborview"]
    assert names(search="checkup", ordering="name") == ["harborview", "rival"]
    assert names(city="lahore", neighborhood="gulberg", category="clinics", ordering="name") == [
        "harborview",
        "rival",
    ]
    assert names(service_type=shop.service.service_type_id, ordering="name")
    assert names(category="salons") == []
    shop.walk_in()
    assert names(ordering="waiting") == ["rival", "harborview"]
    assert client.get("/api/v1/businesses/", {"ordering": "x"}).status_code == 400


def test_card_shows_live_queue_and_new_without_ratings(shop):
    shop.start()
    shop.walk_in()
    shop.walk_in(phone="03001112223")
    shop.call_next()
    card = client_for().get("/api/v1/businesses/").data["results"][0]
    assert card["rating"] is None
    assert card["live"] == {
        "is_open": True,
        "queue_state": "OPEN",
        "waiting_count": 1,
        "serving_tokens": ["H-101"],
        # The second professional is free, so a newcomer does not need to wait.
        "wait": {"min_minutes": 0, "max_minutes": 0},
    }
    stats = client_for().get("/api/v1/stats/").data
    assert stats == {"active_locations": 1, "guests_in_queue": 1}


def test_directory_query_count_does_not_grow(shop, rival, django_assert_max_num_queries):
    client = client_for()
    client.get("/api/v1/businesses/")
    with django_assert_max_num_queries(8):
        assert client.get("/api/v1/businesses/").data["count"] == 2


def test_saved_businesses(shop, customer):
    client = client_for(customer)
    url = "/api/v1/me/saved-businesses/"
    assert client.put(f"{url}harborview/").status_code == 204
    assert client.put(f"{url}harborview/").status_code == 204
    assert [row["slug"] for row in client.get(url).data["results"]] == ["harborview"]
    client.delete(f"{url}harborview/")
    assert client.get(url).data["count"] == 0
