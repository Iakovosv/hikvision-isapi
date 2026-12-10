# Entities

Every entity this integration creates, when it appears, what its state means and which
attributes it carries. Unique ids are stable; they are what Home Assistant uses to keep an
entity attached to its history when a name changes.

Entity names follow Home Assistant's naming rules: an entity inherits the device name unless
it sets its own name. So `Motion` on the device *Front Door* becomes
`binary_sensor.front_door_motion`.

The name each entity sets comes from `strings.json`, so it is translated: with Home
Assistant in Greek, *Front Door* `Motion` reads *Front Door Κίνηση*. The entity id does not
change when the language does.

## Camera

One camera entity per stream, for stream 1 (main) and stream 2 (sub). Streams 3 and 4 are
read and reported by the codec sensors, but they get no camera entity.

| Property | Value |
| --- | --- |
| Unique id | `<camera serial>_<stream id>`, for example `DS-2CD2346G2-ISU20200102_201` |
| Name | Device name for the main stream, `Sub Stream` or `Third Stream` for the others |
| Supported features | `STREAM` |
| Stream source | `rtsp://user:password@host:554/Streaming/channels/<stream id>` |
| Still image | `GET /ISAPI/Streaming/channels/<stream id>/picture` |

The credentials are URL encoded, so a password with `@` or `:` still produces a valid RTSP
URL. The stream id is the one the device itself reported, not a computed value: on a
recorder, camera 2 stream 1 is `201`.

If the device refuses the snapshot endpoint the entity still plays video; the snapshot is
logged at debug level only.

The entity is available as long as the integration can serve it: a still from the device and a
stream address. Home Assistant's own camera class marks a camera unavailable the moment the
worker decoding its live stream stops, which is a separate and optional piece of machinery, so
this integration does not inherit that state — a card keeps showing the still while the live
view may need the WebRTC card instead.

A still is requested from the smallest stream that still covers the size the card asked for.
A four megapixel main stream answering a 480 pixel card costs the device and the board that
decodes it four times the work for no visible gain, and on a small board that is the
difference between a card that fills and one that stays grey. The main stream is used when
nothing smaller covers the requested size, and the snapshot entity always asks the main
stream because it has no size to work from.

## Image

One snapshot entity per camera that has a stream.

| Property | Value |
| --- | --- |
| Unique id | `<camera serial>_snapshot` |
| Name | `Snapshot` |
| Content type | `image/jpeg` |
| State | Timestamp of the last image |

The entity fetches a fresh JPEG from the device each time Home Assistant asks for one. When
an automation has pinned a file with the `hikvision_isapi.update_snapshot` service, the file
is shown instead. If the pinned file disappears, the entity falls back to the live snapshot
and logs a warning once.

## Binary sensor

One per detection type per camera, as far as the device reports the detection. Alarm inputs
belong to the device itself, so they hang off the recorder's own device entry and carry the
port number in their name.

| Property | Value |
| --- | --- |
| Unique id | `<camera serial>_<detection key>`, or `<camera serial>_<detection key>_<io port>` for alarm inputs |
| Name | The detection label, with the port number for alarm inputs |
| Device class | See the table below |
| State | `on` while the device reports the event, `off` otherwise |
| Polling | No. State comes from pushed alerts |

| Detection key | Label | Device class |
| --- | --- | --- |
| `motion` | Motion | `motion` |
| `tamper` | Video Tampering | `tamper` |
| `video_loss` | Video Loss | `problem` |
| `scene_change` | Scene Change | `tamper` |
| `intrusion` | Intrusion | `motion` |
| `line_crossing` | Line Crossing | `motion` |
| `region_entrance` | Region Entrance | `motion` |
| `region_exiting` | Region Exiting | `motion` |
| `alarm_input` | Alarm Input | `motion` |
| `pir` | PIR | `motion` |
| `thermometry` | Thermometry | `heat` |

A sensor turns on when an alert arrives and turns off when the device reports the end of the
event. If the end never arrives, the sensor is cleared after ten seconds, so a lost packet
cannot leave a motion sensor on until the next restart.

