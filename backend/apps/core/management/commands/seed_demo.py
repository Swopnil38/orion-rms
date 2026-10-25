"""Create the "Demo Bistro" organization for local development and demos.

Idempotent: running it twice leaves one copy. Later releases extend it with menu, staff
schedules and sales history as those features land.
"""

import time as time_module
from datetime import time
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts import services as accounts_services
from apps.accounts.models import User
from apps.accounts.permissions import Role
from apps.tenancy import services as tenancy_services
from apps.tenancy.models import Brand, Location, Organization

from ..seed.accounting import seed_accounting
from ..seed.assistant import seed_assistant
from ..seed.engagement import seed_engagement
from ..seed.finance import seed_finance
from ..seed.floor import seed_floor
from ..seed.integrations import seed_integrations
from ..seed.intelligence import seed_intelligence
from ..seed.inventory import seed_inventory
from ..seed.kitchen import seed_kitchen
from ..seed.menu import seed_menu
from ..seed.orders import seed_orders
from ..seed.partners import seed_partners
from ..seed.payments import seed_payments
from ..seed.public import seed_public
from ..seed.staff import seed_staff

DEMO_PASSWORD = "orion-demo-2026"  # noqa: S105 - local demo data only
DEMO_DOMAIN = "demo.orion.local"

DEMO_STAFF: list[tuple[str, str, str, str]] = [
    # email local part, full name, role, PIN
    ("owner", "Olivia Owner", Role.OWNER, "1000"),
    ("gm", "Gabe Manager", Role.GM, "2000"),
    ("shift", "Sam Shiftlead", Role.SHIFT_MANAGER, "3000"),
    ("chef", "Carmen Chef", Role.CHEF, "4000"),
    ("server", "Sofia Server", Role.SERVER, "5000"),
    ("server2", "Diego Server", Role.SERVER, "5001"),
    ("cashier", "Casey Cashier", Role.CASHIER, "6000"),
    ("host", "Hana Host", Role.HOST, "7000"),
    ("cook", "Kofi Cook", Role.COOK, "8000"),
    ("staff", "Theo Busser", Role.STAFF, "9000"),
]


class Command(BaseCommand):
    help = "Create the Demo Bistro organization, location and staff (local/dev only)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--allow-non-debug",
            action="store_true",
            help="Run even when DEBUG is off (staging demo environments only).",
        )

        parser.add_argument(
            "--history",
            action="store_true",
            help="Also replay closed trading history (never today) so dashboards have data.",
        )
        parser.add_argument(
            "--days", type=int, default=28, help="Days of history to create (with --history)."
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG and not options["allow_non_debug"]:
            raise CommandError("seed_demo only runs with DEBUG on (or --allow-non-debug).")
        if options["days"] < 1:
            raise CommandError("--days must be at least 1.")
        org, location = self._seed_base()
        if options["history"]:
            # Imported here: history replays time with freezegun, a dev-only dependency the
            # production image does not have, and the plain demo seed must still run there.
            from ..seed.history import seed_history

            # Outside the transaction above: events and queued work must fire as each check commits.
            started = time_module.monotonic()
            created = seed_history(org, location, days=options["days"])
            if created:
                took = time_module.monotonic() - started
                summary = ", ".join(f"{n} {k}" for k, n in sorted(created.items()))
                self.stdout.write(self.style.SUCCESS(f"History seeded in {took:.0f}s: {summary}."))
            else:
                self.stdout.write("History already present; nothing to add.")

    @transaction.atomic
    def _seed_base(self) -> tuple[Organization, Location]:
        org = Organization.objects.filter(slug="demo-bistro-group").first()
        if org is None:
            org = tenancy_services.create_organization(
                name="Demo Bistro Group", slug="demo-bistro-group"
            )
        brand = Brand.objects.filter(organization=org, name="Demo Bistro").first()
        if brand is None:
            brand = tenancy_services.create_brand(organization=org, name="Demo Bistro")
        location = Location.objects.filter(organization=org, slug="downtown").first()
        if location is None:
            location = tenancy_services.create_location(
                brand=brand,
                name="Demo Bistro Downtown",
                slug="downtown",
                business_day_cutoff=time(4, 0),
            )

        if not Location.objects.filter(organization=org, slug="commissary").exists():
            tenancy_services.create_location(
                brand=brand,
                name="Demo Central Kitchen",
                slug="commissary",
                business_day_cutoff=time(4, 0),
                is_commissary=True,
            )

        for local, full_name, role, pin in DEMO_STAFF:
            email = f"{local}@{DEMO_DOMAIN}"
            user = User.objects.filter(email=email).first()
            if user is None:
                user = accounts_services.create_user(
                    email=email, full_name=full_name, password=DEMO_PASSWORD
                )
            # The owner is org-wide; everyone else works at the Downtown location.
            accounts_services.grant_role(
                user=user,
                organization=org,
                role=role,
                location=None if role == Role.OWNER else location,
            )
            accounts_services.set_pin(user=user, organization=org, pin=pin)

        items = seed_menu(org, location)
        seed_inventory(org, location, items)
        seed_floor(location)
        seed_orders(org, location)
        seed_payments(location)
        seed_kitchen(location)
        seed_staff(location)
        seed_intelligence(org, location)
        owner = User.objects.filter(email=f"owner@{DEMO_DOMAIN}").first()
        seed_accounting(org, actor=owner)
        seed_finance(org, location, actor=owner)
        seed_engagement(org, location)
        seed_assistant(location)
        seed_public(location)
        integration_notes = seed_integrations(
            org, location, actor=User.objects.filter(email=f"owner@{DEMO_DOMAIN}").first()
        )
        seed_partners(location, items)

        codes = {
            kind: tenancy_services.issue_device_code(location=location, kind=kind, actor=None)
            for kind in ("pos", "kds", "host", "display")
        }

        self.stdout.write(self.style.SUCCESS(f"Demo Bistro ready (location id {location.id})."))
        self.stdout.write(f"Sign in as any of {', '.join(s[0] for s in DEMO_STAFF)}@{DEMO_DOMAIN}")
        self.stdout.write(f"Password: {DEMO_PASSWORD}  ·  PINs: owner 1000 … staff 9000")
        for note in integration_notes:
            self.stdout.write(note)
        for kind, issued in codes.items():
            self.stdout.write(f"{kind.upper()} device code (15 min): {issued.code}")
        return org, location
