# Changelog

All notable changes to this integration are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/).

## [0.6.17] - 2026-12-18

A switch now writes the document the device gave us, with the namespace it used.

### Fixed

- **Every detection switch on an HWN-4104MH-4P answered `badXmlContent`.** The device writes its
  InputProxy documents in `xmlns="http://www.isapi.org/ver20/XMLSchema"`, and ElementTree only
  had `http://www.hikvision.com/ver20/XMLSchema` registered as the default namespace. Every tag
  it wrote back came out prefixed — `<ns0:MotionDetection xmlns:ns0="...">` — and a parser that
  is not namespace aware reads `ns0:MotionDetection` as a tag it does not know, so the write
  failed with HTTP 400 and the switch stayed where it was. The document's own namespace is now
  registered as the default before writing, so what goes back is shaped exactly like what came.

  Reading was never affected, which is why the sensors and the streams worked while only the
  switches failed.

## [0.6.16] - 2026-12-18

A spare channel is no longer a camera, and a camera is no longer offered for adding twice.

### Fixed

- **A recorder's empty channel became a camera with 52 unavailable entities.** A four channel
  DVR with two cameras lists all four channels and describes streams for two. The other two
  were kept on the assumption that firmware sometimes leaves a channel out of
  `Streaming/channels` while still answering for it, which turned two empty slots into 52
  entities that could never have a value, a health page that says "Some things need a look",
  and 6.7 s of setup. A channel the device answers `notSupport` for is now dropped before the
  platforms see it. A device that stays silent, or refuses for another reason, keeps the old
  fallback: a camera is not worth losing over firmware that does not answer.

  The entities the dropped channel already has stay in the entity registry without a state
  until they are deleted once. The integration does not delete them itself: a device that
  answers `notSupport` for a channel for a moment would otherwise lose a camera's name, its
  history and its area for good. It does name them, so nothing has to be guessed: one log line
  per channel with the count, and `discovery.absent_channels` with `discovery.leftover_entities`
  in the diagnostics, listing the entity ids.

- **Two cameras were offered for adding again on every restart.** The DHCP discovery compared
  the address in the lease with the text stored in the entry. An entry saved as
  `http://192.168.1.64` never matched the lease for `192.168.1.64`, so the flow could not tell
  the device was already configured and offered it as new. The comparison is now made between
  addresses, so a scheme, a port or a trailing slash no longer hides an entry.

## [0.6.15] - 2026-12-15

A device that puts a control character in a Digest challenge no longer stops every request from leaving.

### Fixed

- **A still never arrived from two cameras, while their stream played.** aiohttp 3.14 refuses to
  send a header carrying a control character and raises `ValueError` before the request leaves:
  9 ms, no packet, no answer from the device. Firmware that answers with a nonce or a realm
  holding such a byte therefore failed on the `Authorization` header this integration built, on
  every request, and the card kept the last image it had — the night of 12–13 December on the
  installation that reported it. The echo of a challenge field is now stripped of control
  characters; the hash keeps the bytes the device sent, because that is what the device hashes.
  Nothing changes on the device.

- **A refused header now names the request, once.** `ValueError` is not an `IsapiError`, so it
  arrived as `unexpected failure talking to <host>` with no URL and no headers, which is why
  this took four rounds of logs to find. The first refusal per device logs the method, the URL
  and the headers with their control characters spelled out.

- **The diagnostics say why a still failed.** `snapshots` recorded `ok: false` and nothing else,
  so a camera with a frozen card looked like a camera with a slow device. It now carries
  `error`: the status and sub status when the device answers with a document, or the transport
  error when the request never left.

## [0.6.14] - 2026-12-12

A device that sends a Digest realm which is not UTF-8 no longer takes every entity down with it.

### Fixed

- **Every request to one device failed before it was sent.** aiohttp's Digest middleware
  encodes the challenge realm as strict UTF-8. Firmware that sends a realm carrying a byte
  which is not valid UTF-8 gave it a string with a lone surrogate, and it raised
  `UnicodeEncodeError` while building the `Authorization` header — so the device answered
  nothing at all, the poll failed every time, every entity went `unavailable`, the camera card
  had no still to show, and only the RTSP stream kept working. The header is now built here,
  from the bytes the device actually sent, which is also what the device hashes. Nothing needs
  changing on the device: this firmware was always going to be a problem for any client that
  trusted aiohttp to build the header.

