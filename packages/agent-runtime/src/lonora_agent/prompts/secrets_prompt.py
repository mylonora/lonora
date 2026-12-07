# Derived from Rakazo (Apache-2.0): packages/adapters/src/tools/builtin-conversation.tool-definition.ts
"""Texts of the secret tools (09 §4.4) and their results."""

REQUEST_SECRET = (
    "Ask the user to type a secret value, such as an API key, into a secure form. The value "
    "is saved under name and never appears in this conversation: you get back only the name. "
    "Give origin (https://host) and header to save an API credential that secret_request "
    "sends to that origin; leave origin out to save a command variable that shell commands "
    "receive as the environment variable name. Set one_time_code for a sign-in code. Say in "
    "purpose why you need it. Never ask for a secret in chat."
)
REQUEST_SECRET_NAME = (
    "The secret's name: capital letters, digits and underscores, starting with a letter, "
    "such as GITHUB_TOKEN."
)
REQUEST_SECRET_PURPOSE = "Why you need the value, shown to the user beside the form."
REQUEST_SECRET_ORIGIN = "For an API credential: the https origin it may be sent to."
REQUEST_SECRET_HEADER = (
    "How secret_request sends an API credential: bearer (Authorization: Bearer), header (the "
    "value in the header named name) or basic (Authorization: Basic)."
)
REQUEST_SECRET_HEADER_KIND = "bearer, header or basic."
REQUEST_SECRET_HEADER_NAME = "The header name, for kind header."
REQUEST_SECRET_ONE_TIME_CODE = "True for a one-time sign-in code."
GENERATE_SECRET = (
    "Generate a strong random value, such as a new password or key, and save it under name as "
    "a command variable. You get back only the name; shell commands receive the value as the "
    "environment variable name."
)
GENERATE_SECRET_LENGTH = "How many characters (16 to 128)."
GENERATE_SECRET_ALPHABET = "The characters to draw from; letters and digits by default."
LIST_SECRETS = (
    "List the secrets you can use: each name, whether it is an API credential (with the "
    "origin it may be sent to) or a command variable, and whether it belongs to you or the "
    "whole space. Values are never shown."
)
SECRET_REQUEST = (
    "Make an HTTPS request with a saved API credential without reading it. Lonora adds the "
    "credential's header and sends the request only to the credential's saved origin. "
    "Redirects are not followed: a redirect comes back with its location. The response body "
    "is capped at 1 MB and any echo of the credential is redacted."
)
SECRET_REQUEST_NAME = "The saved API credential's name, from list_secrets."
SECRET_REQUEST_URL = "The full https URL on the credential's origin."
SECRET_REQUEST_METHOD = "The HTTP method."
SECRET_REQUEST_HEADERS = "Other request headers; the credential header is added for you."
SECRET_REQUEST_BODY = "The request body, as text."
FORGET_SECRET = (
    "Delete a saved API credential or command variable, yours or the space's. It cannot be "
    "undone; the user has to enter the value again to use it later."
)
FORGET_SECRET_NAME = "The secret's name, from list_secrets."

WAITING_FOR_SECRET = "Waiting for the user to enter the secret."
REQUEST_SECRET_BAD_NAME = "Use a name of capital letters, digits and underscores."
REQUEST_SECRET_BAD_ORIGIN = "Give the origin as https://host, without a path."
SECRET_UNKNOWN = "No secret with that name is available to you. Use list_secrets."
SECRET_NOT_API_KEY = "That secret is a command variable; secret_request only sends API credentials."
SECRET_ORIGIN_MISMATCH = "That credential may only be sent to {origin}."
SECRET_URL_REFUSED = "Use an https URL without user info or a fragment."
SECRET_HOST_DENIED = "Requests to broker hosts are not allowed; use the trading tools."
SECRET_REQUEST_FAILED = "The request failed: {error}."
SECRET_FORGOTTEN = "Forgot {name}."
SECRET_UNREADABLE = "That secret can no longer be read; ask the user to enter it again."
