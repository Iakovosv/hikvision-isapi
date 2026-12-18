# Hikvision ISAPI for Home Assistant

A Home Assistant custom integration for Hikvision recorders (NVR, DVR) and IP cameras. It
talks to the device over the ISAPI HTTP interface, receives the event notifications the
device pushes, and turns them into cameras, detection sensors, switches, buttons and
diagnostic sensors.

This is an independent implementation. It was written from the ISAPI protocol and the Home
Assistant developer documentation. It is not a fork of any other Hikvision integration, and
no code was copied into it.

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Iakovosv&repository=hikvision-isapi&category=integration)

| Document | What it explains |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the integration is built, from connection to entity |
| [docs/ENTITIES.md](docs/ENTITIES.md) | Every entity, when it appears, what its state means |
| [docs/SERVICES.md](docs/SERVICES.md) | Every service and every field |
| [docs/EVENTS.md](docs/EVENTS.md) | Detection types and the event fired on the bus |
| [docs/ISAPI-ENDPOINTS.md](docs/ISAPI-ENDPOINTS.md) | Every device endpoint that is used, and why |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | Which devices work and what each feature needs |
| [docs/MIGRATION.md](docs/MIGRATION.md) | Moving here from another Hikvision integration |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | What to do when something does not work |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Running the tests, adding a device or an event |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What is planned next, and what is deliberately out of scope |

## Where this stands

Current version **0.6.17** — a detection switch writes back the document the device gave us,
namespace and all, so firmware that answers in `isapi.org` rather than `hikvision.com` accepts
it; an empty channel is no longer a camera with dozens of entities
that can never have a value, and a camera is no longer offered for adding again on every
restart; a Digest challenge a device cannot legally be echoed back stops nothing any more, so
a camera whose card was frozen shows the room again; a realm that is not UTF-8 no longer takes
every entity down with it; a camera no longer goes unavailable because the worker decoding its
live stream stopped; stills come from the smallest stream that covers the size a card asks
for; and an alert is routed by the serial it carries so a camera cannot report a neighbour's
detections.
Diagnostics record the last alert that arrived and every alert host the device holds, so
"nothing happened" can be told apart from "nothing arrived". Three
documents answer "what changed, what is left, and on which hardware":

| Question | Document |
| --- | --- |
| What changed in each release | [CHANGELOG.md](CHANGELOG.md) |
| What is missing, planned or deliberately out of scope | [docs/ROADMAP.md](docs/ROADMAP.md) |
| Which devices were checked and what each one taught the integration | [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) |

Features are tried on hardware, not only against recorded answers. The PTZ work — the
direction buttons, the `ptz` service with speed and duration, and `ptz_preset` — was confirmed
on a **DS-2DE2C400SCG-E** PTZ dome running firmware V5.7.25: a momentary move with speed 50 and
a duration of 800 ms turned the head. The same camera reported no zoom and answered its status
endpoint with zeros, which is why the position sensor ships disabled.

Nothing here blocks normal use. What is left is on the roadmap: a PTZ position sensor that
works on models which report one, a select entity for presets, and recording state per channel.

## Screenshots

![A dashboard with a camera, its streams and detections, the recorder diagnostics and the PTZ buttons](docs/screenshots/dashboard.png)

![The device page of a recorder, with the Push events switch, the alert host it registers and its cameras](docs/screenshots/device.png)

![The device page of a PTZ camera, with its buttons and sensors](docs/screenshots/camera.png)

## Features

- **Cameras** — live RTSP view and JPEG snapshots, main and sub stream, one entity per
  stream.
- **Detection sensors** — motion, video tampering, video loss, scene change, intrusion,
  line crossing, region entrance, region exiting, alarm inputs, PIR and thermometry, as
  far as the device reports them.
- **Detection switches** — enable or disable any of those detections from Home Assistant.
- **Push events** — the device posts its alerts to Home Assistant, so sensors change within
  a fraction of a second instead of waiting for the next poll. Each alert is also fired on
  the event bus, and every detection is available as a device trigger in automations. A
  switch per device turns the registration on and off, and its state is what the device
  really holds, not what was asked for.
- **Event entities** — one per detection, disabled by default, for automations that want the
  occurrence with its details rather than a state.
- **Recorder extras** — relay outputs, holiday mode, and the health of every HDD and NAS
  volume.
- **Diagnostics** — codec, resolution and frame rate of every stream, the alarm host the
  device was given, and a PTZ position sensor that starts disabled because not every camera
  reports one.
