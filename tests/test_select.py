"""Tests for Nubia Care select entities."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from nubia_care import (
    NubiaAPI,
    NubiaDevice,
    NubiaDeviceConfiguration,
    NubiaSession,
)

from custom_components.nubiacare.entity import NubiaCareDevice
from custom_components.nubiacare.select import NubiaCareLocationRefreshModeSelect

LOCATION_REFRESH_MODES = {
    1: {"interval": 60, "model_name": "power_saving"},
    2: {"interval": 10, "model_name": "standard"},
    3: {"interval": 5, "model_name": "precise"},
}


def _select_with_mode(
    mode: int,
) -> tuple[
    NubiaCareLocationRefreshModeSelect,
    MagicMock,
]:
    api = MagicMock(spec=NubiaAPI)
    api.async_save_device_location_refresh_mode = AsyncMock()
    coordinator = MagicMock()
    coordinator.data = NubiaDeviceConfiguration({"locMode": mode})
    coordinator.async_set_updated_data = MagicMock()
    coordinator.async_request_refresh = AsyncMock()
    coordinator.config_entry.runtime_data = SimpleNamespace(
        api=api,
        session=NubiaSession(openid="open-id", accesstoken="token"),
    )
    coordinator.async_add_listener = MagicMock(return_value=MagicMock())
    device_info = NubiaDevice(
        {
            "imei": "device-1",
            "name": "Watch",
            "location_interval1": 60,
            "location_interval2": 10,
            "location_interval3": 5,
            "location_model1": "省电模式",
            "location_model2": "普通模式",
            "location_model3": "精准模式",
        }
    )
    select = NubiaCareLocationRefreshModeSelect(
        coordinator,
        NubiaCareDevice(device_id="device-1", device_info=device_info),
    )
    return select, api


def test_location_refresh_mode_options_and_current_option() -> None:
    """Expose mapped names and reflect the active location mode."""
    select, _ = _select_with_mode(3)

    assert select.options == ["power_saving", "standard", "precise"]
    assert select.current_option == "precise"


async def test_location_refresh_mode_save_and_refresh() -> None:
    """Push the selected mode and refresh configuration state."""
    select, api = _select_with_mode(3)

    with patch.object(select, "async_write_ha_state") as write_state:
        await select.async_select_option("power_saving")

    api.async_save_device_location_refresh_mode.assert_awaited_once_with(
        NubiaSession(openid="open-id", accesstoken="token"),
        "device-1",
        1,
    )
    assert select.current_option == "power_saving"
    write_state.assert_called_once_with()
