"""The real HTTP client, against a real HTTP server.

The rest of the suite swaps the client for a fake, so this module is what proves that
`api.py` actually speaks to a device: Basic authentication, the Digest challenge, the
error mapping and the binary snapshot path.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re

import pytest
import pytest_socket
from aiohttp import web

from custom_components.hikvision_isapi.api import (
    IsapiAuthError,
    IsapiClient,
    IsapiConnectionError,
    IsapiError,
    IsapiForbiddenError,
    IsapiLockedError,
)


@pytest.fixture(autouse=True)
def _listen_on_loopback():
    """The Home Assistant test harness blocks sockets; these tests need one."""
    pytest_socket.enable_socket()
    yield


DEVICE_INFO = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceInfo version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <deviceName>Test NVR</deviceName>
  <deviceType>NVR</deviceType>
  <model>DS-7608NXI</model>
  <serialNumber>DS-7608NXI0120260101</serialNumber>
  <firmwareVersion>V4.30.000</firmwareVersion>
</DeviceInfo>
"""

JPEG = b"\xff\xd8\xff\xe0" + b"jpeg-payload" + b"\xff\xd9"

USERNAME = "admin"
PASSWORD = "Secret123"

_PARAM = re.compile(r'(\w+)=("([^"]*)"|[^,]+)')


def _digest_expected(method: str, uri: str, params: dict[str, str]) -> str:
    def md5(value: str) -> str:
        return hashlib.md5(value.encode()).hexdigest()

    ha1 = md5(f"{USERNAME}:{params['realm']}:{PASSWORD}")
    ha2 = md5(f"{method}:{uri}")
    return md5(f"{ha1}:{params['nonce']}:{params['nc']}:{params['cnonce']}:{params['qop']}:{ha2}")


def _parse_digest(header: str) -> dict[str, str]:
    """Split a Digest header into parameters, quoted or not."""
    return {key: (inner or raw.strip()) for key, raw, inner in _PARAM.findall(header)}


def _basic_ok(header: str) -> bool:
    if not header.startswith("Basic "):
        return False
    try:
        user, _, password = base64.b64decode(header[6:]).decode().partition(":")
    except Exception:  # noqa: BLE001 - a malformed header is simply not valid auth
        return False
    return (user, password) == (USERNAME, PASSWORD)


@web.middleware
async def basic_auth(request: web.Request, handler):
    if not _basic_ok(request.headers.get("Authorization", "")):
        return web.Response(status=401, text="unauthorized")
    return await handler(request)


@web.middleware
async def digest_auth(request: web.Request, handler):
    header = request.headers.get("Authorization", "")
    if header.startswith("Digest "):
        params = _parse_digest(header[7:])
        if params.get("response") == _digest_expected(request.method, request.path, params):
            return await handler(request)
    return web.Response(
        status=401,
        headers={"WWW-Authenticate": 'Digest realm="isapi", nonce="dcd98b7102dd2f0e", qop="auth"'},
        text="unauthorized",
    )


@web.middleware
async def digest_only(request: web.Request, handler):
    """Refuse Basic outright, the way a hardened device does."""
    return await digest_auth(request, handler)


async def _device_info(_request: web.Request) -> web.Response:
    return web.Response(text=DEVICE_INFO, content_type="application/xml")


async def _snapshot(_request: web.Request) -> web.Response:
    return web.Response(body=JPEG, content_type="image/jpeg")


async def _forbidden(_request: web.Request) -> web.Response:
    return web.Response(
        status=403,
        text="<ResponseStatus><subStatusCode>noPermission</subStatusCode></ResponseStatus>",
        content_type="application/xml",
    )


async def _not_found(_request: web.Request) -> web.Response:
    return web.Response(
        status=404,
        text="<ResponseStatus><subStatusCode>notSupport</subStatusCode></ResponseStatus>",
        content_type="application/xml",
    )


async def _locked(_request: web.Request) -> web.Response:
    return web.Response(
        status=401,
        text="<ResponseStatus><subStatusCode>locked</subStatusCode></ResponseStatus>",
        content_type="application/xml",
    )


async def _echo_put(request: web.Request) -> web.Response:
    body = await request.text()
    return web.Response(text=f"<Echo><received>{len(body)}</received></Echo>", content_type="application/xml")


async def _refusing_put(_request: web.Request) -> web.Response:
    """A write the device answers with 200 and a failure document."""
    return web.Response(
        text=(
            '<ResponseStatus version="1.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
            "<requestURL>/ISAPI/Event/notification/httpHosts</requestURL>"
            "<statusCode>4</statusCode><statusString>Invalid Operation</statusString>"
            "<subStatusCode>invalidOperation</subStatusCode><MErrCode>1073741830</MErrCode></ResponseStatus>"
        ),
        content_type="application/xml",
    )


async def _accepting_put(_request: web.Request) -> web.Response:
    """A write the device answers with the same document, statusCode 1."""
    return web.Response(
        text=(
            '<ResponseStatus version="1.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
            "<statusCode>1</statusCode><statusString>OK</statusString></ResponseStatus>"
        ),
        content_type="application/xml",
    )


