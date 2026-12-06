from typing import cast

from fastapi import Request

from ..runtime import ApiRuntime
from .owner import require_owner as require_owner


def runtime(request: Request) -> ApiRuntime:
    return cast(ApiRuntime, request.app.state.runtime)
