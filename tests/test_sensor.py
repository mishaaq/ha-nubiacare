"""Tests for Nubia Care sensors."""

import asyncio
import json
from decimal import Decimal
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from nubia_care import NubiaAPI, NubiaDevice, NubiaSession, NubiaSportDaily
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubiacare.const import DOMAIN
from custom_components.nubiacare.coordinator import (
    NubiaCareCoordinator,
    NubiaCareSportDailyCoordinator,
)
from custom_components.nubiacare.entity import NubiaCareDevice
from custom_components.nubiacare.sensor import (
    NubiaCareBatterySensor,
    NubiaCareTotalCaloriesSensor,
    NubiaCareTotalDistanceSensor,
    NubiaCareTotalStepsSensor,
    async_setup_entry,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def test_setup_entry_only_creates_sport_daily_sensors_for_step_devices() -> None:
    """Create activity sensors only for devices that support steps."""
    supported_device = NubiaCareDevice(
        "supported",
        NubiaDevice({"imei": "supported", "support_step": 1, "support_wifi": 0}),
    )
    unsupported_device = NubiaCareDevice(
        "unsupported",
        NubiaDevice({"imei": "unsupported", "support_step": 0}),
    )
    entry = SimpleNamespace(
        runtime_data=SimpleNamespace(
            devices=[supported_device, unsupported_device],
            coordinators={
                "supported": MagicMock(spec=NubiaCareCoordinator),
                "unsupported": MagicMock(spec=NubiaCareCoordinator),
            },
            sport_daily_coordinators={
                "supported": MagicMock(spec=NubiaCareSportDailyCoordinator, data=[]),
                "unsupported": MagicMock(spec=NubiaCareSportDailyCoordinator, data=[]),
            },
        )
    )
    added_entities: list[object] = []

    def add_entities(entities: object) -> None:
        added_entities.extend(entities)  # type: ignore[arg-type]

    asyncio.run(async_setup_entry(MagicMock(), entry, add_entities))  # type: ignore[arg-type]

    assert {
        entity.unique_id
        for entity in added_entities
        if isinstance(entity, NubiaCareBatterySensor)
    } == {"supported_battery", "unsupported_battery"}
    assert [
        entity.unique_id
        for entity in added_entities
        if isinstance(entity, NubiaCareTotalStepsSensor)
    ] == ["supported_total_steps"]
    assert [
        entity.unique_id
        for entity in added_entities
        if isinstance(entity, NubiaCareTotalCaloriesSensor)
    ] == ["supported_total_calories"]
    assert [
        entity.unique_id
        for entity in added_entities
        if isinstance(entity, NubiaCareTotalDistanceSensor)
    ] == ["supported_total_distance"]


async def test_sport_daily_sensors_show_totals_and_hourly_values(
    hass: HomeAssistant,
) -> None:
    """Expose cumulative values as states and per-hour values as attributes."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    coordinator = NubiaCareSportDailyCoordinator(
        hass,
        config_entry,
        MagicMock(spec=NubiaAPI),
        NubiaSession(openid="open-id", accesstoken="token"),
        "device-1",
    )
    coordinator.async_set_updated_data(
        [
            NubiaSportDaily(
                {
                    "hour": 16,
                    "step": 1357,
                    "distance": Decimal("0.49"),
                    "calorie": Decimal("10.83"),
                    "totalStep": 2938,
                    "totalDistance": Decimal("1.06"),
                    "totalCalorie": Decimal("23.46"),
                }
            ),
            NubiaSportDaily(
                {
                    "hour": 14,
                    "step": 600,
                    "distance": Decimal("0.20"),
                    "calorie": Decimal("5.00"),
                    "totalStep": 1581,
                    "totalDistance": Decimal("0.57"),
                    "totalCalorie": Decimal("12.63"),
                }
            ),
            NubiaSportDaily({"hour": 17}),
        ]
    )
    device = NubiaCareDevice(
        "device-1",
        NubiaDevice({"imei": "device-1", "name": "Watch"}),
    )
    steps = NubiaCareTotalStepsSensor(coordinator, device)
    calories = NubiaCareTotalCaloriesSensor(coordinator, device)
    distance = NubiaCareTotalDistanceSensor(coordinator, device)

    expected_total_steps = 2938
    assert steps.native_value == expected_total_steps
    assert steps.extra_state_attributes == {
        "hourly_values": {"16:00": 1357, "14:00": 600}
    }
    assert calories.native_value == Decimal("23.46")
    assert calories.extra_state_attributes == {
        "hourly_values": {"16:00": 10.83, "14:00": 5.0}
    }
    assert distance.native_value == Decimal("1.06")
    assert distance.extra_state_attributes == {
        "hourly_values": {"16:00": 0.49, "14:00": 0.2}
    }
    json.dumps(calories.extra_state_attributes)
    json.dumps(distance.extra_state_attributes)

    await coordinator.async_shutdown()
