# Changelog

All notable changes to this integration are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[semantic versioning](https://semver.org/).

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
