# Nubia Care for Home Assistant

[![GitHub Release](https://img.shields.io/github/v/release/mishaaq/ha-nubiacare?display_name=tag&sort=semver)](https://github.com/mishaaq/ha-nubiacare/releases/latest) [![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz/) [![License](https://img.shields.io/github/license/mishaaq/ha-nubiacare)](https://github.com/mishaaq/ha-nubiacare/blob/main/LICENSE) [![⭐ Star this repository](https://img.shields.io/badge/⭐-Star%20this%20repo-blue?logo=github)](https://github.com/mishaaq/ha-nubiacare/stargazers)

Connect a Nubia Care account to Home Assistant and manage its devices from one place.

## Features

- Creates a Home Assistant device for each device associated with the account.
- Provides a GPS device tracker using the latest location reported by Nubia Care. Devices without a reported location remain available, and appear on the Home Assistant map once coordinates are available.
- Reports each device's latest battery percentage with a battery sensor.
- Provides a location refresh mode select with the modes supported by each device (for example, **Power saving**, **Standard**, or **Precise**).
- Adds a **Request location** button for each device. Pressing it asks the watch to report its location, then refreshes device data about 10 seconds later.
- Provides a focus-mode calendar. It expands weekly rules into events and supports event creation, editing, and deletion. Changes apply to the whole weekly interval because Nubia Care stores recurring rules rather than individual occurrences.
- Provides firmware update entities with installed and available versions, release notes, package size, and an action to request installation.
- Provides a text notify entity for each device. Messages support up to 64 UTF-16 code units; titles are not supported.
- Polls device state every ten minutes, focus-mode settings every five minutes, and firmware availability every twelve hours.
- Discovers newly associated devices after the integration is reloaded.

Devices verified to be supported:

- ZTE Kids Watch K1 Pro (EW2301)
- ZTE Kids Watch K2 Pro (EW2406)

## Installation

Install this integration with Marketplace as a custom repository, or copy the `custom_components/nubiacare` directory into your Home Assistant `config/custom_components` directory. Restart Home Assistant after installing.

## Configuration

In Home Assistant, go to **Settings → Devices & services → Add integration**, search for **Nubia Care**, and enter the username and password for your Nubia Care account. The integration checks the credentials and retrieves the account devices before completing setup.

On setup or reload, the integration retrieves the account's current device list and each device's installed firmware version for Home Assistant's device information. Focus rules and time intervals are expanded into individual events for the requested date range, with weekly recurrence metadata based on their selected weekdays; Nubia Care supports weekly recurrence only. Enabled periods are marked confirmed, while disabled rules and intervals with configured times are marked tentative. Intervals without configured times are omitted.

## Location refresh mode

Each device provides a **Location refresh mode** select in its configuration entities. Choose one of the modes offered for that device (such as **Power saving**, **Standard**, or **Precise**) to save the setting to Nubia Care.

## Request location button

Each device has a **Request location** button. Press it in Home Assistant, or call the button's `button.press` action from an automation or script, to ask the watch to report its current location. The integration waits about 10 seconds after the request, then refreshes the device data. The tracker updates when Nubia Care provides the new location.

## Focus-mode calendar

The focus-mode calendar supports Home Assistant calendar event creation, editing, and deletion. Events must be weekly recurring because Nubia Care schedules repeat by weekday. Creating an event adds one enabled interval (`am` for starts before noon, otherwise `pm`) and a disabled, time-less sibling interval. Editing changes the selected interval and the rule's shared name and weekdays while preserving its sibling and statuses. Deleting an event disables that interval and clears its times while another enabled interval remains; if it is the rule's last enabled interval, the whole rule is deleted. Because Nubia stores weekly rules rather than individual occurrences, choosing either **this event** or **this and future events** in Home Assistant applies the change to the whole weekly interval. The native calendar editor does not provide an enabled-state toggle; event descriptions or locations are also unsupported.

## Firmware updates

The integration creates a firmware update entity for each device. It reports the installed and available versions, release notes, and package size, and supports requesting installation of the available update. Nubia Care does not report whether an update is active or its progress, so Home Assistant cannot show installation progress.

## Notifications

The integration creates a notify entity for each device. Use `notify.send_message` to send text to a device; Nubia Care supports message content only, not a title. Single message is limited to 64 UTF-16 code units, so emoji count as two.

## Removal

Remove the integration from **Settings → Devices & services**. Home Assistant will stop polling Nubia Care and unload the account's entities.
