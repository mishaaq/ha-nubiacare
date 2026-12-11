"""Activity and battery sensors for Nubia Care devices."""

from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfLength
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import NubiaCareCoordinator, NubiaCareSportDailyCoordinator
from .entity import NubiaCareDevice, create_device_info

PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from decimal import Decimal

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceInfo
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import NubiaCareConfigEntry


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: NubiaCareConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up a battery sensor for every device with a valid ID."""
    async_add_entities(
        entity
        for device in entry.runtime_data.devices
        for entity in (
            NubiaCareBatterySensor(
                entry.runtime_data.coordinators[device.device_id], device
            ),
            *_sport_daily_entities(entry, device),
        )
    )


def _sport_daily_entities(
    entry: NubiaCareConfigEntry, device: NubiaCareDevice
) -> tuple[NubiaCareSportDailySensor, ...]:
    """Return activity sensors when the device reports step support."""
    if device.device_info.features.supports("step") is not True:
        return ()

    coordinator = entry.runtime_data.sport_daily_coordinators[device.device_id]
    return (
        NubiaCareTotalStepsSensor(coordinator, device),
        NubiaCareTotalCaloriesSensor(coordinator, device),
        NubiaCareTotalDistanceSensor(coordinator, device),
    )


class NubiaCareBatterySensor(  # pyright: ignore[reportIncompatibleVariableOverride]
    CoordinatorEntity[NubiaCareCoordinator], SensorEntity
):
    """Represent a Nubia Care device's current battery level."""

    _attr_has_entity_name = True
    _attr_translation_key = "battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        coordinator: NubiaCareCoordinator,
        device: NubiaCareDevice,
    ) -> None:
        """Initialize the battery sensor."""
        super().__init__(coordinator)
        self._initial_device = device
        self._attr_unique_id = f"{device.device_id}_battery"

    @property
    @override
    def native_value(self) -> int | None:  # pyright: ignore[reportIncompatibleVariableOverride]
        """Return the current battery level."""
        return self.coordinator.data.battery_level

    @cached_property
    def device_info(self) -> DeviceInfo:
        """Associate this sensor with its Nubia Care watch."""
        return create_device_info(self._initial_device)


class NubiaCareSportDailySensor(  # pyright: ignore[reportIncompatibleVariableOverride]
    CoordinatorEntity[NubiaCareSportDailyCoordinator], SensorEntity
):
    """Represent one daily activity total and expose its hourly values."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _total_attribute: str
    _hourly_attribute: str

    def __init__(
        self,
        coordinator: NubiaCareSportDailyCoordinator,
        device: NubiaCareDevice,
        metric: str,
    ) -> None:
        """Initialize a daily activity sensor."""
        super().__init__(coordinator)
        self._initial_device = device
        self._attr_unique_id = f"{device.device_id}_{metric}"
        self._update_hourly_attributes()

    @property
    @override
    def native_value(self) -> int | Decimal | None:  # pyright: ignore[reportIncompatibleVariableOverride]
        """Return the latest cumulative value reported for the current day."""
        latest: tuple[int, int | Decimal] | None = None
        for record in self.coordinator.data:
            hour = record.hour
            value = getattr(record, self._total_attribute)
            if (
                hour is not None
                and value is not None
                and (latest is None or hour >= latest[0])
            ):
                latest = (hour, value)
        return latest[1] if latest is not None else None

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Refresh hourly state attributes when activity data changes."""
        self._update_hourly_attributes()
        super()._handle_coordinator_update()

    def _update_hourly_attributes(self) -> None:
        """Store hourly values as JSON-serializable entity attributes."""
        self._attr_extra_state_attributes = {
            "hourly_values": {
                f"{record.hour:02}:00": (
                    value if isinstance(value, int) else float(value)
                )
                for record in self.coordinator.data
                if record.hour is not None
                and (value := getattr(record, self._hourly_attribute)) is not None
            }
        }

    @cached_property
    def device_info(self) -> DeviceInfo:
        """Associate this sensor with its Nubia Care watch."""
        return create_device_info(self._initial_device)


class NubiaCareTotalStepsSensor(NubiaCareSportDailySensor):
    """Represent the current day's total step count."""

    _attr_translation_key = "total_steps"
    _attr_native_unit_of_measurement = "steps"
    _total_attribute = "total_step"
    _hourly_attribute = "step"

    def __init__(
        self, coordinator: NubiaCareSportDailyCoordinator, device: NubiaCareDevice
    ) -> None:
        """Initialize the total steps sensor."""
        super().__init__(coordinator, device, "total_steps")


class NubiaCareTotalCaloriesSensor(NubiaCareSportDailySensor):
    """Represent the current day's total calories."""

    _attr_translation_key = "total_calories"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_CALORIE
    _total_attribute = "total_calorie"
    _hourly_attribute = "calorie"

    def __init__(
        self, coordinator: NubiaCareSportDailyCoordinator, device: NubiaCareDevice
    ) -> None:
        """Initialize the total calories sensor."""
        super().__init__(coordinator, device, "total_calories")


class NubiaCareTotalDistanceSensor(NubiaCareSportDailySensor):
    """Represent the current day's total distance."""

    _attr_translation_key = "total_distance"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS
    _total_attribute = "total_distance"
    _hourly_attribute = "distance"

    def __init__(
        self, coordinator: NubiaCareSportDailyCoordinator, device: NubiaCareDevice
    ) -> None:
        """Initialize the total distance sensor."""
        super().__init__(coordinator, device, "total_distance")
