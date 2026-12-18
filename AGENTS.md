# Repository notes

A Home Assistant custom integration for Hikvision devices, written against the ISAPI HTTP
interface. Domain `hikvision_isapi`, folder `custom_components/hikvision_isapi`.

## Commands

```bash
pip install -r requirements.test.txt   # Home Assistant test harness, pytest, ruff
pytest                                 # 146 tests, no hardware needed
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
- Nothing in this repository names an AI tool or an agent: not the code, not the docs, not the
  commit author, not the tag tagger, not the release text. Commits are authored as
  `Iakovos <Iakovosv@users.noreply.github.com>`, which is the owner of the repository.
- Nothing here writes to disk. No file caches, no state outside Home Assistant's own storage,
  and no `info`-level line per poll or per snapshot — the last still a camera returned is kept
  in memory on the entity for exactly that reason. Home Assistant commonly runs from an SD
  card; a log line per camera per ten seconds is a wear problem before it is a log problem.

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
- Do not hand the Digest challenge to aiohttp: its middleware encodes the realm as strict
  UTF-8 and firmware exists that sends one which is not. `digest.py` builds the header.
- Entity names are translation keys, not strings: a platform sets `_attr_translation_key` and
  the name lives in `strings.json`. Adding a key means adding it to `strings.json`,
  `translations/en.json` and `translations/el.json`; hassfest compares the three.
- The clear callback from `alerts.py` dispatches `(False, None)`; anything listening on an
  alert signal has to accept a `None` alert.
- An alarm host is four elements, not one URL: `protocolType`, `addressingFormatType` with
  `ipAddress` or `hostName`, `portNo`, and the path alone in `url`. Firmware that validates
  the list drops a host whose `url` is a whole URL, so `hub.alarm_host_fields()` splits the
  callback URL and `_is_alert_host()` compares the split parts.
- A refused write is not always a refused account: `IsapiError.refused` marks the errors
  where the device declined the operation itself. Firmware that keeps one alert host answers
  a second entry with `403` and `invalidOperation`, which must fall back to the entry it
  holds; a `403` with any other sub status is the account and must keep failing loudly.
- An accepted write is not a written change: a DS-7608NXI-K2 answers an empty `httpHosts`
  list with `statusCode 1` and keeps the entry. `async_remove_alarm_host()` reads the list
  back and leaves a `0.0.0.0:80` placeholder when its entry survived.
- A fixable issue is fixed by `repairs.py`, not by a config flow step: Home Assistant calls
  `async_create_fix_flow()` and falls back to `ConfirmRepairFlow` when the module is missing.
  The strings live under `issues.<key>.fix_flow`.
- `unusable_alert_url()` refuses a loopback address always, and a `.local` name only when it
  came from Home Assistant's own `external_url` or `internal_url`. An address typed in the
  `alert_url` option is the user saying it resolves on their network, so it is used as given.
- A repair form with an empty schema is submitted by the frontend without being shown, so a
  fix flow that needs consent carries a required field. The alert slot flow uses a checkbox
  that has to be ticked; without it the click on the repair card was the whole dialog.
- `DeviceInfo` became a dataclass: item access and unpacking it warn, and 2027.12 is named as
  the release where they stop working. `device.py` and the entity bases return plain mappings
  and never build one.
- A repair flow that reloads the config entry after writing to the device unloads the entry,
  which undoes the write and repeats it. Update the hub state and the entities in place.
- Discovery runs through `async_step_dhcp` and then the shared `discovered` form; the host is
  fixed there, so the address the DHCP lease reported is what gets probed.
- `deviceInfo.deviceType` is not trustworthy: a DS-7204HQHI-K1 DVR calls itself `IPC` and
  answers nothing on `ContentMgmt/InputProxy/channels`. Recorder detection therefore uses the
  video input counts in `System/capabilities` (`videoInputPortNums` + `inputProxyNums` > 1)
  and falls back to `System/Video/inputs/channels` for the channel list.
- Fixtures are not evidence. The storage fixture used a flat `Storage` root that no device
  sends; real firmware answers `storage` with `hddList` and `nasList`, so the parser returned
  nothing for a year of releases. When a document shape is invented, mark it as such or get
  the real one before trusting the green tests.
- A channel the device lists always keeps a camera, on the stream address it would have. The
  rule that a channel without a described stream gets no entity hid a working camera.
- PTZ buttons multiply the direction vectors by `DEFAULT_SPEED` (50). They used to send a
  unit speed, which no camera shows. `momentary` with an 800 ms duration is verified on a
  DS-2DE2C400SCG-E (V5.7.25), so the endpoint is no longer a guess.
- `ptz_preset` writes `PTZCtrl/channels/<ch>/presets/<id>/goto` with `<PTZPreset><id>n</id>`.
  Presets live on the device; the integration reads them with `async_presets(channel)` but
  stores nothing. A device can hold three hundred, which is why there is a service instead of
  a button per preset.
- `PTZStatus/AbsoluteHigh` is not a position readout on every camera: a DS-2DE2C400SCG-E
  reported `0` for `azimuth`, `elevation` and `absoluteZoom` before and after a move. That is
  why `PtzPositionSensor` is `entity_registry_enabled_default = False`, and why the hub reads
  the status endpoint only for channels in `hub.ptz_position_channels`, which the sensor adds
  while it is enabled.
- `push_events` reuses `async_set_alert_server`, so the option write and the reload are the
  same code path as the switch. The camera entities expose `push_events` as a read-only
  attribute instead of a second switch, because the device holds one host list.
- PTZ buttons follow `panSupport`, `tiltSupport` and `zoomSupport` from `PTZCtrl/channels`.
  A missing flag keeps the button, an explicit `false` removes it: a device that says nothing
  may still move, and hiding a working button is worse than showing one that does not.
- The alert host is a switch, not only an option: `AlertServerSwitch` reads
  `hub.alert_host_registered`, which `async_load_alert_host` fills from
  `Event/notification/httpHosts` on every poll. Toggling it writes the option, and the reload
  that follows applies it. Setup must always call `_async_configure_alarm_server`, including
  when the option is off, or the host is never released.
- Removing the last alert host writes an empty list and only keeps the host if the device
  refuses it. The old code never tried, so a device with one host kept it forever.
- Never copy code, comments or names from `maciej-or/hikvision_next` into this repository.
  Reading it to learn which endpoints a device answers is fine; the implementation, wording
  and structure stay ours. That repository has no license at all, so a fork of it cannot be
  published; this one is an independent implementation and does not inherit the problem.
- The license is PolyForm Strict 1.0.0 by deliberate choice: private non commercial use only,
  no redistribution, no modified copies, commercial use by written licence. Do not propose
  switching to MIT or GPL again, and do not add code that assumes contributions can be
  merged. The HACS default store is out of reach for that reason; custom repository
  installation is the supported path and is documented in the README.
- Home Assistant 2026.11 replaced HACS with the built-in Marketplace. The catalog, `hacs.json`
  and the HACS action are unchanged, `hacs_repository` my-links still resolve, and the new
  link type is `marketplace_repository`. Custom repositories are added with
  *Settings → Marketplace → Add from link*. Do not write instructions that only mention HACS.

## Documentation

`docs/` explains architecture, entities, services, events, endpoints, compatibility,
troubleshooting, development and the roadmap. When behaviour changes, update the matching
document in the same commit; the docs are part of the deliverable, not an afterthought. A
release tag is cut only when `manifest.json`, `CHANGELOG.md` and the tag agree on the same
version.

A release is titled `0.6.x — one line of what it does`, never the bare number: the releases page
is read as a list, and a column of numbers says nothing. The line is the release, not the whole
changelog — "stills from the stream that fits, and alerts routed by serial", not a paragraph.

## Screenshots

`docs/screenshots/` holds the images the README shows. They come from a local Home Assistant
with the integration installed against a stand-in device, never from a real installation: no
serial numbers, addresses or names that belong to someone. Take a new one at a width of about
1280 CSS pixels, keep it under 200 kB, and keep the file names the README uses.

## Next

`docs/ROADMAP.md` is the list. Open items as of 0.6.12: **PTZ button speed** (a known bug,
waiting for the movement test) and **PTZ fallback / position sensor / presets**.

Not planned, dropped by choice: **defocus and audio exception events** and the **ANPR licence
plate attribute**. Not planned either, and its demand was never measured: **SADP discovery**.
No issue has asked for it; the note that called it the big ask was written here, not reported
by anyone. `docs/ROADMAP.md` records the cost and the reason it waits for evidence. Do not put
it back at the top of the list without a user asking for it.

### What each release since 0.6.6 settled

A record, not a backlog. Every item is covered by a test against a stand-in that behaves the
same way, and the release it landed in says why it exists.

#### 0.6.6 and 0.6.7 — the alert host

Issue #4, from a DS-7608NXI-K2 on V4.83.013, drove both. That device keeps one `httpHosts`
entry, and everything below was reproduced on its owner's bench.

- A second entry is refused with `403` **and** `invalidOperation`, not with `200` and a status
  code. `api.py` records that as `IsapiError.refused` and `hub.py` falls back to the entry the
  device already holds. A `403` with any other sub status stays a loud failure, because that
  one is the account.
- An empty list is answered `200` with `statusCode 1` and then ignored. The write is followed
  by a read, and a `0.0.0.0:80` placeholder takes the slot when the entry survived.
- An entry that posts nowhere, or already carries this integration's path, is replaced
  silently and keeps its id. One that belongs to another tool is left alone: a repair names
  the address and the path it holds, and `repairs.py` takes the slot only when the user ticks
  the box and submits.
- Writing an options value that matches the stored one fires no listener, so the Push events
  switch reloads the entry instead of relying on a write that does nothing.
- An address a device cannot reach is not written: loopback always, `.local` only when it came
  from Home Assistant's own URL.
- A repair form with an empty schema is submitted by the frontend without being shown, so a
  fix flow that needs consent carries a required field. The alert slot flow uses a checkbox.
- A takeover updates the hub and the entities in place. Reloading the entry would unload the
  integration, drop the entry it just wrote and write it again.
- `DeviceInfo` is not built by hand anywhere. It became a dataclass, and 2027.12 is the release
  where item access and unpacking stop working; the camera entry is a plain mapping.

#### 0.6.8 — stills

- A still image is requested at the size the card displays, with the stream's own resolution as
  the fallback for devices that ignore the parameter, and at most three are in flight per
  device. Home Assistant abandons the request after ten seconds, which is shorter than this
  integration's own timeout, so a slow full-resolution JPEG on a busy dashboard arrives too late
  and the card stays grey.
- A failed still returns the last image that worked, held in memory on the entity.

#### 0.6.9 — a sensor that cannot hear says so

- Detection sensors are push only: `available` follows `hub.alert_host_registered`. There is no
  polling fallback because a device has no readable "detecting now" state, so a sensor with
  nothing to hear is `unavailable`, never `off`. `off` means the device reported the end of an
  event; it must not also mean that nobody ever spoke.

#### 0.6.10 — the port survives a missing scheme

- The alert address is completed to `http://` when the user typed no scheme, before it is split.
  The split is what carries the port to the device; without it the device posts to port 80 and
  the whole feature looks broken while every sensor quietly reports nothing.

