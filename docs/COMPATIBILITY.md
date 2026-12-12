# Compatibility

Hikvision firmware is not uniform. The same feature can live on two different endpoints, be
called three different names, or be missing from a device that otherwise looks identical. The
integration is written around what a device reports about itself rather than around a list of
model numbers, so the table below is about protocol capabilities, not about marketing names.

## What each feature needs

| Feature | What the device must answer | If it does not |
| --- | --- | --- |
| Setup | `GET /ISAPI/System/deviceInfo` with a serial number | The entry cannot be created |
| Cameras on a recorder | `ContentMgmt/InputProxy/channels`, or `System/Video/inputs/channels`, or a video input count in `System/capabilities` | A recorder with none of the three shows one camera |
| A plain camera | `System/Video/inputs/channels` | The device is still added as one camera |
| Live view | A stream in `Streaming/channels` for that channel | The camera exists on the address the channel would have, and the log says so |
| Snapshots | `Streaming/channels/<id>/picture` or the proxy equivalent | Camera entity works, still images are empty |
| Detection sensors | The detection in `Event/triggers` | No sensor and no switch for that detection |
| Push events | A callback the device can reach, and the *remote* permission | Sensors stay off, everything else works |
| Detection switches | Read and write access to the detection document | The switch reports an error when flipped |
| PTZ | The channel in `PTZCtrl/channels`, enabled | No PTZ buttons, the service skips the camera |
| PTZ axes | `panSupport`, `tiltSupport` and `zoomSupport` on that channel | A missing flag keeps the buttons; a flag set to `false` removes them |
| PTZ presets | `PTZCtrl/channels/<ch>/presets` and `.../presets/<id>/goto` | The `ptz_preset` service reports an error; movement still works |
| Relay outputs | `System/IO/outputs`, or `IOOutputPortNums` in `System/capabilities` | No output switches |
| Holiday mode | `System/Holidays` with an `enabled` flag | No holiday switch |
| Storage sensors | `ContentMgmt/Storage` with `hddList` or `nasList` | No storage sensors |
| Being discovered | A DHCP lease request the Home Assistant `dhcp` integration can see | Add the device by hand; nothing else changes. A discovery carries the network card as its id, so it can be ignored from the three dot menu and does not come back on every restart |

## Device classes

| Class | Expected behaviour |
| --- | --- |
| NVR with IP cameras | One device entry per camera, nested under the recorder. Full feature set |
| DVR with analog cameras | One device entry per analog channel. Motion and tamper usually present, smart events usually not |
| Hybrid recorder | Both of the above on the same device |
| Standalone IP camera | One device entry, the camera is the device |
| Camera behind a recorder, added directly | Works, but do not also add the recorder: two entries fight over the alarm host |
| Door station and intercom | Partially. Alarm inputs and relays are exposed; call handling is not part of ISAPI |

## Devices this has been checked against

| Device | What it is | What it taught the integration |
| --- | --- | --- |
| DS-7204HQHI-K1, V4.25.001 | Four channel DVR with analog cameras | Calls itself `IPC` in `deviceInfo` and answers nothing on the proxy list; its channels come from `System/Video/inputs/channels`, which the video input count reveals. Channels with no camera attached report no video and still get their entities, which is the fallback described under Live view |
| DS-7608NXI | NVR with proxied cameras | Proxy channels with their own serial numbers, PTZ on one channel, storage and relays |
| DS-7608NXI-K2, V4.83.013 | NVR with proxied cameras, four DS-2CD2047G2 behind it | Keeps a single alert host. A second `httpHosts` entry is refused with `403` and `invalidOperation`, not with `200` and a status code, and the list endpoint says nothing more. An empty list is answered `200` with `statusCode 1` and then ignored: the entry stays. An upsert keyed on the body `id` works on both the list and the per-id endpoint, the device keeps fields the body omits, and it returns the record as written. Document version `1.0` or `2.0` makes no difference. Its parser counts the XML declaration as a tag, so writes that carry one fail with *Tag 9 is invalid (two root tags)*. No `httpHosts` UI in its web or local menu, and no capabilities or test endpoint for the host list. Confirmed on the bench in 0.6.6: registration on a placeholder, push events off and back on, and a live entry of another tool left alone until the repair is confirmed |
| DS-2CD2146G2-ISU | Standalone IP camera | Single channel, no proxy list |
| DS-2CD2347G3-LIS2UY/SL, V5.8.30 | Standalone 4 MP ColorVu turret | Answers the alert host write with a success and then reports no host at all on the next read: `alarm_host` stays empty and `alarm_hosts` is an empty list while every other endpoint works. Its main stream is 2688x1520 H.265, which is what made one dashboard card go grey on a Raspberry Pi until stills came from the sub stream. Motion and tamper were set to notify the surveillance center and still posted nothing, which the empty host list explains. Why this firmware forgets the host is open; the diagnostics of 0.6.13 are what answers it. Its Digest realm is not UTF-8, which until 0.6.14 stopped every request with `UnicodeEncodeError` before it was sent and left the whole entry unavailable until a reload |
| DS-2DE2C400SCG-E, V5.7.25 | PTZ dome IP camera | `momentary` with a speed of 50 and an 800 ms duration turns the head; the channel reports no zoom, so no zoom buttons are created; `PTZCtrl/channels/<ch>/status` answers, but `azimuth` and `elevation` stayed at `0` before and after a two second move, which is why the position sensor is off by default |

