"""Tests for Nubia Care focus-mode calendars."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.calendar import CalendarEvent
from homeassistant.components.calendar.const import (
    CalendarEntityFeature,
    CalendarEventStatus,
)
from nubia_care import (
    NubiaAPI,
    NubiaDevice,
    NubiaDeviceConfiguration,
    NubiaSession,
)

from custom_components.nubiacare.calendar import (
    NubiaCareFocusCalendar,
    _events_for_schedule,
    _next_confirmed_event,
    async_setup_entry,
)
from custom_components.nubiacare.entity import NubiaCareDevice


def _calendar_with_schedule(
    schedule: list[dict[str, object]],
) -> tuple[NubiaCareFocusCalendar, MagicMock, MagicMock]:
    api = MagicMock(spec=NubiaAPI)
    api.async_get_device_configuration = AsyncMock(
        return_value=NubiaDeviceConfiguration({"disBan": schedule})
    )
    api.async_save_device_focus_schedule = AsyncMock()
    coordinator = MagicMock()
    coordinator.config_entry.runtime_data = SimpleNamespace(
        api=api,
        session=NubiaSession(openid="open-id", accesstoken="token"),
    )
    coordinator.async_request_refresh = AsyncMock()
    calendar = NubiaCareFocusCalendar(
        coordinator,
        NubiaCareDevice(device_id="device-1", device_info=MagicMock()),
    )
    return calendar, api, coordinator


def test_setup_entry_only_creates_calendars_for_disturb_devices() -> None:
    """Create focus calendars only for devices that support disturb mode."""
    devices = [
        SimpleNamespace(
            device_id="supported",
            device_info=NubiaDevice({"imei": "supported", "support_disturb": 1}),
        ),
        SimpleNamespace(
            device_id="unsupported",
            device_info=NubiaDevice({"imei": "unsupported", "support_disturb": 0}),
        ),
        SimpleNamespace(
            device_id="unknown",
            device_info=NubiaDevice({"imei": "unknown"}),
        ),
    ]
    entry = SimpleNamespace(
        runtime_data=SimpleNamespace(
            devices=devices,
            configuration_coordinators={
                "supported": MagicMock(),
                "unsupported": MagicMock(),
                "unknown": MagicMock(),
            },
        )
    )
    added_entities: list[object] = []

    def add_entities(entities: object) -> None:
        added_entities.extend(entities)  # type: ignore[arg-type]

    asyncio.run(async_setup_entry(MagicMock(), entry, add_entities))  # type: ignore[arg-type]

    assert [
        entity.unique_id
        for entity in added_entities
        if isinstance(entity, NubiaCareFocusCalendar)
    ] == ["supported_focus_mode"]


def test_events_for_schedule_expands_weekdays_and_interval_statuses() -> None:
    """Include enabled and disabled periods from valid weekly rules."""
    schedule = (
        {
            "ruleId": "monday-rule",
            "week": "1000000",
            "name": "Monday",
            "status": "1",
            "del": 0,
            "interval": [
                {
                    "intervalName": "am",
                    "beginTime": "10:15",
                    "endTime": "14:55",
                    "status": 1,
                },
                {
                    "intervalName": "pm",
                    "beginTime": "17:00",
                    "endTime": "18:00",
                    "status": 2,
                },
            ],
        },
        {
            "ruleId": "tuesday-rule",
            "week": "0100000",
            "name": "Tuesday",
            "status": 1,
            "interval": [
                {
                    "intervalName": "am",
                    "beginTime": "07:30",
                    "endTime": "11:55",
                    "status": "1",
                }
            ],
        },
        {
            "ruleId": "disabled-rule",
            "week": "0010000",
            "name": "Disabled",
            "status": "2",
            "interval": [
                {
                    "intervalName": "am",
                    "beginTime": "07:30",
                    "endTime": "14:00",
                    "status": 1,
                }
            ],
        },
    )

    events = _events_for_schedule(
        schedule,
        datetime(2026, 11, 23, tzinfo=UTC),
        datetime(2026, 11, 30, tzinfo=UTC),
    )

    assert [
        (event.summary, event.start, event.end, event.uid, event.status)
        for event in events
    ] == [
        (
            "Monday",
            datetime(2026, 11, 23, 10, 15, tzinfo=UTC),
            datetime(2026, 11, 23, 14, 55, tzinfo=UTC),
            "monday-rule:am",
            CalendarEventStatus.CONFIRMED,
        ),
        (
            "Monday",
            datetime(2026, 11, 23, 17, 0, tzinfo=UTC),
            datetime(2026, 11, 23, 18, 0, tzinfo=UTC),
            "monday-rule:pm",
            CalendarEventStatus.TENTATIVE,
        ),
        (
            "Tuesday",
            datetime(2026, 11, 24, 7, 30, tzinfo=UTC),
            datetime(2026, 11, 24, 11, 55, tzinfo=UTC),
            "tuesday-rule:am",
            CalendarEventStatus.CONFIRMED,
        ),
        (
            "Disabled",
            datetime(2026, 11, 25, 7, 30, tzinfo=UTC),
            datetime(2026, 11, 25, 14, 0, tzinfo=UTC),
            "disabled-rule:am",
            CalendarEventStatus.TENTATIVE,
        ),
    ]
    assert [event.rrule for event in events] == [
        "FREQ=WEEKLY;BYDAY=MO",
        "FREQ=WEEKLY;BYDAY=MO",
        "FREQ=WEEKLY;BYDAY=TU",
        "FREQ=WEEKLY;BYDAY=WE",
    ]
    assert [event.recurrence_id for event in events] == [
        "20261123T101500",
        "20261123T170000",
        "20261124T073000",
        "20261125T073000",
    ]


def test_events_for_schedule_expands_weekly_occurrences_with_series_metadata() -> None:
    """Return occurrences with shared series IDs and unique recurrence IDs."""
    schedule = (
        {
            "ruleId": "school-days",
            "week": "1111100",
            "name": "School days",
            "status": 1,
            "interval": [
                {
                    "intervalName": "am",
                    "beginTime": "08:00",
                    "endTime": "15:00",
                    "status": 1,
                }
            ],
        },
    )

    events = _events_for_schedule(
        schedule,
        datetime(2026, 11, 23, tzinfo=UTC),
        datetime(2026, 12, 7, tzinfo=UTC),
    )

    assert [event.start for event in events] == [
        datetime(2026, 11, day, 8, tzinfo=UTC) for day in (23, 24, 25, 26, 27, 30)
    ] + [datetime(2026, 12, day, 8, tzinfo=UTC) for day in (1, 2, 3, 4)]
    assert {event.uid for event in events} == {"school-days:am"}
    assert {event.rrule for event in events} == {"FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"}
    assert all(event.status == CalendarEventStatus.CONFIRMED for event in events)
    assert [event.recurrence_id for event in events] == [
        event.start.strftime("%Y%m%dT%H%M%S") for event in events
    ]


def test_events_for_schedule_filters_to_requested_window() -> None:
    """Return only events overlapping the requested time range."""
    schedule = (
        {
            "ruleId": "monday-rule",
            "week": "1000000",
            "name": "Monday",
            "status": "1",
            "interval": [
                {
                    "intervalName": "am",
                    "beginTime": "10:15",
                    "endTime": "14:55",
                    "status": 1,
                }
            ],
        },
    )

    events = _events_for_schedule(
        schedule,
        datetime(2026, 11, 23, 12, 0, tzinfo=UTC),
        datetime(2026, 11, 23, 13, 0, tzinfo=UTC),
    )

    assert len(events) == 1
    assert events[0].summary == "Monday"
    assert events[0].rrule == "FREQ=WEEKLY;BYDAY=MO"


def test_next_confirmed_event_skips_tentative_disabled_intervals() -> None:
    """Tentative intervals should not make the calendar entity turn on."""
    tentative = CalendarEvent(
        start=datetime(2026, 11, 23, 8, tzinfo=UTC),
        end=datetime(2026, 11, 23, 9, tzinfo=UTC),
        summary="Disabled",
        status=CalendarEventStatus.TENTATIVE,
    )
    confirmed = CalendarEvent(
        start=datetime(2026, 11, 23, 10, tzinfo=UTC),
        end=datetime(2026, 11, 23, 11, tzinfo=UTC),
        summary="Enabled",
        status=CalendarEventStatus.CONFIRMED,
    )

    assert _next_confirmed_event([tentative, confirmed]) is confirmed


def test_calendar_supports_event_create_update_and_delete() -> None:
    """Expose native Home Assistant calendar event operations."""
    calendar, _, _ = _calendar_with_schedule([])

    assert calendar.supported_features == (
        CalendarEntityFeature.CREATE_EVENT
        | CalendarEntityFeature.UPDATE_EVENT
        | CalendarEntityFeature.DELETE_EVENT
    )


async def test_create_event_saves_weekly_rule_with_empty_sibling_interval() -> None:
    """Create one active interval and a disabled placeholder for the other."""
    calendar, api, coordinator = _calendar_with_schedule([])

    await calendar.async_create_event(
        summary="School",
        dtstart=datetime(2026, 11, 23, 8, 0, tzinfo=UTC),
        dtend=datetime(2026, 11, 23, 9, 0, tzinfo=UTC),
        rrule="FREQ=WEEKLY;BYDAY=MO,WE,FR",
    )

    saved_rule = api.async_save_device_focus_schedule.await_args.args[2]
    assert saved_rule.to_dict() == {
        "del": 0,
        "interval": [
            {
                "beginTime": "08:00",
                "endTime": "09:00",
                "intervalName": "am",
                "status": 1,
            },
            {"intervalName": "pm", "status": 2},
        ],
        "name": "School",
        "status": 1,
        "week": "1010100",
    }
    api.async_get_device_configuration.assert_not_awaited()
    coordinator.async_request_refresh.assert_awaited_once()


async def test_create_afternoon_event_uses_pm_interval() -> None:
    """Use Nubia's afternoon slot for events starting after noon."""
    calendar, api, _ = _calendar_with_schedule([])

    await calendar.async_create_event(
        summary="Quiet time",
        dtstart=datetime(2026, 11, 23, 15, 0, tzinfo=UTC),
        dtend=datetime(2026, 11, 23, 16, 0, tzinfo=UTC),
        rrule="FREQ=WEEKLY;BYDAY=MO",
    )

    saved_rule = api.async_save_device_focus_schedule.await_args.args[2]
    assert saved_rule.to_dict()["interval"] == [
        {"intervalName": "am", "status": 2},
        {
            "beginTime": "15:00",
            "endTime": "16:00",
            "intervalName": "pm",
            "status": 1,
        },
    ]


