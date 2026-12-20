from django.core.management.base import BaseCommand
from django.db import transaction

from apps.businesses.models import Category
from apps.services.models import ServiceType

# The first two are shown in the product video. The others follow the industries in the proposal.
CATEGORIES = {
    ("clinics", "Doctors & Clinics"): [
        "Aesthetics",
        "Cosmetic",
        "Diagnostics",
        "Eye Care",
        "Medical Skin",
        "Pediatrics",
        "Preventive",
        "Primary Care",
        "Restorative",
    ],
    ("salons", "Salons & Beauty"): ["Color", "Hair", "Make-up", "Nails", "Package", "Shave"],
    ("hospitals", "Hospitals & Labs"): [
        "Blood Tests",
        "Health Packages",
        "Imaging",
        "Maternity",
        "Specialist OPD",
    ],
    ("wellness", "Spa & Wellness"): ["Body Care", "Massage", "Physiotherapy", "Yoga"],
    ("repairs", "Repair & Service Centers"): [
        "Car Service",
        "Diagnosis",
        "Laptop Repair",
        "Phone Repair",
        "Tyres & Battery",
    ],
    ("pets", "Pet Care"): ["Grooming", "Pet Health", "Pet Vaccination"],
}


class Command(BaseCommand):
    help = "Create the starting categories and service types. Existing ones are left unchanged."

    @transaction.atomic
    def handle(self, *args, **options):
        for order, ((slug, name), types) in enumerate(CATEGORIES.items()):
            category, _ = Category.objects.get_or_create(
                slug=slug, defaults={"name": name, "sort_order": order}
            )
            for type_name in types:
                ServiceType.objects.get_or_create(category=category, name=type_name)
        self.stdout.write("Categories are ready.")
