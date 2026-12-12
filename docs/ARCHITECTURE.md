# Architecture

This document explains how the integration is put together, in the order the code runs.
Everything it describes is visible in `custom_components/hikvision_isapi`.

## Module map

| Module | Responsibility |
| --- | --- |
| `__init__.py` | Entry setup and teardown, platform list, alarm server registration |
| `api.py` | HTTP client for ISAPI: authentication, retries, error mapping |
| `xmlutil.py` | XML parsing and serialising on top of the standard library |
| `hub.py` | Discovery and control: the only module that knows ISAPI paths |
| `models.py` | Dataclasses for identity, cameras, streams, events, storage, outputs, alerts |
| `coordinator.py` | Polling loop for slow changing state |
| `alerts.py` | HTTP endpoint that receives pushed event notifications |
| `runtime.py` | The small object handed to entities: hub, coordinator, device id |
| `device.py` | Device registry entries, camera devices nested under the recorder |
| `entity.py` | Entity bases: device scoped, camera scoped, coordinator bound |
| `config_flow.py` | Setup, reauthentication and options |
| `services.py` | Service schemas and handlers |
| `binary_sensor.py` | Detection sensors, fed by pushed alerts |
| `switch.py` | Detection switches, relay outputs, holiday mode |
| `camera.py` | RTSP live view and snapshots |
| `image.py` | Snapshot image entity and the `update_snapshot` entity service |
| `button.py` | Reboot button and PTZ direction buttons |
| `sensor.py` | Storage, stream codec and alarm host diagnostic sensors |
| `diagnostics.py` | The download of discovered data shown in the UI |

The rule that keeps the layout honest: only `hub.py` builds ISAPI paths. Platforms call
methods on the hub, the hub calls the client, the client speaks HTTP. Nothing above `hub.py`
knows what an ISAPI path looks like.

## Setup

`async_setup_entry` in `__init__.py` does the following, in order.

1. Build an `IsapiClient` from the config entry: host, username, password, TLS preference.
2. Build a `HikvisionHub` around that client. The hub holds no Home Assistant state beyond
   the client, so it can be built and thrown away cheaply.
3. Call `hub.async_setup()`. This is the discovery pass. It reads the identity, the cameras,
   the streams, the PTZ channels, the event triggers, the storage volumes, the relay outputs
   and the holiday mode state.
4. Wrap the hub in a `HikvisionCoordinator` and give it an initial data set, so entities can
   read state immediately without waiting for the first poll.
5. Create the device registry entries and remember the recorder device id.
6. Store a `HikvisionRuntime` in `hass.data[DOMAIN][entry_id]`. This dictionary is what the
   services use to find a device.
7. Register the alert HTTP view, once per Home Assistant instance.
8. Apply the alert server choice: register Home Assistant as an alarm host on the device, or
   remove the entry it left there, so the option, the switch and the device agree.
9. Forward the platforms, register the services, and subscribe to option changes.

A device is a recorder when it lists proxy channels, when its capabilities report more than
one video input, or when it declares input proxy support. The number of video inputs is the
decisive one: a four channel DVR can describe itself as `IPC` in its own device info, and it
still has four channels.

Cameras come from three places, in this order: the proxy channels of a recorder, its analog
inputs, and any channel that appears in `Streaming/channels` without being listed in either.
The last one exists because some recorders stream a channel they leave out of their own
lists. A proxy entry's channel number is the one the device streams it under, which is not
always the `id` of the entry; `dvrChannel` and `srcInputPort` are read as alternatives.

A channel that is listed but never described still gets a camera, on the main stream
address the channel would have. Dropping it would hide a camera the device is serving.

The discovery pass ends with the detections. A camera owns its own, keyed by the detection
name. Alarm inputs have no camera: the recorder reports them with an IO port and no channel,
so the hub keeps a stand-in camera for them, carrying the recorder's serial and name. Every
platform speaks cameras, so that one object is enough for them to build `Alarm Input 1` and
its switch on the recorder's device page, with no special case in the platforms.

Two failure modes are handled at this stage. `IsapiAuthError` becomes
`ConfigEntryAuthFailed`, which makes Home Assistant ask for a new password instead of
retrying forever. Any other `IsapiError` becomes `ConfigEntryNotReady`, which retries setup
later with backoff. The client is closed in both cases so no session leaks.

## Getting an entry

`config_flow.py` has four entry points, and three of them end in the same form:

| Entry point | How it starts | What it fills in |
| --- | --- | --- |
| `user` | *Add integration* by hand | Nothing; the address is typed |
| `dhcp` | The `dhcp` integration sees a lease request from a known Hikvision MAC prefix | The host from the lease, then hands over to `discovered` |
| `reconfigure` | *Reconfigure* on an existing entry | Host and credentials of the entry |
| `options` | *Configure* on an existing entry | RTSP port, alert server, alert URL. The alert server also has a switch, so it can be changed without the form |

