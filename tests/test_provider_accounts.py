import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from check_streaming import Fixture
from lonora_adapter_kit.model_errors import FailureReason, ModelProviderError
from lonora_adapter_kit.types import ModelMessage, ModelReply, ToolCall
from lonora_agent.model_recovery import WORK, plan_failure
from lonora_contracts.domain import utcnow
from lonora_contracts.model_catalog import ModelDescriptor, PlanUsageWindow
from lonora_contracts.model_routing import AgentModelPreference, Capability, ModelSelection
from lonora_contracts.runs import RunRequest
from lonora_db.agent_models import RUN_MODEL_PROFILE, inherit_creator_model
from lonora_db.model_credentials import connection_setting
from lonora_db.provider_accounts import account_key, provider_account, put_provider_account
from lonora_db.provider_holds import hold_key
from lonora_db.provider_usage import record_usage_window, usage_key
from lonora_db.runs import claim_next, create_run
from lonora_db.schema import AttentionRow, SecretRow, SettingRow, ThreadRow
from lonora_providers.catalog import catalog_key, store_catalog
from lonora_providers.credentials import ProviderCredentials
from lonora_tools.loader import load_tools
from sqlalchemy import delete, select


@pytest.mark.asyncio
async def test_chat_model_settings_uses_the_owner_picker_without_changing_the_profile() -> None:
    fixture = await Fixture().open()
    try:
        agent = await fixture.agent("Model card fixture")
        thread = await fixture.conversation(agent)
        sent = await fixture.request(
            "POST", f"/threads/{thread['id']}/messages", {"content": "أرني إعدادات النموذج"}
        )
        run = await fixture.request("GET", f"/runs/{sent['run_ids'][0]}")
        agent_id = agent["id"]
        before = await fixture.request("GET", f"/agents/{agent_id}/model")
        context = await fixture.lease(run)
        registry = load_tools()
        tool = ToolCall(id="show-model-settings", name="model_request", arguments={})
        result = await registry.execute(tool, context)
        assert result["changed"] is False and result["owner_action"]["kind"] == "model_settings"
        assert (await registry.execute(tool, context))["owner_action"]["id"] == result[
            "owner_action"
        ]["id"]
        cards = await fixture.client.get("/api/owner-actions", params={"thread_id": thread["id"]})
        assert cards.is_success
        saved = next(card for card in cards.json() if card["id"] == result["owner_action"]["id"])
        assert saved["facts"]["agent"]["id"] == agent_id
        assert await fixture.request("GET", f"/agents/{agent_id}/model") == before
    finally:
        await fixture.close()


@pytest.mark.asyncio
async def test_two_accounts_for_one_provider_keep_their_keys_and_card_separate(monkeypatch: Any):
    fixture = await Fixture().open()
    accounts: list[str] = []

    async def accepted(*args: object) -> str:
        return "accepted"

    monkeypatch.setattr("lonora_api.routes.secret_cards.checked_key", accepted)
    try:
        store = fixture.runtime.services(fixture.owner).secrets
        credentials = ProviderCredentials(fixture.runtime.db, store)
        for name, key in [
            ("Personal test", "only-the-personal-test-key"),
            ("Team test", "only-the-team-test-key"),
        ]:
            account = await fixture.request(
                "POST", "/providers/openai/accounts", {"name": name, "access": "api_key"}
            )
            accounts.append(account["id"])
            first = await fixture.request(
                "POST", f"/providers/openai/accounts/{account['id']}/key-card"
            )
            second = await fixture.request(
                "POST", f"/providers/openai/accounts/{account['id']}/key-card"
            )
            assert first["id"] == second["id"] and first["source"] == "owner"
            result = await fixture.request(
                "POST", f"/owner-actions/{first['id']}/secret", {"values": {"API_KEY": key}}
            )
            assert result["result"]["account_id"] == account["id"]
            assert key not in json.dumps(result)
            assert key not in (await store.workspace_values()).values()

        response = await fixture.client.get("/api/providers")
        assert response.is_success
        listing = response.json()
        provider = next(row for row in listing if row["id"] == "openai")
        assert {
            account["name"] for account in provider["accounts"] if account["id"] in accounts
        } == {"Personal test", "Team test"}
        assert await credentials.connection_for_account("openai", accounts[0]) == (
            "only-the-personal-test-key",
            None,
        )
        assert await credentials.connection_for_account("openai", accounts[1]) == (
            "only-the-team-test-key",
            None,
        )
        assert "only-the-personal-test-key" not in json.dumps(listing)
        assert "only-the-team-test-key" not in json.dumps(listing)
    finally:
        async with fixture.runtime.db.sessions() as session, session.begin():
            for account_id in accounts:
                await session.execute(
                    delete(SettingRow).where(
                        SettingRow.key.in_(
                            [
                                account_key(fixture.owner, account_id),
                                connection_setting("openai", account_id),
                            ]
                        )
                    )
                )
                await session.execute(
                    delete(SecretRow).where(
                        SecretRow.owner_id == fixture.owner,
                        SecretRow.name == "model_provider_" + account_id,
                    )
                )
        await fixture.close()


