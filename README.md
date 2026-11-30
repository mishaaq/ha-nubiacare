# Nubia Care for Home Assistant

This custom integration connects to a Nubia Care account and creates a Home Assistant device, GPS device tracker, battery sensor, location refresh mode select, focus-mode calendar, firmware update entity, and text notify entity for each device associated with that account. Trackers use the latest location reported by Nubia Care and appear on the Home Assistant map when a location is available. The battery sensor reports the latest battery percentage provided by Nubia Care.

Devices verified to be supported:
• ZTE Kids Watch K1 Pro
• ZTE Kids Watch K2 Pro

## Installation

Install this integration with Marketplace as a custom repository, or copy the `custom_components/nubiacare` directory into your Home Assistant `config/custom_components` directory. Restart Home Assistant after installing.

## Configuration

In Home Assistant, go to **Settings → Devices & services → Add integration**, search for **Nubia Care**, and enter the username and password for your Nubia Care account. The integration checks the credentials and retrieves the account devices before completing setup.

On setup or reload, the integration retrieves the account's current device list and fetches each device's installed firmware version for Home Assistant's device information. Device state is polled every ten minutes, focus-mode settings every five minutes, and firmware availability every twelve hours. Focus rules and time intervals are expanded into individual events for the requested date range, with weekly recurrence metadata based on their selected weekdays; Nubia Care supports weekly recurrence only. Enabled periods are marked confirmed, while disabled rules and intervals with configured times are marked tentative. Intervals without configured times are omitted. Newly associated devices are discovered after the integration is reloaded. Devices without a reported location remain available but have no map coordinates until the service provides a location.

## Location refresh mode

Each device provides a **Location refresh mode** select in its configuration entities. Choose one of the modes offered for that device (such as **Power saving**, **Standard**, or **Precise**) to save the setting to Nubia Care.

## Actions

Use the **Nubia Care: Refresh location** action in an automation or script to ask a device to report its current location. Select the device as the target. The integration waits about 10 seconds after the request, then refreshes its device data.

## Focus-mode calendar

The focus-mode calendar supports Home Assistant calendar event creation, editing, and deletion. Events must be weekly recurring because Nubia Care schedules repeat by weekday. Creating an event adds one enabled interval (`am` for starts before noon, otherwise `pm`) and a disabled, time-less sibling interval. Editing changes the selected interval and the rule's shared name and weekdays while preserving its sibling and statuses. Deleting an event disables that interval and clears its times while another enabled interval remains; if it is the rule's last enabled interval, the whole rule is deleted. Because Nubia stores weekly rules rather than individual occurrences, choosing either **this event** or **this and future events** in Home Assistant applies the change to the whole weekly interval. The native calendar editor does not provide an enabled-state toggle; event descriptions or locations are also unsupported.

## Firmware updates

The integration creates a firmware update entity for each device. It reports the installed and available versions, release notes, and package size, and supports requesting installation of the available update. Nubia Care does not report whether an update is active or its progress, so Home Assistant cannot show installation progress.

## Notifications

The integration creates a notify entity for each device. Use `notify.send_message` to send text to a device; Nubia Care supports message content only, not a title. Single message is limited to 64 UTF-16 code units, so emoji count as two.

## Removal

Remove the integration from **Settings → Devices & services**. Home Assistant will stop polling Nubia Care and unload the account's entities.
