# Events

Two things carry detection state: the binary sensor entities and the
`hikvision_isapi_event` event on the Home Assistant bus. Both come from the same alert the
device pushes to `/api/hikvision_isapi/alert`.

## What the device sends

A Hikvision device posts an XML document, roughly like this:

```xml
<EventNotificationAlert version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <ipAddress>192.168.1.64</ipAddress>
  <portNo>80</portNo>
  <protocol>HTTP</protocol>
  <macAddress>c0:56:e3:aa:bb:cc</macAddress>
  <channelID>2</channelID>
  <dateTime>2026-01-14T21:03:11+02:00</dateTime>
  <activePostCount>1</activePostCount>
  <eventType>VMD</eventType>
  <eventState>active</eventState>
  <eventDescription>Motion alarm</eventDescription>
  <DetectionRegionList>
    <DetectionRegionEntry>
      <regionID>1</regionID>
      <detectionTarget>human</detectionTarget>
    </DetectionRegionEntry>
  </DetectionRegionList>
</EventNotificationAlert>
```

The integration reads only these fields:

| Field | Used for |
| --- | --- |
| `eventType` | Which detection fired. Falls back to `DurationList.Duration.relationEvent` when the device sends a duration document |
| `eventState` | `active` turns the sensor on, anything else turns it off |
| `channelID`, `dynChannelID` | Which camera |
| `inputIOPortID`, `dynInputIOPortID` | Which alarm input |
| `Extensions.serialNumber`, `serialNumber` | Which device, when the channel is not enough |
| `macAddress` | Fallback identification |
| `DetectionRegionList...detectionTarget`, `targetType` | Passed on as `target`, for example `human` or `vehicle` |

Everything else in the document is ignored. A body that is not an
`EventNotificationAlert` is dropped without an error.

## Detection types

The device names events differently across firmware versions. Each detection kind below
lists the spellings that are recognised.

| Key | Label | Device event names | Family |
| --- | --- | --- | --- |
| `motion` | Motion | `VMD`, `motiondetection`, `vmdhumanvehicle` | basic |
| `tamper` | Video Tampering | `tamperdetection`, `shelteralarm` | basic |
| `video_loss` | Video Loss | `videoloss` | basic |
| `scene_change` | Scene Change | `scenechangedetection` | smart |
| `intrusion` | Intrusion | `fielddetection` | smart |
| `line_crossing` | Line Crossing | `linedetection` | smart |
| `region_entrance` | Region Entrance | `regionentrance` | smart |
| `region_exiting` | Region Exiting | `regionexiting` | smart |
| `alarm_input` | Alarm Input | `io` | io |
| `pir` | PIR | `pir` | pir |
| `thermometry` | Thermometry | `thermometry` | thermal |

Matching is case insensitive. When a name carries a suffix, for example
`fielddetection-2`, the part before the dash is used.

Only detections the device reports in `Event/triggers` become entities. A camera with no
line crossing configured produces no line crossing sensor.

## The bus event

```yaml
trigger:
  - platform: event
    event_type: hikvision_isapi_event
```

| Field | Example | Meaning |
| --- | --- | --- |
| `entry_id` | `01J...` | Config entry the device belongs to |
| `camera` | `Front Door` | Camera name |
| `channel` | `2` | Channel number |
| `event` | `motion` | Detection key from the table above |
| `device_event` | `VMD` | The raw name the device used |
| `state` | `active` | State the device reported |
| `target` | `human` | Detection target, when the device sends one |
| `port` | `1` | Alarm input port, `0` for every other detection |
| `source` | `192.168.1.64` | Address the notification came from |

Alarm input notifications carry no channel. They are reported with `camera` set to the
device name and `channel` set to `0`, and the port tells the inputs apart.

Filter on `event` and `camera`:

```yaml
trigger:
  - platform: event
    event_type: hikvision_isapi_event
    event_data:
      event: line_crossing
      camera: Driveway
action:
  - service: light.turn_on
    target:
      entity_id: light.porch
```

## Device triggers

Every detection a camera reports is also a device trigger, so an automation can start on the
detection without naming an entity:

```yaml
trigger:
  - platform: device
    domain: hikvision_isapi
    device_id: 8f2c...
    type: motion_detected
```

The trigger types are the detection keys from the table above with `_detected` appended:
`motion_detected`, `line_crossing_detected`, `intrusion_detected`, and so on. Alarm inputs are
left out: a trigger type carries no port, and every input of one device shares the same type,
so a trigger could not say which one fired. Watch their sensors instead, which is what the
device trigger does under the hood:

```yaml
trigger:
  - platform: state
    entity_id: binary_sensor.recorder_alarm_input_1
    to: "on"
```

## Sensor behaviour

A sensor turns on when an active alert arrives. It turns off in one of two ways:

1. The device sends the matching `inactive` alert, which most firmware does for motion.
2. Ten seconds pass without one, and the integration clears the sensor itself.

The second case exists because some firmware never sends the end of an event, and some
network setups drop the packet. Without the timer, a motion sensor would stay on until Home
Assistant restarted.

Consequence worth knowing: a detection that legitimately stays active for minutes, such as a
tamper alarm, will still flip to off after ten seconds if the device does not repeat it. Use
the bus event or the device's own alarm output when a long lived state matters.

## Why push and not polling

Polling every detection state would mean one request per camera per detection every minute,
on a device that already has limited CPU. A recorder with twelve cameras and three detections
is 36 requests a minute just to learn that nothing happened. The device already knows when
something happens; the alert path is the shortest route from the sensor to Home Assistant.

The cost is that push needs the device to reach Home Assistant. When it cannot, the detection
sensors stay off while everything else keeps working, and the detection switches still show
and change the device configuration.