- **An unexpected failure in the transport is now an error the coordinator understands.** A
  `UnicodeEncodeError` is not an `IsapiError`, so it escaped the coordinator's mapping and
  produced a full traceback on every poll — 2,592 of them in one evening on one installation.
  Anything the transport does not recognise is now logged at debug level with the traceback
  and raised as `IsapiError`, which becomes one `UpdateFailed` warning per poll while the
  entities are unavailable.

### Changed

- **The Digest session is gone.** The middleware needed a second session of its own; with the
  header built directly there is one session, the one Home Assistant already shares, and
  `IsapiClient.close()` no longer exists because there is nothing left to close.

## [0.6.13] - 2026-12-10

A camera that keeps going grey, and a sensor that reports another camera's detections.

### Fixed

- **A camera went unavailable because its stream worker died.** Home Assistant marks a camera
  unavailable as soon as the worker decoding its stream stops, and the card then shows nothing
  while the still image and the stream address keep working. The entity now reports what this
  integration can serve — the still and the stream — instead of inheriting the state of an
  optional decoder.
- **A still was pulled from the main stream at full resolution.** On a camera with a four
  megapixel main stream and a 704x576 sub stream, a dashboard card asked for 480 pixels and the
  device answered with a still many times that size, on the device and on the board decoding it.
  The still now comes from the smallest stream that still covers the size the card asked for,
  and from the main stream only when nothing smaller covers it.
- **An alert was claimed by every entry that had a camera on its channel.** Two devices on one
  network both report channel 1, so a single camera entry acted on a neighbour's detections: a
  motion sensor turned on for a camera that never posted anything. An alert now goes only to the
  entry whose device serial it names, or, when the serial names nothing we know, to the entry whose
  address it came from. One that matches neither keeps the old behaviour rather than being
  dropped, because some firmware sends nothing else.

### Added

- **`alarm_hosts` in diagnostics.** Every host the device reports, not only the one that
  matched. A registration the device accepts and then forgets is now visible as an empty list,
  and a slot held by another tool shows its address and path.
- **`snapshots` in diagnostics.** Per stream: whether the last still worked, how long it took,
  how large it was, and what size was asked for.

## [0.6.12] - 2026-12-06

Diagnostics now answer the first question about push events: did anything arrive at all.

### Added

- **`last_alert` in diagnostics.** The last notification the endpoint received, with its time,
  source address, event type, channel and whether any camera claimed it. A device that never
  posts and a device that posts something unrecognised used to look identical from outside — a
  sensor that stays `off` — and the difference is now one download away.
- **A debug line when an alert matches nothing.** It names the event type and the source, which
  is what a new firmware reporting an unknown event looks like.

## [0.6.11] - 2026-12-06

A device that kept an old port for the alert host is corrected instead of being left alone.

### Fixed

- **An alert host on the wrong port counted as registered.** The check compared the address and
  the path but not the port, so a device that had stored port 80 — from an address typed before
  0.6.10 — was left untouched, and nothing ever reached Home Assistant while every sensor
  reported a calm. The entry is now recognised as stale and rewritten where it stands, keeping
  its id and its notification settings, so no extra host slot is spent.
- **Removal ignores the port.** Unloading takes our entry out even when its port is not the one
  we serve, which is exactly the state an older version leaves a device in.

## [0.6.10] - 2026-12-06

An address typed without `http://` keeps its port, instead of the device quietly posting to port 80.

### Fixed

- **The alert port was lost when the scheme was missing.** An *Alert URL* of `192.168.2.13:8123`
  has no scheme, so there was no host and no port to split: the device was told only a URL and
  fell back to port 80, where nothing listens. The scheme is now added when it is missing, and
  the port travels with it.

## [0.6.9] - 2026-12-06

A detection sensor that cannot receive anything now says so instead of reporting a calm.

### Changed

