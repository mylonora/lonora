"""Which API shapes a client reads: protocol 2 says so in a header; the shipped app does not."""

from fastapi import Request
from lonora_contracts.threads import PROTOCOL_HEADER


def protocol_2(request: Request) -> bool:
    return request.headers.get(PROTOCOL_HEADER) == "2"
