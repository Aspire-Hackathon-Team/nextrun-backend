from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from apps.common.email import send_email_in_background
from apps.common.links import frontend_url

from .models import User

VERIFY_SALT = "nexturn.verify-email"
VERIFY_MAX_AGE = 60 * 60 * 24 * 3


def issue_tokens(user) -> dict:
    refresh = RefreshToken.for_user(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def revoke_all_sessions(user):
    tokens = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create(
        (BlacklistedToken(token=token) for token in tokens), ignore_conflicts=True
    )


def register(*, email, password, full_name, phone="") -> None:
    """Create an account. If the address is taken, its owner is told by email instead."""
    email = email.strip().lower()
    try:
        with transaction.atomic():
            user = User.objects.create_user(email, password, full_name=full_name, phone=phone)
    except IntegrityError:
        send_email_in_background(
            email,
            "You already have a NexTurn account",
            "Someone tried to register with this email address, which already has an account.\n"
            "If it was you, sign in or use 'Forgot password'. Otherwise ignore this message.",
        )
        return
    send_verification(user)


def send_verification(user, new_email=None):
    target = (new_email or user.email).strip().lower()
    token = signing.dumps({"user": user.pk, "from": user.email, "to": target}, salt=VERIFY_SALT)
    link = frontend_url("verify_email", token=token)
    send_email_in_background(
        target,
        "Confirm your email for NexTurn",
        f"Please confirm this email address by opening the link below. It works for 3 days.\n\n"
        f"{link}\n\nIf you did not ask for this, ignore this message.",
    )


def verify_email(token) -> User | None:
    """Confirm an address, or switch to a new one. None means the link is not valid."""
    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=VERIFY_MAX_AGE)
    except signing.BadSignature:
        return None
    user = User.objects.filter(pk=data["user"], email=data["from"], is_active=True).first()
    if user is None:
        return None
    user.email = data["to"]
    user.email_verified_at = timezone.now()
    try:
        with transaction.atomic():
            user.save(update_fields=["email", "email_verified_at", "updated_at"])
    except IntegrityError:
        return None
    return user


def send_password_reset(email):
    user = User.objects.filter(email=email.strip().lower(), is_active=True).first()
    if user is None:
        return
    link = frontend_url(
        "reset_password",
        uid=urlsafe_base64_encode(force_bytes(user.pk)),
        token=default_token_generator.make_token(user),
    )
    send_email_in_background(
        user.email,
        "Reset your NexTurn password",
        f"Open this link to choose a new password. It works for 1 hour.\n\n{link}\n\n"
        "If you did not ask for this, ignore this message.",
    )


def user_for_reset(uid, token) -> User | None:
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uid)), is_active=True)
    except (User.DoesNotExist, ValueError, OverflowError):
        return None
    return user if default_token_generator.check_token(user, token) else None


def set_password(user, password):
    with transaction.atomic():
        user.set_password(password)
        user.save(update_fields=["password", "updated_at"])
        revoke_all_sessions(user)