`discovered` is the form both `user` and `dhcp` end in. The difference is one flag: when the
host came from a lease it is fixed, so the field is shown but not editable and the probe goes
to the address the device actually has.

The flow probes the device before it creates anything: `GET /ISAPI/System/deviceInfo` with
the typed credentials. A `401` re-renders the form with *invalid auth*, a `403` with
*insufficient permission*, a timeout with *cannot connect*, and a serial number that is
already used with *already configured*. Only a successful probe creates the entry, so an
entry that exists is an entry that answered.

## Authentication

The client does not assume an authentication scheme. The first request goes out with HTTP
Basic. If the device answers `401`, the same request is retried with Digest, and if that
succeeds the client remembers Digest for the rest of its life. This matters because
Hikvision firmware is inconsistent: some builds accept Basic, some only Digest, some accept
Basic only for reading but require Digest for writing.

A `401` that still fails becomes `IsapiAuthError`, unless the device answers with a sub
status containing `lock`, which means the account is temporarily locked after repeated
failed logins; that is `IsapiLockedError`. `403` becomes `IsapiForbiddenError`, which the
setup flow reports as *insufficient permission* so it is not confused with a wrong password.

The Digest header is built in `digest.py`, not by aiohttp. aiohttp's digest middleware
encodes the challenge realm as strict UTF-8, and firmware exists that sends a realm which is
not UTF-8: a header is decoded with surrogateescape, so that realm arrives carrying a lone
surrogate and the middleware raises `UnicodeEncodeError` before the request leaves. The
response is hashed from the bytes the device actually sent, which is what the device hashes
too; only the echo of the realm is made printable, because no server checks it. The header
also carries the request target exactly as it goes on the wire, query string included, since
a still asked for at a size is a different hash from the same path without one.

All requests are XML. The client sends `Accept: application/xml` and, when there is a body,
`Content-Type: application/xml`. Timeouts are 20 seconds.

## Discovery

`hub.async_setup()` runs these steps. Every step that can legitimately fail on a device that
simply does not have the feature is wrapped, so a missing endpoint is not a setup failure.

| Step | Endpoint | Result |
| --- | --- | --- |
| Identity | `GET /ISAPI/System/deviceInfo` | Serial, name, model, firmware, MAC, device type |
| Capabilities | `GET /ISAPI/System/capabilities` | Optional; video input count, proxy support, IO port counts |
| Proxy channels | `GET /ISAPI/ContentMgmt/InputProxy/channels` | Cameras added to a recorder |
| Analog channels | `GET /ISAPI/System/Video/inputs/channels` | Analog cameras of a DVR or hybrid recorder |
| Streams | `GET /ISAPI/Streaming/channels` | Channel, codec, resolution, frame rate, enabled flag |
| Streams of a channel the list left out | `GET /ISAPI/Streaming/channels/<channel>01` to `03` | The same, one request per stream |
| PTZ channels | `GET /ISAPI/PTZCtrl/channels` | Which channels can pan, tilt and zoom |
| Event triggers | `GET /ISAPI/Event/triggers` | Which detections exist, per camera |
| Event capabilities | `GET /ISAPI/Event/channels/capabilities` | Fills gaps the trigger list leaves |
| Storage | `GET /ISAPI/ContentMgmt/Storage` | HDD and NAS volumes, status and free space |
| Relay outputs | `GET /ISAPI/System/IO/outputs` | Output ports and their current state |
| Relay state, when the list is refused | `GET /ISAPI/System/IO/outputs/<port>/status` | `outputState` of one port |
| Holiday mode | `GET /ISAPI/System/Holidays` | Whether holiday mode is enabled |

### How a device is classified

A device is treated as a recorder when it reports proxy channels, when
`DeviceCap.isSupportInputProxy` is true, or when `videoInputPortNums` plus `inputProxyNums`
add up to more than one. The last rule exists because a DVR can describe itself as `IPC` and
answer nothing on the proxy list, and it is still a four channel recorder.

A plain camera gets a single camera object built from its own identity, with channel 1. A
recorder gets one camera object per proxy channel, plus any analog channel that is not
already covered by a proxy channel, plus any channel that only appears in the stream list.

### How streams are attached

`Streaming/channels` returns entries whose id encodes both the camera and the stream number,
for example `201` is camera 2, stream 1. The integration splits the id, keeps the stream
index (1 main, 2 sub, 3 third, 4 transcoded) and attaches the result to the matching camera.
A channel that is listed but whose stream is never described keeps its camera entity, on the
main stream address the channel would have, and the log names the assumed address.

