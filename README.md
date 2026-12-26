# Space Between Leaves for Home Assistant

Logs when your grow lights, heaters, fans and watering pumps run, straight into
the care log of the plants they look after in [Space Between Leaves](https://betweenleaves.space).

- Home Assistant connects **out** to Space Between Leaves. No remote access,
  Nabu Casa subscription, domain or open ports needed.
- You choose in Home Assistant which devices to share (and can change it under
  Configure). Only those, and their on/off changes, are sent; nothing else
  leaves your Home Assistant. Which plants they serve is set in the app.
- One run (on → off) becomes one care log entry with a start and an end. A pump
  with a flow rate set also logs how much water it gave.
- Optionally (on by default, under Configure) the app can switch the shared
  devices on and off. Commands arrive within a second over a request Home
  Assistant keeps open to Space Between Leaves, and only for shared devices.

## Installation (HACS)

1. HACS › ⋮ › Custom repositories › add `https://github.com/pistom/sawc-ha`
   as an *Integration*.
2. Install **Space Between Leaves** and restart Home Assistant.
3. Settings › Devices & services › Add integration › **Space Between Leaves**,
   sign in with your Space Between Leaves account and pick the devices to share.
4. In the Space Between Leaves app, open Devices › + › Home Assistant, give
   your devices a type (grow light, heater, pump…) and assign them to plants.

Supported entities: `switch`, `light`, `fan`, `humidifier`, `input_boolean`,
`climate`, `valve`.

## Removal

Settings › Devices & services › Space Between Leaves › ⋮ › Delete. To also
remove the connection on the Space Between Leaves side, disconnect it in the
app under Settings › Smart Garden › Home Assistant.

## Development

Requires Docker and Python 3.14.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt ruff
# match Home Assistant's pinned versions (habluetooth)
.venv/bin/pip install -c .venv/lib/python3.*/site-packages/homeassistant/package_constraints.txt habluetooth
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

A local Home Assistant with fake devices (`dev/config/configuration.yaml`):

```sh
docker compose -f dev/docker-compose.yml up
```

Open http://127.0.0.1:8123 (not localhost: the OAuth server accepts plain
HTTP redirects only for loopback IPs), create the owner account, then add the
integration. Expand **Advanced** in the first step and enter the local API,
e.g. `http://localhost:4201`. The integration is mounted read-only from
`custom_components/`; restart the container after code changes.

`custom_components/space_between_leaves/api.py` has no Home Assistant imports:
it moves into its own PyPI library before a submission to Home Assistant core.
