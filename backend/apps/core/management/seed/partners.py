"""Demo channel partners: Uber Eats and Reserve with Google (INT-07, INT-09)."""

from typing import Any

from apps.integrations.delivery import ProviderLine, ProviderOrder
from apps.partners import services
from apps.partners.models import ExternalMapping, PartnerConnection

DEMO_SECRET = "demo-partner-secret"  # noqa: S105 - local demo data only


def seed_partners(location: Any, items: dict[str, Any]) -> None:
    if PartnerConnection.objects.filter(location=location).exists():
        return
    uber = services.create_connection(
        location=location,
        provider="ubereats",
        store_id="demo-ubereats-downtown",
        credentials={"webhook_secret": DEMO_SECRET},
        enabled=True,
    )
    services.create_connection(
        location=location,
        provider="google_reserve",
        store_id="demo-google-downtown",
        credentials={"webhook_secret": DEMO_SECRET},
        enabled=True,
    )
    # One order that waits for a manager to map its item, and one ready to accept.
    mappable = items["Draft lager"]  # no required modifiers
    for external_id, name in (("ue-new-item", "Chef's special"), ("ue-known-item", mappable.name)):
        services.ingest_order(
            connection=uber,
            parsed=ProviderOrder(
                external_id=f"demo-{external_id}",
                display_id=external_id[-6:],
                customer_name="Jordan R.",
                total=1500,
                currency=location.currency,
                lines=(ProviderLine(external_id=external_id, name=name, quantity=1),),
            ),
        )
    services.set_mapping(
        location=location,
        mapping=ExternalMapping.objects.get(connection=uber, external_id="ue-known-item"),
        item_id=mappable.id,
        option_id=None,
        actor=None,
    )
