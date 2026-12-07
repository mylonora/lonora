"""Pages over HTTP on PostgreSQL (09 §9.4.5-§9.4.7): the owner's list and page, rename, pin,
reader state, apps, pictures, the link viewer with its headers, the runtime asset, grants,
comments, a revision drafted by one metered call and published, a page's ask answered by its
agent's run, and removal."""

import asyncio
import io
import json
import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from check_billing_sync import PURCHASE_ITEM, Site, config, page
from check_v2_chat import V2Fixture, scalar
from lonora_agent.computer.homes import LocalAgentHomeStore, home_store
from lonora_agent.models.billing.config_sync import billing_sync
from lonora_agent.pages.apps import remove_unused_page_app
from lonora_agent.pages.checker import PageChecker
from lonora_agent.pages.images import page_image, store_image
from lonora_agent.pages.revisions import PageReviser, add_comment, ask_revision
from lonora_agent.pages.store import PageContent, PageNotFound, PageStore
from lonora_agent.runs.host import create_run_host
from lonora_agent.runtime.pi_runtime import PiAgentRuntime
from lonora_agent.runtime.port import AgentRuntime
from lonora_bus.signals import PostgresSignals
from lonora_contracts.agent_messages import AssistantMessage, TextContent, Usage
from lonora_contracts.model_stream import (
    AssistantMessageEvent,
    LlmContext,
    ModelInfo,
    StreamDone,
    StreamOptions,
)
from lonora_core.user_error import LonoraError
from lonora_security.envelope import RecordCipher
from lonora_security.secrets import SecretBox
from PIL import Image
from sqlalchemy import text

RUNTIME = Path(__file__).parents[1] / "packages/page-kit/dist/page-runtime.js"
CHECKER = Path(__file__).parents[1] / "packages/page-kit/dist/page-check.mjs"
REVISED = """import { Page, Text } from "lonora/page";
export default function App() {
  return <Page title="Plan"><Text>Step two</Text></Page>;
}"""


async def answer(
    model: ModelInfo, context: LlmContext, _options: StreamOptions
) -> AsyncIterator[AssistantMessageEvent]:
    asked = str(context.messages[-1])
    if "reviewerFeedback" in asked:
        text = "```tsx\n" + REVISED + "\n```"
    else:
        text = "Forty-two." if "page:" in asked else "?"
    yield StreamDone(
        "stop",
        AssistantMessage(
            provider=model.provider,
            api=model.api,
            model=model.id,
            usage=Usage(input=10, output=2, raw={"input_tokens": 10, "output_tokens": 2}),
            stop_reason="stop",
            content=[TextContent(text=text)],
            timestamp=1,
        ),
    )


