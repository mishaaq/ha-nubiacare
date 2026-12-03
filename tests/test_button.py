"""Tests for the Nubia Care location request button."""

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

from nubia_care import NubiaAPI, NubiaDevice, NubiaSession
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubiacare.button import NubiaCareRequestLocationButton
from custom_components.nubiacare.const import DOMAIN
from custom_components.nubiacare.entity import NubiaCareDevice

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_location_request_button_requests_and_refreshes(
    hass: HomeAssistant,
) -> None:
    """Request a location and refresh device data after the response window."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    api = MagicMock(spec=NubiaAPI)
    api.async_request_last_location = AsyncMock()
    coordinator = MagicMock()
    coordinator.async_request_refresh = AsyncMock()
    session = NubiaSession(openid="open-id", accesstoken="token")
    config_entry.runtime_data = SimpleNamespace(
        api=api,
        session=session,
        devices=[],
        coordinators={"device-1": coordinator},
    )
    device = NubiaCareDevice(
        "device-1",
        NubiaDevice({"imei": "device-1", "name": "Watch"}),
    )
    button = NubiaCareRequestLocationButton(config_entry, device)
    button.hass = hass

    with patch("custom_components.nubiacare.button.asyncio.sleep") as sleep:
        await button.async_press()

    api.async_request_last_location.assert_awaited_once_with(session, "device-1")
    sleep.assert_awaited_once_with(10)
    coordinator.async_request_refresh.assert_awaited_once_with()
