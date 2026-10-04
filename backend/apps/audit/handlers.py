"""Writes audit entries for sensitive actions published as events by lower-layer apps."""

from apps.accounts.events import PinChanged, RoleGranted
from apps.core.events import subscribe
from apps.tenancy.events import DeviceRegistered, DeviceRevoked

from . import services


@subscribe(DeviceRegistered)
def on_device_registered(event: DeviceRegistered) -> None:
    services.record(
        organization_id=event.organization_id,
        location_id=event.location_id,
        actor_id=event.registered_via_code_by,
        device_id=event.device_id,
        action="device.registered",
        object_type="device",
        object_id=str(event.device_id),
        after={"kind": event.kind},
    )


@subscribe(DeviceRevoked)
def on_device_revoked(event: DeviceRevoked) -> None:
    services.record(
        organization_id=event.organization_id,
        location_id=event.location_id,
        actor_id=event.actor_id,
        device_id=event.device_id,
        action="device.revoked",
        object_type="device",
        object_id=str(event.device_id),
    )


@subscribe(RoleGranted)
def on_role_granted(event: RoleGranted) -> None:
    services.record(
        organization_id=event.organization_id,
        location_id=event.location_id,
        actor_id=event.actor_id,
        action="permission.role_granted",
        object_type="user",
        object_id=str(event.user_id),
        after={"role": event.role},
    )


@subscribe(PinChanged)
def on_pin_changed(event: PinChanged) -> None:
    services.record(
        organization_id=event.organization_id,
        actor_id=event.actor_id,
        action="permission.pin_changed",
        object_type="user",
        object_id=str(event.user_id),
    )
