import os
import subprocess
import sys

import pytest
from django.contrib import admin
from django.core import mail
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from rest_framework.throttling import SimpleRateThrottle

from apps.businesses.models import Business

from .conftest import book, client_for, code, make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def panel(clock):
    root = make_user("root@example.com", is_staff=True, is_superuser=True)
    client = Client()
    client.force_login(root, backend="django.contrib.auth.backends.ModelBackend")
    return client


def test_health():
    assert client_for().get("/api/v1/health/").data == {"status": "ok"}


def test_schema_has_no_errors(tmp_path):
    call_command("spectacular", file=str(tmp_path / "s.yml"), validate=True, fail_on_warn=True)
    assert client_for().get("/api/docs/").status_code == 200


def test_cors_allows_only_the_website():
    def preflight(origin):
        return client_for().options(
            "/api/v1/stats/",
            headers={
                "origin": origin,
                "access-control-request-method": "GET",
                "access-control-request-headers": "authorization,if-none-match",
            },
        )

    assert preflight("https://app.test")["Access-Control-Allow-Origin"] == "https://app.test"
    assert "Access-Control-Allow-Origin" not in preflight("https://evil.test")


def test_rate_limit(monkeypatch):
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "lookup", "2/min")
    client = client_for()
    replies = [client.get("/api/v1/track/lookup/?token=H-1") for _ in range(3)]
    assert [reply.status_code for reply in replies] == [404, 404, 429]
    assert code(replies[2]) == "rate_limited"
    assert replies[2]["Retry-After"]


def test_every_admin_page_opens(panel, shop, customer):
    book(shop, customer, notes="Private symptom")
    page = panel.get("/admin/")
    assert page.status_code == 200
    for model, model_admin in admin.site._registry.items():
        name = f"admin:{model._meta.app_label}_{model._meta.model_name}"
        assert panel.get(reverse(f"{name}_changelist"), {"q": "a"}).status_code == 200, name
        obj = model.objects.first()
        if obj:
            page = panel.get(reverse(f"{name}_change", args=[obj.pk]))
            assert page.status_code == 200, name
            assert b"Private symptom" not in page.content
        if model_admin.has_add_permission(page.wsgi_request):
            assert panel.get(reverse(f"{name}_add")).status_code == 200, name


def test_admin_is_closed_to_business_users(shop):
    client = Client()
    client.force_login(shop.owner, backend="django.contrib.auth.backends.ModelBackend")
    assert client.get("/admin/").status_code == 302


def test_admin_approves_and_informs_owner(panel, shop):
    Business.objects.update(status="PENDING")
    response = panel.post(
        reverse("admin:businesses_business_changelist"),
        {
            "action": "approve",
            "_selected_action": [shop.business.pk],
        },
    )
    assert response.status_code == 302
    shop.business.refresh_from_db()
    assert shop.business.status == "APPROVED"
    assert shop.business.reviewed_by.email == "root@example.com"
    assert mail.outbox[-1].to == [shop.owner.email]


def test_rejecting_needs_a_reason(panel, shop):
    from django.forms.models import model_to_dict

    from apps.businesses.admin import BusinessAdmin, BusinessForm

    form_class = BusinessAdmin(Business, admin.site).get_form(
        panel.get("/admin/").wsgi_request, shop.business
    )
    assert issubclass(form_class, BusinessForm)
    data = {k: v for k, v in model_to_dict(shop.business).items() if v not in (None, "")}
    data["status"] = "SUSPENDED"
    assert "status_reason" in form_class(data, instance=shop.business).errors
    assert form_class({**data, "status_reason": "Spam"}, instance=shop.business).is_valid()


def test_starter_data_can_be_loaded_twice():
    from apps.businesses.models import Category

    call_command("load_categories")
    count = Category.objects.count()
    call_command("load_categories")
    assert Category.objects.count() == count > 0
    rows = client_for().get("/api/v1/categories/").data
    assert [row["slug"] for row in rows][:2] == ["clinics", "salons"]


def run_production(**extra):
    env = {
        "PATH": os.environ["PATH"],
        "DJANGO_SETTINGS_MODULE": "config.settings.production",
        **extra,
    }
    return subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_production_settings():
    if os.path.exists(".env"):
        pytest.skip("A local .env file would change the result.")
    missing = run_production()
    assert missing.returncode != 0
    assert "SECRET_KEY" in missing.stderr
    ready = run_production(
        SECRET_KEY="k9" * 20 + "x7_Qm!" * 5,
        ALLOWED_HOSTS="api.example.com",
        DATABASE_URL="postgres://u:p@db.example.com/n",
        FRONTEND_BASE_URL="https://app.example.com",
        CORS_ALLOWED_ORIGINS="https://app.example.com",
    )
    # Subdomain-wide HSTS is left off on purpose: the host's domain is not ours.
    assert "security.W005" in ready.stderr
    assert "security.W021" in ready.stderr
    assert ready.stderr.count("(security.W") == 2, ready.stderr