@pytest.mark.asyncio
async def test_account_catalog_rejects_unknown_choices_and_profile_is_pinned_for_a_run():
    fixture = await Fixture().open()
    db = fixture.runtime.db
    provider = "gemini_subscription"
    accounts: list[str] = []
    try:
        for name, model in [("Gemini first", "first-model"), ("Gemini second", "second-model")]:
            created = await fixture.request(
                "POST", f"/providers/{provider}/accounts", {"name": name, "access": "subscription"}
            )
            account_id = created["id"]
            accounts.append(account_id)
            await store_catalog(
                db,
                provider,
                [
                    ModelDescriptor(
                        provider=provider,
                        id=model,
                        name=model,
                        capabilities=["text", "tools"],
                        reasoning_levels=["low", "high"],
                        options={"fast": [True, False]},
                        source="fake-program",
                    )
                ],
                account_id,
            )
            async with db.sessions() as session, session.begin():
                account = await provider_account(session, fixture.owner, account_id)
                await put_provider_account(
                    session, fixture.owner, account.model_copy(update={"status": "connected"})
                )
        agent = await fixture.agent("Provider model profile")
        child = await fixture.agent("Creator model inheritance")
        thread = await fixture.conversation(agent)
        response = await fixture.client.get(
            f"/api/providers/{provider}/models?account_id={accounts[0]}"
        )
        assert response.is_success
        models_first = response.json()
        assert [model["id"] for model in models_first] == ["first-model"]
        path = f"/agents/{agent['id']}/model"
        first = {
            "provider": provider,
            "account_id": accounts[0],
            "model": "first-model",
            "reasoning_effort": "high",
            "provider_options": {"fast": True},
        }
        second = {
            "provider": provider,
            "account_id": accounts[1],
            "model": "second-model",
            "reasoning_effort": "low",
        }
        for field, value, facts in [
            (
                "model",
                "second-model",
                {"code": "model_not_listed", "valid_models": ["first-model"]},
            ),
            (
                "reasoning_effort",
                "medium",
                {"code": "model_reasoning_unsupported", "valid_levels": ["low", "high"]},
            ),
        ]:
            refused = await fixture.client.put(
                "/api" + path, json={"primary": {**first, field: value}}
            )
            assert refused.status_code == 400 and refused.json() == facts
        await fixture.request("PUT", path, {"primary": first})
        async with db.sessions() as session, session.begin():
            await inherit_creator_model(session, fixture.owner, child["id"], agent["id"])
            thread_row = await session.get(ThreadRow, thread["id"])
            assert thread_row is not None
            thread_row.created_at = datetime(2000, 1, 1, tzinfo=UTC)
        inherited = await fixture.request("GET", f"/agents/{child['id']}/model")
        assert inherited["preference"]["primary"] == first
        run = await fixture.run(agent, thread)
        async with db.sessions() as session, session.begin():
            claimed = await claim_next(session, "provider-profile-test", 300)
            assert claimed is not None and claimed.id == run["id"]
            snapshot = AgentModelPreference.model_validate(
                claimed.model_metadata[RUN_MODEL_PROFILE]
            )
        await fixture.request("PUT", path, {"primary": second})
        router = fixture.runtime.services(fixture.owner).router
        running = await router.route(
            Capability.CONVERSATION,
            owner_id=fixture.owner,
            agent_id=agent["id"],
            run_preference=snapshot,
        )
        following = await router.route(
            Capability.CONVERSATION, owner_id=fixture.owner, agent_id=agent["id"]
        )
        assert running.choices[0].model_dump(mode="json") == first
        assert following.choices[0].model_dump(mode="json") == second
    finally:
        async with db.sessions() as session, session.begin():
            for account_id in accounts:
                await session.execute(
                    delete(SettingRow).where(
                        SettingRow.key.in_(
                            [
                                account_key(fixture.owner, account_id),
                                "catalog:" + catalog_key(provider, account_id),
                            ]
                        )
                    )
                )
        await fixture.close()


