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

### PTZ button speed

The four direction buttons send a unit speed: `button.py` passes `1` to `async_move_ptz`
where the service multiplies a direction by the `speed` field, default 50. On a real camera a
speed of 1 out of 100 is a creep nobody notices, so a press looks like nothing happened. The
buttons should use the same default as the service. Waiting for the movement test below, so
the fix and the movement path land together.

### PTZ hardening

PTZ movement is verified against the recorded documents and the mock device, not against a
real camera yet. The channel is known to exist on a DS-7204HQHI-K1 (`PTZCtrl/channels` lists
it), which says the endpoint answers but not that the camera moves.

The test that decides everything, run through `isapi_request` with a speed of 50:

1. `GET PTZCtrl/channels/<ch>/capabilities` — which of `momentary`, `continuous`, `absolute`
   the camera accepts.
2. `PUT PTZCtrl/channels/<ch>/momentary` with `pan 50` and an 800 ms duration.
3. If it does not move, `PUT PTZCtrl/channels/<ch>/continuous` with `pan 50`, then the same
   with zeros to stop.

Three things are waiting for that answer:

- **Fallback for firmware that rejects `momentary`.** Some builds ignore the duration or
  refuse the endpoint. When the first `momentary` write fails, retry as `continuous` and send
  the stop after the same duration, so a button press moves the camera either way.
- **Position sensor.** `PTZCtrl/channels/<ch>/status` reports where the camera is looking.
  As a sensor it would answer "did the move happen" and give automations something to check.
- **Presets.** See below; a preset button and a position sensor belong together.

### PTZ presets

The device already knows its presets; the integration only moves the camera. Reading
`PTZCtrl/channels/<ch>/presets` and exposing one button per preset would be small and useful,
and would let an automation return the camera to a known position after a detection.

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
