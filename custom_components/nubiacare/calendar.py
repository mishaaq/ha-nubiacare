"""Focus-mode calendars for Nubia Care devices."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, time, timedelta
from functools import cached_property
from typing import TYPE_CHECKING, Any, override

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEvent,
)
from homeassistant.components.calendar.const import CalendarEventStatus
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .coordinator import NubiaCareConfigurationCoordinator
from .entity import NubiaCareDevice, create_device_info

PARALLEL_UPDATES = 0
_DAYS_PER_WEEK = 7
_WEEKDAY_CODES = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_DISABLED_STATUS = 2

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceInfo
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from . import NubiaCareConfigEntry


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: NubiaCareConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up a focus-mode calendar for each configured device."""
    _ = _hass
    async_add_entities(
        NubiaCareFocusCalendar(
            entry.runtime_data.configuration_coordinators[device.device_id],
            device,
        )
        for device in entry.runtime_data.devices
    )


class NubiaCareFocusCalendar(  # pyright: ignore[reportIncompatibleVariableOverride]
    CoordinatorEntity[NubiaCareConfigurationCoordinator], CalendarEntity
):
    """Represent focus-mode periods as weekly calendar events."""

    _attr_has_entity_name = True
    _attr_translation_key = "focus_mode"

    def __init__(
        self,
        coordinator: NubiaCareConfigurationCoordinator,
        device: NubiaCareDevice,
    ) -> None:
        """Initialize the focus-mode calendar."""
        super().__init__(coordinator)
        self._initial_device = device
        self._attr_unique_id = f"{device.device_id}_focus_mode"

    @property
    @override
    def event(self) -> CalendarEvent | None:
        """Return the current or next enabled focus-mode period."""
        now = dt_util.now()
        events = _events_for_schedule(
            self.coordinator.data.focus_schedule,
            now,
            now + timedelta(days=8),
        )
        return _next_confirmed_event(events)

    @override
    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return scheduled focus-mode periods within the requested range."""
        _ = hass
        return _events_for_schedule(
            self.coordinator.data.focus_schedule,
            start_date,
            end_date,
        )

    @cached_property
    def device_info(self) -> DeviceInfo:
        """Associate this calendar with its Nubia Care device."""
        return create_device_info(self._initial_device)


def _events_for_schedule(
    schedule: tuple[Mapping[str, Any], ...],
    start_date: datetime,
    end_date: datetime,
) -> list[CalendarEvent]:
    """Expand weekly rules into dated focus-mode events."""
    timezone = start_date.tzinfo or UTC
    if start_date.tzinfo is None:
        start_date = start_date.replace(tzinfo=timezone)
    if end_date.tzinfo is None:
        end_date = end_date.replace(tzinfo=timezone)
    if start_date >= end_date:
        return []

    events: list[CalendarEvent] = []
    for day_offset in range((end_date.date() - start_date.date()).days + 1):
        event_date = start_date.date() + timedelta(days=day_offset)
        for rule_index, rule in enumerate(schedule):
            if not _is_valid_weekly_rule(rule):
                continue
            week = rule["week"]
            name = rule["name"]
            rule_id = rule.get("ruleId")
            rrule = _weekly_rrule(week)
            for interval_index, interval in enumerate(rule["interval"]):
                if (
                    not isinstance(interval, Mapping)
                    or (
                        event_status := _calendar_event_status(
                            rule.get("status"),
                            interval.get("status"),
                        )
                    )
                    is None
                ):
                    continue
                begin_time = _parse_time(interval.get("beginTime"))
                end_time = _parse_time(interval.get("endTime"))
                if (
                    begin_time is None
                    or end_time is None
                    or begin_time >= end_time
                    or week[event_date.weekday()] != "1"
                ):
                    continue
                event_start = datetime.combine(
                    event_date,
                    begin_time,
                    tzinfo=timezone,
                )
                event_end = datetime.combine(
                    event_date,
                    end_time,
                    tzinfo=timezone,
                )
                if event_start >= end_date or event_end <= start_date:
                    continue
                interval_name = interval.get("intervalName")
                if isinstance(rule_id, str) and isinstance(interval_name, str):
                    event_uid = f"{rule_id}:{interval_name}"
                else:
                    event_uid = f"{name}:{rule_index}:{interval_index}"
                events.append(
                    CalendarEvent(
                        start=event_start,
                        end=event_end,
                        summary=name,
                        uid=event_uid,
                        recurrence_id=event_start.strftime("%Y%m%dT%H%M%S"),
                        rrule=rrule,
                        status=event_status,
                    )
                )
    return sorted(events, key=lambda event: event.start_datetime_local)


def _weekly_rrule(week: str) -> str:
    """Return an RFC 5545 weekly rule for the selected weekdays."""
    weekdays = (
        weekday for index, weekday in enumerate(_WEEKDAY_CODES) if week[index] == "1"
    )
    return f"FREQ=WEEKLY;BYDAY={','.join(weekdays)}"


def _next_confirmed_event(
    events: list[CalendarEvent],
) -> CalendarEvent | None:
    """Return the next enabled period, ignoring tentative disabled intervals."""
    return next(
        (event for event in events if event.status is CalendarEventStatus.CONFIRMED),
        None,
    )


def _is_valid_weekly_rule(rule: Mapping[str, Any]) -> bool:
    """Return whether a rule has a valid weekly schedule."""
    week = rule.get("week")
    name = rule.get("name")
    intervals = rule.get("interval")
    return (
        isinstance(week, str)
        and len(week) == _DAYS_PER_WEEK
        and all(day in "01" for day in week)
        and "1" in week
        and isinstance(name, str)
        and bool(name.strip())
        and isinstance(intervals, list)
    )


def _is_enabled(value: Any) -> bool:
    """Return whether a Nubia Care status value represents enabled."""
    return value == "1" or (
        isinstance(value, int) and not isinstance(value, bool) and value == 1
    )


def _calendar_event_status(
    rule_status: Any,
    interval_status: Any,
) -> CalendarEventStatus | None:
    """Map rule and interval statuses to a Home Assistant calendar status."""
    rule_calendar_status = _nubia_calendar_status(rule_status)
    interval_calendar_status = _nubia_calendar_status(interval_status)
    if rule_calendar_status is None or interval_calendar_status is None:
        return None
    if (
        rule_calendar_status is CalendarEventStatus.TENTATIVE
        or interval_calendar_status is CalendarEventStatus.TENTATIVE
    ):
        return CalendarEventStatus.TENTATIVE
    return CalendarEventStatus.CONFIRMED


def _nubia_calendar_status(value: Any) -> CalendarEventStatus | None:
    """Map one Nubia Care status value to a Home Assistant calendar status."""
    if _is_enabled(value):
        return CalendarEventStatus.CONFIRMED
    if value == "2" or (
        isinstance(value, int)
        and not isinstance(value, bool)
        and value == _DISABLED_STATUS
    ):
        return CalendarEventStatus.TENTATIVE
    return None


def _parse_time(value: Any) -> time | None:
    """Parse a local HH:MM schedule time."""
    if not isinstance(value, str):
        return None
    try:
        parsed = time.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return None
    return parsed
