# Services

All services belong to the domain `hikvision_isapi`. Three of them take a device target, one
takes an image entity target.

## `hikvision_isapi.reboot`

Restarts the device. The device drops every connection for a minute or two; Home Assistant
marks the entities unavailable and recovers on its own.

| Field | Required | Meaning |
| --- | --- | --- |
| `device_id` | No | Device or camera to reboot. Empty means every configured device |

```yaml
action:
  - service: hikvision_isapi.reboot
    target:
      device_id: 3f2c9a1e5b0d4c7f8a6e2d1c0b9a8f7e
```

The account needs the *Remote: Shutdown/Reboot* permission.

## `hikvision_isapi.push_events`

Turns the alert host registration on or off, addressed by device rather than by entity.

| Field | Required | Default | Meaning |
| --- | --- | --- | --- |
| `device_id` | No | every device | Recorder or camera |
| `enabled` | Yes | | `true` to receive events here, `false` to stop |

```yaml
action:
  - service: hikvision_isapi.push_events
    target:
      device_id: 3f2c9a1e5b0d4c7f8a6e2d1c0b9a8f7e
    data:
      enabled: false
```

It does what the *Push events* switch does, including the reload: the choice lands in the
options, so it survives a restart. Enabling without an address the device can reach fails with
the reason, exactly like the switch.

## `hikvision_isapi.ptz`

Moves the PTZ cameras of the targeted device.

| Field | Required | Default | Meaning |
| --- | --- | --- | --- |
| `device_id` | No | every device | Device or camera to move |
| `direction` | Yes | | `up`, `down`, `left`, `right`, `zoom_in`, `zoom_out` or `stop` |
| `speed` | No | `50` | Speed from 1 to 100 |
| `duration` | No | `500` | Milliseconds. `0` moves until a `stop` call |

```yaml
action:
  - service: hikvision_isapi.ptz
    target:
      device_id: 3f2c9a1e5b0d4c7f8a6e2d1c0b9a8f7e
    data:
      direction: right
      speed: 70
      duration: 1200
```

Behaviour:

- A duration above zero uses the momentary endpoint: the camera moves for that long and
  stops by itself.
- A duration of zero uses the continuous endpoint: the camera keeps moving until a call with
  `direction: stop` arrives.
- `direction: stop` sends zero speeds, which halts any movement.
- Only cameras the device lists under `PTZCtrl/channels` are moved. Cameras without PTZ are
  skipped silently, so a call targeted at a whole recorder is safe.

The speed is applied to every axis of the movement, so `left` at speed 80 sends `pan: -80`.

## `hikvision_isapi.ptz_preset`

Sends a PTZ camera to a position the device already stores.

| Field | Required | Default | Meaning |
| --- | --- | --- | --- |
| `device_id` | No | every device | Device or camera to move |
| `preset` | Yes | | Preset number on the device, 1 to 300 |
| `channel` | No | every PTZ camera | Only this camera channel |

```yaml
action:
  - service: hikvision_isapi.ptz_preset
    target:
      device_id: 3f2c9a1e5b0d4c7f8a6e2d1c0b9a8f7e
    data:
      preset: 3
      channel: 2
```

Behaviour:

- The preset has to exist on the device; the integration does not store positions of its
  own. Presets are created in the device web interface or on its own controls.
- Without `channel`, every PTZ camera of the target goes to that number. Cameras whose
  channel has no preset simply do nothing, so a recorder-wide call is safe but noisy in the
  log.
- To see which presets exist, read them from the device:
  `hikvision_isapi.isapi_request` with `GET PTZCtrl/channels/2/presets`.

## `hikvision_isapi.isapi_request`

Sends a hand written request to the device and returns the answer. This is the escape hatch
for anything the integration does not expose: read a schedule, dump a capability document,
change a setting that has no entity.

| Field | Required | Default | Meaning |
| --- | --- | --- | --- |
| `device_id` | Yes | | The device to talk to |
| `method` | Yes | `GET` | `GET`, `POST` or `PUT` |
| `path` | Yes | | Path such as `/ISAPI/System/deviceInfo` |
| `payload` | No | | XML body for `POST` and `PUT` |

```yaml
action:
  - service: hikvision_isapi.isapi_request
    target:
      device_id: 3f2c9a1e5b0d4c7f8a6e2d1c0b9a8f7e
    data:
      method: GET
      path: /ISAPI/Streaming/channels
    response_variable: answer
```

The response is a dictionary keyed by config entry id, so a call that reaches two devices
returns two answers:

```jinja
{{ answer.response[<entry_id>] }}
```

The path may be written with or without `/ISAPI/`, and may be a full URL. The request uses
the same credentials and the same authentication negotiation as the rest of the integration.

`PUT` and `POST` change the device. There is no undo, no schema check and no dry run. If a
document comes back wrong, the device is the one that rejects it, usually with a sub status
such as `Invalid XML Content`. Test with `GET` first, then copy the document you read, change
one field, and write it back.

## `hikvision_isapi.update_snapshot`

Pins a file to a snapshot image entity. It is an entity service: the target is an `image`
entity of this integration.

| Field | Required | Meaning |
| --- | --- | --- |
| `filename` | Yes | Full path of the file to display. Templates are allowed |

```yaml
action:
  - service: camera.snapshot
    target:
      entity_id: camera.front_door
    data:
      filename: "/media/hikvision/front_door.jpg"
  - service: hikvision_isapi.update_snapshot
    target:
      entity_id: image.front_door_snapshot
    data:
      filename: "/media/hikvision/front_door.jpg"
```

The file is read when Home Assistant asks the image entity for its content, so an automation
can overwrite the file and the entity shows the new picture after the next
`update_snapshot` call. If the file cannot be read, the entity falls back to a live snapshot
and logs a warning.

The blueprint in `blueprints/automation/hikvision_isapi/snapshot_on_detection.yaml` does
exactly this, with a timestamped filename.

## Notes on targets

- `device_id` accepts a recorder or a camera device. A camera target resolves to the config
  entry that owns the camera.
- An empty `device_id` on `reboot` and `ptz` applies the call to every configured device.
  `isapi_request` requires a target, because sending a write to every device at once is a
  mistake waiting to happen.
- Service failures are logged and, for entity actions, raised as errors in the UI. A device
  that is offline does not abort a call that also targets a device that is online.
