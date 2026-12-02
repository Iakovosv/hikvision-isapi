# Development

## Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.test.txt
```

`pytest-homeassistant-custom-component` pins the Home Assistant version the tests run
against. The suite is written for Home Assistant 2025.1 and newer; the manifest states the
minimum.

## Running the tests

```bash
pytest                 # everything
pytest tests/test_hub.py -q
pytest -k ptz -q
```

Two layers are tested. `tests/test_http.py` starts a real aiohttp server on loopback and
talks to it with the real client, which covers Basic authentication, the Digest challenge,
the error mapping and the binary snapshot path. The rest of the suite never touches the
network: `tests/conftest.py` builds a fake ISAPI client that
answers with the recorded device documents in `tests/documents.py`: a recorder with two proxy
cameras, a standalone camera, storage volumes, relay outputs, holiday mode and a set of event
triggers. Every test asserts on what the integration sent or on the entity state it produced.
The documents are plain strings with no Home Assistant imports, so the same file feeds the
mock device used for the manual checks.

There are no mocks of the integration's own code. The fake client stands in for the device at
the HTTP boundary, which is the only boundary worth faking.

## Linting and formatting

```bash
ruff check .
ruff format .
```

Line length is 120, the target is Python 3.13, and docstrings are mandatory on modules,
classes and public functions (Google convention). Tests are exempt from docstring and line
length rules.

## Layout

```
custom_components/hikvision_isapi/   the integration
tests/                               the test suite
docs/                                the documents you are reading
blueprints/                          automation blueprints shipped with the repo
```

Inside the integration, the layering is strict:

```
platforms  →  hub  →  api  →  HTTP
     ↘  coordinator  ↗
```

- Platforms never build ISAPI paths and never parse XML.
- `hub.py` owns every path, every document shape and every piece of device logic.
- `api.py` owns HTTP, authentication and error mapping.
- `xmlutil.py` owns parsing. It uses `xml.etree` from the standard library, nothing else.

## Adding a detection type

1. Add an `EventKind` to `EVENT_KINDS` in `const.py`: key, label, slug, family, device class
   and the aliases the firmware uses.
2. If it belongs to a family with a different endpoint shape, extend `_event_url` in
   `hub.py`.
3. Nothing else. Binary sensors and switches are created from whatever the device reports.

The alias list is the part that needs care: check what the device actually sends in
`Event/triggers` before choosing the aliases.

## Adding a name or a translation

Entity names live in `strings.json`, not in the Python code: a platform sets
`_attr_translation_key` and the name is looked up under `entity.<platform>.<key>.name`.

1. Add the key to `strings.json` under the right platform.
2. Copy the same key into `translations/en.json` and `translations/el.json`. hassfest fails
   when the three files disagree.
3. Greek uses `{suffix}` where English does: `Motion{suffix}` becomes `Κίνηση{suffix}`. The
   placeholder is what Home Assistant fills when a detection needs to be told apart from
   another of the same kind.

`tests/test_lifecycle.py` checks that every generated name exists in all three files and that
the two translations have the same shape.

## Adding a device feature

1. Read the endpoint by hand first, with the `hikvision_isapi.isapi_request` service, so the
   document shape is known.
2. Add a dataclass to `models.py`.
3. Add the read to `hub.py`, wrapped so a device without the feature does not fail setup.
4. Add the entity to the matching platform, using `RootScoped` or `CameraScoped`.
5. Add the write, if there is one, next to the read.
6. Add a test that asserts on the document sent, not just on the entity state.

## Adding a device to discovery

Discovery matches on the first six characters of the MAC address, the OUI. The list lives in
`manifest.json` under `dhcp`:

```json
"dhcp": [
  {"macaddress": "040312*"},
  {"macaddress": "04EECD*"}
]
```

Add one entry per prefix, keep the list sorted, and add a test in `tests/test_config_flow.py`
only when the flow itself changes; the matcher list is data, not behaviour. A device whose
prefix is missing still works: it is added by hand.

## Handling firmware differences

Three patterns are used and worth keeping:

- **Tolerate a missing endpoint.** Wrap the read in `try/except IsapiError` and leave the
  collection empty. A camera without storage must not fail setup.
- **Read the document before writing it.** Holiday mode and detection switches read the
  document, change one field, and write it back. Rebuilding a document from scratch loses
  fields the device needs.
- **Prefer what the device says about itself.** Proxy support, PTZ support and the list of
  detections all come from the device, not from a model number table.

## Release checklist

1. `pytest` and `ruff check .` are clean.
2. Bump `version` in `custom_components/hikvision_isapi/manifest.json`.
3. Add an entry to `CHANGELOG.md`.
4. Check the strings: every `_attr_translation_key` exists in `strings.json` and in both
   `translations/*.json`.
5. Tag the commit `v<version>`.
6. Run `hassfest` and the HACS validation locally or wait for the workflows on the tag.

## Workflows

| Workflow | What it checks |
| --- | --- |
| `tests.yml` | `pytest` and `ruff` on every push and pull request |
| `hassfest.yml` | Home Assistant's own manifest and translation validation |
| `hacs.yml` | The HACS repository requirements, except the license check, which a non commercial licence cannot pass |

## Style notes

- Type hints everywhere. `from __future__ import annotations` at the top of every module.
- Log messages name the device or the camera, never just "failed".
- Errors that a user can act on are raised as `HomeAssistantError`; errors that only matter
  in a log are logged with the path and the sub status.
- No blocking I/O in the event loop. File reads go through `async_add_executor_job`.
