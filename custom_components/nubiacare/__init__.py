"""The Nubia Care integration."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

import probatio
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_ID, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from nubia_care import (
    NubiaAPI,
    NubiaAuth,
    NubiaAuthenticationError,
    NubiaError,
    NubiaSession,
)

from .const import DOMAIN, LOCATION_REQUEST_DELAY
from .coordinator import (
    NubiaCareConfigurationCoordinator,
    NubiaCareCoordinator,
    NubiaCareSportDailyCoordinator,
)
from .entity import NubiaCareDevice

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall
    from homeassistant.helpers.device_registry import DeviceEntry
    from homeassistant.helpers.typing import ConfigType

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.DEVICE_TRACKER,
    Platform.NOTIFY,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.UPDATE,
]


@dataclass(slots=True)
class NubiaCareRuntimeData:
    """Data shared by Nubia Care platforms and actions."""

    api: NubiaAPI
    session: NubiaSession
    devices: list[NubiaCareDevice]
    coordinators: dict[str, NubiaCareCoordinator]
    configuration_coordinators: dict[str, NubiaCareConfigurationCoordinator]
    sport_daily_coordinators: dict[str, NubiaCareSportDailyCoordinator]


type NubiaCareConfigEntry = ConfigEntry[NubiaCareRuntimeData]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Register Nubia Care actions."""

    async def async_refresh_location(call: ServiceCall) -> None:
        """Ask the selected Nubia Care watch to report its location."""
        device, entry = service.async_get_device_and_config_entry(
            hass, DOMAIN, call.data[ATTR_DEVICE_ID]
        )
        device_id = next(
            (
                identifier
                for domain, identifier in device.identifiers
                if domain == DOMAIN
            ),
            None,
        )
        if device_id is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="device_not_supported",
            )

        runtime_data: NubiaCareRuntimeData = entry.runtime_data
        coordinator = runtime_data.coordinators.get(device_id)
        if coordinator is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="device_not_supported",
            )
        try:
            await runtime_data.api.async_request_last_location(
                runtime_data.session, device_id
            )
        except NubiaError as err:
            _LOGGER.exception("Nubia Care location request failed")
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="request_location_failed",
                translation_placeholders={"reason": str(err)},
            ) from err
        await asyncio.sleep(LOCATION_REQUEST_DELAY)
        await coordinator.async_request_refresh()

    hass.services.async_register(
        DOMAIN,
        "refresh_location",
        async_refresh_location,
        schema=probatio.Schema({probatio.Required(ATTR_DEVICE_ID): cv.string}),
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NubiaCareConfigEntry) -> bool:
    """Set up Nubia Care from a config entry."""
    auth = NubiaAuth(async_get_clientsession(hass))
    try:
        session = await auth.async_login(
            entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD]
        )
    except NubiaAuthenticationError as err:
        message = "Nubia Care rejected the credentials"
        raise ConfigEntryAuthFailed(message) from err
    except NubiaError as err:
        message = f"Unable to connect to Nubia Care: {err}"
        raise ConfigEntryNotReady(message) from err

    api = NubiaAPI(auth)

    try:
        fetched_devices = await api.async_get_devices(session)
    except NubiaError as err:
        message = f"Unable to fetch Nubia Care devices: {err}"
        raise ConfigEntryNotReady(message) from err
    device_infos = {
        device_id: device
        for device in fetched_devices
        if (device_id := device.id) is not None
    }
    device_ids = list(device_infos)

    coordinators = {
        device_id: NubiaCareCoordinator(
            hass,
            entry,
            api,
            session,
            device_id,
            device_infos[device_id].location_refresh_modes,
        )
        for device_id in device_ids
    }

    configuration_coordinators = {
        device_id: NubiaCareConfigurationCoordinator(
            hass, entry, api, session, device_id
        )
        for device_id in device_ids
    }
    sport_daily_coordinators = {
        device_id: NubiaCareSportDailyCoordinator(hass, entry, api, session, device_id)
        for device_id in device_ids
    }
    for device_id, coordinator in coordinators.items():
        coordinator.async_listen_for_configuration(
            configuration_coordinators[device_id]
        )
    await asyncio.gather(
        *(
            coordinator.async_config_entry_first_refresh()
            for coordinator in (
                *coordinators.values(),
                *configuration_coordinators.values(),
                *sport_daily_coordinators.values(),
            )
        )
    )
    for coordinator in sport_daily_coordinators.values():
        coordinator.async_listen_for_hourly_refresh()

    devices: list[NubiaCareDevice] = []
    for device_id, device_info in device_infos.items():
        device_state = coordinators[device_id].data
        devices.append(
            NubiaCareDevice(
                device_id=device_id,
                device_info=device_info,
                model_name=device_state.model_name,
            )
        )
    entry.runtime_data = NubiaCareRuntimeData(
        api=api,
        session=session,
        devices=devices,
        coordinators=coordinators,
        configuration_coordinators=configuration_coordinators,
        sport_daily_coordinators=sport_daily_coordinators,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NubiaCareConfigEntry) -> bool:
    """Unload a Nubia Care config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    _: HomeAssistant,
    entry: NubiaCareConfigEntry,
    device_entry: DeviceEntry,
) -> bool:
    """Remove a Nubia Care config entry device when it's no longer reported."""
    return not any(
        domain == DOMAIN
        and any(device.device_id == identifier for device in entry.runtime_data.devices)
        for domain, identifier in device_entry.identifiers
    )
