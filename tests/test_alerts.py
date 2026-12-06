"""Decoding of the pushed EventNotificationAlert documents."""

from __future__ import annotations

from custom_components.hikvision_isapi.alerts import decode_alert, unusable_alert_url

from .documents import ALERT_DOCUMENT


def test_decode_alert():
    alert = decode_alert(ALERT_DOCUMENT)
    assert alert is not None
    assert alert.event_type == "VMD"
    assert alert.state == "active"
    assert alert.channel == 1
    assert alert.serial == "DS-2CD2146G2-ISU20200101"
    assert alert.mac == "44:19:B6:00:00:02"


def test_decode_inactive_state():
    alert = decode_alert(ALERT_DOCUMENT.replace("<eventState>active</eventState>", "<eventState>inactive</eventState>"))
    assert alert is not None
    assert alert.state == "inactive"


def test_decode_duration_event():
    document = """<EventNotificationAlert><eventType>duration</eventType>
    <DurationList><Duration><relationEvent>fielddetection</relationEvent></Duration></DurationList>
    <channelID>2</channelID></EventNotificationAlert>"""
    alert = decode_alert(document)
    assert alert is not None
    assert alert.event_type == "fielddetection"
    assert alert.channel == 2


def test_decode_with_unescaped_ampersand():
    document = ALERT_DOCUMENT.replace("<macAddress>", "<ruleName>a&b</ruleName><macAddress>")
    assert decode_alert(document) is not None


def test_decode_rejects_garbage():
    assert decode_alert("not xml at all") is None
    assert decode_alert("<Other><a>1</a></Other>") is None


def test_a_local_name_is_only_refused_when_it_was_guessed():
    """A typed address is the user's call; a loopback address never works."""
    local = "http://homeassistant.local:8123/api/hikvision_isapi/alert"
    loopback = "http://127.0.0.1:8123/api/hikvision_isapi/alert"

    assert unusable_alert_url(local) == "local_name"
    assert unusable_alert_url(local, explicit=True) is None
    assert unusable_alert_url(loopback) == "loopback"
    assert unusable_alert_url(loopback, explicit=True) == "loopback"
    assert unusable_alert_url("http://192.168.1.10:8123/api/hikvision_isapi/alert") is None