- **Detection sensors are `unavailable` when no alert host is registered.** The state of a
  motion sensor comes only from the alerts the device posts; there is nothing to poll. Without
  a registered alert host every sensor sat at `off` for ever, which reads as "nothing happened"
  when it means "nothing was ever delivered". The repair that already covered this case says
  the same thing from the other side.

## [0.6.8] - 2026-12-06

A card that showed a grey image now shows the last frame the camera gave, and a dashboard full
of cameras asks for stills a device can deliver.

### Fixed

- **Grey camera cards.** A card requests a still image and Home Assistant gives up after ten
  seconds. A device asked for a 2688x1520 JPEG while a dozen other cards ask at the same moment
  answers some of them too late, and the card shows nothing at all. The still is now requested
  at the size the card displays — falling back to the stream's own resolution when the device
  ignores it — and no more than three are in flight per device.
- **A failed still no longer blanks the card.** The last image that worked is returned instead,
  so a momentary refusal does not turn a working camera grey until the next poll.

## [0.6.7] - 2026-12-06

The repair now shows its form, a takeover no longer writes the alert entry twice, and the
device entries stop using a `DeviceInfo` that Home Assistant warns about.

### Fixed

- **The repair form is shown.** Home Assistant submits a repair form that has nothing to fill
  in without showing it, so a click on the repair card took the slot and the text saying what
  it would stop was never read. The form now carries a checkbox that has to be ticked, and the
  takeover is refused until it is.
- **A takeover no longer flaps the slot.** The repair flow reloaded the entry after writing,
  which unloaded the integration, dropped the entry it had just written and wrote it again.
  The hub already holds the new state, so the entities are updated in place instead.
- **Device entries no longer build a `DeviceInfo` mapping.** Home Assistant made `DeviceInfo`
  a dataclass and warns on the item access and the unpacking a hand-built one needs, naming
  2027.12 as the release where it stops working. The camera entry is a plain mapping now, as
  the recorder entry already was.

## [0.6.6] - 2026-12-06

Registering as the alert host on a recorder that keeps one slot, and a repair with a button
instead of a silent replacement when that slot belongs to another tool.

### Fixed

- **Registration on firmware that keeps one alert host.** A DS-7608NXI-K2 answers a second
  `httpHosts` entry with `403` and `invalidOperation`; the integration read that as a missing
  permission and stopped, so it never reached the replacement path. A refusal of the operation
  is now told apart from a refusal of the account: the first falls back to the entry the device
  holds, the second still fails loudly.
- **Turning push events off on the same firmware.** An empty list is answered `statusCode 1`
  and then ignored. The integration now reads the list back after writing it and, when its
  entry survived, leaves a `0.0.0.0:80` placeholder, so the switch stays off.
- **The switch could not retry.** Writing the same options value fired no listener, so a
  toggle that matched the stored option did nothing. It now reloads the entry instead.
- **Unusable alert addresses are no longer written to a device.** A `.local` name taken from
  Home Assistant's own URL, or a loopback address, would be accepted and then fail silently;
  the integration now raises a repair that names the address and explains what to set
  instead. A `.local` name typed into the Alert URL option is still used, because that is the
  user saying it resolves on their network.

### Added

- A repair with a button for the case where the only alert slot is held by another tool. It
  names the entry, says what taking it would stop, and writes nothing until it is confirmed.
- Debug logging on every branch of the alert host removal, including success.

## [0.6.5] - 2026-12-06

### Added

- The interface is translated into Russian, German, French, Spanish and Italian, next to
  English and Greek. Home Assistant picks the language from the user profile, and entity
  names, the setup dialog, the options, the services and the repairs follow it. A test keeps
  every file in step with English, placeholders included.

## [0.6.4] - 2026-12-05

### Changed

- The recording volume sensor publishes whole gigabytes and whole percent. Free space moves
  with every recording, so a fractional value made the entity look different on every poll
  and the recorder stored a new state row each time, about 1,440 a day per volume. Whole
  units only change when the volume crosses a step, so a recorder that runs all day no
  longer writes to the disk Home Assistant runs on.

## [0.6.3] - 2026-12-05

### Fixed

