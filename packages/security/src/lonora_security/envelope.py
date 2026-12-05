"""Authenticated v2 storage envelopes bound to one record."""

import base64
import binascii
import os
from collections.abc import Mapping
from typing import Literal, TypedDict

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12


class SealedRecord(TypedDict):
    v: Literal[1]
    alg: Literal["AES-256-GCM"]
    ct: str


class InvalidEnvelope(ValueError):
    pass


class RecordCipher:
    def __init__(self, base64_key: str) -> None:
        try:
            key = base64.b64decode(base64_key, altchars=b"-_", validate=True)
        except (binascii.Error, ValueError):
            raise InvalidEnvelope("Invalid installation encryption key") from None
        if len(key) != 32:
            raise InvalidEnvelope("Invalid installation encryption key")
        self._cipher = AESGCM(key)

    def seal(self, plaintext: bytes, record_id: str) -> SealedRecord:
        nonce = os.urandom(_NONCE_BYTES)
        encrypted = self._cipher.encrypt(nonce, plaintext, record_id.encode())
        return {
            "v": 1,
            "alg": "AES-256-GCM",
            "ct": base64.urlsafe_b64encode(nonce + encrypted).decode(),
        }

    def open(self, envelope: Mapping[str, object], record_id: str) -> bytes:
        ciphertext = envelope.get("ct")
        if (
            set(envelope) != {"v", "alg", "ct"}
            or type(envelope.get("v")) is not int
            or envelope["v"] != 1
            or envelope["alg"] != "AES-256-GCM"
            or not isinstance(ciphertext, str)
        ):
            raise InvalidEnvelope("Invalid encrypted record envelope")
        try:
            encoded = base64.b64decode(ciphertext, altchars=b"-_", validate=True)
            return self._cipher.decrypt(
                encoded[:_NONCE_BYTES], encoded[_NONCE_BYTES:], record_id.encode()
            )
        except (binascii.Error, InvalidTag, ValueError):
            raise InvalidEnvelope("Invalid encrypted record envelope") from None