These sensors never poll, and there is no fallback: a Hikvision device does not expose "motion
is happening now" as something that can be read, only as an event it posts. So when the device
has no address to post to — no alert host registered, which happens when Home Assistant has no
URL the device can reach — the sensors are `unavailable` rather than `off`. A `clear` state
means the device was asked and answered nothing; it does not mean the camera saw nothing. The
repair *No address for the device to send alerts to* is the same condition, seen from the
other side.

## Switch

### Detection switch

One per detection type per camera. It reads and writes the enabled flag of that detection on
the device.

| Property | Value |
| --- | --- |
| Unique id | `<camera serial>_<detection key>_enabled` |
| Name | `<label> detection`, with the port number for alarm inputs |
| State | `on` when the device has the detection enabled |
| Polling | Yes, once a minute |

Turning the switch off stops the device from reporting that detection. It does not delete
the entity, and it does not change the detection sensitivity or the drawn regions.

### Relay output switch

One per relay output the recorder reports.

| Property | Value |
| --- | --- |
| Unique id | `<device serial>_output_<port>` |
| Name | The name the device gives the output |
| State | `on` when the port reads `on`, `high` or `active` |

Relays control real hardware. An output wired to a door strike or a siren will act when the
switch is flipped.

### Holiday mode switch

Only on recorders.

| Property | Value |
| --- | --- |
| Unique id | `<device serial>_holiday` |
| Name | `Holiday mode` |

### Push events switch

One per device. It registers this Home Assistant instance as an alert host on the device, or
takes it back out.

| Property | Value |
| --- | --- |
| Unique id | `<device serial>_alert_server` |
| Name | `Push events` |
| State | `on` when the device currently lists this instance among its alert hosts |
| Polling | Yes, once a minute, so a change made elsewhere is noticed |

Turning it off removes the entry from `Event/notification/httpHosts` and stops the device
posting. Detections keep working through the minute poll, only slower. Turning it on needs an
address the device can reach: the internal or external Home Assistant URL, or the *Alert URL*
in the options. Without one the switch refuses and says why, instead of failing silently.

A device that keeps three alert hosts and refuses an empty list keeps the last foreign host
when this one is removed; the switch then shows what the device actually holds. Firmware that
keeps a single host is handled in both directions: the registration replaces the entry the
device holds when a second one is refused, and turning the switch off leaves a `0.0.0.0:80`
placeholder rather than a host list the device will not store.

The camera entities carry the same fact as a read-only `push_events` attribute, so a camera
card can show whether events arrive without a second control that would write the same
document. `hikvision_isapi.push_events` changes it by device id when an entity id does not
suit.

## Button

| Button | Unique id | Purpose |
| --- | --- | --- |
| Reboot | `<device serial>_reboot` | Restart the device |
| Tilt up | `<camera serial>_ptz_up` | Move the camera up one step |
| Tilt down | `<camera serial>_ptz_down` | Move the camera down one step |
| Pan left | `<camera serial>_ptz_left` | Move the camera left one step |
| Pan right | `<camera serial>_ptz_right` | Move the camera right one step |
| Zoom in | `<camera serial>_ptz_zoom_in` | Zoom in one step |
| Zoom out | `<camera serial>_ptz_zoom_out` | Zoom out one step |
| Stop | `<camera serial>_ptz_stop` | Stop a continuous movement |

PTZ buttons only exist for channels the device lists as enabled under `PTZCtrl/channels`, and
each axis comes from that channel: a camera that reports `zoomSupport false` gets pan and tilt
buttons but no zoom. A step is 500 milliseconds at speed 50. For a longer or faster move use the `hikvision_isapi.ptz` service,
which also accepts `duration: 0` for movement that continues until *Stop* is pressed.

Buttons are in the *Configuration* category, so they are hidden from the default dashboard
view and can be shown where they are wanted.

## Sensor

### Recording volume

One per HDD or NAS volume, on recorders only.