### Reported working, without a protocol lesson

These run in the same installation as the devices above, were added on 0.6.7, and produced the
entities listed. Nothing unusual appeared in their documents, so there is no lesson to record —
which is itself the answer for anyone asking whether a model is covered. Entity counts belong to
that installation and grow with the number of detections a model reports, so treat them as a
shape rather than a promise.

| Device | What it is | Entities |
| --- | --- | --- |
| DS-7608NXI-I2/S | NVR with proxied cameras | 15 |
| DS-2CD2387G2-LU | 8 MP ColorVu turret | 29 |
| DS-2CD2347G2H-LISU/SL | 4 MP ColorVu turret | 33 |
| DS-2CD2343G2-IU | 4 MP AcuSense turret | 16 |
| DS-2CD2343G2-LI2U | 4 MP AcuSense turret | 16 |

## Permissions

The account used by the integration needs:

| Purpose | Permission |
| --- | --- |
| Reading anything | Remote: Live View / Configuration read |
| Detection switches, holiday mode | Remote: Configuration write |
| Reboot | Remote: Shutdown/Reboot |
| Alarm server | Remote: Notification |

A device answers `403` with a sub status when a permission is missing. The integration shows
that sub status in the log rather than a generic failure, because "the user may not do this"
and "the device is broken" need different fixes.

## Known limits

- **Detection sensors depend on push.** Without a reachable Home Assistant URL there is no
  event stream. Nothing polls the detection state, by design: the cost on the device is not
  worth it. A loopback address is refused outright, and a `.local` name is refused when it
  comes from Home Assistant's own URL, because a device rarely resolves one. Typing the
  address in the Alert URL option overrides that: you know your network.
- **Long running detections clear after ten seconds** when the device does not repeat them.
  See [EVENTS.md](EVENTS.md).
- **Third and fourth streams** are read but only the first two get camera entities. A fourth
  stream is usually a transcoded copy and rarely useful in a dashboard.
- **Detection regions and sensitivity** are not editable. Only the enabled flag is exposed.
- **PTZ travel ends at the device limit.** A command that reaches the stop answers `OK`, so a
  button press at the end of travel looks like nothing happened. The limit belongs to the
  camera; a preset and the device's power-up action are how to return to a known position
  after a power cut.
- **PTZ position is opt-in.** `sensor.<camera>_ptz_position` starts disabled, because
  `PTZCtrl/channels/<ch>/status` answered `0` for `azimuth`, `elevation` and `absoluteZoom` on
  a DS-2DE2C400SCG-E, before and after a two second move. Enable it on cameras where the values
  change. Presets remain the reliable way to return a camera to a known place:
  `hikvision_isapi.ptz_preset`.
- **Some firmware keeps one alert host.** A DS-7608NXI-K2 on V4.83.013 holds a single
  `httpHosts` entry and answers a second one with `403` and `invalidOperation` rather than
  dropping it. When the entry that holds the slot posts nowhere, or already carries this
  integration's path, it is taken over silently, keeping its id. When it belongs to another
  tool, nothing is written: a repair names the entry and asks first, because on a one-slot
  device that entry may be someone else's working setup.
- **Turning push events off on such a device leaves a placeholder.** The same firmware
  answers an empty list with `statusCode 1` and keeps the entry, so the integration reads the
  list back after writing it and, if its entry survived, leaves `0.0.0.0:80` in the slot
  instead. Without that check the switch would flip back on at the next poll.
- **Recording search and playback** are not implemented.
- **Two-way audio** is not implemented.

## Reporting a device that does not work

Open an issue with the diagnostics download from **Settings → Devices & Services → Hikvision
ISAPI → three dot menu → Download diagnostics**. It contains the identity, the cameras, the
streams, the detected events, the storage and the output ports, with the password removed.
That file usually makes the difference between a guess and a fix.

Useful extras, when the diagnostics are not enough:

```yaml
action:
  - service: hikvision_isapi.isapi_request
    target:
      device_id: <your device id>
    data:
      method: GET
      path: /ISAPI/Event/triggers
    response_variable: triggers
```

Paste the response into the issue, after checking that it contains no personal information.
