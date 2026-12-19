from django.core.management.base import BaseCommand
from django.db import transaction

from apps.businesses.models import Category
from apps.services.models import ServiceType

# Names shown in the product video.
CATEGORIES = {
    ("clinics", "Doctors & Clinics"): [
        "Aesthetics",
        "Cosmetic",
        "Diagnostics",
        "Medical Skin",
        "Pediatrics",
        "Preventive",
        "Primary Care",
        "Restorative",
    ],
    ("salons", "Salons & Beauty"): ["Color", "Hair", "Package", "Shave"],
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
