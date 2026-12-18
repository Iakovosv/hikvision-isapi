# Troubleshooting

Work from the top down: most problems are one of four things — the wrong password, a
permission the account does not have, an unreachable callback URL, or a device that does not
report the feature.

## First, look at the log

**Settings → System → Logs**, filter on `hikvision_isapi`. Every failure is logged with the
path that was called and the sub status the device returned, which is usually specific enough
to name the problem:

| Sub status | Meaning |
| --- | --- |
| `badAuthorization` | Wrong user name or password |
| `notSupport` | The endpoint exists but this firmware does not implement it |
| `invalidOperation` | The device refuses this action in its current state |
| `invalidXMLContent` | The body was rejected; usually a field the firmware does not accept |
| `riskPassword` | The password is too weak for this firmware |
| `noPermission` | The account may not do this |

## Check Repairs first

**Settings → Repairs** carries the two problems that are worth acting on:

| Repair | What it means |
| --- | --- |
| *No URL for device alerts* | Home Assistant does not know its own address, so the device has nowhere to post alerts. Set the internal or external URL in **Settings → System → Network**, then reload the entry. |
| *The device refused the alert server* | The account may not change notifications, or the firmware rejected the address. The message names the device; check the account permissions, then reload. A device that keeps a single host is registered by replacing the entry it already holds, so a repair that stays after a reload points at the account rather than at the slot. |

The **Push events** switch on the device is the same choice, without opening a menu: it
registers or releases this instance and shows what the device currently holds. When it is
off there is no address to warn about, so neither repair appears.

Both repairs clear themselves on the next successful setup.

## Setup fails

**"The device rejected the credentials"** — the user name or password is wrong, or the
account is locked after repeated failures. Unlock it in the device web UI and try again.
Hikvision locks an account for 30 minutes by default.

**"Could not reach the device"** — the address is wrong, the device is on another network, or
the port is not 80. Try `http://192.168.1.64` and `https://192.168.1.64` from a browser. If
the browser shows a certificate warning, turn off *Verify the TLS certificate*.

**Which address goes in the box?** The address of the device, never the address of Home
Assistant. The integration calls the device; the device calls Home Assistant back at the
*Alert URL*, which is a different field further down the same form. A discovery fills the
device address in for you.

**"Insufficient permission"** — the account is valid but cannot read the device description.
Use an account with *Remote: Configuration* read access, or the admin account for the first
setup.

**"This device is already configured"** — the serial number is already in use. Remove the old
entry instead of adding a second one.

## No cameras

**A recorder shows no cameras.** Check `GET /ISAPI/ContentMgmt/InputProxy/channels` through
the `isapi_request` service. If it returns an empty list, the cameras were added to the
recorder through another protocol, or the account cannot read the channel list.

**A DVR shows only its first camera.** Some DVR firmware calls itself `IPC` in `deviceInfo`
and answers nothing on the proxy channel list, so it looks like a single camera. The
integration decides from `System/capabilities` instead: `videoInputPortNums` plus
`inputProxyNums` above one makes it a recorder, and `System/Video/inputs/channels` then names
the channels. The `discovery` block of the diagnostics shows the counts and both lists.

**A camera shows no camera entity.** A channel that the device lists always gets a camera.
When neither `Streaming/channels` nor the per-channel requests describe a stream, the entity
is kept on the address the channel usually has (`<channel>01`) and the log says so:
*Channel 3 of ... is listed but ... assuming Streaming/channels/301*. If that camera shows no
picture, the device is streaming it somewhere else; compare the three lists below.

The integration takes the channel number from the stream itself. A recorder that numbers its
proxy entries by position (1, 2, ...) instead of by channel (33, 34, ...) still gets its
cameras right, and a channel that streams but is missing from both channel lists is added
anyway. If a camera is still missing, download diagnostics: the `discovery` block holds the
raw proxy channels, analog channels and stream channels the device returned, which says which
of the three disagreed.

When a camera works in another application but not here, collect the three lists and compare
them. Run each with **Return response** enabled in the actions panel:

```yaml
service: hikvision_isapi.isapi_request
data:
  method: GET
  path: ContentMgmt/InputProxy/channels
response_variable: proxy
```

