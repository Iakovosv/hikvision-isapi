"""Digest authentication for the ISAPI HTTP interface.

aiohttp's digest middleware encodes the challenge realm as strict UTF-8. Some
firmware sends a realm that is not UTF-8 at all, and a header is decoded with
surrogateescape, so that realm comes back carrying a lone surrogate and the
middleware raises UnicodeEncodeError before a single request is sent. Every
entity of that device goes unavailable and the card shows nothing, while the
RTSP stream keeps working.

The digest is therefore built here: the response is hashed from the bytes the
device actually sent, and only the echo of the realm is made printable.
"""

from __future__ import annotations

import hashlib
import re

_PARAM = re.compile(r'([A-Za-z0-9_-]+)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^,\s]+))')
_UNESCAPE = re.compile(r"\\(.)")


def _raw(value: str) -> bytes:
    """The bytes a header field arrived as.

    aiohttp decodes header values as UTF-8 with surrogateescape, so a field that
    is not UTF-8 comes back with lone surrogates. The device hashes its own
    bytes, so the hash has to use them too.
    """
    return value.encode("utf-8", "surrogateescape")


_CONTROL = {code: None for code in range(0x20)} | {0x7F: None}


def _printable(value: str) -> str:
    """A field that can go back out on the wire.

    aiohttp refuses to send a header carrying a control character, and a device
    is free to put one in a challenge field: firmware sends nonces that are not
    plain hex. The hash keeps the bytes the device sent, because that is what
    the device hashes; only the echo is stripped.
    """
    return _raw(value).decode("utf-8", "replace").translate(_CONTROL)


def _quoted(value: str) -> str:
    """A quoted-string field, escaped and free of anything the wire refuses."""
    return _printable(value).replace("\\", "\\\\").replace('"', '\\"')


def parse_challenge(header: str) -> dict[str, str]:
    """Parameters of a Digest challenge, quoted values included."""
    scheme, _, rest = header.partition(" ")
    if scheme.lower() != "digest":
        return {}
    params: dict[str, str] = {}
    for match in _PARAM.finditer(rest):
        quoted = match.group(2)
        params[match.group(1).lower()] = _UNESCAPE.sub(r"\1", quoted) if quoted is not None else match.group(3)
    return params


def authorization(
    *,
    method: str,
    target: str,
    challenge: dict[str, str],
    username: str,
    password: str,
    nonce_count: int,
    cnonce: str,
) -> str:
    """The Authorization header for one request against one challenge.

    `target` is the path and query exactly as they go on the wire, because that
    is what the device hashes.
    """
    target = target.translate(_CONTROL)
    algorithm = challenge.get("algorithm", "MD5").upper()
    hash_name = "sha256" if algorithm.startswith("SHA-256") else "md5"
    realm = _raw(challenge.get("realm", ""))
    nonce = _raw(challenge.get("nonce", ""))

    def hashed(*parts: bytes) -> str:
        return hashlib.new(hash_name, b":".join(parts)).hexdigest()

    ha1 = hashed(_raw(username), realm, _raw(password))
    if algorithm.endswith("-SESS"):
        ha1 = hashed(ha1.encode(), nonce, cnonce.encode())

    ha2 = hashed(method.encode(), target.encode())

    qop = [value.strip() for value in challenge.get("qop", "").split(",") if value.strip()]
    if "auth" in qop:
        response = hashed(ha1.encode(), nonce, f"{nonce_count:08x}".encode(), cnonce.encode(), b"auth", ha2.encode())
    else:
        response = hashed(ha1.encode(), nonce, ha2.encode())

    fields = [
        f'username="{_quoted(username)}"',
        f'realm="{_quoted(challenge.get("realm", ""))}"',
        f'nonce="{_quoted(challenge.get("nonce", ""))}"',
        f'uri="{target}"',
    ]
    if "auth" in qop:
        fields += ["qop=auth", f"nc={nonce_count:08x}", f'cnonce="{cnonce}"']
    if "opaque" in challenge:
        fields.append(f'opaque="{_printable(challenge["opaque"])}"')
    if "algorithm" in challenge:
        fields.append(f"algorithm={_printable(challenge['algorithm'])}")
    fields.append(f'response="{response}"')
    return "Digest " + ", ".join(fields)