- **PTZ** — buttons for pan, tilt, zoom and stop, a service with speed and duration, and a
  `ptz_preset` service that sends a camera to a position the device already stores. Only the
  axes a channel reports get buttons.
- **Maintenance** — reboot the device, and send a hand written ISAPI request when you need
  to look at something the integration does not expose.
- **Change the connection** — update the address or the account without deleting the entry,
  so entity ids and automations survive a new IP address.
- **Tells you when it is not working** — if the device refuses the alert server, if Home
  Assistant has no URL to receive alerts on, or if the address it announces is one a device
  cannot reach (a `.local` name it did not get from you, or loopback), the problem appears in
  *Settings → Repairs* with the reason. A device that keeps one alert slot and already holds
  an entry belonging to another tool is never overwritten silently: the repair names that
  entry and asks first
  instead of only in the log.
- **Leaves no trace on the device** — removing or reloading the entry takes the alert host
  back out of the device, so it never posts to an address that no longer listens.
- **Translations** — English and Greek, including entity names.

## Requirements

- Home Assistant 2025.8 or newer (tested against 2026.2).
- A Hikvision device that answers on `/ISAPI/System/deviceInfo` (ISAPI 2.0).
- An account that is allowed to use the ISAPI interface. For the detection switches and the
  alarm server the account needs the *remote* permissions for configuration and
  notifications.
- No extra Python packages. The integration uses the HTTP client that Home Assistant already
  ships with.

## Installation

Home Assistant 2026.11 replaced HACS with the built-in Marketplace. Both paths are below; the
repository carries a `hacs.json`, so it works the same way in either.

### Marketplace, Home Assistant 2026.11 and newer

1. **Settings → Marketplace → Add from link**. A GitHub connection is needed for custom
   repositories; the Marketplace walks you through it.
2. Paste `https://github.com/Iakovosv/hikvision-isapi`.
3. Install **Hikvision ISAPI**. The setup flow opens straight away, no restart needed.

### HACS, Home Assistant 2026.10 and older

1. HACS → three dot menu → *Custom repositories*.
2. Add `https://github.com/Iakovosv/hikvision-isapi` with category *Integration*.
3. Install **Hikvision ISAPI** and restart Home Assistant.

### Manual

Copy the folder `custom_components/hikvision_isapi` into the `custom_components` folder of
your Home Assistant configuration and restart.

The icon next to the integration comes from the `brand` folder inside the integration. Home
Assistant 2026.3 and newer use it. Older versions read icons from the Home Assistant brands
CDN, which only knows integrations that ship with core, so they show a placeholder instead.

## Discovery

Home Assistant offers the integration by itself when a device with a Hikvision network card
asks your DHCP server for an address. This needs the DHCP integration to see the leases,
which is the normal case when the recorder and Home Assistant share a network. The device
shows up in *Settings → Devices & Services → Discovered* with its address already filled in;
you only add the account.

A device with a fixed address, or a network where Home Assistant cannot read the leases, is
added by hand from *Add integration* and the address typed in.

Each Hikvision device answers for itself, so a house with a recorder and four cameras can
show five discoveries at once. Approving the recorder is normally enough: the cameras it owns
appear under it as channels.

## Configuration

**Settings → Devices & Services → Add integration → Hikvision ISAPI**

| Field | Meaning |
| --- | --- |
| Device address | The address of the recorder or camera itself, with or without `http://`. It is not the address of Home Assistant. |
| Username, password | Account that may use ISAPI |
| Verify the TLS certificate | Turn off only for a device with a self-signed certificate |
| RTSP port | Port for live view, usually 554 |
| Register Home Assistant as the alert server | Let the integration configure the device so it pushes events. The **Push events** switch on the device does the same later, without opening this form |
| Alert URL | Optional. The full address the device should call, port included: `http://192.168.1.10:8123`. Empty means the Home Assistant internal or external URL |

After the first setup, **Configure** on the integration entry opens the same options: RTSP
port, alert server, alert URL. The alert server choice also has a switch on the device page,
which reads its state from the device and can be used from an automation.

### Push events need a reachable Home Assistant

The device is told to call `http://<your-home-assistant>:8123/api/hikvision_isapi/alert`.
Set an internal or external URL in **Settings → System → Network**, or fill in *Alert URL*.
The integration adds its entry to the device alarm hosts, keeping at most the three hosts a
Hikvision device accepts; when all three are taken, the last entry in the list is replaced.
Some firmware keeps a single host and refuses a second one outright: there the entry the
device already holds is replaced instead, and turning **Push events** off leaves a
`0.0.0.0:80` placeholder, because the same firmware refuses an empty list.

