"""Provider-facing stdio bridge to the current run's local MCP socket."""

import os
import sys

import httpx

SOCKET_ENV = "LONORA_RUN_MCP_SOCKET"
TOKEN_ENV = "LONORA_RUN_MCP_TOKEN"


def main() -> None:
    address, token = os.environ.get(SOCKET_ENV), os.environ.get(TOKEN_ENV)
    if not address or not token:
        raise SystemExit("Lonora run connection unavailable")
    try:
        with httpx.Client(
            transport=httpx.HTTPTransport(uds=address),
            base_url="http://lonora",
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/json, text/event-stream",
            },
            timeout=None,
        ) as client:
            for line in sys.stdin.buffer:
                response = client.post(
                    "/mcp", content=line, headers={"Content-Type": "application/json"}
                )
                response.raise_for_status()
                if response.status_code != 202:
                    sys.stdout.buffer.write(response.content + b"\n")
                    sys.stdout.buffer.flush()
    except httpx.HTTPError:
        raise SystemExit("Lonora run connection closed") from None


if __name__ == "__main__":
    main()
