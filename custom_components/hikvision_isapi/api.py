"""Transport layer for the Hikvision ISAPI HTTP interface."""

from __future__ import annotations

import logging
import secrets
from http import HTTPStatus

import aiohttp
from aiohttp import hdrs
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from yarl import URL

from . import digest
from .const import DEFAULT_TIMEOUT
from .xmlutil import as_int, load

_LOGGER = logging.getLogger(__name__)

CONTENT_TYPE_XML = "application/xml"
CONTENT_TYPE_TEXT = "text/plain"


class IsapiError(Exception):
    """Base error for anything that goes wrong while talking to the device."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        sub_status: str | None = None,
        refused: bool = False,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.sub_status = sub_status
        # True when the device declined the operation itself, not the account. A
        # device that keeps one alert host slot answers with invalidOperation.
        self.refused = refused


class IsapiAuthError(IsapiError):
    """The device rejected the credentials."""


class IsapiLockedError(IsapiAuthError):
    """The account is temporarily locked after too many failed logins."""


class IsapiForbiddenError(IsapiError):
    """The account is valid but lacks the permission for this call."""


class IsapiConnectionError(IsapiError):
    """The device could not be reached."""


def _readable(headers: dict[str, str]) -> dict[str, str]:
    """Header values with their control characters spelled out, for a log line."""
    return {
        key: "".join(char if char.isprintable() else f"\\x{ord(char):02x}" for char in value)
        for key, value in headers.items()
    }


def _sub_status(body: str) -> str:
    """Extract the ISAPI sub status code from an error document."""
    try:
        data = load(body)
    except Exception:  # noqa: BLE001 - error bodies are not always valid XML
        return ""
    status = data.get("ResponseStatus") if isinstance(data, dict) else None
    if not isinstance(status, dict):
        return ""
    sub = status.get("subStatusCode", "")
    if isinstance(sub, dict):
        sub = sub.get("#text", "")
    return str(sub)


def _raise_for_response_status(path: str, document: object) -> None:
    """Turn a failure document into an error.

    Devices answer a refused write with HTTP 200 and a ResponseStatus body whose
    statusCode is anything but 1, so the transport status on its own says nothing.
    """
    status = document.get("ResponseStatus") if isinstance(document, dict) else None
    if not isinstance(status, dict):
        return
    code = as_int(status.get("statusCode"))
    if code in (None, 1):
        return
    sub = status.get("subStatusCode", "")
    if isinstance(sub, dict):
        sub = sub.get("#text", "")
    raise IsapiError(
        f"Device refused {path} (statusCode {code}, {sub or 'no sub status'})",
        sub_status=str(sub) or None,
        refused=True,
    )


class IsapiClient:
    """Small async client for the subset of ISAPI this integration needs."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        username: str,
        password: str,
        *,
        verify_ssl: bool = True,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        """Initialise the client."""
        self.hass = hass
        self.host = self._normalise(host)
        self._username = username
        self._password = password
        self._verify_ssl = verify_ssl
        self._timeout = timeout
        self._mode: str | None = None
        self._session = async_get_clientsession(hass, verify_ssl=verify_ssl)
        self._challenge: dict[str, str] = {}
        self._header_error_logged = False
        self._nonce_count = 0
        self._cnonce = secrets.token_hex(8)
        self.locked = False

    @property
    def username(self) -> str:
        """Account used for both HTTP and RTSP authentication."""
        return self._username

    @property
    def password(self) -> str:
        """Password used for both HTTP and RTSP authentication."""
        return self._password

    @staticmethod
    def _normalise(host: str) -> str:
        host = host.strip().rstrip("/")
        if not host.startswith(("http://", "https://")):
            host = f"http://{host}"
        return host

    def url(self, path: str) -> str:
        """Build an absolute ISAPI URL."""
        return f"{self.host}/ISAPI/{path.lstrip('/')}"

    async def _send(
        self,
        method: str,
        url: str,
        *,
        data: str | None = None,
        params: dict | None = None,
        challenge: dict[str, str] | None = None,
    ) -> tuple[int, bytes, str]:
        """One request, answering with status, body and the auth challenge it carried."""
        timeout = aiohttp.ClientTimeout(total=self._timeout)
        headers = {"Accept": CONTENT_TYPE_XML}
        if data is not None:
            headers["Content-Type"] = CONTENT_TYPE_XML
        auth = None
        if challenge is None:
            auth = aiohttp.BasicAuth(self._username, self._password)
        else:
            self._nonce_count += 1
            headers[hdrs.AUTHORIZATION] = digest.authorization(
                method=method,
                target=(URL(url).with_query(params) if params else URL(url)).raw_path_qs,
                challenge=challenge,
                username=self._username,
                password=self._password,
                nonce_count=self._nonce_count,
                cnonce=self._cnonce,
            )

        try:
            async with self._session.request(
                method, url, data=data, params=params, headers=headers, auth=auth, timeout=timeout
            ) as response:
                body = await response.read()
                return response.status, body, response.headers.get(hdrs.WWW_AUTHENTICATE, "")
        except (TimeoutError, aiohttp.ClientError, OSError) as err:
            raise IsapiConnectionError(f"Cannot reach {self.host}: {err}") from err
        except ValueError as err:
            # aiohttp refuses a header that carries a control character and does
            # not say which one, so name the request once and then stay quiet.
            if not self._header_error_logged:
                self._header_error_logged = True
                _LOGGER.error("Cannot send %s %s: %s. Headers: %s", method, url, err, _readable(headers))
            raise IsapiError(f"Cannot talk to {self.host}: {err}") from err
        except Exception as err:  # noqa: BLE001 - the transport must not leak
            # Anything else still belongs to this device alone. Letting it escape
            # turns one broken device into a traceback on every poll, and the
            # coordinator cannot tell an expected failure from a crash.
            _LOGGER.debug("Unexpected failure talking to %s", self.host, exc_info=True)
            raise IsapiError(f"Cannot talk to {self.host}: {err}") from err

    async def _dispatch(
        self,
        method: str,
        url: str,
        *,
        data: str | None = None,
        params: dict | None = None,
    ) -> bytes:
        challenge = self._challenge if self._mode == "digest" else None
        status, body, header = await self._send(method, url, data=data, params=params, challenge=challenge)

        # A 401 carrying a ResponseStatus document is the device rejecting the
        # credentials, not asking for Digest, so there is nothing to negotiate.
        # A 401 with a challenge is a first login or a nonce that has gone
        # stale, and either way the answer is one retry with the new challenge.
        if status == HTTPStatus.UNAUTHORIZED and not _sub_status(body.decode("utf-8", "replace")):
            fresh = digest.parse_challenge(header)
            if fresh:
                # Parallel reads meet the same challenge at the same moment. Only
                # the first of them may reset the count, or two requests would
                # carry the same nonce count and one of them would look replayed.
                if fresh != self._challenge:
                    self._challenge = fresh
                    self._nonce_count = 0
                status, body, _ = await self._send(method, url, data=data, params=params, challenge=fresh)
                if status < HTTPStatus.BAD_REQUEST:
                    self._mode = "digest"

        if status >= HTTPStatus.BAD_REQUEST:
            self._raise_for_status(status, body, url)

        if self._mode is None:
            self._mode = "basic"
        return body

    def _raise_for_status(self, status: int, body: bytes, url: str) -> None:
        text = body.decode("utf-8", errors="replace")
        sub = _sub_status(text)
        if status == HTTPStatus.UNAUTHORIZED:
            self.locked = "lock" in sub.lower()
            error = IsapiLockedError if self.locked else IsapiAuthError
            raise error(
                f"Device rejected the credentials for {url} ({sub or 'unauthorized'})",
                status=status,
                sub_status=sub,
            )
        if status == HTTPStatus.FORBIDDEN:
            raise IsapiForbiddenError(
                f"Device refused {url} ({sub or 'forbidden'})",
                status=status,
                sub_status=sub,
                # Firmware that keeps one alert host slot refuses a second entry
                # with a 403 carrying invalidOperation. Any other sub status is the
                # account, and must keep failing loudly.
                refused=sub.lower() == "invalidoperation",
            )
        raise IsapiError(f"Device returned HTTP {status} for {url} ({sub or 'error'})", status=status, sub_status=sub)

    async def get(self, path: str, **params: str) -> dict:
        """GET an ISAPI resource and parse the XML body."""
        body = await self._dispatch("GET", self.url(path), params=params or None)
        try:
            return load(body)
        except Exception as err:  # noqa: BLE001
            raise IsapiError(f"Invalid XML from {path}: {err}") from err

    async def get_text(self, path: str) -> str:
        """GET an ISAPI resource as text, without parsing."""
        body = await self._dispatch("GET", self.url(path))
        return body.decode("utf-8", errors="replace")

    async def get_bytes(self, path: str, **params: str) -> bytes:
        """GET binary content such as a JPEG snapshot."""
        return await self._dispatch("GET", self.url(path), params=params or None)

    async def put(self, path: str, data: str) -> dict:
        """PUT an XML document and parse the response."""
        body = await self._dispatch("PUT", self.url(path), data=data)
        try:
            document = load(body)
        except Exception:  # noqa: BLE001 - some devices answer with an empty body
            return {}
        _raise_for_response_status(path, document)
        return document

    async def request(self, method: str, path: str, payload: str | None = None) -> str:
        """Send an arbitrary ISAPI request and return the body as text."""
        body = await self._dispatch(method, self.path_url(path), data=payload)
        return body.decode("utf-8", errors="replace")

    def path_url(self, path: str) -> str:
        """Build an absolute URL from a path the user typed."""
        cleaned = path.strip()
        if cleaned.lower().startswith(("http://", "https://")):
            return cleaned
        cleaned = cleaned.lstrip("/")
        if cleaned.lower().startswith("isapi/"):
            cleaned = cleaned[6:]
        return self.url(cleaned)

    async def probe(self) -> dict:
        """Fetch deviceInfo, which doubles as a credentials check."""
        return await self.get("System/deviceInfo")