async def test_update_event_preserves_sibling_interval() -> None:
    """Update an event's interval and weekdays without dropping its sibling."""
    calendar, api, coordinator = _calendar_with_schedule(
        [
            {
                "ruleId": "school",
                "name": "School",
                "week": "1111100",
                "status": 1,
                "interval": [
                    {
                        "intervalName": "am",
                        "beginTime": "08:00",
                        "endTime": "09:00",
                        "status": 1,
                    },
                    {
                        "intervalName": "pm",
                        "beginTime": "15:00",
                        "endTime": "16:00",
                        "status": 2,
                    },
                ],
            }
        ]
    )

    await calendar.async_update_event(
        "school:am",
        {
            "summary": "New school hours",
            "dtstart": datetime(2026, 11, 24, 8, 30, tzinfo=UTC),
            "dtend": datetime(2026, 11, 24, 9, 30, tzinfo=UTC),
            "rrule": "FREQ=WEEKLY;BYDAY=TU,TH",
        },
        recurrence_id="20261124T083000",
        recurrence_range="THISANDFUTURE",
    )

    saved_rule = api.async_save_device_focus_schedule.await_args.args[2]
    assert saved_rule.name == "New school hours"
    assert saved_rule.week == "0101000"
    assert saved_rule.to_dict()["interval"] == [
        {
            "beginTime": "08:30",
            "endTime": "09:30",
            "intervalName": "am",
            "status": 1,
        },
        {
            "beginTime": "15:00",
            "endTime": "16:00",
            "intervalName": "pm",
            "status": 2,
        },
    ]
    api.async_get_device_configuration.assert_awaited_once()
    coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.parametrize("recurrence_range", [None, "THISANDFUTURE"])
