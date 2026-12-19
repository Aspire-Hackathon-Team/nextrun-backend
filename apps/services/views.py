from drf_spectacular.utils import extend_schema

from apps.businesses.views import BusinessItemView, BusinessListCreateView

from .models import Professional, Service
from .serializers import ProfessionalSerializer, ServiceSerializer


class ServiceQueryMixin:
    serializer_class = ServiceSerializer
    model = Service

    def get_queryset(self):
        return (
            super().get_queryset().select_related("service_type").prefetch_related("professionals")
        )


class ProfessionalQueryMixin:
    serializer_class = ProfessionalSerializer
    model = Professional

    def get_queryset(self):
        return super().get_queryset().select_related("user").prefetch_related("services", "shifts")


@extend_schema(tags=["Manage: setup"])
class ServiceListView(ServiceQueryMixin, BusinessListCreateView):
    """Services offered by the business."""


@extend_schema(tags=["Manage: setup"])
class ServiceView(ServiceQueryMixin, BusinessItemView):
    """One service. Deleting is refused once it has appointments."""


@extend_schema(tags=["Manage: team"])
class ProfessionalListView(ProfessionalQueryMixin, BusinessListCreateView):
    """Doctors, stylists and others who serve customers, with their weekly shifts."""


@extend_schema(tags=["Manage: team"])
class ProfessionalView(ProfessionalQueryMixin, BusinessItemView):
    """One professional. Sending `shifts` replaces the whole week."""