- A recorder that keeps a single alert host can be registered. Firmware such as the
  DS-7608NXI-K2 on V4.83.013 answers `invalidOperation` to a second `httpHosts` entry
  instead of dropping one, so the integration now replaces the entry the device already
  holds, keeping its id, rather than failing with the *device refused the alert server*
  repair.
- Turning push events off on that firmware now takes effect. It refuses an empty host list,
  so the integration leaves a `0.0.0.0:80` placeholder that posts nowhere, and the switch
  reads off because the device no longer holds this instance.
- A write the device answers with HTTP 200 and a `statusCode` other than 1 is an error now.
  Before, a refused write looked like a success and the failure only showed up on the next
  poll.
- Writes no longer carry an XML declaration. Firmware that counts it as a tag answered
  *Tag 1 is invalid (two root tags)* and rejected the change.
- Discoveries carry a unique id, so a camera a recorder already exposes can be ignored
  instead of being offered again on every restart.
- The services find their devices from the ids recorded at setup instead of a registry
  lookup that Home Assistant deprecates and removes in 2027.8.

### Known

- The single-host path comes from a report and from tests, not from a device in front of the
  author. The writes are covered against a fake device that refuses a second entry and an
  empty list; the hardware is not. A registration on a DS-7608NXI-K2, and the switch going
  off and staying off, is what closes it. See [ROADMAP.md](docs/ROADMAP.md).

## [0.6.2] - 2026-12-03

### Changed

- The README screenshots were taken again, on a recorder and on a PTZ camera. They show the
  *Push events* switch, the alert host it registers, the PTZ buttons and the camera entities.
  The alarm host of the machine that produced them is not in either image, and no longer in
  the ones that were blanked by hand.

### Fixed

- The camera page of a PTZ model is now in the README next to the other two, so the buttons
  the integration creates are visible without installing it.

## [0.6.1] - 2026-12-03

### Fixed

- The two README screenshots showed the alarm host of the machine they were taken on, which
  was neither useful nor anybody's business. The value is blank in both images now.

## [0.6.0] - 2026-12-03

### Added

- `hikvision_isapi.push_events` turns the alert host registration on or off by device id, so
  an automation or script does not have to know the entity id of the switch.
- Cameras carry a read-only `push_events` attribute, which says whether the device posts its
  detections here. It is a fact to display, not a second control: the device holds one host
  list, and two switches would write the same document.
- The README explains where the switch lives, how to put it on a dashboard, and how to change
  it from a service.

## [0.5.2] - 2026-12-03

### Documentation

- `docs/TROUBLESHOOTING.md` explains why a PTZ head stops short of the end of its travel and
  answers `OK` while doing it, and what can be done about it: a limit in the device interface,
  a preset with a power-up action, or the mount.
- Removed a stale paragraph that told readers the buttons sent a speed of 1; they have sent the
  service speed since 0.3.7.

## [0.5.1] - 2026-12-03

### Documentation

- The README now says where the work stands: which document holds what changed, what is
  missing, and which devices were checked. It names the **DS-2DE2C400SCG-E** PTZ dome
  (V5.7.25) as the camera the PTZ buttons, `ptz` and `ptz_preset` were confirmed on, along with
  what that camera does not report.
- A "Reporting a problem" section, and issue templates that ask for the model, the firmware,
  the ISAPI answer and the log lines, because those four turn a report into a fix.

## [0.5.0] - 2026-12-03

### Added

- A PTZ position sensor per camera, **disabled by default**. It reports the `azimuth` the
  device gives for `PTZCtrl/channels/<ch>/status`, with `elevation` and `zoom` as attributes.
  It starts disabled because several models answer those endpoints with zeros whatever the
  head does; enabling it on a camera that reports real values works without any other change.
  The status request is made only while the sensor is enabled.

## [0.4.1] - 2026-12-03

### Documentation

- Recorded that `PTZCtrl/channels/<ch>/status` reports zeros on a DS-2DE2C400SCG-E, before and
  after a move, so the integration exposes no PTZ position sensor. Presets are the supported
  way to return a camera to a known place.

## [0.4.0] - 2026-12-03

### Added