async def test_delete_event_disables_only_target_interval_and_clears_its_times(
    recurrence_range: str | None,
) -> None:
    """Translate calendar deletion into Nubia's disabled interval form."""
    calendar, api, coordinator = _calendar_with_schedule(
        [
            {
                "ruleId": "school",
                "name": "School",
                "week": "1111100",
                "status": 1,
                "interval": [
                    {
                        "intervalName": "am",
                        "beginTime": "08:00",
                        "endTime": "09:00",
                        "status": 1,
                    },
                    {
                        "intervalName": "pm",
                        "beginTime": "15:00",
                        "endTime": "16:00",
                        "status": 1,
                    },
                ],
            }
        ]
    )

    await calendar.async_delete_event(
        "school:am",
        recurrence_id="20261123T080000",
        recurrence_range=recurrence_range,
    )

    saved_rule = api.async_save_device_focus_schedule.await_args.args[2]
    assert saved_rule.to_dict() == {
        "del": 0,
        "interval": [
            {"intervalName": "am", "status": 2},
            {
                "beginTime": "15:00",
                "endTime": "16:00",
                "intervalName": "pm",
                "status": 1,
            },
        ],
        "name": "School",
        "ruleId": "school",
        "status": 1,
        "week": "1111100",
    }
    coordinator.async_request_refresh.assert_awaited_once()