Repeat for `Streaming/channels` and `System/Video/inputs/channels`. The channel number in the
stream ids (`3301` is channel 33, stream 1) has to match a channel number in one of the two
channel lists, or the stream has to carry a `channelName` that names the camera.

## No detection sensors or switches

The device must report the detection in `GET /ISAPI/Event/triggers`. If the list is empty,
the account cannot read it or the device keeps its triggers somewhere the integration does
not read.

Some devices only list a detection after it has been configured in the web UI at least once.
Enable motion detection on the device, save, then reload the integration.

## No push events

This is the most common problem, and it is almost always the callback URL.

Work down this list in order. Each step is cheaper than the one after it, and the first four
answer *where* the notification stops.

1. **Did anything arrive at all?** Download diagnostics and read `last_alert`. It holds the last
   notification the endpoint received: time, source, event type, channel, state, and whether a
   camera claimed it. No `last_alert` at all means the device never posted. `matched: false`
   means something arrived that no camera recognises, and the event type is in the same block —
   that is what new firmware reporting an event this integration has not seen looks like.
2. **Is the endpoint reachable?** Open
   `http://<your-home-assistant>:8123/api/hikvision_isapi/alert` from a browser. A `405` or
   `400` means Home Assistant is there and the endpoint exists. A timeout means the device will
   not reach it either.
3. **Is the URL set, with its port?** **Settings → System → Network** → internal URL, or the
   *Alert URL* option on the integration. Type the whole address, `http://192.168.2.13:8123`:
   an address with no port makes the device post to port 80, where Home Assistant is not
   listening. Since 0.6.10 a missing `http://` is added for you and the port is then kept.
   `http://homeassistant.local:8123` that the device cannot resolve is a classic.
4. **Did the device keep it, port and all?** The *Alarm server* diagnostic sensors show what the
   device holds. Port 80 on a Home Assistant that listens on 8123 means the device ignored the
   port element; since 0.6.11 an entry left on the wrong port is rewritten in place, so this
   should now only happen on firmware that refuses the element. Empty sensors mean the
   integration did not register at all; check the log for *refused the alarm server
   configuration*.
5. **Is the host slot free?** Devices accept three alarm hosts. When all three are taken the
   last one is replaced, which can remove a host someone else configured. Look under
   *Configuration → Network → Advanced → HTTP listening* on the device.
6. **Is the permission there?** The account needs *Remote: Notification*.
7. **Is the device behind a different subnet or VLAN?** Push needs a route from the device to
   Home Assistant, not the other way round.

If nothing arrives, send a notification by hand before blaming the device. From a machine on
the same network:

```bash
curl -i -X POST http://<your-home-assistant>:8123/api/hikvision_isapi/alert \
  -H "Content-Type: application/xml" \
  --data '<EventNotificationAlert version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema"><ipAddress>192.168.1.64</ipAddress><channelID>1</channelID><eventType>VMD</eventType><eventState>active</eventState></EventNotificationAlert>'
```

A `200` and a motion sensor that turns on for ten seconds means Home Assistant and this
integration are working, and the device is the one not sending. A `200` with the sensor still
clear means the alert arrived and matched nothing: `last_alert` will say so.

If push cannot work in your network, the detection switches still work and the bus event
simply never fires.

## A detection sensor turns off too quickly

The integration clears a sensor ten seconds after the last active alert, so a lost end-of-
event packet cannot leave a sensor on forever. A device that sends one alert and never
repeats it will look like a ten second detection. Use the `hikvision_isapi_event` bus event
when exact duration matters, or the device's own alarm output.

## A detection switch does not change anything

Flipping a detection switch writes to the device. If the device refuses, the switch reports
an error and stays where it was. Check the log for the sub status. A `403` means the account
cannot write that detection; `notSupport` means this firmware keeps the setting elsewhere.

## No snapshots

`GET /ISAPI/Streaming/channels/<id>/picture` is the usual path, with the proxy path as
fallback. A device that returns an XML error document instead of a JPEG gives an empty image.
Check the stream id: on a recorder, camera 2 main stream is `201`, not `2`.

## A card shows a grey image but the camera works when opened

The card asks for a still image, not for the stream. Opening it starts the stream, which is a
different request — that is why one works and the other does not. Two things go wrong, and the
entity state tells them apart.

