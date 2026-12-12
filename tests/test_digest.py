"""The Digest header, without a server in the way."""

from __future__ import annotations

import hashlib

from custom_components.hikvision_isapi import digest

CHALLENGE = 'Digest realm="isapi", nonce="dcd98b7102dd2f0e", qop="auth", opaque="5ccc069c403ebaf9f0171e9517f40e41"'


def test_parse_challenge_reads_quoted_values():
    """A comma inside a quoted value is part of the value, not a separator."""
    params = digest.parse_challenge('Digest realm="IP Camera, front", nonce="abc", qop="auth,auth-int"')

    assert params["realm"] == "IP Camera, front"
    assert params["nonce"] == "abc"
    assert params["qop"] == "auth,auth-int"


def test_parse_challenge_ignores_another_scheme():
    """A Basic challenge is not a Digest one."""
    assert digest.parse_challenge('Basic realm="isapi"') == {}


def test_a_realm_that_is_not_utf8_is_hashed_as_bytes_and_echoed_printable():
    """The device hashes its own bytes, so the header has to use them too.

    The realm arrives carrying a lone surrogate, which cannot be encoded back
    out. The hash keeps the original byte; only the echo is replaced.
    """
    challenge = digest.parse_challenge('Digest realm="\udcb7IP Camera", nonce="abc", qop="auth"')
    header = digest.authorization(
        method="GET",
        target="/ISAPI/System/deviceInfo",
        challenge=challenge,
        username="admin",
        password="Secret123",
        nonce_count=1,
        cnonce="0123456789abcdef",
    )

    def md5(*parts: bytes) -> str:
        return hashlib.md5(b":".join(parts)).hexdigest()

    ha1 = md5(b"admin", b"\xb7IP Camera", b"Secret123")
    ha2 = md5(b"GET", b"/ISAPI/System/deviceInfo")
    expected = md5(ha1.encode(), b"abc", b"00000001", b"0123456789abcdef", b"auth", ha2.encode())

    # The line that raised UnicodeEncodeError before: the echo is encodable,
    # and the hash still matches the bytes the device sent.
    assert header.encode("utf-8").decode("utf-8") == header
    assert f'response="{expected}"' in header
    assert "qop=auth" in header
    assert "nc=00000001" in header


def test_a_challenge_without_qop_uses_the_old_response():
    """RFC 2069 firmware sends no qop and expects the short form."""
    header = digest.authorization(
        method="GET",
        target="/ISAPI/System/deviceInfo",
        challenge={"realm": "isapi", "nonce": "abc"},
        username="admin",
        password="Secret123",
        nonce_count=1,
        cnonce="0123456789abcdef",
    )

    def md5(*parts: bytes) -> str:
        return hashlib.md5(b":".join(parts)).hexdigest()

    ha1 = md5(b"admin", b"isapi", b"Secret123")
    ha2 = md5(b"GET", b"/ISAPI/System/deviceInfo")

    assert f'response="{md5(ha1.encode(), b"abc", ha2.encode())}"' in header
    assert "qop=" not in header
    assert "nc=" not in header