### How detections are attached

`Event/triggers` is a list of triggers, each with an event type, a channel, sometimes an IO
port, and a list of notification methods. The integration maps the event type through the
alias table in `const.py` onto one of the eleven detection kinds. If the trigger does not
name a channel, the channel is taken from the trigger id, which usually looks like
`VideoMotion-2`.

Event type names differ between firmware versions: `VMD`, `motiondetection`,
`fielddetection`, `regionEntrance`, `io`, `PIR` and others. `EVENT_KIND_BY_ALIAS` covers
those spellings so one kind of detection does not become three entities on three devices.

For each detection the hub also computes the endpoint that reads and writes that specific
detection, because there is no single answer: it depends on whether the camera is proxied by
a recorder, and whether it is an IO input, a PIR sensor or a thermal channel. See
[ISAPI-ENDPOINTS.md](ISAPI-ENDPOINTS.md).

### Event state

`async_refresh_event_states` reads the current enabled flag of every detection. It is one
GET per detection, run in parallel with a small concurrency limit, so a recorder with twelve
cameras and three detections each does not open thirty six sockets at once. Failures are
logged and skipped; one unreadable detection must not blank the whole device.

## Polling

`HikvisionCoordinator` runs every 60 seconds and calls `hub.async_update()`, which refreshes
the storage volumes, the relay outputs and the enabled state of every detection. Cameras,
streams and triggers are read once at setup: they do not change while Home Assistant runs,
and re-reading them every minute would be noise on the device.

Detection *state* is not polled. It arrives by push.

## Push events

`AlertView` is a `HomeAssistantView` on `/api/hikvision_isapi/alert`. It accepts
unauthenticated POSTs because Hikvision devices cannot sign a request and have no way to
hold a token.

1. The body is read as text, or from the first part when the device sends multipart, which
   some firmware does.
2. `decode_alert` parses it and returns `None` for anything that is not an
   `EventNotificationAlert`. Malformed bodies are dropped with a debug log, never an
   exception: a device that sends junk must not produce error noise or a 500.
3. The alert is routed to the entry that owns the device that posted it, by the serial it
   carries, or by the address the request came from when the serial names nothing known. Two
   devices on one network both report channel 1, and a single camera entry would otherwise act
   on a neighbour's detections. An alert that matches neither is offered to every entry, so
   firmware that sends no serial keeps working.
4. `hub.resolve_alert` finds the camera. The channel id is used first, then the serial
   number, then the only camera when the device has exactly one.
5. The state is sent on a dispatcher signal unique per entry, channel and detection. Only
   the matching binary sensor listens to it.
6. The same alert is fired on the bus as `hikvision_isapi_event` with the camera name, the
   detection key, the raw device event name, the state and the detection target.
7. If the alert is active, a timer is armed. If the device never sends the matching
   `inactive`, the timer clears the sensor after ten seconds, so a lost packet cannot leave
   a motion sensor on until Home Assistant restarts.

The view is registered once, not per entry, and dispatches to every configured device. That
is why `hass.data[DOMAIN]` maps entry ids to runtimes rather than holding a single runtime.

## Entities

Three bases in `entity.py` keep the platforms short.

- `RootScoped` puts an entity on the device entry itself: storage, relays, holiday mode,
  reboot.
- `CameraScoped` puts an entity on a camera device, nested under the recorder when the entry
  points at a recorder.
- `HikvisionCoordinatorEntity` adds the coordinator subscription for entities that must be
  refreshed by the poll.

Detection sensors are not coordinator entities. They are driven by the dispatcher, so a
motion alert updates the entity in milliseconds without a network round trip.

## Unload and reload

`async_unload_entry` unloads the platforms, removes the runtime from `hass.data`, closes the
HTTP session and, when the last entry is gone, removes the services. Option changes go
through a reload rather than a partial update, because the RTSP port and the alarm host both
affect code that only runs during setup.

## Concurrency and limits

- Parallel discovery calls are capped at four.
- One HTTP session per entry, reused for every request.
- Platforms declare `PARALLEL_UPDATES` where they talk to the device, so Home Assistant does
  not send a burst of requests for a dashboard refresh.
- Services iterate devices sequentially.

## What is deliberately not done here

- No cloud, no account, no telemetry, no external service.
- No third party XML library: `xmlutil.py` uses the standard library parser and a small
  helper layer, so the integration installs without pulling packages into the Home Assistant
  environment.
- No guessing of undocumented endpoints. Everything in
  [ISAPI-ENDPOINTS.md](ISAPI-ENDPOINTS.md) is documented by Hikvision or advertised by the
  device itself through its capabilities or trigger list.
