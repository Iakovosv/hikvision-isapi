# Coming from another Hikvision integration

This page is for someone who already has Hikvision cameras or a recorder in Home Assistant
through a different integration, and is moving to this one. It says what to expect, in the order
you will meet it.

## Why the move is usually forced

Integrations for these devices tend to stop working in one of two ways: the project stops being
maintained and a Home Assistant release changes something it depended on, or the device is newer
than the integration and answers with a document nobody expected.

Nothing here is written against another project's code — this one is built from the ISAPI
protocol and the Home Assistant developer documentation — so the two do not share an internal
model. That is the source of most of the friction below.

## Before you start

1. Write down the device address, the account and the RTSP port from the old entry's settings.
   You cannot read them once the entry is gone.
2. Open **Settings → Devices & Services → Entities**, filter by the old integration, and copy
   the list of entity ids your automations, scripts and dashboards use.
3. Note anything the old integration exposed that you actually rely on. The section below says
   what this one does not do.

## Do not run both at once

A recorder keeps a small number of alert hosts, and on some firmware exactly one. Two
integrations that both register for push events take the slot from each other on every restart,
and the symptom is sensors that work for a while and then stop. Remove the old entry before
adding this one.

If this integration finds the slot held by something else, it does not take it silently: a
repair names the address and the path that holds it, and asks first.

## What changes

| Thing | What happens |
| --- | --- |
| Entity ids | New ids, because the domain is `hikvision_isapi`. Automations, scripts, dashboards and recorder exclusions that name the old ones must be updated |
| Device names | The name the device reports about itself, unless you rename it afterwards |
| Unique ids | Not shared with any other integration, so nothing is adopted automatically |
| Camera streams | One camera entity per stream, named after the label the device gives that stream |
| Detection sensors | One per detection the device reports. The set can differ from what you had, in both directions |
| Services | `hikvision_isapi.ptz_preset` and the other services are new names |

## What may not come across

- No ANPR or licence plate attribute.
- No defocus detection or audio exception events.
- No active discovery. The device is found through a DHCP lease or added by address; there is no
  search button that probes the network.
- No two-way audio.

If something you relied on is missing, open an issue. A real use is a better argument than a
guess about what people use.

## Verifying the move

- **Push events**: on the device page the *Push events* switch should be on, and still on after a
  restart. If it flips back, the device is not accepting the alert host — see
  `docs/TROUBLESHOOTING.md`.
- **Diagnostics**: download them from the device page. They show the alarm host the device
  actually holds, which is the ground truth for whether registration worked.
- **One detection**: trigger motion in front of one camera and watch the sensor change. That
  single check exercises the device, the callback URL and the parser at once.

## If it does not work

`docs/TROUBLESHOOTING.md` first, then an issue with diagnostics attached. Every device report so
far has turned into a fix, and the fixes are recorded next to the model in
`docs/COMPATIBILITY.md`.
