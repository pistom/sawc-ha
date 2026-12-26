# Development

Requires Docker and Python 3.14.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt ruff
# match Home Assistant's pinned versions (habluetooth)
.venv/bin/pip install -c .venv/lib/python3.*/site-packages/homeassistant/package_constraints.txt habluetooth
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

A local Home Assistant with fake devices (`dev/config/configuration.yaml`)
runs as the `homeassistant` service of the Space Between Leaves stack
(`~/sawc/sawc2`), or on its own:

```sh
docker compose -f dev/docker-compose.yml up
```

To run the integration straight from this repo instead of a Marketplace
install, mount `custom_components/` (see the comment in the stack's
`docker-compose.yml`) and remove the Marketplace copy from `dev/config`.

Open http://127.0.0.1:8123 (not localhost: the OAuth server accepts plain
HTTP redirects only for loopback IPs), create the owner account, then add the
integration. Expand **Advanced** in the first step and enter the local API,
e.g. `http://localhost:4201`. The integration is mounted read-only from
`custom_components/`; restart the container after code changes.

`custom_components/space_between_leaves/api.py` has no Home Assistant imports:
it moves into its own PyPI library before a submission to Home Assistant core.
