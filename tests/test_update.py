"""Tests for the Nubia Care firmware update entity."""

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

from nubia_care import NubiaAPI, NubiaSession, NubiaTokenExpiredError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubiacare.const import DOMAIN
from custom_components.nubiacare.update import NubiaCareUpdateEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_firmware_token_expiration_schedules_entry_reload(
    hass: HomeAssistant,
) -> None:
    """Reload the integration when the firmware endpoint rejects its token."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    api = MagicMock(spec=NubiaAPI)
    api.async_get_device_firmware = AsyncMock(
        side_effect=NubiaTokenExpiredError("Nubia token expired")
    )
    device = MagicMock()
    device.device_id = "device-1"
    entity = NubiaCareUpdateEntity(
        api,
        NubiaSession(openid="open-id", accesstoken="token"),
        device,
        config_entry,
    )
    entity.hass = hass

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        await entity.async_update()

    schedule_reload.assert_called_once_with(config_entry.entry_id)
