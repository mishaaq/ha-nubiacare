"""Focus-mode calendars for Nubia Care devices."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime, time, timedelta
from functools import cached_property
from typing import TYPE_CHECKING, Any, Literal, NoReturn, override

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEvent,
)
from homeassistant.components.calendar.const import (
    CalendarEntityFeature,
    CalendarEventStatus,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util
from nubia_care import (
    NubiaError,
    NubiaFocusScheduleInterval,
    NubiaFocusScheduleRule,
    NubiaWeekMask,
)

from .const import DOMAIN
from .coordinator import NubiaCareConfigurationCoordinator
from .entity import NubiaCareDevice, create_device_info

PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)
_DAYS_PER_WEEK = 7
_WEEKDAY_CODES = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
_WEEKDAY_INDEX = {day: index for index, day in enumerate(_WEEKDAY_CODES)}
_INTERVAL_NAMES: tuple[Literal["am", "pm"], Literal["am", "pm"]] = ("am", "pm")
_NOON_HOUR = 12
_ENABLED_STATUS = 1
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
        if device.device_info.features.supports("disturb") is True
    )


class NubiaCareFocusCalendar(  # pyright: ignore[reportIncompatibleVariableOverride]
    CoordinatorEntity[NubiaCareConfigurationCoordinator], CalendarEntity
):
    """Represent focus-mode periods as weekly calendar events."""

    _attr_has_entity_name = True
    _attr_translation_key = "focus_mode"
    _attr_supported_features = (
        CalendarEntityFeature.CREATE_EVENT
        | CalendarEntityFeature.UPDATE_EVENT
        | CalendarEntityFeature.DELETE_EVENT
    )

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

    @override
    async def async_create_event(self, **kwargs: Any) -> None:
        """Create a weekly focus-mode rule from a calendar event."""
        _validate_event_metadata(kwargs)
        start, end = _event_times(kwargs)
        week = _week_mask_from_rrule(kwargs.get("rrule"), start.weekday())
        name = _event_summary(kwargs.get("summary"))
        active_interval_name = "am" if start.hour < _NOON_HOUR else "pm"
        intervals = tuple(
            NubiaFocusScheduleInterval(
                interval_name=interval_name,
                status=(
                    _ENABLED_STATUS
                    if interval_name == active_interval_name
                    else _DISABLED_STATUS
                ),
                begin_time=start.strftime("%H:%M")
                if interval_name == active_interval_name
                else None,
                end_time=end.strftime("%H:%M")
                if interval_name == active_interval_name
                else None,
            )
            for interval_name in _INTERVAL_NAMES
        )
        await self._async_save_rule(
            NubiaFocusScheduleRule(
                name=name,
                week=NubiaWeekMask(week),
                status=_ENABLED_STATUS,
                intervals=intervals,
            ),
            "create",
        )

    @override
    async def async_update_event(
        self,
        uid: str,
        event: dict[str, Any],
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        """Update one interval across its whole Nubia weekly rule."""
        _ = recurrence_id, recurrence_range
        _validate_event_metadata(event)
        start, end = _event_times(event)
        name = _event_summary(event.get("summary"))
        rule_id, interval_name = _split_event_uid(uid)
        current_rule = await self._async_get_rule(rule_id)
        week = _week_mask_from_rrule(
            event.get("rrule"),
            start.weekday(),
            default_week=str(current_rule.week),
        )
        _interval_for_rule(current_rule, interval_name)
        updated_intervals = tuple(
            NubiaFocusScheduleInterval(
                interval_name=interval.interval_name,
                status=interval.status,
                begin_time=(
                    start.strftime("%H:%M")
                    if interval.interval_name == interval_name
                    else interval.begin_time
                ),
                end_time=(
                    end.strftime("%H:%M")
                    if interval.interval_name == interval_name
                    else interval.end_time
                ),
            )
            for interval in current_rule.intervals
        )
        await self._async_save_rule(
            NubiaFocusScheduleRule(
                name=name,
                week=NubiaWeekMask(week),
                status=current_rule.status,
                intervals=updated_intervals,
                rule_id=current_rule.rule_id,
            ),
            "update",
        )

    @override
    async def async_delete_event(
        self,
        uid: str,
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        """Remove one interval, deleting its rule if no enabled interval remains."""
        _ = recurrence_id, recurrence_range
        rule_id, interval_name = _split_event_uid(uid)
        current_rule = await self._async_get_rule(rule_id)
        target_interval = _interval_for_rule(current_rule, interval_name)
        enabled_intervals = sum(
            interval.status == _ENABLED_STATUS for interval in current_rule.intervals
        )
        if target_interval.status == _ENABLED_STATUS and enabled_intervals == 1:
            await self._async_save_rule(
                NubiaFocusScheduleRule(
                    name=current_rule.name,
                    week=current_rule.week,
                    status=_DISABLED_STATUS,
                    intervals=(),
                    rule_id=current_rule.rule_id,
                    delete=1,
                ),
                "delete",
            )
            return

        updated_intervals = tuple(
            NubiaFocusScheduleInterval(
                interval_name=interval.interval_name,
                status=(
                    _DISABLED_STATUS
                    if interval.interval_name == interval_name
                    else interval.status
                ),
                begin_time=(
                    None
                    if interval.interval_name == interval_name
                    else interval.begin_time
                ),
                end_time=(
                    None
                    if interval.interval_name == interval_name
                    else interval.end_time
                ),
            )
            for interval in current_rule.intervals
        )
        await self._async_save_rule(
            NubiaFocusScheduleRule(
                name=current_rule.name,
                week=current_rule.week,
                status=current_rule.status,
                intervals=updated_intervals,
                rule_id=current_rule.rule_id,
            ),
            "delete",
        )

    async def _async_get_rule(self, rule_id: str) -> NubiaFocusScheduleRule:
        """Fetch a fresh schedule and return the identified rule."""
        runtime_data = self.coordinator.config_entry.runtime_data
        try:
            configuration = await runtime_data.api.async_get_device_configuration(
                runtime_data.session,
                self._initial_device.device_id,
            )
        except NubiaError as err:
            _LOGGER.exception("Unable to fetch Nubia Care focus-mode schedule")
            _raise_schedule_error(
                f"Unable to fetch the Nubia Care focus-mode schedule: {err}",
                cause=err,
            )

        for rule in configuration.focus_schedule:
            if rule.get("ruleId") == rule_id:
                return _rule_from_mapping(rule)
        return _raise_schedule_error(
            f"Focus-mode rule {rule_id!r} was not found on the Nubia Care device"
        )

    async def _async_save_rule(
        self,
        rule: NubiaFocusScheduleRule,
        operation: str,
    ) -> None:
        """Save a changed rule and refresh the calendar schedule."""
        runtime_data = self.coordinator.config_entry.runtime_data
        try:
            await runtime_data.api.async_save_device_focus_schedule(
                runtime_data.session,
                self._initial_device.device_id,
                rule,
            )
        except NubiaError as err:
            _LOGGER.exception("Unable to %s Nubia Care focus-mode rule", operation)
            _raise_schedule_error(
                f"Unable to {operation} the Nubia Care focus-mode rule: {err}",
                cause=err,
            )
        await self.coordinator.async_request_refresh()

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


def _validate_event_metadata(event: Mapping[str, Any]) -> None:
    """Reject calendar fields that the Nubia schedule API cannot store."""
    for field in ("description", "location"):
        if event.get(field):
            _raise_schedule_error(
                f"Nubia Care focus-mode events do not support {field}"
            )


def _event_times(event: Mapping[str, Any]) -> tuple[datetime, datetime]:
    """Return a same-day, minute-precision event time range."""
    start = event.get("dtstart")
    end = event.get("dtend")
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        _raise_schedule_error(
            "Nubia Care focus-mode events must have start and end date-times"
        )
    if start.date() != end.date() or start >= end:
        _raise_schedule_error(
            "Nubia Care focus-mode events must end later on the same day"
        )
    if start.second or start.microsecond or end.second or end.microsecond:
        _raise_schedule_error(
            "Nubia Care focus-mode event times must use whole minutes"
        )
    return start, end


def _event_summary(value: Any) -> str:
    """Validate a calendar event summary for use as a Nubia rule name."""
    if not isinstance(value, str) or not value.strip():
        _raise_schedule_error("A focus-mode event must have a non-empty summary")
    return value


def _week_mask_from_rrule(
    value: Any,
    start_weekday: int,
    *,
    default_week: str | None = None,
) -> str:
    """Map a supported weekly RRULE to Nubia's Monday-first seven-day mask."""
    if value is None:
        if default_week is not None:
            return default_week
        _raise_schedule_error(
            "Nubia Care supports weekly recurring focus-mode events only"
        )
    components = _validated_rrule_components(value)
    days = components.get("BYDAY")
    if days is None:
        weekdays = {start_weekday}
    else:
        day_codes = days.split(",")
        if not day_codes or any(day not in _WEEKDAY_INDEX for day in day_codes):
            _raise_schedule_error(
                f"Unsupported weekday selection in recurrence rule: {value}"
            )
        weekdays = {_WEEKDAY_INDEX[day] for day in day_codes}
    week = "".join("1" if index in weekdays else "0" for index in range(_DAYS_PER_WEEK))
    try:
        NubiaWeekMask(week)
    except ValueError as err:
        _raise_schedule_error(f"Invalid focus-mode weekdays: {week}", cause=err)
    return week


