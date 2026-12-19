"""Who may do what inside one business. Every management view goes through here."""

from django.http import Http404
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated

from apps.common.exceptions import Conflict

from .models import Business, Membership, Role

OWNER_ONLY = (Role.OWNER,)
FRONT_DESK = (Role.OWNER, Role.RECEPTION)
EVERYONE = (Role.OWNER, Role.RECEPTION, Role.STAFF)


class BusinessAccessMixin:
    """Loads the business from the URL and checks the user's role in it.

    Non-members get 404, so they cannot learn that a business exists.
    """

    permission_classes = [IsAuthenticated]
    read_roles = FRONT_DESK
    write_roles = OWNER_ONLY
    business = None
    membership = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.membership = (
            Membership.objects.select_related("business__settings", "business__category")
            .filter(user=request.user, business__slug=kwargs["slug"], is_active=True)
            .first()
        )
        if self.membership is None:
            raise Http404
        self.business = self.membership.business
        reading = request.method in SAFE_METHODS
        if self.membership.role not in (self.read_roles if reading else self.write_roles):
            raise PermissionDenied("Your role does not allow this action.")
        if not reading and self.business.status == Business.Status.SUSPENDED:
            raise Conflict("business_not_active", "This business is suspended.")

    @property
    def is_staff_only(self) -> bool:
        return self.membership.role == Role.STAFF

    def limit_to_own_line(self, queryset):
        """Staff see only visits assigned to them."""
        if self.is_staff_only:
            return queryset.filter(professional__user=self.request.user)
        return queryset

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context.update(business=self.business, membership=self.membership)
        return context