If the device cannot reach Home Assistant, everything except the push events still works.
The detection sensors stay off, while the detection switches still read and change the
device configuration.

### One entry per device

Do not add a recorder twice, and do not add a camera separately when the recorder that owns
it is already configured. Both entries would compete for the alarm host setting.

## Usage

### On a dashboard

A camera entity shows its last snapshot and opens the live view when you click it. The
detection sensors turn on while the device reports the detection, and the switches next to
them turn the detection on and off on the device itself.

```yaml
type: vertical-stack
cards:
  - type: picture-entity
    entity: camera.front_door
    camera_view: auto
    aspect_ratio: "16:9"
  - type: entities
    title: Detections
    state_color: true
    entities:
      - binary_sensor.front_door_motion
      - binary_sensor.front_door_line_crossing
      - switch.front_door_motion_detection
```

### Turning push events on and off

One switch per device, named **Push events**, on the device page: Settings → Devices &
Services → Hikvision ISAPI → the recorder or camera → the entity list. It is on when the
device lists this Home Assistant among its alert hosts.

The same fact appears as a `push_events` attribute on the camera entity, so a camera card can
show it. Changing it is either the switch, or the service when you would rather address the
device than an entity id:

```yaml
action:
  - service: hikvision_isapi.push_events
    target:
      device_id: 3f2c1a9e4b5d6c7e8f90a1b2c3d4e5f6
    data:
      enabled: false
```

To reach the switch in one click, put it on a dashboard:

```yaml
type: tile
entity: switch.dvr_push_events
name: Push events
icon: mdi:bell-ring-outline
```

Turning it off keeps the detection entities working through the minute poll; only the instant
push stops.

### In an automation

Every detection is also a device trigger, so an automation does not have to watch an entity
id that may change. In the automation editor choose the camera as the device and the
detection as the trigger:

```yaml
automation:
  - alias: Front door motion
    triggers:
      - trigger: device
        domain: hikvision_isapi
        device_id: 3f2c1a9e4b5d6c7e8f90a1b2c3d4e5f6
        type: motion_detected
    actions:
      - action: notify.mobile_app_phone
        data:
          message: Motion at the front door
```

The event entity of the same detection carries the details of the alert (the channel, the
time, the serial) for automations that need more than "it happened".

### Moving the camera

The PTZ buttons move one step per press. The service keeps the camera moving for as long as
you say, at the speed you choose:

```yaml
action: hikvision_isapi.ptz
data:
  device_id: 3f2c1a9e4b5d6c7e8f90a1b2c3d4e5f6
  direction: right
  speed: 40
  duration: 2
```

### When something is wrong

*Settings → Repairs* collects what the integration cannot fix alone: a Home Assistant without
an address the device can reach, and a device that refuses the alert host. The diagnostic
sensors on the recorder show the alarm host the device was given, so you can check that it is
the address you expect.

## Entities

| Platform | Entities |
| --- | --- |
| `camera` | One per stream (main, sub, third) |
| `image` | One snapshot entity per camera |
| `binary_sensor` | One per detection type per camera |
| `switch` | One per detection type, one per relay output, one holiday mode switch |
| `button` | Reboot, and pan / tilt / zoom / stop per PTZ camera |
| `sensor` | One per recording volume, one per stream codec, four for the alarm host when it was registered |

Names, unique ids, state values and attributes are listed in
[docs/ENTITIES.md](docs/ENTITIES.md).

## Services

| Service | Purpose |
| --- | --- |
| `hikvision_isapi.reboot` | Restart the device |
| `hikvision_isapi.push_events` | Turn the alert host registration on or off |
| `hikvision_isapi.ptz` | Move a PTZ camera, with direction, speed and duration |
| `hikvision_isapi.ptz_preset` | Send a PTZ camera to a preset the device stores |
| `hikvision_isapi.isapi_request` | Send a hand written ISAPI request and return the answer |
| `hikvision_isapi.update_snapshot` | Show a snapshot file that an automation saved |

```yaml
action:
  - service: hikvision_isapi.ptz
    target:
      device_id: 3f2c9a1e5b0d4c7f8a6e2d1c0b9a8f7e
    data:
      direction: left
      speed: 60
      duration: 400
```

Full field lists and examples: [docs/SERVICES.md](docs/SERVICES.md).

## Events

Every alert the device pushes is fired on the bus as `hikvision_isapi_event`:

```yaml
trigger:
  - platform: event
    event_type: hikvision_isapi_event
    event_data:
      event: motion
      camera: Front Door
action:
  - service: notify.mobile_app_phone
    data:
      message: "Motion at {{ trigger.event.data.camera }}"
```

