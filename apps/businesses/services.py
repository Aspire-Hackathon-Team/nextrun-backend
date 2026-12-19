import hashlib
import io
import secrets
import uuid
from datetime import timedelta

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.common.email import send_email_in_background
from apps.common.exceptions import Conflict, Forbidden
from apps.common.links import frontend_url
from apps.services.models import Professional

from .models import Business, BusinessSettings, Invitation, Membership, Role
from .serializers import unique_slug

PHOTO_MAX_BYTES = 5 * 1024 * 1024
PHOTO_MAX_PIXELS = 40_000_000
PHOTO_SIZE = (1600, 1600)
INVITATION_DAYS = 7


def apply_for_business(user, **fields) -> Business:
    if not user.email_verified_at:
        raise Forbidden("email_not_verified", "Please confirm your email address first.")
    with transaction.atomic():
        business = Business.objects.create(slug=unique_slug(fields["name"]), **fields)
        BusinessSettings.objects.create(business=business)
        Membership.objects.create(user=user, business=business, role=Role.OWNER)
        record(business, user, "business_applied", f"{business.name} applied to join")
    return business


def review_business(business, admin, status, reason="") -> Business:
    """Super Admin decision: approve, reject or suspend."""
    with transaction.atomic():
        business.status = status
        business.status_reason = reason
        business.reviewed_by = admin
        business.reviewed_at = timezone.now()
        business.save(
            update_fields=["status", "status_reason", "reviewed_by", "reviewed_at", "updated_at"]
        )
        label = business.get_status_display().lower()
        record(
            business,
            admin,
            f"business_{status.lower()}",
            f"{business.name} is {label}",
            reason=reason,
        )
    owners = business.memberships.filter(role=Role.OWNER, is_active=True).select_related("user")
    for owner in owners:
        if owner.user.email_verified_at:
            text = f"{business.name} is now {label} on NexTurn."
            send_email_in_background(
                owner.user.email,
                f"{business.name}: {label}",
                f"{text}\n\nReason: {reason}" if reason else text,
            )
    return business


# --- Photo ---------------------------------------------------------------------------------


def set_photo(business, upload) -> Business:
    """Check and re-encode the image. This also removes hidden data such as GPS location."""
    if upload.size > PHOTO_MAX_BYTES:
        raise ValidationError({"file": ["The photo must be 5 MB or smaller."]})
    try:
        upload.seek(0)
        image = Image.open(upload, formats=["JPEG", "PNG", "WEBP"])
        if image.width * image.height > PHOTO_MAX_PIXELS:
            raise ValidationError({"file": ["The photo has too many pixels."]})
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValidationError({"file": ["Please upload a JPEG, PNG or WebP image."]}) from error
    image.thumbnail(PHOTO_SIZE)
    output = io.BytesIO()
    image.save(output, "JPEG", quality=85, optimize=True)
    old = business.photo.name
    business.photo.save(f"{uuid.uuid4().hex}.jpg", ContentFile(output.getvalue()), save=False)
    business.save(update_fields=["photo", "updated_at"])
    if old:
        business.photo.storage.delete(old)
    return business


def remove_photo(business):
    if business.photo:
        business.photo.delete(save=False)
        business.save(update_fields=["photo", "updated_at"])


# --- Members and invitations ---------------------------------------------------------------


def _hash(token) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite(business, actor, *, email, role, professional=None) -> tuple[Invitation, str]:
    email = email.strip().lower()
    if business.memberships.filter(user__email=email, is_active=True).exists():
        raise Conflict("already_member", "This person already has access.")
    if professional and professional.user_id:
        raise Conflict("already_linked", "This professional already has a login.")
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        # A new invitation replaces an earlier open one.
        business.invitations.filter(email=email, accepted_at__isnull=True).delete()
        invitation = Invitation.objects.create(
            business=business,
            email=email,
            role=role,
            professional=professional,
            token_hash=_hash(token),
            invited_by=actor,
            expires_at=timezone.now() + timedelta(days=INVITATION_DAYS),
        )
        record(business, actor, "member_invited", f"New {invitation.get_role_display()} invited")
    link = frontend_url("invitation", token=token)
    send_email_in_background(
        email,
        f"Join {business.name} on NexTurn",
        f"{actor.full_name} invited you to join {business.name} as "
        f"{invitation.get_role_display().lower()}.\n\n"
        f"Sign in or register with this email address, then open:\n{link}\n\n"
        f"The invitation works for {INVITATION_DAYS} days.",
    )
    return invitation, link


def accept_invitation(user, token) -> Membership:
    with transaction.atomic():
        invitation = (
            Invitation.objects.select_for_update(of=("self",))
            .select_related("business", "professional")
            .filter(
                token_hash=_hash(token), accepted_at__isnull=True, expires_at__gt=timezone.now()
            )
            .first()
        )
        if invitation is None:
            raise ValidationError({"token": ["This invitation is invalid or has expired."]})
        if invitation.email != user.email:
            raise Forbidden("wrong_account", "This invitation was sent to another email address.")
        membership, _ = Membership.objects.update_or_create(
            user=user,
            business=invitation.business,
            defaults={"role": invitation.role, "is_active": True},
        )
        if invitation.professional_id and not invitation.professional.user_id:
            link_professional(invitation.business, user, invitation.professional)
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["accepted_at", "updated_at"])
        record(
            invitation.business,
            user,
            "member_joined",
            f"{user.full_name} joined as {membership.get_role_display()}",
        )
    return membership


def link_professional(business, user, professional):
    """Connect a login to one professional, or to none."""
    with transaction.atomic():
        Professional.objects.filter(business=business, user=user).update(user=None)
        if professional is None:
            return
        try:
            with transaction.atomic():
                updated = Professional.objects.filter(
                    pk=professional.pk, business=business, user__isnull=True
                ).update(user=user)
        except IntegrityError:
            updated = 0
        if not updated:
            raise Conflict("already_linked", "This professional already has a login.")


def update_member(member, actor, *, role=None, is_active=None) -> Membership:
    """Change access, keeping at least one active owner."""
    business = member.business
    with transaction.atomic():
        Business.objects.select_for_update().get(pk=business.pk)
        member.refresh_from_db()
        new_role = role or member.role
        new_active = member.is_active if is_active is None else is_active
        loses_owner = (
            member.role == Role.OWNER
            and member.is_active
            and (new_role != Role.OWNER or not new_active)
        )
        if loses_owner and not (
            business.memberships.filter(role=Role.OWNER, is_active=True, user__is_active=True)
            .exclude(pk=member.pk)
            .exists()
        ):
            raise Conflict("last_owner", "A business needs at least one active owner.")
        member.role, member.is_active = new_role, new_active
        member.save()
        record(
            business,
            actor,
            "member_updated",
            f"Access of {member.user.full_name} changed",
            role=new_role,
            is_active=new_active,
        )
    return member