| Property | Value |
| --- | --- |
| Unique id | `<device serial>_storage_<volume id>` |
| Name | The volume name, for example `HDD1` or `NAS1` |
| State | The status the device reports, for example `ok`, `unformatted`, `error` |

Attributes: `kind` (`hdd`, `nas`, `dvd`), `capacity_gb`, `free_gb`, `used_percent`,
`address` (the network path for a NAS volume). The three numbers are whole gigabytes and
whole percent on purpose: free space moves with every recording, and a fractional value
would write a new state row to the recorder on every poll. Whole units change only when the
volume crosses a step, which keeps a running recorder from filling the Home Assistant
database with rows that differ in the first decimal.

### Stream codec

One per stream the device reports: main, sub, third and transcoded.

| Property | Value |
| --- | --- |
| Unique id | `<camera serial>_<stream id>_codec` |
| Name | `<stream label> codec`, for example `Main Stream codec` |
| State | The codec, for example `H.264` or `H.265` |

Attributes: `width`, `height`, `frame_rate`, `enabled`. This is the quickest way to see why
a stream looks wrong: a sub stream at 640×360 and 5 frames per second explains a lot.

### PTZ position

One per PTZ camera, **disabled by default**.

| Property | Value |
| --- | --- |
| Unique id | `<camera serial>_ptz_position` |
| Name | `PTZ position` |
| State | The `azimuth` the device reports, in its own units |
| Polling | Once a minute, and only while the sensor is enabled |

Attributes: `elevation`, `zoom`, `unit_note`.

It starts disabled because not every camera reports a position. A `DS-2DE2C400SCG-E` answers
`PTZCtrl/channels/<ch>/status` with zeros whatever the head does, so enabling it there only
buys a sensor that never changes. Enable it where the numbers move; the status endpoint costs
one request per camera per poll, which is why nothing is read until somebody asks.

The numbers are the device's, not degrees: Hikvision commonly reports tenths of a degree,
so `1234` means about 123 degrees. The integration does not convert, because the unit is not
declared anywhere the device can be trusted to mean it.

### Alarm host

Four diagnostic sensors that show what the device was told to call. They only exist when the
integration registered itself as the alarm host.

| Sensor | Unique id suffix | Example state |
| --- | --- | --- |
| Alarm server protocol | `_alarm_host_protocol_type` | `HTTP` |
| Alarm server address | `_alarm_host_address` | `192.168.1.10` |
| Alarm server port | `_alarm_host_port_no` | `8123` |
| Alarm server path | `_alarm_host_path` | `http://homeassistant.local:8123/api/hikvision_isapi/alert` |

If these are empty or point at an old address, the device is not delivering events to this
Home Assistant instance.

## Entity categories

Diagnostic and configuration entities are marked as such, which keeps them out of the way on
a dashboard:

| Category | Entities |
| --- | --- |
| Diagnostic | Stream codec sensors, alarm host sensors |
| Configuration | Reboot button, PTZ buttons |

Detection switches and storage sensors stay regular entities: turning a detection on and
watching a disk are things an automation or a dashboard does.

## Event

One `event` entity per detection, on the camera device. It fires once per alert instead of
staying on, so an automation can react to every occurrence and still read what came with it.

| Property | Value |
| --- | --- |
| Unique id | `<camera serial>_<kind>_event` |
| Name | `Motion event`, `Intrusion event`, and so on |
| Event types | `detected`, `cleared` |
| Attributes | `device_event`, `target`, `state` |

```yaml
trigger:
  - platform: state
    entity_id: event.driveway_motion_event
    attribute: event_type
action:
  - service: notify.mobile_app
    data:
      message: "{{ trigger.to_state.attributes.device_event }} at {{ trigger.to_state.last_changed }}"
```

These entities are disabled by default: the binary sensors already cover the common case, and
an event entity that is not used only adds rows to the database.

## Disabled by default

The event entities are the only entities disabled by default. Every other entity the device
reports is created and enabled, so nothing is silently missing. If a device reports dozens of
detections that are not used, they can be disabled individually from the entity settings.
