"""Tests for Nubia Care diagnostics redaction."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from homeassistant.components.diagnostics import REDACTED
from homeassistant.helpers import device_registry as dr
from nubia_care import (
    NubiaDevice,
    NubiaDeviceConfiguration,
    NubiaDeviceState,
    NubiaSession,
    NubiaSportDaily,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubiacare.const import DOMAIN
from custom_components.nubiacare.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)
from custom_components.nubiacare.entity import NubiaCareDevice

EXPECTED_BATTERY_PERCENT = 80
EXPECTED_DAILY_STEPS = 100
EXPECTED_SELECTED_BATTERY_PERCENT = 45

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_diagnostics_redact_credentials_tokens_and_location(
    hass: HomeAssistant,
) -> None:
    """Keep useful cached data while removing credentials and private details."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "username": "private-login@example.com",
            "password": "private-password",
        },
        options={"accesstoken": "private-options-token"},
    )
    config_entry.add_to_hass(hass)

    device_id = "private-device-imei"
    device_info = NubiaDevice(
        {
            "imei": device_id,
            "name": "Private watch name",
            "model": "EW2406",
            "lastLocation": {"lat": "51.5", "lon": "-0.1"},
        }
    )
    runtime_data = SimpleNamespace(
        session=NubiaSession(openid="private-openid", accesstoken="private-token"),
        devices=[
            NubiaCareDevice(
                device_id=device_id,
                device_info=device_info,
            )
        ],
        coordinators={
            device_id: SimpleNamespace(
                data=NubiaDeviceState(
                    {
                        "imei": device_id,
                        "battery": {"percent": 80},
                        "lastLocation": {"lat": "51.5", "lon": "-0.1"},
                    }
                )
            )
        },
        configuration_coordinators={
            device_id: SimpleNamespace(
                data=NubiaDeviceConfiguration(
                    {"locMode": 2, "safeArea": {"lat": "51.5", "lon": "-0.1"}}
                )
            )
        },
        sport_daily_coordinators={
            device_id: SimpleNamespace(
                data=[NubiaSportDaily({"hour": 12, "totalStep": 100})]
            )
        },
    )
    config_entry.runtime_data = runtime_data

    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    serialized = repr(diagnostics)

    assert diagnostics["entry_data"]["password"] == REDACTED

    for private_value in (
        "private-login@example.com",
        "private-password",
        "private-options-token",
        "private-openid",
        "private-token",
        device_id,
        "Private watch name",
        "51.5",
        "-0.1",
    ):
        assert private_value not in serialized

    assert (
        diagnostics["devices"][0]["state"]["battery"]["percent"]
        == EXPECTED_BATTERY_PERCENT
    )
    assert (
        diagnostics["devices"][0]["sport_daily"][0]["totalStep"] == EXPECTED_DAILY_STEPS
    )


async def test_device_diagnostics_only_include_selected_device(
    hass: HomeAssistant,
) -> None:
    """Return diagnostics only for the selected device and redact its location."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    selected_device_id = "selected-device"
    other_device_id = "other-device"
    selected_device = NubiaCareDevice(
        device_id=selected_device_id,
        device_info=NubiaDevice(
            {
                "imei": selected_device_id,
                "name": "Selected watch",
                "lastLocation": {"lat": "40.7", "lon": "-74.0"},
            }
        ),
    )
    other_device = NubiaCareDevice(
        device_id=other_device_id,
        device_info=NubiaDevice({"imei": other_device_id}),
    )
    config_entry.runtime_data = SimpleNamespace(
        devices=[selected_device, other_device],
        coordinators={
            selected_device_id: SimpleNamespace(
                data=NubiaDeviceState(
                    {
                        "imei": selected_device_id,
                        "battery": {"percent": 45},
                        "lastLocation": {"lat": "40.7", "lon": "-74.0"},
                    }
                )
            ),
            other_device_id: SimpleNamespace(
                data=NubiaDeviceState(
                    {"imei": other_device_id, "battery": {"percent": 90}}
                )
            ),
        },
        configuration_coordinators={
            selected_device_id: SimpleNamespace(data=None),
            other_device_id: SimpleNamespace(data=None),
        },
        sport_daily_coordinators={
            selected_device_id: SimpleNamespace(data=None),
            other_device_id: SimpleNamespace(data=None),
        },
    )

    registry = dr.async_get(hass)
    selected_registry_device = registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, selected_device_id)},
        name="Selected watch",
    )

    diagnostics = await async_get_device_diagnostics(
        hass,
        config_entry,
        selected_registry_device,
    )
    serialized = repr(diagnostics)

    assert (
        diagnostics["state"]["battery"]["percent"] == EXPECTED_SELECTED_BATTERY_PERCENT
    )
    assert "90" not in serialized
    assert selected_device_id not in serialized
    assert "Selected watch" not in serialized
    assert "40.7" not in serialized
    assert "-74.0" not in serialized
