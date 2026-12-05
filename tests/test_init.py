"""Tests for the integration setup helpers."""

from types import SimpleNamespace
from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nubiacare import async_remove_config_entry_device
from custom_components.nubiacare.const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_remove_config_entry_device_only_allows_unreported_devices(
    hass: HomeAssistant,
) -> None:
    """Keep a registered Nubia Care device and allow unrelated or stale ones."""
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    config_entry.runtime_data = SimpleNamespace(
        devices=[SimpleNamespace(device_id="reported-device")]
    )
    registry = dr.async_get(hass)
    reported_device = registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "reported-device")},
        name="Reported device",
    )
    stale_device = registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(DOMAIN, "stale-device")},
        name="Stale device",
    )
    unrelated_device = registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={("other_domain", "reported-device")},
        name="Unrelated device",
    )

    assert (
        await async_remove_config_entry_device(hass, config_entry, reported_device)
        is False
    )
    assert (
        await async_remove_config_entry_device(hass, config_entry, stale_device) is True
    )
    assert (
        await async_remove_config_entry_device(hass, config_entry, unrelated_device)
        is True
    )
