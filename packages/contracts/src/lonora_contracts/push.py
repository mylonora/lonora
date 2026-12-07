"""A phone's push token, registered through the owner's signed-in session (11 §8.5)."""

import re
from typing import Literal

from pydantic import Field, SecretStr, model_validator

from .domain import Contract

# Expo push tokens: ``ExponentPushToken[...]`` (older SDKs print ``ExpoPushToken[...]``).
PUSH_TOKEN = re.compile(r"Expo(?:nent)?PushToken\[[A-Za-z0-9_-]{8,200}\]")
# FCM registration tokens: url-safe characters and colons, about 160 long today.
FCM_TOKEN = re.compile(r"[A-Za-z0-9_:-]{32,4096}")
# A random id the app stores once per install; it names the device, never the owner.
DEVICE_ID = r"^[A-Za-z0-9-]{16,64}$"


class PushDeviceRegistration(Contract):
    # Expo stays the default for the v1 body until cut-over; v2 apps send "fcm".
    provider: Literal["expo", "fcm"] = "expo"
    # SecretStr: the token never appears in a repr, a log line or a validation error.
    token: SecretStr
    platform: Literal["android", "ios"]
    presentation: Literal["android_sender"] | None = None
    app_version: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def token_format(self) -> "PushDeviceRegistration":
        pattern = FCM_TOKEN if self.provider == "fcm" else PUSH_TOKEN
        if not pattern.fullmatch(self.token.get_secret_value()):
            raise ValueError("push_token_invalid")
        return self
