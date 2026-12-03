"""Location request buttons for Nubia Care devices."""

from __future__ import annotations

import asyncio
import logging
from functools import cached_property
from typing import TYPE_CHECKING, override

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from nubia_care import NubiaError, NubiaTokenExpiredError

from .const import DOMAIN, LOCATION_REQUEST_DELAY
from .entity import NubiaCareDevice, create_device_info

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceInfo
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import NubiaCareConfigEntry

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NubiaCareConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one location request button per configured device."""
    del hass
    async_add_entities(
        NubiaCareRequestLocationButton(entry, device)
        for device in entry.runtime_data.devices
    )


class NubiaCareRequestLocationButton(ButtonEntity):
    """Ask a Nubia Care device to report its current location."""

    _attr_has_entity_name = True
    _attr_translation_key = "request_location"

    def __init__(
        self,
        entry: NubiaCareConfigEntry,
        device: NubiaCareDevice,
    ) -> None:
        """Initialize the request location button."""
        super().__init__()
        self._entry = entry
        self._device = device
        self._attr_unique_id = f"{device.device_id}_request_location"

    @override
    async def async_press(self) -> None:
        """Request a fresh location and then refresh the device coordinator."""
        runtime_data = self._entry.runtime_data
        coordinator = runtime_data.coordinators[self._device.device_id]
        try:
            await runtime_data.api.async_request_last_location(
                runtime_data.session, self._device.device_id
            )
        except NubiaTokenExpiredError as err:
            self.hass.config_entries.async_schedule_reload(self._entry.entry_id)
            self._raise_request_error(err)
        except NubiaError as err:
            self._raise_request_error(err)

        await asyncio.sleep(LOCATION_REQUEST_DELAY)
        await coordinator.async_request_refresh()

    def _raise_request_error(self, err: NubiaError) -> None:
        _LOGGER.exception(
            "Nubia Care location request failed for device %s",
            self._device.device_id,
        )
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="request_location_failed",
            translation_placeholders={"reason": str(err)},
        ) from err

    @cached_property
    @override
    def device_info(self) -> DeviceInfo:
        """Associate this button with its Nubia Care watch."""
        return create_device_info(self._device)