def _app(middleware) -> web.Application:
    app = web.Application(middlewares=[middleware])
    app.router.add_get("/ISAPI/System/deviceInfo", _device_info)
    app.router.add_get("/ISAPI/Streaming/channels/101/picture", _snapshot)
    app.router.add_get("/ISAPI/System/IO/outputs", _forbidden)
    app.router.add_get("/ISAPI/System/missing", _not_found)
    app.router.add_get("/ISAPI/System/locked", _locked)
    app.router.add_put("/ISAPI/System/Holidays", _echo_put)
    app.router.add_put("/ISAPI/Event/notification/httpHosts", _refusing_put)
    app.router.add_put("/ISAPI/System/reboot", _accepting_put)
    return app


@pytest.fixture
async def basic_server(aiohttp_server):
    """A device that accepts Basic authentication."""
    return await aiohttp_server(_app(basic_auth))


@pytest.fixture
async def digest_server(aiohttp_server):
    """A device that only accepts Digest authentication."""
    return await aiohttp_server(_app(digest_only))


def _client(hass, server, password: str = PASSWORD) -> IsapiClient:
    return IsapiClient(hass, f"http://{server.host}:{server.port}", USERNAME, password)


async def test_get_parses_the_document(hass, basic_server):
    """A Basic device answers, and the XML is parsed."""
    client = _client(hass, basic_server)

    data = await client.get("System/deviceInfo")

    assert data["DeviceInfo"]["serialNumber"] == "DS-7608NXI0120260101"
    assert client._mode == "basic"


async def test_digest_is_negotiated_after_a_challenge(hass, digest_server):
    """A Digest only device is reached without the caller asking for it."""
    client = _client(hass, digest_server)

    data = await client.get("System/deviceInfo")

    assert data["DeviceInfo"]["model"] == "DS-7608NXI"
    assert client._mode == "digest"


async def test_digest_is_remembered_between_requests(hass, digest_server):
    """The second call goes straight to the Digest session."""
    client = _client(hass, digest_server)
    await client.get("System/deviceInfo")

    await client.get("System/deviceInfo")

    assert client._mode == "digest"


async def test_wrong_password_raises_auth_error(hass, basic_server):
    """A rejected password is an auth error, not a generic failure."""
    client = _client(hass, basic_server, password="wrong")

    with pytest.raises(IsapiAuthError):
        await client.get("System/deviceInfo")


async def test_locked_account_is_reported_as_locked(hass, basic_server):
    """A device that says the account is locked is reported as such."""
    client = _client(hass, basic_server)

    with pytest.raises(IsapiLockedError):
        await client.get("System/locked")

    assert client.locked is True


async def test_forbidden_is_its_own_error(hass, basic_server):
    """403 carries the sub status so the log says what is missing."""
    client = _client(hass, basic_server)

    with pytest.raises(IsapiForbiddenError) as caught:
        await client.get("System/IO/outputs")

    assert caught.value.status == 403
    assert caught.value.sub_status == "noPermission"


async def test_unknown_endpoint_carries_the_sub_status(hass, basic_server):
    """404 is a plain error with the device sub status attached."""
    client = _client(hass, basic_server)

    with pytest.raises(IsapiError) as caught:
        await client.get("System/missing")

    assert caught.value.sub_status == "notSupport"


async def test_snapshot_bytes_are_not_parsed_as_xml(hass, basic_server):
    """Binary content survives the round trip untouched."""
    client = _client(hass, basic_server)

    body = await client.get_bytes("Streaming/channels/101/picture")

    assert body == JPEG


async def test_put_parses_the_answer(hass, basic_server):
    """A write returns the document the device sent back."""
    client = _client(hass, basic_server)

    payload = "<Holiday><enabled>true</enabled></Holiday>"

    data = await client.put("System/Holidays", payload)

    assert data["Echo"]["received"] == str(len(payload))


async def test_put_raises_when_the_device_reports_a_failure(hass, basic_server):
    """A refusal that arrives as HTTP 200 with statusCode 4 is still a failure."""
    client = _client(hass, basic_server)

    with pytest.raises(IsapiError) as caught:
        await client.put("Event/notification/httpHosts", "<HttpHostNotificationList/>")

    assert caught.value.sub_status == "invalidOperation"


async def test_put_accepts_a_status_document_that_says_ok(hass, basic_server):
    """statusCode 1 is the device agreeing, not an error."""
    client = _client(hass, basic_server)

    data = await client.put("System/reboot", "<Reboot><mode>full</mode></Reboot>")

    assert data["ResponseStatus"]["statusString"] == "OK"


async def test_request_accepts_a_bare_path(hass, basic_server):
    """The service path may omit the ISAPI prefix."""
    client = _client(hass, basic_server)

    text = await client.request("GET", "/System/deviceInfo")

    assert "DS-7608NXI0120260101" in text


