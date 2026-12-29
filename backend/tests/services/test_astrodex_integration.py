"""The shared HMAC contract with MyAstroBoard: handoff tokens and the
enhanced-upload signature."""

from __future__ import annotations

import time

import pytest

from app.exceptions import UnauthorizedError
from app.services.astrodex_integration import (
    _b64url_decode,
    _b64url_encode,
    canonical_json,
    decode_handoff_claims,
    enhanced_signing_input,
    sign_enhanced_upload,
    sign_handoff,
    verify_handoff,
)

_SECRET = "s" * 64

# One fixed return and its two signatures. The expected values were computed with
# openssl from the formula in docs/API.md, not with this code.
_PAYLOAD = {
    "parameters": {"look": {"name": "none"}, "contrast": 1.2},
    "myastroshine_version": "0.7.0",
}
_IMAGE = b"image-bytes"
# Claims {"kid":"mas_1wZcTkdO","sig":2}, then the same without "sig"
_TOKEN_V2 = "eyJraWQiOiJtYXNfMXdaY1RrZE8iLCJzaWciOjJ9.c2lnbmF0dXJl"
_TOKEN_V1 = "eyJraWQiOiJtYXNfMXdaY1RrZE8ifQ.c2lnbmF0dXJl"
_SIGNATURE_V2 = "v2=5fb13708dd07dab8efa83bd7678148ab7098a1f1f434da83d3771150fb604b7c"
_SIGNATURE_V1 = "sha256=c680922fad9f20b548242da05564cad23f5042ccfe90d9825d0afec758d5315a"


def _claims(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "kid": "mas_1wZcTkdO",
        "callback_base": "https://astro.example.test",
        "item_id": "item-1",
        "picture_id": "pic-1",
        "user_id": "user-1",
        "iat": int(time.time()),
        "exp": int(time.time()) + 3600,
        "jti": "abc123",
    }
    base.update(overrides)
    return base


def test_canonical_json_is_sorted_and_compact() -> None:
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_handoff_round_trip_returns_the_claims() -> None:
    """A token from sign_handoff verifies and yields the original claims."""
    claims = _claims()
    token = sign_handoff(claims, _SECRET)

    verified = verify_handoff(token, _SECRET)

    assert verified["item_id"] == "item-1"
    assert verified["callback_base"] == "https://astro.example.test"


def test_verify_handoff_rejects_a_wrong_secret() -> None:
    token = sign_handoff(_claims(), _SECRET)
    with pytest.raises(UnauthorizedError, match="signature"):
        verify_handoff(token, "x" * 64)


def test_verify_handoff_rejects_a_tampered_payload() -> None:
    token = sign_handoff(_claims(), _SECRET)
    payload_segment, _, signature_segment = token.partition(".")
    forged = sign_handoff(_claims(item_id="other"), _SECRET).partition(".")[0]
    with pytest.raises(UnauthorizedError):
        verify_handoff(f"{forged}.{signature_segment}", _SECRET)
    assert payload_segment  # (sanity: the original had a payload segment)


def test_verify_handoff_rejects_an_expired_token() -> None:
    token = sign_handoff(_claims(exp=int(time.time()) - 1), _SECRET)
    with pytest.raises(UnauthorizedError, match="expired"):
        verify_handoff(token, _SECRET)


def test_verify_handoff_rejects_a_malformed_token() -> None:
    with pytest.raises(UnauthorizedError, match="Malformed"):
        verify_handoff("not-a-token", _SECRET)


def test_decode_claims_does_not_verify_but_reads_routing_fields() -> None:
    """decode_handoff_claims exposes kid/callback_base before the key is known."""
    token = sign_handoff(_claims(), "some-other-secret")
    claims = decode_handoff_claims(token)
    assert claims["kid"] == "mas_1wZcTkdO"
    assert claims["callback_base"] == "https://astro.example.test"