async def revisions(fixture: V2Fixture, runtime: AgentRuntime, page_id: str) -> None:
    """A grantee and the owner comment; the owner's revision is drafted and published."""
    db, reader = fixture.runtime.db, "pages-reader"
    async with db.sessions.begin() as session:
        await session.execute(
            text("""INSERT INTO ln_users (id, email, name, created_at)
                VALUES (:id, 'reader@example.test', 'Reader', now())"""),
            {"id": reader},
        )
    await fixture.request("PUT", f"/pages/{page_id}/visibility", {"visibility": "people"})
    assert (
        await fixture.client.post(
            f"/api/pages/{page_id}/grants", json={"email": "nobody@example.test"}
        )
    ).status_code == 404
    grant = await fixture.request(
        "POST", f"/pages/{page_id}/grants", {"email": "Reader@Example.test"}
    )
    listed = await fixture.request("GET", f"/pages/{page_id}/grants")
    assert [item["email"] for item in listed["grants"]] == ["reader@example.test"], listed
    store = PageStore(
        db, SecretBox(fixture.settings.encryption_key.get_secret_value()), home_store()
    )
    view = await store.view(page_id, reader)
    assert view.first_version == view.page.current_version == 2
    async with db.sessions.begin() as session:
        theirs = await add_comment(
            session,
            view,
            reader,
            version=2,
            section="Plan",
            occurrence=0,
            body="Say step two.",
            submission_id="reader-0001",
        )
    body = {
        "version": 2,
        "section": "Plan",
        "body": "Yes, step two.",
        "submission_id": "owner-0001",
    }
    mine = await fixture.request("POST", f"/pages/{page_id}/comments", body)
    assert (await fixture.request("POST", f"/pages/{page_id}/comments", body))["id"] == mine["id"]
    shown = await fixture.request("GET", f"/pages/{page_id}/comments")
    assert {item["id"] for item in shown["comments"]} == {theirs["id"], mine["id"]}

    before = await scalar(fixture, "SELECT balance_micros FROM ln_credit_accounts")
    revision_id = (await fixture.request("POST", f"/pages/comments/{theirs['id']}/revision"))["id"]
    checker = PageChecker(str(CHECKER))
    try:
        await PageReviser(db, runtime, checker, None)({"revision_id": revision_id})
    finally:
        await checker.close()
    draft = await fixture.request("GET", f"/pages/revisions/{revision_id}")
    assert draft["status"] == "ready" and draft["draft_source"] == REVISED, draft
    # The owner finds the draft from the comment it was asked on.
    listed = await fixture.request("GET", f"/pages/{page_id}/comments")
    followed = {item["id"]: item["revision"] for item in listed["comments"]}
    assert followed == {theirs["id"]: {"id": revision_id, "status": "ready"}, mine["id"]: None}
    assert await scalar(fixture, "SELECT balance_micros FROM ln_credit_accounts") < before
    published = await fixture.request("POST", f"/pages/revisions/{revision_id}/publish")
    assert published == {"version": 3}, published
    page = await fixture.request("GET", f"/pages/{page_id}")
    assert page["version"] == 3 and "Step two" in page["code"], page["version"]
    resolved = await scalar(
        fixture,
        "SELECT resolved_at IS NOT NULL FROM ln_page_comments WHERE id = :id",
        id=theirs["id"],
    )
    assert resolved
    async with db.sessions.begin() as session:
        try:
            await ask_revision(session, theirs["id"], reader)
            raise AssertionError("a resolved comment cannot be revised again")
        except LonoraError as error:
            assert error.code == "page_revision_unavailable", error.code
    await fixture.request("DELETE", f"/pages/{page_id}/grants/{grant['id']}")
    try:
        await store.view(page_id, reader)
        raise AssertionError("a revoked grant still reads the page")
    except PageNotFound:
        pass


def picture() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 20), "teal").save(out, "PNG")
    return out.getvalue()


