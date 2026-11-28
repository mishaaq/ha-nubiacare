"""Tests for Nubia Care focus-mode calendars."""

from datetime import UTC, datetime

from homeassistant.components.calendar import CalendarEvent
from homeassistant.components.calendar.const import CalendarEventStatus

from custom_components.nubiacare.calendar import (
    _events_for_schedule,
    _next_confirmed_event,
)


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