- `hikvision_isapi.ptz_preset` sends a PTZ camera to a position the device already stores,
  optionally limited to one channel. A device can hold three hundred presets, so this is a
  service rather than a button per preset; the names and numbers come from
  `PTZCtrl/channels/<ch>/presets`.

## [0.3.8] - 2026-12-03

### Fixed

- PTZ buttons were created for every axis on every channel. A camera that reports
  `zoomSupport false` now gets pan and tilt buttons only, and a channel the device lists as
  disabled is no longer treated as movable. A channel that does not report a flag keeps its
  buttons, because silence is not a refusal.

### Verified

- `PUT PTZCtrl/channels/<ch>/momentary` with `pan 50` and an 800 ms duration turns a
  DS-2DE2C400SCG-E (V5.7.25), which is exactly what the buttons and the service send. The
  movement path is no longer untested.

## [0.3.7] - 2026-12-03

### Added

- A **Push events** switch per device. It registers this Home Assistant instance as an alert
  host on the device, or takes it back out, without opening the options. Its state is read
  from `Event/notification/httpHosts`, so it shows what the device holds rather than what was
  asked for. Turning it on without an address the device can reach fails with a message
  instead of silently doing nothing.

### Fixed

- Turning the alert server off now removes the entry from the device. Setup skipped the
  whole step when the option was off, so a registration stayed behind.
- Removing the last alert host writes an empty list instead of giving up, and only keeps the
  host when the device rejects the empty list. Before, a device with a single host kept it
  after the integration was removed.
- PTZ buttons sent a speed of 1 out of 100, which is a creep rather than a movement. They now
  send the same 50 as the service.

## [0.3.6] - 2026-12-01

### Fixed

- A DVR that describes itself as `IPC` and answers nothing on the proxy channel list was
  treated as a single camera, so only its first channel appeared. The device is now a
  recorder when its capabilities report more than one video input, and its channels are read
  from `System/Video/inputs/channels`. This is the case of a four channel DVR with analog
  cameras.
- Storage was always empty on real devices: the document root is `storage` with `hddList`
  and `nasList`, not the flat shape the fixtures used. Both shapes are read now.
- Relay outputs are counted from `System/capabilities` when a device refuses
  `System/IO/outputs`, with each port's state read from `System/IO/outputs/<port>/status`.

### Added

- Diagnostics report `input_ports` and `io_ports`, the numbers the device declares, next to
  the lists it returned.

## [0.3.5] - 2026-12-01

### Fixed

- A channel that the device lists but never describes lost its camera entirely. The camera
  now exists on the main stream address the channel would have (`<channel>01`), with a
  warning in the log naming the assumed address. A camera that another application shows is
  no longer invisible here just because the device refused to describe its streams.
- Two channels claiming the same number are reported instead of the second one replacing the
  first without a trace.

## [0.3.4] - 2026-12-01

### Fixed

- A recorder whose proxy channel entries are numbered by position rather than by channel
  (`id` 1 and 2, while the streams are 3301 and 3401) lost every camera but the first. The
  channel is now taken from whichever candidate the device actually streams, reading
  `id`, `dvrChannel` and `srcInputPort`.
- A channel that streams but is missing from both `ContentMgmt/InputProxy/channels` and
  `System/Video/inputs/channels` now becomes a camera, named from the stream's
  `channelName`, instead of being ignored.
- A proxy entry with no channel number is reported in the log instead of being dropped
  silently.
- A stream id below 100 is read as a channel with one stream instead of landing on channel 0.

### Added

- Diagnostics carry a `discovery` block with the raw proxy channels, analog channels and
  stream channels, so a missing camera can be traced without guessing.

## [0.3.3] - 2026-12-01

### Changed

- `alarm_input_detected` is no longer offered as a device trigger. It was listed, but no
  trigger could ever attach to it, because a trigger type carries no port and every alarm
  input of a device shares the kind. The sensors stay, and a state trigger on one of them
  does the same job. The unused label is gone from all three translation files.

### Added

- `tests/test_device_trigger.py` covers what each device offers: a camera lists its
  detections, the recorder lists none, and a trigger fires when its sensor turns on.

## [0.3.2] - 2026-12-01

### Added