#### 0.6.11 — the port is part of the entry

- An entry with our path and address on another port is ours and stale: rewrite it in place,
  keeping its id, never add a second one next to a dead address. `_is_alert_host()` compares the
  port; `_is_our_entry()` deliberately does not, because removal has to take out an entry that
  an older version left on the wrong port.

#### 0.6.17 — the namespace the device actually used

`ET.register_namespace("", ISAPI_NS)` covers `http://www.hikvision.com/ver20/XMLSchema` only.
An HWN-4104MH-4P answers its InputProxy documents in `http://www.isapi.org/ver20/XMLSchema`, so
`serialize()` wrote `<ns0:MotionDetection ...>` and the device, whose parser is not namespace
aware, answered 400 `badXmlContent` — with `subStatusString: "Tag 3 is invalid (two root tags)"`
when a required tag was missing, which is what sent the first reading down the wrong path.
`serialize()` now registers the namespace it finds on the root as the default before writing.
Reading is unaffected, which is why only the switches failed.

The lesson: a write that fails while the read succeeds is a document-shape problem, and the
first thing to compare is the bytes we send against the bytes the device sent us.

#### 0.6.16 — a spare channel, and an address stored as typed

A recorder lists every channel it has a slot for, and answers `notSupport` for the empty ones.
The fallback that assumes `Streaming/channels/{channel}01` exists for a silent channel was
right for silent firmware and wrong for a device that says so out loud: two spare slots became
52 entities that could never have a value, and a health page that says "Some things need a
look". `_probe_streams` now returns `None` only for `notSupport` on the first stream, and the
caller drops that channel before the platforms see it. Silence, a timeout or a 403 without that
sub status keeps the old fallback.

