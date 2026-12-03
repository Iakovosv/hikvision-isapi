# Roadmap

What is planned, in the order it makes sense to build it. This is a plan, not a promise:
items move when a device shows that the current behaviour is wrong, and an item can leave
the list when the device turns out not to support it.

## Next

### Active search with SADP

Discovery today is passive. It waits for a device to ask the DHCP server for an address,
which never happens on a device with a fixed address. Hikvision has its own protocol for the
other direction: SADP sends a probe to `239.255.255.250:37020` and every device answers with
its address, model, serial and firmware.

Scope:

- A client that sends the probe and collects the answers within a short timeout.
- `async_step_sadp` in the config flow, reachable from a *Search for devices* entry in the
  user step, listing what answered so the right one can be picked.
- A service that returns the same list, for people who want to script it.
- Tests against a recorded answer, and against a network that answers nothing.

Open questions: whether every recorder forwards the multicast to its proxy channels, and
whether the answers differ enough between firmware families to need a tolerance layer.

### PTZ hardening

`momentary` is verified on a DS-2DE2C400SCG-E running V5.7.25: `PUT PTZCtrl/channels/1/momentary`
with `pan 50` and an 800 ms duration returned `statusCode 1` and the head turned. The service
and the buttons send exactly that, so the default path is no longer a guess. That camera also
reports `zoomSupport false`, which is why the buttons now follow what the channel says it can
do instead of assuming three axes.

Three things are still open:

- **Fallback for firmware that rejects `momentary`.** Verified on one camera, not on the
  family. When the first `momentary` write fails, retry as `continuous` and send the stop after
  the same duration, so a button press moves the camera either way. No evidence yet that any
  build needs it, so it is not written.
- **Position sensor — ruled out for the tested camera.** `PTZCtrl/channels/<ch>/status`
  answers with `azimuth`, `elevation` and `absoluteZoom`, but the values stayed at `0` before
  and after a two second move on a DS-2DE2C400SCG-E, so a sensor would read zeros. Reopen this
  if a device is found whose `AbsoluteHigh` values change; the test is one
  `PUT .../momentary` followed by a `GET .../status`.
- **Preset buttons.** The `ptz_preset` service covers automations, but a device can store
  three hundred presets, so one button each would bury the device page. A select entity that
  lists the presets by name would be the better shape, once the position sensor shows which
  presets are worth naming.

## Later

### Recording state per channel

`ContentMgmt/record/status` reports whether a channel is recording. As a binary sensor it
answers a question people ask often, and it is a read with no write.

### Bandwidth and stream health

`Streaming/channels/<id>/status` carries bitrate and frame rate in some firmware. Useful as
diagnostic sensors, but the document is not consistent across families, so it needs a device
to test against first.

## Deliberately out of scope

- **Two-way audio.** The ISAPI audio endpoints differ per firmware and the Home Assistant
  side is still settling. Too much surface for the value.
- **Hik-Connect cloud.** The integration is local by design; a cloud path would change what
  the integration promises about privacy.
- **A second copy of the device in the registry.** One entry per device stays the rule; two
  entries fight over the alarm host.
- **The HACS default store.** It accepts OSI approved licences only, and this integration
  ships under PolyForm Strict. Adding it as a custom repository works normally.
