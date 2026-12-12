# Roadmap

What is planned, in the order it makes sense to build it. This is a plan, not a promise:
items move when a device shows that the current behaviour is wrong, and an item can leave
the list when the device turns out not to support it.

## Next

### See a device's alerts arrive

The alert host is written, read back, and since 0.6.11 corrected when a device keeps it on the
wrong port. What has not been seen end to end is a device posting to it: on a DS-2CD2387G2-LU
on V5.7.19 the host is right — address, path and port 8123 — and the detection sensors still
stay clear.

0.6.12 records the last notification the endpoint received, so the next report answers what the
last one could not: nothing arrived, or something arrived that no camera recognises. The answer
decides whether this is a device setting, a route, or an event type missing from `EVENT_KINDS`.

A second report showed something else: an entry whose device held no host was claiming alerts
that a neighbour posted, because both devices report channel 1. 0.6.13 routes an alert by the
serial it carries, so a camera that never registered now says `unavailable` instead of a calm.
What remains is the registration itself on a DS-2CD2347G3-LIS2UY/SL on V5.8.30, and `alarm_hosts`
in diagnostics is what says whether the device keeps nothing or holds someone else's entry.

Do not add a polling fallback for detection state in the meantime. There is nothing to poll,
and a guess that answers `off` hides the problem instead of reporting it.

### Confirm the alert host on firmware with one slot

0.6.6 covers what a DS-7608NXI-K2 on V4.83.013 does: the `403` with `invalidOperation` on a
second entry, the empty list answered `statusCode 1` and ignored, and the switch that could
not retry. The writes are covered by tests against a device that behaves that way; the
hardware is not.

Still open:

- A bench run of the three scenarios on that NVR, which the reporter offered.
- The entry another tool registered when it is the only one in the slot. It is no longer
  overwritten: a repair names it and a button takes it. Whether users find that repair or
  find it in the way is unknown until someone meets it.
- Whether the model reports a host limit anywhere. Its `httpHosts/capabilities` answers
  `notSupport`, so the refusal itself is the only signal the integration has.


### Active search with SADP — not planned, demand unmeasured

Discovery today is passive. It waits for a device to ask the DHCP server for an address,
which never happens on a device with a fixed address. Hikvision has its own protocol for the
other direction: SADP sends a probe to `239.255.255.250:37020` and every device answers with
its address, model, serial and firmware.

It stays unbuilt for three reasons. Home Assistant has no native path for it, so the
integration would carry its own undocumented multicast probe, which dies in a container
without host networking and across a VLAN. The payoff is one-off: only the first setup of a
device with a fixed address. And a discovery that returns a device the integration then
cannot authenticate reads as our bug.

No issue in this repository has asked for it. Before building it, ask in the release notes
whether anyone needs it; if the answers stay quiet, the item leaves the list.

Scope, if it is ever built:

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
- **Position sensor — shipped, off by default.** `sensor.<camera>_ptz_position` reads
  `azimuth`, `elevation` and `absoluteZoom` and starts disabled, because the tested
  DS-2DE2C400SCG-E answered zeros whatever the head did. What would improve it: a unit that can
  be checked against a known heading, so the raw numbers stop needing a note.
- **Preset buttons.** The `ptz_preset` service covers automations, but a device can store
  three hundred presets, so one button each would bury the device page. A select entity that
  lists the presets by name would be the better shape, once the position sensor shows which
  presets are worth naming.

## Later

### An empty channel, and the warning it costs

A DVR with more channels than cameras answers `notSupport` for the streams of a channel with
nothing on it. Keeping the entity is right; warning about it on every restart is noise, and on
an Embedded Net DVR with two cameras it costs 6.7 s of setup, because each empty channel is
asked three times.

Not worth a release on its own. When something else is being cut: ask once, stop at
`notSupport`, log that case at debug, and keep `warning` for a timeout or a `403` — there the
channel exists and the device refuses to describe it. The entities do not change.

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
