"""PostgreSQL watch processing never renews delayed quote/candle evidence."""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from check_streaming import Fixture, simulation_instrument
from lonora_contracts.domain import utcnow
from lonora_contracts.market import Candle, Quote
from lonora_db.schema import MarketWatchRow
from lonora_market.watchers import check_watches


async def main() -> None:
    f = await Fixture().open()
    connection_id = ""
    try:
        agent = await f.agent("Source-time expiry")
        thread = await f.conversation(agent)
        connection_id = (
            await f.request(
                "POST",
                "/trading/connections",
                {
                    "provider": "simulation",
                    "account_id": uuid4().hex,
                    "enabled": True,
                },
            )
        )["id"]
        services = f.runtime.services(f.owner)
        evidence_time = utcnow() - timedelta(seconds=20)
        configs = [
            ("EURUSDm", "1m", {"id": "level", "kind": "level", "level": "100"}),
            ("BTCUSDm", "1m", {"id": "doji", "kind": "candle", "pattern": "doji"}),
        ]
        instruments = [simulation_instrument(symbol) for symbol, _, _ in configs]
        quotes = {
            symbol: Quote(
                symbol=symbol,
                bid=Decimal(101),
                ask=Decimal(102),
                observed_at=evidence_time,
                source="broker-delayed",
            )
            for symbol, _, _ in configs
        }
        candles = {
            symbol + ":" + timeframe: [
                Candle(
                    symbol=symbol,
                    timeframe=timeframe,
                    time=evidence_time - timedelta(minutes=1),
                    open=Decimal(100),
                    high=Decimal(102),
                    low=Decimal(98),
                    close=Decimal(100),
                ).model_dump(mode="json")
            ]
            for symbol, timeframe, _ in configs
        }
        await f.request(
            "POST",
            f"/trading/connections/{connection_id}/simulation",
            {
                "snapshot": {
                    "currency": "USD",
                    "balance": "10000",
                    "instruments": instruments,
                    "quotes": {
                        symbol: quote.model_dump(mode="json") for symbol, quote in quotes.items()
                    },
                    "candles": candles,
                }
            },
        )
        for symbol, timeframe, detector in configs:
            watch = await f.request(
                "POST",
                "/watches",
                {
                    "agent_id": agent["id"],
                    "thread_id": thread["id"],
                    "payload": {
                        "kind": "dynamic",
                        "account_id": connection_id,
                        "symbol": symbol,
                        "timeframe": timeframe,
                        "detector": detector,
                        "confirmation_ttl_seconds": 5,
                        "prompt": "Inspect source evidence",
                    },
                },
            )
            assert await check_watches(f.runtime.db, services.brokers, owner_id=f.owner) == 0
            async with f.runtime.db.sessions() as session:
                row = await session.get(MarketWatchRow, watch["id"])
                assert row and row.state.get("lifecycle") == "expired", row.state if row else None
                assert row.state["lifecycle_reason"] == "watch_confirmation_expired"
                expiry = row.state["confirmation_valid_until"]
                assert expiry == (evidence_time + timedelta(seconds=5)).isoformat()
                assert (
                    datetime.fromisoformat(row.state["observation"]["observed_at"]) == evidence_time
                )
            # The next invocation reloads all state from PostgreSQL. An expired
            # watch stays expired even if a newer source packet is available.
            fresh = quotes[symbol].model_copy(update={"observed_at": utcnow()})
            assert (
                await check_watches(
                    f.runtime.db,
                    services.brokers,
                    owner_id=f.owner,
                    connection_id=connection_id,
                    price_update=fresh,
                )
                == 0
            )
            async with f.runtime.db.sessions() as session:
                row = await session.get(MarketWatchRow, watch["id"])
                assert row and row.state["confirmation_valid_until"] == expiry
        print(
            "PASS delayed quote/candle source TTL, no stale wake, PostgreSQL restart/replay expiry"
        )
    finally:
        if connection_id:
            await f.client.delete(f"/api/trading/connections/{connection_id}")
        await f.close()


if __name__ == "__main__":
    asyncio.run(main())