async def test_delete_event_removes_rule_when_target_is_its_only_enabled_interval() -> (
    None
):
    """Delete the Nubia rule if no other enabled interval will remain."""
    calendar, api, coordinator = _calendar_with_schedule(
        [
            {
                "ruleId": "school",
                "name": "School",
                "week": "1111100",
                "status": 1,
                "interval": [
                    {
                        "intervalName": "am",
                        "beginTime": "08:00",
                        "endTime": "09:00",
                        "status": 1,
                    },
                    {"intervalName": "pm", "status": 2},
                ],
            }
        ]
    )

    await calendar.async_delete_event("school:am")

    saved_rule = api.async_save_device_focus_schedule.await_args.args[2]
    assert saved_rule.to_dict() == {
        "del": 1,
        "interval": [],
        "name": "School",
        "ruleId": "school",
        "status": 2,
        "week": "1111100",
    }
    coordinator.async_request_refresh.assert_awaited_once()


async def test_delete_disabled_interval_keeps_rule_with_other_enabled_interval() -> (
    None
):
    """Do not delete the rule when the deleted interval is already disabled."""
    calendar, api, _ = _calendar_with_schedule(
        [
            {
                "ruleId": "school",
                "name": "School",
                "week": "1111100",
                "status": 1,
                "interval": [
                    {
                        "intervalName": "am",
                        "beginTime": "08:00",
                        "endTime": "09:00",
                        "status": 1,
                    },
                    {
                        "intervalName": "pm",
                        "beginTime": "15:00",
                        "endTime": "16:00",
                        "status": 2,
                    },
                ],
            }
        ]
    )

    await calendar.async_delete_event("school:pm")

    saved_rule = api.async_save_device_focus_schedule.await_args.args[2]
    assert saved_rule.to_dict() == {
        "del": 0,
        "interval": [
            {
                "beginTime": "08:00",
                "endTime": "09:00",
                "intervalName": "am",
                "status": 1,
            },
            {"intervalName": "pm", "status": 2},
        ],
        "name": "School",
        "ruleId": "school",
        "status": 1,
        "week": "1111100",
    }