**The entity says unavailable.** Home Assistant marks a camera unavailable the moment the
worker decoding its live stream stops, and that worker is optional: the still and the stream
address come from the integration and keep working. Since 0.6.13 the camera entity no longer
inherits that state, so a card shows its still instead of going grey. The live view in the
Home Assistant player may still fail on a heavy stream; the WebRTC card plays the same camera
directly and does not care.

**The entity is fine and the image is grey.** The still did not arrive in time. Home Assistant
gives it ten seconds, and a device producing a full-resolution JPEG while a dozen other cards
ask at the same moment answers some of them too late. Since 0.6.8 the still is requested at the
size the card displays, at most three at a time per device, and a failed request returns the
last image that worked. Since 0.6.13 it also comes from the smallest stream that still covers
that size, so a 480-pixel card on a four megapixel camera no longer pulls four megapixels out
of the device.

If a card is still grey:

1. Download diagnostics and read `snapshots`: the last still per stream, with `ok`, the time it
   took, its size in bytes, the size that was asked for, and since 0.6.15 an `error` naming the
   reason. A large `bytes` next to a small `asked` means the device ignored the size parameter,
   which is what the stream choice in 0.6.13 works around.
2. Read `error` first. `200 <subStatusCode>` means the device answered with a refusal document;
   `401` means the account is out of sessions; `Cannot talk to <host>: Forbidden control
   character detected in headers` means the request never left, and that is 0.6.15 or later
   failing to strip a challenge field, which is a bug worth reporting with the log line.
3. Set the integration's log level to debug and look for `Snapshot for camera.<name> failed` —
   the reason is in that line.
4. If it says the device refused with `401`, the account is out of simultaneous sessions:
   another client (the web UI, an app, another integration) is holding them.
5. If it says `503` or a timeout, the device is overloaded. Lower the main stream resolution,
   or give the card the sub stream entity instead.

## Every entity of one device is unavailable, and the log repeats an error

The poll failed, so everything the coordinator feeds reports `unavailable` at once and the
camera card has no still to show. The RTSP stream still plays, because it never goes through
this path. One device can fail while the rest of the installation is fine, and the log is
shared: the error shows on every device page, but the first line names the device it belongs
to.

Read the first line of the error. Since 0.6.14 an expected failure is one warning per poll and
the traceback is at debug level, so a repeating traceback is itself the sign of a version
older than that.

- `UnicodeEncodeError ... surrogates not allowed` — a device whose Digest realm is not UTF-8.
  Before 0.6.14 the header could not be built at all. Update; nothing on the device changes.
- `Cannot reach <host>` — the device is off the network, or the account is out of sessions.
- `Device rejected the credentials` — the password changed, or the account is locked.
- `Cannot talk to <host>: Forbidden control character detected in headers` — aiohttp refused to
  send the `Authorization` header because a field of the Digest challenge carried a control
  character. Fixed in 0.6.15, which strips the echo and keeps the hash on the bytes the device
  sent. A card that stays frozen while the stream plays, with `snapshots` showing `ok: false`
  in single-digit milliseconds, is this: the request never reached the device.

Reloading the entry brings the entities back until the next poll fails, which is why this
looks like a stuck integration rather than a device that answers nothing.

## A detection switch answers "Invalid XML Content" (badXmlContent)

The device parsed the document and refused its content, so the connection, the credentials and
the account are fine. Until 0.6.17 this happened on firmware whose documents are in
`xmlns="http://www.isapi.org/ver20/XMLSchema"`: the integration wrote them back with a prefix
(`<ns0:MotionDetection ...>`) and the device read the prefixed tag as one it does not know.
Update; nothing changes on the device.

If it still happens after 0.6.17, the diagnostics and the device's own answer are what decide
it: `GET` the same path in a browser, `PUT` that exact document back, and compare with what the
integration sends at debug level.

## The integration page says "Some things need a look"

That is a count of entities without a value, not an error. The log says nothing because nothing
failed.

- A channel the device lists but answers `notSupport` for is not a camera, and since 0.6.16 no
  entities are built for it. The entities an earlier version created for such a channel stay in
  the entity registry without a state. Since 0.6.16 the log says which channel and how many
  entities it left, and the diagnostics list them by name under
  `discovery.leftover_entities`, next to `discovery.absent_channels`. Delete them once:
  **Settings → Devices & Services → Entities**, filter by this integration, select them,
  delete. They do not come back.
