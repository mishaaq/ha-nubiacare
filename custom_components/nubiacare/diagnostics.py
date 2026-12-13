"""Diagnostics for the Nubia Care integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceEntry

    from . import NubiaCareConfigEntry

TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    "accesstoken",
    "address",
    "address_poi",
    "bindNo",
    "bindUrl",
    "email",
    "esimid",
    "groupid",
    "id",
    "imei",
    "lat",
    "latitude",
    "lng",
    "location",
    "lon",
    "longitude",
    "my_phone",
    "name",
    "openid",
    "phone",
    "real_name",
    "relationship",
    "safeArea",
    "single_groupid",
    "sos1",
    "sos2",
    "sos3",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: NubiaCareConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a Nubia Care config entry."""
    del hass
    runtime_data = entry.runtime_data
    devices = [
        _device_data(runtime_data, device.device_id) for device in runtime_data.devices
    ]

    return {
        "entry_data": async_redact_data(dict(entry.data), TO_REDACT),
        "entry_options": async_redact_data(dict(entry.options), TO_REDACT),
        "devices": devices,
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: NubiaCareConfigEntry, device: DeviceEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for one Nubia Care device."""
    del hass
    device_id = next(
        (identifier for domain, identifier in device.identifiers if domain == DOMAIN),
        None,
    )
    if device_id is None or device_id not in entry.runtime_data.coordinators:
        return {}
    return _device_data(entry.runtime_data, device_id)


def _device_data(runtime_data: Any, device_id: str) -> dict[str, Any]:
    """Return redacted coordinator data for one device."""
    device = next(
        device for device in runtime_data.devices if device.device_id == device_id
    )
    device_data: dict[str, Any] = {
        "device": async_redact_data(device.device_info.raw_data, TO_REDACT),
    }

    coordinator = runtime_data.coordinators[device_id]
    if coordinator.data is not None:
        device_data["state"] = async_redact_data(coordinator.data.raw_data, TO_REDACT)

    configuration_coordinator = runtime_data.configuration_coordinators[device_id]
    if configuration_coordinator.data is not None:
        device_data["configuration"] = async_redact_data(
            configuration_coordinator.data.raw_data, TO_REDACT
        )

    sport_coordinator = runtime_data.sport_daily_coordinators[device_id]
    if sport_coordinator.data is not None:
        device_data["sport_daily"] = async_redact_data(
            [item.raw_data for item in sport_coordinator.data], TO_REDACT
        )

    return device_data