async def main() -> None:
    os.environ["LONORA_PROVIDER_KEY_ANTHROPIC"] = "scripted-model-has-no-key"
    os.environ["LONORA_PAGE_RUNTIME"] = str(RUNTIME)
    folder = tempfile.mkdtemp()
    os.environ["LONORA_DATA_DIR"] = folder
    fixture = await V2Fixture().open()
    db = fixture.runtime.db
    signals = PostgresSignals(db.engine.url)
    cipher = RecordCipher(fixture.settings.encryption_key.get_secret_value())
    host = create_run_host(db, signals, cipher, worker_id="pages", runtime=PiAgentRuntime(answer))
    stop = asyncio.Event()
    serving = asyncio.create_task(host.serve(signals, stop))
    client = fixture.client
    try:
        site = Site([page(config=config(1), purchases=[PURCHASE_ITEM], cursor="c1")])
        assert (await billing_sync(db, trigger="start", holds=True, post=site)).ok
        agent = await fixture.agent("Pages")
        thread = await fixture.conversation(agent)
        tenancy = ScriptDirectory.from_config(Config("packages/db/alembic.ini")).get_revision(
            "0203_users_spaces"
        )
        assert tenancy is not None
        async with db.engine.begin() as connection:
            await connection.run_sync(tenancy.module.backfill)
        space = await scalar(
            fixture, "SELECT space_id FROM ln_threads WHERE id = :id", id=thread["id"]
        )
        objects = LocalAgentHomeStore(Path(folder) / "home-archives")
        box = SecretBox(fixture.settings.encryption_key.get_secret_value())
        store = PageStore(db, box, objects)
        content = PageContent("Plan", "src", "code();", abilities=["ask"])
        page_id = await store.create(
            space_id=space,
            user_id=fixture.owner,
            agent_id=agent["id"],
            group_id=None,
            content=content,
        )
        async with db.sessions.begin() as session:
            digest = await store_image(session, objects, page_id, space, page_image(picture()))
        source = 'code("</script>");'
        second = PageContent("Plan", "src", source, images={"logo": digest}, abilities=["ask"])
        assert await store.add_version(page_id, 1, second) == 2

        listed = await fixture.request("GET", "/pages")
        assert [item["id"] for item in listed["pages"]] == [page_id], listed
        detail = await fixture.request("GET", f"/pages/{page_id}")
        assert detail["owner"] and detail["version"] == 2 and detail["images"] == {"logo": digest}
        await fixture.request("PATCH", f"/pages/{page_id}", {"title": "Plan B"})
        await fixture.request("PUT", f"/pages/{page_id}/pin", {"pinned": True})
        await fixture.request("PUT", f"/pages/{page_id}/state", {"values": {"tab": "b"}})
        detail = await fixture.request("GET", f"/pages/{page_id}")
        assert detail["title"] == "Plan B" and detail["pinned_at"]
        assert detail["reader_state"] == {"tab": "b"}, detail
        added = await fixture.request(
            "POST", f"/pages/{page_id}/app", {"abilities": ["notify", "ask"]}
        )
        unused = await fixture.request("POST", f"/pages/{page_id}/app", {"abilities": []})
        opened = await client.get(
            f"/api/pages/{page_id}", headers={"X-Lonora-Page-App": added["token"]}
        )
        assert opened.json()["app_abilities"] == ["ask"], opened.json()
        for app in (added, unused):
            await remove_unused_page_app(db, {"app_id": app["id"]})
        left = await scalar(fixture, "SELECT array_agg(id) FROM ln_page_apps")
        assert left == [added["id"]], left
        await fixture.request("DELETE", f"/pages/apps/{added['id']}")
        own_image = await client.get(f"/api/pages/{page_id}/images/{digest}")
        assert own_image.status_code == 200 and own_image.content.startswith(b"RIFF")

        shared = await fixture.request(
            "PUT", f"/pages/{page_id}/visibility", {"visibility": "link"}
        )
        link = shared["share_url"]
        assert link.startswith("/p/plan-b-"), link
        token = link[-43:]
        viewer = await client.get(link)
        assert viewer.status_code == 200, viewer.status_code
        assert viewer.headers["content-security-policy"].endswith("; sandbox allow-scripts")
        for header, value in (
            ("cache-control", "no-store"),
            ("x-robots-tag", "noindex"),
            ("referrer-policy", "no-referrer"),
        ):
            assert viewer.headers[header] == value, header
        assert "data:image/webp;base64," in viewer.text
        assert 'code(\\"\\u003c/script>\\")' in viewer.text
        public = await client.get(f"/api/pages/shared/{token}")
        assert public.json()["version"] == 2 and public.headers["x-robots-tag"] == "noindex"
        assert (await client.get(f"/api/pages/shared/{token}/images/{digest}")).status_code == 200
        assert (await client.get("/p/" + "A" * 43)).status_code == 404
        asset = await client.get("/api/assets/page-runtime.js")
        assert asset.headers["etag"].startswith('"page-runtime-')
        again = await client.get(
            "/api/assets/page-runtime.js", headers={"If-None-Match": asset.headers["etag"]}
        )
        assert again.status_code == 304
        await fixture.request("PUT", f"/pages/{page_id}/visibility", {"visibility": "private"})
        assert (await client.get(link)).status_code == 404

        async with client.stream(
            "POST",
            f"/api/pages/{page_id}/ask",
            json={"text": "What is the answer?", "client_nonce": "ask-0001"},
        ) as streamed:
            assert streamed.status_code == 200
            events = [json.loads(line) async for line in streamed.aiter_lines() if line]
        assert events[-1] == {"type": "answer", "text": "Forty-two."}, events
        assert {event["type"] for event in events[:-1]} <= {"working"}
        nonce = await scalar(
            fixture,
            "SELECT client_nonce FROM ln_runs WHERE thread_id = :thread ORDER BY created_at DESC",
            thread=thread["id"],
        )
        assert nonce.startswith("page-ask:"), nonce
        asked = await scalar(
            fixture,
            "SELECT content FROM ln_messages WHERE thread_id = :thread AND role = 'user'",
            thread=thread["id"],
        )
        assert asked == f"[Plan B](page:{page_id})\nWhat is the answer?", asked

        await revisions(fixture, host.runtime, page_id)

        await fixture.request("DELETE", f"/pages/{page_id}")
        assert (await client.get(f"/api/pages/{page_id}")).status_code == 404
    finally:
        stop.set()
        await serving
        await host.close()
        await signals.close()
        await fixture.client.aclose()
        await fixture.runtime.close()
    print(
        "PASS v2 page routes: list, page, settings, state, apps, pictures, link viewer, asset, grants,"
        " comments, revision, ask"
    )


if __name__ == "__main__":
    asyncio.run(main())
