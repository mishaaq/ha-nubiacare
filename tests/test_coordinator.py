"""Tests for the Nubia Care data coordinator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed
from nubia_care import (
    NubiaAPI,
    NubiaDeviceConfiguration,
    NubiaDeviceState,
    NubiaSession,
    NubiaSportDaily,
    NubiaTokenExpiredError,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubiacare.const import DOMAIN
from custom_components.nubiacare.coordinator import (
    CONFIGURATION_UPDATE_INTERVAL,
    NubiaCareConfigurationCoordinator,
    NubiaCareCoordinator,
    NubiaCareSportDailyCoordinator,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_device_coordinator_fetches_state_only(hass: HomeAssistant) -> None:
    """Fetch device state without coupling it to configuration refreshes."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    api = MagicMock(spec=NubiaAPI)
    device_state = NubiaDeviceState({"imei": "device-1"})
    api.async_get_device = AsyncMock(return_value=device_state)
    api.async_get_device_configuration = AsyncMock(
        return_value=NubiaDeviceConfiguration({"disBan": []})
    )
    session = NubiaSession(openid="open-id", accesstoken="token")
    coordinator = NubiaCareCoordinator(
        hass,
        config_entry,
        api,
        session,
        "device-1",
    )

    await coordinator.async_refresh()
    data = coordinator.data

    assert data is device_state
    api.async_get_device.assert_awaited_once_with(session, "device-1")
    api.async_get_device_configuration.assert_not_awaited()


async def test_state_coordinator_listens_for_location_mode(
    hass: HomeAssistant,
) -> None:
    """React to configuration coordinator data updates."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    api = MagicMock(spec=NubiaAPI)
    api.async_get_device = AsyncMock(
        return_value=NubiaDeviceState({"imei": "device-1"})
    )
    session = NubiaSession(openid="open-id", accesstoken="token")
    state_coordinator = NubiaCareCoordinator(
        hass,
        config_entry,
        api,
        session,
        "device-1",
        {3: {"interval": 5, "model_name": "precise"}},
    )
    configuration_coordinator = NubiaCareConfigurationCoordinator(
        hass, config_entry, api, session, "device-1"
    )
    state_coordinator.async_listen_for_configuration(configuration_coordinator)

    configuration_coordinator.async_set_updated_data(
        NubiaDeviceConfiguration({"locMode": 3})
    )

    assert state_coordinator.update_interval == timedelta(minutes=5)
    await state_coordinator.async_shutdown()


async def test_configuration_coordinator_fetches_settings_every_five_minutes(
    hass: HomeAssistant,
) -> None:
    """Fetch settings independently on the five-minute schedule."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    api = MagicMock(spec=NubiaAPI)
    configuration = NubiaDeviceConfiguration({"disBan": []})
    api.async_get_device_configuration = AsyncMock(return_value=configuration)
    session = NubiaSession(openid="open-id", accesstoken="token")
    coordinator = NubiaCareConfigurationCoordinator(
        hass,
        config_entry,
        api,
        session,
        "device-1",
    )

    await coordinator.async_refresh()

    assert coordinator.data is configuration
    assert coordinator.update_interval == CONFIGURATION_UPDATE_INTERVAL
    api.async_get_device_configuration.assert_awaited_once_with(session, "device-1")


async def test_sport_daily_coordinator_refreshes_on_the_hour(
    hass: HomeAssistant,
) -> None:
    """Fetch sport data without interval polling and refresh on each hour."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    api = MagicMock(spec=NubiaAPI)
    sport_daily = [NubiaSportDaily({"hour": 12, "totalStep": 100})]
    api.async_get_device_sport_daily = AsyncMock(return_value=sport_daily)
    session = NubiaSession(openid="open-id", accesstoken="token")

    with patch(
        "custom_components.nubiacare.coordinator.async_track_time_change"
    ) as track_time_change:
        coordinator = NubiaCareSportDailyCoordinator(
            hass, config_entry, api, session, "device-1"
        )
        coordinator.async_listen_for_hourly_refresh()

        assert coordinator.update_interval is None
        track_time_change.assert_called_once()
        assert track_time_change.call_args.args[0] is hass
        assert track_time_change.call_args.kwargs == {"minute": 0, "second": 0}

        await track_time_change.call_args.args[1](datetime.now(UTC))

    assert coordinator.data == sport_daily
    api.async_get_device_sport_daily.assert_awaited_once_with(session, "device-1")
    await coordinator.async_shutdown()


@pytest.mark.parametrize(
    ("coordinator_type", "api_method"),
    [
        (NubiaCareCoordinator, "async_get_device"),
        (NubiaCareConfigurationCoordinator, "async_get_device_configuration"),
        (NubiaCareSportDailyCoordinator, "async_get_device_sport_daily"),
    ],
)
async def test_token_expiration_schedules_entry_reload(
    hass: HomeAssistant,
    coordinator_type: type[
        NubiaCareCoordinator
        | NubiaCareConfigurationCoordinator
        | NubiaCareSportDailyCoordinator
    ],
    api_method: str,
) -> None:
    """Reload the config entry when either coordinator sees an expired token."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    api = MagicMock(spec=NubiaAPI)
    getattr(api, api_method).side_effect = NubiaTokenExpiredError("Nubia token expired")
    coordinator = coordinator_type(
        hass,
        config_entry,
        api,
        NubiaSession(openid="open-id", accesstoken="token"),
        "device-1",
    )

    with patch.object(hass.config_entries, "async_schedule_reload") as schedule_reload:
        await coordinator.async_refresh()

    assert isinstance(coordinator.last_exception, UpdateFailed)
    schedule_reload.assert_called_once_with(config_entry.entry_id)
    await coordinator.async_shutdown()
