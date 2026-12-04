"""Data update coordinator for Nubia Care devices."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, override

from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from nubia_care import (
    LocationRefreshMode,
    NubiaAPI,
    NubiaDeviceConfiguration,
    NubiaDeviceState,
    NubiaError,
    NubiaSession,
    NubiaSportDaily,
    NubiaTokenExpiredError,
)

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import NubiaCareConfigEntry

_LOGGER = logging.getLogger(__name__)
UPDATE_INTERVAL = timedelta(minutes=10)
CONFIGURATION_UPDATE_INTERVAL = timedelta(minutes=5)


class NubiaCareCoordinator(DataUpdateCoordinator[NubiaDeviceState]):
    """Fetch current state for one Nubia Care device."""

    config_entry: NubiaCareConfigEntry

    def __init__(  # noqa: PLR0913
        self,
        hass: HomeAssistant,
        config_entry: NubiaCareConfigEntry,
        api: NubiaAPI,
        session: NubiaSession,
        device_id: str,
        location_refresh_modes: dict[int, LocationRefreshMode] | None = None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self._api = api
        self._session = session
        self._device_id = device_id
        self._location_refresh_modes = location_refresh_modes or {}
        self._unsub_configuration_listener: object | None = None

    def async_listen_for_configuration(
        self, configuration_coordinator: NubiaCareConfigurationCoordinator
    ) -> None:
        """Listen for configuration changes and update polling interval."""

        @callback
        def configuration_updated() -> None:
            configuration = configuration_coordinator.data
            if configuration is None or configuration.loc_mode is None:
                return

            config = self._location_refresh_modes.get(configuration.loc_mode)
            if config is None:
                return

            interval = timedelta(minutes=config["interval"])
            if interval != self.update_interval:
                self.update_interval = interval

        self._unsub_configuration_listener = (
            configuration_coordinator.async_add_listener(configuration_updated)
        )

    @override
    async def async_shutdown(self) -> None:
        """Remove configuration listener and shut down polling."""
        if callable(self._unsub_configuration_listener):
            self._unsub_configuration_listener()
            self._unsub_configuration_listener = None
        await super().async_shutdown()

    @override
    async def _async_update_data(self) -> NubiaDeviceState:
        """Fetch current state for this device."""
        try:
            device_state = await self._api.async_get_device(
                self._session, self._device_id
            )
        except NubiaTokenExpiredError as err:
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
            message = (
                f"Unable to fetch Nubia Care device details for {self._device_id}: "
                f"{err}"
            )
            raise UpdateFailed(message) from err
        except NubiaError as err:
            message = (
                f"Unable to fetch Nubia Care device details for {self._device_id}: "
                f"{err}"
            )
            raise UpdateFailed(message) from err
        if device_state.id != self._device_id:
            message = (
                f"Nubia Care returned state for unexpected device {device_state.id!r}"
            )
            raise UpdateFailed(message)

        return device_state


class NubiaCareConfigurationCoordinator(
    DataUpdateCoordinator[NubiaDeviceConfiguration]
):
    """Fetch current configuration for one Nubia Care device."""

    config_entry: NubiaCareConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: NubiaCareConfigEntry,
        api: NubiaAPI,
        session: NubiaSession,
        device_id: str,
    ) -> None:
        """Initialize the configuration coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} configuration",
            update_interval=CONFIGURATION_UPDATE_INTERVAL,
        )
        self._api = api
        self._session = session
        self._device_id = device_id

    @override
    async def _async_update_data(self) -> NubiaDeviceConfiguration:
        """Fetch current configuration for this device."""
        try:
            return await self._api.async_get_device_configuration(
                self._session, self._device_id
            )
        except NubiaTokenExpiredError as err:
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
            message = (
                f"Unable to fetch Nubia Care device configuration for "
                f"{self._device_id}: {err}"
            )
            raise UpdateFailed(message) from err
        except NubiaError as err:
            message = (
                f"Unable to fetch Nubia Care device configuration for "
                f"{self._device_id}: {err}"
            )
            raise UpdateFailed(message) from err


class NubiaCareSportDailyCoordinator(DataUpdateCoordinator[list[NubiaSportDaily]]):
    """Fetch current-day hourly activity totals for one Nubia Care device."""

    config_entry: NubiaCareConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: NubiaCareConfigEntry,
        api: NubiaAPI,
        session: NubiaSession,
        device_id: str,
    ) -> None:
        """Initialize the hourly activity coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} daily sport",
            update_interval=None,
        )
        self._api = api
        self._session = session
        self._device_id = device_id
        self._hass = hass
        self._unsub_hourly_refresh: object | None = None

    def async_listen_for_hourly_refresh(self) -> None:
        """Schedule activity refreshes at the start of every local hour."""
        self._unsub_hourly_refresh = async_track_time_change(
            self._hass, self._async_update_at_hour, minute=0, second=0
        )

    @override
    async def async_shutdown(self) -> None:
        """Remove the hourly listener and shut down the coordinator."""
        if callable(self._unsub_hourly_refresh):
            self._unsub_hourly_refresh()
            self._unsub_hourly_refresh = None
        await super().async_shutdown()

    async def _async_update_at_hour(self, _: datetime) -> None:
        """Refresh activity data on the hour."""
        await self.async_request_refresh()

    @override
    async def _async_update_data(self) -> list[NubiaSportDaily]:
        """Fetch current-day hourly activity data for this device."""
        try:
            return await self._api.async_get_device_sport_daily(
                self._session, self._device_id
            )
        except NubiaTokenExpiredError as err:
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
            message = (
                f"Unable to fetch Nubia Care daily sport data for "
                f"{self._device_id}: {err}"
            )
            raise UpdateFailed(message) from err
        except NubiaError as err:
            message = (
                f"Unable to fetch Nubia Care daily sport data for "
                f"{self._device_id}: {err}"
            )
            raise UpdateFailed(message) from err