@pytest.mark.asyncio
async def test_native_sign_in_passes_the_code_once_to_the_program_and_keeps_it_out_of_records(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from lonora_agent.workspace_program import provider_user
    from lonora_api.routes import providers
    from sqlalchemy import select

    fixture = await Fixture().open()
    provider = "claude_subscription"
    program_code = "display-this-only-once-in-the-provider-session"
    attempt = "a" * 32
    official_page = "https://claude.ai/authorize?state=fixture"
    collected: list[tuple[str, str, str | None]] = []
    catalog_reads = 0

    class Workspace:
        async def ensure_provider_running(self) -> bool:
            return True

        async def install_provider_program(self, name: str) -> str:
            assert name == provider
            return "fixture-version"

        async def provider_login(
            self,
            agent_id: str,
            name: str,
            operation: str,
            *,
            attempt_id: str | None = None,
            code: str | None = None,
        ) -> dict[str, Any]:
            assert name == provider
            collected.append((agent_id, operation, code))
            if operation == "start":
                return {
                    "status": "waiting",
                    "id": attempt,
                    "authorization_url": official_page,
                    "needs_input": True,
                }
            if operation == "sign-out":
                return {"signed_out": True}
            assert attempt_id == attempt and code == program_code
            return {"status": "complete", "id": attempt}

        async def stream_program(
            self, agent_id: str, command: str, *, seconds: float, environment: dict[str, str]
        ) -> AsyncGenerator[bytes, None]:
            nonlocal catalog_reads
            catalog_reads += 1
            assert (
                "workspace_catalog" in command and program_code not in command and not environment
            )
            yield (
                json.dumps(
                    {
                        "models": [
                            {
                                "id": "fixture",
                                "provider": provider,
                                "name": "Fixture",
                                "source": "fake-program",
                            }
                        ]
                    }
                )
                + "\n"
            ).encode()

    monkeypatch.setattr(providers, "WORKSPACE", Workspace())
    account_id = ""
    try:
        account = await fixture.request(
            "POST",
            f"/providers/{provider}/accounts",
            {"name": "First program", "access": "subscription"},
        )
        account_id = account["id"]
        path = f"/providers/{provider}/accounts/{account_id}/login"
        response = await fixture.client.post("/api" + path, json={"action": "start"})
        assert response.headers["Cache-Control"] == "no-store"
        assert response.json()["authorization_url"] == official_page
        connected = await fixture.request(
            "POST", path, {"action": "input", "attempt_id": attempt, "code": program_code}
        )
        assert (
            connected["status"] == "connected" and connected["account"]["connection_revision"] == 1
        )
        assert (
            await fixture.request("POST", path, {"action": "status", "attempt_id": attempt})
            == connected
        )
        assert catalog_reads == 1
        assert await fixture.request("POST", path, {"action": "sign-out"}) == {"signed_out": True}
        assert collected == [
            (provider_user(fixture.owner, provider, account_id), action, code)
            for action, code in [("start", None), ("input", program_code), ("sign-out", None)]
        ]
        async with fixture.runtime.db.sessions() as session:
            owner_account = await provider_account(session, fixture.owner, account_id)
            assert (
                owner_account.status == "not_connected" and owner_account.connection_revision == 2
            )
            assert program_code not in owner_account.model_dump_json()
            secrets = await session.scalars(
                select(SecretRow.name).where(SecretRow.owner_id == fixture.owner)
            )
            assert not any(account_id in name for name in secrets)
        assert program_code not in caplog.text
    finally:
        if account_id:
            async with fixture.runtime.db.sessions() as session, session.begin():
                await session.execute(
                    delete(SettingRow).where(
                        SettingRow.key == account_key(fixture.owner, account_id)
                    )
                )
        await fixture.close()


@pytest.mark.asyncio
async def test_ordered_backups_hold_one_account_coalesce_watch_and_return_at_its_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = await Fixture().open()
    db = fixture.runtime.db
    selections: list[ModelSelection] = []
    attempted: list[str] = []
    now = utcnow()
    fail_primary = True

    class Program:
        def __init__(self, selection: ModelSelection):
            self.selection = selection

        async def close(self) -> None:
            pass

        async def discover(self) -> list[ModelDescriptor]:
            return []

        async def complete(self, model: str, *args: object, **kwargs: object) -> ModelReply:
            attempted.append(model)
            if fail_primary and model == "primary-fixture":
                raise ModelProviderError(FailureReason.RATE_LIMIT, retry_after=64000)
            return ModelReply(text="Answer from " + model)

    try:
        agent = await fixture.agent("Ordered backups")
        thread = await fixture.conversation(agent)
        provider = "claude_subscription"
        for model in ("primary-fixture", "backup-fixture"):
            account = await fixture.request(
                "POST", f"/providers/{provider}/accounts", {"name": model, "access": "subscription"}
            )
            selection = ModelSelection(provider=provider, account_id=account["id"], model=model)
            selections.append(selection)
            await store_catalog(
                db,
                provider,
                [ModelDescriptor(id=model, provider=provider, name=model, source="fake-program")],
                account["id"],
            )
            async with db.sessions() as session, session.begin():
                row = await provider_account(session, fixture.owner, account["id"])
                await put_provider_account(
                    session, fixture.owner, row.model_copy(update={"status": "connected"})
                )
        primary, backup = selections
        path = f"/agents/{agent['id']}/model"
        profile = {
            "primary": primary.model_dump(mode="json"),
            "fallbacks": [backup.model_dump(mode="json")],
            "backup_mode": "ordered",
        }
        await fixture.request("PUT", path, profile)
        message = ModelMessage(role="user", content="A scripted request")
        router = fixture.runtime.services(fixture.owner).router

        async def turn() -> tuple[ModelReply, ModelSelection]:
            return await router.complete(
                Capability.CONVERSATION,
                [message],
                [],
                owner_id=fixture.owner,
                agent_id=agent["id"],
                workspace_adapter=Program,
            )

        reply, selection = await turn()
        assert selection == backup and attempted == [primary.model, backup.model]
        fault = reply.provider_metadata["route_failures"][0]
        assert fault["account_id"] == primary.account_id and fault["reset_at"]
        summary = await fixture.request("GET", path + "/summary")
        assert summary["current"]["model"] == backup.model
        assert summary["provider_limit"]["reset_at"] == fault["reset_at"]
        attempted.clear()
        assert (await turn())[1] == backup and attempted == [backup.model]
        await fixture.request(
            "PUT",
            path,
            {"primary": primary.model_dump(mode="json"), "fallbacks": [], "backup_mode": "ordered"},
        )
        with pytest.raises(ModelProviderError) as caught:
            await turn()
        assert caught.value.availability and caught.value.availability.reset_at
        decision = plan_failure({}, caught.value, WORK, now=now)
        assert decision.not_before == caught.value.availability.reset_at

        def watch(number: int) -> RunRequest:
            return RunRequest(
                agent_id=agent["id"],
                thread_id=thread["id"],
                trigger="watch",
                prompt="Observe market facts",
                metadata={"watch_id": "same-fixture-watch", "current_value": str(number)},
            )

        async with db.sessions() as session, session.begin():
            waiting = await create_run(session, fixture.owner, watch(1))
            waiting.execution_state = {
                "environment": {
                    "retry": {
                        "not_before": caught.value.availability.until.isoformat(),
                        "provider_hold": {"account_id": primary.account_id},
                    }
                }
            }
            await session.flush()
            for value in (2, 3):
                assert (await create_run(session, fixture.owner, watch(value))).id == waiting.id
            assert waiting.model_metadata["coalesced_watch_count"] == 2
            assert waiting.model_metadata["coalesced_watch_observations"] == [
                {"current_value": "2"},
                {"current_value": "3"},
            ]
            alert = await session.scalars(
                select(AttentionRow).where(
                    AttentionRow.code == "provider_usage_limited",
                    AttentionRow.agent_id == agent["id"],
                )
            )
            assert len(list(alert)) == 1
            hold = await session.get(SettingRow, hold_key(fixture.owner, primary))
            assert hold is not None
            hold.payload = {**hold.payload, "until": now.isoformat()}
        fail_primary = False
        router.health.benches.clear()  # A restarted Gateway reads the durable state too.
        assert (await turn())[1] == primary

        # A reported empty window is enough to hold the account before an inference error.
        assert primary.account_id is not None
        reset = utcnow() + timedelta(hours=5)
        async with db.sessions() as session, session.begin():
            row = await provider_account(session, fixture.owner, primary.account_id)
            await record_usage_window(
                session,
                fixture.owner,
                row.id,
                row.connection_revision,
                PlanUsageWindow(kind="short", remaining=0, resets_at=reset),
            )
        await fixture.request("PUT", path, profile)
        summary = await fixture.request("GET", path + "/summary")
        assert summary["current"]["model"] == backup.model
        assert summary["provider_limit"]["reset_at"] == reset.isoformat()
        attempted.clear()
        assert (await turn())[1] == backup and attempted == [backup.model]

        monkeypatch.setattr("lonora_db.provider_holds.utcnow", lambda: reset)
        monkeypatch.setattr("lonora_providers.router.utcnow", lambda: reset)
        attempted.clear()
        assert (await turn())[1] == primary and attempted == [primary.model]
    finally:
        async with db.sessions() as session, session.begin():
            for selection in selections:
                assert selection.account_id is not None
                await session.execute(
                    delete(SettingRow).where(
                        SettingRow.key.in_(
                            [
                                account_key(fixture.owner, selection.account_id),
                                "catalog:" + catalog_key(selection.provider, selection.account_id),
                                hold_key(fixture.owner, selection),
                                usage_key(fixture.owner, selection.account_id),
                            ]
                        )
                    )
                )
        await fixture.close()