- Alarm inputs are exposed again. A recorder reports them under `Event/triggers` with an IO
  port and no channel, so they were read and then dropped: no sensor, no switch, and a
  notification from one of those inputs reached nothing. They now appear on the recorder's
  device entry as `Alarm Input 1`, `Alarm Input 2` and so on, with the matching detection
  switch and event entity.
- The bus event carries `port`, so an automation can tell two alarm inputs apart.

### Fixed

- Codec sensors are created for every stream the device reports, not only for the first two,
  which is what the manual already said.

## [0.3.1] - 2026-12-01

### Changed

- The repair about a missing alert address now names the two places to set it, and says that
  everything except the pushed detections works without it.

### Fixed

- A channel that `Streaming/channels` leaves out is now asked for its streams one at a time,
  through `Streaming/channels/<channel>01` to `03`. Some firmware answers for a channel it
  never lists, which is how a recorder with two cameras ended up showing one.
- A channel with no stream anywhere is named in the log, with the channels that do have
  streams, instead of disappearing from the UI without a trace.

## [0.3.0] - 2026-12-01

### Added

- Discovery: a device with a Hikvision network card that asks the DHCP server for an address
  is offered in *Discovered*, with the address already filled in.
- A usage chapter in the README: a dashboard card, a device-trigger automation, the PTZ
  service, and screenshots of a dashboard and a device page.
- Devices carry the MAC address they report, so the device page and the DHCP matching have it.

### Changed

- The setup form calls the field *Device address* and says that it is the address of the
  device, not of Home Assistant. The troubleshooting guide answers the same question.

### Fixed

- The alert host is written the way devices expect it: the scheme, the host name or IP, the
  port and the path each in their own element. A whole URL in `<url>` is ignored by firmware
  that validates the host list, so push events never arrived there.
- The alarm server diagnostic sensors stay readable after an unload instead of going unknown.

## [0.2.0] - 2026-12-01

### Added

- Entity names are translated. English and Greek are shipped, so the integration follows the
  language set in Home Assistant.
- The alert server registration is removed from the device when the entry is unloaded or
  reloaded, instead of being left behind.
- Problems that used to be log lines are now repairs: a device that refuses the alert server,
  and a Home Assistant instance without a URL to receive alerts on.
- A reconfigure flow, so the address or the account can be changed without deleting the entry.
- Event entities for every detection, disabled by default, carrying the device event type and
  the target.
- Device triggers, so automations can start on "motion detected" without an entity id.

### Changed

- Entity names now come from `strings.json`, which is what makes the translations possible.

## [0.1.1] - 2026-12-01

### Changed

- The integration icon is the one from the previous project, replacing the placeholder.

## [0.1.0] - 2026-12-01

First public release.

### Added

- Setup flow for Hikvision recorders, DVRs and standalone cameras, with reauthentication
  and an options flow for the RTSP port, the alert server and the alert URL.
- Automatic authentication negotiation: Basic first, Digest when the device demands it.
- Discovery of identity, proxy and analog cameras, streams, PTZ channels, event triggers,
  storage volumes, relay outputs and holiday mode.
- Camera entities for the main and sub stream, with RTSP live view and JPEG snapshots.
- Snapshot image entities, with the `update_snapshot` entity service for showing a file
  written by an automation.
- Detection binary sensors for motion, video tampering, video loss, scene change, intrusion,
  line crossing, region entrance, region exiting, alarm inputs, PIR and thermometry.
- Detection switches that enable and disable each of those detections on the device.
- Push event reception on `/api/hikvision_isapi/alert`, with automatic clearing of sensors
  when a device never reports the end of an event.
- `hikvision_isapi_event` fired on the Home Assistant bus for every alert.
- Relay output switches and a holiday mode switch on recorders.
- Storage health sensors, stream codec sensors and alarm host diagnostic sensors.
- PTZ buttons for pan, tilt, zoom and stop, plus the `ptz` service with speed, duration and
  continuous movement.
- `reboot` and `isapi_request` services.
- Diagnostics download with the discovered device data and no credentials.
- A blueprint that saves a snapshot when a detection fires.
- A test suite that runs the integration against a recorded ISAPI device, and workflows for
  tests, hassfest and HACS validation.
