"""Create a real (non-demo) organization, its first location and the owner account.

Run once on a fresh production database::

    python manage.py create_restaurant --org "Acme Bistro Group" --location "Downtown" \\
        --owner-email owner@example.com --owner-name "Olivia Owner" \\
        --timezone America/New_York --currency USD

The owner password is read from ``ORION_OWNER_PASSWORD`` or prompted for; it is never a flag, so it
stays out of shell history and process lists. Owners must enrol two-step sign-in at first login.
Refuses to run if the email already exists or the organization slug is taken.
"""

import os
from getpass import getpass
from typing import Any
from zoneinfo import ZoneInfo

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from apps.accounts import services as accounts_services
from apps.accounts.models import User
from apps.accounts.permissions import Role
from apps.tenancy import services as tenancy_services
from apps.tenancy.models import Organization


class Command(BaseCommand):
    help = (
        "Create an organization, its first location and the owner account (production bootstrap)."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--org", required=True, help="Organization (company) name.")
        parser.add_argument("--location", required=True, help="First location name.")
        parser.add_argument("--owner-email", required=True)
        parser.add_argument("--owner-name", required=True)
        parser.add_argument("--timezone", default=None, help="IANA name, e.g. America/New_York.")
        parser.add_argument("--currency", default=None, help="ISO 4217 code, e.g. USD.")

    def handle(self, *args: Any, **opts: Any) -> None:
        tz = opts["timezone"]
        if tz:
            try:
                ZoneInfo(tz)
            except Exception as exc:
                raise CommandError(f"Unknown timezone: {tz}") from exc
        currency = (opts["currency"] or "").upper() or None
        if currency and len(currency) != 3:
            raise CommandError("Currency must be a 3-letter ISO code.")
        email = opts["owner_email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError("A user with that email already exists.")
        slug = slugify(opts["org"])
        if Organization.objects.filter(slug=slug).exists():
            raise CommandError("An organization with that name already exists.")

        # Stray spaces or a trailing newline from a pasted env value would lock the owner out.
        password = (os.environ.get("ORION_OWNER_PASSWORD") or getpass("Owner password: ")).strip()
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            raise CommandError("; ".join(exc.messages)) from exc

        with transaction.atomic():
            org = tenancy_services.create_organization(name=opts["org"])
            brand = tenancy_services.create_brand(organization=org, name=opts["org"])
            location = tenancy_services.create_location(
                brand=brand,
                name=opts["location"],
                timezone_name=tz,
                currency=currency,
            )
            owner = accounts_services.create_user(
                email=email, full_name=opts["owner_name"], password=password
            )
            accounts_services.grant_role(user=owner, organization=org, role=Role.OWNER)
        self.stdout.write(
            self.style.SUCCESS(
                f"Created {org.name} / {location.name}. Sign in as {email}; "
                "you will be asked to set up two-step verification."
            )
        )