Event data: `entry_id`, `camera`, `channel`, `event`, `device_event`, `state`, `target`,
`source`. Details in [docs/EVENTS.md](docs/EVENTS.md).

## Blueprint

`blueprints/automation/hikvision_isapi/snapshot_on_detection.yaml` saves a picture when a
detection fires and shows it in the snapshot image entity. Copy it to
`config/blueprints/automation/hikvision_isapi/` and import it from the automation editor.

## How it works

On setup the integration reads the device description, the camera list, the streams, the
PTZ channels, the event triggers, the storage and the relay outputs. It then registers a
callback URL on the device and waits. Slow changing state is polled once a minute; detection
state arrives by push. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) describes the flow in
detail.

## Network and privacy

The integration only talks to the device on your local network, over HTTP or HTTPS, with the
credentials you entered. Nothing is sent anywhere else and no telemetry is collected. The
callback endpoint accepts unauthenticated POSTs because Hikvision devices cannot sign them;
it only reads the event fields and ignores everything else.

## Languages

The interface is available in English, Greek, Russian, German, French, Spanish and Italian.
Home Assistant picks the language set in your profile, and entity names, the setup dialog,
the options, the services and the repairs follow it.

Translations live in `custom_components/hikvision_isapi/translations/`. A test checks that
every file carries the same strings and the same placeholders as English, so a new string
cannot be added in one language and forgotten in the others.

## Disk writes

Home Assistant on a Raspberry Pi usually runs from an SD card, so the integration is built to
write as little as possible. Detections arrive by push and are stored only when their state
changes, and the recording volume sensor publishes whole gigabytes and whole percent, so a
recorder that writes all day does not make the entity look different on every poll.

What the recorder stores is mostly outside the integration, and a few settings go further
than any code change. This is an example, not a requirement: adjust the patterns to the
entity ids in your installation.

```yaml
recorder:
  commit_interval: 30          # batch writes instead of one per second
  purge_keep_days: 10
  exclude:
    entity_globs:
      - sensor.*_codec         # stream codec, set once at setup
      - sensor.*_alarm_*       # alarm host details, diagnostic
      - sensor.*_ptz_position  # disabled by default anyway
```

Moving the database off the card is the single largest improvement: a USB SSD, or MariaDB on
another machine, ends the problem rather than reducing it. Backups matter too — a full backup
every night writes more to the card than a year of this integration.

## Troubleshooting

| Symptom | First thing to check |
| --- | --- |
| No push events | Home Assistant URL, alarm host list on the device, *remote* permission |
| 401 on every request | Wrong password, or the account is locked after failed logins |
| 403 on one endpoint | The account lacks the permission for that call |
| No snapshot | Stream channel number, or a camera that does not serve JPEG |
| No detection sensors | The device reports no event triggers, see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |

## Reporting a problem

[Open an issue](https://github.com/Iakovosv/hikvision-isapi/issues/new/choose). The template
asks for the four things that make a report solvable in one round instead of six:

- the model and firmware from `System/deviceInfo`
- what you expected and what happened instead
- the path that fails and what the device answered: `hikvision_isapi.isapi_request`, or
  *Download diagnostics* on the device page
- the log lines, from Settings → System → Logs, filtered on `hikvision_isapi`

A report about a device that works is just as useful: that is how
[docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) grows. Remove passwords from anything you paste.

## License

PolyForm Strict License 1.0.0, see [LICENSE](LICENSE).

In short: you may install and use this integration for private, non commercial purposes.
You may not redistribute it, publish modified copies, or use it commercially. Commercial use
requires a separate written licence from the copyright holder.

Two things follow from how GitHub works, and it is fair to say them plainly.

- GitHub's terms allow other users to view and fork public repositories, and this license
  does not change that. The license controls what may be done with the code, not what
  GitHub's own terms permit on the platform.
- The HACS default store only accepts OSI approved licenses, so this integration will not be
  listed there. Installing it as a custom repository works normally.

The license also means code contributions cannot be merged as they are: the same terms that
stop a copy being published stop a patch being published inside this repository. Bug reports,
diagnostics and the ISAPI answers of a device that misbehaves are welcome and are the most
useful thing anyone can send.

## Disclaimer

Not affiliated with, endorsed by, or supported by Hikvision. Hikvision and the product names
are trademarks of their owners. The integration can reboot a device, move a PTZ camera and
switch relays, so try it on a test system first. The software comes with no warranty.
