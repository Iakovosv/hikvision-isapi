# Hikvision ISAPI for Home Assistant

A Home Assistant custom integration for Hikvision recorders (NVR, DVR) and IP cameras. It
talks to the device over the ISAPI HTTP interface, receives the event notifications the
device pushes, and turns them into cameras, detection sensors, switches, buttons and
diagnostic sensors.

This is an independent implementation. It was written from the ISAPI protocol and the Home
Assistant developer documentation. It is not a fork of any other Hikvision integration, and
no code was copied into it.

| Document | What it explains |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the integration is built, from connection to entity |
| [docs/ENTITIES.md](docs/ENTITIES.md) | Every entity, when it appears, what its state means |
| [docs/SERVICES.md](docs/SERVICES.md) | Every service and every field |
| [docs/EVENTS.md](docs/EVENTS.md) | Detection types and the event fired on the bus |
| [docs/ISAPI-ENDPOINTS.md](docs/ISAPI-ENDPOINTS.md) | Every device endpoint that is used, and why |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | Which devices work and what each feature needs |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | What to do when something does not work |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Running the tests, adding a device or an event |

## Features

- **Cameras** — live RTSP view and JPEG snapshots, main and sub stream, one entity per
  stream.
- **Detection sensors** — motion, video tampering, video loss, scene change, intrusion,
  line crossing, region entrance, region exiting, alarm inputs, PIR and thermometry, as
  far as the device reports them.
- **Detection switches** — enable or disable any of those detections from Home Assistant.
- **Push events** — the device posts its alerts to Home Assistant, so sensors change within
  a fraction of a second instead of waiting for the next poll. Each alert is also fired on
  the event bus, and every detection is available as a device trigger in automations.
- **Event entities** — one per detection, disabled by default, for automations that want the
  occurrence with its details rather than a state.
- **Recorder extras** — relay outputs, holiday mode, and the health of every HDD and NAS
  volume.
- **Diagnostics** — codec, resolution and frame rate of every stream, and the alarm host
  the device was given.
- **PTZ** — buttons for pan, tilt, zoom and stop, plus a service with speed and duration.
- **Maintenance** — reboot the device, and send a hand written ISAPI request when you need
  to look at something the integration does not expose.
- **Change the connection** — update the address or the account without deleting the entry,
  so entity ids and automations survive a new IP address.
- **Tells you when it is not working** — if the device refuses the alert server, or if Home
  Assistant has no URL to receive alerts on, the problem appears in *Settings → Repairs*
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

### HACS

1. HACS → three dot menu → *Custom repositories*.
2. Add `https://github.com/Iakovosv/hikvision-isapi` with category *Integration*.
3. Install **Hikvision ISAPI** and restart Home Assistant.

### Manual

Copy the folder `custom_components/hikvision_isapi` into the `custom_components` folder of
your Home Assistant configuration and restart.

## Configuration

**Settings → Devices & Services → Add integration → Hikvision ISAPI**

| Field | Meaning |
| --- | --- |
| Host or IP address | Address of the recorder or camera, with or without `http://` |
| Username, password | Account that may use ISAPI |
| Verify the TLS certificate | Turn off only for a device with a self-signed certificate |
| RTSP port | Port for live view, usually 554 |
| Register Home Assistant as the alert server | Let the integration configure the device so it pushes events |
| Alert URL | Optional. The address the device should call. Empty means the Home Assistant internal or external URL |

After the first setup, **Configure** on the integration entry opens the same options: RTSP
port, alert server, alert URL.

### Push events need a reachable Home Assistant

The device is told to call `http://<your-home-assistant>:8123/api/hikvision_isapi/alert`.
Set an internal or external URL in **Settings → System → Network**, or fill in *Alert URL*.
The integration adds its entry to the device alarm hosts, keeping at most the three hosts a
Hikvision device accepts; when all three are taken, the last entry in the list is replaced.

If the device cannot reach Home Assistant, everything except the push events still works.
The detection sensors stay off, while the detection switches still read and change the
device configuration.

### One entry per device

Do not add a recorder twice, and do not add a camera separately when the recorder that owns
it is already configured. Both entries would compete for the alarm host setting.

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
| `hikvision_isapi.ptz` | Move a PTZ camera, with direction, speed and duration |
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

## Troubleshooting

| Symptom | First thing to check |
| --- | --- |
| No push events | Home Assistant URL, alarm host list on the device, *remote* permission |
| 401 on every request | Wrong password, or the account is locked after failed logins |
| 403 on one endpoint | The account lacks the permission for that call |
| No snapshot | Stream channel number, or a camera that does not serve JPEG |
| No detection sensors | The device reports no event triggers, see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) |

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

## Disclaimer

Not affiliated with, endorsed by, or supported by Hikvision. Hikvision and the product names
are trademarks of their owners. The integration can reboot a device, move a PTZ camera and
switch relays, so try it on a test system first. The software comes with no warranty.