def _validated_rrule_components(value: Any) -> dict[str, str]:
    """Validate weekly RRULE fields supported by Nubia Care."""
    if not isinstance(value, str):
        _raise_schedule_error("Focus-mode event recurrence must be an RRULE string")
    rrule = value.removeprefix("RRULE:")
    components: dict[str, str] = {}
    for component in rrule.split(";"):
        key, separator, component_value = component.partition("=")
        key = key.upper()
        if not separator or key in components:
            _raise_schedule_error(f"Invalid focus-mode recurrence rule: {value}")
        components[key] = component_value.upper()
    if components.get("FREQ") != "WEEKLY":
        _raise_schedule_error(
            "Nubia Care supports weekly recurring focus-mode events only"
        )
    if set(components) - {"FREQ", "BYDAY", "INTERVAL", "WKST"}:
        _raise_schedule_error(
            "Nubia Care does not support limited or customized recurrence rules"
        )
    if components.get("INTERVAL", "1") != "1":
        _raise_schedule_error("Nubia Care supports a weekly interval of one")
    if "WKST" in components and components["WKST"] not in _WEEKDAY_INDEX:
        _raise_schedule_error(f"Invalid week start day in recurrence rule: {value}")
    return components


def _split_event_uid(uid: str) -> tuple[str, str]:
    """Extract Nubia's rule ID and interval name from a calendar event UID."""
    rule_id, separator, interval_name = uid.rpartition(":")
    if not separator or not rule_id or interval_name not in _INTERVAL_NAMES:
        _raise_schedule_error(
            "This calendar event has no Nubia Care rule ID and cannot be changed"
        )
    return rule_id, interval_name


