"""Clerk tokens stamped slightly ahead of the server clock must still verify."""

import importlib.util
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.config import settings

# conftest stubs backend.auth.verify_session_token for the whole suite, so load
# a private copy of the module to exercise the real verifier.
_spec = importlib.util.find_spec("backend.auth")
auth = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(auth)

ISSUER = "https://clerk.example.test"


@pytest.fixture
def signer(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    client = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=key.public_key())
    )
    monkeypatch.setattr(auth, "_jwks_client", lambda: client)
    monkeypatch.setattr(settings, "clerk_issuer", ISSUER)

    def sign(iat_offset_s: int) -> str:
        now = int(time.time())
        claims = {
            "sub": "user_1",
            "iss": ISSUER,
            "iat": now + iat_offset_s,
            "nbf": now + iat_offset_s,
            "exp": now + 300,
        }
        return jwt.encode(claims, key, algorithm="RS256")

    return sign


def test_token_issued_a_few_seconds_ahead_is_accepted(signer):
    assert auth.verify_session_token(signer(5)) == "user_1"


def test_token_issued_far_in_the_future_is_rejected(signer):
    with pytest.raises(auth.ClerkAuthError):
        auth.verify_session_token(signer(120))
