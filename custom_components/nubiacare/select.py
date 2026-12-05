"""Location refresh mode selects for Nubia Care devices."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from propcache.api import cached_property

from .coordinator import NubiaCareConfigurationCoordinator
from .entity import NubiaCareDevice, create_device_info

PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceInfo
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import NubiaCareConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NubiaCareConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up location refresh mode selects for configured devices."""
    del hass
    async_add_entities(
        NubiaCareLocationRefreshModeSelect(
            entry.runtime_data.configuration_coordinators[device.device_id],
            device,
        )
        for device in entry.runtime_data.devices
    )


class NubiaCareLocationRefreshModeSelect(  # pyright: ignore[reportIncompatibleVariableOverride]
    CoordinatorEntity[NubiaCareConfigurationCoordinator], SelectEntity
):
    """Represent a Nubia Care device's location refresh mode."""

    _attr_has_entity_name = True
    _attr_translation_key = "location_refresh_mode"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: NubiaCareConfigurationCoordinator,
        device: NubiaCareDevice,
    ) -> None:
        """Initialize the location refresh mode select."""
        super().__init__(coordinator)
        self._initial_device = device
        self._attr_unique_id = f"{device.device_id}_location_refresh_mode"
        self._attr_options = list(
            dict.fromkeys(
                config["model_name"]
                for config in device.device_info.location_refresh_modes.values()
            )
        )
        self._update_current_option()

    def _update_current_option(self) -> None:
        """Synchronize the selected option with coordinator configuration."""
        if self.coordinator.data is None:
            self._attr_current_option = None
            return

        loc_mode = self.coordinator.data.loc_mode
        if loc_mode is None:
            self._attr_current_option = None
            return

        config = self._initial_device.device_info.location_refresh_modes.get(loc_mode)
        self._attr_current_option = config["model_name"] if config else None

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Update the selected option before writing entity state."""
        self._update_current_option()
        super()._handle_coordinator_update()

    @override
    async def async_select_option(self, option: str) -> None:
        """Save the selected location refresh mode."""
        mode = next(
            (
                mode
                for mode, config in (
                    self._initial_device.device_info.location_refresh_modes.items()
                )
                if config["model_name"] == option
            ),
            None,
        )
        if mode is None:
            return

        runtime_data = self.coordinator.config_entry.runtime_data
        await runtime_data.api.async_save_device_location_refresh_mode(
            runtime_data.session,
            self._initial_device.device_id,
            mode,
        )

        self._attr_current_option = option
        self.async_write_ha_state()

    @cached_property
    def device_info(self) -> DeviceInfo:
        """Associate this select with its Nubia Care watch."""
        return create_device_info(self._initial_device)
