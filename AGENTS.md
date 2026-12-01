# Repository notes

A Home Assistant custom integration for Hikvision devices, written against the ISAPI HTTP
interface. Domain `hikvision_isapi`, folder `custom_components/hikvision_isapi`.

## Commands

```bash
pip install -r requirements.test.txt   # Home Assistant test harness, pytest, ruff
pytest                                 # 53 tests, no hardware needed
ruff check . && ruff format --check .  # style and docstrings
```

## Ground rules

- Only `hub.py` builds ISAPI paths. Platforms call hub methods; they never call the client
  and never parse XML.
- `xmlutil.py` uses the standard library parser. Do not add a third party XML dependency; the
  integration must install without touching the Home Assistant Python environment.
- Every device read that can legitimately be missing is wrapped, so a device without the
  feature still sets up.
- Writes are read-modify-write on the device document. Do not rebuild documents from scratch.
- Errors a user can act on become `HomeAssistantError`; everything else is logged with the
  path and the device sub status.
- No blocking I/O in the event loop.

## Tests

`tests/test_http.py` runs a real aiohttp server on loopback and exercises `api.py` for
real: Basic, the Digest challenge, error mapping, snapshot bytes. The rest of the suite uses
the fake client in `tests/conftest.py` with recorded documents for a recorder (two
proxy cameras), a standalone camera, storage, relays, holiday mode and event triggers. Assert
on the documents the integration sends (`client.writes`) and on entity state, not on internal
attributes alone. `asyncio_mode = "auto"` is set, so async tests need no decorator.

## Gotchas

- `CameraEntityFeature` and the camera entity name rules changed across Home Assistant
  releases; `camera.py` sets the stream attribute as `stream_info` because `stream` is a
  property of `Camera`.
- `ImageEntity.__init__` takes the `hass` object; it is passed from the coordinator.
- `DeviceInfo` moved modules and `via_device` became `via_device_id`; `device.py` inspects the
  signature instead of pinning one spelling.
- The alert endpoint is unauthenticated by necessity; it must never raise on a bad body.
- Entity names are translation keys, not strings: a platform sets `_attr_translation_key` and
  the name lives in `strings.json`. Adding a key means adding it to `strings.json`,
  `translations/en.json` and `translations/el.json`; hassfest compares the three.
- The clear callback from `alerts.py` dispatches `(False, None)`; anything listening on an
  alert signal has to accept a `None` alert.
- An alarm host is four elements, not one URL: `protocolType`, `addressingFormatType` with
  `ipAddress` or `hostName`, `portNo`, and the path alone in `url`. Firmware that validates
  the list drops a host whose `url` is a whole URL, so `hub.alarm_host_fields()` splits the
  callback URL and `_is_alert_host()` compares the split parts.
- Discovery runs through `async_step_dhcp` and then the shared `discovered` form; the host is
  fixed there, so the address the DHCP lease reported is what gets probed.

## Documentation

`docs/` explains architecture, entities, services, events, endpoints, compatibility,
troubleshooting, development and the roadmap. When behaviour changes, update the matching
document in the same commit; the docs are part of the deliverable, not an afterthought. A
release tag is cut only when `manifest.json`, `CHANGELOG.md` and the tag agree on the same
version.

## Screenshots

`docs/screenshots/` holds the images the README shows. They come from a local Home Assistant
with the integration installed against a stand-in device, never from a real installation: no
serial numbers, addresses or names that belong to someone. Take a new one at a width of about
1280 CSS pixels, keep it under 200 kB, and keep the file names the README uses.

## Next

`docs/ROADMAP.md` is the list. The item that comes first is **active discovery with SADP**:
a probe to `239.255.255.250:37020` that every device answers, so a device with a fixed
address can be found without a DHCP lease. The DHCP path we ship is passive by nature and
that is why users keep asking for a search button; the answer is SADP, not a network scan.
Keep the roadmap honest when an item lands: move it out rather than leaving it stale.