- An entity the device never answers for stays unavailable. Download the diagnostics and read
  the section it belongs to before assuming the integration is at fault.

## Home Assistant offers to add a camera that is already configured

The DHCP lease carries an address, and before 0.6.16 it was compared with the text stored in the
entry. An entry saved as `http://192.168.1.64` never matched the lease for `192.168.1.64`, so the
device was offered as new on every restart. Update. Until then, **Ignore** the card: Home
Assistant remembers the network card and stops asking.

If the device really did take a new address, the offer is correct: add it, or open the entry's
**Reconfigure** and give it the new address.

## PTZ does nothing

The channel must appear in `GET /ISAPI/PTZCtrl/channels`. If it does, the buttons exist. If a
button does nothing, the camera is probably in a preset tour or a privacy position, or the
account lacks PTZ control rights. The service and the buttons report the device error.

A camera that moves continuously and will not stop: call `hikvision_isapi.ptz` with
`direction: stop`. That sends zero speeds on the continuous endpoint.

Ask the camera what it accepts first:

```yaml
service: hikvision_isapi.isapi_request
data:
  method: GET
  path: PTZCtrl/channels/1/capabilities
response_variable: caps
```

The answer lists whether the channel takes `momentary`, `continuous` or `absolute` movement.
A channel that lists none of them is not a PTZ camera, whatever the channel list says.

To see whether the camera moves at all, bypass the integration and write the document
yourself with the `hikvision_isapi.isapi_request` service:

```yaml
service: hikvision_isapi.isapi_request
data:
  method: PUT
  path: PTZCtrl/channels/1/momentary
  payload: >-
    <PTZData version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
    <pan>50</pan><tilt>0</tilt><zoom>0</zoom>
    <Momentary><duration>500</duration></Momentary></PTZData>
```

If that moves the camera, the camera is fine: compare the same move through a button, which
sends speed 50 for 500 milliseconds.

If it does nothing, repeat with `PTZCtrl/channels/1/continuous` and then send
`pan 0 tilt 0 zoom 0`: a camera that answers that pair wants continuous movement, and the
fallback listed in the roadmap is what will cover it.

## PTZ stops short of the top or the bottom

The device decides how far the head travels, and a command that reaches the stop answers
`statusCode 1` exactly like one that moves: the device accepted it and then had nowhere to go.
On a tested DS-2DE2C400SCG-E the head stopped a few degrees below the point reachable by
pushing it by hand, with both `momentary` and `continuous` at full speed, and every call
answered `OK`.

What can be done, in order:

- Look for a tilt limit in the device web interface under the PTZ settings. If the device
  stores one, raising it or switching it off is the only software route, and it survives a
  power cycle.
- Store the highest reachable position as a preset and set the device's power-up action to
  restore that preset. After a power cut the head then returns to a known position instead of
  wherever its self test left it.
- Otherwise the limit is mechanical: the motor has a stop that no ISAPI call exceeds. Wanting
  more sky means changing the mount.

Pushing a PTZ head by hand is not a fix. It back-drives the gearbox and shifts the reference
the camera rebuilds on every power-up, which is exactly why the position is lost when the power
goes.

## Storage or output sensors are missing

Both are recorder features. A plain camera has no storage volumes and no relay outputs, and
gets neither sensor.

Storage is read from `ContentMgmt/Storage`, whose document root is `storage` with `hddList`
and `nasList` inside. A device that answers with another shape, or refuses the request, shows
no storage sensors; the diagnostics record what was parsed.

Relay outputs come from `System/IO/outputs`. When a device refuses that list, the integration
counts the outputs from `System/capabilities` (`IOOutputPortNums`) and asks each port for its
state at `System/IO/outputs/<port>/status`.

## The device is slow or the log is full of timeouts

Every poll is one request per detection plus storage and outputs. On a small device with many
cameras this adds up. Reduce the number of enabled detections, or accept the default 60
second interval; there is no option to change it, because a shorter interval is almost never
a good idea on Hikvision hardware.

## Nothing helps

Download diagnostics: **Settings → Devices & Services → Hikvision ISAPI → three dot menu →
Download diagnostics**. The file has the identity, cameras, streams, events, storage and
outputs, without the password. Attach it to an issue.