Dropping the channel does **not** remove the entities an earlier version already registered.
Verified in a test: the registry keeps them, without a state, so the health page still counts
them. Removing them automatically was rejected: a device that answers `notSupport` for a
channel for a moment would take a camera's name, area and history with it. So they are named
instead: `hub.leftover_entities()` reads the registry by the camera's serial prefix, one INFO
line per channel carries the count, and the diagnostics carry `absent_channels` and
`leftover_entities`.

The DHCP discovery compared `entry.data[CONF_HOST]` with the lease address. An entry saved as
`http://192.168.1.64` therefore never matched, and the device was offered as new on every
restart, because the flow then set `unique_id` to the MAC while the entry's `unique_id` is the
serial. Compare addresses: `host_address()` in `alerts.py` is now public for that.

#### 0.6.15 — a challenge that cannot go back out

aiohttp 3.14 refuses to send a header carrying a control character and raises `ValueError`
before the request leaves. Firmware that answers with a nonce or a realm holding such a byte
failed on the `Authorization` header built here, on every request, while the coordinator still
reported success: `async_refresh_event_states` swallows `IsapiError` per detection, so the poll
looks healthy and only the cards freeze. The tell is `snapshots` showing `ok: false` in 9 ms.

The echo of a challenge field is now stripped of control characters; the hash keeps the bytes
the device sent, because that is what the device hashes. `tests/test_http.py` covers it against
a raw device, and `tests/test_digest.py` checks the header directly — the HTTP test only fails
on aiohttp 3.14, so the assertion on the header is what holds the line on older versions.