async def test_request_accepts_a_full_url(hass, basic_server):
    """A pasted URL is used as it is."""
    client = _client(hass, basic_server)

    text = await client.request("GET", f"http://{basic_server.host}:{basic_server.port}/ISAPI/System/deviceInfo")

    assert "DS-7608NXI0120260101" in text


# Firmware sends challenge fields a header cannot carry back out: 0xB7 is not
# valid UTF-8, and a nonce may hold a byte no header may contain at all.
_NOT_UTF8_REALM = b"\xb7IP Camera"
_CONTROL_NONCE = b"ab\x0bcd"
_NONCE = b"dcd98b7102dd2f0e"


def _challenge(realm: bytes, nonce: bytes) -> bytes:
    return b'Digest qop="auth", realm="' + realm + b'", nonce="' + nonce + b'", stale="FALSE"'


def _expected(method: bytes, params: dict[str, bytes], realm: bytes, nonce: bytes) -> bytes:
    """What the device expects, hashed from the bytes it actually sent."""

    def md5(*parts: bytes) -> bytes:
        return hashlib.md5(b":".join(parts)).hexdigest().encode()

    ha1 = md5(USERNAME.encode(), realm, PASSWORD.encode())
    ha2 = md5(method, params["uri"])
    return md5(ha1, nonce, params["nc"], params["cnonce"], b"auth", ha2)


async def _strict_device(seen: list[tuple[str, str]], realm: bytes, nonce: bytes):
    """A raw server, because aiohttp will not put these bytes in a header itself."""
    challenge = _challenge(realm, nonce)

    async def handle(reader, writer):
        raw = await reader.readuntil(b"\r\n\r\n")
        lines = raw.decode("latin-1").split("\r\n")
        method, target, _ = lines[0].split(" ")
        header = ""
        for line in lines[1:]:
            if line.lower().startswith("authorization:"):
                header = line.split(":", 1)[1].strip()
        seen.append((method, header))

        accepted = False
        if header.startswith("Digest "):
            params = {key: value.encode() for key, value in _parse_digest(header[7:]).items()}
            accepted = params.get("uri") == target.encode() and params.get("response") == _expected(
                method.encode(), params, realm, nonce
            )

        if accepted:
            body = DEVICE_INFO.encode()
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/xml\r\nConnection: close\r\n"
                b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
            )
        else:
            writer.write(
                b"HTTP/1.1 401 Unauthorized\r\nConnection: close\r\n"
                b"WWW-Authenticate: " + challenge + b"\r\nContent-Length: 0\r\n\r\n"
            )
        await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", 0)


async def test_a_realm_that_is_not_utf8_still_authenticates(hass):
    """A device whose realm is not UTF-8 must not take every entity down.

    aiohttp's digest middleware encodes the realm as strict UTF-8, so a realm
    carrying a byte that is not valid UTF-8 raised UnicodeEncodeError before a
    single request was sent: the device answered nothing, every coordinator
    entity went unavailable, and the card stayed grey until a reload.
    """
    seen: list[tuple[str, str]] = []
    server = await _strict_device(seen, _NOT_UTF8_REALM, _NONCE)
    port = server.sockets[0].getsockname()[1]
    client = IsapiClient(hass, f"http://127.0.0.1:{port}", USERNAME, PASSWORD)
    try:
        data = await client.get("System/deviceInfo")
        assert data["DeviceInfo"]["model"] == "DS-7608NXI"
        assert client._mode == "digest"

        # A query string is part of what the device hashes, so a still asked for
        # at a size has to carry the same target in the header and on the wire.
        await client.get("System/deviceInfo", width="480", height="270")
    finally:
        server.close()
        await server.wait_closed()

    assert [header.startswith("Digest ") for _, header in seen] == [False, True, True]


async def test_a_nonce_with_a_control_character_still_authenticates(hass):
    """A nonce may carry a byte no header may hold.

    aiohttp refuses to send a header with a control character, so echoing such a
    nonce back verbatim raised ValueError before the request left: every entity
    went unavailable and only the stream kept working. The echo is stripped, the
    hash keeps the bytes the device sent.
    """
    seen: list[tuple[str, str]] = []
    server = await _strict_device(seen, b"IP Camera(FW455)", _CONTROL_NONCE)
    port = server.sockets[0].getsockname()[1]
    client = IsapiClient(hass, f"http://127.0.0.1:{port}", USERNAME, PASSWORD)
    try:
        data = await client.get("System/deviceInfo")
        assert data["DeviceInfo"]["model"] == "DS-7608NXI"
        assert client._mode == "digest"
    finally:
        server.close()
        await server.wait_closed()

    assert [header.startswith("Digest ") for _, header in seen] == [False, True]
    # aiohttp 3.14 refuses to send any of these, and says so only at send time.
    assert not [char for _, header in seen for char in header if ord(char) < 0x20 or ord(char) == 0x7F]


async def test_unreachable_device_raises_connection_error(hass):
    """A closed port is a connection error, not a timeout in the event loop."""
    client = IsapiClient(hass, "http://127.0.0.1:1", USERNAME, PASSWORD)

    with pytest.raises(IsapiConnectionError):
        await client.get("System/deviceInfo")
