"""Which sites a run may reach without a review (05 §5, outbound site gate).

Trusted: sites named in the run's own task, the exact addresses its searches returned, and
hosts the run already reached after the gate let it. Kept in one row per run, so a run that
resumes in another process keeps what it learned.
"""

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from lonora_db.client import Database
from sqlalchemy import text

from .rules import MAX_FETCH_URL_LENGTH

_NAMED = re.compile(
    r"(?:https?://)?((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})\b", re.I
)


@dataclass(frozen=True)
class SiteTrust:
    hosts: frozenset[str] = frozenset()
    urls: frozenset[str] = frozenset()
    named: frozenset[str] = field(default_factory=frozenset[str])

    def trusts(self, url: str) -> bool:
        host = site_host(url)
        if host is None:
            return False
        named = any(host == name or host.endswith("." + name) for name in self.named)
        return named or host in self.hosts or _plain(url) in self.urls


def site_host(url: str) -> str | None:
    if len(url) > MAX_FETCH_URL_LENGTH:
        return None
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    return host.lower().rstrip(".") if host else None


def _plain(url: str) -> str:
    return urlsplit(url)._replace(fragment="").geturl()


def named_sites(task: str) -> frozenset[str]:
    """Hosts the owner wrote in the run's task, as written (``example.com`` covers its
    subdomains)."""
    return frozenset(match.lower().rstrip(".") for match in _NAMED.findall(task))


def site_of(tool_name: str, args: Mapping[str, Any]) -> str | None:
    """The address a site-sending call reaches, if it reaches one."""
    if tool_name in ("web_fetch", "browser_navigate", "open_path"):
        url = args.get("url")
        return url if isinstance(url, str) and url.strip() else None
    return None


def _key(run_id: str) -> str:
    return f"sites:{run_id}"


async def load_trust(db: Database, run_id: str, task: str) -> SiteTrust:
    async with db.sessions() as session:
        stored = await session.scalar(
            text("SELECT result FROM ln_effect_receipts WHERE key = :key"), {"key": _key(run_id)}
        )
    row: Mapping[str, Any] = stored or {}
    return SiteTrust(
        hosts=frozenset(row.get("hosts", [])),
        urls=frozenset(row.get("urls", [])),
        named=named_sites(task),
    )


async def trust(
    db: Database, run_id: str, *, hosts: Iterable[str] = (), urls: Iterable[str] = ()
) -> None:
    """Add hosts the run reached and addresses its searches returned."""
    added = {"hosts": sorted(set(hosts)), "urls": sorted({_plain(url) for url in urls})}
    if not added["hosts"] and not added["urls"]:
        return
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_effect_receipts (key, result, created_at)
                VALUES (:key, CAST(:added AS json), now())
                ON CONFLICT (key) DO UPDATE SET result = json_build_object(
                    'hosts', (SELECT COALESCE(json_agg(DISTINCT value), '[]') FROM (
                        SELECT json_array_elements_text(ln_effect_receipts.result->'hosts')
                        UNION SELECT json_array_elements_text(EXCLUDED.result->'hosts')) AS h(value)),
                    'urls', (SELECT COALESCE(json_agg(DISTINCT value), '[]') FROM (
                        SELECT json_array_elements_text(ln_effect_receipts.result->'urls')
                        UNION SELECT json_array_elements_text(EXCLUDED.result->'urls')) AS u(value)))"""),
            {"key": _key(run_id), "added": json.dumps(added)},
        )