Two things learned the hard way and worth keeping: the browser and `curl` can both succeed on
an endpoint the integration fails, because they build their own Digest header; and a broad
`except Exception` that logs `unexpected failure talking to <host>` without the URL or the
headers costs days. `snapshots` now carries `error`, and the first refused header per device
logs the method, the URL and the headers.

#### 0.6.14 — a realm that is not UTF-8

- The Digest header is built in `digest.py`, not by aiohttp. `DigestAuthMiddleware` encodes the
  challenge realm as strict UTF-8; firmware that sends a realm with a byte which is not valid
  UTF-8 (0xB7 on a DS-2CD2347G3-LIS2UY/SL and on a second device in the same installation)
  makes a header decode into a lone surrogate, and the middleware raises `UnicodeEncodeError`
  while building `Authorization` — before the request leaves. Nothing answers, the poll fails,
  every coordinator entity goes unavailable and the card has no still, while RTSP plays.
- The response is hashed from the bytes the device sent (`str.encode("utf-8", "surrogateescape")`
  recovers them), because the device hashes its own realm bytes. Only the echo of the realm is
  made printable; no server checks it.
- The header carries the request target exactly as it goes on the wire (`URL(url).with_query(
  params).raw_path_qs`), because a still asked for at a size hashes differently from the same
  path without one.
- The transport catches everything and raises `IsapiError`: a `UnicodeEncodeError` is not an
  `IsapiError`, so it escaped the coordinator's mapping and produced 2,592 tracebacks in one
  evening. The traceback is at debug level now, and the coordinator logs one warning per poll.
- `IsapiClient.close()` is gone, with the second session it existed for. There is one session,
  the one Home Assistant shares.

#### 0.6.13 — the grey card, and an alert that belongs to someone else

- A camera entity does not inherit the state of Home Assistant's stream worker. `Camera.available`
  goes false the moment the worker decoding the live stream stops, and that worker is optional:
  the still and the stream address come from this integration. A card that shows a still went
  grey with the entity, while opening it started a new worker and played.
- A still comes from `Camera.still_stream()`, the smallest stream that still covers the size the
  card asked for. A four megapixel main stream answering a 480 pixel card is four megapixels of
  work for the device and for the board that decodes it, and on a small board that is the
  difference between a card that fills and one that stays grey.