def test_decode_claims_rejects_a_token_with_no_separator() -> None:
    with pytest.raises(UnauthorizedError, match="Malformed"):
        decode_handoff_claims("no-dot-here")


def test_decode_claims_rejects_a_payload_that_is_not_valid_json() -> None:
    bad_payload = _b64url_encode(b"not json {")
    with pytest.raises(UnauthorizedError, match="Malformed"):
        decode_handoff_claims(f"{bad_payload}.sig")


def test_decode_claims_rejects_a_payload_that_is_not_a_json_object() -> None:
    array_payload = _b64url_encode(b"[1, 2, 3]")
    with pytest.raises(UnauthorizedError, match="Malformed"):
        decode_handoff_claims(f"{array_payload}.sig")


@pytest.mark.parametrize("segment", ["!!!not-base64!!!", "a!b!c!d!", "YWJj!", "YW Jj"])
def test_b64url_decode_rejects_invalid_base64(segment: str) -> None:
    """A segment with characters outside the URL-safe alphabet is rejected, not
    decoded with those characters silently dropped."""
    with pytest.raises(UnauthorizedError, match="Malformed"):
        _b64url_decode(segment)


def test_b64url_decode_accepts_url_safe_alphabet_without_padding() -> None:
    """The ``-`` and ``_`` characters decode, and the stripped padding is restored."""
    assert _b64url_decode("-_8") == b"\xfb\xff"
    assert _b64url_decode("YWJjZA") == b"abcd"


@pytest.mark.parametrize(
    ("token", "expected"), [(_TOKEN_V2, _SIGNATURE_V2), (_TOKEN_V1, _SIGNATURE_V1)]
)
def test_enhanced_signature_matches_the_documented_formula(token: str, expected: str) -> None:
    """Each version gives the value computed outside this code."""
    assert sign_enhanced_upload(_PAYLOAD, _IMAGE, _SECRET, token) == expected


@pytest.mark.parametrize("token", [_TOKEN_V2, _TOKEN_V1])
def test_enhanced_signature_covers_the_payload_and_the_image(token: str) -> None:
    """In both versions, another image or other parameters change the signature."""
    header = sign_enhanced_upload(_PAYLOAD, _IMAGE, _SECRET, token)
    assert sign_enhanced_upload(_PAYLOAD, b"other-bytes", _SECRET, token) != header
    assert sign_enhanced_upload({"parameters": {}}, _IMAGE, _SECRET, token) != header


def test_only_the_second_signature_version_covers_the_handoff() -> None:
    """Two handoffs that differ by their ``jti`` alone share a version 1 signature,
    never a version 2 one."""

    def sign(**claims: object) -> str:
        return sign_enhanced_upload(_PAYLOAD, _IMAGE, _SECRET, sign_handoff(claims, _SECRET))

    assert sign(jti="first") == sign(jti="second")
    assert sign(jti="first", sig=2) != sign(jti="second", sig=2)


@pytest.mark.parametrize(
    ("claims", "scheme"),
    [
        ({}, "sha256"),
        ({"sig": 0}, "sha256"),
        ({"sig": 1}, "sha256"),
        ({"sig": None}, "sha256"),
        ({"sig": "2"}, "sha256"),
        ({"sig": True}, "sha256"),
        ({"sig": 2}, "v2"),
        ({"sig": 3}, "v2"),
    ],
)
def test_the_handoff_picks_the_signature_version(claims: dict[str, object], scheme: str) -> None:
    """Only an integer ``sig`` of 2 or more asks for version 2."""
    token = sign_handoff(_claims(**claims), _SECRET)
    header = sign_enhanced_upload(_PAYLOAD, _IMAGE, _SECRET, token)
    assert header.partition("=")[0] == scheme


def test_enhanced_signing_input_is_stable_across_payload_key_order() -> None:
    a = enhanced_signing_input({"a": 1, "b": 2}, b"x")
    b = enhanced_signing_input({"b": 2, "a": 1}, b"x")
    assert a == b
