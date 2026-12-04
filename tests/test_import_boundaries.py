from pathlib import Path

from grimp import ImportGraph

from infra.lint.boundary import StagedBoundary


def test_v2_contract_checks_package_initializers_and_new_modules(tmp_path: Path) -> None:
    legacy_file = tmp_path / "v1_modules.txt"
    legacy_file.write_text("lonora_agent.skills.loader\n")
    boundary = StagedBoundary(
        "V2 cannot import retired modules",
        {},
        {
            "source_modules": ["lonora_agent.skills", "lonora_agent.runtime"],
            "legacy_file": str(legacy_file),
        },
    )
    graph = ImportGraph()
    graph.add_import(
        importer="lonora_agent.skills.loader",
        imported="lonora_agent.skills.loader.v1_private",
    )
    assert boundary.check(graph, False).kept

    graph.add_import(importer="lonora_agent.skills", imported="lonora_agent.skills.loader")
    graph.add_import(importer="lonora_agent.runtime.port", imported="lonora_agent.skills.loader")
    assert boundary.check(graph, False).metadata["imports"] == [
        "lonora_agent.runtime.port -> lonora_agent.skills.loader",
        "lonora_agent.skills -> lonora_agent.skills.loader",
    ]


def test_pages_cannot_reach_trading_through_a_shared_module() -> None:
    boundary = StagedBoundary(
        "Pages cannot reach trading",
        {},
        {
            "source_modules": ["lonora_agent.pages", "lonora_api.routes.pages"],
            "forbidden_modules": ["lonora_trading"],
            "indirect": "true",
        },
    )
    graph = ImportGraph()
    graph.add_import(importer="lonora_agent.tools", imported="lonora_trading.execution")
    assert boundary.check(graph, False).kept

    graph.add_import(importer="lonora_api.routes.pages", imported="lonora_agent.tools")
    assert boundary.check(graph, False).metadata["imports"] == [
        "lonora_api.routes.pages -> lonora_agent.tools -> lonora_trading.execution"
    ]
