# Space Between Leaves for Home Assistant

Logs when your grow lights, heaters, fans and pumps run, straight into your
plants' care log in [Space Between Leaves](https://betweenleaves.space), and
lets you switch them from the app.

- **You choose what to share.** Only the devices you pick are sent; nothing
  else leaves Home Assistant.
- **Every run is logged.** On → off becomes one care log entry with a start and
  an end. Pumps with a flow rate also log how much water they gave.
- **Switch from the app** (optional): turn shared devices on and off from a
  plant's page.
- **No remote access needed.** No Nabu Casa subscription, domain or open ports.

## Setup

1. **Install:** Settings › Marketplace › Add from link ›
   `https://github.com/pistom/sawc-ha`, then install *Space Between Leaves*.
2. **Connect:** Settings › Devices & services › Add integration ›
   *Space Between Leaves*. Sign in and pick the devices to share.
3. **Assign:** in the Space Between Leaves app, open Devices › + › Home
   Assistant and assign the devices to plants.

Requires Home Assistant 2026.11 or newer. Change the shared devices or control
later under the integration's **Configure**.

## Removal

Delete the integration under Settings › Devices & services, and disconnect it
in the app under Settings › Smart Garden.