def _interval_for_rule(
    rule: NubiaFocusScheduleRule,
    interval_name: str,
) -> NubiaFocusScheduleInterval:
    """Return one interval from a rule or report a stale calendar event."""
    interval = next(
        (
            interval
            for interval in rule.intervals
            if interval.interval_name == interval_name
        ),
        None,
    )
    if interval is None:
        _raise_schedule_error(
            f"Focus-mode rule {rule.rule_id!r} has no {interval_name!r} interval"
        )
    return interval


def _rule_from_mapping(rule: Mapping[str, Any]) -> NubiaFocusScheduleRule:
    """Convert a Nubia schedule mapping into a validated writable rule."""
    name = rule.get("name")
    week = rule.get("week")
    rule_id = rule.get("ruleId")
    status = _status_value(rule.get("status"), "rule")
    if not isinstance(name, str) or not name.strip():
        _raise_schedule_error("Nubia Care returned a focus-mode rule without a name")
    if not isinstance(week, str):
        _raise_schedule_error(
            f"Nubia Care returned an invalid week mask for rule {rule_id!r}"
        )
    if not isinstance(rule_id, str) or not rule_id:
        _raise_schedule_error("Nubia Care returned a rule without a rule ID")
    try:
        week_mask = NubiaWeekMask(week)
    except ValueError as err:
        _raise_schedule_error(
            f"Nubia Care returned an invalid week mask for rule {rule_id!r}",
            cause=err,
        )

    intervals = _intervals_from_mapping(rule.get("interval"), rule_id)
    return NubiaFocusScheduleRule(
        name=name,
        week=week_mask,
        status=status,
        intervals=intervals,
        rule_id=rule_id,
    )


