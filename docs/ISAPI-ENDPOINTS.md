# ISAPI endpoints used

Every request this integration makes, with the reason it is made. Paths are relative to
`http://<host>/ISAPI/`. All bodies are XML with the namespace
`http://www.hikvision.com/ver20/XMLSchema`.

This list is the complete surface. If a call is not here, the integration does not make it.

## Reading

| Method | Path | When | Used for |
| --- | --- | --- | --- |
| GET | `System/deviceInfo` | Setup, config flow | Serial, name, model, firmware, MAC, device type |
| GET | `System/capabilities` | Setup | Detecting proxy support; optional, failure ignored |
| GET | `ContentMgmt/InputProxy/channels` | Setup | Cameras a recorder manages |
| GET | `System/Video/inputs/channels` | Setup | Analog channels of a DVR or hybrid recorder |
| GET | `Streaming/channels` | Setup | Stream ids, codec, resolution, frame rate |
| GET | `Streaming/channels/<channel>0<index>` | Setup | One stream, for a channel the list left out |
| GET | `PTZCtrl/channels` | Setup | Which channels can pan, tilt and zoom |
| GET | `Event/triggers` | Setup | Which detections exist and on which channel |
| GET | `Event/channels/capabilities` | Setup | Detections the trigger list did not cover |
| GET | `Event/triggers/<prefix>-<channel>` | Setup | One trigger document, when the list is incomplete |
| GET | `ContentMgmt/Storage` | Setup, poll | HDD and NAS volumes, status, free space |
| GET | `System/IO/outputs` | Setup, poll | Relay ports and their state |
| GET | `System/IO/outputs/<port>/status` | Setup, poll | State of one relay, when the list is refused |
| GET | `System/Holidays` | Setup, poll | Holiday schedule flag |
| GET | `Event/notification/httpHosts` | Setup | Alarm hosts already configured on the device |
| GET | `<detection url>` | Setup, poll | Enabled flag of each detection |
| GET | `Streaming/channels/<id>/picture` | Snapshot | JPEG still of a stream |
| GET | `ContentMgmt/StreamingProxy/channels/<id>/picture` | Snapshot | JPEG of a camera behind a recorder |

The snapshot call is tried on the direct path first and on the proxy path second. A response
that starts with `<?xml` is an error document, not a picture, and is rejected.

## Writing

| Method | Path | Body | Used for |
| --- | --- | --- | --- |
| PUT | `<detection url>` | The detection document with `enabled` changed | Detection switches |
| PUT | `System/IO/outputs/<port>/trigger` | `<IOPortData><outputState>high\|low</outputState></IOPortData>` | Relay switches |
| PUT | `System/Holidays` | The document read first, with `enabled` changed | Holiday switch |
| PUT | `Event/notification/httpHosts` | The full host list | Registering the callback URL |
| PUT | `System/reboot` | `<Reboot><mode>full</mode></Reboot>` | Reboot button and service |
| PUT | `PTZCtrl/channels/<ch>/momentary` | `<PTZData><pan/><tilt/><zoom/><Momentary><duration/></Momentary></PTZData>` | PTZ with a duration |
| PUT | `PTZCtrl/channels/<ch>/continuous` | `<PTZData><pan/><tilt/><zoom/></PTZData>` | PTZ until stopped |

Two writes deserve a note.

**Holiday mode** is a read-modify-write. The device document carries far more than the flag,
so the integration reads it, changes `enabled` in the parsed tree, and sends the whole
document back. Rebuilding the document from scratch would drop fields the device needs.

**Alarm hosts** are a list. The integration reads the list, adds its own entry, and writes
the list back, keeping at most three entries because that is what the devices accept. When
the list is full, the last entry is replaced.

An entry is split into parts, never one whole URL:

```xml
<HttpHostNotification>
  <id>2</id>
  <url>/api/hikvision_isapi/alert</url>
  <protocolType>HTTP</protocolType>
  <parameterFormatType>XML</parameterFormatType>
  <addressingFormatType>hostname</addressingFormatType>
  <hostName>homeassistant.local</hostName>
  <portNo>8123</portNo>
  <httpAuthenticationMethod>none</httpAuthenticationMethod>
</HttpHostNotification>
```

`addressingFormatType` is `ipaddress` with `<ipAddress>` when the host is a literal address,
and `hostname` with `<hostName>` otherwise. `<url>` holds only the path. Firmware that
validates the list drops an entry whose `<url>` is a whole URL: the write is accepted, the
host never registers, and no event ever arrives. A host counts as ours when the split parts
match, so a host written by an older version is recognised instead of being added twice.

## Detection endpoints

There is no single path for "the motion detection of channel 2". It depends on the camera
family and on whether the camera is proxied by a recorder.

| Family | Proxied by a recorder | Direct |
| --- | --- | --- |
| Motion, tamper, video loss | `ContentMgmt/InputProxy/channels/<ch>/video/<slug>` | `System/Video/inputs/channels/<ch>/<slug>` |
| Smart events | `Smart/<slug>/<ch>` | `Smart/<slug>/<ch>` |
| Alarm inputs | `ContentMgmt/IOProxy/inputs/<port>` | `System/IO/inputs/<port>` |
| PIR | `WLAlarm/PIR` | `WLAlarm/PIR` |
| Thermometry | `Thermal/channels/<ch>/thermometry/basicParam` | `Thermal/channels/<ch>/thermometry/basicParam` |

The `<slug>` comes from the device's own trigger document, not from a guess:

| Detection | Slug |
| --- | --- |
| Motion | `motionDetection` |
| Video tampering | `tamperDetection` |
| Video loss | `videoLoss` |
| Scene change | `SceneChangeDetection` |
| Intrusion | `FieldDetection` |
| Line crossing | `LineDetection` |
| Region entrance | `regionEntrance` |
| Region exiting | `regionExiting` |

The integration decides "proxied" from the trigger itself: a trigger with
`dynVideoInputChannelID` or `dynInputIOPortID` describes a camera reached through the
recorder, so the proxy path is used.

## What the enabled flag looks like

A detection document carries more than the flag. The integration changes only `enabled` and
sends the rest back unchanged:

```xml
<VideoMotion version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <enabled>true</enabled>
  <normalizedScreenSize>
    <normalizedScreenWidth>704</normalizedScreenWidth>
    <normalizedScreenHeight>576</normalizedScreenHeight>
  </normalizedScreenSize>
  <MotionDetectionLayout>...</MotionDetectionLayout>
</VideoMotion>
```

Reading the flag tolerates the variations firmware uses: `enabled` at the root, under a
nested element, or as `true`/`false`/`1`/`0`.

## Response handling

- `2xx` — the body is parsed as XML where the caller expects a document. An empty body is
  accepted for writes, because several devices answer a `PUT` with nothing.
- `401` — the client retries once with Digest. If that also fails, the credentials are wrong
  or the account is locked.
- `403` — the account exists but lacks the permission for that call. Setup reports this as
  *insufficient permission*, and every other caller logs the sub status.
- Anything else — raised as an error carrying the HTTP status and the device sub status, so
  the log line says what the device objected to instead of just "failed".

## Endpoints deliberately not used

- The streaming channel `capabilities` of each channel is not read: the trigger list already
  says what is supported.
- No use of the device's own time settings, user management or network configuration. Those
  are the kind of changes that can lock a user out of their own hardware.
- No cloud endpoints. The integration never contacts anything but the device.
