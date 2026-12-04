"""Dependency checks for packages added in stages during the v2 transition."""

from pathlib import Path

from grimp import ImportGraph
from importlinter.application import output
from importlinter.domain import fields
from importlinter.domain.contract import Contract, ContractCheck


def within(module: str, package: str) -> bool:
    return module == package or module.startswith(package + ".")


class StagedBoundary(Contract):
    """Check only present modules, including their package initializers."""

    source_modules: tuple[str, ...] = fields.ListField(subfield=fields.StringField())  # type: ignore[assignment]
    forbidden_modules: tuple[str, ...] = fields.ListField(  # type: ignore[assignment]
        subfield=fields.StringField(), required=False
    )
    allowed_packages: tuple[str, ...] = fields.ListField(  # type: ignore[assignment]
        subfield=fields.StringField(), required=False
    )
    legacy_file: str | None = fields.StringField(required=False)  # type: ignore[assignment]
    indirect: bool = fields.BooleanField(required=False, default=False)  # type: ignore[assignment]

    def check(self, graph: ImportGraph, verbose: bool) -> ContractCheck:
        legacy = ()
        if self.legacy_file:
            legacy = tuple(
                line
                for raw in Path(self.legacy_file).read_text().splitlines()
                if (line := raw.strip()) and not line.startswith("#")
            )
        forbidden = (*(self.forbidden_modules or ()), *legacy)
        sources = [
            module
            for module in sorted(graph.modules)
            if any(within(module, source) for source in self.source_modules)
            and not any(within(module, v1) for v1 in legacy)
        ]
        forbidden_targets = [
            module for module in sorted(graph.modules) if any(within(module, x) for x in forbidden)
        ]
        broken: list[str] = []
        for source in sources:
            if self.indirect:
                for target in forbidden_targets:
                    if chain := graph.find_shortest_chain(source, target):
                        broken.append(" -> ".join(chain))
                continue
            for target in sorted(graph.find_modules_directly_imported_by(source)):
                if any(within(target, v1) for v1 in forbidden) or (
                    self.allowed_packages
                    and target.startswith("lonora_")
                    and not any(within(target, allowed) for allowed in self.allowed_packages)
                ):
                    broken.append(f"{source} -> {target}")
        return ContractCheck(kept=not broken, metadata={"imports": broken})

    def render_broken_contract(self, check: ContractCheck) -> None:
        for dependency in check.metadata["imports"]:
            output.print_error(dependency)