def _intervals_from_mapping(
    intervals_value: Any,
    rule_id: str,
) -> tuple[NubiaFocusScheduleInterval, ...]:
    """Validate and convert one rule's API intervals."""
    if not isinstance(intervals_value, list):
        _raise_schedule_error(
            f"Nubia Care returned an invalid interval list for rule {rule_id!r}"
        )
    intervals: list[NubiaFocusScheduleInterval] = []
    seen_intervals: set[str] = set()
    for value in intervals_value:
        if not isinstance(value, Mapping):
            _raise_schedule_error(
                f"Nubia Care returned an invalid interval for rule {rule_id!r}"
            )
        validated_interval_name = _validated_interval_name(
            value.get("intervalName"), rule_id
        )
        if validated_interval_name in seen_intervals:
            _raise_schedule_error(
                f"Nubia Care returned a duplicate interval for rule {rule_id!r}"
            )
        seen_intervals.add(validated_interval_name)
        begin_time = value.get("beginTime")
        end_time = value.get("endTime")
        if begin_time is not None and not isinstance(begin_time, str):
            _raise_schedule_error(
                f"Nubia Care returned an invalid start time for rule {rule_id!r}"
            )
        if end_time is not None and not isinstance(end_time, str):
            _raise_schedule_error(
                f"Nubia Care returned an invalid end time for rule {rule_id!r}"
            )
        intervals.append(
            NubiaFocusScheduleInterval(
                interval_name=validated_interval_name,
                status=_status_value(
                    value.get("status"),
                    f"{validated_interval_name} interval in rule {rule_id!r}",
                ),
                begin_time=begin_time or None,
                end_time=end_time or None,
            )
        )
    return tuple(intervals)


def _validated_interval_name(value: Any, rule_id: str) -> Literal["am", "pm"]:
    """Validate one Nubia interval name."""
    if value == "am":
        return "am"
    if value == "pm":
        return "pm"
    return _raise_schedule_error(
        f"Nubia Care returned an invalid interval name for rule {rule_id!r}"
    )


def _status_value(value: Any, description: str) -> Literal[1, 2]:
    """Normalize a Nubia enabled/disabled value to its integer form."""
    if isinstance(value, bool):
        return _raise_schedule_error(
            f"Nubia Care returned an invalid status for {description}"
        )
    if value in {_ENABLED_STATUS, str(_ENABLED_STATUS)}:
        return _ENABLED_STATUS
    if value in {_DISABLED_STATUS, str(_DISABLED_STATUS)}:
        return _DISABLED_STATUS
    return _raise_schedule_error(
        f"Nubia Care returned an invalid status for {description}"
    )


def _raise_schedule_error(
    reason: str,
    *,
    cause: BaseException | None = None,
) -> NoReturn:
    """Raise a translated Home Assistant error for a calendar operation."""
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="focus_schedule_error",
        translation_placeholders={"reason": reason},
    ) from cause
