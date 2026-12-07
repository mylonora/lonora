"""Secret sealing (09 §4.4): AES-256-GCM bound to the row id, legacy Fernet readable, and
broker and provider secrets closed to every reader but their own."""

import pytest
from cryptography.fernet import Fernet
from lonora_agent.tools.secrets import SecretKindForbidden, open_for
from lonora_security.secrets import SecretBox, SecretUnreadable

KEY = Fernet.generate_key().decode()


def test_secretbox_roundtrip_and_aad_swap_fails() -> None:
    box = SecretBox(KEY)
    sealed = box.seal("row-1", b"value")
    assert sealed.startswith("v2:") and "value" not in sealed
    assert box.seal("row-1", b"value") != sealed
    assert box.open("row-1", sealed) == b"value"
    with pytest.raises(SecretUnreadable):
        box.open("row-2", sealed)
    with pytest.raises(SecretUnreadable):
        SecretBox(Fernet.generate_key().decode()).open("row-1", sealed)


def test_legacy_fernet_readable_until_migrated() -> None:
    legacy = Fernet(KEY.encode()).encrypt(b"old").decode()
    assert SecretBox(KEY).open("any-row", legacy) == b"old"
    with pytest.raises(SecretUnreadable):
        SecretBox(Fernet.generate_key().decode()).open("any-row", legacy)


def test_broker_kind_forbidden_outside_trading() -> None:
    box = SecretBox(KEY)
    sealed = box.seal("row", b"broker-token")
    for kind, owner in (("broker", "trading"), ("provider", "models")):
        assert open_for(box, kind, owner, "row", sealed) == "broker-token"
        for caller in ("agent", "computer", "pages"):
            with pytest.raises(SecretKindForbidden):
                open_for(box, kind, caller, "row", sealed)
    assert open_for(box, "api_key", "agent", "row", sealed) == "broker-token"