- An alert goes only to the entry whose device serial it names. Two devices on one network both
  report channel 1, and a single camera entry will claim anything on its channel: a motion sensor
  turned on for a camera that never posted, while its own alert host was never registered. The
  serial decides; the peer address of the request decides when the serial names nothing we know,
  because that peer is the device that posted. An alert that matches neither keeps the old channel
  behaviour rather than being dropped, because some firmware sends no serial at all.
- Diagnostics grew `alarm_hosts`, every host the device reports, and `snapshots`, the last still
  per stream with its outcome, duration, size and the size that was asked for. A registration the
  device accepts and then forgets used to look identical to one that never happened.

#### 0.6.12 — what arrived, matched or not

- `hub.last_alert` is written for every entry on every received notification, before the match
  is judged, and it is what diagnostics reports. Keep that ordering: a record written only after
  a successful match cannot distinguish silence from an unread event.

### Still open

**Detection sensors never fire on a real installation.** Open as of 0.6.13. Two installations
report it, and they are not the same problem.

- A DS-2CD2387G2-LU on V5.7.19 registers the alert host correctly — address, path and, since
  0.6.11, port 8123 — and the motion sensor still reads `clear` after a vehicle passes.
- A DS-2CD2347G3-LIS2UY/SL on V5.8.30 reports no alert host at all (`alarm_host` empty), and its
  `last_alert` named a notification from a *different address* that a neighbour's camera posted:
  the entry claimed it because both devices report channel 1. 0.6.13 stops that, so the entry now
  reports `unavailable` instead of a calm it never measured. Why this device forgets the host is
  the open question, and `alarm_hosts` in the next diagnostics answers it: an empty list means the
  device keeps nothing, a list without our entry means it holds someone else's.

- Settled: the host is written and read back with the right port (0.6.11); the address gets a
  scheme when one is missing (0.6.10); a sensor with no host is `unavailable` rather than `off`
  (0.6.9); a POST to `/api/hikvision_isapi/alert` turns the sensor on for `ALERT_CLEAR_SECONDS`,
  and that path is covered by tests.
- Unknown: whether the device posts at all, and whether what it posts is recognised. Those two
  looked identical from outside, which is why 0.6.12 records `last_alert`.
- Next, in this order: (1) read `alarm_hosts` — empty means the device kept nothing, and a list
  without our entry means a slot is held by something else; (2) read `last_alert` after something
  moves in front of the camera — no entry means the device never posted, `matched: false` means
  the event type is not in `EVENT_KINDS`; (3) POST the sample document from
  `docs/TROUBLESHOOTING.md` by hand to prove the endpoint; (4) only then go to the device: *Notify
  Surveillance Center* on the detection, the *Test* button under HTTP listening, and a route from
  the camera to port 8123.
- Do not "fix" this by polling a detection state. There is nothing to poll, and a guess that
  answers `off` hides the problem again — the exact thing 0.6.9 removed.

**An empty channel warns on every restart.** Left as it is on 0.6.14, by decision. The
Embedded Net DVR lists four channels and carries cameras on two; for channels 3 and 4 neither
`Streaming/channels` nor `Streaming/channels/301` to `03` describes a stream, so the fallback
keeps the entities and warns — two warnings and about 6.7 s of setup on every restart. The
owner confirmed those channels hold no camera, so the warning is noise rather than a defect,
and the entities are right to exist.

When a release carries something else, and only then: probe once and stop at `notSupport`,
which is where the 6.7 s goes; log that case at debug; keep `warning` for a timeout or a `403`,
where the channel exists and the device refuses to describe it. Entities stay as they are
either way. Do not cut a release for this alone, and do not hide the entity to silence a log
line — a firmware that stays quiet would lose a camera.

**The bench is the only hardware evidence.** The three alert-host scenarios were confirmed by
the reporter on 0.6.6; every other device in `docs/COMPATIBILITY.md` was checked by whoever
reported it, not here.

**What users still want is unknown.** The reporter was asked, openly, what the integration does
not do that he would use. Until an answer arrives, treat any feature list here as a guess rather
than a demand.

**PTZ button speed**, waiting for the movement test, and the PTZ fallback / position sensor /
presets trio.

**Grey camera cards.** Reported from one installation on a Raspberry Pi with about ten cameras;
0.6.8 addresses the three likely causes at once (request size, concurrency, the last good
frame), so the report has to come back before any of them can be called the cause.

Keep the roadmap honest when an item lands: move it out rather than leaving it stale.
