"""Tests for Nubia Care notification entities."""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

from nubia_care import NubiaDevice, NubiaSession

from custom_components.nubiacare.notify import (
    NubiaCareNotifier,
    async_setup_entry,
)


def test_setup_entry_only_creates_notifiers_for_chat_devices() -> None:
    """Create notifiers only for devices that support chat."""
    devices = [
        SimpleNamespace(
            device_id="supported",
            device_info=NubiaDevice({"imei": "supported", "support_chat": 1}),
        ),
        SimpleNamespace(
            device_id="unsupported",
            device_info=NubiaDevice({"imei": "unsupported", "support_chat": 0}),
        ),
        SimpleNamespace(
            device_id="unknown",
            device_info=NubiaDevice({"imei": "unknown"}),
        ),
    ]
    entry = SimpleNamespace(
        runtime_data=SimpleNamespace(
            api=MagicMock(),
            session=NubiaSession(openid="open-id", accesstoken="token"),
            devices=devices,
        )
    )
    added_entities: list[object] = []

    def add_entities(entities: object) -> None:
        added_entities.extend(entities)  # type: ignore[arg-type]

    asyncio.run(async_setup_entry(MagicMock(), entry, add_entities))  # type: ignore[arg-type]

    assert [
        entity.unique_id
        for entity in added_entities
        if isinstance(entity, NubiaCareNotifier)
    ] == ["supported_notify"]
